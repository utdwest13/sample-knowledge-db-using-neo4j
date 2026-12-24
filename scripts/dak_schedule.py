"""TB DAK의 추적 검사 일정표(TB.D14.S)를 그래프에 넣는다.

일정표는 판단표와 형식이 다르다. 한 줄이 검사 하나이고, 언제 시작해 언제까지 해야 하는지를 식으로 적는다.

  (:Schedule {id:'TB.D14.S'})                      일정표. (:Activity)-[:TRIGGER]->(:Schedule)은 dak_workflow.py가 잇는다
  (:ScheduleItem)-[:PART_OF]->(:Schedule)          일정 하나 (원본의 한 줄, "Service")
  (:ScheduleItem)-[:VALUE]->(:Finding)             이 일정이 적용되는 치료 레지멘
  (:ScheduleItem)-[:ATTRIBUTE]->(:Observable)      식이 보는 항목. 식에 적힌 이름이 사전의 항목 이름과 같은 것만 잇는다

식(시작 조건, 기준일, 기한, 완료 등)은 나누지 않고 원문 그대로 속성에 둔다. 이름이 사전과 맞지 않는 말은 unmatched에 남긴다.
기준일(Trigger date), 기한(Due date)은 일정표 안에서만 쓰는 말이라 unmatched에 넣지 않는다.
이 스크립트가 만든 노드는 example이 'tb-dak-schedule'이다.

사용법:
  python scripts/dak_schedule.py load    # dak_dictionary.py 다음, dak_workflow.py load 앞에 실행
"""

import re
import sys

from dak_decision_table import LOGIC_XLSX, SOURCE_ID, match_key, norm, norm_lines

TAG = "tb-dak-schedule"
SHEET = "TB.D14.S"
FIELDS = {"Service name": "display", "Service description": "description", "Trigger event": "trigger_event",
          "Trigger date": "trigger_date", "Create condition": "create_condition", "Due date": "due_date",
          "Overdue": "overdue", "Expiration": "expiration", "Completion": "completion",
          "Potential risks and alternative schedules": "risks", "Comments": "comments", "Reference(s)": "reference"}
OWN_WORDS = {"trigger date", "triger date", "due date"}  # 일정표 안에서만 쓰는 말 (원본 오타 포함)


def read_schedule():
    import warnings

    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ws = next(w for w in openpyxl.load_workbook(LOGIC_XLSX) if w.title.startswith(SHEET))
    cells = {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None}
    for area in ws.merged_cells.ranges:  # 세로로 합친 칸은 그 줄 모두의 값이다
        if area.min_row != area.max_row:
            for row in range(area.min_row, area.max_row + 1):
                cells[row, area.min_col] = cells.get((area.min_row, area.min_col))
    header_at = next(r for r in range(1, ws.max_row) if norm(cells.get((r, 1), "")) == "Service name")
    column = {c: FIELDS[norm(cells[header_at, c])] for c in range(1, ws.max_column + 1) if (header_at, c) in cells}
    trigger = next(norm(cells[r, 2]) for r in range(1, header_at) if norm(cells.get((r, 1), "")) == "Trigger")
    items, title, note = [], None, None
    for r in range(header_at + 1, ws.max_row + 1):
        row = {name: norm_lines(cells[r, c]) for c, name in column.items() if cells.get((r, c)) is not None}
        if "display" not in row:
            continue
        if "trigger_event" not in row:  # 묶음의 제목 줄과 그 아래 설명 줄
            title, note = (title, row["display"]) if title and note is None else (row["display"], None)
            continue
        items.append({"id": f"{SHEET}.{len(items) + 1:02d}", "order": len(items) + 1, "group": title, "group_note": note, **row})
        # 다음 제목 줄이 오면 새 묶음이 시작된다
        following = {column[c] for c in column if cells.get((r + 1, c)) is not None}
        if "trigger_event" not in following:
            title = note = None
    return trigger, items


def main():
    from snomed_common import get_driver

    if sys.argv[1:] != ["load"]:
        raise SystemExit(__doc__)
    trigger, items = read_schedule()
    with get_driver() as driver, driver.session() as session:
        names = {match_key(r["name"]): r["id"] for r in session.run(
            "MATCH (o:Observable) RETURN o.id AS id, o.display AS name")}
        regimens = {match_key(r["name"]): r["id"] for r in session.run(
            "MATCH (:Observable {display:'TB treatment regimen'})-[:HAS_OPTION]->(f) RETURN f.id AS id, f.display AS name")}
        for item in items:
            listed = re.match(r'"TB treatment regimen" in "([^"]+)"', item["trigger_event"])
            if not listed:
                raise SystemExit(f"{item['id']}: 레지멘을 읽지 못함 {item['trigger_event']!r}")
            item["regimens"] = [regimens[match_key(n)] for n in listed[1].split(", ")]
            said = []
            for field in ("trigger_event", "trigger_date", "completion"):
                said += re.findall(r'"([^"]+)"(?=\s*(?:=|≥|in\b|is\b|\+|−|-|and\b|$|\)|ELSE))', item[field])
            values = {match_key(v) for v in re.findall(r'\bin "([^"]+)"', " ".join(item[f] for f in FIELDS.values() if f in item))}
            said = sorted({norm(n) for n in said if match_key(n) not in values and match_key(n) not in OWN_WORDS})
            item["items"] = [names[match_key(n)] for n in said if match_key(n) in names]
            item["unmatched"] = [n for n in said if match_key(n) not in names]
        session.run("MATCH (n {example:$tag}) DETACH DELETE n", tag=TAG).consume()
        session.run("""
            CREATE (s:Schedule {id:$id, trigger:$trigger, status:'초안', example:$tag})
            WITH s MATCH (src:Source {id:$source}) CREATE (s)-[:DERIVED_FROM]->(src)
            WITH s UNWIND $items AS i
            CREATE (x:ScheduleItem {id:i.id, status:'초안', example:$tag})-[:PART_OF]->(s)
            SET x += i.props
            WITH x, i
            CALL (x, i) { UNWIND i.items AS o MATCH (d:Observable {id:o}) CREATE (x)-[:ATTRIBUTE]->(d) }
            CALL (x, i) { UNWIND i.regimens AS v MATCH (f:Finding {id:v}) CREATE (x)-[:VALUE]->(f) }""",
                    id=SHEET, trigger=trigger, source=SOURCE_ID, tag=TAG,
                    items=[{"id": i["id"], "items": i["items"], "regimens": i["regimens"],
                            "props": {k: v for k, v in i.items() if k not in ("id", "items", "regimens")}} for i in items]).consume()
        got = session.run("""MATCH (x:ScheduleItem) RETURN count(x) AS n, sum(COUNT {(x)-[:ATTRIBUTE]->()}) AS a,
                             sum(COUNT {(x)-[:VALUE]->()}) AS v""").single()
    want = (len(items), sum(len(i["items"]) for i in items), sum(len(i["regimens"]) for i in items))
    if tuple(got) != want:
        raise SystemExit(f"검증 실패: 그래프 {tuple(got)}, 원본 {want}")
    print(f"일정 {want[0]}개, 보는 항목 {want[1]}개, 레지멘 {want[2]}개를 이었습니다. "
          f"사전의 항목 이름과 맞지 않는 말: {sorted({n for i in items for n in i['unmatched']})}")


if __name__ == "__main__":
    main()
