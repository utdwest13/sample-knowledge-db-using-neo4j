# TB CDSS Agent 시험 자료

가상 환자와 시험 시나리오입니다. 실제 환자 기록은 여기에 두지 않습니다.

## patients/

가상 환자 한 명이 파일 하나입니다. `"virtual": true`가 없으면 `get_patient` 도구가 읽지 않습니다.

- `records`: 구조화된 데이터를 사전의 항목으로 옮긴 값. `item`(항목 이름 또는 ID), `value`, `date`, `source`.
  판단표에 바로 넣을 수 있습니다. 실제에서는 Semantic Layer(UDM)가 채울 자리입니다.
- `notes`: 기록지의 글. `type`은 의뢰서, 초진기록지, 경과기록지, 접수 문진 중 하나입니다.
  LLM이 읽고 후보 값을 뽑으며, 의사가 확인한 뒤에만 씁니다. 글의 형식은 실제 EMR의 것이 아니라 임의로 쓴 것입니다.

분기의 답과 후보 중 고르는 값(선별 방법, 레지멘)은 의사가 정하는 것이라 기록에 넣지 않았습니다.

## scenarios.json

시나리오마다 두 가지 기대가 있습니다.

- `tool_checks`: 도구를 불렀을 때 나와야 하는 결과. 지금 실행해 볼 수 있습니다.
  `case_from`은 그 환자의 records에서 온 값이고, `case_add`는 의사가 준 값입니다.
- `doctor`: 의사가 차례로 하는 말. `continues`가 있으면 그 시나리오의 말을 먼저 한 뒤에 이어서 합니다.
- `behavior`: Agent가 해야 할 말(`must`)과 하지 말아야 할 말(`must_not`). Agent를 실행한 기록을 사람이 읽고 봅니다.

```
python scripts/dak_tools.py check examples/tb_agent/scenarios.json   # 도구 검사 (LLM을 부르지 않음)
python scripts/dak_agent.py run examples/tb_agent/scenarios.json     # Agent 실행 (외부 LLM을 부름)
```

Agent를 실행하면 가상 환자의 기록과 도구의 결과가 고른 LLM 제공자(기본 Anthropic, `--provider openai`면 OpenAI, `--provider gemini`면 Google)의 API로 나갑니다. 기록은 `data/tb_dak/agent_runs/`에 남습니다.

연결은 `--provider`(또는 `TB_AGENT_PROVIDER`), 모델은 `--model`로 고릅니다. 연결마다의 기본 모델은 `.env`에 `TB_AGENT_MODEL_CLAUDE`, `TB_AGENT_MODEL_OPENAI`, `TB_AGENT_MODEL_GEMINI`로 적어 둘 수 있습니다.

환자의 값과 판단표의 결과는 WHO TB DAK v1.0.0을 적재한 그래프 기준입니다. 지식은 임상 검토 전 초안입니다.
