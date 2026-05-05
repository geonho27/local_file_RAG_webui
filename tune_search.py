from src.core import config
from src.ingestion.loader import PDFLoader
from src.ingestion.chunk import get_chunker
from src.vectorstore.qdrant_store import QdrantStore
from src.search import HybridSearchEngine


def build_chunks():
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
    return chunks


def print_results(results, top_k=5):
    for item in results[:top_k]:
        payload = item.get("payload", {})
        text_preview = payload.get("text", "")[:80].replace("\n", " ")
        print(
            "-",
            item.get("score"),
            payload.get("source"),
            payload.get("page_number"),
            text_preview,
        )


def main():
    query = "전자항공권"

    chunks = build_chunks()
    if not chunks:
        print("⚠️ 청크가 없습니다. 종료합니다.")
        return

    store = QdrantStore()
    store.upsert_chunks(chunks)
    print("✅ Qdrant 업서트 완료")

    engine = HybridSearchEngine(store.repository)

    configs = [
        {
            "name": "baseline",
            "top_k": 5,
            "dense_k": 20,
            "sparse_k": 20,
            "rrf_k": 60,
            "weight_dense": 1.0,
            "weight_sparse": 1.0,
        },
        {
            "name": "dense_weighted",
            "top_k": 5,
            "dense_k": 30,
            "sparse_k": 20,
            "rrf_k": 60,
            "weight_dense": 1.5,
            "weight_sparse": 1.0,
        },
        {
            "name": "sparse_weighted",
            "top_k": 5,
            "dense_k": 20,
            "sparse_k": 30,
            "rrf_k": 60,
            "weight_dense": 1.0,
            "weight_sparse": 1.5,
        },
        {
            "name": "rrf_small",
            "top_k": 5,
            "dense_k": 20,
            "sparse_k": 20,
            "rrf_k": 30,
            "weight_dense": 1.0,
            "weight_sparse": 1.0,
        },
        {
            "name": "rrf_large",
            "top_k": 5,
            "dense_k": 20,
            "sparse_k": 20,
            "rrf_k": 100,
            "weight_dense": 1.0,
            "weight_sparse": 1.0,
        },
        {
            "name": "more_candidates",
            "top_k": 5,
            "dense_k": 50,
            "sparse_k": 50,
            "rrf_k": 60,
            "weight_dense": 1.0,
            "weight_sparse": 1.0,
        },
    ]

    for cfg in configs:
        print("\n===", cfg["name"], "===")
        results = engine.search(
            query,
            top_k=cfg["top_k"],
            dense_k=cfg["dense_k"],
            sparse_k=cfg["sparse_k"],
            rrf_k=cfg["rrf_k"],
            weight_dense=cfg["weight_dense"],
            weight_sparse=cfg["weight_sparse"],
        )
        print(f"✅ 검색 결과 수: {len(results)} (query={query})")
        print_results(results, top_k=cfg["top_k"])


if __name__ == "__main__":
    main()
