# 분야 프로파일: 임상 (초안)

공통 코어([../knowledge-schema.md](../knowledge-schema.md))를 임상 지식에 적용할 때 정하는 값입니다. 아직 초안입니다. 첫 예제(WHO 결핵 DAK의 결정표)로 정한 것은 아래 '첫 예제에서 정한 것'에 있고, 나머지는 미정입니다.

## 요약

| 프로파일 항목 | 임상 |
|---|---|
| 분류층 출처 | **외부 표준 재사용.** SNOMED CT(KHC Edition), LOINC(검사), 약품 코드 |
| modality 값 | 강한 권고, 조건부 권고, 조건부 비권고, 강한 비권고, 금기, 미지정 (초안, 임상 검토 전) |
| 근거 확실성 | Rule의 `evidence_certainty`: 높음, 중등도, 낮음, 매우 낮음 (초안) |
| 출처 구조 | 미정. 후보: 가이드라인 > 섹션 > 권고문, 의약품 허가사항 > 항목 |
| 원문 공식 출처 | 미정 (학회 가이드라인, 의약품 허가 정보 등) |
| 역할 어휘·attribute | 조건이 보는 항목은 문자열이 아니라 **Class(`:Observable`)**이고 `ATTRIBUTE` 관계로 가리킴 (첫 예제). 행위의 구체화(`:RuleRefinement`)만 행위의 자리 이름을 `attribute` 속성으로 씀 (`'대상'`) |
| 임상 범주 | 임시: `:Observable`(확인하는 항목), `:Finding`(값). 코어의 5개 범주에 더함 |
| 평가기 | 코드 (CQL은 나중에 검토) |
| 상황 입력 | FHIR 리소스 (Condition, Observation, MedicationRequest 등) |
| 의미 검토자 | 임상 전문가 |
| 예제 | WHO SMART Guidelines 결핵 DAK v1.0.0의 결정표 15장. 모델은 TB.E4.7.DT(결핵 예방치료 적격 여부) 한 장으로 정함. 원본과 변환 결과는 라이선스 확인 전이라 저장소에 없음 |

## 쓰임과 구조화 범위

이 Knowledge DB는 임상 환경의 CDSS Agent를 만드는 데 씁니다. 무엇을 얼마나 세밀하게 나눌지는 Agent가 하는 일로 정합니다 (2026-12-20).

- **Agent가 하는 일 (우선 여기까지로 정함):** 적용되는 권고를 근거와 함께 보여 주고, 빠진 정보를 묻고, 다음 판단으로 잇습니다. 처방·검사 오더를 권고와 대조하거나 오더 초안을 만드는 일은 지금 범위 밖입니다.
- **이 범위에서 글로 두는 것:** 처방 용량과 "하지 말라"는 Guidance 원문으로 보여 줍니다. 아직 나누지 않은 행위 문구 41가지(RuleAction 780개)도 나누지 않습니다(택일 묶음은 표 사이의 흐름을 볼 때 다시 정함). 평가기가 읽는 행위는 값 지정·제안·선택뿐이고, 다음 표를 부르는 `TRIGGER`는 문구만 있는 행위에도 걸립니다 (아래 '남은 행위 문구').
- **빠진 정보는 이렇게 다룹니다 (2026-12-20).** Agent는 아는 사실만으로 확정된 규칙과 후보 규칙을 보여 주고, 후보 규칙이 기다리는 정보를 요청합니다. 조건이 필수인지 선택인지는 원문으로 정할 수 없어 구조로 담지 않고, 평가기의 결과만 넓혔습니다 (아래 '평가: 값이 없으면 "정보 부족"').
- **다음 작업은 입력 쪽에 남은 일입니다.** 조건이 보는 항목 61개 중 55개는 표 바깥(환자 기록, 의료진의 답, 계산, 기관 설정)에서 와야 하는데, 외부 코드가 붙은 항목이 없습니다. 표 사이의 흐름에서 남은 것(아래 '표를 부르는 행위')도 이 범위 안에 있습니다.
- **나누는 기준 (초안):** 코드가 읽는 것은 구조로, 사람(Agent, 의료진)이 읽는 것은 원문 글로 둡니다. 구조로 나누기 전에 그 결과를 무엇이 읽는지를 먼저 확인합니다.
- **범위를 넓히면 행위를 더 나눕니다 (초안).** 처방·검사 오더와 대조하거나 오더를 만들 때, 같은 행위를 다르게 적는 출처가 둘 이상일 때, "하라"와 "하지 말라"의 충돌을 찾을 때, 행위의 대상에 걸린 다른 지식(약물 금기, 상호작용)을 따라갈 때입니다.

## 법령과 다른 점

1. **분류층은 만들지 않고 가져옵니다.** Class를 직접 만들기보다 SNOMED CT 개념을 Class로 쓰거나 `SAME_AS`로 연결합니다. SNOMED CT 데이터는 라이선스 때문에 공개 저장소에 넣지 않습니다(`data/` 사용).
2. **modality가 권고의 언어입니다.** 의무·금지가 아니라 권고의 방향과 강도, 그리고 금기입니다. 규칙마다 근거 확실성이 따로 붙습니다 (아래 'modality와 근거 확실성').
3. **규칙이 아닌 사실 관계가 많습니다.** 약물–약물 상호작용, 약물–부작용, 질환–증상은 개념 사이의 관계이고 빈도·근거 같은 불확실성이 붙습니다. 이를 담을 관계와 속성은 코어에 없으므로 새로 설계해야 합니다.
   - 담는 방식은 **관계 뼈대 + 문서**(코어 1.4)입니다. 그래프에는 `(약물)-[:INTERACTS_WITH {severity, 근거 수준, source_id}]->(약물)`처럼 관계와 걸러낼 값만 두고, 기전·관리 방법은 원문으로 둡니다.
   - 이 관계는 "일반적으로 그렇다"는 뜻입니다. 모든 환자에게 항상 일어나는 것이 아닙니다.
   - 기본은 **문서 + 개체 연결**(코어 1.4 ②)로 가이드라인 절을 SNOMED CT 개념에 겁니다. 이것만으로 상하관계 검색이 됩니다. 값으로 걸러야 하는 관계만 관계 뼈대로 올립니다.
   - 약물 계열(예: NSAID)에 걸린 사실을 개별 약물이 물려받는 것은 기본값 추론입니다. 개별 약물에 따로 기록된 사실을 우선하고, 물려받은 결과는 경로를 표시합니다.
4. **조건이 무겁습니다.** 검사 수치와 단위, 투약 기간, "진단 후 3개월 이내" 같은 시간 조건이 핵심입니다. 코어 11장의 "시간", "사건과 상태"를 먼저 정해야 합니다.
5. **상황이 FHIR로 들어옵니다.** FHIR 리소스의 코드(SNOMED CT, LOINC)가 분류층과 바로 연결됩니다.
6. **상황 데이터가 큽니다.** 환자 기록은 ABox이지만 Knowledge DB에 넣지 않고 FHIR 서버·CDW에 둡니다. 질문할 때 코드로 분류층과 연결합니다(코어 1.3). 약품 제품, 가이드라인 판본 같은 고정 참조 개체는 DB에 둘 수 있습니다.

## 정하지 않은 것

- 임상 지식 중 무엇을 먼저 할지: 가이드라인 권고, 약물 지식, 질환·증상 관계, 매핑 지식
- modality 값의 이름과 뜻풀이에 대한 임상 검토, 가이드라인마다 다른 등급 체계(GRADE 외)를 어떻게 받을지
- 결정표 규칙의 강도를 원래 권고문에서 가져오는 방법 (권고문 Rule과 연결할지, 값을 복사할지)
- 사실 관계(상호작용 등)를 담는 관계 타입, 속성(심각도, 빈도, 근거 수준), 관계의 의미
- 임상 범주의 이름과 목록 (`:Observable` / `:Finding`은 임시)
- 결정표가 아닌 형식(권고문, 허가사항)의 첫 예제와 그 원문
- 권고받는 일이 둘인 권고 문구를 담는 방법. 권고하는 행위는 `Recommend` 유형으로, 권고받는 행위는 RuleAction으로 세워 `OBJECT`로 가리키는 것으로 정함 (아래 '권고: Recommend'). 권고받는 일이 하나인 문구에만 적용했고, 둘인 문구(3가지, RuleAction 6개)는 "둘 다"를 말할 묶음이 필요해 택일 묶음(`:RuleActionGroup`)과 함께 정해야 함. 조언·고려 문구("Advice the client to …", "Consider …", 3가지 14개)를 같은 구조로 담을지도 정해야 함. "제안하고 고르게 하는" 행위는 정함 (아래 '제안과 선택')
- 행위 하나의 때를 말하는 조건("… if TB disease is ruled out", RuleAction 1개)을 담는 방법. 상황과 견주는 말이라 구체화가 아니라 조건인데, 지금 `CONDITION`은 Rule에만 붙음. 그 RuleAction에 붙일지 정해야 하고, 이 문구는 권고받는 일이 둘이라 붙일 안쪽 RuleAction도 아직 없음 (코어 11장 'RuleAction의 세부')
- 구체화(`:RuleRefinement`)로 담을 나머지 말과 자리 이름(`attribute`)의 목록. 대상의 제외("… (except FLQ)")만 담았음. 기준("based on DST results"), 수단("with first-line regimen"), 시기("in 1–2 weeks")는 그 문구의 유형과 대상을 나눌 때 정함 (아래 '행위의 구체화: RuleRefinement')
- 권고받는 의료진을 RuleAction에 잇는 방법. 코어의 `PARTY {role}`가 검토 중이라 지금은 잇지 않음. 구체화(`:RuleRefinement`)의 자리 하나로 둘 수도 있음
- 표가 없는 활동이나 다른 과정으로 보내는 행위를 잇는 방법. DAK의 업무 흐름도가 필요함 (다음 표를 부르는 행위는 `TRIGGER`로 정함, 아래 '표를 부르는 행위')
- Guidance 글 속의 지시(특히 "하지 말라")와 처방 용량을 구조로 담는 방법
- 계산한 값을 보는 조건(`Today () - X`)의 표현. 지금은 RuleCondition의 `transform` 속성(임시)

## modality와 근거 확실성

임상 규칙에는 서로 다른 세 가지가 붙습니다. 한 칸에 섞지 않고 나눠 둡니다.

| 무엇 | 어디에 | 값 |
|---|---|---|
| 권고의 방향과 강도 | Rule의 `modality` | 아래 표 |
| 근거의 확실성 | Rule의 `evidence_certainty` | 높음, 중등도, 낮음, 매우 낮음 |
| 시스템이 하는 일 | Rule의 `output_type`과 RuleAction의 유형. **modality가 아님** | 원문 값 그대로 (예: PlanDefinition, MedicationRequest) |

**modality 값 (초안)**

| 값 | 뜻 | 법령의 대응 |
|---|---|---|
| 강한 권고 | 대부분의 환자에게 시행 | 의무 |
| 조건부 권고 | 상황과 환자 선호에 따라 시행 | 노력의무, 허용 |
| 조건부 비권고 | 대부분의 경우 시행하지 않음 | |
| 강한 비권고 | 시행하지 않음 | 금지 |
| 금기 | 해당 환자에게 쓰면 안 됨 (허가사항, 약물 정보) | 금지 |
| 미지정 | 원문에 강도가 없거나 아직 확인하지 않음 | |

- 앞의 네 값은 WHO 가이드라인이 쓰는 GRADE 방식(방향 × 강도)을 따랐습니다. 값 이름과 뜻풀이는 초안이고 임상 검토가 필요합니다.
- 금기는 권고와 출처가 달라 따로 둡니다. 권고는 가이드라인이 내리고, 금기는 주로 약물 허가사항에서 옵니다.

**"권고한다"는 행위가 아니라 강도입니다.** 가르는 기준은 "누가 하는가"입니다.

| 누가 권고하나 | "권고"의 자리 | 예 |
|---|---|---|
| 가이드라인(문서 작성자) | `modality` | "~을 권고한다" → 행위는 권고받은 일(시행, 투여) |
| 시스템이 의료진에게 | RuleAction (유형 `Recommend`) | 결정표의 "Recommend to the health worker …" (아래 '권고: Recommend') |

코어의 "ACTION은 수범자가 직접 하는 행위"(코어 5.2)와 같은 원칙입니다. 규칙을 따르는 사람이 실제로 하는 일이 "권고하기"이면 행위이고, "치료하기"이면 권고는 강도입니다. 법령의 "처리할 수 있다"에서 "할 수 있다"가 modality(허용)인 것과 같습니다.

**결정표 규칙은 "미지정"으로 둡니다.**
- WHO 결정 로직에는 강도와 근거 확실성이 적혀 있지 않습니다. 설명 글에 "is recommended", "suggests", "should not", "contraindicated" 같은 문구는 있지만, 문구만 보고 자동으로 채우지 않습니다.
- 강도와 근거 확실성은 각 행의 Reference 칸(Rule의 `reference`)이 가리키는 가이드라인 원문에서 확인해 채웁니다.
- 결정 로직 전체의 출력 유형은 MedicationRequest, PlanDefinition, ActivityDefinition, CommunicationRequest, ServiceRequest 다섯 가지입니다. `output_type`에 원문 값 그대로 둡니다.

## 첫 예제에서 정한 것: WHO 결핵 DAK 결정표

WHO SMART Guidelines의 결핵 DAK(Digital Adaptation Kit) v1.0.0은 가이드라인을 데이터 사전(항목 182개, 선택지 약 340개)과 결정표 15장(규칙 704행), 일정표 1장으로 풀어 둔 자료입니다. 결정표에 나오는 항목은 그중 63개입니다. 먼저 TB.E4.7.DT(결핵 예방치료 적격 여부, 26행) 한 장으로 모델을 정했고, 그 뒤 결정표 15장을 모두 옮겼습니다(아래 '전체 결정표에 적용해 본 결과'). 스크립트는 `scripts/dak_decision_table.py`입니다.

모든 노드는 `status: 초안`이고 임상 검토를 받지 않았습니다.

### 결정표를 옮기는 규칙

| 결정표 | 그래프 |
|---|---|
| 표 한 장 | `(:DecisionTable {id, hit_policy, trigger, business_rule})` ─`DERIVED_FROM`─▶ `(:Source:Document)` |
| 행 하나 | `(:Rule {order})` ─`PART_OF`─▶ `(:DecisionTable)`. 행 번호와 Rule이 1:1 |
| 입력 칸 하나 | `(:RuleCondition)`. 한 행의 칸은 모두 충족(AND), `-`는 조건 없음 |
| "또는" | 원문대로 행을 나눔 |
| Action 칸 | `(:RuleAction)` 여러 개. `AND`로 이어진 순서를 `order`로 보존 |
| Action 칸의 문구 안에서 행위를 좁히거나 정보를 더하는 말 | `(:RuleAction)` ─`REFINEMENT`─▶ `(:RuleRefinement)`. 지금은 대상의 제외 하나 (아래 '행위의 구체화: RuleRefinement') |
| Trigger 칸 | 원문은 `trigger` 속성에 그대로. 이 표를 부르는 행위는 `(:DecisionTable)` ─`TRIGGER {basis}`─▶ `(:RuleAction)` (아래 '표를 부르는 행위') |
| 병합된 칸 | 맨 위 칸의 값을 아래 행이 물려받음 |

- **행 순서를 보존합니다.** 이 표의 적용 방식(hit policy)은 "처음 맞는 행"입니다. 앞쪽 24행은 대부분 제외 조건이고 마지막 두 행이 나머지를 모두 받는 구조라서, 순서가 바뀌면 결과가 달라집니다.
- **표는 두 가지로 이어집니다.** 한 표가 정했거나 그 표에서 사람이 고른 값이 다음 표의 입력이 되고(값), 한 표의 행위가 다음 표를 부릅니다(`TRIGGER`). 이 표의 RuleAction "Determine TPT regimen"은 다음 표 `TB.E6.DT`를 부르고, 그 대상(`TPT regimen`)은 `TB.E6.DT`가 정하는 항목입니다.

### 질문과 값은 모두 Class

데이터 사전의 항목(무엇을 확인하나)과 선택지(값)를 모두 `:Class`로 넣고, 범주 레이블로만 나눕니다.

```
(:Rule) ─CONDITION─▶ (:RuleCondition {operator:'in', display:'Risk group in Contacts'})
                        ├─ATTRIBUTE─▶ (Risk group :Class:Observable)
                        └─VALUE─────▶ (Contacts :Class:Finding) ─SAME_AS─▶ (:ExternalConcept {system:'SNOMED CT', code})

(Risk group :Class:Observable) ─HAS_OPTION─▶ (Contacts :Class:Finding)
```

- **질문인지 값인지는 관계가 정합니다.** `ATTRIBUTE`가 가리키면 확인하는 항목이고, `VALUE`가 가리키면 비교 값입니다. 코어의 "역할은 Class의 성질이 아니라 규칙 속 자리"와 같은 원칙입니다. WHO 사전도 항목과 선택지에 같은 종류의 ID를 주고, SNOMED CT와 LOINC도 "관찰 대상"을 개념으로 둡니다.
- **RuleCondition에는 항목 이름을 복사하지 않습니다.** 무엇을 보는지는 `ATTRIBUTE` 관계에만 있고, 평가는 관계와 ID로만 합니다. 코어 6장의 `attribute` 문자열 속성과 다른 점입니다(코어 11장 'RuleCondition의 항목'). 행위의 구체화(`:RuleRefinement`)는 조건이 아니며, 항목이 아니라 행위의 자리를 보므로 `attribute` 속성을 씁니다 (아래 '행위의 구체화: RuleRefinement').
- **값이 숫자·참거짓이면 RuleCondition의 속성(`value`, `unit`)에, 개념이면 `VALUE` 관계에 둡니다.** 한 조건이 값 여러 개를 가리키면 `VALUE`가 여러 개입니다.
- **`:Observable`의 속성:** `data_type`, `multiple`(복수 선택), `derived`(규칙이 값을 정하는 항목), `calculation`(계산 설명 원문), `default_when_missing`(값이 없을 때의 가정).
- **RuleCondition의 `display`:** 적재할 때 관계에서 조립한 표시용 문장입니다(예: `Age < 5 year`). 판단에는 쓰지 않습니다.
- **ID:** WHO가 준 ID를 그대로 씁니다(`TB.B3.DE.1`). 코어의 `K-` 규칙과 다르므로 외부 자료의 ID를 어떻게 받을지 정해야 합니다.
- **이름:** `display`는 원문(영어) 그대로이고, 한국어 이름은 Term(`status: 초안`)으로 붙입니다(코어 3.3).

### 값 지정도 RuleAction

원문의 Action 칸은 `Set 'Eligible for TPT' = 'FALSE' AND "Create clinical note"`처럼 값 지정과 행위를 나란히 씁니다. 둘 다 RuleAction으로 넣습니다.

```
(:Rule) ─ACTION {order:1}─▶ (:RuleAction {display:"Set 'Eligible for TPT' = 'FALSE'", value:false})
                               ├─ACTION_TYPE─▶ (Set :Class:Action)
                               └─OBJECT──────▶ (Eligible for TPT :Class:Observable)
        ─ACTION {order:2}─▶ (:RuleAction {display:'Create clinical note'})
                               ├─ACTION_TYPE─▶ (Create :Class:Action)
                               └─OBJECT──────▶ (Clinical note :Class:Object)
```

- **`Set`은 예약된 행위 유형입니다.** 평가기는 `ACTION_TYPE`이 `Set`인 RuleAction만 값 계산에 씁니다. 예약된 유형은 `Propose`, `Select`까지 셋입니다(아래 '제안과 선택').
- **값은 조건과 같은 방식으로 둡니다.** 참거짓·숫자는 RuleAction의 `value` 속성에, 개념은 `VALUE` 관계에 둡니다.
- **행위의 대상**이 데이터 사전에 있으면 그 `:Observable`을, 없으면 코어의 `:Object` 범주 Class를 만들어 가리킵니다. 대상이 행위이면 그 행위를 RuleAction으로 세워 가리킵니다 (아래 '권고: Recommend').
- **행위 유형·대상 분해는 초안입니다.** 전체 DAK의 행위 문구(값 지정 제외)는 77가지입니다. 사람이 나눈 것은 7가지이고(`action_parts.json`: 이 표의 3가지와 권고 문구 4가지), 제안과 선택 29가지는 변환기가 나눕니다. 나머지 41가지는 원문 `display`만 가진 RuleAction으로 들어갑니다.

적재 후 검증은 세 가지입니다.

- 모든 Rule에 RuleAction이 하나 이상 있는가
- 값 지정이면 대상이 정확히 하나이고, 값이 속성이나 `VALUE` 관계 중 정확히 한 곳에 있는가
- 값 지정도 제안도 아니면 값이 없는가

### 제안과 선택: Propose, Select

사람이 값을 고르는 항목을 원문은 행위 둘로 적습니다: `"Propose regimens: 3HP, 3HR, 4R, 6H, 9H" AND "Select regimen" AND "Determine dosage"`. 규칙이 후보를 내놓고, 사람이 그중에서 고릅니다. 둘 다 RuleAction으로 넣고, 값 지정과 같은 관계를 씁니다.

```
(TB.E6.DT.02 :Rule)
  ─ACTION {order:1}─▶ (:RuleAction {display:'Propose regimens: 3HP, 3HR, 4R, 6H, 9H'})
                         ├─ACTION_TYPE─▶ (Propose :Class:Action)
                         ├─OBJECT──────▶ (TPT regimen :Class:Observable)
                         └─VALUE───────▶ (3HP) (3HR) (4R) (6H) (9H)      후보마다 하나, 모두 :Class:Finding
  ─ACTION {order:2}─▶ (:RuleAction {display:'Select regimen'})
                         ├─ACTION_TYPE─▶ (Select :Class:Action)
                         └─OBJECT──────▶ (TPT regimen :Class:Observable)   같은 규칙의 제안과 같은 항목
  ─ACTION {order:3}─▶ (:RuleAction {display:'Determine dosage'})
```

| 예약된 유형 | `OBJECT` | `VALUE` | 뜻 |
|---|---|---|---|
| `Set` | 값을 정할 항목 | 정한 값 하나 (참거짓·숫자는 `value` 속성) | 규칙이 값을 정함 |
| `Propose` | 고를 항목 | 후보 하나 이상 | 규칙이 후보를 내놓음 |
| `Select` | 고를 항목 | 없음 | 사람이 고름. 고른 값은 규칙에 없고 상황으로 들어옴 |

- **`VALUE`의 뜻은 행위 유형이 정합니다.** 조건에서 연산자가 `VALUE`의 뜻을 정하는 것(코어 6.5)과 같습니다. `Set`이면 정한 값이고 `Propose`이면 후보입니다. 후보가 여럿이면 "그중에서"로 읽습니다.
- **후보는 규칙마다 다르므로 RuleAction에 붙습니다.** 항목이 가질 수 있는 값 전체는 항목의 `HAS_OPTION`이고(`TPT regimen`은 7개), 규칙이 내놓는 것은 그 일부입니다(위 규칙은 5개). `TB.E6.DT`의 제안 8개에는 서로 다른 목록이 6가지 있습니다.
- **`Select`는 `Propose`와 따로 둡니다.** 원문이 행위 둘로 적었습니다. 둘을 잇는 관계는 만들지 않습니다. 같은 규칙에 있고 같은 항목을 `OBJECT`로 가리킨다는 것으로 읽습니다.
- **예약된 유형의 뜻과 검증은 규칙에 직접 붙은 RuleAction에만 적용합니다.** 다른 행위의 대상인 RuleAction은 유형이 같아도 평가기가 읽지 않습니다 (아래 '권고: Recommend').
- **후보의 순서는 원문 문구(`display`)에만 있습니다.** `VALUE` 관계에는 순서가 없습니다.
- **이 DAK에서 규칙에 직접 붙은 선택은 모두 제안의 짝입니다.** 선택이 있는 규칙 147개 모두에 제안이 하나 있고, 선택이 바로 그다음 순서입니다. 다른 자료에서도 그럴지는 알 수 없어서 코어의 규칙이 아니라 이 프로파일의 검증으로 둡니다.

**문구에는 어느 항목인지가 적혀 있지 않습니다.** "regimen"은 표에 따라 `TPT regimen`이기도 하고 `TB treatment regimen`이기도 합니다. 그래서 변환기가 다음과 같이 정합니다.

| 정할 것 | 방법 | 수 |
|---|---|---|
| 제안의 항목 | 후보가 어느 항목의 선택지(`HAS_OPTION`)인지 | 146 |
| | 후보가 하나도 사전에 없으면, 같은 표의 다른 제안이 모두 가리키는 항목. `OBJECT` 관계에 `basis: '같은 표'`를 남김 | 1 (`TB.B4.DT.02`) |
| 선택의 항목 | 같은 규칙에 있는 제안의 항목 | 147 |
| 후보의 선택지 | 이름이 같음 (대소문자와 줄표 종류의 차이는 무시) | 289 |
| | 빗금 둘레의 공백만 다름 (`Hh/5` = `Hh / 5`) | 4 |
| | 사전에 없음. 임시 선택지(`not_in_dictionary`)로 세워 그 항목 아래에 둠 | 7 (이름 6가지) |

- **`OBJECT`의 `basis`는 추정으로 이은 대상에만 있습니다.** 문구나 후보에서 바로 정해진 대상에는 없습니다. 지금은 `TB.B4.DT.02`의 제안과 선택 두 곳입니다.
- **이름이 다른 후보를 사람이 짝지으면 `option_pairs.json`에 적습니다** (`trigger_pairs.json`과 같은 자리). 짝이 있으면 임시 선택지를 세우지 않고 그 선택지로 잇습니다. 아직 짝지은 것은 없습니다.
- 항목을 정하지 못한 제안과 선택은 유형을 붙이지 않고 원문 문구만 둡니다. 지금은 그런 것이 없습니다.

| 표 | 제안, 선택 | 항목 | 후보 |
|---|---|---|---|
| `TB.B4.DT` | 4, 4 | `TB screening algorithm` | 26 |
| `TB.E6.DT` | 8, 8 | `TPT regimen` | 22 |
| `TB.D9.DT` | 94, 94 | `TB treatment regimen` | 195 |
| `TB.D10.DT` | 41, 41 | `TB treatment regimen` | 57 |

**사람이 고른 값으로도 표가 이어집니다.** 앞 표의 선택이 가리키는 항목을 뒤 표의 조건이 봅니다.

| 고르는 표 | 항목 | 그 항목을 조건으로 보는 표 | 조건 |
|---|---|---|---|
| `TB.B4.DT` | `TB screening algorithm` | `TB.B7.DT` | 57 |
| `TB.E6.DT` | `TPT regimen` | `TB.E8.DT` | 39 |
| `TB.D9.DT`, `TB.D10.DT` | `TB treatment regimen` | `TB.D11.DT` | 306 |

**평가기는 적용된 규칙의 후보를 함께 돌려줍니다.** 상황에 그 항목의 값, 곧 사람이 고른 것이 들어 있으면 후보 안에 있는지도 알립니다. 값을 대신 고르지는 않습니다.

적재 후 검증은 다섯 가지를 더합니다.

- 제안이면 대상이 정확히 하나이고 후보가 하나 이상인가 (`value` 속성은 쓰지 않음)
- 제안의 후보가 모두 대상 항목의 선택지인가
- 선택이면 대상이 정확히 하나이고 값이 없는가
- 선택이 있는 규칙에 같은 항목을 대상으로 하는 제안이 정확히 하나 있는가
- `OBJECT`의 `basis`가 있으면 `같은 표`인가

이으려던 `VALUE` 관계가 그래프에 모두 생겼는지도 수를 맞춰 봅니다.

**드러난 것**

- **`TB.B4.DT`의 후보 이름 6가지가 사전에 없습니다.** "Screening with symptoms"(규칙 2개), "… with symptoms and CXR" 세 가지, "CXR single screening algorithm", 설명이 붙은 "mWRD single screening algorithm …"입니다. 이 이름들은 `TB.B7.DT`의 어느 조건에도 나오지 않으므로, 그것을 고르면 다음 표에서 맞는 규칙이 없습니다. 사전의 어느 선택지와 같은지는 사람이 정해야 합니다.
- **권고 문구 안에 든 선택이 있습니다.** `TB.E6.DT.09`와 `.10`은 제안 없이 "Recommend to the health worker to select …" 한 문구만 가집니다. 고를 대상(2차 약제)은 사전에 항목도 선택지도 없고, 용량 표로도 이어지지 않습니다. 규칙에 직접 붙는 행위는 `Select`가 아니라 권고(`Recommend`)이고, 고르는 일은 그 대상인 RuleAction으로 들어갑니다. 그 RuleAction의 유형도 `Select`이지만 규칙에 직접 붙지 않으므로 위 검증의 대상이 아닙니다 (아래 '권고: Recommend').
- **몇 개를 고르는지는 담지 않았습니다.** `TB treatment regimen`은 사전에서 복수 선택 항목이고 나머지 둘은 단일 선택 항목인데, 원문 문구는 모두 "Select …"라고만 합니다.
- **`TB.D11.DT`가 보는 또 하나의 항목은 어느 표도 내놓지 않습니다.** `Composition of TB treatment regimen`(조건 194개)을 대상으로 하는 값 지정이나 제안이 없습니다. 표 밖에서 들어오는 값입니다.

### 권고: Recommend

시스템이 판단을 의료진에게 넘기는 행을 원문은 한 문구로 적습니다: `"Recommend to the health worker to select appropriate second-line agents (except FLQ)"`. 이 행에서 시스템이 하는 일은 권고이므로(위 'modality와 근거 확실성'), 권고하는 행위를 RuleAction의 유형으로 붙입니다. 권고받는 행위는 RuleAction으로 따로 세워 `OBJECT`로 가리키고(코어 5.3 '대상이 행위일 때'), 그 행위에 붙은 제외는 구체화로 붙입니다(아래 '행위의 구체화: RuleRefinement').

```
(TB.E6.DT.09 :Rule {output_type:'CommunicationRequest'})
  ─ACTION {order:1}─▶ (TB.E6.DT.09.A1 :RuleAction {display:'Recommend to the health worker to select appropriate second-line agents (except FLQ)'})
                         ├─ACTION_TYPE─▶ (Recommend :Class:Action)
                         └─OBJECT──────▶ (TB.E6.DT.09.A1.1 :RuleAction {display:'select appropriate second-line agents (except FLQ)'})
                                            ├─ACTION_TYPE─▶ (Select :Class:Action)
                                            ├─OBJECT──────▶ (Second-line agents :Class:Object)
                                            └─REFINEMENT──▶ (TB.E6.DT.09.A1.1.R1 :RuleRefinement {attribute:'대상', operator:'NOT_IS_A'})
                                                               └─VALUE─▶ (Fluoroquinolones :Class:Object)
```

- **권고의 대상은 권고받는 행위입니다.** "무엇을 권고하는가"의 답은 2차 약제가 아니라 "2차 약제를 고르는 일"입니다. 2차 약제는 그 안쪽 행위의 대상입니다. 행위 유형(Class)에는 대상을 붙일 수 없으므로(코어 5.3) 안쪽 행위도 RuleAction으로 세웁니다.
- **안쪽 행위는 규칙에 직접 붙지 않습니다.** `ACTION`으로 붙은 것은 이 규칙이 하게 하는 행위(권고)이고, `OBJECT`로 가리켜진 것은 그 내용, 곧 권고받는 쪽이 할 일입니다. 평가기, `TRIGGER`, 예약된 유형의 검증은 규칙에 직접 붙은 행위만 봅니다. 평가기는 안쪽 행위를 바깥 행위에 딸린 내용으로 그대로 돌려줍니다.
- **안쪽 행위의 유형 `Select`는 예약된 뜻으로 읽지 않습니다.** 사전의 단어로는 "Select regimen"의 `Select`와 같아 같은 Class를 가리킵니다. 그러나 이 "select"에는 후보도, 고른 값을 적을 항목도, 그 값을 읽는 표도 없습니다. `TPT regimen`의 선택지 7개에 2차 약제가 없고, 사전에 2차 약제 항목이 없으며, 용량 표 `TB.E8.DT`에도 해당 규칙이 없습니다. 그래서 대상은 사전의 항목이 아니라 새로 세운 `:Object` Class(`Second-line agents`)입니다.
- **ID와 문구:** 안쪽 RuleAction의 ID는 바깥 ID에 순번을 붙이고(`TB.E6.DT.09.A1.1`), `display`는 바깥 문구 중 그 행위를 말하는 부분입니다. 변환기는 그 문구가 바깥 문구 안에 있는지 보고, 없으면 변환 메모에 남깁니다.
- **`Recommend`는 예약된 유형이 아닙니다.** 평가기는 이 유형을 따로 다루지 않고 행위 목록에 그대로 돌려줍니다. 분해는 사람이 붙인 초안이며, `action_parts.json`의 대상 자리에 글자 대신 안쪽 행위(`display`, `action`, `object`)를 적습니다.
- **권고받는 의료진**은 잇지 않았습니다. 안쪽 행위를 하는 쪽이 그 의료진입니다. 코어의 `PARTY {role}`가 정해지면 잇습니다 (코어 11장 '당사자 역할과 역할 어휘').

| 문구 ("Recommend to the health worker to …") | 표 | 수 | Output type | 대상 (권고받는 행위) |
|---|---|---|---|---|
| … select appropriate second-line agents (except FLQ) | `TB.E6.DT` | 2 | CommunicationRequest | `Select` + `Second-line agents` |
| … explore alternate diagnoses and to assess for TPT if TB disease is ruled out | `TB.B7.DT` | 1 | PlanDefinition | 없음 (권고받는 일이 둘) |
| … perform MDR-TB risk assessment and to review test results | `TB.C16.1.DT` | 2 | CommunicationRequest | 없음 (권고받는 일이 둘) |
| … score signs and symptoms and to make diagnostic and treatment decisions | `TB.C24.DT` | 3 | CommunicationRequest | 없음 (권고받는 일이 둘) |

**"(except FLQ)": 대상의 제외**

- **뜻:** "2차 약제 중에서 고르되, 고르는 것이 플루오로퀴놀론에 속하지 않을 것"입니다. 안쪽 행위에 구체화(`:RuleRefinement`)로 붙입니다(아래 '행위의 구체화: RuleRefinement'). `attribute`는 좁히는 자리(대상)이고, `NOT_IS_A`의 `VALUE`가 빼는 Class입니다.
- **규칙의 조건이 아닙니다.** 이 규칙이 언제 적용되는지는 Rule에 붙은 조건 둘(지표환자 MDR-TB, 플루오로퀴놀론 금기)이 정하고, 구체화는 권고받는 행위의 범위만 좁힙니다. 평가기는 조건만 환자 값과 비교하고, 구체화는 행위와 함께 그대로 돌려줍니다.
- **표시:** `display`는 `대상 NOT_IS_A Fluoroquinolones`이고, 원문 구절은 `source_text`("(except FLQ)")에 둡니다. 연산자는 결정표의 `in` / `not_in`이 아니라 `NOT_IS_A`입니다. 항목의 선택지 목록이 아니라 Class의 상하위로 보기 때문입니다.
- **빼는 Class는 새로 세웠습니다.** `Fluoroquinolones`(`TB.OBJ.fluoroquinolones`, `:Object`)는 약물 계열입니다. 사전에 같은 이름의 선택지(`TB.Comm.DE.52`, `:Finding`)가 있지만 금기·알레르기 항목의 값이고, WHO가 붙인 SNOMED CT 코드도 알레르기 소견이라 다른 개념입니다. 새 Class에는 외부 코드를 붙이지 않았습니다.
- **"except"는 규칙의 예외가 아닙니다.** `TB.E6.DT.08`과 `.09`는 조건(`not_in` / `in Fluoroquinolones`)으로 이미 갈려 있어 `EXCEPTION_TO`가 필요 없습니다.
- 분해는 사람이 붙인 초안이며, `action_parts.json`에서 그 행위의 `refinements`에 적습니다.

적재 후 검증은 네 가지를 더합니다.

- `OBJECT`가 Class나 RuleAction만 가리키는가
- 대상이 행위이면 대상이 그것 하나뿐인가
- 대상인 행위에 유형이 있고 값이 없는가
- 대상인 행위가 규칙에 직접 붙지 않았고, 그것을 대상으로 삼는 행위가 하나뿐인가

이으려던 대상 행위가 그래프에 모두 생겼는지도 수를 맞춰 봅니다. 구체화의 검증은 아래 '행위의 구체화: RuleRefinement'에 있습니다.

**드러난 것**

- **원문의 Output type과 맞습니다.** `CommunicationRequest`인 규칙은 704개 중 8개이고, 7개가 권고 문구 하나만 가진 규칙입니다. 나머지 하나는 알림입니다(`TB.E4.7.DT.24`의 `Trigger alert`). 권고 문구 8개 중 `TB.B7.DT.27`만 PlanDefinition 규칙에서 값 지정 뒤에 옵니다.
- **권고받는 일이 둘인 문구가 셋입니다.** "explore … and to assess …"처럼 행위 둘이 이어집니다. 대상 행위를 둘 붙이면 "둘 중 하나"로 읽히므로(코어 5장 '여러 개일 때의 해석') 맞지 않습니다. "둘 다"를 말하는 묶음(`:RuleActionGroup`)이 정해질 때까지 이 문구 셋(RuleAction 6개)은 유형만 가지고, 권고받는 일은 원문 문구에 남습니다 ('정하지 않은 것').
- **제외는 찾을 수 있지만 판정할 수는 없습니다.** "플루오로퀴놀론을 빼라는 권고"는 조회됩니다. 그러나 고른 약이 플루오로퀴놀론인지는 판정하지 못합니다. 약은 `Composition of TB treatment regimen`의 선택지(`Levofloxacin`, `Moxifloxacin`)로 있지만, 어느 약이 플루오로퀴놀론인지는 정의 글에만 있고 약과 계열을 잇는 상하위(`IS_A`)가 없습니다. SNOMED CT 같은 외부 분류에서 가져와야 합니다.
- **제외의 까닭은 규칙의 조건에 있습니다.** `TB.E6.DT.09`는 플루오로퀴놀론 금기가 조건이고, `.10`은 지표환자의 내성 유형이 XDR-TB·pre-XDR-TB인 것이 조건입니다(사전의 정의로는 둘 다 플루오로퀴놀론 내성을 포함). 조건(까닭)과 제외(결과)는 그래프에서 이어져 있지 않습니다.
- **행위 문구에 든 제외·조건은 둘뿐입니다.** 행위 문구(값 지정 제외) 77가지 가운데 제외("except")나 조건("if")을 말하는 것은 이 문구와 "… if TB disease is ruled out"입니다. 뒤의 것은 권고받는 일이 둘인 문구라 아직 담지 못했습니다 ('정하지 않은 것'). 기준, 수단, 시기처럼 행위에 정보를 더하는 말은 아래 '행위의 구체화: RuleRefinement'의 표에 있습니다.
- **이름이 같은 Class가 둘입니다.** `Fluoroquinolones`가 `:Finding`(금기 항목의 값)과 `:Object`(약물 계열)로 따로 있습니다. 이름으로 찾으면 둘 다 나오므로 범주 레이블로 가려야 합니다.

### 행위의 구체화: RuleRefinement

행위 문구에는 행위(유형)와 대상 말고도 말이 더 붙습니다. "(except FLQ)", "based on DST results", "in 1–2 weeks" 같은 말입니다. 이런 말은 조건이 아닙니다. 조건은 규칙이 **언제 적용되는가**를 환자 값과 견주어 정하고, 이 말들은 규칙이 적용된 뒤에 **무엇을 어디까지 하는가**를 정합니다. 그래서 조건과 따로 `:RuleRefinement`(구체화)로 담고, 그 RuleAction에 `REFINEMENT`로 붙입니다.

```
(:RuleAction {display:'select appropriate second-line agents (except FLQ)'})
   ├─ACTION_TYPE─▶ (Select :Class:Action)
   ├─OBJECT──────▶ (Second-line agents :Class:Object)
   └─REFINEMENT──▶ (:RuleRefinement {attribute:'대상', operator:'NOT_IS_A'}) ─VALUE─▶ (Fluoroquinolones :Class:Object)
// "2차 약제 중에서 고르되, 고르는 것이 플루오로퀴놀론에 속하지 않을 것"
```

| | 조건 (`:RuleCondition`) | 구체화 (`:RuleRefinement`) |
|---|---|---|
| 정하는 것 | 규칙이 언제 적용되는가 | 그 행위가 무엇을 어디까지 다루는가 |
| 견주는 것 | 평가할 때 주어진 상황 (환자 값) | 규칙이 적용된 뒤에 정해지는 것 (고를 약 등) |
| 원문의 자리 | 결정표의 입력 칸 | Action 칸의 문구 안 |
| 붙는 곳 | Rule (`CONDITION`) | RuleAction (`REFINEMENT`) |
| 무엇을 보는지 | `ATTRIBUTE` 관계로 사전의 항목 | `attribute` 속성으로 행위의 자리 (지금은 '대상') |
| 평가기 | 규칙 적용 전에 판정 | 판정하지 않고 행위와 함께 돌려줌 |

- **좁히는 말과 정보를 더하는 말은 한 종류입니다.** 정보를 더하면 그만큼 행위가 좁아지기 때문입니다. "Review treatment regimen"에 "based on DST results"를 붙이든 "select appropriate second-line agents"에 "(except FLQ)"를 붙이든, 행위는 더 구체적인 것이 됩니다. 둘은 연산자로 갈립니다. 지금 목록은 `IS_A`(그 Class에 속함)와 `NOT_IS_A`(속하지 않음)이고, 빼는 말이 `NOT_IS_A`입니다.
- **가르는 물음:** 그 말을 뺐을 때 "무엇을 하는가"가 넓어지면 구체화이고, "언제 하는가"가 넓어지면 조건입니다. "… if TB disease is ruled out"은 조건입니다('정하지 않은 것').
- **속성:** `attribute`(행위의 어느 자리인가. 정해진 목록에서만 쓰며 지금은 '대상'), `operator`, `source_text`(원문 구절), `display`(표시용 문장). 값은 `VALUE`로 Class 하나를 가리킵니다. ID는 그 RuleAction의 ID에 `.R`과 순번을 붙입니다(`TB.E6.DT.09.A1.1.R1`).
- **RuleAction 하나에만 붙습니다.** 규칙에 직접 붙은 행위든 다른 행위의 대상인 행위든 같습니다. RuleAction에는 `CONDITION`을 붙이지 않습니다.
- **좁힌 대상을 Class로 따로 만들지 않습니다.** "플루오로퀴놀론을 뺀 2차 약제"는 이 규칙에서만 나오는 범위입니다. "규칙을 지우면 이것도 사라지는가"로 보면 사전이 아니라 규칙 쪽입니다.
- **판정에는 분류층이 필요합니다.** `NOT_IS_A`는 고른 것이 그 Class나 하위 Class에 속하는지를 `IS_A`로 봅니다. 상하위가 없으면 조회만 되고 판정은 되지 않습니다.
- **넣지 않는 것:** 가리킬 값이 없는 말("as appropriate")은 문구에 둡니다. Guidance, Annotations 같은 설명 글은 행위를 바꾸지 않으므로 Rule의 속성으로 둡니다.
- **이름:** 좁히는 것만 뜻하는 Restriction이 아니라, 좁히는 것과 정보를 더하는 것을 함께 뜻하는 Refinement로 정했습니다. SNOMED CT는 표현의 뜻을 구체화하는 속성들을 refinement라 부르고(Compositional Grammar), ODRL은 행위(Action)의 뜻을 구체화하는 제약을 `refinement`라 부릅니다(Information Model 2.2).
- **코어에는 올리지 않았습니다.** 임상 프로파일에서만 쓰는 노드와 관계입니다(`ATTRIBUTE`, `HAS_OPTION`, `TRIGGER`와 같음). 코어의 `CONDITION`은 Rule에만 붙습니다.

적재 후 검증은 여섯 가지입니다.

- `REFINEMENT`가 RuleRefinement만 가리키는가
- 구체화의 `attribute`와 연산자가 목록 안이고(`대상` / `IS_A`, `NOT_IS_A`), 값이 Class 하나인가
- '대상'을 보는 구체화가 붙은 행위에 Class인 대상이 있는가
- RuleRefinement가 RuleAction 한 곳에만 붙었고, 조건으로 쓰이지 않았는가
- RuleAction에 `CONDITION`이 붙지 않았는가
- 규칙의 조건이 RuleCondition이고, Rule 한 곳에만 붙었으며, 항목(`ATTRIBUTE`)이 정확히 하나인가

붙이려던 구체화가 그래프에 모두 생겼는지도 수를 맞춰 봅니다.

**이 DAK의 행위 문구에 붙은 말**

규칙에 직접 붙은 RuleAction 1,269개에서 표지어로 찾은 것입니다. 57개에 있고, 그중 3개에는 두 가지가 함께 있습니다. 분류는 초안입니다.

| 붙는 말 | 예 | RuleAction | 담을 곳 |
|---|---|---|---|
| 제외 | (except FLQ) | 2 | 구체화 (`대상` `NOT_IS_A`). 담음 |
| 기준 | based on DST results | 18 | 구체화 후보. 문구를 나눌 때 정함 |
| 받는 쪽 | to the health worker, the client | 14 | 구체화로 둘지 `PARTY {role}`로 둘지 미정 |
| 수단 | with first-line regimen | 13 | 구체화 후보. 문구를 나눌 때 정함 |
| 시기 | in 1–2 weeks (`Create task`의 과제 글 안) | 4 | 구체화 후보. 문구를 나눌 때 정함 |
| 방식 | as appropriate | 8 | 가리킬 값이 없어 문구에 둠 |
| 때 | if TB disease is ruled out | 1 | 조건. 붙일 곳 미정 |

- **좁히는 말은 57개 가운데 2개입니다.** 나머지는 대부분 정보를 더하는 말입니다.
- **숫자로 된 한도를 말하는 행위 문구는 없습니다.** 최대 용량 같은 말은 Action 칸에 나오지 않습니다.
- 지금 구체화로 담은 것은 제외 하나입니다. 나머지 문구는 유형과 대상도 아직 나누지 않았습니다(아래 '남은 행위 문구').

### 표를 부르는 행위: TRIGGER

결정표 머리말의 Trigger 칸은 그 표가 **쓰이는 활동**을 적습니다. 값은 활동 ID와 이름이고(`TB.E6. Determine the TPT regimen`), 15장 모두 활동 번호가 표 번호와 같습니다. 어느 규칙이 그 표를 부르는지는 적혀 있지 않습니다. 그래서 다른 표의 행위 문구를 활동 이름과 맞춰 잇습니다.

```
(TB.E6.DT :DecisionTable {trigger:'TB.E6. Determine the TPT regimen'})
    ─TRIGGER {basis:'이름 일치'}─▶ (:RuleAction {id:'TB.E4.7.DT.25.A2', display:'Determine TPT regimen'})

(TB.E4.7.DT.25 :Rule) ─ACTION {order:2}─▶ (같은 RuleAction)
(TB.E4.7.DT.25 :Rule) ─PART_OF─▶ (TB.E4.7.DT :DecisionTable)
```

- **방향은 표에서 행위로입니다.** Trigger가 표의 칸이기 때문입니다. `CONDITION`, `ACTION`처럼 칸을 가진 노드에서 칸을 채우는 쪽으로 가고, 원문은 속성(`trigger`)에 그대로 둡니다. 환자가 지나가는 방향과는 반대입니다.
- **행위 유형이 아니라 RuleAction을 가리킵니다.** 같은 문구 "Determine dosage"가 `TB.E6.DT` 안에서는 `TB.E8.DT`를, `TB.D9.DT`·`TB.D10.DT` 안에서는 `TB.D11.DT`를 부릅니다. Class(`:Action`)에는 붙이지 않습니다.
- **여러 개면 그중 하나입니다.** 한 표에서 나가는 `TRIGGER`가 여러 개면, 그중 하나만 실행돼도 그 표를 씁니다. RuleAction 하나가 부르는 표는 많아야 하나입니다.
- **새 노드는 만들지 않습니다.** 이미 있는 RuleAction을 가리키는 관계만 더합니다. `ACTION_TYPE`·`OBJECT` 분해와는 따로입니다.
- **코어의 관계 목록에 없는 임상 프로파일 관계입니다** (`ATTRIBUTE`, `HAS_OPTION`과 같음).

**이은 근거는 `basis`에 남깁니다.**

| `basis` | 뜻 | 수 |
|---|---|---|
| `이름 일치` | 행위 문구가 활동 이름과 같음. 대소문자, 관사, 끝의 마침표 차이는 무시하고 원문 오타 1건은 교정표로 맞춤 | 28 |
| `짝지음` | 문구가 달라 사람이 뜻을 보고 짝지은 초안. 문구만이 아니라 (행위가 있는 표, 문구)로 짝지음 | 145 |

- 짝과 오타 교정표는 `trigger_pairs.json`에 둡니다(`action_parts.json`과 같은 자리).
- **둘 다 해석입니다.** 원문은 행위와 표를 직접 잇지 않습니다. "문구가 활동 이름과 같으면 그 표를 부른다"는 것은 DAK의 업무 흐름도로 확인해야 합니다.
- **택일 문구는 묶음 전체를 가리킵니다.** `["Interpret RIF susceptibility test results" OR …]`처럼 선택지 하나가 활동 이름과 같으면 그 RuleAction을 잇습니다(13개). 그 선택지를 골랐을 때만 표가 불립니다. `:RuleActionGroup`으로 나누면 구성원으로 옮깁니다.
- **자기 표 안의 행위는 잇지 않습니다.** `TB.C24.DT`의 "Make diagnostic decision"(2개)은 그 표의 활동 이름과 같지만 그 활동 자체를 말합니다.

| 부르는 행위가 있는 표 | 불리는 표 | RuleAction | `basis` |
|---|---|---|---|
| `TB.E3.1.DT` | `TB.E4.7.DT` | 2 | 짝지음 |
| `TB.E4.7.DT` | `TB.E6.DT` | 2 | 이름 일치 |
| `TB.E6.DT` | `TB.E8.DT` | 8 | 짝지음 |
| `TB.C12.DT`, `TB.C24.DT` | `TB.C16.1.DT` | 10, 3 | 이름 일치 |
| `TB.C16.1.DT` | `TB.C16.4.DT` | 5 | 이름 일치 |
| `TB.C16.4.DT` | `TB.C20.DT` | 8 | 이름 일치 |
| `TB.D9.DT`, `TB.D10.DT` | `TB.D11.DT` | 94, 41 | 짝지음 |

**`TRIGGER`가 맡는 것은 15장 중 7장입니다.**

| 앞에 무엇이 있나 | 표 | 수 |
|---|---|---|
| 앞 표의 행위가 이 표의 활동을 가리킴 (`TRIGGER`) | E4.7, E6, E8, C16.1, C16.4, C20, D11 | 7 |
| 가리키는 행위는 없고, 앞 표가 정했거나 앞 표에서 고른 값을 조건에서 씀 | B7, C24, D9, D10 | 4 |
| 앞 표와 이어지는 것이 없음 | B4, E3.1, C7, C12 | 4 |

- 아래 8장에도 Trigger는 있지만, 무엇이 그 활동을 시작시키는지는 표 안에 없습니다. 활동 번호로 보면 표가 없는 활동 다음에 오며, 실제 순서는 아직 넣지 않은 업무 흐름도에 있습니다.
- `TB.B7.DT`는 `TB.B4.DT`에서 사람이 고른 값(`TB screening algorithm`)을 조건에서 씁니다(위 '제안과 선택'). `TRIGGER`로 이어진 E8과 D11도 앞 표에서 고른 값을 함께 씁니다.
- `TRIGGER`는 "누가 이 표를 부르나"까지만 말합니다. 표에 들어오기 위한 전제 조건(예: `TB.E6.DT`의 "치료를 수락한")은 담지 않습니다.

적재 후 검증은 네 가지입니다.

- `TRIGGER`가 DecisionTable에서 RuleAction으로만 가는가 (Class에는 붙지 않음)
- `basis`가 `이름 일치`나 `짝지음` 중 하나인가
- 자기 표의 행위를 가리키지 않는가
- RuleAction 하나를 표 둘 이상이 가리키지 않는가

### 평가: 값이 없으면 "정보 부족"

- **3값으로 평가합니다.** 조건은 참 / 거짓 / 모름 중 하나입니다. 상황에 값이 없는 항목을 보는 조건은 "모름"입니다.
- **아는 사실만으로 말할 수 있는 것을 세 가지로 돌려줍니다 (2026-12-20).** Agent는 이것으로 제안하고 정보를 요청합니다.

  | 결과 | 뜻 | 평가기의 키 |
  |---|---|---|
  | 확정된 규칙 | 조건이 모두 맞은 규칙 | `rules` |
  | 후보 규칙 | 아는 사실과 어긋나는 조건은 없지만, 값이 없어 판정하지 못한 조건이 있는 규칙. 그 조건(기다리는 조건)을 규칙마다 함께 돌려줌 | `candidate_rules`, 규칙마다 `waiting` |
  | 필요한 정보 | 후보 규칙이 기다리는 항목 | `missing` |

  `status`는 확정된 규칙이 있으면 "적용", 없고 후보 규칙이 있으면 "정보 부족", 둘 다 없으면 "해당 없음"입니다. "맞는 행 모두" 표에서는 확정된 규칙과 후보 규칙이 함께 나올 수 있습니다.
- **조건이 필수인지 선택인지는 가리지 않습니다.** 원문으로 정할 수 없기 때문입니다. 사전의 필수 표시(R / O / C)와 "Required if …" 줄은 입력 칸에 대한 것이고, 조건부 항목은 정보가 없으면 비워 둘 수 있다고 적혀 있습니다(사전 README). 그 환자에게 물을 필요가 없는 항목인지(예: 남성 환자의 임신 여부)는 DB가 정하지 않고 Agent와 의료진이 판단합니다. "모름"과 "해당 없음"도 DB에서 가르지 않습니다.
- **사전의 "언제 필요한 항목인지" 줄은 그래프에 조건으로 넣지 않습니다.** 항목에 조건을 붙이는 안을 검토했다가 접었습니다. 검토하며 확인한 것은 이렇습니다. 조건이 보는 항목 61개 중 42개에 이 줄이 있고, 그중 그대로 조건으로 옮길 수 있는 것은 31개(조건 33개)입니다. 나머지 11개는 그대로 옮길 수 없습니다. 6개는 표에 없는 항목을 가리키고, 2개는 표의 쓰임과 어긋나며(규칙 12개), 2개는 줄을 조건으로 읽지 못했고(사전의 선택지에 없는 값을 적은 줄 1개, 항목 이름 없이 적은 줄 1개), 1개는 업무 과정별 시트에 다른 줄이 따로 있습니다. 이 31개 항목을 보는 규칙 491개 중 278개에는 같은 행에 그 조건이 없습니다.
- **예 (가상의 환자, `TB.D10.DT`).** 다른 값은 알고 임신 여부·수유 여부·피임 의향만 모르면, 확정된 규칙은 없고 후보 규칙 7개와 필요한 정보 3개가 나옵니다. 후보 7개가 모두 Longer regimen을 제안하고 그중 하나만 BPaL도 제안합니다. 피임 의향이 없다는 것만 더 알면 규칙 2개가 확정되고, 후보 규칙 4개와 필요한 정보 2개가 남습니다.
- **"처음 맞는 행" 표에서는 앞 행의 "모름"이 뒤 행의 확정을 막습니다.** 앞 행이 맞을 수도 있기 때문입니다. 이때 뒤 행은 확정하지 않고 "잠정" 표시(`tentative`)를 달아 후보 규칙의 끝에 둡니다. 기다리는 조건은 없고, 앞선 후보가 모두 적용되지 않으면 적용됩니다.
- **값이 없음을 보는 조건(`is NULL`, 20개)은 값이 없으면 참입니다.** 표가 일부러 쓰는 방식입니다(예: 위험도 평가가 없으면 평가를 권고). 그래서 그 값을 넘기지 않으면 이 조건을 가진 규칙이 확정으로 나옵니다. 이렇게 쓰이는 항목은 4개입니다(`CD4 count`, `Total score`, `Risk of MDR-TB`, `TB diagnosis result`).
- **값이 없어서 맞은 조건은 규칙에 표시합니다 (2026-12-20).** 확정된 규칙이든 후보 규칙이든, 그런 조건이 있으면 `met_by_absence`에 담아 돌려줍니다. 값을 넘기지 않아서 맞은 것일 수 있으므로, Agent가 그 값을 다시 확인할 수 있게 하려는 것입니다. "맞는 행 모두" 표 4장에서 만들어 본 18개 상황에서는, 그 값을 견주는 다른 규칙이 후보로 남아 그 항목이 필요한 정보에도 함께 나왔습니다. "처음 맞는 행" 표(`TB.E4.7.DT`)에서는 맞은 행에서 평가가 끝나므로 필요한 정보에 나오지 않고, 이 표시로만 알 수 있습니다.
- **값이 없을 때의 가정(`default_when_missing`)**은 항목마다 명시합니다. 가정을 썼으면 결과에 표시합니다. 예제에 넣은 가정 하나("감염 검사 시행 여부가 없으면 시행하지 않은 것으로 봄")는 임상 검토가 필요합니다.

### 점수는 계산된 항목으로

"점수가 10점을 넘으면 치료"(TB.C24.DT 소아 진단)처럼 여러 소견을 합산해 판단하는 규칙은, 점수를 `derived`인 `:Observable` 하나로 두고 규칙은 그 숫자만 비교합니다. 계산용 Rule은 만들지 않습니다. WHO 결정표도 이 방식입니다.

| 단계 | 점수 Class에 두는 것 | 언제 |
|---|---|---|
| 1 | 정의 글과 출처 연결 | 점수를 EMR이나 입력 화면에서 받아올 때 |
| 2 | 채점 항목과 배점 (구조 미정) | 시스템이 점수를 직접 계산해야 할 때 |

아직 설계만 했고 적재하지 않았습니다. "N개 이상 해당" 같은 조건은 결정 로직 전체를 키워드로 찾았을 때 없었습니다.

### 확인한 것 (TB.E4.7.DT)

- 테스트 상황 12개가 변환한 JSON 기준과 그래프 기준 모두 기대한 규칙을 냅니다.
- 규칙 26개, RuleCondition 145개, RuleAction 47개(값 지정 21, 그 밖의 행위 26), 항목 10개, 값 23개.

### 드러난 문제 (TB.E4.7.DT)

- **표는 업무 흐름의 순서를 전제합니다.** "선별 양성 + 결핵 진단 + HIV 감염인"처럼 이 표에 오면 안 되는 조합을 넣으면 마지막 행이 받아 "적격"이 나옵니다. 표에 들어오기 위한 전제 조건을 따로 모델링해야 합니다.
- **EMR에 없는 항목이 판단을 막습니다.** 지표환자의 내성 정보가 없으면 26개 중 15개 규칙을 판단할 수 없습니다.
- **WHO의 SNOMED 매핑이 거칩니다.** 값 23개가 코드 16개에 연결됩니다(예: XDR-TB, MDR-TB, pre-XDR-TB가 모두 한 코드). `SAME_AS`를 "같다"로 읽으면 안 되고, EMR 코드로 값을 구분하려면 더 세밀한 매핑이 필요합니다.
- **범주가 값에 다 맞지는 않습니다.** 값을 모두 `:Finding`으로 넣었지만 일부는 SNOMED에서 소견이 아닌 한정값에 연결됩니다.
- **누가 하는가(`SUBJECT`)가 없습니다.** 결정표에는 수범자가 적혀 있지 않습니다.
- **modality가 모두 "미지정"입니다.** 결정표에 권고의 강도가 없기 때문입니다. 26개 규칙 모두 같은 참고 문헌(WHO 결핵 예방 운영 핸드북과 통합 가이드라인)을 가리키며, 원문에서 강도를 확인해 채워야 합니다.
- **라이선스:** WHO DAK는 CC BY-NC-SA 3.0 IGO입니다. 회사 사용이 비영리에 해당하는지, 변환한 데이터를 공개 저장소에 올려도 되는지 확인하지 않았습니다.

### 전체 결정표에 적용해 본 결과

같은 변환기로 DAK의 결정표 15개를 모두 옮겼습니다(`convert --table all`, `load --table all --reset`). 일정표(`TB.D14.S`)는 형식이 달라 뺐습니다.

| 항목 | 수 |
|---|---|
| DecisionTable | 15 |
| Rule | 704 |
| RuleCondition | 3,304. 모두 규칙에 붙음 |
| RuleAction | 1,271. 규칙에 직접 붙은 것 1,269 (값 지정 140, 제안 147, 선택 147, 사람이 나눈 행위 55, 원문 문구만 있는 행위 780), 다른 행위의 대상인 것 2 |
| RuleRefinement | 2. 둘 다 다른 행위의 대상인 RuleAction에 붙음 |
| 항목(`:Observable`) | 63 |
| 값(`:Finding`) | 211 (사전의 선택지 205, 임시 선택지 6) |
| `TRIGGER` 관계 | 173 (이름 일치 28, 짝지음 145) |

모델은 바꾸지 않았고, 변환기가 원문의 표기 차이를 읽도록 넓혔습니다.

- **범위 비교는 조건 둘로 나눕니다.** `12 'year' > "Age" ≥ 2 'year'`는 `Age < 12`와 `Age >= 2`가 됩니다. 값이 왼쪽에 오는 식도 같은 방식으로 뒤집습니다.
- **단위가 섞여 있습니다.** 나이 조건에 년과 월이 함께 쓰여, 평가할 때 년으로 맞춥니다.
- **적용 방식은 두 가지입니다.** "처음 맞는 행"(First)이 1장(`TB.E4.7.DT`), "맞는 행 모두, 행 순서대로"(Rule order)가 14장입니다.
- **계산식 조건이 있습니다.** `Today () - "Year of previous TB treatment" < 5`(32개 조건)는 항목을 그대로 비교하지 않습니다. 지금은 RuleCondition에 `transform: 'years_since'`를 두는 임시 방식입니다. 점수처럼 "계산된 항목"으로 세울지는 정하지 않았습니다.
- **원문의 표기 흔들림은 받아들이고 변환 메모에 남깁니다.** 따옴표·괄호 짝이 안 맞는 식, 사전과 다른 요소 이름(가장 가까운 이름으로 연결), 시트 이름과 Decision ID가 다른 표(`TB.DT.14` 시트의 ID는 `TB.D11.DT`)가 있습니다.
- **사전과 어긋나는 값이 있습니다.** `Risk of MDR-TB`는 사전에 Boolean인데 표에서는 High/Low와 비교하고, `TB diagnostic tool`은 선택지가 정의되지 않았습니다. 이런 값은 글자 그대로 저장했습니다. 사전 안에서 ID가 겹치는 곳도 하나 있습니다(`TB.E3.4.DE.3`이 선택지 하나와 날짜 항목 하나에 함께 쓰임). 그래프에는 선택지 쪽만 들어 있습니다.

확인한 것:

- 규칙마다 그 조건을 만족하는 상황을 만들어 평가하면 704개 중 701개가 그 규칙을 냅니다. 나머지 3개는 `TB.E4.7.DT`의 뒤쪽 행으로, 앞선 행을 판단할 값이 없어 "정보 부족"이 되는 정상 동작입니다.
- 표끼리 항목으로 이어집니다. 한 표가 값을 지정한 항목을 다른 표가 조건으로 씁니다: `TB screening result`(B7 → E4.7), `Method of diagnosis`(C12·C16.1 → C24), `TB treatment regimen type`(C16.1·C16.4 → D9·D10). 조건에 쓰이는 항목 61개 중 27개는 둘 이상의 표에서 쓰이고, `Age`는 10개 표에서 쓰입니다.
- 사람이 고르는 항목도 같은 방식으로 이어집니다: `TB screening algorithm`(B4 → B7), `TPT regimen`(E6 → E8), `TB treatment regimen`(D9·D10 → D11). 위 '제안과 선택'.
- 표끼리 행위로도 이어집니다. `TRIGGER` 173개가 표 7장을 부릅니다(위 '표를 부르는 행위'). 예방치료 쪽은 `TB.E3.1.DT` → `TB.E4.7.DT` → `TB.E6.DT` → `TB.E8.DT`를 `TRIGGER`만으로 따라갈 수 있습니다.

새로 드러난 문제:

- **행위의 대부분이 아직 문구로만 있습니다.** 값 지정이 아닌 행위 1,129개 중 유형을 붙인 것은 349개입니다(제안 147, 선택 147, 사람이 나눈 것 55. 그중 권고 8개는 2개만 대상이 있고 6개는 유형만 있음). 문구는 77가지뿐이고 그중 36가지를 나눴으므로, 남은 41가지(780개)를 나누면 전체가 채워집니다. 한 문구를 나누면 그 문구를 쓰는 RuleAction이 모두 함께 채워집니다 (아래 '남은 행위 문구'). 지금 범위에서는 남은 문구를 나누지 않습니다 (위 '쓰임과 구조화 범위').
- **처방 용량이 글로만 있습니다.** 용량 표 두 개(`TB.D11.DT`, `TB.E8.DT`, 규칙 345개)의 행위는 모두 "Prescribe medication"이고, 약과 용량은 Guidance 문장에 있습니다. 약·용량·횟수를 구조로 담는 방법이 필요합니다.
- **"제안하고 고르게 하는" 행위가 표 사이를 잇지 못했습니다.** `TB.D9.DT`·`TB.D10.DT`·`TB.E6.DT`는 "Propose regimens: …" 문구로 레지멘을 제안하고 사용자가 고르는데, 값 지정이 아니어서 용량 표의 조건(`TB treatment regimen`, `TPT regimen`)과 그래프에서 이어지지 않았습니다. `TB.B4.DT`의 선별 알고리즘 제안과 `TB.B7.DT`의 조건(`TB screening algorithm`)도 같았습니다. 제안과 선택을 예약된 행위 유형으로 나눠 이었습니다(위 '제안과 선택').
- **"둘 중 하나" 행위가 있습니다.** `["Perform follow-on testing" OR "Refer for follow-on testing"]` 같은 문구가 28개 규칙에 있습니다. 지금은 RuleAction 하나에 문구째 들어 있으며, `:RuleActionGroup`이 필요한 첫 실제 사례입니다.
- **WHO의 SNOMED 매핑은 전체에서도 거칩니다.** 값 205개 중 197개가 코드 112개에 연결됩니다.
- **"하지 말라"가 구조에 없습니다.** Action 칸의 행위 1,269개에는 부정형이 없고, 금지와 비권고는 Guidance 글에만 있습니다. "do not", "should not", "not recommended", "contraindicated" 같은 문구가 있는 규칙이 94개입니다(문구 검색이라 배경 설명도 섞여 있음). 예를 들어 `TB.C7.DT.12`의 행위는 "Create clinical note" 하나인데, Guidance에는 하라는 일 둘과 "DO NOT perform an LF-LAM assay"가 함께 있습니다. 한 행에 방향이 섞여 있어 Rule의 `modality` 하나로는 담을 수 없습니다. 판정 값으로 적힌 경우(`Eligible for TPT = FALSE`, 19개)는 구조에 있습니다. 대상의 제외는 한 문구("… (except FLQ)", RuleAction 2개)에 있고 행위의 구체화(`:RuleRefinement`)로 담았습니다(위 '행위의 구체화: RuleRefinement').
- **modality는 704개 모두 "미지정"입니다.** 어느 규칙이 적용되는지는 조건만으로 정해지므로 평가에는 지장이 없습니다. 강도를 확인할 참고 문헌 표기는 30가지입니다.

**남은 행위 문구 (41가지, RuleAction 780개)**

지금 범위에서는 나누지 않고 원문 문구로 둡니다 (위 '쓰임과 구조화 범위'). 택일 묶음만 표 사이의 흐름을 볼 때 다시 정합니다. 아래는 범위를 넓힐 때 쓸 기록입니다.

| 묶음 | 문구 | RuleAction | 남은 결정 |
|---|---|---|---|
| 처방: "Prescribe medication" | 1 | 345 | 유형과 대상은 문구에서 바로 나옴 (대상 medication은 사전에 없음). 약과 용량은 Guidance 글에 있어 따로 풀어야 함 |
| 용량 결정: "Determine dosage" | 1 | 143 | 대상(dosage)이 사전에 없어 `:Object`로 세워야 함. 143개 모두 `TRIGGER`로 용량 표와 이어져 있음 |
| 그 밖의 행위 (동사 + 대상) | 31 | 244 | 문구마다 유형과 대상을 나눔 |
| 택일 묶음 | 2 | 28 | `:RuleActionGroup` |
| 조언·고려: "Advice the client to …", "Consider …" | 3 | 14 | 행위 안의 행위. 권고받는 행위처럼 RuleAction을 `OBJECT`로 가리킬지 정해야 함 |
| `Create`로 시작하는 나머지 | 3 | 6 | "Create a clinical note"는 이미 나눈 문구와 관사만 다름. "Create task '…'"는 따옴표 안의 과제 내용을 둘 곳이 필요 |

- 문구 두 가지가 780개 중 488개입니다.
- "그 밖의 행위" 31가지에는 동사 뒤의 말이 사전의 항목 이름과 같은 문구가 없습니다. 대상은 추가 검사, 결핵 치료, 검체처럼 사전에 없는 것이 대부분이라 새 Class가 필요하고, 사전의 항목과 같은 뜻인지 사람이 봐야 하는 것도 있습니다(예: "treatment regimen"). 표기만 다른 문구("Initiate a DR-TB regimen"과 "Initiate an DR-TB regimen"), 수식어가 붙은 문구("as appropriate", "based on DST results"), 대상이 둘인 문구("… diagnostic evaluation and clinical evaluation")가 섞여 있습니다.

### 환자를 끝까지 흘려 본 결과

표 하나씩이 아니라 경로로 쓸 수 있는지 보려고, 가상의 환자 세 명을 예방치료 경로의 표 6개에 차례로 넣었습니다: 선별 알고리즘(`TB.B4.DT`) → 선별 결과(`TB.B7.DT`) → 감염 검사 필요(`TB.E3.1.DT`) → 적격(`TB.E4.7.DT`) → 레지멘(`TB.E6.DT`) → 용량(`TB.E8.DT`). 임시 스크립트로 한 번 확인한 것이며 저장소에는 넣지 않았습니다.

| 환자 (가상) | 결과 |
|---|---|
| 3세 가족 접촉자, 지표환자 DS-TB | 용량 규칙까지 도달 |
| 성인 접촉자, 지표환자 MDR-TB | 용량 규칙까지 도달 |
| HIV 감염 성인, 접촉자 아님 | 레지멘 표에서 "정보 부족"으로 멈춤 |

끝까지 간 두 명도 그래프만으로 간 것은 아닙니다.

- **표의 순서가 그래프에 없습니다.** 다음에 어느 표를 볼지는 "Assess for TPT", "Determine dosage" 같은 행위 문구에만 있어서, 순서를 손으로 줬습니다. 표 ID가 업무 과정(글자)과 활동 번호로 이루어져 있어(원본 README) 같은 과정 안의 순서는 번호로 짐작할 수 있지만, 과정 사이의 갈림(선별 음성이면 예방치료, 양성이면 진단)은 문구에만 있습니다. 이 확인 뒤에 다음 표를 부르는 행위를 `TRIGGER`로 이었습니다. 이 경로에서는 `TB.E3.1.DT`부터 `TB.E8.DT`까지가 `TRIGGER`로 이어집니다. `TB.B4.DT` → `TB.B7.DT`는 고른 값(`TB screening algorithm`)으로 이어지고, `TB.B7.DT` → `TB.E3.1.DT`는 아직 이어지지 않습니다.
- **사람이 고르는 값이 문구에만 있었습니다.** 선별 알고리즘과 레지멘은 "Propose …" 문구가 후보를 내놓고 사람이 고릅니다. 이 확인 뒤에 제안과 선택을 나눴고, 후보 이름이 사전과 다른 곳은 위 '제안과 선택'에 적었습니다.
- **그래프가 넘겨준 값은 하나입니다.** `TB screening result`(B7 → E4.7)입니다. `Eligible for TPT`는 정해지지만 어느 표도 조건으로 쓰지 않습니다. 레지멘 표는 "적격인 환자"를 설명 글로만 전제합니다.
- **"모름"과 "해당 없음"을 구분하지 못합니다.** 레지멘 표의 규칙 10개가 모두 지표환자의 내성 유형을 조건으로 갖는데, 접촉자가 아닌 환자에게는 지표환자가 없습니다. 지금 평가는 이를 값이 없는 것으로 보아 "정보 부족"을 냅니다. 원문 표가 이 경우를 어떻게 다루는지는 확인하지 못했습니다. 이 구분은 DB에 두지 않기로 했습니다(2026-12-20). 평가기는 아는 사실과 어긋나지 않는 규칙을 후보 규칙으로, 지표환자의 내성 유형을 필요한 정보로 돌려주고, 해당하지 않는다는 판단은 Agent와 의료진이 합니다 (위 '평가: 값이 없으면 "정보 부족"').
- **용량은 Guidance 문장으로 나옵니다.** 사람에게 보여 줄 수는 있지만, 계산하거나 처방과 대조할 수는 없습니다.

다음 표를 부르는 행위는 `TRIGGER`로 이었고, 제안하고 고르게 하는 행위는 `Propose`와 `Select`로, 의료진에게 권고하는 행위는 `Recommend`로 나누고 권고받는 행위는 그 대상으로 세웠으며(권고받는 일이 하나인 문구), 그 행위의 제외는 행위의 구체화(`:RuleRefinement`)로 담았습니다. 남은 행위 문구 41가지(처방과 용량 결정, 그 밖의 행위, 조언·고려 문구 등)와 권고받는 일이 둘인 문구는 지금 범위에서는 나누지 않습니다 (위 '쓰임과 구조화 범위', '남은 행위 문구'). 택일 묶음은 고른 선택지에 따라 다음 표가 불리는 것이 13개 있어(위 '표를 부르는 행위'), 표 사이의 흐름을 볼 때 다시 정합니다. 다음 작업은 입력 쪽입니다. 같은 세 환자가 표 순서를 손으로 주지 않아도 끝까지 가는지는 그대로 확인 기준으로 둡니다.
