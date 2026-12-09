"""knowledge/*.yaml 파일을 읽어 Neo4j 지식 그래프에 동기화한다.

사용법:
    python scripts/load_knowledge.py              # 검증 후 적재 (upsert)
    python scripts/load_knowledge.py --check      # 검증만 수행
    python scripts/load_knowledge.py --prune      # YAML에 없는 개념은 DB에서 삭제
"""

import argparse
import os
import sys
from pathlib import Path

import yaml
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = ROOT / "knowledge"
SCHEMA_FILE = ROOT / "cypher" / "schema.cypher"

# Cypher는 관계 타입을 파라미터로 받을 수 없으므로 허용 목록으로 제한한다.
RELATION_TYPES = {
    "IS_A",            # 상위 개념 (Neo4j IS_A 그래프 데이터베이스)
    "PART_OF",         # 구성 요소
    "REQUIRES",        # 선행 지식
    "RELATED_TO",      # 일반적인 연관
    "USES",            # 활용/사용
    "EXAMPLE_OF",      # 사례
    "CONTRASTS_WITH",  # 대비
}


def load_env():
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def read_knowledge():
    concepts = []
    files = sorted(KNOWLEDGE_DIR.glob("*.y*ml"))
    for path in files:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        domain = doc.get("domain")
        for c in doc.get("concepts", []):
            concepts.append({
                "id": c["id"],
                "name": c.get("name", c["id"]),
                "description": c.get("description", ""),
                "notes": c.get("notes", ""),
                "domain": c.get("domain", domain),
                "tags": c.get("tags", []),
                "sources": c.get("sources", []),
                "relations": c.get("relations", []),
                "file": path.name,
            })
    return files, concepts


def validate(concepts):
    errors = []
    seen = {}
    for c in concepts:
        if c["id"] in seen:
            errors.append(f"중복 id '{c['id']}' ({seen[c['id']]}, {c['file']})")
        seen[c["id"]] = c["file"]
    for c in concepts:
        for r in c["relations"]:
            if r.get("type") not in RELATION_TYPES:
                errors.append(f"{c['file']}: '{c['id']}'의 알 수 없는 관계 타입 '{r.get('type')}'")
            if r.get("to") not in seen:
                errors.append(f"{c['file']}: '{c['id']}' -> 존재하지 않는 개념 '{r.get('to')}'")
    return errors


def apply_schema(session):
    for stmt in SCHEMA_FILE.read_text(encoding="utf-8").split(";"):
        lines = [l for l in stmt.splitlines() if l.strip() and not l.strip().startswith("//")]
        if lines:
            session.run("\n".join(lines))


def upsert_concept(tx, c):
    # 개념 노드 갱신 + 기존 태그/도메인/출처/개념 관계 제거 (YAML에서 지운 내용도 반영되도록)
    tx.run(
        """
        MERGE (c:Concept {id: $id})
        ON CREATE SET c.created_at = datetime()
        SET c.name = $name, c.description = $description, c.notes = $notes,
            c.updated_at = datetime()
        WITH c
        OPTIONAL MATCH (c)-[r]->(:Tag|Domain|Source|Concept)
        DELETE r
        """,
        **c,
    )
    if c["domain"]:
        tx.run(
            "MATCH (c:Concept {id: $id}) MERGE (d:Domain {name: $domain}) MERGE (c)-[:IN_DOMAIN]->(d)",
            id=c["id"], domain=c["domain"],
        )
    tx.run(
        "MATCH (c:Concept {id: $id}) UNWIND $tags AS tag MERGE (t:Tag {name: tag}) MERGE (c)-[:TAGGED]->(t)",
        id=c["id"], tags=c["tags"],
    )
    tx.run(
        """
        MATCH (c:Concept {id: $id})
        UNWIND $sources AS s
        MERGE (src:Source {url: s.url}) SET src.title = s.title
        MERGE (c)-[:FROM_SOURCE]->(src)
        """,
        id=c["id"], sources=c["sources"],
    )


def link_concept(tx, c):
    for r in c["relations"]:
        tx.run(
            f"MATCH (a:Concept {{id: $from_id}}), (b:Concept {{id: $to_id}}) "
            f"MERGE (a)-[rel:{r['type']}]->(b) SET rel.note = $note",
            from_id=c["id"], to_id=r["to"], note=r.get("note", ""),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="DB 접속 없이 YAML 검증만 수행")
    parser.add_argument("--prune", action="store_true", help="YAML에 없는 Concept 노드를 삭제")
    args = parser.parse_args()

    files, concepts = read_knowledge()
    errors = validate(concepts)
    if errors:
        print("검증 실패:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    relation_count = sum(len(c["relations"]) for c in concepts)
    print(f"파일 {len(files)}개, 개념 {len(concepts)}개, 관계 {relation_count}개 검증 완료")
    if args.check:
        return

    load_env()
    driver = GraphDatabase.driver(
        os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", "knowledge123")),
    )
    with driver, driver.session() as session:
        apply_schema(session)
        # 관계 대상 노드가 먼저 존재해야 하므로 노드 적재 후 관계를 연결한다.
        for c in concepts:
            session.execute_write(upsert_concept, c)
        for c in concepts:
            session.execute_write(link_concept, c)
        if args.prune:
            ids = [c["id"] for c in concepts]
            result = session.run(
                "MATCH (c:Concept) WHERE NOT c.id IN $ids DETACH DELETE c RETURN count(c) AS n", ids=ids
            ).single()
            print(f"삭제된 개념: {result['n']}개")
        session.run("MATCH (n:Tag|Domain|Source) WHERE NOT (n)--() DELETE n")
    print("Neo4j 적재 완료 → http://localhost:7474")


if __name__ == "__main__":
    main()
