import argparse
from datetime import datetime, timezone
from pathlib import Path

from scripts._sync_lib import (
    delete_file_paths,
    load_failure_report,
    normalize_state_path,
    upsert_file_records,
    write_failure_report,
)
from src.ingestion.discovery import discover_files
from src.ingestion.state_store import build_files_map, save_state


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_path(path: str) -> str:
    try:
        return str(Path(path).expanduser().resolve())
    except OSError:
        return str(Path(path).expanduser())


def _extract_failed_paths(report_payload: dict) -> list[str]:
    failures = report_payload.get("failures", [])
    paths = []
    for item in failures:
        if not isinstance(item, dict):
            continue
        file_path = item.get("file_path")
        if not file_path:
            continue
        paths.append(_resolve_path(file_path))
    return sorted(set(paths))


def run_retry_failed(
    report_path: str,
    dry_run: bool = False,
    state_path: str | None = None,
    failure_report_path: str | None = None,
) -> int:
    payload = load_failure_report(report_path)
    target_state_path = normalize_state_path(state_path)

    failed_paths = _extract_failed_paths(payload)
    if not failed_paths:
        print("[RETRY] no targets in failure report")
        return 0

    discovered = discover_files()
    current_map = build_files_map(discovered)
    discovered_map = {_resolve_path(item["file_path"]): item for item in discovered}

    retry_targets = [discovered_map[path] for path in failed_paths if path in discovered_map]
    missing_paths = [path for path in failed_paths if path not in discovered_map]

    print("[RETRY] summary")
    print(f"- targets in report: {len(failed_paths)}")
    print(f"- retryable targets: {len(retry_targets)}")
    print(f"- missing targets: {len(missing_paths)}")

    retry_target_paths = [item["file_path"] for item in retry_targets]

    if dry_run:
        delete_file_paths(target=None, file_paths=retry_target_paths, dry_run=True)
        upsert_file_records(store=None, file_records=retry_targets, dry_run=True)
        if missing_paths:
            print(f"[DRY-RUN] missing paths count={len(missing_paths)}")
            for path in missing_paths[:10]:
                print(f"  - {path}")
        print("[DRY-RUN] state file is not updated")
        return 0

    from src.vectorstore.qdrant_store import QdrantStore

    store = QdrantStore()
    deleted_count = delete_file_paths(store, retry_target_paths)
    upsert_stats = upsert_file_records(store, retry_targets)

    remaining_failures = list(upsert_stats.get("failures", []))
    for path in missing_paths:
        remaining_failures.append(
            {
                "file_path": path,
                "file_name": Path(path).name,
                "ext": Path(path).suffix.lower(),
                "stage": "discover",
                "error_type": "FileNotFoundError",
                "error": "File not found in current scan roots.",
                "failed_at": _now_iso(),
            }
        )

    retry_report = write_failure_report(
        failures=remaining_failures,
        report_path=failure_report_path,
        context={
            "script": "retry_failed",
            "source_report": str(Path(report_path).expanduser()),
            "retry_targets": len(retry_targets),
        },
        prefix="retry_failures",
    )

    state_updated = False
    if not remaining_failures:
        save_state(current_map, target_state_path)
        state_updated = True

    print("[RETRY] completed")
    print(f"- deleted file paths: {deleted_count}")
    print(f"- upserted files: {upsert_stats['upserted_files']}")
    print(f"- upserted chunks: {upsert_stats['upserted_chunks']}")
    print(f"- skipped files: {upsert_stats['skipped_files']}")
    print(f"- failed files: {len(remaining_failures)}")
    print(f"- state updated: {state_updated}")
    if retry_report:
        print(f"- failure report: {retry_report}")
    return 1 if remaining_failures else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Retry failed file records from a JSON failure report")
    parser.add_argument("--report-path", required=True, type=str, help="Failure report JSON path")
    parser.add_argument("--dry-run", action="store_true", help="Show plan only")
    parser.add_argument("--state-path", type=str, default=None, help="Override state file path")
    parser.add_argument(
        "--failure-report-path",
        type=str,
        default=None,
        help="Override output path for remaining failures (JSON)",
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    return run_retry_failed(
        report_path=args.report_path,
        dry_run=args.dry_run,
        state_path=args.state_path,
        failure_report_path=args.failure_report_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())
