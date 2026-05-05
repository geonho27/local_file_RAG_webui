import argparse
from pathlib import Path

from src.ingestion.chunk import get_chunker
from src.ingestion.discovery import discover_files
from src.ingestion.file_loader import load_documents_from_file_record


DOCUMENT_EXTENSIONS = {".pdf", ".md", ".txt"}
REQUIRED_DOCUMENT_META_KEYS = {
    "chunk_index",
    "indexed_at",
    "chunk_method",
}


def _is_document_record(item: dict) -> bool:
    ext = (item.get("ext") or "").lower()
    return item.get("source_type") == "document" or ext in DOCUMENT_EXTENSIONS


def _normalize_scan_roots(scan_roots: str | None) -> list[Path] | None:
    if not scan_roots:
        return None
    roots = []
    for value in scan_roots.split(","):
        clean = value.strip()
        if clean:
            roots.append(Path(clean).expanduser())
    return roots or None


def run(limit: int = 20, scan_roots: str | None = None) -> int:
    roots = _normalize_scan_roots(scan_roots)
    all_items = discover_files(scan_roots=roots)
    doc_items = [item for item in all_items if _is_document_record(item)]

    if not doc_items:
        print("[DOC_CHECK] no document files discovered")
        return 1

    targets = doc_items[:limit]
    chunker = get_chunker()

    print("[DOC_CHECK] targets")
    print(f"- total document files discovered: {len(doc_items)}")
    print(f"- sampled files: {len(targets)}")
    print(f"- chunker: {type(chunker).__name__}")

    total_chunks = 0
    bad_meta_chunks = 0
    empty_chunks = 0
    method_counts: dict[str, int] = {}

    for item in targets:
        docs = load_documents_from_file_record(item)
        if not docs:
            print(f"[SKIP] {item['file_path']} (no docs)")
            continue

        chunks = chunker.split(docs)
        total_chunks += len(chunks)

        for chunk in chunks:
            text = chunk.get("text", "")
            meta = chunk.get("metadata", {})

            if not text or not text.strip():
                empty_chunks += 1

            method = meta.get("chunk_method", "unknown")
            method_counts[method] = method_counts.get(method, 0) + 1

            missing = REQUIRED_DOCUMENT_META_KEYS - set(meta.keys())
            if missing:
                bad_meta_chunks += 1

        print(
            "[FILE]",
            item["file_name"],
            f"chunks={len(chunks)}",
            f"source_type={item.get('source_type')}",
        )

    print("[DOC_CHECK] summary")
    print(f"- total chunks: {total_chunks}")
    print(f"- chunks with missing required metadata: {bad_meta_chunks}")
    print(f"- empty chunks: {empty_chunks}")
    print(f"- chunk methods: {method_counts}")

    return 0 if total_chunks > 0 and bad_meta_chunks == 0 and empty_chunks == 0 else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check document chunking metadata/strategy on sampled files")
    parser.add_argument("--limit", type=int, default=20, help="Number of document files to sample")
    parser.add_argument(
        "--scan-roots",
        type=str,
        default=None,
        help="Override scan roots (comma-separated paths)",
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    return run(limit=args.limit, scan_roots=args.scan_roots)


if __name__ == "__main__":
    raise SystemExit(main())
