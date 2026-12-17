"""WHO SMART Guidelines DAK 판단표(decision table)를 Knowledge DB 규칙으로 옮기는 실험.

엑셀 판단표 한 장을 읽어 Rule / RuleCondition / RuleAction 구조로 바꾸고(convert), Neo4j에 넣고(load),
상황(환자 상태 값)을 넣어 어느 규칙이 적용되는지 판단한다(eval).

원본 엑셀과 변환 결과는 gitignore된 data/ 아래에 둔다 (WHO DAK: CC BY-NC-SA 3.0 IGO).

사용법:
    python scripts/dak_decision_table.py convert --table TB.E4.7.DT
    python scripts/dak_decision_table.py eval --table TB.E4.7.DT --case '{"Age": 0.5, ...}'
    python scripts/dak_decision_table.py eval --table TB.E4.7.DT --cases data/tb_dak/cases.json
    python scripts/dak_decision_table.py load --table TB.E4.7.DT --reset  # Neo4j 필요

모델:
    (:Rule)-[:PART_OF]->(:DecisionTable)-[:DERIVED_FROM]->(:Source)
    (:Rule)-[:CONDITION]->(:RuleCondition {operator, value, unit})-[:ATTRIBUTE]->(:Class:Observable)
    (:RuleCondition)-[:VALUE]->(:Class:Finding)             비교 값이 개념(선택지)일 때
    (:Class:Observable)-[:HAS_OPTION]->(:Class:Finding)-[:SAME_AS]->(:ExternalConcept)
    질문(무엇을 확인하나)과 값은 모두 :Class이고, 범주 레이블(:Observable / :Finding)로만 나눈다.
    질문인지 값인지는 ATTRIBUTE / VALUE 관계가 정한다.
    (:Term)-[:DESCRIBES]->(:Class)   이름은 Term이 가진다. 한국어 이름도 Term으로 붙인다
display는 원문 표기 그대로다. RuleCondition의 display는 적재할 때 관계에서 조립한 표시용 문장이며,
판단에는 쓰지 않는다.
    (:Rule)-[:ACTION {order}]->(:RuleAction {display, value})   규칙의 행위 하나. display는 원문 문구
    (:RuleAction)-[:ACTION_TYPE]->(:Class:Action)   행위의 유형 (동사)
    (:RuleAction)-[:OBJECT]->(:Class)               대상. 데이터 사전에 있으면 :Observable, 없으면 :Object
    (:RuleAction)-[:VALUE]->(:Class)                값 지정에서 지정하는 값이 개념일 때
    값 지정("Set X = V")도 RuleAction이다: ACTION_TYPE이 Set(TB.ACT.set), OBJECT가 항목,
    값은 참/거짓·숫자면 속성 value에, 개념이면 VALUE 관계에 둔다.
    한 행에 행위가 여럿일 수 있어 행위마다 노드를 세운다. 동사·대상 분해는 사람이 붙인 초안이다(action_parts.json).
    검증: 모든 Rule에 RuleAction이 하나 이상. Set이면 OBJECT 하나와 값 하나, Set이 아니면 값 없음.
조건이 "무엇을 보는지"는 ATTRIBUTE 관계로만 나타낸다 (Condition에 이름을 복사하지 않는다).
    python scripts/dak_decision_table.py eval --table TB.E4.7.DT --from-graph --case '{...}'
"""

import argparse
import json
import re
import warnings
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "tb_dak"
LOGIC_XLSX = DATA_DIR / "TB DAK_decision-support logic.xlsx"
DICT_XLSX = DATA_DIR / "TB DAK_core data dictionary.xlsx"
SOURCE_ID = "WHO-TB-DAK-1.0.0"
EXAMPLE_TAG = "tb-dak"
TERMS_KO_JSON = DATA_DIR / "terms_ko.json"  # {"요소 ID": [대표 이름, 동의어, ...]}. 직접 붙인 한국어 이름(초안)
ACTION_PARTS_JSON = DATA_DIR / "action_parts.json"  # {"행위 원문": {"action": 동사, "object": 대상}}. 직접 나눈 초안
DEFAULTS_JSON = DATA_DIR / "defaults_when_missing.json"  # {"요소 label": 기본값}. 임상 검토가 필요한 가정

OUTPUT_COLUMNS = {"Output type", "Action", "Guidance", "Annotations", "Reference(s)"}
OPERATORS = {"=": "=", "!=": "!=", "<": "<", ">": ">", "≥": ">=", "≤": "<=", ">=": ">=", "<=": "<="}

# 출력 종류(FHIR 리소스 이름)를 임상 프로파일의 modality 초안 값으로 옮긴다.
MODALITY_DRAFT = {"PlanDefinition": "판정", "ActivityDefinition": "안내", "CommunicationRequest": "알림"}


def norm(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def key(text):
    return norm(text).lower()


# ---------------------------------------------------------------- convert


def load_sheet(path, title_part):
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path)
    ws = next(s for s in wb if title_part in s.title)
    # 병합된 칸은 맨 위 칸의 값을 아래 칸이 물려받는다.
    for rng in list(ws.merged_cells.ranges):
        value = ws.cell(rng.min_row, rng.min_col).value
        ws.unmerge_cells(str(rng))
        for row in ws.iter_rows(rng.min_row, rng.max_row, rng.min_col, rng.max_col):
            for cell in row:
                cell.value = value
    return [list(r) for r in ws.iter_rows(values_only=True)]


def split_and(expr):
    """괄호 밖의 ' and '로 나눈다."""
    parts, depth, buf = [], 0, ""
    tokens = re.split(r"(\(|\)|\s+and\s+)", expr)
    for tok in tokens:
        if tok == "(":
            depth += 1
        elif tok == ")":
            depth -= 1
        if depth == 0 and re.fullmatch(r"\s+and\s+", tok or "", flags=re.I):
            parts.append(buf)
            buf = ""
        else:
            buf += tok or ""
    parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


def parse_condition(expr):
    """조건식 하나를 {attribute, operator, value, unit}로 바꾼다."""
    e = norm(expr)
    m = re.fullmatch(r'not \(\s*"([^"]+)" in "([^"]+)"\s*\)', e, flags=re.I)
    if m:
        return {"attribute": m[1], "operator": "not_in", "value": [norm(v) for v in m[2].split(",")]}
    m = re.fullmatch(r'"([^"]+)" (not in|in) "([^"]+)"', e, flags=re.I)
    if m:
        op = "not_in" if m[2].lower() == "not in" else "in"
        return {"attribute": m[1], "operator": op, "value": [norm(v) for v in m[3].split(",")]}
    m = re.fullmatch(r'"([^"]+)" IS (NOT )?NULL', e, flags=re.I)
    if m:
        return {"attribute": m[1], "operator": "is_not_null" if m[2] else "is_null", "value": None}
    m = re.fullmatch(r'"([^"]+)"\s*(!=|=|≥|≤|>=|<=|<|>)\s*(.+)', e)
    if m:
        attribute, op, rhs = m[1], OPERATORS[m[2]], m[3].strip()
        q = re.fullmatch(r"([\d.]+)\s*'([^']+)'", rhs)
        if q:
            return {"attribute": attribute, "operator": op, "value": float(q[1]), "unit": q[2]}
        if rhs.upper() in ("TRUE", "FALSE"):
            return {"attribute": attribute, "operator": op, "value": rhs.upper() == "TRUE"}
        return {"attribute": attribute, "operator": op, "value": rhs.strip("'\"")}
    raise ValueError(f"해석하지 못한 조건식: {expr!r}")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


SET_ACTION = {"id": "TB.ACT.set", "display": "Set"}  # 값 지정을 뜻하는 예약된 행위 유형
SET_PATTERN = re.compile(r"Set '([^']+)'\s*=\s*'?(TRUE|FALSE|[^'\"\n]+)'?", flags=re.I)


def parse_rule_actions(action, rule_id, dictionary, parts, element):
    """Action 칸을 원문 순서대로 행위 하나씩으로 나눈다. 'Set X = V'는 값 지정 행위가 된다.
    원문은 display에 그대로 두고, 동사·대상 분해가 있으면 붙인다."""
    steps = []
    for part in re.split(r"\s+AND\s+", norm(action or "")):
        text = part.strip().strip('"').strip()
        if not text:
            continue
        step = {"id": f"{rule_id}.A{len(steps) + 1}", "order": len(steps) + 1, "display": text,
                "action": None, "object": None, "value": None, "value_id": None}
        m = SET_PATTERN.match(text)
        split = parts.get(text)
        if m:
            de = element(m[1], rule_id)
            de["derived"] = True
            raw = m[2].strip()
            value = raw.upper() == "TRUE" if raw.upper() in ("TRUE", "FALSE") else raw
            if isinstance(value, str):
                option = {key(o["label"]): o for o in de.get("options", [])}.get(key(value))
                if option:
                    step["value_id"], value = option["id"], option["label"]
            step["action"] = dict(SET_ACTION)
            step["object"] = {"id": de["id"], "display": de["label"], "kind": "Observable",
                              "definition": de.get("definition"), "data_type": de.get("data_type")}
            step["value"] = value
        elif split:
            step["action"] = {"id": f"TB.ACT.{slug(split['action'])}", "display": split["action"]}
            de = dictionary.get(key(split["object"]))
            step["object"] = ({"id": de["id"], "display": de["label"], "kind": "Observable",
                               "definition": de.get("definition"), "data_type": de.get("data_type")} if de else
                              {"id": f"TB.OBJ.{slug(split['object'])}", "display": split["object"], "kind": "Object",
                               "definition": None, "data_type": None})
        steps.append(step)
    return steps


def load_dictionary():
    """데이터 사전에서 요소와 선택지를 읽는다. 키는 소문자 label."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(DICT_XLSX)
    elements = {}
    for ws in wb:
        rows = list(ws.iter_rows(values_only=True))
        if not rows or not rows[0] or "Data element ID" not in [norm(c) for c in rows[0] if c]:
            continue
        head = [norm(c) if c else "" for c in rows[0]]
        col = {name: next((i for i, h in enumerate(head) if h.startswith(name)), None) for name in (
            "Data element ID", "Data element label", "Description", "Multiple choice", "Data type",
            "Calculation", "Required", "Systematized Nomenclature", "SNOMED GPS preferred", "SNOMED GPS relationship",
            "Logical Observation", "LOINC version 2.73 long")}
        get = lambda r, name: norm(r[col[name]]) if col[name] is not None and r[col[name]] is not None else None
        current = None
        for r in rows[1:]:
            de_id, label, choice = get(r, "Data element ID"), get(r, "Data element label"), get(r, "Multiple choice")
            if not de_id or not label or (choice or "").startswith("Please check"):
                continue
            item = {"id": de_id, "label": label, "definition": get(r, "Description"), "sheet": ws.title,
                    "snomed": get(r, "Systematized Nomenclature"), "snomed_display": get(r, "SNOMED GPS preferred"),
                    "snomed_relationship": get(r, "SNOMED GPS relationship"), "loinc": get(r, "Logical Observation")}
            if (choice or "").lower().startswith("input option"):
                if current:
                    current["options"].append(item)
                continue
            current = {**item, "data_type": get(r, "Data type"), "multiple": choice == "Select all that apply",
                       "calculation": get(r, "Calculation"), "required": get(r, "Required"), "options": []}
            elements.setdefault(key(label), current)
    return elements


def convert(table_id):
    rows = load_sheet(LOGIC_XLSX, table_id)
    meta, header_at = {}, None
    for i, r in enumerate(rows):
        first = norm(r[0]) if r[0] else ""
        if first in ("Decision ID", "Business rule", "Trigger", "Hit policy indicator"):
            meta[first] = norm(r[1])
        if "Output type" in [norm(c) for c in r if c]:
            header_at = i
            break
    header = [norm(c) if c else "" for c in rows[header_at]]
    dictionary = load_dictionary()
    defaults = {key(k): v for k, v in json.loads(DEFAULTS_JSON.read_text()).items()} if DEFAULTS_JSON.exists() else {}
    notes, rules, used = [], [], {}
    parts = json.loads(ACTION_PARTS_JSON.read_text()) if ACTION_PARTS_JSON.exists() else {}

    def element(name, rule_id):
        found = dictionary.get(key(name))
        if not found:
            raise ValueError(f"{rule_id}: 데이터 사전에 없는 요소 이름 {name!r}")
        if found["label"] != norm(name):
            notes.append(f"{rule_id}: 요소 이름 표기가 사전과 다름 {name!r} → {found['label']!r}")
        used[found["id"]] = found
        return found

    for r in rows[header_at + 1:]:
        rule_id = norm(r[0]) if r[0] else ""
        if not rule_id.startswith(table_id):
            continue
        cells = dict(zip(header, r))
        conditions = []
        for column in header[1:]:
            cell = cells.get(column)
            if column in OUTPUT_COLUMNS or cell is None or norm(cell) in ("-", ""):
                continue
            for part in split_and(norm(cell)):
                c = parse_condition(part)
                de = element(c.pop("attribute"), rule_id)
                options = {key(o["label"]): o for o in de["options"]}
                value_ids = None
                if options and isinstance(c["value"], (list, str)):
                    values = c["value"] if isinstance(c["value"], list) else [c["value"]]
                    for v in values:
                        if key(v) not in options:
                            raise ValueError(f"{rule_id}: {de['label']!r}의 선택지에 없는 값 {v!r}")
                    value_ids = [options[key(v)]["id"] for v in values]
                    c["value"] = [options[key(v)]["label"] for v in values]
                conditions.append({"attribute_id": de["id"], "attribute": de["label"], **c,
                                   "value_ids": value_ids, "source_text": part})
        action = str(cells.get("Action") or "")
        actions = parse_rule_actions(action, rule_id, dictionary, parts, element)
        # 평가기가 쓰는 보기. 그래프에는 RuleAction만 들어간다
        sets = [{"attribute_id": st["object"]["id"], "attribute": st["object"]["display"], "value": st["value"]}
                for st in actions if st["action"] and st["action"]["id"] == SET_ACTION["id"]]
        output_type = norm(cells.get("Output type") or "")
        rules.append({
            "id": rule_id, "order": len(rules) + 1,
            "modality": MODALITY_DRAFT.get(output_type), "output_type": output_type,
            "conditions": conditions, "sets": sets, "actions": actions,
            "action_text": norm(action),
            "guidance": norm(cells.get("Guidance") or ""), "annotations": str(cells.get("Annotations") or "").strip(),
            "reference": str(cells.get("Reference(s)") or "").strip(), "status": "초안",
        })
    terms_ko = json.loads(TERMS_KO_JSON.read_text()) if TERMS_KO_JSON.exists() else {}
    for de in used.values():
        de.setdefault("derived", False)
        de["default_when_missing"] = defaults.get(key(de["label"]))
        # 이름은 Term으로: 원본 label + 직접 붙인 한국어 이름(초안). display는 원문 label 그대로
        ko = terms_ko.get(de["id"], [])
        de["terms"] = [{"text": de["label"], "lang": "en", "type": "preferred", "status": "검토됨"}] + [
            {"text": t, "lang": "ko", "type": "preferred" if i == 0 else "synonym", "status": "초안"}
            for i, t in enumerate(ko)]
        de["display"] = de["label"]
    for rule in rules:  # 표시용 이름을 display로 맞춘다
        for item in rule["conditions"] + rule["sets"]:
            item["attribute"] = used[item["attribute_id"]]["display"]
    table = {
        "id": meta.get("Decision ID", table_id), "business_rule": meta.get("Business rule"),
        "trigger": meta.get("Trigger"), "hit_policy": meta.get("Hit policy indicator", "").lower(),
        "source_id": SOURCE_ID, "rules": rules, "data_elements": list(used.values()), "conversion_notes": notes,
    }
    out = DATA_DIR / f"{table_id}.json"
    out.write_text(json.dumps(table, ensure_ascii=False, indent=2))
    print(f"{table['id']}: 규칙 {len(rules)}개, 조건 {sum(len(r['conditions']) for r in rules)}개, "
          f"데이터 요소 {len(used)}개 → {out}")
    for n in sorted(set(re.sub(r"^\S+: ", "", n) for n in notes)):
        print("  주의:", n)
    return table


# ---------------------------------------------------------------- eval

UNKNOWN = None


def normalize_case(table, case):
    """상황 값을 ID 기준으로 바꾼다: 요소 label → 요소 ID, 선택지 label → 선택지(Class) ID.

    모르는 요소나 선택지가 들어오면 오류로 알린다. 값이 없는 요소에 기본값이 정해져 있으면 채운다.
    """
    by_name = {}
    for de in table["data_elements"]:
        for name in [de["id"], de["display"]] + [t["text"] for t in de.get("terms", [])]:
            by_name[key(name)] = de
    normalized, assumed = {}, []
    for name, value in case.items():
        de = by_name.get(key(name))
        if de is None:
            raise SystemExit(f"알 수 없는 항목: {name!r} (이 표가 쓰는 항목: {[d['display'] for d in table['data_elements']]})")
        if value is None:
            continue
        options = {}
        for o in de["options"]:
            options[key(o["id"])] = options[key(o["label"])] = o["id"]
        if options:
            values = value if isinstance(value, list) else [value]
            unknown = [v for v in values if key(v) not in options]
            if unknown:
                raise SystemExit(f"{de['display']!r}의 선택지에 없는 값: {unknown}")
            value = [options[key(v)] for v in values]
        normalized[de["id"]] = value
    for de in table["data_elements"]:
        if de["id"] not in normalized and de.get("default_when_missing") is not None:
            normalized[de["id"]] = de["default_when_missing"]
            assumed.append(f"{de['display']} = {de['default_when_missing']}")
    return normalized, assumed


def test(condition, case):
    """조건 하나를 평가한다. 값이 없으면 UNKNOWN(None). case는 normalize_case를 거친 값."""
    attr, op = condition["attribute_id"], condition["operator"]
    present = attr in case
    if op == "is_null":
        return not present
    if op == "is_not_null":
        return present
    if not present:
        return UNKNOWN
    actual = case[attr]
    if condition.get("value_ids"):  # 비교 값이 개념(선택지): ID 집합으로 비교
        hit = bool(set(actual) & set(condition["value_ids"]))
        return hit if op in ("in", "=") else not hit
    expected = condition["value"]
    return {"=": actual == expected, "!=": actual != expected, "<": actual < expected, ">": actual > expected,
            "<=": actual <= expected, ">=": actual >= expected}[op]


def evaluate(table, case):
    """판단표를 hit policy대로 평가한다.

    결과 status: 적용 / 정보 부족 / 해당 없음.
    First 정책에서는 앞선 규칙이 '모름'이면 뒤 규칙이 맞아도 확정하지 않는다.
    """
    case, assumed = normalize_case(table, case)
    labels = {de["id"]: de["display"] for de in table["data_elements"]}
    first = table["hit_policy"].startswith("f")
    hits, missing, pending = [], [], []
    for rule in sorted(table["rules"], key=lambda r: r["order"]):
        results = [(c, test(c, case)) for c in rule["conditions"]]
        if any(v is False for _, v in results):
            continue
        unknown = list(dict.fromkeys(labels[c["attribute_id"]] for c, v in results if v is UNKNOWN))
        if unknown:
            pending.append(rule["id"])
            missing += [a for a in unknown if a not in missing]
            continue
        hits.append(rule)
        if first:
            break
    if first and hits and pending:
        result = {"status": "정보 부족", "missing": missing, "pending_rules": pending, "tentative": hits[0]["id"]}
    elif not hits:
        result = {"status": "정보 부족" if missing else "해당 없음", "missing": missing, "pending_rules": pending}
    else:
        result = {"status": "적용", "missing": missing if not first else [],
                  "rules": [{k: r[k] for k in ("id", "modality", "sets", "actions", "action_text", "guidance")} for r in hits]}
    if assumed:
        result["assumed"] = assumed
    return result


def table_from_graph(table_id):
    """Neo4j에서 판단표를 읽는다. 조건의 항목과 값은 관계(ATTRIBUTE, VALUE)에서만 가져온다."""
    from snomed_common import get_driver

    rules_query = """
    MATCH (t:DecisionTable {id:$id})<-[:PART_OF]-(r:Rule)
    CALL (r) {
      OPTIONAL MATCH (r)-[:CONDITION]->(c:RuleCondition)-[:ATTRIBUTE]->(d:Observable)
      OPTIONAL MATCH (c)-[:VALUE]->(v:Class)
      WITH c, d, collect(v.id) AS value_ids
      RETURN collect(CASE WHEN c IS NULL THEN null ELSE
        {attribute_id: d.id, operator: c.operator, value: c.value, value_ids: value_ids} END) AS conditions
    }
    CALL (r) {
      OPTIONAL MATCH (r)-[x:ACTION]->(a:RuleAction)-[:ACTION_TYPE]->(:Action {id:$set_id})
      OPTIONAL MATCH (a)-[:OBJECT]->(d:Observable)
      OPTIONAL MATCH (a)-[:VALUE]->(v:Class)
      WITH x, a, d, v ORDER BY x.order
      RETURN collect(CASE WHEN d IS NULL THEN null ELSE
        {attribute_id: d.id, attribute: d.display, value: coalesce(a.value, v.display)} END) AS sets
    }
    CALL (r) {
      OPTIONAL MATCH (r)-[x:ACTION]->(st:RuleAction)
      OPTIONAL MATCH (st)-[:ACTION_TYPE]->(a:Action)
      OPTIONAL MATCH (st)-[:OBJECT]->(o:Class)
      WITH x, st, a, o ORDER BY x.order
      RETURN collect(CASE WHEN st IS NULL THEN null ELSE
        {id: st.id, display: st.display, action: a.display, object: o.display} END) AS actions
    }
    RETURN t.hit_policy AS hit_policy, r {.id, .order, .modality, .action_text, .guidance} AS rule, conditions, sets, actions
    ORDER BY r.order
    """
    elements_query = """
    MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:CONDITION|ACTION]->(x)
    MATCH (d:Observable)
    WHERE (x)-[:ATTRIBUTE]->(d) OR ((x)-[:OBJECT]->(d) AND (x)-[:ACTION_TYPE]->(:Action {id:$set_id}))
    WITH DISTINCT d
    OPTIONAL MATCH (d)-[:HAS_OPTION]->(o:Class)
    CALL (d) { OPTIONAL MATCH (t:Term)-[:DESCRIBES]->(d) RETURN collect(t {.text, .lang, .type}) AS terms }
    RETURN d.id AS id, d.display AS display, d.default_when_missing AS default_when_missing, terms,
           [x IN collect(o {.id, label: o.display}) WHERE x.id IS NOT NULL] AS options
    """
    with get_driver() as driver, driver.session() as session:
        records = session.run(rules_query, id=table_id, set_id=SET_ACTION['id']).data()
        elements = session.run(elements_query, id=table_id, set_id=SET_ACTION['id']).data()
    if not records:
        raise SystemExit(f"그래프에 {table_id}가 없습니다. 먼저 load를 실행하세요.")
    rules = [{**rec["rule"], "conditions": rec["conditions"], "sets": rec["sets"], "actions": rec["actions"]} for rec in records]
    return {"id": table_id, "hit_policy": records[0]["hit_policy"], "rules": rules, "data_elements": elements}


# ---------------------------------------------------------------- load

LOAD_QUERIES = [
    # 출처와 판단표
    """
    MERGE (src:Source:Document {id:$source_id})
      SET src.title = 'Digital adaptation kit for tuberculosis (WHO, 2024) v1.0.0', src.example = $tag,
          src.url = 'https://smart.who.int/dak-tb/v1.0.0/', src.text_status = '확인됨'
    MERGE (t:DecisionTable {id:$table.id})
      SET t.business_rule = $table.business_rule, t.trigger = $table.trigger,
          t.hit_policy = $table.hit_policy, t.example = $tag
    MERGE (t)-[:DERIVED_FROM]->(src)
    """,
    # 데이터 요소 (조건의 attribute 어휘)
    """
    UNWIND $table.data_elements AS de
    MERGE (d:Class {id:de.id})
      SET d:Observable, d.status = '초안', d.display = de.display, d.definition = de.definition, d.data_type = de.data_type, d.multiple = de.multiple,
          d.calculation = de.calculation, d.derived = de.derived,
          d.default_when_missing = de.default_when_missing, d.example = $tag
      REMOVE d.label
    WITH d, de
    UNWIND range(0, size(de.terms) - 1) AS i
    WITH d, de.terms[i] AS term, i
    MERGE (t:Term {id:'T-' + d.id + '-' + toString(i + 1)})
      SET t.text = term.text, t.lang = term.lang, t.type = term.type, t.status = term.status, t.example = $tag
    MERGE (t)-[:DESCRIBES]->(d)
    """,
    # 선택지는 Class. 이름은 Term으로, 외부 코드는 SAME_AS로
    """
    UNWIND $options AS opt
    MATCH (d:Observable {id:opt.de_id})
    MERGE (c:Class {id:opt.id})
      SET c:Finding, c.display = opt.label, c.definition = opt.definition, c.status = '초안', c.example = $tag
    MERGE (d)-[:HAS_OPTION]->(c)
    MERGE (t:Term {id:'T-' + opt.id})
      SET t.text = opt.label, t.lang = 'en', t.type = 'preferred', t.example = $tag
    MERGE (t)-[:DESCRIBES]->(c)
    FOREACH (_ IN CASE WHEN opt.snomed IS NULL THEN [] ELSE [1] END |
      MERGE (x:ExternalConcept {system:'SNOMED CT', code:opt.snomed})
        SET x.display = opt.snomed_display, x.example = $tag
      MERGE (c)-[s:SAME_AS]->(x) SET s.relationship = opt.snomed_relationship)
    """,
    # 규칙
    """
    MATCH (t:DecisionTable {id:$table.id})
    UNWIND $table.rules AS rule
    MERGE (r:Rule {id:rule.id})
      SET r.order = rule.order, r.modality = rule.modality, r.output_type = rule.output_type,
          r.action_text = rule.action_text, r.guidance = rule.guidance, r.annotations = rule.annotations,
          r.text = rule.guidance, r.status = rule.status, r.example = $tag
    MERGE (r)-[:PART_OF]->(t)
    """,
    # 조건: 무엇을 보는지는 ATTRIBUTE 관계로만
    """
    UNWIND $conditions AS c
    MATCH (r:Rule {id:c.rule_id}), (d:Observable {id:c.attribute_id})
    MERGE (cn:RuleCondition {id:c.id})
      SET cn.operator = c.operator, cn.value = c.value, cn.unit = c.unit,
          cn.source_text = c.source_text, cn.example = $tag
    MERGE (r)-[:CONDITION]->(cn)
    MERGE (cn)-[:ATTRIBUTE]->(d)
    """,
    # 조건의 비교 값이 개념이면 VALUE 관계로만
    """
    UNWIND $conditions AS c
    MATCH (cn:RuleCondition {id:c.id})
    UNWIND c.value_ids AS value_id
    MATCH (v:Class {id:value_id})
    MERGE (cn)-[:VALUE]->(v)
    """,
    # 조건의 표시용 문장: 항목 display + 연산자 + 값. 관계에서 조립하며 판단에는 쓰지 않는다
    """
    MATCH (:DecisionTable {id:$table.id})<-[:PART_OF]-(:Rule)-[:CONDITION]->(cn:RuleCondition)-[:ATTRIBUTE]->(d:Observable)
    OPTIONAL MATCH (cn)-[:VALUE]->(v:Class)
    WITH cn, d, v ORDER BY v.display
    WITH cn, d, collect(v.display) AS vs
    SET cn.display = d.display + ' ' + cn.operator + CASE
      WHEN size(vs) > 0 THEN ' ' + reduce(acc = head(vs), x IN tail(vs) | acc + ', ' + x)
      WHEN cn.value IS NOT NULL THEN ' ' + toString(cn.value) + coalesce(' ' + cn.unit, '')
      ELSE '' END
    """,
    # 출력
    """
    UNWIND $steps AS s
    MATCH (r:Rule {id:s.rule_id})
    MERGE (st:RuleAction {id:s.id})
      SET st.display = s.display, st.value = s.value, st.status = '초안', st.example = $tag
    MERGE (r)-[x:ACTION]->(st) SET x.order = s.order
    """,
    """
    UNWIND $steps AS s
    WITH s WHERE s.action_id IS NOT NULL
    MATCH (st:RuleAction {id:s.id})
    MERGE (a:Class {id:s.action_id})
      SET a:Action, a.display = s.action_display, a.status = '초안', a.example = $tag
    MERGE (t:Term {id:'T-' + s.action_id})
      SET t.text = s.action_display, t.lang = 'en', t.type = 'preferred', t.status = '초안', t.example = $tag
    MERGE (t)-[:DESCRIBES]->(a)
    MERGE (st)-[:ACTION_TYPE]->(a)
    """,
    """
    UNWIND $steps AS s
    WITH s WHERE s.object_id IS NOT NULL
    MATCH (st:RuleAction {id:s.id})
    MERGE (o:Class {id:s.object_id})
      ON CREATE SET o.display = s.object_display, o.definition = s.object_definition, o.data_type = s.object_data_type,
                    o.status = '초안', o.example = $tag
    FOREACH (_ IN CASE WHEN s.object_kind = 'Observable' THEN [1] ELSE [] END | SET o:Observable)
    FOREACH (_ IN CASE WHEN s.object_kind = 'Object' THEN [1] ELSE [] END | SET o:Object)
    MERGE (t:Term {id:'T-' + s.object_id})
      ON CREATE SET t.text = s.object_display, t.lang = 'en', t.type = 'preferred', t.status = '초안', t.example = $tag
    MERGE (t)-[:DESCRIBES]->(o)
    MERGE (st)-[:OBJECT]->(o)
    """,
    """
    UNWIND $steps AS s
    WITH s WHERE s.value_id IS NOT NULL
    MATCH (st:RuleAction {id:s.id}), (v:Class {id:s.value_id})
    MERGE (st)-[:VALUE]->(v)
    """,
]

# 적재 후 검증
CHECK_QUERIES = {
    "RuleAction이 없는 규칙": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(r:Rule)
        WHERE NOT (r)-[:ACTION]->(:RuleAction)
        RETURN collect(r.id) AS ids""",
    "값 지정인데 대상이 하나가 아니거나 값이 정확히 하나가 아닌 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)-[:ACTION_TYPE]->(:Action {id:$set_id})
        WITH a, COUNT { (a)-[:OBJECT]->() } AS objects,
             (CASE WHEN a.value IS NULL THEN 0 ELSE 1 END) + COUNT { (a)-[:VALUE]->() } AS vals
        WHERE objects <> 1 OR vals <> 1
        RETURN collect(a.id) AS ids""",
    "값 지정이 아닌데 값이 있는 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)
        WHERE NOT (a)-[:ACTION_TYPE]->(:Action {id:$set_id}) AND (a.value IS NOT NULL OR (a)-[:VALUE]->())
        RETURN collect(a.id) AS ids""",
}


def as_number(value):
    """5.0처럼 정수인 실수는 정수로 저장한다."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def load(table_id, reset):
    from snomed_common import get_driver

    table = json.loads((DATA_DIR / f"{table_id}.json").read_text())
    conditions, options = [], []
    for rule in table["rules"]:
        for i, c in enumerate(rule["conditions"], 1):
            coded = bool(c.get("value_ids"))
            conditions.append({"rule_id": rule["id"], "id": f"{rule['id']}.C{i}", "attribute_id": c["attribute_id"],
                               "operator": c["operator"], "value": None if coded else as_number(c.get("value")),
                               "value_ids": c.get("value_ids") or [], "unit": c.get("unit"),
                               "source_text": c["source_text"]})
    for de in table["data_elements"]:
        for o in de["options"]:
            snomed = (o.get("snomed") or "").strip()
            options.append({**o, "de_id": de["id"], "snomed": snomed if snomed.isdigit() else None})
    steps = [{"rule_id": rule["id"], "id": st["id"], "order": st["order"], "display": st["display"],
              "action_id": (st["action"] or {}).get("id"), "action_display": (st["action"] or {}).get("display"),
              "object_id": (st["object"] or {}).get("id"), "object_display": (st["object"] or {}).get("display"),
              "object_kind": (st["object"] or {}).get("kind"), "object_definition": (st["object"] or {}).get("definition"),
              "object_data_type": (st["object"] or {}).get("data_type"),
              "value": None if st.get("value_id") else as_number(st.get("value")), "value_id": st.get("value_id")}
             for rule in table["rules"] for st in rule["actions"]]
    with get_driver() as driver, driver.session() as session:
        if reset:
            session.run("MATCH (n {example:$tag}) DETACH DELETE n", tag=EXAMPLE_TAG)
        session.run("DROP CONSTRAINT dataelement_id IF EXISTS")
        session.run("DROP CONSTRAINT actionstep_id IF EXISTS")
        for label in ("DecisionTable", "RuleAction", "RuleCondition"):
            session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE")
        for query in LOAD_QUERIES:
            session.run(query, table=table, conditions=conditions, options=options, steps=steps,
                        source_id=SOURCE_ID, tag=EXAMPLE_TAG).consume()
        for name, query in CHECK_QUERIES.items():
            bad = session.run(query, id=table_id, set_id=SET_ACTION["id"]).single()["ids"]
            if bad:
                raise SystemExit(f"검증 실패: {name} {bad}")
    print(f"{table_id}: 규칙 {len(table['rules'])}개, 조건 {len(conditions)}개 적재. "
          f"삭제: MATCH (n {{example:'{EXAMPLE_TAG}'}}) DETACH DELETE n")


# ---------------------------------------------------------------- main


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["convert", "load", "eval"])
    parser.add_argument("--table", default="TB.E4.7.DT")
    parser.add_argument("--case", help="상황 값 JSON (데이터 요소 label 또는 ID: 값)")
    parser.add_argument("--cases", help="상황 목록 JSON 파일 [{name, case, expect}]")
    parser.add_argument("--from-graph", action="store_true", help="JSON 대신 Neo4j에서 규칙을 읽어 평가")
    parser.add_argument("--reset", action="store_true", help="load 전에 이 예제의 노드를 모두 지움")
    args = parser.parse_args()

    if args.command == "convert":
        convert(args.table)
    elif args.command == "load":
        load(args.table, args.reset)
    else:
        table = table_from_graph(args.table) if args.from_graph else json.loads((DATA_DIR / f"{args.table}.json").read_text())
        if args.cases:
            passed = 0
            cases = json.loads(Path(args.cases).read_text())
            for item in cases:
                result = evaluate(table, item["case"])
                got = result["rules"][0]["id"] if result["status"] == "적용" else result["status"]
                ok = got == item["expect"]
                passed += ok
                extra = "".join(f" ({name}: {', '.join(result[k])})" for k, name in (("missing", "부족"), ("assumed", "가정")) if result.get(k))
                print(f"{'✅' if ok else '❌'} {item['name']}: 기대 {item['expect']} / 결과 {got}{extra}")
            print(f"{passed}/{len(cases)} 통과")
        else:
            print(json.dumps(evaluate(table, json.loads(args.case)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
