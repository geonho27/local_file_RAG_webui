import argparse

from scripts._sync_lib import (
    delete_file_paths,
    normalize_state_path,
    print_diff_summary,
    upsert_file_records,
    write_failure_report,
)
from src.ingestion.diff_engine import build_sync_plan, diff_files
from src.ingestion.discovery import discover_files
from src.ingestion.state_store import build_files_map, load_files_map, save_state


def run_full_sync(
    dry_run: bool = False,
    state_path: str | None = None,
    failure_report_path: str | None = None,
) -> int:
    target_state_path = normalize_state_path(state_path)

    discovered = discover_files()
    current_map = build_files_map(discovered)
    previous_map = load_files_map(target_state_path)

    diff_result = diff_files(current_map, previous_map)
    plan = build_sync_plan(diff_result)
    print_diff_summary(plan)

    delete_paths = [
        *plan.get("delete_first_paths", []),
        *plan.get("delete_only_paths", []),
    ]

    if dry_run:
        delete_file_paths(target=None, file_paths=delete_paths, dry_run=True)
        upsert_file_records(store=None, file_records=plan.get("upsert_files", []), dry_run=True)
        print("[DRY-RUN] state file is not updated")
        return 0

    from src.vectorstore.qdrant_store import QdrantStore

    store = QdrantStore()
    deleted_count = delete_file_paths(store, delete_paths)
    upsert_stats = upsert_file_records(store, plan.get("upsert_files", []))
    failures = upsert_stats.get("failures", [])
    failure_report = write_failure_report(
        failures=failures,
        report_path=failure_report_path,
        context={
            "script": "full_sync",
            "upsert_targets": len(plan.get("upsert_files", [])),
        },
        prefix="full_sync_failures",
    )

    state_updated = False
    if upsert_stats.get("failed_files", 0) == 0:
        save_state(current_map, target_state_path)
        state_updated = True

    print("[SYNC] completed")
    print(f"- deleted file paths: {deleted_count}")
    print(f"- upserted files: {upsert_stats['upserted_files']}")
    print(f"- upserted chunks: {upsert_stats['upserted_chunks']}")
    print(f"- skipped files: {upsert_stats['skipped_files']}")
    print(f"- failed files: {upsert_stats['failed_files']}")
    print(f"- state updated: {state_updated}")
    if failure_report:
        print(f"- failure report: {failure_report}")
    return 1 if upsert_stats.get("failed_files", 0) else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Full sync: scan -> diff -> delete/upsert -> state")
    parser.add_argument("--dry-run", action="store_true", help="Show plan only")
    parser.add_argument("--state-path", type=str, default=None, help="Override state file path")
    parser.add_argument(
        "--failure-report-path",
        type=str,
        default=None,
        help="Override failure report output path (JSON)",
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    return run_full_sync(
        dry_run=args.dry_run,
        state_path=args.state_path,
        failure_report_path=args.failure_report_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())
