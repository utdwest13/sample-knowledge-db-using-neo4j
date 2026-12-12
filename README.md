# Neo4j 개인 Knowledge DB

내 지식·개념을 YAML로 작성하고, Neo4j 그래프로 적재해 탐색하는 프로젝트입니다.

```
knowledge/*.yaml  ──(scripts/load_knowledge.py)──▶  Neo4j (Docker)  ──▶  Browser에서 탐색
```

## 1. 시작하기

```bash
cp .env.example .env                 # 비밀번호 변경하려면 .env 수정 (최초 기동 전에!)
docker compose up -d                 # Neo4j 5.26 + APOC 실행

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/load_knowledge.py
```

- Neo4j Browser: http://localhost:7474 (`.env`의 `NEO4J_USER` / `NEO4J_PASSWORD`)
- 데이터는 `./neo4j/data`에 저장되어 컨테이너를 지워도 유지됩니다.
- `docker-compose.yml`의 `NEO4J_AUTH`는 DB 최초 생성 시에만 적용됩니다. 사용자 이름은 반드시 `neo4j`여야 합니다. (이미지 제약)
- 비밀번호(8자 이상) 변경은 재시작 없이 DB에서 직접 하고, `.env`도 같은 값으로 맞춥니다.

```bash
docker exec knowledge-neo4j cypher-shell -u neo4j -p 기존비밀번호 -d system \
  "ALTER CURRENT USER SET PASSWORD FROM '기존비밀번호' TO '새비밀번호'"
```

## 2. 지식 추가하기

`knowledge/` 폴더에 YAML 파일을 추가/수정한 뒤 로더를 다시 실행하면 됩니다. (여러 번 실행해도 중복 생성되지 않음)

```yaml
domain: Machine Learning          # 파일 내 개념의 기본 도메인

concepts:
  - id: transformer               # 전체에서 고유한 식별자 (영문 kebab-case 권장)
    name: Transformer
    description: Self-attention 기반의 시퀀스 모델 아키텍처.
    tags: [deep-learning, nlp]
    notes: 자유 메모
    sources:
      - { title: Attention Is All You Need, url: "https://arxiv.org/abs/1706.03762" }
    relations:
      - { type: USES, to: attention, note: "선택적 설명" }
```

| 관계 타입 | 의미 |
|---|---|
| `IS_A` | ~의 한 종류다 |
| `PART_OF` | ~의 구성 요소다 |
| `REQUIRES` | ~을 먼저 알아야 한다 (선행 지식) |
| `USES` | ~을 사용/활용한다 |
| `EXAMPLE_OF` | ~의 사례다 |
| `CONTRASTS_WITH` | ~와 대비된다 |
| `RELATED_TO` | 일반적인 연관 |

관계 타입을 추가하려면 `scripts/load_knowledge.py`의 `RELATION_TYPES`에 넣으세요.

```bash
.venv/bin/python scripts/load_knowledge.py --check   # DB 없이 YAML 검증 (오타, 없는 개념 참조 등)
.venv/bin/python scripts/load_knowledge.py --prune   # YAML에서 삭제한 개념을 DB에서도 삭제
```

## 3. 그래프 모델

```
(:Concept {id, name, description, notes, created_at, updated_at})
   -[:IS_A|PART_OF|REQUIRES|USES|EXAMPLE_OF|CONTRASTS_WITH|RELATED_TO {note}]->(:Concept)
   -[:TAGGED]->(:Tag {name})
   -[:IN_DOMAIN]->(:Domain {name})
   -[:FROM_SOURCE]->(:Source {title, url})
```

## 4. 탐색하기

`cypher/queries.cypher`에 예제 질의가 있습니다. 몇 가지 예:

```cypher
// 전체 그래프
MATCH (c:Concept)-[r]->(o:Concept) RETURN c, r, o;

// 'cypher'를 이해하기 위한 선행 지식 경로
MATCH p = (:Concept {id: 'cypher'})-[:REQUIRES*]->(:Concept) RETURN p;

// 키워드 검색
CALL db.index.fulltext.queryNodes('concept_text', '그래프') YIELD node, score RETURN node.name, score;
```

## 관리

```bash
docker compose stop        # 중지
docker compose down        # 컨테이너 삭제 (데이터는 ./neo4j/data에 유지)
docker compose logs -f     # 로그
```

---


# SNOMED CT 매핑 프로토타입

관계 정보가 없는 입력 용어(예: "요관 결석")를 의미가 가장 정확히 일치하는 SNOMED CT 개념에 매핑합니다.

> ⚠️ `snomed/sample_concepts.yaml`은 **실제 SNOMED CT가 아닌** 구조 검증용 예시입니다(개념 43개, 가짜 ID).
> 평가 문항(`snomed/eval.yaml`, 22건)과 예시 한국어 용어도 직접 작성한 것이라, 아래 수치는 실제 성능이 아니라 **방향 확인용**입니다.

## 동작 흐름

```
입력 "요관 결석"
  │
  ① 후보 검색 (SapBERT + Neo4j 벡터 인덱스)
  │    용어(Description) 하나당 벡터 하나 → 개념별 최고 점수로 후보 top-k
  │
  ② 후보 정의 조회 (Neo4j 그래프)
  │    이름·동의어·한국어 용어 + 정의 관계(Finding site, Morphology, Due to ...)
  │    --context hierarchy: 각 후보의 상위 개념(--up 홉), 하위 개념(--down 홉, 입력과 비슷한 순 최대 10개)
  │
  ③ LLM 판단 (--llm, 선택)
  │    후보 전체의 정의를 비교해 가장 정확히 일치하는 개념 선택
  │    선택 가능한 ID는 후보(+ 상위·하위 개념)로 제한 (JSON 스키마 enum) → 없는 코드를 만들 수 없음
  │
  ▼
추천 개념 SCTID + 매칭된 description ID + 일치 유형(exact/broader/narrower/related) + 이유
```

## 그래프 모델 (RF2 구조를 따름)

```
(:Description {id, term, lang, type: FSN|SYNONYM, acceptability, embedding_sapbert, embedding_bge})
   -[:DESCRIBES]->(:SnomedConcept {id, fsn, name, semantic_tag, synonyms, ko, depth})
(:SnomedConcept)-[:IS_A|FINDING_SITE|ASSOCIATED_MORPHOLOGY|DUE_TO|LATERALITY]->(:SnomedConcept)
```

- 개념뿐 아니라 **용어(description)마다 고유 ID**를 둡니다. 결과에 "어느 용어로 매칭됐는지"가 남습니다.
- 임베딩 모델별로 벡터 속성과 벡터 인덱스를 따로 두어(`description_embedding_sapbert`, `description_embedding_bge`) 다시 적재하지 않고 비교할 수 있습니다.

## 실행

```bash
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/snomed_load.py                       # 예시 데이터 + 임베딩 + 벡터 인덱스 적재

.venv/bin/python scripts/snomed_match.py "요관 결석"            # 벡터 검색만
.venv/bin/python scripts/snomed_match.py "요관 결석" --context hierarchy --llm ollama:exaone3.5:7.8b
.venv/bin/python scripts/snomed_match.py --eval snomed/eval.yaml --lang en -k 3 \
    --context hierarchy --up 2 --down 2 --llm ollama:qwen3:14b --llm ollama:exaone3.5:7.8b
```

| 옵션 | 설명 |
|---|---|
| `-k` | 벡터 검색 후보 수 (기본 10) |
| `--lang en` / `en,ko` | 검색에 쓸 용어 언어 (기본 `en,ko`). `en`은 한국어 용어가 없는 상황을 흉내 냄 |
| `--embedder sapbert` / `bge` | 후보 검색 임베딩 모델 (기본 `sapbert`) |
| `--llm <provider>` | LLM 판단 추가, 여러 번 지정 가능. `ollama:<모델>`, `claude:<모델>` |
| `--context candidates` / `hierarchy` | LLM에 보여줄 정보. `hierarchy`는 각 후보의 상위·하위 개념 포함 (기본 `candidates`) |
| `--up`, `--down` | `hierarchy`에서 상위·하위를 몇 홉까지 볼지 (기본 2, 2) |
| `--shuffle <seed>` | LLM에 보여줄 후보 순서를 섞음 (순서 편향 확인) |
| `--refine` | 규칙 기반 관계 보정 (실험적, 기본 꺼짐. 아래 참고) |
| `--rerank` | 평가 시 bge-reranker 점수도 비교 |
| `--eval <file>` | 평가 모드. 방식별 Top-1 정확도와 MRR 출력 |

### LLM 준비

**로컬 (Ollama)** — 데이터가 PC 밖으로 나가지 않습니다. M2 Pro 32GB에서 7~14B 모델이 건당 9~18초.

```bash
brew install ollama
OLLAMA_MODELS=$PWD/models/ollama ollama serve      # 모델을 프로젝트 models/ 에 저장
ollama pull exaone3.5:7.8b                          # 4.8GB, 한국어에 강함
ollama pull qwen3:14b                               # 9.3GB
```

**Claude API** — `.env`에 `ANTHROPIC_API_KEY=...` 추가. 입력 용어와 후보 정의가 Anthropic으로 전송되므로 사내 정책을 확인하세요.
Claude Code 로그인(claude.ai 구독)으로는 스크립트에서 API를 호출할 수 없습니다.

## 모델은 용도에 맞게

| 모델 | 학습된 용도 (입력 → 출력) | 이 작업에 맞는가 |
|---|---|---|
| **SapBERT** (다국어) | 짧은 의학 개체명(≤25토큰) → [CLS] 벡터, 같은 개념의 동의어끼리 가깝게 | ✅ 개체 연결 = 매핑 |
| bge-m3 | 일반 문장 → 벡터 (검색용) | △ 의학 용어 지식 부족 |
| bge-reranker-v2-m3 | (질문, 문서) → **관련성** 점수 | ❌ '같은 개념인가'가 아니라 '관련 있는가'를 판단 (예: 신장 결석 → 신장 산통) |
| LLM | 후보 정의(관계·계층)를 읽고 추론 | ✅ 최종 판단 |

## 평가 결과 (예시 데이터, Top-1 정확도)

**후보 검색 모델** (한국어 입력 20건, 이후 22건으로 확장 전 결과):

| 후보 검색 | 영어 용어만 | 영어 + 한국어 용어 |
|---|---|---|
| bge-m3 | 35% | 75% |
| **SapBERT** | **90%** | **100%** |
| SapBERT + bge-reranker (정의) | 60% | 90% |

**판단 방식 비교** (22건, 상위 개념이 정답인 확인용 2건 포함):

| 조건 | SapBERT만 | `--refine` | qwen3:14b | exaone3.5:7.8b | Claude* |
|---|---|---|---|---|---|
| 영어+한국어, 후보 10개 | 22/22 | 21/22 | 21/22 | **22/22** | **22/22** |
| 영어만, 후보 10개 | 20/22 | 21/22 | – | – | **22/22** |
| 영어만, 후보 3개 | 20/22 | 21/22 | **22/22** | **22/22** | **22/22** |
| 영어만, 후보 3개 + 계층 1·2·3홉 | 20/22 | – | – | – | **22/22** |
| 영어만, 후보 10개 + 계층 2홉 | 20/22 | – | – | – | **22/22** |
| 영어만, 후보 1개 + 계층 1·2·3홉 | 21/22 | – | – | – | **22/22** |

\* Claude는 API가 아니라, 정답을 모르는 별도 Claude(Opus 5.5) 에이전트에게 같은 프롬프트를 주어 판단시킨 결과입니다(재현 불가, 참고용).
`–`는 실행하지 않은 조건입니다(로컬 LLM 일부 조건은 중단).

### 알게 된 것

1. **후보 검색은 SapBERT.** 의학 개체명 연결용으로 학습된 모델이라 일반 검색 모델(bge-m3)보다 크게 앞섬. 오타에도 강함(오타 입력 10개 중 9개 1위).
2. **SNOMED 쪽 한국어 용어가 정확도에 가장 큰 영향.** 영어 용어만 있으면 한국어 입력의 세부 해부 부위(요관/요로/방광)를 구분하지 못해 상위 개념을 고름.
   - "요관 결석" ↔ "Urinary tract calculus" 0.869 > "Calculus of ureter" 0.685, 그러나 ↔ "요관결석" 0.977
3. **규칙 기반 보정(`--refine`)은 한계.** 그래프로 "어떤 속성을 비교할지"는 정확히 찾지만, 비교 판단을 SapBERT 유사도에 맡기면 요관/요로를 구분하지 못해 상위 개념이 정답인 경우("요로 결석")를 틀림.
4. **LLM에게 후보의 정의·계층 전체를 주고 비교시키는 방식이 가장 좋음.** 관계가 쓸모를 발휘하는 곳은 여기.
   - 후보 1개만 줘도 **하위 개념 목록에서 정답을 찾아냄** ("요관 결석": 벡터 1위는 상위 개념, 정답은 그 하위 개념).
   - 로컬 exaone3.5:7.8b가 실행한 조건에서는 Claude와 같은 결과.
5. **한계.** 예시 데이터가 쉬워 방식 간·홉 수(1/2/3) 간 차이는 가릴 수 없음 → 실제 SNOMED CT와 실제 원내 용어로 재평가 필요.

## 다음 단계

| 단계 | 내용 |
|---|---|
| **실제 SNOMED CT 적재** | RF2 **Snapshot** 파일(Concept, Description-en, Relationship, Language refset)용 로더. 대상 계층(예: Clinical finding)부터. Neo4j 메모리 설정 확대 필요 |
| **SNOMED CT 한국 확장판** | 한국보건의료정보원(KHIS, 국가배포센터)이 배포. 한국어 선호 용어가 개념에 직접 붙어 있어 한국어 용어 문제의 상당 부분 해결. 이용 절차 확인 필요 |
| **한국어 의학 사전** | 대한의사협회 의학용어집(제6판, 약 5만 용어), KCD·EDI 한글명, 사내 용어. 오타 교정 기준으로는 매핑 없이 바로 사용, 한국어 용어로 쓰려면 SNOMED 개념에 매핑 필요 (아래) |
| **입력 확장** | LLM으로 오타 교정 + 영어 의학 용어 2~3개 생성 → 원래 입력과 함께 검색 (원래 결과는 유지되므로 교정 오류에 안전) |
| **Gemini API** | `scripts/snomed_llm.py`에 `gemini:` 공급자 추가. 같은 프롬프트·스키마·평가로 비교. 사내 사용은 Vertex AI 경유가 유리 |
| **실제 평가 데이터** | 기존 원내 코드 → SNOMED 매핑, KHIS의 KCD/EDI → SNOMED 매핑 자료 |

**사전 매핑 구조 (제안):** 자동 매핑 결과는 검토 전까지 SNOMED 용어로 넣지 않습니다.

```
(:DictTerm {ko, en, source: "KMA_6|KCD|INTERNAL"})
   -[:MAPS_TO {method: "exact|llm|manual", confidence, reviewed}]->(:SnomedConcept)
```

영어 대응어가 SNOMED 용어와 정확히 일치하면 자동 → 여러 개 일치하거나 없으면 이 매핑 파이프라인 + 사람 검토. 검토된 매핑만 한국어 `Description`(출처 표시)으로 반영하고, 그대로 평가용 정답 데이터가 됩니다.

## 참고 사항

- 모델(SapBERT, bge-m3, bge-reranker-v2-m3, Ollama 모델)은 `models/`에 저장되며 git에서 제외됩니다(약 21GB). 받은 뒤에는 `HF_HUB_OFFLINE=1`로 인터넷 없이 실행할 수 있습니다.
- `MODEL_DEVICE` 기본값은 `cpu`입니다. Apple MPS는 단건/배치 인코딩 결과가 달라 색인과 질의 벡터가 어긋납니다.
- **라이선스 자료(SNOMED CT RF2, 한국 확장판, 의학용어집)와 사내 자료는 커밋하지 마세요.** `data/` 등 git 제외 폴더에 둡니다.
