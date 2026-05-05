from src.core import config
from src.ingestion.loader import PDFLoader
from src.ingestion.chunk import get_chunker
from src.vectorstore.qdrant_store import QdrantStore
from src.search import HybridSearchEngine


def main():
    raw_dir = config.RAW_DOCS_DIR
    if not raw_dir.exists():
        raise FileNotFoundError("No raw_docs directory found.")

    pdf_files = list(raw_dir.glob("*.pdf"))
    if not pdf_files:
        raise FileNotFoundError("No PDF files found in raw_docs directory.")

    docs = []
    for pdf_file in pdf_files:
        loader = PDFLoader(str(pdf_file))
        docs.extend(loader.load())

    chunker = get_chunker()
    chunks = chunker.split(docs)
    print(f"✅ upsert 대상 청크 수: {len(chunks)}")
    if not chunks:
        print("⚠️ 청크가 없습니다. 종료합니다.")
        return

    store = QdrantStore()
    store.upsert_chunks(chunks)
    print("✅ Qdrant 업서트 완료")

    engine = HybridSearchEngine(store.repository)
    query = "전자항공권"
    results = engine.search(query, top_k=5)
    print(f"✅ 검색 결과 수: {len(results)} (query={query})")

    for item in results:
        payload = item.get("payload", {})
        text_preview = payload.get("text", "")[:80].replace("\n", " ")
        print(
            "-",
            item.get("score"),
            payload.get("source"),
            payload.get("page_number"),
            text_preview,
        )


if __name__ == "__main__":
    main()
