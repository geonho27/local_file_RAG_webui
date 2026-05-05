import json
from datetime import datetime, timezone
from pathlib import Path

from src.core import config
from src.ingestion.chunk import get_chunker
from src.ingestion.file_loader import load_documents_from_file_record
from src.ingestion.file_profile import build_file_profile


def summarize_diff(plan: dict[str, list[dict]]) -> dict[str, int]:
    return {
        "new": len(plan.get("new_files", [])),
        "modified": len(plan.get("modified_files", [])),
        "unchanged": len(plan.get("unchanged_files", [])),
        "deleted": len(plan.get("deleted_files", [])),
        "upsert": len(plan.get("upsert_files", [])),
    }


def print_diff_summary(plan: dict[str, list[dict]]) -> None:
    summary = summarize_diff(plan)
    print("[SYNC] diff summary")
    print(f"- new: {summary['new']}")
    print(f"- modified: {summary['modified']}")
    print(f"- unchanged: {summary['unchanged']}")
    print(f"- deleted: {summary['deleted']}")
    print(f"- upsert targets: {summary['upsert']}")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_failure_report_path(prefix: str = "sync_failures") -> Path:
    report_dir = config.DATA_DIR / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return report_dir / f"{prefix}_{timestamp}.json"


def load_failure_report(report_path: str | Path) -> dict:
    target = Path(report_path).expanduser()
    with target.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, dict):
        raise ValueError("Failure report must be a JSON object.")
    if not isinstance(payload.get("failures", []), list):
        raise ValueError("Failure report 'failures' must be a list.")
    return payload


def write_failure_report(
    failures: list[dict],
    report_path: str | Path | None = None,
    context: dict | None = None,
    prefix: str = "sync_failures",
) -> Path | None:
    if not failures:
        return None

    target = Path(report_path).expanduser() if report_path else _default_failure_report_path(prefix)
    target.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "generated_at": _now_iso(),
        "count": len(failures),
        "context": context or {},
        "failures": failures,
    }
    with target.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")

    return target


def _build_failure(record: dict, stage: str, exc: Exception) -> dict:
    return {
        "file_path": record.get("file_path"),
        "file_name": record.get("file_name"),
        "ext": record.get("ext"),
        "stage": stage,
        "error_type": exc.__class__.__name__,
        "error": str(exc),
        "failed_at": _now_iso(),
    }


def delete_file_paths(target, file_paths: list[str], dry_run: bool = False) -> int:
    unique_paths = sorted(set(file_paths))
    if not unique_paths:
        return 0

    if dry_run:
        print(f"[DRY-RUN] delete_by_file_path count={len(unique_paths)}")
        for path in unique_paths[:10]:
            print(f"  - {path}")
        return len(unique_paths)

    deleted = 0
    for path in unique_paths:
        if hasattr(target, "delete_file"):
            target.delete_file(path)
        elif target is not None:
            target.delete_by_file_path(path)
        deleted += 1
    return deleted


def upsert_file_records(
    store,
    file_records: list[dict],
    dry_run: bool = False,
) -> dict[str, int | list[dict]]:
    if dry_run:
        print(f"[DRY-RUN] upsert files count={len(file_records)}")
        for item in file_records[:10]:
            print(f"  - {item['file_path']}")
        return {
            "upserted_files": 0,
            "upserted_chunks": 0,
            "skipped_files": 0,
            "failed_files": 0,
            "failures": [],
        }

    chunker = get_chunker()
    upserted_files = 0
    upserted_chunks = 0
    skipped_files = 0
    failures: list[dict] = []

    for record in file_records:
        try:
            docs = load_documents_from_file_record(record)
        except Exception as exc:
            failures.append(_build_failure(record, "load", exc))
            skipped_files += 1
            continue

        if not docs:
            skipped_files += 1
            continue

        try:
            profile = build_file_profile(record, docs)
        except Exception as exc:
            failures.append(_build_failure(record, "profile", exc))
            skipped_files += 1
            continue

        try:
            chunks = chunker.split(docs)
        except Exception as exc:
            failures.append(_build_failure(record, "chunk", exc))
            skipped_files += 1
            continue

        if not chunks:
            skipped_files += 1
            continue

        try:
            store.upsert_chunks(chunks)
            if profile is not None:
                store.replace_file_profile(record["file_path"], profile)
        except Exception as exc:
            failures.append(_build_failure(record, "upsert", exc))
            skipped_files += 1
            continue

        upserted_files += 1
        upserted_chunks += len(chunks)

    return {
        "upserted_files": upserted_files,
        "upserted_chunks": upserted_chunks,
        "skipped_files": skipped_files,
        "failed_files": len(failures),
        "failures": failures,
    }


def normalize_state_path(state_path: str | None) -> Path | None:
    if not state_path:
        return None
    return Path(state_path).expanduser()
