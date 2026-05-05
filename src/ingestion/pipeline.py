from fnmatch import fnmatch

from src.core import config
from src.ingestion.loader import PDFLoader
from src.ingestion.chunk import get_chunker


if not config.RAW_DOCS_DIR.exists():
    raise FileNotFoundError("No raw_docs directory found.")


def _is_allowed_file(path) -> bool:
    if path.suffix.lower() not in config.RAW_DOCS_ALLOWED_EXTENSIONS:
        return False
    for pattern in config.RAW_DOCS_EXCLUDE_PATTERNS:
        if fnmatch(path.name, pattern):
            return False
    return True

pdf_files = [
    path
    for path in config.RAW_DOCS_DIR.iterdir()
    if path.is_file() and _is_allowed_file(path)
]

if not pdf_files:
    raise FileNotFoundError("No PDF files found in raw_docs directory.")

docs: list[dict] = []
for pdf_file in pdf_files:
    loader = PDFLoader(str(pdf_file))
    docs.extend(loader.load())

chunker = get_chunker()
final_chunks = chunker.split(docs)

print(f"✅ 생성된 청크 수: {len(final_chunks)}")
if final_chunks:
    print(f"✅ 첫 청크 메타데이터: {final_chunks[0]['metadata']}")
else:
    print("⚠️ 생성된 청크가 없습니다.")
