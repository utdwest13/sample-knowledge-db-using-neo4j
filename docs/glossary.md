# 용어집

Knowledge DB 설계 문서에 나오는 용어의 정의입니다. 새 용어가 생기면 여기에 함께 추가합니다.

- 공통 코어: [knowledge-schema.md](knowledge-schema.md)
- 분야 프로파일: [profiles/law.md](profiles/law.md), [profiles/clinical.md](profiles/clinical.md)
- (미결정)이 붙은 용어는 아직 확정되지 않은 안입니다.

## ① 기본 구분

| 용어 | 정의 | 예 |
|---|---|---|
| Class (클래스, 개념) | 개념, 종류 | 개인정보처리자, 가명정보 |
| Instance (인스턴스, 개체) | Class에 속하는 실제 하나 | ○○대학교병원 |
| TBox (Terminological Box) | **용어 상자.** 개념과 일반 규칙. 언제나 참인 일반 지식 | "병원은 개인정보처리자의 일종이다" |
| ABox (Assertional Box) | **사실 상자.** 특정 대상, 특정 시점의 사실 | "○○병원이 어제 가명정보를 A연구소에 제공했다" |
| Knowledge DB가 담는 것 | TBox만 담음. ABox(실제 상황)는 질문할 때 입력으로 들어옴 | |
| 세 층 | DB 안 지식의 세 종류. **분류층**(개념: Class, IS_A, Term), **규범층**(규칙: Rule, RuleCondition), **근거층**(출처: Source) | |
| 역량 질문 | 이 DB가 답해야 할 질문 목록. 설계와 테스트의 기준 | "병원이 가명정보를 외부에 제공해도 되나?" |
| 고정 참조 개체 | 규칙이 직접 가리키고 거의 바뀌지 않는 개체. DB에 둘 수 있음 | 특정 법 조문, 개인정보보호위원회, 특정 가이드라인 판본 |
| 상황 데이터 | 특정 대상·시점의 사실(ABox). DB 밖(EHR, FHIR 서버)에 두고 코드로 연결 | 환자의 검사 수치, 어제의 제공 사건 |
| 관계 뼈대 + 문서 | 그래프에는 관계와 걸러낼 값·출처만, 설명은 출처 문서의 글로 두는 패턴 | 상호작용 관계 + severity, 기전은 원문 |
| 구조화 세 수준 | ① 문서만 ② 문서 + 개체 연결 ③ 관계 뼈대 + 문서. 상하관계 추론은 ②부터, 값으로 거르기는 ③에서 가능 | |
| 개체 연결 | 문서(절)에서 개념을 찾아 Class에 거는 일. 상하관계 추론에 필요한 최소 구조 | 가이드라인 4.2절 → NSAID |
| 공통 코어 | 분야와 상관없이 같은 구조와 원칙 | 노드, 관계, Rule 구조, 검증 |
| 분야 프로파일 | 분야마다 정하는 값 | modality 값 목록, 출처 구조, 역할 어휘 |

## ② 노드

| 용어 | 정의 | 예 |
|---|---|---|
| 범주 레이블 | Class의 큰 종류. 계층이 아니며 공통 5개로 고정. 분야 프로파일이 더할 수 있음(임상: `:Observable`, `:Finding`, 임시) | `:Agent`(주체), `:Action`(행위), `:Purpose`(목적), `:Object`(정보·대상), `:State`(사건·상태, 미결정) |
| Term | 개념을 부르는 **표현**. 이름은 Class가 아니라 Term에만 있음 | "개인정보처리자", "처리자" |
| Term 유형 | preferred(대표 이름) / synonym(동의어) / abbreviation(약어) / hidden(오타·옛 명칭, 검색용) | |
| display | 개념 노드의 표시용 이름. **원문 언어의 대표 Term**에서 자동 복사하며 원문 표기 그대로임. 번역한 이름은 Term으로 붙임. 직접 수정하지 않음 | 원문이 영어면 `Risk group`, 한국어 이름 "위험군"은 Term |
| definition | 어떤 문서에도 정의가 없는 개념에만 쓰는 짧은 설명 | |
| Rule | 규칙 문장 하나를 노드로 만든 것 | R-0043 제3자 제공 금지 |
| modality | 규칙의 강도. 값 목록은 분야 프로파일이 정함 | 법령: 의무, 금지, 허용 … / 임상: 강한 권고, 조건부 권고, 금기, 미지정 … |
| predicate_text | 원문의 술어 그대로 | "처리할 수 있다" |
| RuleAction | 규칙의 **행위 하나.** 원문 문구(`display`)를 가지고, 행위 유형(`ACTION_TYPE`)과 대상(`OBJECT`) Class를 가리킴. 행위가 하나뿐이어도 거침. 규칙에 속하므로 규칙을 지우면 함께 사라짐 (**행위 항목**). 사전에 있는 Action 개념(**행위 유형**)과 구분. 대상이 행위이면 그 행위도 RuleAction으로 세워 `OBJECT`로 가리키며, 그것은 규칙에 직접 붙지 않음 | '가명정보를 처리' → 처리 + 가명정보 |
| DecisionTable (임상) | 결정표 한 장. 행 하나가 Rule 하나이고 `PART_OF`로 연결. 적용 방식(`hit_policy`)과 그 표가 쓰이는 활동(`trigger`, 원문 그대로)을 가짐 | TB.E4.7.DT |
| Process (임상) | 업무 과정 하나 (WHO DAK의 Workflow). 활동이 `PART_OF`로 속함 | TB.E (TPT) |
| `:Activity` (임상) | Class의 임상 범주. 업무 과정 흐름도의 **요소 하나.** `kind`로 나눔: 활동 / 판단 활동(결정표를 쓰는 활동) / 하위 과정(한 단계를 순서대로 펼친 것) / 묶음(여러 활동을 순서 없이 묶은 상자) / 분기(의료진이 정하는 갈림) / 병렬 분기 / 시작 / 종료 | TB.E4.7 Determine TPT eligibility |
| Schedule / ScheduleItem (임상) | 일정표 한 장과 그 안의 **일정 하나.** 어떤 검사를 언제까지 하는지를 적음. 날짜 계산식은 원문 그대로 속성에 두고, 보는 항목은 `ATTRIBUTE`, 대상 레지멘은 `VALUE`로 가리킴 | TB.D14.S.01 Monthly sputum smear test |
| `:Observable` / `:Finding` (임상, 임시) | Class의 임상 범주. **확인하는 항목**과 **값**. 어느 쪽인지는 `ATTRIBUTE` / `VALUE` 관계가 정함 | Risk group / Contacts |
| RuleCondition | 규칙이 **언제 적용되는지.** attribute(무엇이) / operator(어떤 비교로) / value(어떤 값) | {보유 기간, <=, P1Y} |
| RuleRefinement (임상, 보류) | 지금 그래프에 없음 (2026-12-25 보류). 행위를 **더 구체적으로 만드는 말.** 좁히는 말(제외)과 정보를 더하는 말을 함께 담음. attribute(행위의 어느 자리인지. 지금은 '대상') / operator(`IS_A`, `NOT_IS_A`) / 값(`VALUE`로 Class 하나). RuleAction 하나에 속함. 상황 값과 비교하지 않으므로 조건(RuleCondition)과 구분 | {대상, NOT_IS_A, Fluoroquinolones} |
| Source | 근거 문서와 그 안의 위치 | 법 > 조 > 항 > 호 |
| text_status | 출처 원문의 상태. 확인됨 / 미확인 / 미수집 | |
| status | 검토 상태. 초안 / 검토됨 | |
| 사건 패턴 (미결정) | modality 없이 주체·행위·대상 구조만 가진 상황 노드. Rule = 사건 패턴 + modality | 정보주체가 동의를 철회함 |

## ③ 관계

| 용어 | 정의 |
|---|---|
| IS_A | A는 B의 일종 (분류). 하위 개념이 상위 개념에 걸린 규칙을 물려받음 |
| PART_OF | A는 B의 일부 |
| SUBJECT | **수범자.** 규칙의 의무·금지·허용을 받는 자이자, 규제되는 행위를 하는 자 |
| ACTION | 규제되는 행위. 수범자가 직접 하는 행위로 잡음. Rule → RuleAction(행위 항목) 연결 |
| ACTION_TYPE | RuleAction → Class:Action 연결. 그 행위 항목이 **어떤 유형의 행위인지** |
| OBJECT | 행위가 직접 다루는 것. 정보, 업무, 사람 모두 가능. RuleAction에 붙음. 다루는 것이 행위이면 Class가 아니라 그 행위를 담은 RuleAction을 가리킴 (예: 권고받는 행위). 임상 프로파일에서는 문구나 후보로 정하지 못해 추정으로 이은 대상에 근거를 `basis`(`같은 표`)로 남김 |
| PARTY {role} (미결정) | 대상 외에 행위에 관여하는 다른 당사자 (수령자, 수탁자 등) |
| PURPOSE | 행위의 목적 |
| CONDITION | Rule → RuleCondition 연결 |
| ATTRIBUTE (임상) | RuleCondition → Class. 조건이 **무엇을 보는지** |
| HAS_OPTION (임상) | 항목 Class → 값 Class. 그 항목이 가질 수 있는 선택지 |
| TRIGGER (임상) | Activity → DecisionTable 또는 Schedule. **이 활동에서 이 표를 씀.** 표의 Trigger 칸을 그대로 옮긴 것. 표마다 하나 |
| NEXT {when, link, unconfirmed} (임상) | Activity → Activity. 업무 과정의 **순서.** `when`은 분기에서 나갈 때의 답, `link`는 다른 과정으로 넘어가는 순서, `unconfirmed`는 원본만으로 도착지가 정해지지 않은 순서 |
| PRODUCES (임상) | Activity → 항목 Class. 그 활동에서 **생기는 항목** |
| REFINEMENT (임상, 보류) | 지금 그래프에 없음. RuleAction → RuleRefinement. 그 행위를 **더 구체적으로 만드는 말.** 규칙에 직접 붙은 행위에도, 다른 행위의 대상인 행위에도 붙음 |
| VALUE | 조건의 비교 값이 개념일 때 그 Class를 가리킴. 임상 프로파일에서는 RuleAction과 RuleRefinement에도 붙음: 값 지정이 정한 값, 제안이 내놓은 후보, 구체화가 가리키는 Class. 뜻은 조건과 구체화에서는 연산자가, 행위에서는 행위 유형이 정함 |
| EXCEPTION_TO | A 규칙이 적용되면 B 규칙은 적용되지 않음 |
| DERIVED_FROM | 규칙의 근거 출처 |
| DEFINED_IN | 개념의 정의가 있는 출처 |
| REFERS_TO | 출처 간 참조 ("제○조에 따라") |
| DESCRIBES | Term → Class (이 표현은 저 개념을 가리킴) |
| SAME_AS | 외부 개념과 같음 (SNOMED CT 등) |
| ENSURES (미결정) | 감독·조치 규칙이 지켜지게 하려는 다른 규칙을 가리킴 |
| 사실 관계 (미결정) | 규칙이 아닌 Class 간 일반 관계(예: `INTERACTS_WITH`). "일반적으로 그렇다"는 뜻이며 빈도·근거 수준을 속성으로 가질 수 있음 |
| HAS_ACTION / HAS_OBJECT (미결정) | 개념을 **구성하는** 행위·대상 (정의 관계). RuleAction의 ACTION_TYPE / OBJECT와 구분 |

## ④ 설계 개념

| 용어 | 정의 |
|---|---|
| 의미 역할 | 문법(주어·목적어)이 아니라 의미로 정한 역할. 수동태도 능동으로 바꿔 판단 |
| 사전 조합 / 사후 조합 | 개념을 한 덩어리로 둘지(통계작성) / 부분으로 조립할지(작성 + 통계) |
| 정의 관계 | 개념을 구성하는 부분을 나타내는 관계 (HAS_ACTION 등) |
| open_list | "그 밖에 이와 유사한"처럼 나열이 열려 있음을 표시 |
| subject_inferred | 원문에 없는 수범자를 문맥으로 채웠음을 표시 |
| 사건 / 상태 | 사건은 시점(유출, 동의), 상태는 기간(위탁 관계 유지 중) |
| 기본값 추론 | 상위 개념의 규칙·사실을 하위 개념이 물려받되, 하위 개념에 따로 기록된 것이 있으면 그것을 우선하는 추론. 상속은 이 방식으로 다룸 |
| 평가기 | RuleCondition을 상황 값과 비교하는 코드 |
| 근거 확실성 (임상) | 권고를 뒷받침하는 근거가 얼마나 확실한지. Rule의 `evidence_certainty`. modality(강도)와 따로 둠 |
| 출력 유형 (임상) | 규칙이 적용될 때 **시스템이 하는 일**의 종류. Rule의 `output_type`. modality가 아님 |
| 3값 평가 | 조건을 참 / 거짓 / 모름으로 평가하는 것. 값이 없으면 모름이고 규칙은 "정보 부족" |
| 확정된 규칙 / 후보 규칙 / 필요한 정보 (임상) | 평가기가 아는 사실만으로 돌려주는 세 가지. **확정된 규칙**은 조건이 모두 맞은 규칙. **후보 규칙**은 아는 사실과 어긋나는 조건은 없지만 값이 없어 판정하지 못한 조건(기다리는 조건)이 있는 규칙, 곧 3값 평가에서 "정보 부족"인 규칙. **필요한 정보**는 후보 규칙이 기다리는 항목. 조건이 필수인지 선택인지는 가리지 않음. 값이 없어서 맞은 조건(`is NULL`)이 있는 규칙에는 그 조건을 표시함. 제안(Propose)이 내놓는 값의 "후보"와는 다른 말 |
| 적용 방식 (hit policy) | 결정표에서 여러 행이 맞을 때의 처리. "처음 맞는 행"(First)이면 행 순서가 뜻을 가짐. "맞는 행 모두, 행 순서대로"(Rule order)도 있음 |
| Trigger (임상) | 결정표 머리말의 칸. 그 표가 **쓰이는 활동**(업무 과정의 단계)의 ID와 이름. 그 활동에서 표로 `TRIGGER`를 이음 |
| 값 지정 | 규칙이 항목의 값을 정하는 행위. `ACTION_TYPE`이 `Set`인 RuleAction |
| 제안 (임상) | 규칙이 항목의 값으로 고를 **후보**를 내놓는 행위. `ACTION_TYPE`이 `Propose`인 RuleAction. 고를 항목은 `OBJECT`로, 후보는 `VALUE`(여럿)로 가리킴 |
| 선택 (임상) | 내놓은 후보 중에서 **사람이 고르는** 행위. 규칙에 직접 붙고 `ACTION_TYPE`이 `Select`인 RuleAction. 대상은 같은 규칙의 제안과 같은 항목. 고른 값은 규칙에 없고 상황으로 들어옴 |
| 권고 행위 (임상, 보류) | 지금 그래프에 없고, 권고 문구는 원문 그대로 들어 있음 (2026-12-25 보류). 시스템이 의료진에게 **권고하는** 행위. `ACTION_TYPE`이 `Recommend`인 RuleAction. 대상은 **권고받는 행위**이며 RuleAction으로 세워 `OBJECT`로 가리킴. 권고받는 일이 둘인 문구는 아직 대상 없이 원문 문구에 남음. 가이드라인의 "권고한다"는 행위가 아니라 강도(modality)이므로 구분 |
| 구체화 (임상, 보류) | 지금 그래프에 없음. 행위 문구에서 행위를 좁히거나 정보를 더하는 말을 `:RuleRefinement`로 담는 것. 조건과 가르는 물음: 그 말을 뺐을 때 "무엇을 하는가"가 넓어지면 구체화, "언제 하는가"가 넓어지면 조건. 평가기는 판정하지 않고 행위와 함께 돌려줌 |
| 예약된 행위 유형 (임상) | 평가기가 뜻을 아는 행위 유형. `Set`, `Propose`, `Select`. `Recommend`, `Create` 같은 그 밖의 유형은 예약되지 않음. 규칙에 직접 붙은 RuleAction에만 적용하며, 다른 행위의 대상인 RuleAction은 유형이 같아도 평가기가 읽지 않음 |
| 임시 선택지 (임상) | 원문에는 나오지만 데이터 사전의 선택지 목록에 없는 값. `not_in_dictionary: true`로 표시해 그 항목 아래에 둠. 사전의 어느 선택지와 같은지 사람이 짝지으면 없어짐 |
| 파생 항목 | 입력받지 않고 규칙이나 계산으로 값이 정해지는 항목 (`derived`). 점수 등 |
| 역할 어휘 (미결정) | PARTY의 role과 RuleCondition의 attribute에 쓸 이름 목록. 계층을 가짐 |
| 검증 네 층 | 구조 검증, 원문 대조, 의미 검토, 기능 검증 |

## ⑤ 온톨로지·표준 용어

| 용어 | 정의 |
|---|---|
| 온톨로지 | 개념·관계·제약을 형식적으로 정의한 것 |
| 기술 논리 (description logic) | OWL의 바탕이 되는 논리. TBox/ABox 구분이 여기서 나옴 |
| OWL | 웹 온톨로지 표준 언어. 분류와 모순 검사에 강함 |
| Property | OWL에서 관계를 부르는 말 (Object / Datatype / Annotation Property) |
| Domain / Range | 관계의 출발 / 도착 노드 종류 |
| restriction | OWL에서 Class 간 관계를 쓰는 방식. 예: `손가락 subClassOf (partOf some 손)` |
| 열린 세계 가정 | 정보가 없으면 "모름"으로 보는 OWL의 방식. 그래서 "기록 없음 = 위반" 판단이 어려움 |
| 단조 논리 | 새 사실이 기존 결론을 뒤집지 못함. 그래서 예외 표현이 어려움 |
| SKOS | 용어(대표 이름, 동의어) 표준. Term 설계의 기준 |
| ODRL | 정책 표현 표준. Rule과 RuleCondition 설계의 기준 |
| LegalRuleML | 법령 규칙, 예외, 충돌 표현 표준 |
| SHACL | 그래프 구조 검증 표준. 우리 검증 쿼리에 해당 |
| n항 관계 (reification) | 둘보다 많은 것을 잇는 관계를 노드로 만드는 패턴. Rule이 노드인 이유 |
| CQL | HL7 임상 로직 언어. 임상 프로파일의 평가기 후보 (지금은 쓰지 않음) |
