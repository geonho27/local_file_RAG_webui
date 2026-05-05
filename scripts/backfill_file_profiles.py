import argparse

from scripts._sync_lib import write_failure_report
from src.ingestion.discovery import discover_files
from src.ingestion.file_loader import load_documents_from_file_record
from src.ingestion.file_profile import build_file_profile


def run_backfill_file_profiles(
    dry_run: bool = False,
    limit: int | None = None,
    documents_only: bool = True,
    failure_report_path: str | None = None,
) -> int:
    discovered = discover_files()
    if documents_only:
        discovered = [item for item in discovered if item.get("source_type") == "document"]
    if limit is not None and limit > 0:
        discovered = discovered[:limit]

    print("[FILE_PROFILE] summary")
    print(f"- targets: {len(discovered)}")
    print(f"- documents only: {documents_only}")

    if dry_run:
        print(f"[DRY-RUN] file profiles count={len(discovered)}")
        for item in discovered[:10]:
            print(f"  - {item['file_path']}")
        return 0

    from src.vectorstore.qdrant_store import QdrantStore

    store = QdrantStore()
    upserted = 0
    skipped = 0
    failures: list[dict] = []

    for record in discovered:
        try:
            docs = load_documents_from_file_record(record)
        except Exception as exc:
            failures.append(
                {
                    "file_path": record.get("file_path"),
                    "file_name": record.get("file_name"),
                    "ext": record.get("ext"),
                    "stage": "load",
                    "error_type": exc.__class__.__name__,
                    "error": str(exc),
                }
            )
            skipped += 1
            continue

        if not docs:
            skipped += 1
            continue

        try:
            profile = build_file_profile(record, docs)
        except Exception as exc:
            failures.append(
                {
                    "file_path": record.get("file_path"),
                    "file_name": record.get("file_name"),
                    "ext": record.get("ext"),
                    "stage": "profile",
                    "error_type": exc.__class__.__name__,
                    "error": str(exc),
                }
            )
            skipped += 1
            continue

        if profile is None:
            skipped += 1
            continue

        try:
            store.replace_file_profile(record["file_path"], profile)
        except Exception as exc:
            failures.append(
                {
                    "file_path": record.get("file_path"),
                    "file_name": record.get("file_name"),
                    "ext": record.get("ext"),
                    "stage": "upsert_profile",
                    "error_type": exc.__class__.__name__,
                    "error": str(exc),
                }
            )
            skipped += 1
            continue

        upserted += 1

    report_path = write_failure_report(
        failures=failures,
        report_path=failure_report_path,
        context={
            "script": "backfill_file_profiles",
            "targets": len(discovered),
            "documents_only": documents_only,
        },
        prefix="file_profile_backfill_failures",
    )

    print("[FILE_PROFILE] completed")
    print(f"- upserted profiles: {upserted}")
    print(f"- skipped files: {skipped}")
    print(f"- failed files: {len(failures)}")
    if report_path:
        print(f"- failure report: {report_path}")
    return 1 if failures else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backfill file-level profiles into Qdrant")
    parser.add_argument("--dry-run", action="store_true", help="Show plan only")
    parser.add_argument("--limit", type=int, default=None, help="Limit target file count")
    parser.add_argument(
        "--all-source-types",
        action="store_true",
        help="Include code files as well as documents",
    )
    parser.add_argument(
        "--failure-report-path",
        type=str,
        default=None,
        help="Override failure report output path (JSON)",
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    return run_backfill_file_profiles(
        dry_run=args.dry_run,
        limit=args.limit,
        documents_only=not args.all_source_types,
        failure_report_path=args.failure_report_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())
