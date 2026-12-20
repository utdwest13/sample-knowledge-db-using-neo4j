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
    python scripts/dak_decision_table.py link                      # 표를 부르는 행위만 다시 이음 (load 끝에도 실행됨)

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
    (:RuleAction)-[:OBJECT]->(:RuleAction)          대상이 행위일 때. 권고받는 일처럼 문구 안에 든 행위
    (:RuleAction)-[:REFINEMENT]->(:RuleRefinement {attribute, operator})-[:VALUE]->(:Class)
                                                    행위의 구체화. 그 행위를 더 구체적으로 만든다 ("(except FLQ)": 대상 NOT_IS_A …)
    (:RuleAction)-[:VALUE]->(:Class)                값 지정이 정한 값(개념일 때), 제안이 내놓은 후보
    값 지정("Set X = V")도 RuleAction이다: ACTION_TYPE이 Set(TB.ACT.set), OBJECT가 항목,
    값은 참/거짓·숫자면 속성 value에, 개념이면 VALUE 관계에 둔다.
    제안("Propose regimens: A, B")과 선택("Select regimen")도 RuleAction이다: ACTION_TYPE이
    Propose(TB.ACT.propose) / Select(TB.ACT.select), OBJECT가 고를 항목이고, 제안의 VALUE가 후보(여럿)다.
    문구에 항목이 적혀 있지 않아, 제안의 항목은 후보가 어느 항목의 선택지인지로 정하고 선택의 항목은
    같은 규칙의 제안에서 가져온다. 후보로 정하지 못해 같은 표의 다른 제안에서 가져온 항목은 OBJECT 관계에
    basis '같은 표'를 남긴다. 사전에 없는 후보 이름은 임시 선택지(not_in_dictionary)로 세우고,
    사람이 짝지으면(option_pairs.json) 그 선택지로 잇는다 (resolve_choices).
    한 행에 행위가 여럿일 수 있어 행위마다 노드를 세운다. 동사·대상 분해는 사람이 붙인 초안이다(action_parts.json).
    시스템이 의료진에게 권고하는 문구("Recommend to the health worker to …")는 유형이 Recommend이고, 권고받는 행위를
    RuleAction으로 세워 OBJECT로 가리킨다. 안쪽 행위는 규칙에 ACTION으로 붙지 않는다. 규칙이 하게 하는 행위가 아니라
    그 행위가 다루는 행위이기 때문이며, 평가기와 예약된 유형의 검증은 규칙에 직접 붙은 행위만 본다.
    권고받는 일이 둘인 문구는 아직 유형만 붙이고 대상을 두지 않는다 (대상이 둘이면 "둘 중 하나"로 읽히므로).
    조건(RuleCondition)은 "규칙이 언제 적용되는가"이고 Rule에만 붙는다(표의 입력 칸, 환자 값과 비교). 행위 문구 안에서
    그 행위를 더 구체적으로 만드는 말은 조건이 아니라 구체화(RuleRefinement)다. 좁히는 말(제외)과 정보를 더하는 말(기준,
    수단, 시기)이 한 종류이고 연산자가 가른다. 항목이 아니라 행위의 자리를 보므로 ATTRIBUTE 관계 대신 attribute
    속성('대상')을 쓰고, 연산자는 IS_A / NOT_IS_A다. 평가기는 조건만 평가하고, 구체화는 행위와 함께 그대로 돌려준다.
    지금 담은 것은 대상의 제외("(except FLQ)")뿐이다 (docs/profiles/clinical.md '행위의 구체화: RuleRefinement').
    검증: 모든 Rule에 RuleAction이 하나 이상. Set이면 OBJECT 하나와 값 하나. Propose이면 OBJECT 하나와 그 항목의
    선택지인 후보 하나 이상. Select이면 OBJECT 하나, 값 없음, 같은 규칙에 같은 항목의 Propose 하나. 그 밖에는 값 없음.
    대상이 행위이면 대상은 그것 하나. 대상인 행위는 유형이 있고 값이 없으며, 규칙에 직접 붙지 않고 한 행위의 대상이기만 하다.
    REFINEMENT는 RuleRefinement만 가리키고, 그 attribute와 operator가 목록 안이며 값(Class)이 정확히 하나다. '대상'을
    보는 구체화이면 그 행위에 Class인 대상이 있다. RuleRefinement는 RuleAction 한 곳에만 붙는다. RuleAction에는
    CONDITION이 붙지 않고, 규칙의 조건은 RuleCondition이며 Rule 한 곳에만 붙고 항목(ATTRIBUTE)이 정확히 하나다.
    (:DecisionTable)-[:TRIGGER {basis}]->(:RuleAction)   이 표를 부르는 행위. 여럿이면 그중 하나만 실행돼도 표를 쓴다
    표의 Trigger 칸은 그 표가 쓰이는 활동(ID + 이름)이고 t.trigger에 원문 그대로 둔다. 다른 표의 행위 문구가
    그 활동 이름과 같으면 basis '이름 일치'로, 문구가 달라 직접 짝지은 것(trigger_pairs.json, 초안)은
    basis '짝지음'으로 잇는다 (link_triggers).
조건이 "무엇을 보는지"는 ATTRIBUTE 관계로만 나타낸다 (Condition에 이름을 복사하지 않는다).
평가(eval)는 아는 사실만으로 말할 수 있는 것을 세 가지로 돌려준다: 확정된 규칙(rules), 후보 규칙(candidate_rules,
규칙마다 기다리는 조건 waiting), 필요한 정보(missing). 조건이 필수인지 선택인지는 가리지 않는다 (evaluate).
값이 없음을 보는 조건(is NULL)으로 맞은 규칙에는 그 조건을 met_by_absence로 표시한다.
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
# {"행위 원문": {"action": 동사, "object": 대상}}. 직접 나눈 초안. object는 없어도 되고,
# 대상이 행위이면 글자 대신 {"display": 그 행위의 문구, "action": 동사, "object": 대상}을 적는다 (apply_parts).
# 행위를 더 구체적으로 만드는 말(제외 등)은 "refinements": [{"attribute": "대상", "operator": "NOT_IS_A", "value": Class 이름, "text": 원문 구절}]
ACTION_PARTS_JSON = DATA_DIR / "action_parts.json"
DEFAULTS_JSON = DATA_DIR / "defaults_when_missing.json"  # {"요소 label": 기본값}. 임상 검토가 필요한 가정
# 표를 부르는 행위 중 이름으로 맞지 않는 것. 직접 짝지은 초안
# {"pairs": [{"table": 행위가 있는 표, "action": 행위 원문, "triggers": 부르는 표}], "typos": {"원문 오타": "바른 문구"}}
TRIGGER_PAIRS_JSON = DATA_DIR / "trigger_pairs.json"
# 제안 문구의 후보 중 사전의 선택지와 이름이 다른 것. 직접 짝지은 초안. 값이 null이면 아직 짝짓지 않은 것
# {"항목 label": {"원문의 후보 이름": "사전의 선택지 label" 또는 null}}
OPTION_PAIRS_JSON = DATA_DIR / "option_pairs.json"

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


def loose_key(text):
    """match_key에 더해 빗금과 줄표 둘레의 공백 차이도 무시한다 ('Hh / 5' = 'Hh/5')."""
    return re.sub(r"\s*([/-])\s*", r"\1", match_key(text))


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


# 평가기가 뜻을 아는 예약된 행위 유형 셋. 그 밖의 유형은 사람이 나눈 초안(action_parts.json)에서 온다
SET_ACTION = {"id": "TB.ACT.set", "display": "Set"}  # 값 지정: 규칙이 항목의 값을 정한다
PROPOSE_ACTION = {"id": "TB.ACT.propose", "display": "Propose"}  # 제안: 항목의 값으로 고를 후보를 내놓는다
SELECT_ACTION = {"id": "TB.ACT.select", "display": "Select"}  # 선택: 내놓은 후보 중에서 사람이 고른다
SET_PATTERN = re.compile(r"Set '([^']+)'\s*=\s*'?(TRUE|FALSE|[^'\"\n]+)'?", flags=re.I)
PROPOSE_PATTERN = re.compile(r"Propose\b[^:]*:\s*(.+)", flags=re.I)  # "Propose regimens: A, B". 묶음 1이 후보 목록
SELECT_PATTERN = re.compile(r"Select\s+(.+)", flags=re.I)  # "Select regimen". 묶음 1이 고르는 것을 부르는 말
BASIS_SAME_TABLE = "같은 표"  # 제안의 항목을 후보로 정하지 못해, 같은 표의 다른 제안이 가리키는 항목으로 이은 근거
TYPE_IDS = {"set_id": SET_ACTION["id"], "propose_id": PROPOSE_ACTION["id"], "select_id": SELECT_ACTION["id"]}  # 쿼리 인자


# 행위의 구체화(RuleRefinement)가 쓸 수 있는 attribute(행위의 어느 자리인가)와 연산자.
# 지금은 행위의 대상을 Class로 좁히는 것뿐이다. 기준·수단·시기 같은 자리는 그 문구를 나눌 때 더한다
REFINEMENT_ATTRIBUTES = ["대상"]
REFINEMENT_OPERATORS = ["IS_A", "NOT_IS_A"]


def has_type(step, kind):
    return bool(step["action"]) and step["action"]["id"] == kind["id"]


def as_object(de):
    """데이터 사전의 항목을 행위의 대상(OBJECT)으로 쓸 때의 모양."""
    return {"id": de["id"], "display": de["label"], "kind": "Observable",
            "definition": de.get("definition"), "data_type": de.get("data_type")}


def split_candidates(listing):
    """제안 문구의 후보 목록을 나눈다. 줄표 목록("- A - B")이면 줄표로, 아니면 쉼표로 나눈다."""
    listing = listing.strip()
    pieces = listing[2:].split(" - ") if listing.startswith("- ") else listing.split(",")
    return [norm(p) for p in pieces if norm(p)]


def class_by_name(name, dictionary):
    """사람이 이름으로 적은 개념을 Class로 바꾼다. 데이터 사전의 항목이면 그 항목(:Observable)을, 아니면 :Object를 세운다.
    사전의 선택지(값)는 이름이 같아도 쓰지 않는다. 선택지는 그 항목의 값이라는 뜻을 가진 다른 개념이기 때문이다."""
    de = dictionary.get(match_key(name))
    return as_object(de) if de else {"id": f"TB.OBJ.{slug(name)}", "display": name, "kind": "Object",
                                     "definition": None, "data_type": None}


def new_step(step_id, order, display):
    """RuleAction 하나의 빈 틀. 유형과 대상은 뒤에서 붙인다."""
    return {"id": step_id, "order": order, "display": display,
            "action": None, "object": None, "object_basis": None, "value": None, "value_ids": []}


def apply_parts(step, split, dictionary):
    """사람이 나눈 분해(action_parts.json)를 행위에 붙인다: 유형과, 있으면 대상.

    대상이 사물이면 이름(글자)으로 적는다. 사전에 있으면 그 항목을, 없으면 :Object를 세워 가리킨다.
    대상이 행위이면 {"display", "action", "object"}로 적는다. 그 행위를 RuleAction으로 세워 대상으로 둔다
    (kind 'RuleAction'). 권고받는 일처럼 문구 안에 든 행위가 그렇다. 안쪽 행위는 규칙에 직접 붙지 않고
    바깥 행위의 OBJECT로만 이어지므로, 규칙의 행위 목록(rule["actions"])에는 들어가지 않는다.
    "refinements"가 있으면 그 행위의 구체화로 붙인다: {"attribute", "operator", "value"(Class 이름), "text"}.
    """
    if "conditions" in split:  # 예전 이름. 조용히 빠뜨리지 않도록 멈춘다
        raise SystemExit(f"action_parts.json: 행위를 좁히는 말은 'conditions'가 아니라 'refinements'에 적습니다: {split!r}")
    step["action"] = {"id": f"TB.ACT.{slug(split['action'])}", "display": split["action"]}
    target = split.get("object")  # 대상 없이 유형만 붙는 분해도 있다
    if isinstance(target, dict):
        inner = new_step(f"{step['id']}.1", 1, norm(target["display"]))
        inner["kind"] = "RuleAction"
        apply_parts(inner, target, dictionary)
        step["object"] = inner
    elif target:
        step["object"] = class_by_name(target, dictionary)
    for i, ref in enumerate(split.get("refinements") or [], 1):  # 이 행위를 더 구체적으로 만드는 말 (제외 등)
        step.setdefault("refinements", []).append({
            "id": f"{step['id']}.R{i}", "attribute": ref["attribute"], "operator": ref["operator"],
            "value": class_by_name(ref["value"], dictionary), "source_text": norm(ref.get("text") or "")})


def object_actions(step):
    """행위의 대상이 행위이면 그 안쪽 행위들을 바깥에서 안쪽 순서로 돌려준다: [(바깥 행위, 안쪽 행위), ...]."""
    pairs, outer = [], step
    while (outer["object"] or {}).get("kind") == "RuleAction":
        pairs.append((outer, outer["object"]))
        outer = outer["object"]
    return pairs


def walk_steps(step):
    """행위와, 그 대상인 행위들을 바깥에서 안쪽 순서로 돌려준다."""
    yield step
    for _, inner in object_actions(step):
        yield inner


def parse_rule_actions(action, rule_id, dictionary, parts, element):
    """Action 칸을 원문 순서대로 행위 하나씩으로 나눈다. 'Set X = V'는 값 지정 행위가 된다.
    원문은 display에 그대로 두고, 동사·대상 분해가 있으면 붙인다. 제안과 선택에는 유형과 원문 후보만 붙여 둔다.
    그 대상 항목과 후보의 선택지는 표를 다 읽은 뒤 resolve_choices가 붙인다."""
    steps = []
    for part in re.split(r"\s+AND\s+", norm(action or "")):
        text = part.strip().strip('"').strip()
        if not text:
            continue
        step = new_step(f"{rule_id}.A{len(steps) + 1}", len(steps) + 1, text)
        m = SET_PATTERN.match(text)
        proposal = PROPOSE_PATTERN.fullmatch(text)
        split = parts.get(text)
        if m:
            de = element(m[1], rule_id)
            de["derived"] = True
            raw = m[2].strip()
            value = raw.upper() == "TRUE" if raw.upper() in ("TRUE", "FALSE") else raw
            if isinstance(value, str):
                option = {match_key(o["label"]): o for o in de.get("options", [])}.get(match_key(value))
                if option:
                    step["value_ids"], value = [option["id"]], option["label"]
            step["action"] = dict(SET_ACTION)
            step["object"] = as_object(de)
            step["value"] = value
        elif proposal:
            step["action"] = dict(PROPOSE_ACTION)
            step["candidates"] = [{"text": c} for c in split_candidates(proposal[1])]
        elif SELECT_PATTERN.fullmatch(text):
            step["action"] = dict(SELECT_ACTION)
        elif split:
            apply_parts(step, split, dictionary)
        steps.append(step)
    return steps


def resolve_choices(rules, dictionary, element, pairs, notes):
    """제안(Propose)과 선택(Select) 행위에 대상 항목을 붙이고, 제안의 후보를 그 항목의 선택지로 잇는다.

    문구에는 어느 항목인지가 적혀 있지 않다("Propose regimens: 3HP, 3HR" / "Select regimen"). 그래서
      - 제안의 항목은 후보 이름이 어느 항목의 선택지인지로 정한다. 후보가 하나도 사전에 없으면, 같은 표의
        다른 제안이 모두 한 항목을 가리킬 때 그 항목으로 잇고 근거(object_basis '같은 표')를 남긴다.
      - 후보는 그 항목의 선택지로 잇는다. 이름이 같거나(대소문자·줄표 종류 무시) 빗금·줄표 둘레의 공백만
        다르면 같은 선택지로 본다. 사람이 짝지은 것(option_pairs.json)이 있으면 그것을 따르고, 그래도 없으면
        조건의 값과 같은 방식으로 임시 선택지(not_in_dictionary)를 세운다.
      - 선택의 항목은 같은 규칙에 있는 제안의 항목이다. 그런 제안이 정확히 하나가 아니면 문구로만 둔다.
    항목을 정하지 못한 제안과 선택은 유형을 떼어 원문 문구만 남긴다. 어느 경우든 변환 메모에 남긴다.
    돌려주는 것: 후보를 어떻게 이었는지의 수 (Counter).
    """
    exact, loose = {}, {}  # 선택지 이름 키 → [(항목, 선택지)]

    def register(de, option):
        exact.setdefault(match_key(option["label"]), []).append((de, option))
        loose.setdefault(loose_key(option["label"]), []).append((de, option))

    for de in dictionary.values():
        for option in de["options"]:
            register(de, option)

    def find(text, within=None):
        """이름이 맞는 [(항목, 선택지)]와, 공백 차이를 무시해서 맞췄는지. within을 주면 그 항목의 선택지만 본다."""
        for index, make_key, adjusted in ((exact, match_key, False), (loose, loose_key, True)):
            hits = [(de, o) for de, o in index.get(make_key(text), []) if within is None or de is within]
            if hits:
                return hits, adjusted
        return [], False

    def untype(step):
        step["action"] = None
        step.pop("candidates", None)

    proposals = [(rule, st) for rule in rules for st in rule["actions"] if has_type(st, PROPOSE_ACTION)]
    item_of, undecided = {}, []  # 제안 ID → (항목, 근거) / 후보가 하나도 사전에 없는 제안
    for rule, st in proposals:
        votes, items = Counter(), {}
        for cand in st["candidates"]:
            for de in {de["id"]: de for de, _ in find(cand["text"])[0]}.values():
                votes[de["id"]] += 1
                items[de["id"]] = de
        best = [de_id for de_id, count in votes.items() if count == max(votes.values())]
        if len(best) == 1:
            item_of[st["id"]] = (items[best[0]], None)
        elif best:
            notes.append(f"{rule['id']}: 제안의 후보가 항목 {sorted(items[i]['label'] for i in best)}에 똑같이 맞아 "
                         f"항목을 정하지 못함 → 문구로만 둠")
            untype(st)
        else:
            undecided.append((rule, st))
    agreed = {de["id"]: de for de, _ in item_of.values()}
    for rule, st in undecided:
        if len(agreed) == 1:
            de = next(iter(agreed.values()))
            item_of[st["id"]] = (de, BASIS_SAME_TABLE)
            notes.append(f"{rule['id']}: 제안의 후보가 사전에 없어 항목을 정하지 못함 → 같은 표의 다른 제안이 가리키는 "
                         f"{de['label']!r}로 이음 (근거 '{BASIS_SAME_TABLE}')")
        else:
            notes.append(f"{rule['id']}: 제안의 후보가 사전에 없어 항목을 정하지 못함 → 문구로만 둠")
            untype(st)

    counts = Counter()
    for rule, st in proposals:
        if st["id"] not in item_of:
            continue
        de, basis = item_of[st["id"]]
        de = element(de["label"], rule["id"])  # 이 표가 쓰는 항목으로 올린다
        st["object"], st["object_basis"] = as_object(de), basis
        paired = pairs.get(match_key(de["label"]), {})
        for cand in st["candidates"]:
            hits, adjusted = find(cand["text"], within=de)
            how = "표기 맞춤" if adjusted else "이름 일치"
            if not hits and match_key(cand["text"]) in paired:
                hits, how = find(paired[match_key(cand["text"])], within=de)[0], "짝지음"
                if not hits:
                    notes.append(f"{rule['id']}: 짝지은 선택지 {paired[match_key(cand['text'])]!r}가 "
                                 f"{de['label']!r}의 선택지에 없음")
            if len(hits) > 1:
                notes.append(f"{rule['id']}: 후보 {cand['text']!r}와 이름이 맞는 {de['label']!r}의 선택지가 "
                             f"{len(hits)}개 → 첫째로 이음")
            if hits:
                option = hits[0][1]
            else:  # 사전의 선택지 목록에 없는 후보: 조건의 값과 같이 임시 선택지로 세운다
                option = {"id": f"{de['id']}.X.{slug(cand['text'])}", "label": cand["text"], "definition": None,
                          "not_in_dictionary": True}
                de["options"].append(option)
                register(de, option)
            if option.get("not_in_dictionary"):  # 방금 세웠거나, 이 표의 앞선 규칙이 세운 임시 선택지
                how = "임시 선택지"
                notes.append(f"{rule['id']}: {de['label']!r}의 선택지에 없는 후보 {cand['text']!r} → 임시 선택지로 둠")
            elif how != "이름 일치":
                notes.append(f"{rule['id']}: 후보 {cand['text']!r}를 {de['label']!r}의 선택지 {option['label']!r}로 "
                             f"이음 ({how})")
            cand.update(id=option["id"], label=option["label"], how=how)
            counts[how] += 1
        st["value_ids"] = list(dict.fromkeys(c["id"] for c in st["candidates"]))
        counts["제안"] += 1

    for rule in rules:
        offered = [st for st in rule["actions"] if has_type(st, PROPOSE_ACTION)]
        for st in rule["actions"]:
            if not has_type(st, SELECT_ACTION):
                continue
            if len(offered) != 1:
                notes.append(f"{rule['id']}: 선택 문구 {st['display']!r}가 있는데 같은 규칙에 항목이 정해진 제안이 "
                             f"{len(offered)}개 → 문구로만 둠")
                untype(st)
                continue
            st["object"], st["object_basis"] = dict(offered[0]["object"]), offered[0]["object_basis"]
            called = SELECT_PATTERN.fullmatch(st["display"])[1]
            if key(called) not in key(st["object"]["display"]):
                notes.append(f"{rule['id']}: 선택 문구가 부르는 이름 {called!r}이 제안의 항목 이름 "
                             f"{st['object']['display']!r}에 들어 있지 않음")
            counts["선택"] += 1
    return counts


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
    option_pairs = json.loads(OPTION_PAIRS_JSON.read_text()) if OPTION_PAIRS_JSON.exists() else {}
    option_pairs = {match_key(item): {match_key(text): label for text, label in named.items() if label}
                    for item, named in option_pairs.items()}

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
        for st in actions:  # 대상이 행위이면 그 문구는 바깥 문구의 일부여야 한다
            for outer, inner in object_actions(st):
                if inner["display"] not in outer["display"]:
                    notes.append(f"{rule_id}: 대상인 행위의 문구 {inner['display']!r}가 원문 {outer['display']!r} 안에 없음")
            for step in walk_steps(st):  # 구체화: 원문 구절이 그 행위의 문구 안에 있어야 하고, 목록 안의 말만 쓴다
                for c in step.get("refinements") or []:
                    if not c["source_text"] or c["source_text"] not in step["display"]:
                        notes.append(f"{rule_id}: 구체화의 원문 구절 {c['source_text']!r}이 행위 문구 {step['display']!r} 안에 없음")
                    if c["attribute"] not in REFINEMENT_ATTRIBUTES or c["operator"] not in REFINEMENT_OPERATORS:
                        notes.append(f"{rule_id}: 구체화의 attribute·operator가 목록 밖 ({c['attribute']!r}, {c['operator']!r})")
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
    choice_counts = resolve_choices(rules, dictionary, element, option_pairs, notes)
    for rule in rules:  # 평가기가 쓰는 보기: 이 규칙이 내놓는 후보와, 그중에서 고르라는 행위가 있는지
        rule["choices"] = []
        for st in rule["actions"]:
            if has_type(st, PROPOSE_ACTION):
                offered = dict((c["id"], c["label"]) for c in st["candidates"])
                rule["choices"].append({
                    "attribute_id": st["object"]["id"], "attribute": st["object"]["display"],
                    "candidate_ids": list(offered), "candidates": list(offered.values()),
                    "select": any(has_type(s, SELECT_ACTION) and s["object"]["id"] == st["object"]["id"]
                                  for s in rule["actions"])})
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
        for item in rule["conditions"] + rule["sets"] + rule["choices"]:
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
    if choice_counts["제안"] or choice_counts["선택"]:
        ways = ", ".join(f"{how} {choice_counts[how]}" for how in ("이름 일치", "표기 맞춤", "짝지음", "임시 선택지")
                         if choice_counts[how])
        print(f"  제안 {choice_counts['제안']}개 (후보: {ways}), 선택 {choice_counts['선택']}개")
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


def chosen_among(rule, case, option_names):
    """적용된 규칙이 내놓은 후보를 돌려준다 (제안). 상황에 그 항목의 값, 곧 사람이 고른 것이 들어 있으면
    그것이 후보 안에 있는지도 알린다. select는 그 항목을 고르라는 행위(선택)가 같은 규칙에 있는지다."""
    choices = []
    for choice in rule.get("choices") or []:
        item = {"attribute": choice["attribute"], "candidates": choice["candidates"], "select": choice["select"]}
        if choice["attribute_id"] in case:
            chosen = case[choice["attribute_id"]]
            chosen = chosen if isinstance(chosen, list) else [chosen]
            item["chosen"] = [option_names.get(c, c) for c in chosen]
            item["chosen_in_candidates"] = all(c in choice["candidate_ids"] for c in chosen)
        choices.append(item)
    return choices


def condition_text(condition, labels, option_names):
    """조건 하나를 글로 적는다: 항목 + 연산자 + 값. 적재할 때 조립하는 display와 같은 순서다."""
    text = f"{labels[condition['attribute_id']]} {condition['operator']}"
    if condition.get("value_ids"):
        return f"{text} {', '.join(sorted(option_names.get(v, v) for v in condition['value_ids']))}"
    value = condition.get("value")
    if value is None:
        return text
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    elif isinstance(value, float) and value.is_integer():
        value = int(value)
    unit = f" {condition['unit']}" if condition.get("unit") else ""
    transform = f" ({condition['transform']})" if condition.get("transform") else ""
    return f"{text} {value}{unit}{transform}"


def evaluate(table, case):
    """판단표를 hit policy대로 평가한다. 아는 사실만으로 말할 수 있는 것을 세 가지로 돌려준다.

    rules: 확정된 규칙. 조건이 모두 맞았다.
    candidate_rules: 후보 규칙. 아는 사실과 어긋나는 조건은 없지만, 값이 없어 판정하지 못한 조건이 있다.
        그 조건을 규칙마다 waiting에 담는다. 조건이 필수인지 선택인지는 가리지 않는다.
    missing: 필요한 정보. 후보 규칙이 기다리는 항목.
    status: 적용(확정된 규칙이 있음) / 정보 부족(확정된 규칙이 없고 후보 규칙이 있음) / 해당 없음(둘 다 없음).

    First 정책에서는 앞선 규칙이 '모름'이면 뒤 규칙이 맞아도 확정하지 않는다. 그 규칙은 tentative 표시를 달아
    후보 규칙의 끝에 둔다. 기다리는 조건은 없고, 앞선 후보가 모두 적용되지 않으면 적용된다.
    값이 없음을 보는 조건(is_null)은 값이 없으면 참이다. 그렇게 맞은 조건이 있는 규칙에는 그 조건을
    met_by_absence에 담는다. 값을 넘기지 않아서 맞은 것일 수 있으므로, 받는 쪽이 그 값을 다시 확인할 수 있게 한다.
    확정된 규칙과 후보 규칙마다 값 지정(sets)과 제안·선택(choices)을 함께 돌려준다.
    """
    case, assumed = normalize_case(table, case)
    labels = {de["id"]: de["display"] for de in table["data_elements"]}
    option_names = {o["id"]: o["label"] for de in table["data_elements"] for o in de["options"]}
    first = table["hit_policy"].startswith("f")
    hits, missing, candidates = [], [], []
    for rule in sorted(table["rules"], key=lambda r: r["order"]):
        results = [(c, test(c, case)) for c in rule["conditions"]]
        if any(v is False for _, v in results):
            continue
        waiting = [c for c, v in results if v is UNKNOWN]
        if waiting:
            candidates.append((rule, waiting))
            missing += [a for a in dict.fromkeys(labels[c["attribute_id"]] for c in waiting) if a not in missing]
            continue
        hits.append(rule)
        if first:
            break

    shown = ("id", "modality", "output_type", "sets", "actions", "action_text", "guidance")

    def as_text(conditions):
        return [{"attribute": labels[c["attribute_id"]], "display": condition_text(c, labels, option_names)}
                for c in conditions]

    def describe(rule):
        described = {**{k: rule[k] for k in shown}, "choices": chosen_among(rule, case, option_names)}
        absent = [c for c in rule["conditions"] if c["operator"] == "is_null"]  # 여기까지 온 규칙에서는 모두 참이다
        return {**described, "met_by_absence": as_text(absent)} if absent else described

    candidate_rules = [{**describe(rule), "waiting": as_text(waiting)} for rule, waiting in candidates]
    if first and hits and candidates:  # 앞선 후보가 적용될 수도 있어 확정하지 못한다
        candidate_rules.append({**describe(hits[0]), "waiting": [], "tentative": True})
        hits = []
    status = "적용" if hits else "정보 부족" if candidate_rules else "해당 없음"
    result = {"status": status, "rules": [describe(r) for r in hits], "candidate_rules": candidate_rules,
              "missing": missing}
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
      ORDER BY toInteger(split(c.id, '.C')[-1])  // 표의 칸 순서. 적재할 때 조건 ID 끝에 붙인 순번이다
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
      OPTIONAL MATCH (r)-[x:ACTION]->(p:RuleAction)-[:ACTION_TYPE]->(:Action {id:$propose_id})
      OPTIONAL MATCH (p)-[:OBJECT]->(d:Observable)
      OPTIONAL MATCH (p)-[:VALUE]->(v:Class)
      WITH r, x, p, d, v ORDER BY x.order, v.id
      WITH r, x, p, d, collect(v.id) AS candidate_ids, collect(v.display) AS candidates
      RETURN collect(CASE WHEN d IS NULL THEN null ELSE
        {attribute_id: d.id, attribute: d.display, candidate_ids: candidate_ids, candidates: candidates,
         select: EXISTS { (r)-[:ACTION]->(s:RuleAction)-[:ACTION_TYPE]->(:Action {id:$select_id})
                          WHERE (s)-[:OBJECT]->(d) }} END) AS choices
    }
    CALL (r) {
      OPTIONAL MATCH (r)-[x:ACTION]->(st:RuleAction)
      OPTIONAL MATCH (st)-[:ACTION_TYPE]->(a:Action)
      OPTIONAL MATCH (st)-[:OBJECT]->(o:Class)
      OPTIONAL MATCH (st)-[:OBJECT]->(inner:RuleAction)   // 대상이 행위인 경우. 한 단계만 읽는다
      OPTIONAL MATCH (inner)-[:ACTION_TYPE]->(ia:Action)
      OPTIONAL MATCH (inner)-[:OBJECT]->(io:Class)
      WITH x, st, a, o, inner, ia, io ORDER BY x.order
      RETURN collect(CASE WHEN st IS NULL THEN null ELSE
        {id: st.id, display: st.display, action: a.display,
         refinements: [(st)-[:REFINEMENT]->(c:RuleRefinement) |
                       {id: c.id, attribute: c.attribute, operator: c.operator, value: head([(c)-[:VALUE]->(v:Class) | v.display])}],
         object: CASE WHEN inner IS NULL THEN o.display ELSE
           {kind: 'RuleAction', id: inner.id, display: inner.display, action: ia.display, object: io.display,
            refinements: [(inner)-[:REFINEMENT]->(c:RuleRefinement) |
                          {id: c.id, attribute: c.attribute, operator: c.operator, value: head([(c)-[:VALUE]->(v:Class) | v.display])}]} END} END) AS actions
    }
    RETURN t.hit_policy AS hit_policy, r {.id, .order, .modality, .output_type, .action_text, .guidance} AS rule,
           conditions, sets, choices, actions
    ORDER BY r.order
    """
    elements_query = """
    MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:CONDITION|ACTION]->(x)
    MATCH (d:Observable)
    WHERE (x)-[:ATTRIBUTE]->(d)
       OR ((x)-[:OBJECT]->(d) AND EXISTS { (x)-[:ACTION_TYPE]->(a:Action) WHERE a.id IN $value_types })
    WITH DISTINCT d
    OPTIONAL MATCH (d)-[:HAS_OPTION]->(o:Class)
    CALL (d) { OPTIONAL MATCH (t:Term)-[:DESCRIBES]->(d) RETURN collect(t {.text, .lang, .type}) AS terms }
    RETURN d.id AS id, d.display AS display, d.default_when_missing AS default_when_missing, terms,
           [x IN collect(o {.id, label: o.display}) WHERE x.id IS NOT NULL] AS options
    """
    with get_driver() as driver, driver.session() as session:
        records = session.run(rules_query, id=table_id, **TYPE_IDS).data()
        elements = session.run(elements_query, id=table_id, value_types=list(TYPE_IDS.values())).data()
    if not records:
        raise SystemExit(f"그래프에 {table_id}가 없습니다. 먼저 load를 실행하세요.")
    for rec in records:  # 행위의 구체화가 없으면 빈 목록을 두지 않는다 (JSON 쪽과 같은 모양)
        for act in rec["actions"]:
            for holder in (act, act["object"] if isinstance(act["object"], dict) else {}):
                if not holder.get("refinements"):
                    holder.pop("refinements", None)
    rules = [{**rec["rule"], "conditions": rec["conditions"], "sets": rec["sets"], "choices": rec["choices"],
              "actions": rec["actions"]} for rec in records]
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
    # 데이터 요소 (조건의 attribute 어휘). derived는 어느 한 표라도 값을 지정하면 참이다. 그 항목을 읽기만 하는
    # 표가 나중에 들어와도 거짓으로 덮어쓰지 않는다
    """
    UNWIND $table.data_elements AS de
    MERGE (d:Class {id:de.id})
      SET d:Observable, d.status = '초안', d.display = de.display, d.definition = de.definition, d.data_type = de.data_type, d.multiple = de.multiple,
          d.calculation = de.calculation, d.derived = coalesce(d.derived, false) OR coalesce(de.derived, false),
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
    # 출력: 규칙에 직접 붙는 행위
    """
    UNWIND $steps AS s
    WITH s WHERE s.rule_id IS NOT NULL
    MATCH (r:Rule {id:s.rule_id})
    MERGE (st:RuleAction {id:s.id})
      SET st.display = s.display, st.value = s.value, st.status = '초안', st.example = $tag
    MERGE (r)-[x:ACTION]->(st) SET x.order = s.order
    """,
    # 다른 행위의 대상인 행위: 규칙에는 붙이지 않고 바깥 행위의 OBJECT로만 잇는다. 노드를 먼저 모두 세운 뒤 잇는다
    """
    UNWIND $steps AS s
    WITH s WHERE s.parent_id IS NOT NULL
    MERGE (st:RuleAction {id:s.id})
      SET st.display = s.display, st.status = '초안', st.example = $tag
    """,
    """
    UNWIND $steps AS s
    WITH s WHERE s.parent_id IS NOT NULL
    MATCH (p:RuleAction {id:s.parent_id}), (st:RuleAction {id:s.id})
    MERGE (p)-[:OBJECT]->(st)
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
    # 대상이 개념(Class)인 경우. 대상이 행위인 경우는 위에서 이었다
    """
    UNWIND $steps AS s
    WITH s WHERE s.object_id IS NOT NULL AND coalesce(s.object_kind, '') <> 'RuleAction'
    MATCH (st:RuleAction {id:s.id})
    MERGE (o:Class {id:s.object_id})
      ON CREATE SET o.display = s.object_display, o.definition = s.object_definition, o.data_type = s.object_data_type,
                    o.status = '초안', o.example = $tag
    FOREACH (_ IN CASE WHEN s.object_kind = 'Observable' THEN [1] ELSE [] END | SET o:Observable)
    FOREACH (_ IN CASE WHEN s.object_kind = 'Object' THEN [1] ELSE [] END | SET o:Object)
    MERGE (t:Term {id:'T-' + s.object_id})
      ON CREATE SET t.text = s.object_display, t.lang = 'en', t.type = 'preferred', t.status = '초안', t.example = $tag
    MERGE (t)-[:DESCRIBES]->(o)
    MERGE (st)-[x:OBJECT]->(o)
      SET x.basis = s.object_basis
    """,
    # 값 지정이 정한 값(개념)과 제안의 후보
    """
    UNWIND $steps AS s
    MATCH (st:RuleAction {id:s.id})
    UNWIND s.value_ids AS value_id
    MATCH (v:Class {id:value_id})
    MERGE (st)-[:VALUE]->(v)
    """,
    # 행위의 구체화: 그 행위를 더 구체적으로 만든다 (제외 등). 조건과 달리 항목(ATTRIBUTE)이 아니라 행위의 자리(attribute 속성)를 본다
    """
    UNWIND $refinements AS c
    MATCH (a:RuleAction {id:c.action_id})
    MERGE (cn:RuleRefinement {id:c.id})
      SET cn.attribute = c.attribute, cn.operator = c.operator, cn.source_text = c.source_text,
          cn.display = c.display, cn.example = $tag
    MERGE (a)-[:REFINEMENT]->(cn)
    MERGE (v:Class {id:c.value_id})
      ON CREATE SET v.display = c.value_display, v.definition = c.value_definition, v.data_type = c.value_data_type,
                    v.status = '초안', v.example = $tag
    FOREACH (_ IN CASE WHEN c.value_kind = 'Observable' THEN [1] ELSE [] END | SET v:Observable)
    FOREACH (_ IN CASE WHEN c.value_kind = 'Object' THEN [1] ELSE [] END | SET v:Object)
    MERGE (cn)-[:VALUE]->(v)
    WITH v, c WHERE NOT EXISTS { (:Term)-[:DESCRIBES]->(v) }
    MERGE (t:Term {id:'T-' + c.value_id})
      SET t.text = c.value_display, t.lang = 'en', t.type = 'preferred', t.status = '초안', t.example = $tag
    MERGE (t)-[:DESCRIBES]->(v)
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
    "제안인데 대상이 하나가 아니거나 후보가 없거나 값 속성이 있는 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)-[:ACTION_TYPE]->(:Action {id:$propose_id})
        WHERE COUNT { (a)-[:OBJECT]->() } <> 1 OR NOT (a)-[:VALUE]->() OR a.value IS NOT NULL
        RETURN collect(a.id) AS ids""",
    "후보가 대상 항목의 선택지가 아닌 제안": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)-[:ACTION_TYPE]->(:Action {id:$propose_id})
        MATCH (a)-[:OBJECT]->(o), (a)-[:VALUE]->(v)
        WHERE NOT (o)-[:HAS_OPTION]->(v)
        RETURN collect(DISTINCT a.id) AS ids""",
    "선택인데 대상이 하나가 아니거나 값이 있는 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)-[:ACTION_TYPE]->(:Action {id:$select_id})
        WHERE COUNT { (a)-[:OBJECT]->() } <> 1 OR a.value IS NOT NULL OR (a)-[:VALUE]->()
        RETURN collect(a.id) AS ids""",
    "같은 규칙에 같은 항목의 제안이 정확히 하나가 아닌 선택": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(r:Rule)-[:ACTION]->(a:RuleAction)-[:ACTION_TYPE]->(:Action {id:$select_id})
        MATCH (a)-[:OBJECT]->(o)
        WITH a, COUNT { (r)-[:ACTION]->(p:RuleAction)-[:ACTION_TYPE]->(:Action {id:$propose_id})
                        WHERE (p)-[:OBJECT]->(o) } AS proposals
        WHERE proposals <> 1
        RETURN collect(a.id) AS ids""",
    "값 지정도 제안도 아닌데 값이 있는 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)
        WHERE NOT EXISTS { (a)-[:ACTION_TYPE]->(t:Action) WHERE t.id IN [$set_id, $propose_id] }
          AND (a.value IS NOT NULL OR (a)-[:VALUE]->())
        RETURN collect(a.id) AS ids""",
    "근거(basis)가 목록 밖인 OBJECT": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)-[x:OBJECT]->()
        WHERE x.basis IS NOT NULL AND NOT x.basis IN $object_bases
        RETURN collect(a.id) AS ids""",
    # 대상이 행위인 경우. 규칙의 행위에서 OBJECT를 따라 내려가며 본다
    "OBJECT가 Class도 RuleAction도 아닌 것을 가리키는 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(a:RuleAction)-[:OBJECT]->(o)
        WHERE NOT o:Class AND NOT o:RuleAction
        RETURN collect(DISTINCT a.id) AS ids""",
    "대상이 행위인데 대상이 정확히 하나가 아닌 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(a:RuleAction)
        WHERE (a)-[:OBJECT]->(:RuleAction) AND COUNT { (a)-[:OBJECT]->() } <> 1
        RETURN collect(DISTINCT a.id) AS ids""",
    "다른 행위의 대상인데 유형이 없거나 값이 있는 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*1..]->(i:RuleAction)
        WHERE NOT (i)-[:ACTION_TYPE]->() OR i.value IS NOT NULL OR (i)-[:VALUE]->()
        RETURN collect(DISTINCT i.id) AS ids""",
    "다른 행위의 대상이면서 규칙에도 직접 붙었거나, 대상으로 삼는 행위가 둘 이상인 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*1..]->(i:RuleAction)
        WHERE (:Rule)-[:ACTION]->(i) OR COUNT { (:RuleAction)-[:OBJECT]->(i) } <> 1
        RETURN collect(DISTINCT i.id) AS ids""",
    # 행위의 구체화. 규칙의 행위와 그 대상인 행위를 모두 본다
    "REFINEMENT가 RuleRefinement가 아닌 것을 가리키는 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(a:RuleAction)-[:REFINEMENT]->(c)
        WHERE NOT c:RuleRefinement
        RETURN collect(DISTINCT a.id) AS ids""",
    "attribute·operator가 목록 밖이거나 값(Class)이 정확히 하나가 아닌 RuleRefinement": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(:RuleAction)-[:REFINEMENT]->(c:RuleRefinement)
        WHERE c.attribute IS NULL OR NOT c.attribute IN $refinement_attributes
           OR c.operator IS NULL OR NOT c.operator IN $refinement_operators
           OR COUNT { (c)-[:VALUE]->(:Class) } <> 1 OR COUNT { (c)-[:VALUE]->() } <> 1
           OR c.value IS NOT NULL OR (c)-[:ATTRIBUTE]->()
        RETURN collect(DISTINCT c.id) AS ids""",
    "'대상'을 보는데 그 행위에 Class인 대상이 없는 RuleRefinement": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(a:RuleAction)-[:REFINEMENT]->(c:RuleRefinement)
        WHERE c.attribute = '대상' AND NOT (a)-[:OBJECT]->(:Class)
        RETURN collect(DISTINCT c.id) AS ids""",
    "붙은 곳(RuleAction)이 정확히 하나가 아니거나 조건으로도 쓰인 RuleRefinement": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(:RuleAction)-[:REFINEMENT]->(c:RuleRefinement)
        WITH DISTINCT c
        WHERE COUNT { ()-[:REFINEMENT]->(c) } <> 1 OR c:RuleCondition OR ()-[:CONDITION]->(c)
        RETURN collect(c.id) AS ids""",
    # 조건은 규칙이 언제 적용되는가만 말한다. Rule에만 붙고, 무엇을 보는지는 ATTRIBUTE 하나로 가리킨다
    "CONDITION이 붙은 RuleAction": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(a:RuleAction)
        WHERE (a)-[:CONDITION]->()
        RETURN collect(DISTINCT a.id) AS ids""",
    "RuleCondition이 아니거나, 붙은 곳이 하나가 아니거나, 항목(ATTRIBUTE)이 정확히 하나가 아닌 규칙의 조건": """
        MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:CONDITION]->(c)
        WITH DISTINCT c
        WHERE NOT c:RuleCondition OR c:RuleRefinement OR COUNT { ()-[:CONDITION]->(c) } <> 1
           OR COUNT { (c)-[:ATTRIBUTE]->(:Observable) } <> 1 OR COUNT { (c)-[:ATTRIBUTE]->() } <> 1
           OR c.attribute IS NOT NULL OR ()-[:REFINEMENT]->(c)
        RETURN collect(c.id) AS ids""",
}


# 검증 쿼리에 넘기는 인자
CHECK_PARAMS = {"object_bases": [BASIS_SAME_TABLE], "refinement_attributes": REFINEMENT_ATTRIBUTES,
                "refinement_operators": REFINEMENT_OPERATORS, **TYPE_IDS}


def as_number(value):
    """5.0처럼 정수인 실수는 정수로 저장한다."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def step_rows(st, rule_id=None, parent_id=None):
    """행위 하나를 적재용 행으로 편다. 대상이 행위이면 그 안쪽 행위의 행이 뒤따른다.
    규칙에 직접 붙는 행위는 rule_id를, 다른 행위의 대상인 행위는 parent_id(바깥 행위의 ID)를 가진다."""
    target = st["object"] or {}
    yield {"rule_id": rule_id, "parent_id": parent_id, "id": st["id"], "order": st["order"], "display": st["display"],
           "action_id": (st["action"] or {}).get("id"), "action_display": (st["action"] or {}).get("display"),
           "object_id": target.get("id"), "object_display": target.get("display"),
           "object_kind": target.get("kind"), "object_definition": target.get("definition"),
           "object_data_type": target.get("data_type"), "object_basis": st["object_basis"],
           "value": None if st["value_ids"] else as_number(st.get("value")), "value_ids": st["value_ids"]}
    if target.get("kind") == "RuleAction":
        yield from step_rows(target, parent_id=st["id"])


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
    steps = [row for rule in table["rules"] for st in rule["actions"] for row in step_rows(st, rule_id=rule["id"])]
    nested = [s for s in steps if s["parent_id"]]
    refinements = [
        {"action_id": st["id"], "id": c["id"], "attribute": c["attribute"], "operator": c["operator"],
         "source_text": c["source_text"], "display": f"{c['attribute']} {c['operator']} {c['value']['display']}",
         "value_id": c["value"]["id"], "value_display": c["value"]["display"], "value_kind": c["value"]["kind"],
         "value_definition": c["value"].get("definition"), "value_data_type": c["value"].get("data_type")}
        for rule in table["rules"] for top in rule["actions"] for st in walk_steps(top) for c in st.get("refinements") or []]
    failures = []
    with get_driver() as driver, driver.session() as session:
        if reset:
            session.run("MATCH (n {example:$tag}) DETACH DELETE n", tag=EXAMPLE_TAG)
        session.run("DROP CONSTRAINT dataelement_id IF EXISTS")
        session.run("DROP CONSTRAINT actionstep_id IF EXISTS")
        for label in ("DecisionTable", "RuleAction", "RuleCondition", "RuleRefinement"):
            session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE")
        for query in LOAD_QUERIES:
            session.run(query, table=table, conditions=conditions, options=options, steps=steps,
                        refinements=refinements, source_id=SOURCE_ID, tag=EXAMPLE_TAG).consume()
        for name, query in CHECK_QUERIES.items():
            bad = session.run(query, id=table_id, **CHECK_PARAMS).single()["ids"]
            if bad:
                failures.append(f"{table_id}: {name} {len(bad)}건 {bad[:5]}")
        linked = session.run("""
            MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[x:VALUE]->()
            RETURN count(x) AS n""", id=table_id).single()["n"]
        wanted = sum(len(s["value_ids"]) for s in steps)
        if linked != wanted:  # 값이나 후보의 선택지 노드가 그래프에 없으면 관계가 조용히 빠진다
            failures.append(f"{table_id}: 행위의 VALUE {wanted}개를 이으려 했는데 그래프에는 {linked}개")
        inner = session.run("""
            MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*1..]->(i:RuleAction)
            RETURN count(DISTINCT i) AS n""", id=table_id).single()["n"]
        if inner != len(nested):  # 바깥 행위가 없으면 안쪽 행위가 이어지지 않는다
            failures.append(f"{table_id}: 대상인 행위 {len(nested)}개를 이으려 했는데 그래프에는 {inner}개")
        refined = session.run("""
            MATCH (:DecisionTable {id:$id})<-[:PART_OF]-(:Rule)-[:ACTION]->(:RuleAction)-[:OBJECT*0..]->(:RuleAction)-[:REFINEMENT]->(c)
            RETURN count(DISTINCT c) AS n""", id=table_id).single()["n"]
        if refined != len(refinements):  # 행위 노드가 없으면 구체화가 붙지 않고, 지운 구체화가 그래프에 남아 있어도 수가 어긋난다
            failures.append(f"{table_id}: 행위의 구체화 {len(refinements)}개를 붙이려 했는데 그래프에는 {refined}개")
    print(f"{table_id}: 규칙 {len(table['rules'])}개, 조건 {len(conditions)}개 적재. "
          f"삭제: MATCH (n {{example:'{EXAMPLE_TAG}'}}) DETACH DELETE n")
    return failures


# ---------------------------------------------------------------- link

BASIS_NAME, BASIS_PAIRED = "이름 일치", "짝지음"  # TRIGGER를 이은 근거

# TRIGGER 검증. 첫 두 가지는 예제와 상관없이 그래프 전체를 본다
TRIGGER_CHECKS = {
    "DecisionTable에서 RuleAction으로 가지 않는 TRIGGER": """
        MATCH (a)-[:TRIGGER]->(b)
        WHERE NOT a:DecisionTable OR NOT b:RuleAction
        RETURN collect(coalesce(a.id, '?') + ' → ' + coalesce(b.id, '?')) AS ids""",
    "basis가 없거나 목록 밖인 TRIGGER": """
        MATCH (t)-[x:TRIGGER]->(a)
        WHERE x.basis IS NULL OR NOT x.basis IN $bases
        RETURN collect(coalesce(t.id, '?') + ' → ' + coalesce(a.id, '?')) AS ids""",
    "자기 표의 행위를 가리키는 TRIGGER": """
        MATCH (t:DecisionTable)-[:TRIGGER]->(a:RuleAction)<-[:ACTION]-(:Rule)-[:PART_OF]->(t)
        RETURN collect(a.id) AS ids""",
    "표 둘 이상이 가리키는 RuleAction": """
        MATCH (t:DecisionTable)-[:TRIGGER]->(a:RuleAction)
        WITH a, count(t) AS tables WHERE tables > 1
        RETURN collect(a.id) AS ids""",
}


def activity_of(trigger):
    """Trigger 칸("TB.E6. Determine the TPT regimen")을 활동 ID와 활동 이름으로 나눈다."""
    m = re.match(r"([A-Z]+\.[A-Z]\d+(?:\.\d+)*)\.?\s+(.+)", norm(trigger or ""))
    return (m[1], m[2]) if m else (None, norm(trigger or ""))


def name_key(text):
    """활동 이름과 행위 문구를 견줄 때 쓰는 키: match_key에 더해 관사(the, a, an)와 끝의 마침표를 무시한다."""
    return norm(re.sub(r"\b(the|an|a)\b", " ", match_key(text))).rstrip(". ")


def alternatives(display):
    """택일 문구(["A" OR "B"])는 선택지 문구들을, 그 밖의 문구는 자신 하나를 돌려준다."""
    if display.startswith("[") and display.endswith("]") and re.search(r'"\s+OR\s+"', display):
        return re.findall(r'"([^"]+)"', display)
    return [display]


def link_triggers():
    """표를 부르는 행위를 찾아 (:DecisionTable)-[:TRIGGER {basis}]->(:RuleAction)으로 잇는다.

    표의 Trigger 칸은 그 표가 쓰이는 활동(ID + 이름)이고, 어느 규칙이 그 표를 부르는지는 적혀 있지 않다.
    그래서 다른 표의 행위 문구를 활동 이름과 견준다.
      - 이름 일치: 문구가 활동 이름과 같다 (대소문자·관사·끝 마침표 차이 무시, 원문 오타는 교정표로 맞춤).
        택일 문구는 선택지 하나가 같으면 그 RuleAction을 잇는다. 묶음을 나누기 전이라 묶음 전체를 가리킨다.
      - 짝지음: 문구가 달라 사람이 뜻을 보고 짝지었다 (trigger_pairs.json, 초안). 같은 문구가 표에 따라
        다른 표를 부르므로 문구만이 아니라 (행위가 있는 표, 문구)로 짝짓는다.
    자기 표 안의 행위는 그 활동 자체를 말하므로 잇지 않는다. 그래프에 있는 표만 다루며, 이 예제의 TRIGGER를
    모두 지우고 다시 만든다. 돌려주는 것: 검증 실패 목록.
    """
    from snomed_common import get_driver

    spec = json.loads(TRIGGER_PAIRS_JSON.read_text()) if TRIGGER_PAIRS_JSON.exists() else {}
    typos = {norm(wrong): norm(right) for wrong, right in spec.get("typos", {}).items()}
    failures, notes = [], []
    with get_driver() as driver, driver.session() as session:
        tables = session.run(
            "MATCH (t:DecisionTable {example:$tag}) RETURN t.id AS id, t.trigger AS trigger ORDER BY t.id",
            tag=EXAMPLE_TAG).data()
        actions = session.run("""
            MATCH (t:DecisionTable {example:$tag})<-[:PART_OF]-(:Rule)-[:ACTION]->(a:RuleAction)
            RETURN t.id AS table, a.id AS id, a.display AS display ORDER BY a.id""", tag=EXAMPLE_TAG).data()
        by_name = {}  # 활동 이름 키 → 그 활동의 표
        for t in tables:
            activity, name = activity_of(t["trigger"])
            if activity is None or f"{activity}.DT" != t["id"]:
                notes.append(f"{t['id']}: Trigger의 활동 ID가 표 ID와 다름 ({t['trigger']!r})")
            by_name.setdefault(name_key(name), []).append(t["id"])
        failures += [f"활동 이름이 같은 표가 둘 이상: {ids}" for ids in by_name.values() if len(ids) > 1]
        links, own = {}, Counter()  # (부르는 표, RuleAction ID) → basis / 자기 표 안에서 이름이 같은 행위
        for a in actions:
            for phrase in alternatives(a["display"]):
                for target in by_name.get(name_key(typos.get(phrase, phrase)), []):
                    if target == a["table"]:
                        own[(target, phrase)] += 1
                    else:
                        links[(target, a["id"])] = BASIS_NAME
        loaded = {t["id"] for t in tables}
        for pair in spec.get("pairs", []):
            if pair["table"] not in loaded or pair["triggers"] not in loaded:
                continue  # 표 일부만 넣은 그래프
            hits = [a for a in actions if a["table"] == pair["table"] and a["display"] == norm(pair["action"])]
            if not hits:
                failures.append(f"짝지은 문구가 그 표에 없음: {pair['table']} {pair['action']!r}")
            for a in hits:
                links.setdefault((pair["triggers"], a["id"]), BASIS_PAIRED)
        rows = [{"table": table, "action": action, "basis": basis} for (table, action), basis in sorted(links.items())]
        with session.begin_transaction() as tx:  # 지우기와 다시 만들기를 한 번에. 중간에 실패하면 이전 상태로 남는다
            tx.run("MATCH (:DecisionTable {example:$tag})-[x:TRIGGER]->() DELETE x", tag=EXAMPLE_TAG).consume()
            tx.run("""
                UNWIND $rows AS row
                MATCH (t:DecisionTable {id:row.table}), (a:RuleAction {id:row.action})
                MERGE (t)-[x:TRIGGER]->(a)
                  SET x.basis = row.basis""", rows=rows).consume()
            tx.commit()
        for name, query in TRIGGER_CHECKS.items():
            bad = session.run(query, bases=[BASIS_NAME, BASIS_PAIRED]).single()["ids"]
            if bad:
                failures.append(f"{name} {len(bad)}건 {bad[:5]}")
        created = session.run("MATCH (:DecisionTable {example:$tag})-[x:TRIGGER]->() RETURN count(x) AS n",
                              tag=EXAMPLE_TAG).single()["n"]
    if created != len(rows):
        failures.append(f"TRIGGER {len(rows)}개를 만들려 했는데 그래프에는 {created}개")
    table_of = {a["id"]: a["table"] for a in actions}
    by_basis = Counter(row["basis"] for row in rows)
    flows = Counter((row["table"], table_of[row["action"]], row["basis"]) for row in rows)
    print(f"TRIGGER {created}개 ({BASIS_NAME} {by_basis[BASIS_NAME]}, {BASIS_PAIRED} {by_basis[BASIS_PAIRED]})")
    for (target, source, basis), count in sorted(flows.items()):
        print(f"  {target} ← {source}의 행위 {count}개 ({basis})")
    print(f"  TRIGGER가 없는 표: {', '.join(sorted(loaded - {row['table'] for row in rows})) or '없음'}")
    notes += [f"{table}: 자기 표 안의 행위 {phrase!r} {count}개는 잇지 않음" for (table, phrase), count in sorted(own.items())]
    for n in notes:
        print(f"  주의: {n}")
    return failures


# ---------------------------------------------------------------- main


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["convert", "load", "link", "eval"])
    parser.add_argument("--table", default="TB.E4.7.DT", help="표 ID. convert와 load는 all도 받는다")
    parser.add_argument("--case", help="상황 값 JSON (데이터 요소 label 또는 ID: 값)")
    parser.add_argument("--cases", help="상황 목록 JSON 파일 [{name, case, expect}]. expect는 처음 확정된 규칙의 ID 또는 status. "
                                        "expect_candidates(후보 규칙 ID), expect_missing(필요한 정보), "
                                        "expect_absent(값이 없어서 확정된 규칙의 그 항목)는 적으면 견준다")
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
        failures += link_triggers()  # 표와 표를 잇는 일은 표가 모두 들어간 뒤에 한다
        if failures:
            raise SystemExit("검증 실패:\n  " + "\n  ".join(failures))
    elif args.command == "link":
        failures = link_triggers()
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
                candidates = [r["id"] for r in result["candidate_rules"]]
                absent = list(dict.fromkeys(c["attribute"] for r in result["rules"] for c in r.get("met_by_absence", [])))
                wrong = [f" ({name}: 기대 {item[k]} / 결과 {actual})"  # 후보 규칙, 필요한 정보, 값 없음은 적어 둔 사례에서만 견준다
                         for k, name, actual in (("expect_candidates", "후보", candidates), ("expect_missing", "부족", result["missing"]),
                                                 ("expect_absent", "값 없음", absent))
                         if k in item and sorted(item[k]) != sorted(actual)]
                ok = ok and not wrong
                passed += ok
                extra = "".join(f" ({name}: {', '.join(values)})" for name, values in (
                    ("후보", [c.split(".")[-1] for c in candidates]), ("부족", result["missing"]),
                    ("값이 없어서 확정", absent), ("가정", result.get("assumed"))) if values)
                print(f"{'✅' if ok else '❌'} {item['name']}: 기대 {item['expect']} / 결과 {got}{extra}{''.join(wrong)}")
            print(f"{passed}/{len(cases)} 통과")
        else:
            print(json.dumps(evaluate(table, json.loads(args.case)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
