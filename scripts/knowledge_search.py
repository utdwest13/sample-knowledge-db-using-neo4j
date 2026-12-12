"""지식 그래프(Concept)에 대한 벡터 검색.

벡터 검색으로 질문과 의미가 가까운 개념(입구)을 찾고, 그래프에서 연결된 개념을 함께 보여준다.

사용법:
    python scripts/load_knowledge.py                        # 먼저 YAML을 적재
    python scripts/knowledge_search.py --index              # 개념 임베딩 계산 + 벡터 인덱스 생성
    python scripts/knowledge_search.py "관계를 직접 저장하는 DB"
    python scripts/knowledge_search.py "질의 언어" -k 3 --hops 2
"""

import argparse

from snomed_common import embed, get_driver

EMBEDDER = "bge"  # 개념 설명은 문장이므로 일반 텍스트 임베딩 모델(bge-m3) 사용
PROPERTY = "embedding_bge"
INDEX = "concept_embedding_bge"
DIMENSIONS = 1024  # bge-m3 출력 차원

SEARCH_QUERY = """
CALL db.index.vector.queryNodes($index, $k, $vector) YIELD node AS c, score
OPTIONAL MATCH path = (c)-[*1..{hops}]-(n:Concept)
WITH c, score, [p IN collect(path) WHERE p IS NOT NULL |
     [r IN relationships(p) | startNode(r).name + ' -' + type(r) + '-> ' + endNode(r).name]] AS paths
RETURN c.id AS id, c.name AS name, c.description AS description, score, paths
ORDER BY score DESC
"""


def concept_text(c):
    return " ".join(part for part in (c["name"], c["description"], c["notes"]) if part)


def build_index(session):
    concepts = session.run(
        "MATCH (c:Concept) RETURN c.id AS id, c.name AS name, "
        "coalesce(c.description, '') AS description, coalesce(c.notes, '') AS notes"
    ).data()
    vectors = embed([concept_text(c) for c in concepts], EMBEDDER)
    session.run(
        f"""
        UNWIND $rows AS row
        MATCH (c:Concept {{id: row.id}})
        CALL db.create.setNodeVectorProperty(c, '{PROPERTY}', row.vector)
        """,
        rows=[{"id": c["id"], "vector": v} for c, v in zip(concepts, vectors)],
    )
    session.run(
        f"""
        CREATE VECTOR INDEX {INDEX} IF NOT EXISTS
        FOR (c:Concept) ON c.{PROPERTY}
        OPTIONS {{indexConfig: {{`vector.dimensions`: {DIMENSIONS}, `vector.similarity_function`: 'cosine'}}}}
        """
    )
    session.run("CALL db.awaitIndexes()")
    print(f"개념 {len(concepts)}개 임베딩 저장, 벡터 인덱스 '{INDEX}' 준비 완료")


def search(session, text, k, hops):
    [vector] = embed([text], EMBEDDER)
    # 홉 수는 파라미터로 받을 수 없어 쿼리 문자열에 넣는다 (int로 강제해 주입 방지).
    query = SEARCH_QUERY.replace("{hops}", str(int(hops)))
    return session.run(query, index=INDEX, k=k, vector=vector).data()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("text", nargs="?", help="검색할 질문/용어")
    parser.add_argument("--index", action="store_true", help="개념 임베딩 계산 + 벡터 인덱스 생성")
    parser.add_argument("-k", type=int, default=5, help="벡터 검색 결과 수 (기본 5)")
    parser.add_argument("--hops", type=int, default=1, help="연결된 개념을 몇 홉까지 보여줄지 (기본 1)")
    args = parser.parse_args()
    if not args.index and not args.text:
        parser.error("검색어를 입력하거나 --index를 지정하세요")

    with get_driver() as driver, driver.session() as session:
        if args.index:
            build_index(session)
        if args.text:
            for i, row in enumerate(search(session, args.text, args.k, args.hops), 1):
                print(f"{i}. {row['name']} ({row['id']})  유사도 {row['score']:.3f}")
                print(f"   {row['description']}")
                for path in row["paths"]:
                    print(f"     · {'  /  '.join(path)}")


if __name__ == "__main__":
    main()
