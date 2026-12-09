"""SNOMED 예시 데이터를 Neo4j에 적재하고, 후보 개념의 임베딩과 벡터 인덱스를 만든다.

사용법:
    python scripts/snomed_load.py [--file snomed/sample_concepts.yaml]
"""

import argparse
import sys

import yaml

from snomed_common import (CANDIDATE_TAGS, EMBEDDERS, RELATION_LABELS, ROOT, descriptions, embed, get_driver,
                           split_fsn)


def read_concepts(path):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    concepts = []
    for c in doc["concepts"]:
        name, tag = split_fsn(c["fsn"])
        concepts.append({
            "id": c["id"], "fsn": c["fsn"], "name": name, "semantic_tag": tag,
            "synonyms": c.get("synonyms", []), "ko": c.get("ko", []), "relations": c.get("relations", {}),
        })
    return concepts


def validate(concepts):
    ids = {c["id"] for c in concepts}
    errors = []
    for c in concepts:
        for rel_type, targets in c["relations"].items():
            if rel_type not in RELATION_LABELS:
                errors.append(f"{c['id']}: 알 수 없는 관계 타입 {rel_type}")
            errors += [f"{c['id']} -{rel_type}-> 없는 개념 {t}" for t in targets if t not in ids]
    return errors


def compute_depths(concepts):
    """IS_A 계층에서 최상위로부터의 최장 깊이 (최상위 = 0)"""
    parents = {c["id"]: c["relations"].get("IS_A", []) for c in concepts}
    depths = {}

    def depth(cid):
        if cid not in depths:
            depths[cid] = 0 if not parents[cid] else 1 + max(depth(p) for p in parents[cid])
        return depths[cid]

    return {cid: depth(cid) for cid in parents}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default=str(ROOT / "snomed" / "sample_concepts.yaml"))
    args = parser.parse_args()

    concepts = read_concepts(ROOT / args.file)  # 절대 경로면 ROOT는 무시됨
    errors = validate(concepts)
    if errors:
        print("검증 실패:\n  - " + "\n  - ".join(errors))
        sys.exit(1)
    depths = compute_depths(concepts)

    candidates = [c for c in concepts if c["semantic_tag"] in CANDIDATE_TAGS]
    # 용어 하나당 벡터 하나 (동의어를 이어 붙이면 벡터가 흐려짐)
    desc_rows = [{**d, "concept_id": c["id"]} for c in candidates for d in descriptions(c)]
    print(f"개념 {len(concepts)}개 (매핑 후보 {len(candidates)}개, 용어 {len(desc_rows)}개)")
    terms = [r["term"] for r in desc_rows]
    vectors = {}
    for name, cfg in EMBEDDERS.items():
        print(f"  임베딩: {cfg['model']}")
        vectors[name] = embed(terms, name)

    with get_driver() as driver, driver.session() as session:
        session.run("CREATE CONSTRAINT snomed_id IF NOT EXISTS FOR (c:SnomedConcept) REQUIRE c.id IS UNIQUE")
        session.run("CREATE CONSTRAINT description_id IF NOT EXISTS FOR (d:Description) REQUIRE d.id IS UNIQUE")
        # 데이터 파일이 정본이므로 매번 새로 적재한다.
        session.run("MATCH (n:SnomedConcept|Description) DETACH DELETE n")
        for old in ["snomed_embedding", "snomed_description_embedding"]:  # 이전 버전 인덱스
            session.run(f"DROP INDEX {old} IF EXISTS")
        session.run(
            """
            UNWIND $rows AS row
            CREATE (c:SnomedConcept {id: row.id})
            SET c.fsn = row.fsn, c.name = row.name, c.semantic_tag = row.semantic_tag,
                c.synonyms = row.synonyms, c.ko = row.ko, c.depth = row.depth
            """,
            rows=[{**c, "depth": depths[c["id"]]} for c in concepts],
        )
        for rel_type in RELATION_LABELS:
            pairs = [{"src": c["id"], "dst": t} for c in concepts for t in c["relations"].get(rel_type, [])]
            session.run(
                f"UNWIND $pairs AS p MATCH (a:SnomedConcept {{id: p.src}}), (b:SnomedConcept {{id: p.dst}}) "
                f"CREATE (a)-[:{rel_type}]->(b)",
                pairs=pairs,
            )
        session.run(
            """
            UNWIND $rows AS row
            MATCH (c:SnomedConcept {id: row.concept_id})
            CREATE (d:Description {id: row.id, term: row.term, lang: row.lang, type: row.type,
                                   acceptability: row.acceptability})-[:DESCRIBES]->(c)
            """,
            rows=desc_rows,
        )
        for name, cfg in EMBEDDERS.items():
            session.run(
                "UNWIND $rows AS row MATCH (d:Description {id: row.id}) "
                "CALL db.create.setNodeVectorProperty(d, $property, row.vector)",
                rows=[{"id": r["id"], "vector": v} for r, v in zip(desc_rows, vectors[name])],
                property=cfg["property"],
            )
            session.run(
                f"""
                CREATE VECTOR INDEX {cfg['index']} IF NOT EXISTS
                FOR (d:Description) ON d.{cfg['property']}
                OPTIONS {{indexConfig: {{`vector.dimensions`: {len(vectors[name][0])},
                                         `vector.similarity_function`: 'cosine'}}}}
                """
            )
        session.run("CALL db.awaitIndexes(300)")
    print("적재 완료")


if __name__ == "__main__":
    main()
