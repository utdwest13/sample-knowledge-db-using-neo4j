"""TB DAK 데이터 사전에서 판단표의 조건·행위가 쓰지 않는 항목을 그래프에 넣는다.

판단표가 쓰는 항목은 dak_decision_table.py load가 넣는다. 여기서는 활동에서 기록하지만 판단표에는 나오지 않는 항목
(생년월일, 키, 치료 시작일 등)을 같은 모양으로 넣는다: (:Class:Observable)-[:HAS_OPTION]->(:Class:Finding),
이름은 Term, 표준 코드(SNOMED CT, LOINC)는 SAME_AS. 생기는 활동(PRODUCES)은 dak_workflow.py load가 잇는다.
사전에 활동이 적혀 있지 않은 항목(기관·지역 설정값)은 넣지 않는다.

이 스크립트가 만든 노드는 example이 'tb-dak-dict'다. 지울 때: MATCH (n {example:'tb-dak-dict'}) DETACH DELETE n
넣는 순서: dak_decision_table.py load --table all --reset → dak_dictionary.py → dak_schedule.py → dak_workflow.py load

사용법:
  python scripts/dak_dictionary.py load
"""

import sys

from dak_decision_table import CODE_QUERY, EXAMPLE_TAG, code_rows, dictionary_items
from dak_workflow import item_activities

TAG = "tb-dak-dict"


def main():
    from snomed_common import get_driver

    if sys.argv[1:] != ["load"]:
        raise SystemExit(__doc__)
    activities, items = item_activities(), {}
    for item in dictionary_items():  # 같은 항목이 여러 시트에 나오면 처음 것
        items.setdefault(item["id"], item)
    with get_driver() as driver, driver.session() as session:
        session.run("MATCH (n {example:$tag}) DETACH DELETE n", tag=TAG).consume()
        have = {r["id"] for r in session.run("MATCH (o:Observable {example:$tag}) RETURN o.id AS id", tag=EXAMPLE_TAG)}
        if not have:
            raise SystemExit("판단표를 먼저 넣으세요: dak_decision_table.py load --table all --reset")
        rest = [i for i in items.values() if i["id"] not in have and activities.get(i["id"])]
        skipped = [i["label"] for i in items.values() if i["id"] not in have and not activities.get(i["id"])]
        options = [{**o, "item": i["id"]} for i in rest for o in i["options"]]
        session.run("""
            UNWIND $items AS i
            CREATE (d:Class:Observable {id:i.id, display:i.label, definition:i.definition, data_type:i.data_type,
                    multiple:i.multiple, calculation:i.calculation, derived:false, status:'초안', example:$tag})
            CREATE (:Term {id:'T-' + i.id + '-1', text:i.label, lang:'en', type:'preferred', status:'검토됨', example:$tag})
                   -[:DESCRIBES]->(d)""", items=rest, tag=TAG).consume()
        session.run("""
            UNWIND $options AS o
            MATCH (d:Observable {id:o.item})
            CREATE (d)-[:HAS_OPTION]->(f:Class:Finding {id:o.id, display:o.label, definition:o.definition, status:'초안', example:$tag})
            CREATE (:Term {id:'T-' + o.id, text:o.label, lang:'en', type:'preferred', example:$tag})-[:DESCRIBES]->(f)""",
                    options=options, tag=TAG).consume()
        codes = code_rows(rest, options)
        session.run(CODE_QUERY, codes=codes, tag=TAG).consume()
        n = session.run("""MATCH (o:Observable {example:$tag}) OPTIONAL MATCH (o)-[:HAS_OPTION]->(f)
                           RETURN count(DISTINCT o) AS items, count(f) AS options""", tag=TAG).single()
    if (n["items"], n["options"]) != (len(rest), len(options)):
        raise SystemExit(f"검증 실패: 항목 {n['items']}/{len(rest)}, 선택지 {n['options']}/{len(options)}")
    print(f"항목 {len(rest)}개, 선택지 {len(options)}개, 표준 코드 연결 {len(codes)}개를 넣었습니다. "
          f"넣지 않은 항목(활동이 없음): {', '.join(skipped)}")


if __name__ == "__main__":
    main()
