import os
from pathlib import Path

from dotenv import load_dotenv


def _parse_csv_set(value: str | None, default: set[str]) -> set[str]:
    if not value:
        return default
    items = {item.strip() for item in value.split(",") if item.strip()}
    return items or default


def _parse_path_list(value: str | None, default: list[Path]) -> list[Path]:
    if not value:
        return default
    paths = [Path(item.strip()).expanduser() for item in value.split(",") if item.strip()]
    return paths or default


# 프로젝트 루트 경로
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

# Qdrant 설정
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "m4_hybrid")
QDRANT_FILE_COLLECTION = os.getenv("QDRANT_FILE_COLLECTION", "m4_files")

# 모델 설정
# M4 16GB 환경에서 가장 쾌적한 8B 모델을 기본으로 설정합니다.
LLM_MODEL = os.getenv("LLM_MODEL", "llama3.1:8b")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3")
DENSE_VECTOR_SIZE = 1024

# 데이터 경로
DATA_DIR = BASE_DIR / "data"
RAW_DOCS_DIR = DATA_DIR / "raw_docs"
INDEX_STATE_PATH = Path(os.getenv("INDEX_STATE_PATH", str(DATA_DIR / "index_state.json")))

# 스캔 대상 루트(복수 지원)
SCAN_ROOTS = _parse_path_list(
    os.getenv("SCAN_ROOTS"),
    [RAW_DOCS_DIR],
)

# 수집/제외 필터
INCLUDE_EXTENSIONS = _parse_csv_set(
    os.getenv("INCLUDE_EXTENSIONS"),
    {".pdf", ".md", ".txt", ".py", ".js", ".ts"},
)
EXCLUDE_DIRS = _parse_csv_set(
    os.getenv("EXCLUDE_DIRS"),
    {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        "Library",
        ".Spotlight-V100",
        ".Trashes",
        ".fseventsd",
        ".TemporaryItems",
    },
)
EXCLUDE_PATTERNS = _parse_csv_set(
    os.getenv("EXCLUDE_PATTERNS"),
    {"*.tmp", "*.log", "*.bak", "*.part", "*~", ".DS_Store", "._*", "Icon\r"},
)

# 스캔/임베딩 운영 파라미터
MAX_FILE_MB = int(os.getenv("MAX_FILE_MB", "50"))
EMBED_BATCH_SIZE = int(os.getenv("EMBED_BATCH_SIZE", "8"))

# 소스 타입 관리 전략(metadata | collection)
SOURCE_TYPE_STRATEGY = os.getenv("SOURCE_TYPE_STRATEGY", "metadata")

# 기존 파이프라인 호환 상수
RAW_DOCS_ALLOWED_EXTENSIONS = {ext for ext in INCLUDE_EXTENSIONS if ext == ".pdf"}
RAW_DOCS_EXCLUDE_PATTERNS = EXCLUDE_PATTERNS

# 기존 설정에 아래 내용 추가
# Chunking 파라미터
CHUNKING_STRATEGY = os.getenv("CHUNKING_STRATEGY", "fixed")  # fixed, code, recursive, semantic, agentic
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
DOC_CHUNKING_STRATEGY = os.getenv("DOC_CHUNKING_STRATEGY", "recursive")  # fixed, recursive, semantic

# 문서 semantic chunking 파라미터
DOC_SEMANTIC_SIM_THRESHOLD = float(os.getenv("DOC_SEMANTIC_SIM_THRESHOLD", "0.55"))
DOC_SEMANTIC_MIN_CHARS = int(os.getenv("DOC_SEMANTIC_MIN_CHARS", "180"))
DOC_SEMANTIC_MIN_SENTENCES = int(os.getenv("DOC_SEMANTIC_MIN_SENTENCES", "2"))
DOC_SHORT_TEXT_CHARS = int(os.getenv("DOC_SHORT_TEXT_CHARS", "220"))

# 코드 청킹 파라미터
CODE_CHUNK_MAX_LINES = int(os.getenv("CODE_CHUNK_MAX_LINES", "120"))
CODE_CHUNK_OVERLAP_LINES = int(os.getenv("CODE_CHUNK_OVERLAP_LINES", "20"))
CODE_MAX_SYMBOL_LINES = int(os.getenv("CODE_MAX_SYMBOL_LINES", "240"))

# 메타데이터 설정
ADD_CHUNK_INDEX = True
ADD_CREATED_AT = True
