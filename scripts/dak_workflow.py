"""TB DAK의 업무 과정(Workflow A~G)을 그래프에 넣고 판단표·항목과 잇는다.

과정의 내용은 WHO가 DAK와 함께 낸 BPMN 원본(data/tb_dak/TB DAK_BPMN files/*.bpmn, 과정마다 한 파일)에서 읽는다.
DAK 본문 PDF의 흐름도(Fig. 5~11)와 같은 내용이다. 전체 그림(0-tb-overview), 기관 사이의 메시지, 담당(레인)은 넣지 않는다.

  (:Process)                          업무 과정 (A 등록 ~ G 집계 보고)
  (:Class:Activity {kind})            흐름도의 요소. kind: 활동 / 판단 활동 / 하위 과정 / 묶음 / 분기 / 병렬 분기 / 시작 / 종료
  (:Activity)-[:PART_OF]->(:Process 또는 하위 과정·묶음인 :Activity)
  (:Activity)-[:NEXT {when, link, unconfirmed}]->(:Activity)
                                      순서. when은 분기에서 나갈 때의 답, link는 다른 과정으로 넘어가는 순서,
                                      unconfirmed는 원본만으로 도착지가 정해지지 않아 임상 확인이 필요한 순서
  (:Activity)-[:TRIGGER]->(:DecisionTable)         이 활동에서 이 표를 쓴다. 표의 Trigger 칸(활동 ID + 이름)을 그대로 옮긴 것이다
  (:Activity)-[:PRODUCES]->(:Observable)           활동에서 생기는 항목. 데이터 사전의 Activity ID 칸을 그대로
                                                   옮긴 것이다. 한 항목이 여러 활동에서 생길 수 있다

  (:Activity)-[:TRIGGER]->(:Schedule)              TB.D14는 판단표가 아니라 일정표를 쓴다 (dak_schedule.py)

활동과 과정의 annotations는 본문 PDF의 설명("notes and annotations")이고 annotations_page는 그 쪽 번호다 (dak_notes.py).
본문의 제목이 흐름도의 이름과 다르면 annotations_title에 남긴다. note는 흐름도에 붙은 메모다.

ID는 원본의 번호로 만든다 ("4.7 Determine TPT eligibility" → TB.E4.7). 번호가 없는 요소는 규칙대로 붙이고
unnumbered로 표시한다: 번호 있는 요소 바로 뒤의 분기는 그 ID + .G, 그 밖에는 과정 ID + 종류 글자(SP 하위 과정·묶음,
T 활동, G 분기, P 병렬 분기) + 파일에 나오는 순번, 시작과 종료는 .start / .end. 원본의 요소 ID는 bpmn_id에 둔다.
다른 과정으로 가는 연결 이벤트(link event)는 노드로 두지 않고, 나가는 쪽의 앞 요소에서 들어오는 쪽의 뒤 요소로 NEXT를 잇는다.

하위 과정(subProcess)은 한 단계를 순서대로 펼친 것이고, 묶음(adHocSubProcess)은 여러 활동을 순서 없이 묶은 상자다.
둘 다 들어오고 나가는 순서는 그 노드에 잇는다. 하위 과정은 안의 시작 노드에서 시작해 종료 노드에서 끝나고(ordered),
묶음은 안의 활동을 어느 순서로든 한다.
기존 노드(판단표, 규칙, 항목)는 바꾸지 않는다. 지울 때: MATCH (n {example:'tb-dak-workflow'}) DETACH DELETE n

사용법:
  python scripts/dak_workflow.py load     # 지우고 다시 넣은 뒤 검증
  python scripts/dak_workflow.py check    # 검증만
"""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

from dak_decision_table import DATA_DIR, DICT_XLSX, activity_of, norm
from dak_notes import read_notes

BPMN_DIR = DATA_DIR / "TB DAK_BPMN files"
SOURCE_ID = "WHO-TB-DAK-1.0.0"
STATUS = "초안"  # 원본을 그대로 옮겼지만 임상 검토는 받지 않았다
# 파일 → (과정 ID, 과정 이름, DAK 본문의 그림 번호). BPMN 파일에는 과정 이름이 없어 본문의 이름을 쓴다
PROCESSES = {
    "a-registration.bpmn": ("TB.A", "Registration", "Fig. 5"),
    "b-screening.bpmn": ("TB.B", "Screening", "Fig. 6"),
    "c-diagnosis.bpmn": ("TB.C", "Diagnosis", "Fig. 7"),
    "d-tb-treatment.bpmn": ("TB.D", "TB treatment", "Fig. 8"),
    "e-tpt.bpmn": ("TB.E", "TPT", "Fig. 9"),
    "f-referral.bpmn": ("TB.F", "Referral", "Fig. 10"),
    "g-aggregate-reporting.bpmn": ("TB.G", "Aggregate reporting and data use", "Fig. 11"),
}
# 한 과정에서 다른 과정으로 들어가는 입구가 둘 이상이면 원본만으로는 어느 출구가 어느 입구로 가는지 알 수 없다.
# (나가는 과정, 들어가는 과정) → 쓸 입구의 이름. 이렇게 이은 순서는 unconfirmed로 표시하고, 쓰지 않은 입구는 알린다.
# 진단 → 치료: 출구 둘의 이름이 모두 "D. TB treatment"다. 임상 확인 전까지 둘 다 "TB disease confirmed" 입구로 잇는다.
LINK_CHOICES = {("TB.C", "TB.D"): "C. Diagnosis (TB disease confirmed)"}
TAG = "tb-dak-workflow"
TASK, GATEWAY, PARALLEL, SUBPROCESS, DECISION, START, END = "활동", "분기", "병렬 분기", "하위 과정", "판단 활동", "시작", "종료"
GROUP = "묶음"  # 여러 활동을 순서 없이 묶은 상자 (BPMN adHocSubProcess). 하위 과정은 한 단계를 순서대로 펼친 것 (subProcess)
CONTAINERS = {SUBPROCESS, GROUP}  # 안에 다른 요소를 담는 종류
BPMN_KINDS = {"task": TASK, "businessRuleTask": DECISION, "subProcess": SUBPROCESS, "adHocSubProcess": GROUP,
              "exclusiveGateway": GATEWAY, "parallelGateway": PARALLEL, "startEvent": START, "endEvent": END}
LINK_EVENTS = {"intermediateThrowEvent": "throw", "intermediateCatchEvent": "catch"}
UNNUMBERED_PREFIX = {SUBPROCESS: "SP", GROUP: "SP", TASK: "T", DECISION: "T", GATEWAY: "G", PARALLEL: "P"}
KINDS = {TASK, DECISION, SUBPROCESS, GROUP, GATEWAY, PARALLEL, START, END}
SCHEDULE_OF = {"TB.D14": "TB.D14.S"}  # 표 아이콘이 있지만 판단표가 아니라 일정표를 쓰는 활동과 그 일정표


def local(element):
    return element.tag.rsplit("}", 1)[-1]


def read_bpmn(path, process_id):
    """BPMN 파일 하나를 읽는다. 돌려주는 것: 노드 목록, 순서 목록, 나가는 연결(throw), 들어오는 연결(catch)."""
    root = ET.parse(path).getroot()
    raw, links, flows, notes, order = {}, {}, [], {}, []  # raw: 원본 ID → 노드. links: 원본 ID → 연결 이벤트

    def walk(element, parent):
        for child in element:
            tag, name = local(child), norm(child.get("name") or "")
            inner = {local(x) for x in child}
            if tag in BPMN_KINDS:
                m = re.match(r"(\d+(?:\.\d+)*)\.?\s*(\D.*)", name)
                raw[child.get("id")] = {
                    "bpmn_id": child.get("id"), "kind": BPMN_KINDS[tag], "number": m[1] if m else None,
                    "name": m[2] if m else name, "bpmn_parent": parent, "process": process_id,
                    "ordered": {"subProcess": True, "adHocSubProcess": False}.get(tag),
                    "repeats": "standardLoopCharacteristics" in inner, "message": "messageEventDefinition" in inner, "note": None}
                order.append(child.get("id"))
                walk(child, child.get("id"))
            elif tag in LINK_EVENTS and "linkEventDefinition" in inner:
                links[child.get("id")] = {"way": LINK_EVENTS[tag], "name": name, "process": process_id}
            elif tag == "sequenceFlow":
                flows.append((child.get("sourceRef"), child.get("targetRef"), norm(child.get("name") or "") or None))
            elif tag == "textAnnotation":
                notes[child.get("id")] = norm("".join(child.itertext()))
            elif tag == "process":
                walk(child, None)

    walk(root, None)
    for a in root.iter():  # 주석은 그것이 붙은 요소의 note로
        if local(a) == "association":
            for node, note in ((a.get("sourceRef"), a.get("targetRef")), (a.get("targetRef"), a.get("sourceRef"))):
                if node in raw and note in notes:
                    raw[node]["note"] = notes[note]

    incoming = defaultdict(list)
    for source, target, _ in flows:
        incoming[target].append(source)
    counters = Counter()

    def numbered(kind_key, base):
        counters[kind_key] += 1
        return base if counters[kind_key] == 1 else f"{base}{counters[kind_key]}"

    for bpmn_id in order:  # 번호가 있는 요소 먼저
        node = raw[bpmn_id]
        node["unnumbered"] = node["number"] is None
        node["id"] = None if node["unnumbered"] else f"{process_id}{node['number']}"
    for kinds in (CONTAINERS, {TASK, DECISION, GATEWAY, PARALLEL}, {START, END}):  # 부모의 ID가 먼저 정해져야 한다
        for bpmn_id in order:
            node = raw[bpmn_id]
            if node["id"] or node["kind"] not in kinds:
                continue
            kind = node["kind"]
            sources = [raw[x]["id"] for x in incoming[bpmn_id] if x in raw]
            if kind in (START, END):
                base = raw[node["bpmn_parent"]]["id"] if node["bpmn_parent"] else process_id
                suffix = "start" if kind == START else "end"
                node["id"] = numbered((base, kind), f"{base}.{suffix}")
            elif kind == GATEWAY and len(incoming[bpmn_id]) == 1 and sources and not raw[incoming[bpmn_id][0]]["unnumbered"]:
                node["id"] = f"{sources[0]}.G"
            else:
                counters[kind] += 1
                node["id"] = f"{process_id}.{UNNUMBERED_PREFIX[kind]}{counters[kind]}"
    for node in raw.values():
        node["parent"] = raw[node["bpmn_parent"]]["id"] if node["bpmn_parent"] else process_id

    edges, throws, catches = [], [], []
    for source, target, when in flows:
        if source in raw and target in raw:
            edges.append({"from": raw[source]["id"], "to": raw[target]["id"], "when": when, "unconfirmed": False})
        elif source in raw and links.get(target, {}).get("way") == "throw":
            throws.append({**links[target], "from": raw[source]["id"], "when": when})
        elif target in raw and links.get(source, {}).get("way") == "catch":
            catches.append({**links[source], "to": raw[target]["id"]})
        else:
            raise SystemExit(f"{path.name}: 읽지 못한 순서 {source} → {target}")
    return list(raw.values()), edges, throws, catches


def read_workflow():
    """BPMN 파일 전체를 읽어 과정, 노드, 순서로 돌려준다. 다른 과정으로 가는 연결 이벤트는 NEXT로 풀어 잇는다."""
    missing = [name for name in PROCESSES if not (BPMN_DIR / name).exists()]
    if missing:
        raise SystemExit(f"BPMN 파일이 없습니다: {missing} ({BPMN_DIR})")
    doc = {"source_id": SOURCE_ID, "status": STATUS, "notes": [],
           "processes": [{"id": pid, "name": name, "figure": figure, "file": file} for file, (pid, name, figure) in PROCESSES.items()]}
    nodes, flows, throws, catches = [], [], [], []
    for file, (process_id, _, _) in PROCESSES.items():
        n, f, t, c = read_bpmn(BPMN_DIR / file, process_id)
        nodes, flows, throws, catches = nodes + n, flows + f, throws + t, catches + c
    by_letter = {pid[-1]: pid for pid, _, _ in PROCESSES.values()}
    by_name = {name.casefold(): pid for pid, name, _ in PROCESSES.values()}
    used = set()

    def entries(source, target):
        """source 과정에서 target 과정으로 들어가는 곳: (뒤 요소 ID 목록, 미확정 여부)."""
        found = [c for c in catches if c["process"] == target and c["name"].startswith(f"{source[-1]}.")]
        names = sorted({c["name"] for c in found})
        unconfirmed = False
        if len(names) > 1:
            if (source, target) not in LINK_CHOICES:
                raise SystemExit(f"{source} → {target}: 입구가 둘 이상인데 정해 둔 것이 없음 {names}")
            names, unconfirmed = [LINK_CHOICES[(source, target)]], True
        if names:
            used.add((target, names[0]))
            return [c["to"] for c in found if c["name"] == names[0]], unconfirmed
        starts = {n["id"] for n in nodes if n["process"] == target and n["kind"] == START
                  and n["parent"] == target and not n["message"]}  # 입구가 없으면 과정의 시작 다음으로
        return [f["to"] for f in flows if f["from"] in starts], False

    for throw in throws:
        source = throw["process"]
        m = re.match(r"([A-G])\.\s+(.+)", throw["name"])
        if ":" in throw["name"]:  # "Link to TB care processes: B, C, D, E"
            targets = [by_letter[x] for x in re.findall(r"\b[A-G]\b", throw["name"].split(":", 1)[1])]
        elif m:  # "C. Diagnosis". 글자와 이름이 어긋나면 이름을 따른다 (원본의 "E. Referral")
            named = next((pid for name, pid in by_name.items() if name.startswith(m[2].casefold())), None)
            if named and named != by_letter[m[1]]:
                doc["notes"].append(f"{source}: 나가는 연결 {throw['name']!r}의 글자와 이름이 어긋나 이름({named})을 따름")
            targets = [named or by_letter[m[1]]]
        else:  # 과정 이름이 없는 연결은 같은 과정 안에서 이어진다
            targets = [source]
        for target in targets:
            if target == source:
                inner = [c for c in catches if c["process"] == source and not re.match(r"[A-G]\.\s", c["name"])]
                if len(inner) != 1:
                    raise SystemExit(f"{source}: 과정 안의 연결 {throw['name']!r}의 도착지를 정하지 못함")
                used.add((source, inner[0]["name"]))
                tos, unconfirmed = [inner[0]["to"]], False
                doc["notes"].append(f"{source}: 과정 안의 연결 {throw['name']!r} → {inner[0]['name']!r}")
            else:
                tos, unconfirmed = entries(source, target)
            if not tos:
                raise SystemExit(f"{source} → {target}: 들어갈 곳이 없음 ({throw['name']!r})")
            flows += [{"from": throw["from"], "to": to, "when": throw["when"], "unconfirmed": unconfirmed} for to in tos]
            if unconfirmed:
                doc["notes"].append(f"미확정: {throw['from']} → {tos} ({source}에서 {target}로 가는 입구가 둘 이상)")
    for process, name in sorted({(c["process"], c["name"]) for c in catches} - used):
        if not any(t["process"] == by_letter.get(name[0]) for t in throws):
            doc["notes"].append(f"{process}: 들어오는 연결 {name!r}로 오는 출구가 원본에 없음")
        else:
            doc["notes"].append(f"{process}: 들어오는 연결 {name!r}는 잇지 않음 (미확정)")
    process_of = {n["id"]: n["process"] for n in nodes}
    for flow in flows:
        flow["link"] = process_of[flow["from"]] != process_of[flow["to"]]
    duplicates = [k for k, v in Counter(n["id"] for n in nodes).items() if v > 1]
    if duplicates:
        raise SystemExit(f"ID가 겹침: {duplicates}")
    return doc, nodes, flows


def item_activities():
    """데이터 사전에서 항목마다 생기는 활동을 읽는다: {항목 ID: {활동 ID: 적힌 이름}}.
    같은 항목이 여러 시트(과정별 시트와 공통 시트)에 나오면 합친다."""
    import warnings

    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(DICT_XLSX, read_only=True)
    found = defaultdict(dict)
    for ws in wb:
        rows = ws.iter_rows(values_only=True)
        head = [norm(c) if c else "" for c in next(rows, ())]
        if "Activity ID" not in head or "Data element ID" not in head:
            continue
        at, item = head.index("Activity ID"), head.index("Data element ID")
        for row in rows:
            if row[item] and row[at]:
                for m in re.finditer(r"(TB\.[A-G]\d+(?:\.\d+)?)\.?[ \t]+([^\n]+)", str(row[at])):
                    found[norm(row[item])].setdefault(m[1], norm(m[2]))
    return found


def load():
    """과정을 지우고 다시 넣는다. 파일(BPMN, 사전, 본문 PDF)을 먼저 다 읽고, 지우기·넣기·검증을 한 트랜잭션에서 한다.
    읽기나 검증이 실패하면 그래프는 이전 상태로 남는다."""
    from snomed_common import get_driver

    doc, nodes, flows = read_workflow()
    produces = [{"item": item, "activity": a} for item, acts in item_activities().items() for a in acts]
    name_of = {n["id"]: n["name"] for n in nodes}
    notes = [{"id": k, "text": v["text"] or None, "page": v["page"],
              "title": v["title"] if v["title"] != name_of.get(k) else None} for k, v in read_notes().items()]
    with get_driver() as driver, driver.session() as session, session.begin_transaction() as tx:
        tx.run("MATCH (n {example:$tag}) DETACH DELETE n", tag=TAG).consume()
        tx.run("""
            UNWIND $processes AS p
            CREATE (x:Process {id:p.id, display:p.name, figure:p.figure, source_file:p.file, status:$status, example:$tag})
            WITH x MATCH (s:Source {id:$source}) MERGE (x)-[:DERIVED_FROM]->(s)""",
               processes=doc["processes"], status=doc["status"], tag=TAG, source=doc["source_id"]).consume()
        tx.run("""
            UNWIND $nodes AS n
            CREATE (:Class:Activity {id:n.id, display:n.name, kind:n.kind, ordered:n.ordered, repeats:n.repeats,
                                     note:n.note, unnumbered:n.unnumbered, bpmn_id:n.bpmn_id, status:$status, example:$tag})""",
               nodes=nodes, status=doc["status"], tag=TAG).consume()
        tx.run("""
            UNWIND $nodes AS n
            MATCH (a:Activity {id:n.id}) MATCH (p {id:n.parent}) WHERE p:Process OR p:Activity
            CREATE (a)-[:PART_OF]->(p)""", nodes=nodes).consume()
        tx.run("""
            UNWIND $flows AS f
            MATCH (a:Activity {id:f.from}), (b:Activity {id:f.to})
            CREATE (a)-[:NEXT {when:f.when, link:f.link, unconfirmed:f.unconfirmed}]->(b)""", flows=flows).consume()
        triggers = [{"table": r["id"], "activity": activity_of(r["trigger"])[0]} for r in tx.run(
            "MATCH (t) WHERE t:DecisionTable OR t:Schedule RETURN t.id AS id, t.trigger AS trigger").data()]
        tx.run("""
            UNWIND $rows AS row
            MATCH (a:Activity {id:row.activity}) MATCH (t {id:row.table}) WHERE t:DecisionTable OR t:Schedule
            CREATE (a)-[:TRIGGER]->(t)""", rows=triggers).consume()
        tx.run("""
            UNWIND $rows AS row
            MATCH (a:Activity {id:row.activity}), (o:Observable {id:row.item})
            CREATE (a)-[:PRODUCES]->(o)""", rows=produces).consume()
        tx.run("""
            UNWIND $notes AS n
            MATCH (a {id:n.id}) WHERE a:Activity OR a:Process
            SET a.annotations = n.text, a.annotations_page = n.page, a.annotations_title = n.title""", notes=notes).consume()
        print(f"과정 {len(doc['processes'])}개, 활동 노드 {len(nodes)}개, 순서 {len(flows)}개를 넣습니다.")
        check(tx)  # 실패하면 SystemExit으로 나가고, 커밋하지 않았으므로 되돌려진다
        tx.commit()


def expand(nodes, flows):
    """하위 과정을 풀어 낱낱의 노드 사이의 순서로 바꾼다 (도달 가능성 점검용)."""
    children = defaultdict(list)
    for n in nodes.values():
        children[n["parent"]].append(n["id"])

    def entries(node_id):
        node = nodes[node_id]
        if node["kind"] not in CONTAINERS:
            return [node_id]
        kids = children[node_id] if not node["ordered"] else [c for c in children[node_id] if nodes[c]["kind"] == START]
        return [e for kid in kids for e in entries(kid)]

    def exits(node_id):
        node = nodes[node_id]
        if node["kind"] not in CONTAINERS:
            return [node_id]
        kids = children[node_id] if not node["ordered"] else [c for c in children[node_id] if nodes[c]["kind"] == END]
        return [e for kid in kids for e in exits(kid)]

    edges = defaultdict(set)
    for f in flows:
        for a in exits(f["from"]):
            for b in entries(f["to"]):
                edges[a].add(b)
    for node in nodes.values():  # 묶음 안에서는 어느 활동에서든 다른 활동으로 갈 수 있다
        if node["kind"] == GROUP:
            for a in children[node["id"]]:
                edges[a] |= set(children[node["id"]]) - {a}
    return edges


def reachable(edges, start):
    seen, stack = set(), [start]
    while stack:
        for nxt in edges[stack.pop()]:
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def check(tx=None):
    """그래프의 과정을 파일과 견준다. tx를 주면 그 트랜잭션 안에서 읽는다 (load가 커밋 전에 검증할 때)."""
    from snomed_common import get_driver

    def read(session):
        nodes = {r["n"]["id"]: {**r["n"], "parent": r["parent"]} for r in session.run(
            "MATCH (n:Activity {example:$tag})-[:PART_OF]->(p) RETURN properties(n) AS n, p.id AS parent", tag=TAG).data()}
        flows = session.run("MATCH (a:Activity {example:$tag})-[x:NEXT]->(b:Activity) "
                            "RETURN a.id AS `from`, b.id AS to, x.when AS when, x.link AS link", tag=TAG).data()
        tables = session.run("MATCH (t:DecisionTable) OPTIONAL MATCH (a:Activity)-[:TRIGGER]->(t) "
                             "RETURN t.id AS table, t.trigger AS trigger, collect(a.id) AS activities, "
                             "collect(a.display) AS names ORDER BY table").data()
        stray = session.run("""
            MATCH (a)-[:TRIGGER]->(b) WHERE NOT a:Activity OR NOT (b:DecisionTable OR b:Schedule)
            RETURN collect(coalesce(a.id, '?') + ' → ' + coalesce(b.id, '?')) AS ids""").single()["ids"]
        produces = session.run("MATCH (a:Activity)-[:PRODUCES]->(o:Observable) RETURN a.id AS activity, o.id AS item").data()
        uses = session.run("""
            MATCH (t:DecisionTable)<-[:PART_OF]-(:Rule)-[:CONDITION]->(:RuleCondition)-[:ATTRIBUTE]->(o:Observable)
            MATCH (a:Activity)-[:TRIGGER]->(t)
            RETURN DISTINCT a.id AS activity, o.id AS item, o.display AS name ORDER BY activity, item""").data()
        items = {r["id"] for r in session.run("MATCH (o:Observable) RETURN o.id AS id")}
        base = {r["id"]: r["base"] for r in session.run("MATCH (o:Observable)-[:IS_A]->(b:Observable) RETURN o.id AS id, b.id AS base")}
        schedules = session.run("MATCH (t:Schedule) RETURN t.id AS id, t.trigger AS trigger, "
                                "[(a:Activity)-[:TRIGGER]->(t) | a.id] AS activities").data()
        texts = {r["id"]: r["text"] for r in session.run(
            "MATCH (a) WHERE a:Activity OR a:Process RETURN a.id AS id, a.annotations AS text")}
        return nodes, flows, tables, stray, produces, uses, items, base, schedules, texts

    if tx is not None:
        nodes, flows, tables, stray, produces, uses, items, base, schedules, texts = read(tx)
    else:
        with get_driver() as driver, driver.session() as session:
            nodes, flows, tables, stray, produces, uses, items, base, schedules, texts = read(session)
    if not nodes:
        raise SystemExit("그래프에 과정이 없습니다. 먼저 load를 실행하세요.")
    doc, expected_nodes, expected_flows = read_workflow()
    failures = []
    if len(nodes) != len(expected_nodes) or len(flows) != len(expected_flows):
        failures.append(f"파일과 그래프의 수가 다름: 노드 {len(expected_nodes)}/{len(nodes)}, 순서 {len(expected_flows)}/{len(flows)}")
    failures += [f"종류가 목록 밖: {n['id']} ({n['kind']})" for n in nodes.values() if n["kind"] not in KINDS]
    outgoing, incoming = defaultdict(list), defaultdict(list)
    for f in flows:
        outgoing[f["from"]].append(f)
        incoming[f["to"]].append(f)
    children = Counter(n["parent"] for n in nodes.values())
    for node_id, node in sorted(nodes.items()):
        outs, kind = outgoing[node_id], node["kind"]
        inside_unordered = nodes.get(node["parent"], {}).get("ordered") is False
        if kind == GATEWAY:
            answers = {f["when"] for f in outs}
            if None in answers or len(answers) < 2:
                failures.append(f"분기인데 답이 붙은 순서가 둘 이상이 아님: {node_id}")
        elif kind == PARALLEL:
            if len(outs) < 2 or any(f["when"] for f in outs):
                failures.append(f"병렬 분기인데 나가는 순서가 둘 이상이 아니거나 답이 붙음: {node_id}")
        elif kind == END:
            if outs:
                failures.append(f"종료인데 나가는 순서가 있음: {node_id}")
        elif inside_unordered:
            if outs or incoming[node_id]:
                failures.append(f"묶음 안의 활동에 순서가 있음: {node_id}")
        elif len(outs) != 1 or outs[0]["when"]:
            failures.append(f"나가는 순서가 정확히 하나가 아니거나 답이 붙음: {node_id} ({len(outs)}개)")
        if kind in CONTAINERS and not children[node_id]:
            failures.append(f"하위 과정이나 묶음인데 안의 활동이 없음: {node_id}")
        if kind not in CONTAINERS and children[node_id]:
            failures.append(f"하위 과정도 묶음도 아닌데 안에 활동이 있음: {node_id}")
        if kind in CONTAINERS and node["ordered"] is not (kind == SUBPROCESS):
            failures.append(f"하위 과정은 순서가 있고 묶음은 순서가 없어야 함: {node_id}")
        if kind == SUBPROCESS:
            inner = Counter(n["kind"] for n in nodes.values() if n["parent"] == node_id)
            if inner[START] != 1 or inner[END] != 1:
                failures.append(f"순서가 있는 하위 과정인데 안에 시작과 종료가 하나씩 있지 않음: {node_id}")
        if kind == START and incoming[node_id]:
            failures.append(f"시작인데 들어오는 순서가 있음: {node_id}")
    with_table = {a for t in tables for a in t["activities"]}
    failures += [f"표를 쓰는 활동이 정확히 하나가 아님: {t['table']} {t['activities']}" for t in tables if len(t["activities"]) != 1]
    if stray:
        failures.append(f"Activity에서 DecisionTable로 가지 않는 TRIGGER {len(stray)}건 {stray[:5]}")
    for t in tables:  # 관계가 표의 Trigger 칸과 같은 활동(ID와 이름)을 가리키는가
        cell = activity_of(t["trigger"])
        for activity, name in zip(t["activities"], t["names"]):
            if cell != (activity, norm(name)):
                failures.append(f"Trigger 칸과 활동이 다름: {t['table']} 칸 {t['trigger']!r} / 활동 {activity} {name!r}")
    for node_id, node in sorted(nodes.items()):
        if (node["kind"] == DECISION) != (node_id in with_table or node_id in SCHEDULE_OF):
            failures.append(f"판단 활동과 판단표가 맞지 않음: {node_id} ({node['kind']})")
    linked = {t["id"]: t["activities"] for t in schedules}
    failures += [f"일정표를 쓰는 활동에 일정표가 이어져 있지 않음: {a} → {s} (먼저 dak_schedule.py load를 실행)"
                 for a, s in SCHEDULE_OF.items() if linked.get(s) != [a]]
    failures += [f"일정표의 활동이 다름: {t['id']} {t['activities']}" for t in schedules
                 if t["activities"] != [activity_of(t["trigger"])[0]]]
    notes = read_notes()
    failures += [f"본문 설명이 그래프와 다름: {k}" for k, v in notes.items() if (v["text"] or None) != texts.get(k)]
    failures += [f"번호 있는 활동인데 본문에 설명 자리가 없음: {k}" for k, n in nodes.items()
                 if not n.get("unnumbered") and k not in notes]
    said = {i: acts for i, acts in item_activities().items() if i in items}  # 사전이 말하는 생기는 활동
    failures += [f"사전의 활동이 과정에 없음: {i} ({a})" for i, acts in said.items() for a in acts if a not in nodes]
    want, have = {(a, i) for i, acts in said.items() for a in acts}, {(p["activity"], p["item"]) for p in produces}
    failures += [f"PRODUCES가 사전과 다름: 빠짐 {sorted(want - have)}, 남음 {sorted(have - want)}"] if want != have else []

    edges = expand(nodes, flows)
    starts = [n for n in nodes if nodes[n]["kind"] == START and nodes[n]["parent"] not in nodes]  # 과정의 시작만
    seen = set(starts).union(*(reachable(edges, s) for s in starts))
    unreachable = sorted(n for n in nodes if n not in seen and nodes[n]["kind"] not in CONTAINERS)
    failures += [f"시작에서 닿지 않는 노드: {unreachable}"] if unreachable else []

    made_at, order_notes = defaultdict(list), []
    for p in produces:
        made_at[p["item"]].append(p["activity"])
    counts = Counter()
    for use in uses:  # 표가 조건으로 쓰는 항목이 그 표의 활동이나 앞에서 생기는가. 여러 활동에서 생기면 하나만 맞아도 된다
        sources = made_at.get(base.get(use["item"], use["item"]), [])  # 1차·2차 검사는 원래 항목으로 본다
        if not sources:
            counts["생기는 활동을 모름"] += 1
        elif use["activity"] in sources:
            counts["표와 같은 활동"] += 1
        elif any(use["activity"] in reachable(edges, source) for source in sources):
            counts["앞선 활동"] += 1
        else:
            counts["앞서지 않음"] += 1
            order_notes.append(f"{use['name']} ({use['item']}): {sources}에서 생기는데 {use['activity']}로 가는 길이 없음")

    print(f"활동 노드 {len(nodes)}개 ({', '.join(f'{k} {v}' for k, v in Counter(n['kind'] for n in nodes.values()).most_common())})")
    print(f"순서 {len(flows)}개 (다른 과정으로 넘어가는 것 {sum(1 for f in flows if f['link'])}개), "
          f"TRIGGER {len(with_table)}개(일정표 {len(schedules)}개 따로), PRODUCES {len(produces)}개, "
          f"설명이 있는 활동 {sum(1 for k in nodes if texts.get(k))}개")
    print("표가 쓰는 항목이 생기는 곳: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    for note in order_notes:
        print(f"  주의: {note}")
    if failures:
        raise SystemExit("검증 실패:\n  " + "\n  ".join(failures))
    for note in doc["notes"]:
        print(f"  주의: {note}")
    print("검증 통과")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["load", "check"])
    {"load": load, "check": check}[parser.parse_args().command]()


if __name__ == "__main__":
    main()
