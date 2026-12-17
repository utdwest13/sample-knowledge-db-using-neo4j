"""WHO SMART Guidelines DAK 판단표(decision table)를 Knowledge DB 규칙으로 옮기는 실험.

엑셀 판단표 한 장을 읽어 Rule / RuleCondition / RuleAction 구조로 바꾸고(convert), Neo4j에 넣고(load),
상황(환자 상태 값)을 넣어 어느 규칙이 적용되는지 판단한다(eval).

원본 엑셀과 변환 결과는 gitignore된 data/ 아래에 둔다 (WHO DAK: CC BY-NC-SA 3.0 IGO).

사용법:
    python scripts/dak_decision_table.py convert --table TB.E4.7.DT
    python scripts/dak_decision_table.py eval --table TB.E4.7.DT --case '{"Age": 0.5, ...}'
    python scripts/dak_decision_table.py eval --table TB.E4.7.DT --cases data/tb_dak/cases.json
    python scripts/dak_decision_table.py load --table TB.E4.7.DT --reset  # Neo4j 필요
    python scripts/dak_decision_table.py convert --table all       # 결정표 전체
    python scripts/dak_decision_table.py load --table all --reset  # 변환한 표 전체

모델:
    (:Rule)-[:PART_OF]->(:DecisionTable)-[:DERIVED_FROM]->(:Source)
    (:Rule)-[:CONDITION]->(:RuleCondition {operator, value, unit})-[:ATTRIBUTE]->(:Class:Observable)
    범위 비교(12 'year' > "Age" ≥ 2 'year')는 RuleCondition 둘로 나눈다. 계산식 조건(Today () - "X" < n)은
    RuleCondition에 transform: 'years_since'를 두는 임시 방식이다.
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
import difflib
import json
import re
import warnings
from collections import Counter
from datetime import date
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

# modality(권고의 방향과 강도)는 결정표에 없다. 강도와 근거 확실성은 각 행의 Reference가 가리키는
# 가이드라인 원문에서 확인해 채워야 하므로, 확인 전에는 "미지정"으로 둔다 (docs/profiles/clinical.md).
# 시스템이 하는 일(Output type: PlanDefinition, MedicationRequest 등)은 modality가 아니라 output_type에 둔다.
MODALITY_UNSPECIFIED = "미지정"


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
    ws = next(s for s in wb if s.title.split()[0] == title_part)
    # 병합된 칸은 맨 위 칸의 값을 아래 칸이 물려받는다.
    for rng in list(ws.merged_cells.ranges):
        value = ws.cell(rng.min_row, rng.min_col).value
        ws.unmerge_cells(str(rng))
        for row in ws.iter_rows(rng.min_row, rng.max_row, rng.min_col, rng.max_col):
            for cell in row:
                cell.value = value
    return [list(r) for r in ws.iter_rows(values_only=True)]


def split_and(expr):
    """따옴표와 괄호 밖의 ' and '로 나눈다. 이름이나 값 안의 and("Signs and symptoms of")는 나누지 않는다."""
    parts, depth, quote, buf, i = [], 0, None, "", 0
    while i < len(expr):
        ch = expr[i]
        if quote:
            # 닫는 따옴표. 원문에 '…"처럼 짝이 안 맞는 곳이 있어, 다른 따옴표라도 뒤가 식의 끝이거나
            # 닫는 괄호, and/or이면 닫힌 것으로 본다
            if ch == quote or (ch in "'\"" and re.match(r"\s*($|\)|\s(and|or)\s)", expr[i + 1:], flags=re.I)):
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0:
            m = re.match(r"\s+and\s+", expr[i:], flags=re.I)
            if m:
                parts.append(buf)
                buf, i = "", i + m.end()
                continue
        buf += ch
        i += 1
    parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "=", "!=": "!="}
OP = r"(!=|=|≥|≤|>=|<=|<|>)"
QUANTITY = r"([\d.]+)(?:\s*'([^']+)')?"


def parse_value(rhs):
    """비교 값 하나: 수(단위가 있을 수 있음), 참/거짓, 그 밖에는 문자열."""
    rhs = rhs.strip()
    q = re.fullmatch(QUANTITY, rhs)
    if q:
        return {"value": float(q[1]), **({"unit": q[2]} if q[2] else {})}
    if rhs.upper() in ("TRUE", "FALSE"):
        return {"value": rhs.upper() == "TRUE"}
    return {"value": rhs.strip("'\"")}


def parse_condition(expr, notes=None):
    """조건식 하나를 조건 목록 [{attribute, operator, value, unit}]으로 바꾼다.

    범위 비교(12 'year' > "Age" ≥ 2 'year')는 조건 둘이 된다. 원문의 표기 흔들림(괄호·따옴표 짝)은
    받아들이되 notes에 남긴다.
    """
    notes = notes if notes is not None else []
    e = norm(expr)
    # 식 전체를 감싼 괄호. 원문에 닫는 괄호가 빠진 곳도 있다
    if e.startswith("(") and not re.match(r"\(\s*\)", e):
        if not e.endswith(")"):
            notes.append(f"닫는 괄호가 없는 조건식 {expr!r}")
        e = e[1:].rstrip(")").strip()
    m = re.fullmatch(r'not \(\s*"([^"]+)" in "([^"]+)"\s*\)', e, flags=re.I)
    if m:
        return [{"attribute": m[1], "operator": "not_in", "value": m[2]}]
    # 목록: "X" in "a, b" 가 기본. 'a, b' / (a, b) / 'a, b" 도 원문에 있다
    m = re.fullmatch(r'"([^"]+)" (not in|in) ([\'"(])(.+?)[\'")]', e, flags=re.I)
    if m:
        if m[3] != '"' or not e.endswith('"'):
            notes.append(f"목록 표기가 표준(\"a, b\")과 다른 조건식 {expr!r}")
        return [{"attribute": m[1], "operator": "not_in" if m[2].lower() == "not in" else "in", "value": m[4]}]
    m = re.fullmatch(r'"([^"]+)" IS (NOT )?NULL', e, flags=re.I)
    if m:
        return [{"attribute": m[1], "operator": "is_not_null" if m[2] else "is_null", "value": None}]
    # 계산식: Today () - "X" < n. X(연도)로부터 지난 햇수를 비교한다
    m = re.fullmatch(rf'Today\s*\(\s*\)\s*-\s*"([^"]+)"\s*{OP}\s*{QUANTITY}', e, flags=re.I)
    if m:
        return [{"attribute": m[1], "operator": OPERATORS[m[2]], "value": float(m[3]), "unit": m[4] or "year",
                 "transform": "years_since"}]
    # 범위: a OP "X" OP b
    m = re.fullmatch(rf'{QUANTITY}\s*{OP}\s*"([^"]+)"\s*{OP}\s*{QUANTITY}', e)
    if m:
        return [{"attribute": m[4], "operator": FLIP[OPERATORS[m[3]]], **parse_value(m[1] + (f" '{m[2]}'" if m[2] else ""))},
                {"attribute": m[4], "operator": OPERATORS[m[5]], **parse_value(m[6] + (f" '{m[7]}'" if m[7] else ""))}]
    # 값이 왼쪽: a OP "X"
    m = re.fullmatch(rf'{QUANTITY}\s*{OP}\s*"([^"]+)"', e)
    if m:
        return [{"attribute": m[4], "operator": FLIP[OPERATORS[m[3]]], **parse_value(m[1] + (f" '{m[2]}'" if m[2] else ""))}]
    m = re.fullmatch(rf'"([^"]+)"\s*{OP}\s*(.+)', e)
    if m:
        return [{"attribute": m[1], "operator": OPERATORS[m[2]], **parse_value(m[3])}]
    # 요소 이름의 닫는 따옴표가 빠진 원문: "X = 'v'
    m = re.fullmatch(rf'"([^"=<>!≥≤]+?)\s*{OP}\s*(.+)', e)
    if m:
        notes.append(f"요소 이름의 닫는 따옴표가 없는 조건식 {expr!r}")
        return [{"attribute": m[1], "operator": OPERATORS[m[2]], **parse_value(m[3])}]
    raise ValueError(f"해석하지 못한 조건식: {expr!r}")


def match_key(text):
    """이름·선택지를 견줄 때 쓰는 키: 대소문자, 공백, 줄표 종류(– — -)의 차이를 무시한다."""
    return re.sub("[\u2010-\u2015\u2212]", "-", key(text))


def match_options(raw, options):
    """목록 값 문자열을 선택지로 나눈다. 선택지 label에 쉼표가 들어 있을 수 있어, 쉼표로 자른 조각을
    선택지와 맞을 때까지 이어 붙인다. 돌려주는 것: [(원문 조각, 선택지 또는 None)]"""
    pieces = [norm(p) for p in raw.split(",")] if isinstance(raw, str) else [norm(p) for p in raw]
    if isinstance(raw, str) and match_key(raw) in options:
        return [(norm(raw), options[match_key(raw)])]
    found, i = [], 0
    while i < len(pieces):
        for j in range(len(pieces), i, -1):
            joined = ", ".join(pieces[i:j])
            if match_key(joined) in options:
                found.append((joined, options[match_key(joined)]))
                i = j
                break
        else:
            found.append((pieces[i], None))
            i += 1
    return found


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
                option = {match_key(o["label"]): o for o in de.get("options", [])}.get(match_key(value))
                if option:
                    step["value_id"], value = option["id"], option["label"]
            step["action"] = dict(SET_ACTION)
            step["object"] = {"id": de["id"], "display": de["label"], "kind": "Observable",
                              "definition": de.get("definition"), "data_type": de.get("data_type")}
            step["value"] = value
        elif split:
            step["action"] = {"id": f"TB.ACT.{slug(split['action'])}", "display": split["action"]}
            de = dictionary.get(match_key(split["object"]))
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
            elements.setdefault(match_key(label), current)
    return elements


def decision_sheets():
    """원본 엑셀에서 결정표 시트의 이름(첫 낱말)을 모은다. 일정표(.S)는 형식이 달라 뺀다."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(LOGIC_XLSX, read_only=True)
    names = [ws.title.split()[0] for ws in wb if ws.title.startswith("TB.")]
    return [n for n in names if not n.endswith(".S")]


def convert(table_id):
    rows = load_sheet(LOGIC_XLSX, table_id)
    meta, header_at = {}, None
    for i, r in enumerate(rows):
        first = norm(r[0]) if r[0] else ""
        names = {"decision id": "Decision ID", "business rule": "Business rule", "trigger": "Trigger",
                 "hit policy indicator": "Hit policy indicator"}  # 원문에 대소문자가 다른 표가 있다
        if key(first) in names:
            meta[names[key(first)]] = norm(r[1])
        if "Output type" in [norm(c) for c in r if c]:
            header_at = i
            break
    if header_at is None:
        raise ValueError(f"{table_id}: 'Output type' 열이 없습니다. 결정표 형식이 아닙니다 (일정표 등).")
    header = [norm(c) if c else "" for c in rows[header_at]]
    decision_id = meta.get("Decision ID", table_id)
    dictionary = load_dictionary()
    defaults = {key(k): v for k, v in json.loads(DEFAULTS_JSON.read_text()).items()} if DEFAULTS_JSON.exists() else {}
    notes, rules, used = [], [], {}
    if decision_id != table_id:
        notes.append(f"{table_id}: 시트 이름과 Decision ID가 다름 → {decision_id!r}를 표의 ID로 씀")
    parts = json.loads(ACTION_PARTS_JSON.read_text()) if ACTION_PARTS_JSON.exists() else {}

    def element(name, rule_id):
        """요소 이름을 데이터 사전에서 찾는다. 표기가 조금 다르면 가장 가까운 요소로 잇고, 없으면
        사전에 없는 임시 요소를 세운다. 어느 쪽이든 변환 메모에 남긴다."""
        found = dictionary.get(match_key(name))
        if not found:
            close = difflib.get_close_matches(match_key(name), dictionary.keys(), n=1, cutoff=0.75)
            if close:
                found = dictionary[close[0]]
                notes.append(f"{rule_id}: 사전에 없는 요소 이름 {norm(name)!r} → 가장 가까운 {found['label']!r}로 연결")
            else:
                found = dictionary[match_key(name)] = {
                    "id": f"TB.X.DE.{slug(name)}", "label": norm(name), "definition": None, "sheet": None,
                    "data_type": None, "multiple": False, "calculation": None, "required": None, "options": [],
                    "not_in_dictionary": True}
                notes.append(f"{rule_id}: 사전에 없는 요소 이름 {norm(name)!r} → 임시 요소로 등록")
        elif found["label"] != norm(name):
            notes.append(f"{rule_id}: 요소 이름 표기가 사전과 다름 {name!r} → {found['label']!r}")
        used[found["id"]] = found
        return found

    for r in rows[header_at + 1:]:
        rule_id = norm(r[0]) if r[0] else ""
        if not rule_id.startswith(decision_id):
            continue
        cells = dict(zip(header, r))
        conditions = []
        for column in header[1:]:
            cell = cells.get(column)
            if column in OUTPUT_COLUMNS or cell is None or norm(cell) in ("-", ""):
                continue
            for part in split_and(norm(cell)):
                part_notes = []
                parsed = parse_condition(part, part_notes)
                notes.extend(f"{rule_id}: {n}" for n in part_notes)
                for c in parsed:
                    de = element(c.pop("attribute"), rule_id)
                    options = {match_key(o["label"]): o for o in de["options"]}
                    value_ids = None
                    if isinstance(c["value"], str) and options:
                        matched = []
                        for text, option in match_options(c["value"], options):
                            if option is None:
                                # 사전의 선택지 목록에 없는 값: 임시 선택지로 세우고 메모에 남긴다
                                option = {"id": f"{de['id']}.X.{slug(text)}", "label": text, "definition": None,
                                          "not_in_dictionary": True}
                                de["options"].append(option)
                                options[match_key(text)] = option
                                notes.append(f"{rule_id}: {de['label']!r}의 선택지에 없는 값 {text!r} → 임시 선택지로 등록")
                            matched.append(option)
                        value_ids = [o["id"] for o in matched]
                        c["value"] = [o["label"] for o in matched]
                    elif isinstance(c["value"], str):
                        # 선택지가 정의되지 않은 요소를 글자 값과 비교: 글자 그대로 둔다
                        if c["operator"] in ("in", "not_in"):
                            c["value"] = [norm(v) for v in c["value"].split(",")]
                        notes.append(f"{rule_id}: {de['label']!r}(자료형 {de['data_type']})에 선택지가 없는데 "
                                     f"글자 값 {c['value']!r}과 비교")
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
            "modality": MODALITY_UNSPECIFIED, "evidence_certainty": None, "output_type": output_type,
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
        "id": decision_id, "sheet": table_id, "business_rule": meta.get("Business rule"),
        "trigger": meta.get("Trigger"), "hit_policy": meta.get("Hit policy indicator", "").lower(),
        "source_id": SOURCE_ID, "rules": rules, "data_elements": list(used.values()), "conversion_notes": notes,
    }
    out = DATA_DIR / f"{decision_id}.json"
    out.write_text(json.dumps(table, ensure_ascii=False, indent=2))
    print(f"{table['id']}: 규칙 {len(rules)}개, 조건 {sum(len(r['conditions']) for r in rules)}개, "
          f"데이터 요소 {len(used)}개 → {out}")
    counts = Counter(re.sub(r"^\S+: ", "", n) for n in notes)
    for n, count in sorted(counts.items()):
        print(f"  주의: {n}" + (f" (규칙 {count}개)" if count > 1 else ""))
    return table


# ---------------------------------------------------------------- eval

UNKNOWN = None
YEARS_PER_UNIT = {"month": 1 / 12, "week": 7 / 365.25, "day": 1 / 365.25}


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
    if condition.get("transform") == "years_since":  # Today() - X: X(연도)로부터 지난 햇수. 결과가 평가하는 날에 따라 달라진다
        actual = date.today().year - actual
    elif condition.get("unit") in YEARS_PER_UNIT:  # 기간은 년으로 맞춘다 (상황 값의 Age는 년)
        expected = expected * YEARS_PER_UNIT[condition["unit"]]
    if op in ("in", "not_in"):  # 선택지가 없는 요소를 글자 목록과 비교
        hit = bool(set(actual if isinstance(actual, list) else [actual]) & set(expected))
        return hit if op == "in" else not hit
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
                  "rules": [{k: r[k] for k in ("id", "modality", "output_type", "sets", "actions", "action_text", "guidance")} for r in hits]}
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
        {attribute_id: d.id, operator: c.operator, value: c.value, unit: c.unit, transform: c.transform,
         value_ids: value_ids} END) AS conditions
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
    RETURN t.hit_policy AS hit_policy, r {.id, .order, .modality, .output_type, .action_text, .guidance} AS rule, conditions, sets, actions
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
          d.default_when_missing = de.default_when_missing, d.not_in_dictionary = de.not_in_dictionary, d.example = $tag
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
      SET c:Finding, c.display = opt.label, c.definition = opt.definition, c.status = '초안',
          c.not_in_dictionary = opt.not_in_dictionary, c.example = $tag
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
      SET r.order = rule.order, r.modality = rule.modality, r.evidence_certainty = rule.evidence_certainty, r.output_type = rule.output_type,
          r.action_text = rule.action_text, r.guidance = rule.guidance, r.annotations = rule.annotations,
          r.reference = rule.reference,
          r.text = rule.guidance, r.status = rule.status, r.example = $tag
    MERGE (r)-[:PART_OF]->(t)
    """,
    # 조건: 무엇을 보는지는 ATTRIBUTE 관계로만
    """
    UNWIND $conditions AS c
    MATCH (r:Rule {id:c.rule_id}), (d:Observable {id:c.attribute_id})
    MERGE (cn:RuleCondition {id:c.id})
      SET cn.operator = c.operator, cn.value = c.value, cn.unit = c.unit, cn.transform = c.transform,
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
      WHEN cn.value IS NOT NULL THEN ' ' + toString(cn.value) + coalesce(' ' + cn.unit, '') +
        CASE WHEN cn.transform IS NULL THEN '' ELSE ' (' + cn.transform + ')' END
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
    for de in table["data_elements"]:
        de.setdefault("not_in_dictionary", None)
    conditions, options = [], []
    for rule in table["rules"]:
        for i, c in enumerate(rule["conditions"], 1):
            coded = bool(c.get("value_ids"))
            conditions.append({"rule_id": rule["id"], "id": f"{rule['id']}.C{i}", "attribute_id": c["attribute_id"],
                               "operator": c["operator"], "value": None if coded else as_number(c.get("value")),
                               "value_ids": c.get("value_ids") or [], "unit": c.get("unit"),
                               "transform": c.get("transform"),
                               "source_text": c["source_text"]})
    for de in table["data_elements"]:
        for o in de["options"]:
            snomed = (o.get("snomed") or "").strip()
            options.append({"definition": None, "snomed_display": None, "snomed_relationship": None,
                            "not_in_dictionary": None, **o, "de_id": de["id"],
                            "snomed": snomed if snomed.isdigit() else None})
    steps = [{"rule_id": rule["id"], "id": st["id"], "order": st["order"], "display": st["display"],
              "action_id": (st["action"] or {}).get("id"), "action_display": (st["action"] or {}).get("display"),
              "object_id": (st["object"] or {}).get("id"), "object_display": (st["object"] or {}).get("display"),
              "object_kind": (st["object"] or {}).get("kind"), "object_definition": (st["object"] or {}).get("definition"),
              "object_data_type": (st["object"] or {}).get("data_type"),
              "value": None if st.get("value_id") else as_number(st.get("value")), "value_id": st.get("value_id")}
             for rule in table["rules"] for st in rule["actions"]]
    failures = []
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
                failures.append(f"{table_id}: {name} {len(bad)}건 {bad[:5]}")
    print(f"{table_id}: 규칙 {len(table['rules'])}개, 조건 {len(conditions)}개 적재. "
          f"삭제: MATCH (n {{example:'{EXAMPLE_TAG}'}}) DETACH DELETE n")
    return failures


# ---------------------------------------------------------------- main


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["convert", "load", "eval"])
    parser.add_argument("--table", default="TB.E4.7.DT", help="표 ID. convert와 load는 all도 받는다")
    parser.add_argument("--case", help="상황 값 JSON (데이터 요소 label 또는 ID: 값)")
    parser.add_argument("--cases", help="상황 목록 JSON 파일 [{name, case, expect}]")
    parser.add_argument("--from-graph", action="store_true", help="JSON 대신 Neo4j에서 규칙을 읽어 평가")
    parser.add_argument("--reset", action="store_true", help="load 전에 이 예제의 노드를 모두 지움")
    args = parser.parse_args()

    if args.command == "convert":
        failed = []
        for sheet in (decision_sheets() if args.table == "all" else [args.table]):
            try:
                convert(sheet)
            except ValueError as error:
                failed.append(sheet)
                print(f"{sheet}: 변환 실패 - {error}")
        if failed:
            raise SystemExit(f"변환하지 못한 표: {failed}")
    elif args.command == "load":
        tables = sorted(f.stem for f in DATA_DIR.glob("TB.*.DT.json")) if args.table == "all" else [args.table]
        failures = []
        for i, table_id in enumerate(tables):  # 표 전체를 넣은 뒤 검증 결과를 한꺼번에 알린다
            failures += load(table_id, args.reset and i == 0)
        if failures:
            raise SystemExit("검증 실패:\n  " + "\n  ".join(failures))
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
