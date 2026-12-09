"""관계 없는 입력 용어를 SNOMED 개념에 매핑한다.

  ① 벡터 검색     입력 ↔ 용어(Description) 임베딩으로 후보 top-k  (기본: SapBERT, 의학 개체명 연결용)
  ② 참고: 재순위  cross-encoder가 (입력, 후보 이름 / 후보 정의) 쌍을 점수화
                  ※ bge-reranker는 '관련성' 판단용이라 '같은 개념인가'와 목적이 다름. 비교용으로만 남겨 둠

사용법:
    python scripts/snomed_match.py "신장 결석"                                 # 단일 입력 매핑
    python scripts/snomed_match.py --eval snomed/eval.yaml                     # 방식별 정확도 비교
    python scripts/snomed_match.py --eval snomed/eval.yaml --embedder bge --lang en
"""

import argparse

import yaml

from snomed_common import (CANDIDATE_TAGS, DEFAULT_EMBEDDER, EMBEDDERS, ROOT, definition_text, embed,
                           get_driver, label_text, reranker)

# 용어(Description) 단위로 검색한 뒤 개념별 최고 점수로 묶는다.
CANDIDATE_QUERY = """
CALL db.index.vector.queryNodes($index, $k_desc, $vector) YIELD node AS d, score
WHERE d.lang IN $langs
MATCH (d)-[:DESCRIBES]->(c:SnomedConcept) WHERE c.semantic_tag IN $tags
WITH c, d, score ORDER BY score DESC
WITH c, collect(d {.id, .term, .type})[0] AS matched, max(score) AS score
ORDER BY score DESC LIMIT $k
OPTIONAL MATCH (c)-[r]->(t:SnomedConcept)
WITH c, matched, score, collect({type: type(r), target: t.name}) AS rels
RETURN c {.id, .name, .semantic_tag, .synonyms, .ko} AS concept, matched,
       score, [x IN rels WHERE x.type IS NOT NULL] AS relations
ORDER BY score DESC
"""


def match(session, text, k, langs=("en", "ko"), embedder=DEFAULT_EMBEDDER, rerank=False):
    """후보마다 vector 점수(재순위 시 rerank_label, rerank_definition 추가)를 붙여 반환한다."""
    rows = session.run(CANDIDATE_QUERY, index=EMBEDDERS[embedder]["index"], k=k, k_desc=k * 10,
                       vector=embed([text], embedder)[0], langs=list(langs), tags=CANDIDATE_TAGS).data()
    candidates = []
    for row in rows:
        c = row["concept"]
        if "ko" not in langs:
            c["ko"] = []  # 영어만 비교할 때는 재순위에서도 한국어 용어를 숨긴다
        candidates.append({**c, "vector": row["score"], "matched": row["matched"],
                           "label": label_text(c), "definition": definition_text(c, row["relations"])})
    if rerank and candidates:
        model = reranker()
        label_scores = model.predict([(text, c["label"]) for c in candidates])
        def_scores = model.predict([(text, c["definition"]) for c in candidates])
        for c, ls, ds in zip(candidates, label_scores, def_scores):
            c["rerank_label"], c["rerank_definition"] = float(ls), float(ds)
    return candidates


def ranked(candidates, key):
    return sorted(candidates, key=lambda c: c[key], reverse=True)


def print_match(text, candidates, top):
    print(f"\n입력: {text}\n")
    print(f"{'순위':>4}  {'유사도':>6}  개념  ← 매칭된 용어")
    for i, c in enumerate(ranked(candidates, "vector")[:top], 1):
        print(f"{i:>4}  {c['vector']:>6.3f}  {c['id']} {c['name']} ({c['semantic_tag']})  ← {c['matched']['term']}")
    best = ranked(candidates, "vector")[0]
    m = best["matched"]
    print(f"\n추천: concept {best['id']} {best['name']}")
    print(f"매칭 용어: description {m['id']} \"{m['term']}\" ({m['type']})")
    print(f"정의: {best['definition']}")


def evaluate(session, cases, k, langs, embedder):
    methods = [("vector", f"① 벡터 검색 ({embedder})"), ("rerank_label", "② + 재순위 (이름·동의어)"),
               ("rerank_definition", "③ + 재순위 (정의 = 이름 + 관계)")]
    hits = {m: 0 for m, _ in methods}
    rr = {m: 0.0 for m, _ in methods}
    recall = 0
    print(f"{'입력':<14}{'정답':<26}" + "".join(f"{label.split()[0]:<28}" for _, label in methods))
    for case in cases:
        candidates = match(session, case["input"], k, langs, embedder, rerank=True)
        expected = case["expected"]
        recall += any(c["id"] == expected for c in candidates)
        cols = []
        for m, _ in methods:
            order = [c["id"] for c in ranked(candidates, m)]
            if expected in order:
                rank = order.index(expected) + 1
                rr[m] += 1 / rank
                hits[m] += rank == 1
            top = ranked(candidates, m)[0]
            mark = "✓" if top["id"] == expected else "✗"
            cols.append(f"{mark} {top['name'][:24]:<26}")
        name = next((c["name"] for c in candidates if c["id"] == expected), expected)
        print(f"{case['input']:<14}{name[:24]:<26}" + "".join(cols))

    n = len(cases)
    print(f"\n후보 재현율 (정답이 top-{k} 후보 안에 있음): {recall}/{n}")
    for m, label in methods:
        print(f"{label:<32} Top-1 {hits[m]:>2}/{n} ({hits[m] / n:.0%})   MRR {rr[m] / n:.3f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("text", nargs="?", help="매핑할 입력 용어")
    parser.add_argument("--eval", help="평가 파일 (yaml: [{input, expected}])")
    parser.add_argument("-k", type=int, default=10, help="벡터 검색 후보 수")
    parser.add_argument("--top", type=int, default=5, help="출력할 순위 수")
    parser.add_argument("--lang", default="en,ko", help="검색할 용어 언어 (예: en 또는 en,ko)")
    parser.add_argument("--embedder", default=DEFAULT_EMBEDDER, choices=list(EMBEDDERS), help="후보 검색 임베딩 모델")
    args = parser.parse_args()
    if not args.text and not args.eval:
        parser.error("입력 용어나 --eval 중 하나가 필요합니다")
    langs = tuple(args.lang.split(","))

    with get_driver() as driver, driver.session() as session:
        if args.eval:
            cases = yaml.safe_load((ROOT / args.eval).read_text(encoding="utf-8"))
            evaluate(session, cases, args.k, langs, args.embedder)
        else:
            print_match(args.text, match(session, args.text, args.k, langs, args.embedder), args.top)


if __name__ == "__main__":
    main()
