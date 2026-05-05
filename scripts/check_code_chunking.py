import argparse
from pathlib import Path

from src.ingestion.chunk import get_chunker
from src.ingestion.discovery import discover_files
from src.ingestion.file_loader import load_documents_from_file_record


CODE_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".java",
    ".go",
    ".rs",
    ".cpp",
    ".c",
    ".h",
}

REQUIRED_CODE_META_KEYS = {
    "symbol_type",
    "symbol_name",
    "parent_symbol",
    "start_line",
    "end_line",
    "chunk_method",
}


def _is_code_record(item: dict) -> bool:
    ext = (item.get("ext") or "").lower()
    return item.get("source_type") == "code" or ext in CODE_EXTENSIONS


def _normalize_scan_roots(scan_roots: str | None) -> list[Path] | None:
    if not scan_roots:
        return None
    roots = []
    for value in scan_roots.split(","):
        clean = value.strip()
        if clean:
            roots.append(Path(clean).expanduser())
    return roots or None


def run(limit: int = 10, scan_roots: str | None = None) -> int:
    roots = _normalize_scan_roots(scan_roots)
    all_items = discover_files(scan_roots=roots)
    code_items = [item for item in all_items if _is_code_record(item)]

    if not code_items:
        print("[CODE_CHECK] no code files discovered")
        return 1

    targets = code_items[:limit]
    chunker = get_chunker()

    print("[CODE_CHECK] targets")
    print(f"- total code files discovered: {len(code_items)}")
    print(f"- sampled files: {len(targets)}")
    print(f"- chunker: {type(chunker).__name__}")

    total_chunks = 0
    bad_meta_chunks = 0
    method_counts: dict[str, int] = {}
    symbol_counts: dict[str, int] = {}

    for item in targets:
        docs = load_documents_from_file_record(item)
        if not docs:
            print(f"[SKIP] {item['file_path']} (no docs)")
            continue

        chunks = chunker.split(docs)
        total_chunks += len(chunks)

        for chunk in chunks:
            meta = chunk.get("metadata", {})
            method = meta.get("chunk_method", "unknown")
            method_counts[method] = method_counts.get(method, 0) + 1

            symbol_type = meta.get("symbol_type", "none")
            symbol_counts[symbol_type] = symbol_counts.get(symbol_type, 0) + 1

            if method in {"ast_symbol", "ast_line_window", "line_window"}:
                missing = REQUIRED_CODE_META_KEYS - set(meta.keys())
                if missing:
                    bad_meta_chunks += 1

        print(
            "[FILE]",
            item["file_name"],
            f"chunks={len(chunks)}",
        )

    print("[CODE_CHECK] summary")
    print(f"- total chunks: {total_chunks}")
    print(f"- chunks with missing required code metadata: {bad_meta_chunks}")
    print(f"- chunk methods: {method_counts}")
    print(f"- symbol types: {symbol_counts}")

    return 0 if total_chunks > 0 and bad_meta_chunks == 0 else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check code chunking metadata/strategy on sampled files")
    parser.add_argument("--limit", type=int, default=10, help="Number of code files to sample")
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
