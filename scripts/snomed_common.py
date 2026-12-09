"""SNOMED 매핑 프로토타입 공통 모듈: Neo4j 접속, 모델 로딩, 개념 정의 텍스트 생성."""

import os
import re
import warnings
from functools import lru_cache
from pathlib import Path

from neo4j import GraphDatabase

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
# 모델 파일을 사용자 공용 캐시(~/.cache/huggingface) 대신 프로젝트의 models/ 에 둔다.
os.environ.setdefault("HF_HOME", str(ROOT / "models"))
EMBED_MODEL = os.environ.get("EMBED_MODEL", "BAAI/bge-m3")
RERANK_MODEL = os.environ.get("RERANK_MODEL", "BAAI/bge-reranker-v2-m3")
VECTOR_INDEX = "snomed_description_embedding"
# Apple MPS는 단건/배치 인코딩 결과가 달라(색인과 질의 벡터 불일치) 기본값을 CPU로 둔다.
MODEL_DEVICE = os.environ.get("MODEL_DEVICE", "cpu")

# 매핑 후보가 되는 계층 (신체 구조, 형태학적 이상 등은 후보에서 제외)
CANDIDATE_TAGS = ["disorder", "finding"]

RELATION_LABELS = {
    "IS_A": "Is a",
    "FINDING_SITE": "Finding site",
    "ASSOCIATED_MORPHOLOGY": "Associated morphology",
    "DUE_TO": "Due to",
    "LATERALITY": "Laterality",
}


def load_env():
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def get_driver():
    load_env()
    return GraphDatabase.driver(
        os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", "knowledge123")),
    )


@lru_cache()
def embedder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(EMBED_MODEL, device=MODEL_DEVICE)


@lru_cache()
def reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANK_MODEL, device=MODEL_DEVICE)


def embed(texts):
    return embedder().encode(texts, normalize_embeddings=True).tolist()


def split_fsn(fsn):
    """'Calculus of kidney (disorder)' -> ('Calculus of kidney', 'disorder')"""
    m = re.match(r"^(.*)\s+\(([^()]+)\)$", fsn)
    return (m.group(1), m.group(2)) if m else (fsn, "")


def descriptions(concept):
    """개념의 용어 목록 — RF2 description 테이블(+ language refset)에 해당.

    각 용어는 고유 description ID를 가진다. 실제 RF2에서는 파일의 descriptionId를 그대로 쓰고,
    예시 데이터에는 ID가 없으므로 '<conceptId>-D<순번>'으로 만든다.
    """
    rows = [(concept["fsn"], "en", "FSN", "PREFERRED"),
            (concept["name"], "en", "SYNONYM", "PREFERRED")]
    rows += [(s, "en", "SYNONYM", "ACCEPTABLE") for s in concept.get("synonyms") or []]
    rows += [(k, "ko", "SYNONYM", "PREFERRED" if i == 0 else "ACCEPTABLE")
             for i, k in enumerate(concept.get("ko") or [])]
    return [{"id": f"{concept['id']}-D{i:02d}", "term": term, "lang": lang, "type": typ, "acceptability": acc}
            for i, (term, lang, typ, acc) in enumerate(rows, 1)]


def label_text(concept):
    """재순위 비교용: 이름 + 동의어 (관계 없음)"""
    return "; ".join([concept["name"]] + list(concept.get("synonyms") or []) + list(concept.get("ko") or []))


def definition_text(concept, relations):
    """재순위용: 이름 + 동의어 + 정의 관계를 한 문장으로.

    relations: [{"type": "FINDING_SITE", "target": "Kidney structure"}, ...]
    """
    parts = [f"{concept['name']} ({concept['semantic_tag']})"]
    if concept.get("synonyms"):
        parts.append("Synonyms: " + ", ".join(concept["synonyms"]))
    if concept.get("ko"):
        parts.append("Korean: " + ", ".join(concept["ko"]))
    by_type = {}
    for r in relations:
        by_type.setdefault(r["type"], []).append(r["target"])
    for rel_type, label in RELATION_LABELS.items():
        if rel_type in by_type:
            parts.append(f"{label}: " + ", ".join(by_type[rel_type]))
    return ". ".join(parts)
