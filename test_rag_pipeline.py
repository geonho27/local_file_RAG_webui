from src.core import config
from src.core.rag_pipeline import RagPipeline
from src.ingestion.loader import PDFLoader
from src.ingestion.chunk import get_chunker
from src.vectorstore.qdrant_store import QdrantStore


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

    rag = RagPipeline()
    query = "몇명이 가는지 총 인원 알려줘"
    result = rag.answer(query, top_k=5)

    print("✅ LLM 응답:")
    print(result["answer"])
    print("\n✅ 근거 결과 수:", len(result["results"]))


if __name__ == "__main__":
    main()
