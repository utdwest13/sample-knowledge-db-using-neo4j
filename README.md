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

관계 정보가 없는 입력 용어(예: "신장 결석")를 가장 의미가 가까운 SNOMED 개념에 매핑합니다.

```
① 벡터 검색   입력 ↔ Description(용어 하나당 벡터 하나, 영·한) → 개념별 최고 점수로 후보 top-k
              기본 모델: SapBERT (UMLS 동의어로 학습한 의학 개체명 연결용 모델)
② (참고) 재순위  bge-reranker가 (입력, 후보 이름 / 정의)를 점수화 — 비교용으로만 유지
```

모델은 용도에 맞게 써야 합니다.

| 모델 | 학습된 용도 (입력 → 출력) | 이 작업에 맞는가 |
|---|---|---|
| SapBERT (다국어) | 짧은 의학 개체명(≤25토큰) → [CLS] 벡터, 동의어끼리 가깝게 | ✅ 개체 연결 = 매핑 |
| bge-m3 | 일반 문장 → 벡터 (검색용) | △ 의학 용어 지식 부족 |
| bge-reranker-v2-m3 | (질문, 문서) → **관련성** 점수 | ❌ '같은 개념인가'가 아니라 '관련 있는가'를 판단 |

예시 평가 결과 (한국어 입력 20개, Top-1):

| 후보 검색 | 영어 용어만 | 영어 + 한국어 용어 |
|---|---|---|
| bge-m3 | 35% | 75% |
| **SapBERT** | **90%** | **100%** |
| SapBERT + bge-reranker (정의) | 60% | 90% |

> 예시 데이터와 평가 문항은 직접 작성한 소규모 데이터라 실제 성능을 뜻하지 않습니다.

**관계 보정 (`--refine`, 실험적, 기본 꺼짐):** 1위 후보와 점수가 가까운 IS_A 상·하위 후보가 있으면, 둘 사이에
다른 속성 값(예: Finding site Ureter vs Urinary tract)을 SapBERT 유사도로 입력과 비교해 더 구체적/일반적인 개념으로
옮깁니다. "요관 결석 → 요로 결석(상위)" 오류는 고치지만, SapBERT가 요관/요로처럼 비슷한 용어를 구분하지 못해
"요로 결석"(상위 개념이 정답)도 하위 개념으로 잘못 옮깁니다. 영어 용어만: 91% → 95%, 영·한: 100% → 95%.

그래프 모델 (RF2 구조를 따름):

```
(:Description {id, term, lang, type: FSN|SYNONYM, acceptability})-[:DESCRIBES]->(:SnomedConcept {id, fsn, semantic_tag, depth})
(:SnomedConcept)-[:IS_A|FINDING_SITE|ASSOCIATED_MORPHOLOGY|DUE_TO]->(:SnomedConcept)
```

```bash
.venv/bin/pip install -r requirements.txt        # torch, sentence-transformers 포함
.venv/bin/python scripts/snomed_load.py          # 예시 데이터 + 임베딩 + 벡터 인덱스 적재
.venv/bin/python scripts/snomed_match.py "신장 결석"
.venv/bin/python scripts/snomed_match.py --eval snomed/eval.yaml           # 방식별 정확도 비교
.venv/bin/python scripts/snomed_match.py --eval snomed/eval.yaml --lang en # 영어 용어만 사용
.venv/bin/python scripts/snomed_match.py --eval snomed/eval.yaml --embedder bge  # bge-m3와 비교
```

- 모델(SapBERT, bge-m3, bge-reranker-v2-m3)은 첫 실행 시 Hugging Face에서 받아 `models/`에 저장하고 로컬에서 실행합니다. 데이터가 외부로 나가지 않습니다. (`models/`는 git 제외, 약 7.4GB)
- 받은 뒤에는 `HF_HUB_OFFLINE=1`로 인터넷 없이 실행할 수 있습니다.
- `MODEL_DEVICE` 기본값은 `cpu`입니다. Apple MPS는 단건/배치 인코딩 결과가 달라 색인과 질의 벡터가 어긋납니다.
- `snomed/sample_concepts.yaml`은 **실제 SNOMED CT가 아닌** 구조 검증용 예시입니다(가짜 ID). 실제 적용은 라이선스를 받은 RF2 파일로 교체합니다.
