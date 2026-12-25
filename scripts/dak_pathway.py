"""환자 한 명의 값을 들고 TB DAK의 업무 과정을 따라가며, 닿은 활동의 판단표를 평가한다 (경로 진행기). LLM을 쓰지 않는다.

표 하나의 평가는 dak_decision_table.evaluate가 한다. 여기서는 과정을 따라가는 일만 한다.
길은 그래프의 과정(dak_workflow.py가 넣은 것)으로만 정한다. 임상 해석으로 순서를 정하지 않는다.

  - 순서: (:Activity)-[:NEXT]->(:Activity)를 따라간다.
  - 판단: 활동에 (:Activity)-[:TRIGGER]->(:DecisionTable)이 있으면 그 표를 지금까지의 값으로 평가한다.
  - 분기: 의료진이 정한다. 답(answers)이 주어진 분기만 지나가고, 답이 없으면 거기서 멈춰 질문과 선택지를 돌려준다.
    표가 정한 값으로 분기를 대신 고르지 않는다. 선택지마다 그 분기 안에서 하나뿐인 선택값(choice)이 있어, 그것을 답으로
    주면 언제나 길 하나가 정해진다. 답의 글(when)이나 다음 활동 ID도 받지만, 나가는 순서 둘 이상에 맞으면 멈춘다
    (TB.A9.G는 같은 글의 순서가 여럿이고 같은 활동으로 가는 순서도 둘이다).
  - 병렬 분기는 나가는 길을 모두 간다. 하위 과정은 안으로 들어가며, 묶음은 안의 활동을 모두 거친다.
  - 이미 지난 활동으로 돌아오면(되풀이, 합류) 그 길은 거기서 그친다.
  - 일정표를 쓰는 활동(TB.D14)은 평가하지 않고 지났다는 것만 알린다(schedules). 판단 활동인데 판단표도 일정표도
    이어져 있지 않으면 멈춘다. 도착지가 미확정인 순서(NEXT.unconfirmed)를 지나면 unconfirmed에 적는다.

표가 정한 값(Set)은 환자 값에 더해 뒤의 표로 넘긴다. 입력으로 받은 값은 덮어쓰지 않고, 어긋나면 conflicts에 적는다.
후보 중에서 고르는 값(선별 알고리즘, 레지멘)은 사람이 골라 입력에 넣어야 뒤의 표가 진행된다.

사용법 (Neo4j에 표와 과정이 적재돼 있어야 한다):
  python scripts/dak_pathway.py run --start TB.B1 --case '{"Risk group": "PLHIV", "Age": 30}'
  python scripts/dak_pathway.py run --start TB.B1 --case '{...}' --answers '{"TB.B2.G": "Consent given"}' --json
  python scripts/dak_pathway.py run --cases data/tb_dak/pathway_cases.json
      # [{name, start, case, answers?, expect?, expect_stopped?}]
      # answers는 {"분기 ID": 선택지의 choice}. 답의 글(when)이나 다음 활동 ID도 받는다 (순서 하나에만 맞을 때)
      # expect는 {"표 ID": "적용" | "정보 부족" | "해당 없음"}이며 거쳐 간 표 전체와 견준다. expect_stopped는 멈춘 분기 ID 목록
"""

import argparse
import json
from collections import Counter, defaultdict, deque
from pathlib import Path

from dak_decision_table import evaluate, key, table_from_graph
from dak_workflow import CONTAINERS, DECISION, END, GATEWAY, PARALLEL, START, TAG

INPUT = "입력"


def load_graph():
    """표 전체, 과정의 활동과 순서, 활동이 쓰는 표를 그래프에서 읽는다."""
    from snomed_common import get_driver

    with get_driver() as driver, driver.session() as session:
        table_ids = [r["id"] for r in session.run("MATCH (t:DecisionTable) RETURN t.id AS id ORDER BY t.id")]
        nodes = {r["n"]["id"]: {**r["n"], "parent": r["parent"]} for r in session.run(
            "MATCH (n:Activity {example:$tag})-[:PART_OF]->(p) RETURN properties(n) AS n, p.id AS parent", tag=TAG).data()}
        flows = session.run("MATCH (a:Activity {example:$tag})-[x:NEXT]->(b:Activity) "
                            "RETURN a.id AS `from`, b.id AS to, x.when AS when, coalesce(x.unconfirmed, false) AS unconfirmed "
                            "ORDER BY a.id, b.id", tag=TAG).data()
        table_of = {r["activity"]: r["table"] for r in session.run(
            "MATCH (a:Activity)-[:TRIGGER]->(t:DecisionTable) RETURN a.id AS activity, t.id AS table")}
        schedule_of = {r["activity"]: r["schedule"] for r in session.run(
            "MATCH (a:Activity)-[:TRIGGER]->(t:Schedule) RETURN a.id AS activity, t.id AS schedule")}
    if not table_ids:
        raise SystemExit("그래프에 판단표가 없습니다. 먼저 dak_decision_table.py load --table all을 실행하세요.")
    if not nodes:
        raise SystemExit("그래프에 과정이 없습니다. 먼저 dak_workflow.py load를 실행하세요.")
    unlinked(nodes, table_of, schedule_of)
    tables = {table_id: table_from_graph(table_id) for table_id in table_ids}
    return tables, nodes, flows, {**table_of, **schedule_of}


def unlinked(nodes, table_of, schedule_of=()):
    """판단 활동인데 판단표도 일정표도 이어져 있지 않으면 멈춘다. 판단표만 다시 넣으면(--reset) TRIGGER가 지워진다."""
    lost = sorted(i for i, n in nodes.items() if n["kind"] == DECISION and i not in table_of and i not in schedule_of)
    if lost:
        raise SystemExit(f"판단 활동에 판단표가 이어져 있지 않습니다: {', '.join(lost)}. "
                         "판단표를 다시 넣은 뒤에는 dak_schedule.py load와 dak_workflow.py load를 다시 실행하세요.")


def to_state(tables, case):
    """상황 값의 이름(항목 ID, 영어 이름, Term)을 항목 ID로 바꾼다. 어느 표도 쓰지 않는 항목은 오류로 알린다."""
    by_name = {}
    for table in tables.values():
        for de in table["data_elements"]:
            for name in [de["id"], de["display"]] + [t["text"] for t in de.get("terms") or []]:
                by_name[key(name)] = de["id"]
    state = {}
    for name, value in case.items():
        if key(name) not in by_name:
            raise SystemExit(f"알 수 없는 항목: {name!r}")
        if value is not None:
            state[by_name[key(name)]] = value
    return state


def transitions(outs):
    """분기에서 나가는 순서마다 그 분기 안에서 하나뿐인 선택값(choice)을 붙인다.

    답의 글(when)이 그 분기에서 하나뿐이면 그 글, 아니면 도착지가 하나뿐이면 도착지 ID, 둘 다 겹치면 "글 -> 도착지"다.
    """
    whens, targets = Counter(f["when"] for f in outs), Counter(f["to"] for f in outs)

    def choice(flow):
        if flow["when"] is not None and whens[flow["when"]] == 1:
            return flow["when"]
        return flow["to"] if targets[flow["to"]] == 1 else f"{flow['when']} -> {flow['to']}"

    return [{**flow, "choice": choice(flow)} for flow in outs]


def pick(outs, answer):
    """답에 맞는 순서들. 하나일 때만 분기를 지나간다. 경로 실행과 미리 보기(dak_tools)가 함께 쓴다.

    choice와 같은 순서가 있으면 그것만 본다. 없으면 답의 글(when)이나 도착지가 같은 순서를 모두 돌려준다.
    """
    if answer is None:
        return []
    marked = transitions(outs)
    return [f for f in marked if f["choice"] == answer] or [f for f in marked if answer in (f["when"], f["to"])]


def same(a, b):
    as_set = lambda v: {key(str(x)) for x in (v if isinstance(v, list) else [v])}
    return as_set(a) == as_set(b)


def run(tables, nodes, flows, table_of, case, start, answers=None):
    """start(활동 ID)에서 과정을 따라간다. 지난 활동(path), 평가한 표(steps), 멈춘 분기(stopped_at)를 돌려준다."""
    answers = answers or {}
    unknown = [a for a in [start, *answers] if a not in nodes]
    if unknown:
        raise SystemExit(f"과정에 없는 활동: {unknown}")
    state = to_state(tables, case)
    origin = {element: INPUT for element in state}
    labels = {de["id"]: de["display"] for table in tables.values() for de in table["data_elements"]}
    elements = {table_id: [de["id"] for de in table["data_elements"]] for table_id, table in tables.items()}
    outgoing, children = defaultdict(list), defaultdict(list)
    for flow in flows:
        outgoing[flow["from"]].append(flow)
    for node in nodes.values():
        children[node["parent"]].append(node["id"])

    path, steps, stopped, ended, conflicts, schedules, unconfirmed = [], [], [], [], [], [], []
    seen, queue = set(), deque([start])

    def take(taken):
        """지나가는 순서들의 도착지를 돌려준다. 도착지가 원본만으로 정해지지 않은 순서(unconfirmed)는 적어 둔다."""
        for f in taken:
            item = {"from": f["from"], "to": f["to"], "when": f["when"]}
            if f.get("unconfirmed") and item not in unconfirmed:
                unconfirmed.append(item)
        return [f["to"] for f in taken]

    def judge(node_id):
        table_id = table_of.get(node_id)
        if table_id is None:  # 연결이 끊긴 판단 활동을 조용히 지나가지 않는다
            raise SystemExit(f"판단 활동 {node_id}에 판단표가 이어져 있지 않습니다. dak_workflow.py load를 다시 실행하세요.")
        if table_id not in tables:  # 일정표. 날짜 계산식이 글로만 있어 평가하지 않고, 지났다는 것만 알린다
            schedules.append({"schedule": table_id, "activity": node_id, "title": nodes[node_id]["display"]})
            return
        result = evaluate(tables[table_id], {e: state[e] for e in elements[table_id] if e in state})
        steps.append({"table": table_id, "activity": node_id, "title": nodes[node_id]["display"], **result})
        for rule in result["rules"]:
            for item in rule["sets"]:
                element, value = item["attribute_id"], item["value"]
                if value in (None, ""):
                    continue
                if element not in state:
                    state[element], origin[element] = value, rule["id"]
                elif not same(state[element], value):
                    conflicts.append({"attribute": item["attribute"], "kept": state[element], "kept_from": origin[element],
                                      "ignored": value, "ignored_from": rule["id"]})

    def visit(node_id):
        """활동 하나를 지나고, 이어서 갈 활동들을 돌려준다."""
        node, outs = nodes[node_id], outgoing[node_id]
        kind = node["kind"]
        path.append({"id": node_id, "kind": kind, "name": node["display"]})
        if kind == GATEWAY:
            options = [{"choice": f["choice"], "answer": f["when"], "to": f["to"], "to_name": nodes[f["to"]]["display"]}
                       for f in transitions(outs)]
            answer = answers.get(node_id)
            chosen = pick(outs, answer)
            if len(chosen) != 1:  # 답이 없거나, 같은 답으로 나가는 길이 여럿이거나, 선택지에 없는 답
                stopped.append({"gateway": node_id, "question": node["display"], "answer": answer, "options": options})
                return []
            path[-1]["answer"] = chosen[0]["when"]
            return take(chosen)
        if kind == DECISION:
            judge(node_id)
        if kind in CONTAINERS:
            if node["ordered"]:
                return [c for c in children[node_id] if nodes[c]["kind"] == START]
            for child in sorted(children[node_id]):  # 묶음이면 안의 활동을 모두 거친 뒤 묶음 다음으로 간다
                if child not in seen:
                    seen.add(child)
                    visit(child)
        if kind == END:
            if node["parent"] in nodes:  # 하위 과정의 끝이면 하위 과정 다음으로
                return take(outgoing[node["parent"]])
            ended.append(node_id)
        return take(outs)

    while queue:
        node_id = queue.popleft()
        if node_id in seen:
            continue
        seen.add(node_id)
        queue.extend(visit(node_id))

    selections = [{"table": s["table"], "rule": rule["id"], "attribute": choice["attribute"], "candidates": choice["candidates"]}
                  for s in steps for rule in s["rules"] for choice in rule["choices"] if "chosen" not in choice]
    return {
        "path": path,
        "steps": steps,
        "schedules": schedules,
        "unconfirmed": unconfirmed,
        "stopped_at": stopped,
        "ended": ended,
        "derived": [{"attribute": labels[e], "value": state[e], "from": origin[e]} for e in state if origin[e] != INPUT],
        "needs": {
            "missing": [{"table": s["table"], "attributes": s["missing"]} for s in steps if s["missing"]],
            "selections": selections,
        },
        "conflicts": conflicts,
    }


def short(text, width=160):
    text = " ".join(str(text or "").split())
    return text if len(text) <= width else text[:width - 1] + "…"


def print_run(outcome):
    by_activity = {s["activity"]: s for s in outcome["steps"]}
    for node in outcome["path"]:
        if node["kind"] in (START, END, PARALLEL):
            continue
        mark = f"  → {node['answer']}" if "answer" in node else ""
        print(f"[{node['kind']}] {node['id']}  {node['name']}{mark}")
        for item in outcome["schedules"]:
            if item["activity"] == node["id"]:
                print(f"     {item['schedule']} → 일정표 (평가하지 않음)")
        step = by_activity.get(node["id"])
        if not step:
            continue
        print(f"     {step['table']} → {step['status']}")
        for rule in step["rules"]:
            print(f"     확정 {rule['id']}: {short(rule['action_text'])}")
            for item in rule["sets"]:
                print(f"       값 지정: {item['attribute']} = {item['value']}")
            for choice in rule["choices"]:
                picked = (f"고른 값 {choice['chosen']}" + ("" if choice["chosen_in_candidates"] else " (후보에 없음)")
                          if "chosen" in choice else "아직 고르지 않음")
                print(f"       후보 {len(choice['candidates'])}개 ({choice['attribute']}): {picked}")
            for condition in rule.get("met_by_absence", []):
                print(f"       값이 없어서 맞은 조건: {condition['display']}")
        if step["candidate_rules"]:
            print(f"     후보 규칙 {len(step['candidate_rules'])}개: "
                  f"{', '.join(r['id'].split('.')[-1] for r in step['candidate_rules'])}")
        if step["missing"]:
            print(f"     필요한 정보: {', '.join(step['missing'])}")
    for item in outcome["stopped_at"]:
        why = "" if item["answer"] is None else f" (받은 답 {item['answer']!r}로는 길이 하나로 정해지지 않음)"
        print(f"의료진이 정할 분기: {item['gateway']}  {item['question']}{why}")
        for option in item["options"]:
            choice = "" if option["choice"] in (option["answer"], option["to"]) else f"  (답으로 줄 값: {option['choice']!r})"
            print(f"     {option['answer']} → {option['to']}  {option['to_name']}{choice}")
    for item in outcome["unconfirmed"]:
        print(f"미확정인 순서를 지남: {item['from']} → {item['to']} (도착지가 원본만으로 정해지지 않음. 임상 확인 필요)")
    for item in outcome["ended"]:
        print(f"과정의 끝: {item}")
    for item in outcome["derived"]:
        print(f"표가 정한 값: {item['attribute']} = {item['value']} ({item['from']})")
    for item in outcome["needs"]["selections"]:
        print(f"사람이 고를 값: {item['attribute']} ({item['rule']}, 후보 {len(item['candidates'])}개)")
    for item in outcome["conflicts"]:
        print(f"값이 어긋남: {item['attribute']} = {item['kept']} ({item['kept_from']}) 유지, "
              f"{item['ignored']} ({item['ignored_from']}) 무시")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--case", help="상황 값 JSON (항목 ID 또는 이름: 값)")
    parser.add_argument("--answers", help='분기의 답 JSON {"분기 ID": 선택지의 choice (답의 글이나 다음 활동 ID도 받는다)}')
    parser.add_argument("--start", help="시작할 활동 ID (예: TB.A.start, TB.B1)")
    parser.add_argument("--cases", help="상황 목록 JSON 파일 [{name, start, case, answers?, expect?, expect_stopped?}]")
    parser.add_argument("--json", action="store_true", help="결과를 JSON으로 낸다")
    args = parser.parse_args()
    graph = load_graph()

    if args.cases:
        items, passed = json.loads(Path(args.cases).read_text()), 0
        for item in items:
            outcome = run(*graph, item["case"], item["start"], item.get("answers"))
            got = {s["table"]: s["status"] for s in outcome["steps"]}
            stopped = [s["gateway"] for s in outcome["stopped_at"]]
            ok = (("expect" not in item or got == item["expect"])
                  and ("expect_stopped" not in item or sorted(stopped) == sorted(item["expect_stopped"])))
            passed += ok
            print(f"[{'통과' if ok else '실패'}] {item['name']}: " + " → ".join(f"{t} {s}" for t, s in got.items())
                  + f" / 멈춘 분기: {', '.join(stopped) or '없음'}")
            if not ok:
                print(f"       기대: {item.get('expect')} / 멈춘 분기 {item.get('expect_stopped')}")
        print(f"{passed}/{len(items)} 통과")
        if passed != len(items):
            raise SystemExit(1)
    else:
        if not args.case or not args.start:
            raise SystemExit("--case와 --start가 필요합니다 (또는 --cases).")
        outcome = run(*graph, json.loads(args.case), args.start, json.loads(args.answers or "{}"))
        if args.json:
            print(json.dumps(outcome, ensure_ascii=False, indent=2))
        else:
            print_run(outcome)


if __name__ == "__main__":
    main()
