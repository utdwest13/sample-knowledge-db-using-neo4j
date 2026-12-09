"""관계 없는 입력 용어를 SNOMED 개념에 매핑한다.

  ① 벡터 검색     입력 ↔ 용어(Description) 임베딩으로 후보 top-k  (기본: SapBERT, 의학 개체명 연결용)
  ② 관계 보정     --refine (실험적, 기본 꺼짐): 1위 후보와 점수가 가까운 IS_A 상·하위 후보가 있으면,
                  둘 사이에 다른 속성 값(Finding site 등)을 입력과 비교해 더 구체적/일반적인 개념으로 옮긴다
                  ※ 속성 값 비교를 SapBERT 유사도로 하는데, 요관/요로처럼 비슷한 용어를 구분하지 못해
                    상위 개념이 정답인 경우를 하위 개념으로 잘못 옮긴다. 평가(--eval)에서는 항상 비교 표시
  (참고) 재순위   --rerank: bge-reranker 점수도 계산 (관련성 모델이라 목적이 달라 비교용)

사용법:
    python scripts/snomed_match.py "신장 결석"                                 # 단일 입력 매핑
    python scripts/snomed_match.py --eval snomed/eval.yaml                     # 방식별 정확도 비교
    python scripts/snomed_match.py --eval snomed/eval.yaml --embedder bge --lang en --rerank
"""

import argparse
import random

import yaml

from snomed_llm import CONTEXTS, allowed_ids, judge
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
WITH c, matched, score, collect({type: type(r), target: t.name, target_id: t.id}) AS rels
RETURN c {.id, .name, .semantic_tag, .synonyms, .ko} AS concept, matched,
       score, [x IN rels WHERE x.type IS NOT NULL] AS relations
ORDER BY score DESC
"""


# 후보들 사이의 IS_A(최대 3단계)와, 각 후보의 정의 속성 값(이름 + 동의어)
STRUCTURE_QUERY = """
UNWIND $ids AS cid
MATCH (c:SnomedConcept {id: cid})
OPTIONAL MATCH (c)-[:IS_A*1..3]->(p:SnomedConcept) WHERE p.id IN $ids
WITH c, collect(DISTINCT p.id) AS ancestors
OPTIONAL MATCH (c)-[r]->(v:SnomedConcept) WHERE type(r) <> 'IS_A'
RETURN c.id AS id, ancestors,
       collect(CASE WHEN r IS NOT NULL
               THEN {type: type(r), id: v.id, terms: [v.name] + coalesce(v.synonyms, [])} END) AS attributes
"""
REFINE_MARGIN = 0.1  # 1위와 벡터 점수 차이가 이 이내인 상·하위 후보만 보정 대상


def refine_specificity(session, text, candidates, margin=REFINE_MARGIN):
    """IS_A 관계와 정의 속성으로 1위 후보의 구체성을 보정한다. (최종 후보, 보정 단계 목록)을 반환."""
    by_id = {c["id"]: c for c in candidates}
    structure = {row["id"]: row for row in session.run(STRUCTURE_QUERY, ids=list(by_id)).data()}
    query_vec = embed([text], "sapbert")[0]  # 속성 값은 의학 용어이므로 SapBERT로 비교
    sim_cache = {}

    def term_sim(term):
        if term not in sim_cache:
            sim_cache[term] = sum(a * b for a, b in zip(query_vec, embed([term], "sapbert")[0]))
        return sim_cache[term]

    def attributes(cid):
        attrs = {}
        for a in structure[cid]["attributes"]:
            attrs.setdefault(a["type"], []).append(a)
        return attrs

    def best_term(values):
        return max(((term_sim(t), t) for v in values for t in v["terms"]), key=lambda x: x[0])

    def support(child, parent):
        """child가 parent보다 입력에 더 맞는 정도: 서로 다른 속성 값의 유사도 차이 합.

        부모에 없는 속성은 비교 기준이 없어 건너뛴다. 다른 속성이 없으면 0 (판단 보류).
        """
        child_attrs, parent_attrs = attributes(child["id"]), attributes(parent["id"])
        total, details = 0.0, []
        for rel_type, child_values in child_attrs.items():
            parent_values = parent_attrs.get(rel_type)
            if not parent_values or {v["id"] for v in child_values} == {v["id"] for v in parent_values}:
                continue
            (cs, ct), (ps, pt) = best_term(child_values), best_term(parent_values)
            total += cs - ps
            details.append({"type": rel_type, "child_term": ct, "child_sim": cs, "parent_term": pt, "parent_sim": ps})
        return total, details

    best = ranked(candidates, "vector")[0]
    steps = []
    for _ in range(3):
        floor = best["vector"] - margin
        children = [c for c in candidates
                    if best["id"] in structure[c["id"]]["ancestors"] and c["vector"] >= floor]
        options = [(s, d, c) for c in children for s, d in [support(c, best)] if s > 0]
        if options:
            s, d, c = max(options, key=lambda x: x[0])
            steps.append({"action": "하위 개념으로 구체화", "from": best, "to": c, "details": d})
            best = c
            continue
        parents = [by_id[p] for p in structure[best["id"]]["ancestors"] if by_id[p]["vector"] >= floor]
        options = [(s, d, p) for p in parents for s, d in [support(best, p)] if s < 0]
        if options:
            s, d, p = min(options, key=lambda x: x[0])
            steps.append({"action": "상위 개념으로 일반화", "from": best, "to": p, "details": d})
            best = p
            continue
        break
    return best, steps


def match(session, text, k, langs=("en", "ko"), embedder=DEFAULT_EMBEDDER, rerank=False, refine=False):
    """후보 목록과 관계 보정 단계를 반환한다.

    후보마다 vector 점수를 붙이고, refine=True면 refined(관계 보정 후 최종 후보가 1위),
    rerank=True면 rerank_label, rerank_definition도 붙인다.
    """
    rows = session.run(CANDIDATE_QUERY, index=EMBEDDERS[embedder]["index"], k=k, k_desc=k * 10,
                       vector=embed([text], embedder)[0], langs=list(langs), tags=CANDIDATE_TAGS).data()
    candidates = []
    for row in rows:
        c = row["concept"]
        if "ko" not in langs:
            c["ko"] = []  # 영어만 비교할 때는 재순위에서도 한국어 용어를 숨긴다
        candidates.append({**c, "vector": row["score"], "matched": row["matched"], "relations": row["relations"],
                           "label": label_text(c), "definition": definition_text(c, row["relations"])})
    if rerank and candidates:
        model = reranker()
        label_scores = model.predict([(text, c["label"]) for c in candidates])
        def_scores = model.predict([(text, c["definition"]) for c in candidates])
        for c, ls, ds in zip(candidates, label_scores, def_scores):
            c["rerank_label"], c["rerank_definition"] = float(ls), float(ds)
    steps = []
    best = ranked(candidates, "vector")[0] if candidates else None
    if refine and candidates:
        best, steps = refine_specificity(session, text, candidates)
    for c in candidates:
        c["refined"] = c["vector"] + (10.0 if c is best else 0.0)
    return candidates, steps


# 가변 길이 관계의 홉 수는 Cypher 파라미터로 받을 수 없어 정수로 넣는다 ({up}, {down}).
# 상위: up 홉 이내 모든 조상 (홉 수 순). 하위: down 홉 이내 자손을 입력과의 유사도 순으로 최대 $n개 + 전체 수
HIERARCHY_QUERY = """
UNWIND $ids AS cid
MATCH (c:SnomedConcept {{id: cid}})
CALL (c) {{
  OPTIONAL MATCH p = (c)-[:IS_A*1..{up}]->(a:SnomedConcept)
  WITH a, min(length(p)) AS hops ORDER BY hops
  RETURN collect(CASE WHEN a IS NOT NULL THEN {{id: a.id, name: a.name, hops: hops}} END) AS ancestors
}}
CALL (c) {{
  OPTIONAL MATCH p = (x:SnomedConcept)-[:IS_A*1..{down}]->(c)
  WITH x, min(length(p)) AS hops
  OPTIONAL MATCH (d:Description)-[:DESCRIBES]->(x)
  WITH x, hops, max(vector.similarity.cosine(d[$property], $vector)) AS sim ORDER BY sim DESC
  RETURN collect(CASE WHEN x IS NOT NULL THEN {{id: x.id, name: x.name, hops: hops}} END) AS descendants
}}
RETURN c.id AS id, ancestors, descendants[0..$n] AS descendants, size(descendants) AS total
"""

CONCEPT_QUERY = "MATCH (c:SnomedConcept {id: $id}) RETURN c {.id, .name, .semantic_tag} AS concept"


def attach_hierarchy(session, text, candidates, embedder, up=2, down=2, n=10):
    """후보마다 ancestors(up 홉), descendants(down 홉, 입력과 비슷한 순 최대 n개), descendants_total을 붙인다."""
    rows = session.run(HIERARCHY_QUERY.format(up=int(up), down=int(down)), ids=[c["id"] for c in candidates],
                       n=n, vector=embed([text], embedder)[0], property=EMBEDDERS[embedder]["property"]).data()
    by_id = {r["id"]: r for r in rows}
    for c in candidates:
        row = by_id[c["id"]]
        c["ancestors"], c["descendants"], c["descendants_total"] = row["ancestors"], row["descendants"], row["total"]


def apply_llm(session, text, candidates, provider, shuffle_seed=None, context="candidates"):
    """LLM이 고른 개념을 1위로 올린 점수(llm:<provider>)를 붙이고 LLM 응답을 반환한다.

    hierarchy 문맥에서 LLM이 후보 밖의 상위·하위 개념을 고르면 그 개념을 후보 목록에 추가한다.
    LLM 호출이 실패하면 벡터 1위를 그대로 둔다. shuffle_seed가 있으면 후보 순서를 섞어서
    보여준다 (순서 편향 확인용).
    """
    shown = list(candidates)
    if shuffle_seed is not None:
        random.Random(f"{shuffle_seed}:{text}").shuffle(shown)
    result = judge(provider, text, shown, context)
    chosen = result["selected"] or ranked(candidates, "vector")[0]["id"]
    if chosen not in {c["id"] for c in candidates}:
        concept = session.run(CONCEPT_QUERY, id=chosen).single()["concept"]
        candidates.append({**concept, "vector": -1.0, "via_hierarchy": True,
                           "matched": {"id": "-", "term": "(후보의 상위·하위 개념에서 선택)", "type": "-"},
                           "definition": "(벡터 검색 후보 밖, 계층에서 선택됨)"})
    for c in candidates:
        c[f"llm:{provider}"] = c["vector"] + (10.0 if c["id"] == chosen else 0.0)
    return result


def ranked(candidates, key):
    # 계층에서 추가된 개념은 일부 점수가 없으므로 최하위로 둔다
    return sorted(candidates, key=lambda c: c.get(key, -1.0), reverse=True)


def print_match(text, candidates, steps, top, llm_results=None):
    print(f"\n입력: {text}\n")
    print(f"{'순위':>4}  {'유사도':>6}  개념  ← 매칭된 용어   (벡터 검색 순위)")
    for i, c in enumerate(ranked(candidates, "vector")[:top], 1):
        print(f"{i:>4}  {c['vector']:>6.3f}  {c['id']} {c['name']} ({c['semantic_tag']})  ← {c['matched']['term']}")
    for step in steps:
        print(f"\n관계 보정: {step['action']}  {step['from']['name']} → {step['to']['name']}")
        for d in step["details"]:
            print(f"  {d['type']}: \"{d['child_term']}\" {d['child_sim']:.3f}  vs  "
                  f"\"{d['parent_term']}\" {d['parent_sim']:.3f}  (입력과의 유사도: 하위 vs 상위)")
    by_id = {c["id"]: c for c in candidates}
    for provider, r in (llm_results or {}).items():
        print(f"\nLLM 판단 ({provider}, {r['latency']:.1f}초):")
        if r["error"]:
            print(f"  오류: {r['error']} → 벡터 1위 사용")
            continue
        print(f"  선택: {r['selected']} {by_id[r['selected']]['name']}  [{r['match_type']}]")
        print(f"  입력 해석: {r['input_attributes']}")
        print(f"  이유: {r['reason']}")
    key = f"llm:{list(llm_results)[-1]}" if llm_results else "refined"
    best = ranked(candidates, key)[0]
    m = best["matched"]
    print(f"\n추천: concept {best['id']} {best['name']}")
    print(f"매칭 용어: description {m['id']} \"{m['term']}\" ({m['type']})")
    print(f"정의: {best['definition']}")


def evaluate(session, cases, k, langs, embedder, rerank, llms, shuffle_seed, context="candidates", up=2, down=2):
    methods = [("vector", f"① 벡터 검색 ({embedder})"), ("refined", "② + 관계 보정 (IS_A·속성)")]
    if rerank:
        methods += [("rerank_label", "③ 재순위 (이름·동의어)"), ("rerank_definition", "④ 재순위 (정의)")]
    methods += [(f"llm:{p}", f"{'⑤⑥⑦⑧'[i]} + LLM {p}") for i, p in enumerate(llms)]
    hits = {m: 0 for m, _ in methods}
    rr = {m: 0.0 for m, _ in methods}
    llm_stats = {p: {"latency": 0.0, "errors": 0} for p in llms}
    recall = expanded_recall = 0
    print(f"{'입력':<14}{'정답':<26}" + "".join(f"{label.split()[0]:<28}" for _, label in methods))
    for case in cases:
        candidates, _ = match(session, case["input"], k, langs, embedder, rerank, refine=True)
        expected = case["expected"]
        recall += any(c["id"] == expected for c in candidates)
        if context == "hierarchy":
            attach_hierarchy(session, case["input"], candidates, embedder, up, down)
            expanded_recall += expected in allowed_ids(candidates, context)
        for p in llms:
            r = apply_llm(session, case["input"], candidates, p, shuffle_seed, context)
            llm_stats[p]["latency"] += r["latency"]
            llm_stats[p]["errors"] += r["error"] is not None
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
    if context == "hierarchy":
        print(f"확장 재현율 (정답이 후보 또는 후보의 상위 {up}홉·하위 {down}홉 개념에 있음): {expanded_recall}/{n}")
    print(f"LLM 문맥: {context}" + (f" (상위 {up}홉, 하위 {down}홉)" if context == "hierarchy" else ""))
    for m, label in methods:
        print(f"{label:<32} Top-1 {hits[m]:>2}/{n} ({hits[m] / n:.0%})   MRR {rr[m] / n:.3f}")
    for p, s in llm_stats.items():
        print(f"  LLM {p}: 평균 {s['latency'] / n:.1f}초/건, 오류 {s['errors']}건 (오류 시 벡터 1위 사용)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("text", nargs="?", help="매핑할 입력 용어")
    parser.add_argument("--eval", help="평가 파일 (yaml: [{input, expected}])")
    parser.add_argument("-k", type=int, default=10, help="벡터 검색 후보 수")
    parser.add_argument("--top", type=int, default=5, help="출력할 순위 수")
    parser.add_argument("--lang", default="en,ko", help="검색할 용어 언어 (예: en 또는 en,ko)")
    parser.add_argument("--embedder", default=DEFAULT_EMBEDDER, choices=list(EMBEDDERS), help="후보 검색 임베딩 모델")
    parser.add_argument("--rerank", action="store_true", help="평가 시 bge-reranker 점수도 비교")
    parser.add_argument("--refine", action="store_true", help="관계 보정 적용 (실험적)")
    parser.add_argument("--llm", action="append", default=[],
                        help="LLM 판단 추가, 여러 번 지정 가능 (예: ollama:qwen3:14b, claude:claude-opus-5-5)")
    parser.add_argument("--shuffle", type=int, help="LLM에 보여줄 후보 순서를 이 시드로 섞음 (순서 편향 확인)")
    parser.add_argument("--context", default="candidates", choices=CONTEXTS,
                        help="LLM에 보여줄 정보: candidates(후보끼리 관계) / hierarchy(각 후보의 상위·하위 개념)")
    parser.add_argument("--up", type=int, default=2, help="hierarchy: 상위 개념을 몇 홉까지 볼지")
    parser.add_argument("--down", type=int, default=2, help="hierarchy: 하위 개념을 몇 홉까지 볼지 (최대 10개)")
    args = parser.parse_args()
    if bool(args.text) == bool(args.eval):
        parser.error("입력 용어나 --eval 중 하나만 지정하세요 (옵션이 한 덩어리로 넘어오면 입력 용어로 오인됨)")
    langs = tuple(args.lang.split(","))

    with get_driver() as driver, driver.session() as session:
        if args.eval:
            cases = yaml.safe_load((ROOT / args.eval).read_text(encoding="utf-8"))
            evaluate(session, cases, args.k, langs, args.embedder, args.rerank, args.llm, args.shuffle,
                     args.context, args.up, args.down)
        else:
            candidates, steps = match(session, args.text, args.k, langs, args.embedder, refine=args.refine)
            if args.context == "hierarchy":
                attach_hierarchy(session, args.text, candidates, args.embedder, args.up, args.down)
            llm_results = {p: apply_llm(session, args.text, candidates, p, args.shuffle, args.context)
                           for p in args.llm}
            print_match(args.text, candidates, steps, args.top, llm_results)


if __name__ == "__main__":
    main()
