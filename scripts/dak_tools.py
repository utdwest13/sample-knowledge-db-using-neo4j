"""CDSS Agent가 TB Knowledge DB를 쓰는 도구 네 가지. LLM을 부르지 않는다. 도구의 정의(TOOLS)와 실행(call)만 있다.

판단은 코드가 한다. 어느 규칙이 적용되는지, 무엇이 부족한지, 다음 활동이 무엇인지는 도구의 결과에 들어 있다.
LLM은 의료진의 말을 항목과 값으로 옮기고, 결과를 규칙 ID와 원문 문구로 설명하고, 부족한 정보와 분기의 답을 묻는다.

  find_items      의료진의 말에 맞는 항목과 선택지를 찾는다 (이름, 정의, 선택지 이름에서 찾는다)
  evaluate_table  판단표 하나를 상황 값으로 평가한다 (dak_decision_table.evaluate)
  run_pathway     활동에서 시작해 과정을 따라가며 닿은 판단표를 평가한다 (dak_pathway.run)
  query_graph     그래프를 Cypher로 읽는다. 읽기만 된다
  get_patient     가상 환자의 기록을 읽는다: 항목으로 옮겨진 값(records)과 경과 기록지의 글(notes)
  suggest_position 값이 있는 항목을 기록하는 활동을 거꾸로 찾아, 과정의 어디까지 진행됐는지 제안한다

환자 기록은 두 부분이다. records는 검사, 처방, 측정처럼 구조화된 데이터를 항목으로 옮긴 것으로(옮기는 일은
코드와 Semantic Layer의 몫이고, PoC에서는 이미 옮겨진 가상 환자 파일을 읽는다) 판단표에 바로 넣을 수 있다.
notes는 글이라서 LLM이 읽어야 하며, 거기서 뽑은 값은 후보일 뿐이다. 의사가 확인한 뒤에만 case에 넣는다.
get_patient가 돌려주는 case에는 records의 값만 들어 있다. 실제 환자 기록은 여기에 두지 않는다.

도구는 실패해도 예외를 내지 않고 {"error": 글}을 돌려준다. LLM이 그 글을 읽고 입력을 고쳐 다시 부르게 하려는 것이다.
결과는 JSON으로 바꿀 수 있는 값이다. 후보 규칙은 많을 수 있어(표 하나에 300개까지) ID와 기다리는 조건만 돌려준다.

query_graph가 읽기만 하게 막는 방법은 둘이다. 하나만으로는 모자라서 둘 다 쓴다.
  1. 읽기 전용 트랜잭션으로 실행한다. 쓰기는 Neo4j가 거절한다.
  2. 프로시저 호출과 LOAD CSV를 실행 전에 거절한다 (허용 목록에 있는 것만 통과). 읽기 전용 트랜잭션 안에서도
     파일과 네트워크를 읽는 프로시저(apoc.load.* 등)는 실행되기 때문이다.
Neo4j Community에는 읽기 전용 계정이 없어, 계정 권한으로는 막지 못한다. 운영에서는 읽기 전용 계정을 따로 둔다.

사용법 (Neo4j에 표, 사전, 일정표, 과정이 적재돼 있어야 한다):
  python scripts/dak_tools.py list                      # 도구의 정의를 JSON으로 낸다
  python scripts/dak_tools.py call find_items '{"query": "body weight"}'
  python scripts/dak_tools.py call evaluate_table '{"table": "TB.E3.1.DT", "case": {"Age": 3}}'
  python scripts/dak_tools.py call run_pathway '{"start": "TB.B1", "case": {"Risk group": "Contacts"}}'
  python scripts/dak_tools.py call query_graph '{"cypher": "MATCH (t:DecisionTable) RETURN t.id, t.trigger"}'
  python scripts/dak_tools.py call get_patient '{"patient_id": "VP-01"}'
  python scripts/dak_tools.py call suggest_position '{"patient_id": "VP-01"}'
  python scripts/dak_tools.py check examples/tb_agent/scenarios.json   # 시나리오의 tool_checks를 실행해 기대와 견준다
"""

import argparse
import json
import os
import re
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path

import dak_pathway
from dak_decision_table import evaluate, key
from dak_workflow import CONTAINERS, DECISION, END, GATEWAY, PARALLEL, START

# 가상 환자 기록(JSON)이 있는 곳. 실제 환자 기록은 두지 않는다
PATIENT_DIR = Path(os.environ.get("TB_PATIENT_DIR") or Path(__file__).resolve().parent.parent / "examples" / "tb_agent" / "patients")
PATIENT_ID = re.compile(r"[A-Za-z0-9_-]+")

MAX_CANDIDATE_RULES = 20  # 후보 규칙은 이만큼만 돌려주고, 전체 개수를 따로 알린다
MAX_OPTIONS = 40  # 항목의 선택지는 이만큼까지 모두 돌려준다
MAX_AHEAD = 6  # 멈춘 곳 뒤의 판단표는 가까운 순서로 이만큼만 미리 본다
MAX_GATEWAYS_AHEAD = 3  # 미리 볼 때 지나가는 분기의 수. 더 먼 표는 어느 길로 갈지 몰라 필요한 값을 미리 묻기 이르다
MAX_ROWS = 100  # query_graph가 돌려주는 행의 상한
MAX_TEXT = 2000  # query_graph 결과에서 글 하나의 길이 상한
QUERY_TIMEOUT = 10  # 초

# query_graph가 받아 주는 프로시저. 그래프의 모양을 읽는 것뿐이다
ALLOWED_PROCEDURES = {"db.labels", "db.relationshiptypes", "db.propertykeys", "db.schema.visualization",
                      "db.schema.nodetypeproperties", "db.schema.reltypeproperties"}
# 함수로도 파일, 네트워크, 설정을 건드릴 수 있는 이름. 그래프를 읽는 데는 필요 없다
BLOCKED_NAMES = re.compile(r"\b(apoc|dbms|genai)\s*\.", flags=re.I)
PROCEDURE_CALL = re.compile(r"\bCALL\s+([A-Za-z_][\w.]*)", flags=re.I)  # CALL { ... }, CALL (x) { ... }는 걸리지 않는다
# 주석(// 줄 끝까지, /* */)과 글('...', "..."). 앞에서부터 먼저 시작한 것이 이긴다
CYPHER_TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*\"""", flags=re.S)
LOAD_CSV = re.compile(r"\bLOAD\s+CSV\b", flags=re.I)
# 조회가 시작할 수 있는 낱말. SHOW USERS처럼 읽기 전용이지만 그래프가 아닌 것을 보는 명령과 USE를 막는다
FIRST_WORDS = {"MATCH", "OPTIONAL", "WITH", "UNWIND", "RETURN", "CALL"}

VALUE_HINT = {  # case에 넣을 값의 꼴. 판단표가 조건으로 쓰는 항목에만 붙인다
    "Coding": "선택지의 label (multiple이 true면 목록)",
    "Boolean": "true 또는 false",
    "Quantity": "숫자 (단위는 항목 이름과 정의를 따른다. Age는 년)",
    "Date": "연도 숫자 (예: 2023). 판단표는 날짜에서 지난 햇수만 본다",
}


@lru_cache(maxsize=1)
def graph():
    """표와 과정을 그래프에서 한 번 읽어 둔다. 지식을 다시 넣었으면 reload()를 부른다."""
    return dak_pathway.load_graph()


def reload():
    graph.cache_clear()
    items.cache_clear()
    deciders.cache_clear()


# ---------------------------------------------------------------- 결과 줄이기


def slim_rule(rule):
    """확정된 규칙. 원문 문구(action_text, guidance)는 그대로 두고, 같은 내용을 되풀이하는 actions만 뺀다."""
    return {k: v for k, v in rule.items() if k != "actions"}


def slim_candidate(rule):
    """후보 규칙. 아직 적용된 것이 아니므로 ID와 기다리는 조건만 돌려준다."""
    slim = {"id": rule["id"], "waiting": [c["display"] for c in rule["waiting"]]}
    if rule.get("tentative"):
        slim["tentative"] = True  # First 정책: 앞선 후보가 모두 적용되지 않으면 이 규칙이 적용된다
    if rule.get("met_by_absence"):
        slim["met_by_absence"] = [c["display"] for c in rule["met_by_absence"]]
    return slim


def slim_result(result):
    """표 하나의 평가 결과(evaluate가 돌려준 것, 또는 경로의 steps 한 칸)를 줄인다."""
    candidates = result["candidate_rules"]
    slim = {**result, "rules": [slim_rule(r) for r in result["rules"]],
            "candidate_rules": [slim_candidate(r) for r in candidates[:MAX_CANDIDATE_RULES]],
            "candidate_rule_count": len(candidates)}
    if len(candidates) > MAX_CANDIDATE_RULES:
        slim["candidate_rules_note"] = (f"후보 규칙 {len(candidates)}개 중 앞의 {MAX_CANDIDATE_RULES}개만 담았습니다. "
                                        "missing의 항목을 채우면 후보가 줄어듭니다.")
    return slim


# ---------------------------------------------------------------- 도구: 항목 찾기

ITEMS_QUERY = """
MATCH (o:Observable)
CALL (o) { OPTIONAL MATCH (o)-[:HAS_OPTION]->(f:Finding) WITH f ORDER BY f.id
           RETURN [x IN collect(f {.id, label: f.display}) WHERE x.id IS NOT NULL] AS options }
CALL (o) { OPTIONAL MATCH (t:Term)-[:DESCRIBES]->(o) RETURN collect(DISTINCT t.text) AS terms }
CALL (o) { OPTIONAL MATCH (o)<-[:ATTRIBUTE]-(:RuleCondition)<-[:CONDITION]-(:Rule)-[:PART_OF]->(t:DecisionTable)
           WITH DISTINCT t ORDER BY t.id RETURN collect(t.id) AS condition_in }
CALL (o) { OPTIONAL MATCH (o)<-[:OBJECT]-(a:RuleAction)<-[:ACTION]-(:Rule)-[:PART_OF]->(t:DecisionTable)
           WHERE (a)-[:ACTION_TYPE]->(:Action)
           WITH DISTINCT t ORDER BY t.id RETURN collect(t.id) AS decided_in }
CALL (o) { OPTIONAL MATCH (a:Activity)-[:PRODUCES]->(o) WITH DISTINCT a ORDER BY a.id RETURN collect(a.id) AS produced_by }
RETURN o.id AS id, o.display AS display, o.data_type AS data_type, coalesce(o.multiple, false) AS multiple,
       coalesce(o.derived, false) AS derived, o.definition AS definition, o.calculation AS calculation,
       options, terms, condition_in, decided_in, produced_by
ORDER BY o.id
"""


@lru_cache(maxsize=1)
def items():
    from snomed_common import get_driver

    with get_driver() as driver, driver.session() as session:
        return session.run(ITEMS_QUERY).data()


def words(text):
    return re.findall(r"[a-z0-9가-힣]+", str(text or "").lower())


def within(term, vocabulary):
    """낱말이 낱말 모음에 있는가. 네 글자 이상이면 앞부분이 같은 것도 친다 (contact와 contacts, regimen과 regimens)."""
    return term in vocabulary or (len(term) >= 4 and any(
        len(w) >= 4 and (w.startswith(term) or term.startswith(w)) for w in vocabulary))


def find_items(query, limit=10):
    """말(영어 낱말)에 맞는 항목을 찾는다. 항목 이름과 ID에 맞으면 높게, 선택지 이름, 정의 순으로 낮게 친다."""
    if not isinstance(query, str) or not words(query):
        return {"error": "query에 찾을 낱말을 넣으세요 (예: 'body weight', 'HIV status')."}
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        return {"error": "limit은 1 이상의 정수입니다."}
    terms, found = list(dict.fromkeys(words(query))), []
    for item in items():
        names = set(words(item["display"])) | {w for t in item["terms"] for w in words(t)}
        defined = set(words(item["definition"]))
        hit_options = [o for o in item["options"] if any(within(t, set(words(o["label"]))) for t in terms)]
        option_words = {w for o in hit_options for w in words(o["label"])}
        exact = key(query) in (key(item["id"]), key(item["display"]))  # 항목의 ID나 이름이 통째로 맞음
        exact_option = any(key(query) in (key(o["id"]), key(o["label"])) for o in item["options"])
        score = 100 * exact + 50 * exact_option + sum(3 * within(t, names) + 2 * within(t, option_words) + within(t, defined) for t in terms)
        matched = sum(within(t, names) or within(t, option_words) or within(t, defined) for t in terms)
        if not exact and not exact_option and not matched:
            continue
        options = item["options"]
        entry = {
            "id": item["id"], "display": item["display"], "data_type": item["data_type"], "multiple": item["multiple"],
            # 판단표가 쓰는 항목만 evaluate_table과 run_pathway의 case에 넣을 수 있다
            "usable_in_case": bool(item["condition_in"] or item["decided_in"]),
            "condition_in": item["condition_in"], "decided_in": item["decided_in"], "produced_by": item["produced_by"],
            "definition": item["definition"],
        }
        if entry["usable_in_case"] and item["data_type"] in VALUE_HINT:
            entry["value"] = VALUE_HINT[item["data_type"]]
        if item["derived"]:
            entry["derived"] = True  # 다른 값에서 계산하는 항목. 계산식은 글로만 있다
        if item["calculation"]:
            entry["calculation"] = item["calculation"]
        if len(options) <= MAX_OPTIONS:
            entry["options"] = [o["label"] for o in options]
        else:
            entry["options"] = [o["label"] for o in hit_options[:MAX_OPTIONS]]
            entry["options_note"] = f"선택지 {len(options)}개 중 낱말이 맞은 것만 담았습니다."
        if hit_options:
            entry["matched_options"] = [o["label"] for o in hit_options[:MAX_OPTIONS]]
        found.append((-score, -matched, item["id"], entry))
    found.sort(key=lambda x: x[:3])
    if found and found[0][0] <= -100:  # 항목의 ID나 이름이 통째로 맞은 것이 있으면 그것만 돌려준다
        found = [f for f in found if f[0] <= -100]
    return {"query": query, "count": len(found), "items": [entry for *_, entry in found[:limit]]}


# ---------------------------------------------------------------- 도구: 판단표 평가, 경로 실행


def evaluate_table(table, case):
    tables = graph()[0]
    if table not in tables:
        return {"error": f"판단표 {table!r}가 없습니다. 있는 판단표: {sorted(tables)}"}
    if not isinstance(case, dict):
        return {"error": "case는 {항목 이름 또는 ID: 값} 꼴의 객체입니다."}
    return {"table": table, "hit_policy": tables[table]["hit_policy"], **slim_result(evaluate(tables[table], case))}


def run_pathway(start, case, answers=None):
    if not isinstance(case, dict) or not isinstance(answers or {}, dict):
        return {"error": "case와 answers는 객체입니다."}
    # 규칙이 내놓은 후보에 없는 값을 골랐으면, 그 값을 빼고 다시 따라간다. 그대로 두면 뒤의 표(용량 등)가 그 값으로
    # 규칙을 확정해 버린다. 뺀 값은 off_candidates로 알리고, 뒤의 표는 그 값이 없어 정보 부족으로 나온다
    by_name, off = item_by_name(), []
    for _ in range(len(case) + 1):
        outcome = dak_pathway.run(*graph(), case, start, answers or {})
        found = [
            {"table": step["table"], "rule": rule["id"], "attribute": choice["attribute"], "chosen": choice["chosen"],
             "candidates": choice["candidates"], "used": False}
            for step in outcome["steps"] for rule in step.get("rules", []) for choice in rule.get("choices", [])
            if choice.get("chosen") and choice.get("chosen_in_candidates") is False]
        if not found:
            break
        off += found
        dropped = {by_name[key(o["attribute"])]["id"] for o in found}
        case = {name: value for name, value in case.items() if by_name[key(name)]["id"] not in dropped}
    # 멈춘 분기 뒤의 판단표가 무엇을 필요로 하는지 미리 본다. 분기에 답할 때마다 값을 하나씩 되묻지 않게 하려는 것이다
    state = to_state({**case, **{d["attribute"]: d["value"] for d in outcome["derived"]}})
    starts = [(option["to"], ((gate["gateway"], option["choice"], option["answer"], option["to"]),))
              for gate in outcome["stopped_at"] for option in gate["options"]]
    ahead = tables_ahead(starts, state, skip={step["table"] for step in outcome["steps"]}, answers=answers or {})
    outcome["ahead"] = ahead[:MAX_AHEAD]
    if len(ahead) > MAX_AHEAD:
        outcome["ahead_note"] = f"뒤에 닿을 수 있는 판단표 {len(ahead)}개 중 가까운 {MAX_AHEAD}개만 담았습니다."
    outcome["to_ask"] = to_ask(outcome["steps"], outcome["ahead"], state)
    outcome["off_candidates"] = off
    outcome["steps"] = [slim_result(step) for step in outcome["steps"]]
    return outcome


# ---------------------------------------------------------------- 막힌 곳: 뒤의 판단표와 필요한 값


@lru_cache(maxsize=1)
def deciders():
    """항목마다, 그 값을 정하는(Set) 판단표와 후보를 내놓는(Propose, Select) 판단표."""
    found = defaultdict(lambda: defaultdict(set))
    for table_id, table in graph()[0].items():
        for rule in table["rules"]:
            for action in rule.get("actions") or []:
                if action.get("object") and action.get("action"):
                    found[key(action["object"])][table_id].add(action["action"])
    return {name: {table_id: ("정함" if actions == {"Set"} else "후보 제안") for table_id, actions in by_table.items()}
            for name, by_table in found.items()}


def to_state(case):
    """상황 값의 이름을 항목 ID로 바꾼다 (dak_pathway가 표를 평가할 때 쓰는 꼴)."""
    return dak_pathway.to_state(graph()[0], case)


def evaluate_now(table_id, state):
    table = graph()[0][table_id]
    return evaluate(table, {de["id"]: state[de["id"]] for de in table["data_elements"] if de["id"] in state})


def tables_ahead(starts, state, skip=(), answers=None):
    """starts에서 과정을 따라 닿을 수 있는 판단표를 가까운 순서로 찾고, 지금 있는 값으로 무엇이 부족한지 본다.

    starts는 (활동 ID, 거기까지의 분기 답) 목록이다. 분기는 모든 길을 가 보며(MAX_GATEWAYS_AHEAD개까지), 판단표마다 처음 닿은 길의
    분기 답을 after에 적는다. 아직 닿지 않은 표이므로 규칙은 돌려주지 않는다.
    답을 이미 받은 분기(answers)는 경로 실행과 같은 규칙으로 그 길만 간다. 물을 것이 아니므로 after에 적지 않고 수에도 넣지 않는다.
    없는 값 중에 앞의 판단표가 정하거나 후보를 내놓는 값이 있으면 missing에는 그것만 담는다. 그 값이 정해져야 나머지 중 무엇이
    실제로 필요한지 추려지기 때문이다 (선별 방법을 고르기 전에는 모든 선별 검사의 결과가 필요해 보인다). 나머지는 missing_unsettled에 둔다.
    """
    tables, _, flows, table_of = graph()
    nodes, after = flow_graph()
    outgoing = defaultdict(list)  # 분기에서 나가는 원본 순서. 같은 도착지로 가는 순서가 여럿일 수 있어 after(도착지만 남김)로 고르지 않는다
    for flow in flows:
        outgoing[flow["from"]].append(flow)
    seen, found, queue = set(), [], deque(starts)
    while queue:
        node_id, route = queue.popleft()
        if node_id in seen:
            continue
        seen.add(node_id)
        table_id = table_of.get(node_id)
        if nodes[node_id]["kind"] == DECISION and table_id in tables and table_id not in skip and all(f["table"] != table_id for f in found):
            result = evaluate_now(table_id, state)
            decided = [name for name in result["missing"] if key(name) in deciders()]
            entry = {"table": table_id, "activity": node_id, "title": nodes[node_id]["display"],
                     "after": [{"gateway": gate, "choice": choice, "answer": answer, "to": to} for gate, choice, answer, to in route],
                     "status_now": result["status"], "missing": decided or result["missing"]}
            if decided and len(decided) < len(result["missing"]):
                entry["missing_unsettled"] = [name for name in result["missing"] if name not in decided]
            found.append(entry)
        if nodes[node_id]["kind"] != GATEWAY:
            queue.extend((following, route) for following in after[node_id])
            continue
        chosen = dak_pathway.pick(outgoing[node_id], (answers or {}).get(node_id))
        if len(chosen) == 1:  # 경로 실행과 같은 함수로 고른다: 답에 맞는 순서가 정확히 하나일 때만 그 길로 간다
            queue.append((chosen[0]["to"], route))
        elif len(route) < MAX_GATEWAYS_AHEAD:
            queue.extend((f["to"], (*route, (node_id, f["choice"], f["when"], f["to"]))) for f in dak_pathway.transitions(outgoing[node_id]))
    return sorted(found, key=lambda entry: len(entry["after"]))  # 분기를 적게 지나는 표부터 (같으면 닿은 순서)


def why_missing(name, state, evaluated, seen=()):
    """없는 값 하나가 어디서 오는지. 입력으로 받는 값인지, 앞의 판단표가 정하는 값인지, 후보 중에서 고르는 값인지."""
    item, sources = item_by_name().get(key(name)), deciders().get(key(name), {})
    entry = {"item": name}
    if not sources:
        entry["how"] = "입력"  # 기록에서 오거나 의료진이 알려 주는 값
        if item and item["produced_by"]:
            entry["recorded_in"] = item["produced_by"]
        return entry
    entry["how"] = "판단표가 정함" if set(sources.values()) == {"정함"} else "후보 중 선택"
    table_of, entry["from"] = graph()[3], []
    for table_id in sorted(sources):
        result = evaluated.get(table_id) or evaluate_now(table_id, state)
        source = {"table": table_id, "activities": sorted(a for a, t in table_of.items() if t == table_id),
                  "reached": table_id in evaluated, "status": result["status"]}
        inner = [m for m in result["missing"] if key(m) != key(name) and key(m) not in seen]
        decided = [m for m in inner if key(m) in deciders()]
        if inner and len(seen) < 3:  # 그 표도 막혀 있으면 한 단계 더 거슬러 올라간다. 앞의 값이 정해져야 추려지는 값은 이름만 둔다
            source["needs"] = [why_missing(m, state, evaluated, (*seen, key(name))) for m in decided or inner]
            if decided and len(decided) < len(inner):
                source["needs_unsettled"] = [m for m in inner if m not in decided]
        entry["from"].append(source)
    return entry


def to_ask(steps, ahead, state):
    """닿은 판단표와 뒤의 판단표에 없는 값을 한 목록으로 모은다. 지금 막힌 것을 앞에, 여러 표를 막는 것을 앞에 둔다."""
    evaluated = {step["table"]: step for step in steps}
    needed = defaultdict(lambda: {"now": [], "later": []})
    for step in steps:
        for name in step["missing"]:
            needed[name]["now"].append(step["table"])
    for table in ahead:
        for name in table["missing"]:
            needed[name]["later"].append(table["table"])
    asks = [{**why_missing(name, state, evaluated), "blocks_now": tables["now"], "blocks_later": tables["later"]}
            for name, tables in needed.items()]
    asks.sort(key=lambda a: (not a["blocks_now"], -len(a["blocks_now"]) - len(a["blocks_later"]), a["item"]))
    return asks


# ---------------------------------------------------------------- 도구: 그래프 조회


def refuse(cypher):
    """실행 전에 거절할 이유를 돌려준다. 없으면 None. 쓰기는 여기서 가리지 않고 읽기 전용 트랜잭션이 막는다."""
    if not isinstance(cypher, str) or not cypher.strip():
        return "cypher에 조회할 Cypher를 넣으세요."
    # 글과 주석 안의 낱말로 거절하지 않으려고 둘을 지운다. 앞에서부터 한 번에 읽어야 한다: 따로 지우면 주석 안의 따옴표 둘이
    # 그 사이의 실행되는 절을 글처럼 가린다 (/* ' */ LOAD CSV ... /* ' */). 닫히지 않은 글과 주석은 지우지 않고 그대로 검사한다
    bare = CYPHER_TOKEN.sub(lambda m: " " if m[0].startswith("/") else "''", cypher)
    if "`" in bare:  # `apoc`.`load`.`json`처럼 이름을 감싸면 아래 검사를 피할 수 있다
        return "백틱(`)으로 감싼 이름은 받지 않습니다. 이 그래프의 라벨과 속성 이름에는 백틱이 필요 없습니다."
    first = re.match(r"\s*([A-Za-z]+)", bare)
    if not first or first[1].upper() not in FIRST_WORDS:
        return f"조회는 {sorted(FIRST_WORDS)} 중 하나로 시작해야 합니다."
    if LOAD_CSV.search(bare):
        return "LOAD CSV는 쓸 수 없습니다."
    blocked = [name for name in PROCEDURE_CALL.findall(bare) if name.lower() not in ALLOWED_PROCEDURES]
    if blocked:
        return f"쓸 수 없는 프로시저: {blocked}. 쓸 수 있는 것: {sorted(ALLOWED_PROCEDURES)}"
    if BLOCKED_NAMES.search(bare):
        return "apoc, dbms, genai의 프로시저와 함수는 쓸 수 없습니다."
    return None


def plain(value):
    """Neo4j의 값을 JSON으로 바꿀 수 있는 값으로 바꾼다. 긴 글은 자른다."""
    from neo4j.graph import Node, Path, Relationship

    if isinstance(value, Node):
        return {"labels": sorted(value.labels), **{k: plain(v) for k, v in value.items()}}
    if isinstance(value, Relationship):  # 양 끝 노드는 담기지 않는다. 필요하면 조회에서 a.id, b.id를 함께 돌려받는다
        return {"type": value.type, **{k: plain(v) for k, v in value.items()}}
    if isinstance(value, Path):
        return {"nodes": [plain(n) for n in value.nodes], "relationships": [plain(r) for r in value.relationships]}
    if type(value).__module__.startswith("neo4j.time"):  # 날짜, 시간, 기간. 기간은 tuple이기도 해서 목록보다 먼저 본다
        return str(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [plain(v) for v in value]
    if isinstance(value, str):
        return value if len(value) <= MAX_TEXT else value[:MAX_TEXT] + f"… (전체 {len(value)}자 중 {MAX_TEXT}자)"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)  # 좌표 등


def query_graph(cypher, params=None):
    from neo4j import READ_ACCESS
    from neo4j.exceptions import DriverError, Neo4jError

    from snomed_common import get_driver

    reason = refuse(cypher)
    if reason:
        return {"error": reason}
    if not isinstance(params or {}, dict):
        return {"error": "params는 객체입니다."}
    try:
        with get_driver() as driver, driver.session(default_access_mode=READ_ACCESS) as session:
            with session.begin_transaction(timeout=QUERY_TIMEOUT) as tx:
                result = tx.run(cypher, parameters=params or {})
                rows = [plain(dict(record.items())) for record in result.fetch(MAX_ROWS + 1)]
    except Neo4jError as error:  # 쓰기 거절, 문법 오류, 시간 초과
        return {"error": f"{error.code}: {error.message}"}
    except DriverError as error:  # 접속하지 못함 등
        return {"error": f"그래프를 읽지 못했습니다: {error}"}
    answer = {"columns": list(rows[0]) if rows else [], "rows": rows[:MAX_ROWS], "row_count": min(len(rows), MAX_ROWS)}
    if len(rows) > MAX_ROWS:
        answer["truncated"] = f"행이 {MAX_ROWS}개를 넘어 앞의 {MAX_ROWS}개만 담았습니다. 조건을 좁히거나 count로 세세요."
    return answer


# ---------------------------------------------------------------- 도구: 환자 기록


def item_by_name():
    by_name = {}
    for item in items():
        for name in [item["id"], item["display"], *item["terms"]]:
            by_name[key(name)] = item
    return by_name


def get_patient(patient_id):
    """가상 환자 파일을 읽는다. 항목마다 가장 최근 값을 records에, 판단표가 쓰는 항목의 값을 case에 담는다."""
    if not isinstance(patient_id, str) or not PATIENT_ID.fullmatch(patient_id):
        return {"error": "patient_id는 영문자, 숫자, -, _ 만 씁니다."}
    path = PATIENT_DIR / f"{patient_id}.json"
    if not path.exists():
        return {"error": f"환자 {patient_id!r}의 기록이 없습니다. 있는 환자: {sorted(f.stem for f in PATIENT_DIR.glob('*.json'))}"}
    patient = json.loads(path.read_text())
    if patient.get("virtual") is not True:  # 실제 환자 기록이 외부 LLM으로 나가지 않게 한다
        return {"error": f"{patient_id}는 가상 환자로 표시돼 있지 않습니다 (virtual: true). 이 도구는 가상 환자만 읽습니다."}
    by_name, problems, latest, older = item_by_name(), [], {}, defaultdict(list)
    for record in sorted(patient.get("records", []), key=lambda r: r.get("date") or ""):
        item = by_name.get(key(record.get("item", "")))
        if item is None:
            problems.append(f"사전에 없는 항목: {record.get('item')!r}")
            continue
        value, labels = record.get("value"), {key(o["label"]): o["label"] for o in item["options"]}
        if labels:
            unknown = [v for v in (value if isinstance(value, list) else [value]) if key(str(v)) not in labels]
            if unknown:
                problems.append(f"{item['display']!r}의 선택지에 없는 값: {unknown}")
                continue
        if item["id"] in latest:
            previous = latest[item["id"]]
            older[item["id"]].append({k: previous[k] for k in ("value", "date", "source")})
        latest[item["id"]] = {"item_id": item["id"], "item": item["display"], "value": value, "date": record.get("date"),
                              "source": record.get("source"),
                              "usable_in_case": bool(item["condition_in"] or item["decided_in"])}
    if problems:  # 기록 파일의 잘못. 일부만 읽고 넘어가지 않는다
        return {"error": f"{patient_id}의 기록을 읽지 못했습니다: " + "; ".join(problems)}
    records = [{**record, **({"earlier": older[item_id]} if item_id in older else {})} for item_id, record in latest.items()]
    return {
        "patient": {"id": patient["id"], "virtual": True},
        "records": records,
        "case": {r["item"]: r["value"] for r in records if r["usable_in_case"]},
        "notes": [{"date": n.get("date"), "type": n.get("type"), "author": n.get("author"), "text": n["text"]}
                  for n in patient.get("notes", [])],
    }


# ---------------------------------------------------------------- 도구: 위치 제안


def flow_graph():
    """활동에서 다음에 닿는 활동들. 하위 과정과 묶음은 안으로 들어가고, 안의 끝은 밖의 다음으로 이어진다."""
    _, nodes, flows, _ = graph()
    outgoing, children = defaultdict(list), defaultdict(list)
    for flow in flows:
        outgoing[flow["from"]].append(flow["to"])
    for node in nodes.values():
        children[node["parent"]].append(node["id"])
    after = {}
    for node_id, node in nodes.items():
        nexts = list(outgoing[node_id])
        if node["kind"] in CONTAINERS:
            inside = children[node_id]
            nexts += [c for c in inside if nodes[c]["kind"] == START] if node["ordered"] else inside
        if node["kind"] == END and node["parent"] in nodes:
            nexts += outgoing[node["parent"]]
        if node["parent"] in nodes and not nodes[node["parent"]]["ordered"]:  # 묶음 안의 활동 다음은 묶음의 다음
            nexts += outgoing[node["parent"]]
        after[node_id] = list(dict.fromkeys(nexts))
    return nodes, after


def reachable(start, after):
    seen, stack = set(), list(after[start])
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(after[node])
    return seen


def process_of(node_id, nodes):
    while nodes[node_id]["parent"] in nodes:
        node_id = nodes[node_id]["parent"]
    return nodes[node_id]["parent"]


def suggest_position(patient_id=None, items_with_value=None):
    """값이 있는 항목을 기록하는 활동(PRODUCES)을 찾아, 과정마다 어디까지 진행된 것으로 보이는지 돌려준다.

    한 활동만 기록하는 항목의 값만 근거로 친다. 여러 활동이 기록하는 항목(체중 등)은 어느 활동의 것인지 알 수 없어
    shared에 따로 적는다. 가장 멀리 간 활동(furthest)은 근거가 있는 활동 중, 그 뒤로 근거가 있는 활동이 더 없는 것이다.
    """
    dated, state = {}, None
    if patient_id is not None:
        patient = get_patient(patient_id)
        if "error" in patient:
            return patient
        dated = {r["item_id"]: r["date"] for r in patient["records"]}
        state = to_state(patient["case"])
    by_name, unknown = item_by_name(), []
    for name in items_with_value or []:
        item = by_name.get(key(str(name)))
        if item is None:
            unknown.append(name)
        else:
            dated.setdefault(item["id"], None)
    if unknown:
        return {"error": f"사전에 없는 항목: {unknown}. find_items로 확인한 이름을 쓰세요."}
    if not dated:
        return {"error": "값이 있는 항목이 없습니다. patient_id나 items_with_value를 넣으세요."}

    nodes, after = flow_graph()
    known = {item["id"]: item for item in items()}
    evidence, shared, nowhere = defaultdict(list), [], []
    for item_id, date in dated.items():
        item = known[item_id]
        producers = [a for a in item["produced_by"] if a in nodes]
        entry = {"item": item["display"], **({"date": date} if date else {})}
        if len(producers) == 1:
            evidence[producers[0]].append(entry)
        elif producers:
            shared.append({**entry, "activities": producers})
        else:
            nowhere.append(item["display"])

    reach = {a: reachable(a, after) for a in evidence}
    by_process = defaultdict(list)
    for activity in evidence:
        by_process[process_of(activity, nodes)].append(activity)

    def describe(node_id):
        return {"id": node_id, "kind": nodes[node_id]["kind"], "name": nodes[node_id]["display"]}

    def named_next(node_id):
        """다음 활동. 이름이 없는 시작, 종료, 병렬 분기는 건너뛴다."""
        found, seen, stack = [], set(), list(after[node_id])
        while stack:
            node = stack.pop(0)
            if node in seen:
                continue
            seen.add(node)
            if nodes[node]["kind"] in (START, END, PARALLEL):
                stack.extend(after[node])
            else:
                found.append(node)
        return found

    def ahead_of(node_id):
        """그 활동 다음에 닿는 판단표와, 기록의 값으로 보아 거기에 없는 값. 값을 모르면(items_with_value만 받음) 보지 않는다."""
        if state is None:
            return {}
        ahead = tables_ahead([(n, ()) for n in after[node_id]], state)[:MAX_AHEAD]
        return {"ahead": ahead, "to_ask": to_ask([], ahead, state)}

    processes = []
    for process, activities in sorted(by_process.items()):
        activities.sort(key=lambda a: (-len(reach[a] & set(activities)), a))  # 앞선 활동부터
        # 뒤에 근거 있는 활동이 없거나, 있어도 되풀이로 서로 닿는 것뿐이면 가장 멀리 간 활동이다
        furthest = [a for a in activities if not any(b in reach[a] and a not in reach[b] for b in activities if b != a)]
        processes.append({
            "process": process,
            "recorded": [{**describe(a), "items": evidence[a]} for a in activities],
            "furthest": [{**describe(a), "next": [describe(n) for n in named_next(a)], **ahead_of(a)} for a in furthest],
        })
    return {
        "processes": processes,
        "shared": shared,
        "not_recorded_by_any_activity": nowhere,
        "note": ("기록이 있는 항목에서 거꾸로 추정한 것입니다. 이전 진료 때의 기록일 수 있으므로 날짜를 함께 보이고, "
                 "의사에게 지금 위치가 맞는지 확인한 뒤 run_pathway의 start를 정하세요."),
    }


# ---------------------------------------------------------------- 도구의 정의

CASE_SCHEMA = {
    "type": "object",
    "description": ('환자의 상황 값. {항목 이름 또는 ID: 값}. 항목 이름과 선택지는 find_items로 확인한 것을 그대로 쓴다. '
                    '값의 꼴: 선택지가 있는 항목은 선택지 label(여러 값을 받는 항목은 목록), Boolean은 true/false, '
                    '수치는 숫자(Age는 년, Body weight (kg)는 kg). 모르는 값은 넣지 않는다. 짐작해서 채우지 않는다. '
                    '예: {"Risk group": "Contacts", "Age": 3, "Symptom screening result": "Negative"}'),
    "additionalProperties": True,
}

TOOLS = [
    {
        "name": "find_items",
        "description": (
            "의료진의 말에 맞는 Knowledge DB의 항목(데이터 요소)과 선택지를 찾는다. evaluate_table이나 run_pathway에 넣을 "
            "항목 이름과 값을 정하기 전에 부른다. 항목 이름, ID, 선택지 이름, 정의에서 낱말로 찾으며, 항목 이름이 영어이므로 "
            "query는 영어 낱말로 넣는다 (한국어 표현은 영어로 옮겨서: '체중' → 'body weight'). "
            "결과의 usable_in_case가 true인 항목만 case에 넣을 수 있다. condition_in은 그 항목을 조건으로 쓰는 판단표, "
            "decided_in은 그 항목의 값을 정하거나 후보를 내놓는 판단표, produced_by는 그 항목을 기록하는 활동이다. "
            "맞는 항목이 없으면 다른 낱말로 다시 찾고, 그래도 없으면 없다고 알린다. 비슷한 항목으로 대신하지 않는다."),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "찾을 영어 낱말이나 항목 ID. 예: 'HIV status', 'TPT regimen', 'TB.B4.DE.1'"},
                "limit": {"type": "integer", "description": "돌려줄 항목 수. 기본 10", "minimum": 1, "maximum": 50},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "evaluate_table",
        "description": (
            "판단표 하나를 환자의 상황 값으로 평가한다. 어느 규칙이 적용되는지는 이 도구가 정한다. 스스로 규칙을 고르지 않는다. "
            "status는 적용(확정된 규칙이 있음), 정보 부족(값이 없어 판정하지 못한 조건이 있음), 해당 없음 중 하나다. "
            "rules는 확정된 규칙으로, action_text와 guidance가 WHO 원문 문구다. 의료진에게는 규칙 ID와 함께 이 문구를 그대로 전한다. "
            "sets는 규칙이 정한 값, choices는 규칙이 내놓은 후보(사람이 고른다)다. candidate_rules는 아직 적용되지 않은 후보 "
            "규칙이며 waiting이 기다리는 조건이다. 후보 규칙의 내용을 권고로 전하지 않는다. missing은 더 물어볼 항목이다. "
            "met_by_absence는 값을 넣지 않아서 맞은 조건이므로, 그 값이 정말 없는지 의료진에게 확인한다. "
            "과정 속에서 여러 표를 이어서 볼 때는 run_pathway를 쓴다."),
        "input_schema": {
            "type": "object",
            "properties": {
                "table": {"type": "string", "description": "판단표 ID. 예: 'TB.E6.DT'. 있는 표는 query_graph로 "
                                                           "MATCH (t:DecisionTable) RETURN t.id, t.trigger"},
                "case": CASE_SCHEMA,
            },
            "required": ["table", "case"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_pathway",
        "description": (
            "활동 하나에서 시작해 WHO TB DAK의 업무 과정을 순서대로 따라가며, 닿은 판단 활동의 판단표를 환자의 상황 값으로 "
            "평가한다. 다음 활동이 무엇인지와 어느 규칙이 적용되는지는 이 도구가 정한다. "
            "path는 지난 활동, steps는 평가한 판단표(모양은 evaluate_table의 결과와 같다), derived는 표가 정해 뒤의 표로 넘긴 값이다. "
            "stopped_at은 의료진이 정해야 하는 분기다. 질문(question)과 선택지(options)를 의료진에게 묻고, 의료진이 고른 "
            "선택지의 choice를 answers에 넣어 다시 부른다. 선택지의 answer는 답의 글, to는 그 답으로 가는 활동이며, 같은 글의 "
            "선택지가 여럿이면 어느 활동으로 가는 것인지까지 확인받는다. 분기의 답을 스스로 정하지 않는다. needs.missing은 더 물어볼 항목, "
            "needs.selections는 후보 중에서 의료진이 골라 case에 넣어야 하는 값이다. conflicts는 입력한 값과 표가 정한 값이 "
            "어긋난 곳, off_candidates는 규칙이 내놓은 후보에 없는 값을 고른 곳이다. 그 값은 평가에 쓰지 않았으므로(used: false) "
            "그 값에 기대는 뒤의 표는 정보 부족으로 나온다. 후보 중에서 다시 고르게 한다. "
            "unconfirmed는 도착지가 원본만으로 정해지지 않아 임상 확인이 필요한 순서, schedules는 평가하지 않고 "
            "지나간 일정표다. 이 넷은 있으면 반드시 알린다. 부를 때마다 처음부터 다시 따라가므로, case와 answers에는 "
            "지금까지 받은 값을 모두 넣는다. "
            "ahead는 멈춘 분기 뒤에 닿을 수 있는 판단표다(가까운 순서, 분기 셋까지). after는 거기까지 가는 분기마다의 선택지로, "
            "모양은 stopped_at의 options와 같다(choice, answer, to). status_now와 "
            "missing은 지금 있는 값으로 본 것이다. 아직 닿지 않은 표이므로 그 결과를 전하지 않고, 무엇이 더 필요한지만 미리 알린다. "
            "missing_unsettled와 needs_unsettled는 앞의 값(선별 방법, 레지멘 등)이 정해져야 필요한지 알 수 있는 값이다. "
            "모두 필요한 것처럼 묻지 않고, 앞의 값을 먼저 정한다. "
            "to_ask는 닿은 표와 뒤의 표에 없는 값을 모은 목록이다. blocks_now는 그 값이 없어 지금 판정하지 못한 표, "
            "blocks_later는 뒤에서 그 값을 쓸 표다. how가 '입력'이면 기록이나 의료진에게서 받는 값(recorded_in은 그 값을 기록하는 활동), "
            "'판단표가 정함'이면 직접 묻는 값이 아니라 from의 판단표가 정하는 값이며 from.needs가 그 표에 필요한 값이다. "
            "'후보 중 선택'이면 from의 판단표가 후보를 내놓은 뒤 의료진이 고르는 값이다."),
        "input_schema": {
            "type": "object",
            "properties": {
                "start": {"type": "string", "description": "시작할 활동 ID. 예: 'TB.B1'(선별의 시작), 'TB.E1'. 활동은 query_graph로 "
                                                           "MATCH (a:Activity) RETURN a.id, a.kind, a.display"},
                "case": CASE_SCHEMA,
                "answers": {
                    "type": "object",
                    "description": ('의료진이 정한 분기의 답. {분기 ID: 답}. 답은 stopped_at의 options에 있는 choice를 '
                                    '그대로 쓴다. 예: {"TB.B2.G": "Consent given", "TB.B6": "NO"}'),
                    "additionalProperties": {"type": "string"},
                },
            },
            "required": ["start", "case"],
            "additionalProperties": False,
        },
    },
    {
        "name": "query_graph",
        "description": (
            "Knowledge DB(Neo4j 5)를 Cypher로 읽는다. 읽기만 되며 쓰기, SHOW, LOAD CSV, apoc/dbms 프로시저와 함수, 백틱은 거절된다. "
            "MATCH, OPTIONAL MATCH, WITH, UNWIND, RETURN, CALL { } 로 시작한다. 관계를 돌려받으면 type과 속성만 오므로 양 끝은 a.id, b.id로 함께 받는다. "
            f"행은 {MAX_ROWS}개까지 돌려준다. 다른 도구가 주지 않는 것을 볼 때 쓴다: 활동의 설명, 규칙의 원문과 근거, "
            "일정표, 표준 코드, 과정의 구조. 규칙이 적용되는지를 이 도구의 결과로 스스로 따지지 않는다 (그 일은 evaluate_table). "
            "그래프의 모양:\n"
            "(:Process {id, display})<-[:PART_OF]-(:Activity {id, display, kind, annotations, note})\n"
            "  kind: 활동, 판단 활동, 분기, 병렬 분기, 하위 과정, 묶음, 시작, 종료. (:Activity)-[:PART_OF]->(:Activity)는 하위 과정과 묶음\n"
            "(:Activity)-[:NEXT {when, unconfirmed}]->(:Activity)\n"
            "(:Activity)-[:TRIGGER]->(:DecisionTable {id, trigger, hit_policy, business_rule}) 또는 (:Schedule {id, trigger})\n"
            "(:Activity)-[:PRODUCES]->(:Observable)\n"
            "(:Rule {id, order, text, action_text, guidance, annotations, reference, output_type})-[:PART_OF]->(:DecisionTable)\n"
            "(:Rule)-[:CONDITION]->(:RuleCondition {id, display, operator, value, unit, source_text})-[:ATTRIBUTE]->(:Observable)\n"
            "(:RuleCondition)-[:VALUE]->(:Finding)\n"
            "(:Rule)-[:ACTION {order}]->(:RuleAction {id, display, value})-[:ACTION_TYPE]->(:Action {display: Set|Propose|Select})\n"
            "(:RuleAction)-[:OBJECT]->(:Observable), (:RuleAction)-[:VALUE]->(:Finding)\n"
            "(:Observable {id, display, data_type, multiple, derived, definition, calculation})-[:HAS_OPTION]->(:Finding {id, display, definition})\n"
            "(:Observable|Finding)-[:SAME_AS]->(:ExternalConcept {system, code, display})  system: SNOMED CT, LOINC, ICD-11 등\n"
            "(:ScheduleItem {id, order, display, description, trigger_event, trigger_date, due_date, overdue, expiration, "
            "completion, create_condition, group, risks, reference})-[:PART_OF]->(:Schedule)\n"
            "(:DecisionTable|Schedule|Process)-[:DERIVED_FROM]->(:Source {id, title, url})\n"
            "모든 노드의 status는 '초안'이다 (임상 검토 전)."),
        "input_schema": {
            "type": "object",
            "properties": {
                "cypher": {"type": "string", "description": "읽기 전용 Cypher. 값은 $이름으로 두고 params에 넣는다. "
                                                            "예: MATCH (r:Rule {id: $id}) RETURN r.text, r.guidance, r.reference"},
                "params": {"type": "object", "description": "Cypher의 인자. 예: {\"id\": \"TB.E6.DT.03\"}", "additionalProperties": True},
            },
            "required": ["cypher"],
            "additionalProperties": False,
        },
    },
]

TOOLS += [
    {
        "name": "get_patient",
        "description": (
            "환자의 기록을 읽는다. 의사가 결핵 경로를 연 뒤, 묻기 전에 먼저 부른다. "
            "records는 검사, 처방, 측정 등 구조화된 데이터를 항목으로 옮긴 값이며 날짜(date)와 출처(source)가 붙어 있다. "
            "case는 그중 판단표가 쓰는 항목의 가장 최근 값으로, evaluate_table과 run_pathway에 그대로 넣을 수 있다. "
            "earlier는 같은 항목의 이전 값이다. 값을 쓸 때는 날짜를 함께 알리고, 오래된 값(체중 등)은 지금도 맞는지 묻는다. "
            "notes는 경과 기록지의 글이다. 글에서 읽어 낸 값은 후보일 뿐이므로 case에 바로 넣지 않는다. 근거 문장을 그대로 "
            "인용해 의사에게 보이고, 의사가 확인한 값만 case에 더한다. 기록에 없는 값은 없다고 알리고 의사에게 묻는다. "
            "분기의 답과 후보 중 고르는 값(레지멘 등)은 기록에 비슷한 내용이 있어도 의사에게 확인한다."),
        "input_schema": {
            "type": "object",
            "properties": {"patient_id": {"type": "string", "description": "환자 ID. 예: 'VP-01'"}},
            "required": ["patient_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "suggest_position",
        "description": (
            "환자가 과정의 어디까지 진행됐는지 제안한다. 값이 있는 항목을 기록하는 활동을 그래프에서 거꾸로 찾는다. "
            "processes의 recorded는 기록이 남아 있는 활동, furthest는 그중 가장 멀리 간 활동, next는 그 다음 활동이다. "
            "shared는 여러 활동이 기록하는 항목이라 위치의 근거로 쓰지 않은 것이다. "
            "결과는 추정이다. 이전 진료 때의 기록일 수 있으므로, 근거가 된 항목과 날짜를 보이고 의사에게 지금 위치가 "
            "맞는지 확인한 뒤에 run_pathway의 start를 정한다. 중간에서 시작하면 앞의 판단표가 정했을 값이 case에 "
            "없을 수 있고, 그때는 needs.missing에 나온다. "
            "patient_id를 주면 furthest마다 ahead(그 뒤에 닿는 판단표와 기록의 값으로 본 missing)와 to_ask(거기에 없는 값과 "
            "그 값이 어디서 오는지. 모양은 run_pathway의 to_ask와 같다)가 붙는다. 위치를 알릴 때 다음 단계가 무엇 때문에 "
            "막히는지 함께 알린다."),
        "input_schema": {
            "type": "object",
            "properties": {
                "patient_id": {"type": "string", "description": "환자 ID. 그 환자의 records에 값이 있는 항목을 쓴다"},
                "items_with_value": {
                    "type": "array", "items": {"type": "string"},
                    "description": "값이 있는 항목의 이름이나 ID. 의사가 확인해 준 항목을 더할 때 쓴다. 예: [\"TPT started\"]",
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    },
]

FUNCTIONS = {"find_items": find_items, "evaluate_table": evaluate_table, "run_pathway": run_pathway, "query_graph": query_graph,
             "get_patient": get_patient, "suggest_position": suggest_position}


def call(name, arguments):
    """도구 하나를 실행한다. 실패는 {"error": 글}로 돌려준다 (기존 코드가 SystemExit로 알리는 입력 오류 포함)."""
    if name not in FUNCTIONS:
        return {"error": f"없는 도구: {name!r}. 있는 도구: {sorted(FUNCTIONS)}"}
    if not isinstance(arguments, dict):
        return {"error": "도구의 입력은 객체입니다."}
    schema = next(t for t in TOOLS if t["name"] == name)["input_schema"]
    unknown = sorted(set(arguments) - set(schema["properties"]))
    missing = [k for k in schema["required"] if k not in arguments]
    if unknown or missing:
        return {"error": f"{name}의 입력이 맞지 않습니다. 빠진 것: {missing}, 모르는 것: {unknown}"}
    try:
        return FUNCTIONS[name](**arguments)
    except SystemExit as stop:  # 알 수 없는 항목, 선택지에 없는 값, 과정에 없는 활동 등
        return {"error": str(stop)}
    except (TypeError, ValueError) as error:  # 값의 꼴이 맞지 않음 (예: 숫자 자리에 글)
        return {"error": f"값의 꼴이 맞지 않습니다: {error}"}


# ---------------------------------------------------------------- 시나리오 검사


def observed(tool, result):
    """도구의 결과에서 시나리오의 expect와 견줄 것만 뽑는다."""
    if "error" in result:
        return {"error": True}
    seen = {"error": False}
    if tool == "run_pathway":
        steps = result["steps"]
        seen.update(statuses={s["table"]: s["status"] for s in steps}, rules={s["table"]: [r["id"] for r in s["rules"]] for s in steps},
                    missing={s["table"]: s["missing"] for s in steps}, stopped=[x["gateway"] for x in result["stopped_at"]],
                    selections=[x["attribute"] for x in result["needs"]["selections"]],
                    conflicts=[x["attribute"] for x in result["conflicts"]],
                    off_candidates=[x["attribute"] for x in result["off_candidates"]],
                    ahead=[x["table"] for x in result["ahead"]],
                    to_ask={x["item"]: x["how"] for x in result["to_ask"]})
    elif tool == "evaluate_table":
        seen.update(status=result["status"], rules=[r["id"] for r in result["rules"]], missing=result["missing"])
    elif tool == "get_patient":
        seen.update(case=result["case"], notes=len(result["notes"]), record_dates={r["item"]: r["date"] for r in result["records"]})
    elif tool == "suggest_position":
        seen["furthest"] = {p["process"]: sorted(a["id"] for a in p["furthest"]) for p in result["processes"]}
        seen["to_ask"] = {x["item"]: x["how"] for p in result["processes"] for a in p["furthest"] for x in a.get("to_ask", [])}
    elif tool == "find_items":
        seen["count"] = result["count"]
    return seen


def differences(expect, seen):
    """기대와 다른 곳. 객체로 적은 기대(rules, missing, record_dates 등)는 적어 둔 키만 견주고, statuses는 통째로 견준다."""
    wrong = []
    for name, want in expect.items():
        if name == "case_lacks":
            got = [item for item in want if item in seen.get("case", {})]
            want = []
        else:
            got = seen.get(name)
            if isinstance(want, dict) and name != "statuses" and isinstance(got, dict):
                got = {k: got.get(k) for k in want}
        if isinstance(want, list) and isinstance(got, list):
            want, got = sorted(want), sorted(got)
        if got != want:
            wrong.append(f"{name}: 기대 {want} / 결과 {got}")
    return wrong


def check_scenarios(path):
    """시나리오의 tool_checks를 실행한다. behavior(LLM이 해야 할 말과 하지 말아야 할 말)는 여기서 보지 않는다."""
    scenarios, failed, total = json.loads(Path(path).read_text()), 0, 0
    for scenario in scenarios:
        problems = []
        for i, item in enumerate(scenario["tool_checks"], 1):
            arguments = dict(item["input"])
            if "case_from" in arguments:  # 그 환자의 records에서 온 값에, 의사가 준 값(case_add)을 더한다
                patient = call("get_patient", {"patient_id": arguments.pop("case_from")})
                if "error" in patient:
                    problems.append(f"{i}. {patient['error']}")
                    continue
                arguments["case"] = {**patient["case"], **arguments.pop("case_add", {})}
            result = call(item["tool"], arguments)
            wrong = differences(item["expect"], observed(item["tool"], result))
            if wrong and "error" in result and not item["expect"].get("error"):
                wrong = [f"오류: {result['error']}"]
            problems += [f"{i}. {item['tool']} {w}" for w in wrong]
        total += len(scenario["tool_checks"])
        failed += bool(problems)
        note = f"도구 검사 {len(scenario['tool_checks'])}개" if scenario["tool_checks"] else "도구 검사 없음 (행동만 봄)"
        print(f"[{'실패' if problems else '통과'}] {scenario['id']} {scenario['title']} ({scenario['patient']}, {note})")
        for problem in problems:
            print(f"       {problem}")
    print(f"{len(scenarios) - failed}/{len(scenarios)} 통과 (도구 검사 {total}개)")
    return failed == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["list", "call", "check"])
    parser.add_argument("name", nargs="?", help="도구 이름. check에서는 시나리오 파일")
    parser.add_argument("arguments", nargs="?", default="{}", help="도구의 입력 JSON")
    args = parser.parse_args()
    if args.command == "list":
        print(json.dumps(TOOLS, ensure_ascii=False, indent=2))
    elif args.command == "check":
        if not check_scenarios(args.name):
            raise SystemExit(1)
    else:
        result = call(args.name, json.loads(args.arguments))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if "error" in result:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
