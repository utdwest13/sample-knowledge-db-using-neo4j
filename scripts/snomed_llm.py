"""LLM이 후보 전체의 정의 구조(관계)를 비교해 입력과 가장 일치하는 SNOMED 개념을 고른다.

provider 지정 형식:
    ollama:<model>   로컬 Ollama (예: ollama:qwen3:14b)  — 데이터가 PC 밖으로 나가지 않음
    claude:<model>   Claude API (예: claude:claude-opus-5-5) — 입력 용어와 후보 정의가 Anthropic으로 전송됨

context (LLM에게 보여주는 후보 정보):
    candidates   후보의 이름·동의어·정의 관계 + 후보끼리의 IS_A 표시. 후보 중에서만 선택
    hierarchy    후보의 이름·동의어·정의 관계 + 상위 개념(up 홉) + 하위 개념(down 홉, 입력과 비슷한 순
                 최대 N개). 후보뿐 아니라 그 상위·하위 개념도 선택 가능 (벡터 검색이 놓친 정답을 계층으로 찾음)
"""

import json
import os
import time
import urllib.request

from snomed_common import RELATION_LABELS

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")

SYSTEM_PROMPT = """You map a clinical term to SNOMED CT concepts.

The input term may be Korean or English and has no structure of its own.
Work out what it means (body site, morphology, cause, laterality, etc.), then compare that
with the defining relationships of each candidate concept, and pick the candidate whose
meaning matches the input most exactly.

- Prefer an exact match. Do not pick a broader (parent) concept when a candidate that
  matches the input's specific site/morphology exists, and do not pick a narrower concept
  that adds detail the input does not state (e.g. laterality).
- Candidates that are only related (e.g. a symptom caused by the condition) are not matches.
- You must choose one of the candidate IDs given. If none fits, choose the closest and set
  match_type to "related" or "none".
- Keep the reason to one or two sentences."""

HIERARCHY_PROMPT = SYSTEM_PROMPT.replace(
    "- You must choose one of the candidate IDs given.",
    "- Each candidate also lists its ancestors (more general) and descendants (more specific),\n"
    "  with their IDs and hop distance. If a listed ancestor or descendant matches the input\n"
    "  more exactly than any candidate, select that concept's ID instead.\n"
    "- You must choose one of the IDs given (a candidate, or a listed ancestor or descendant).",
)

CONTEXTS = ["candidates", "hierarchy"]


def response_schema(allowed_ids):
    return {
        "type": "object",
        "properties": {
            "selected": {"type": "string", "enum": allowed_ids},
            "match_type": {"type": "string", "enum": ["exact", "broader", "narrower", "related", "none"]},
            "input_attributes": {
                "type": "object",
                "properties": {
                    "finding_site": {"type": "string"},
                    "morphology": {"type": "string"},
                    "cause": {"type": "string"},
                    "laterality": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "reason": {"type": "string"},
        },
        "required": ["selected", "match_type", "input_attributes", "reason"],
        "additionalProperties": False,
    }


def allowed_ids(candidates, context):
    """LLM이 고를 수 있는 ID: 후보 (+ hierarchy면 후보의 상위·하위 개념)"""
    ids = [c["id"] for c in candidates]
    if context == "hierarchy":
        for c in candidates:
            ids += [a["id"] for a in c.get("ancestors", [])]
            ids += [d["id"] for d in c.get("descendants", [])]
    return list(dict.fromkeys(ids))  # 순서 유지하며 중복 제거


def format_candidates(candidates, context="candidates"):
    """후보마다 이름·동의어·정의 관계를 적는다.

    candidates: 후보끼리의 IS_A를 표시. hierarchy: 상위 개념 ID와 하위 개념 목록을 붙인다.
    """
    ids = {c["id"] for c in candidates}
    blocks = []
    for c in candidates:
        lines = [f"[{c['id']}] {c['name']} ({c['semantic_tag']})"]
        if c.get("synonyms"):
            lines.append("  Synonyms: " + ", ".join(c["synonyms"]))
        if c.get("ko"):
            lines.append("  Korean: " + ", ".join(c["ko"]))
        for rel_type, label in RELATION_LABELS.items():
            targets = [r for r in c["relations"] if r["type"] == rel_type]
            if not targets:
                continue
            if context == "hierarchy" and rel_type == "IS_A":
                continue  # 아래 Ancestors 줄에 홉 수와 함께 표시
            parts = [r["target"] + (f" (= candidate {r['target_id']})"
                                    if context == "candidates" and r["target_id"] in ids else "")
                     for r in targets]
            lines.append(f"  {label}: " + ", ".join(parts))
        if context == "hierarchy":
            ancestors = c.get("ancestors", [])
            lines.append("  Ancestors (hops up): " + (", ".join(
                f"{a['name']} [{a['id']}] ({a['hops']})" for a in ancestors) or "none"))
            descendants = c.get("descendants", [])
            if descendants:
                shown = ", ".join(f"{d['name']} [{d['id']}] ({d['hops']})" for d in descendants)
                lines.append(f"  Descendants (hops down; {len(descendants)} of {c['descendants_total']}, "
                             f"most similar to input first): {shown}")
            else:
                lines.append("  Descendants: none")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def system_prompt(context="candidates"):
    return HIERARCHY_PROMPT if context == "hierarchy" else SYSTEM_PROMPT


def user_prompt(text, candidates, context="candidates"):
    return f'Input term: "{text}"\n\nCandidates:\n\n{format_candidates(candidates, context)}'


def _call_ollama(model, system, prompt, schema):
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "format": schema,
        "stream": False,
        "options": {"temperature": 0},
    }
    if model.startswith("qwen3"):
        body["think"] = False  # 사고 모드를 끄고 바로 답하게 함 (속도)
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["message"]["content"]


def _call_claude(model, system, prompt, schema):
    import anthropic

    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        # 안전 분류기가 거절하면 서버가 다른 모델로 다시 실행 (거절 시 응답 없음 방지)
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"refusal: {response.stop_details}")
    return next(b.text for b in response.content if b.type == "text")


def judge(provider, text, candidates, context="candidates"):
    """{selected, match_type, input_attributes, reason, latency, error}를 반환한다."""
    kind, _, model = provider.partition(":")
    schema = response_schema(allowed_ids(candidates, context))
    call = {"ollama": _call_ollama, "claude": _call_claude}[kind]
    start = time.time()
    try:
        result = json.loads(call(model, system_prompt(context), user_prompt(text, candidates, context), schema))
        if result.get("selected") not in schema["properties"]["selected"]["enum"]:
            raise ValueError(f"허용 목록 밖의 ID: {result.get('selected')}")
        result["error"] = None
    except Exception as e:  # 평가가 끊기지 않도록 기록만 하고 벡터 1위로 대체
        result = {"selected": None, "match_type": None, "input_attributes": {}, "reason": "", "error": str(e)}
    result["latency"] = time.time() - start
    return result
