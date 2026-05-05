import json
import os
from datetime import datetime, timezone
from pathlib import Path

from src.core import config


STATE_VERSION = 1


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_state() -> dict:
    return {
        "version": STATE_VERSION,
        "updated_at": _now_iso(),
        "files": {},
    }


def _normalize_record(record: dict) -> dict:
    return {
        "file_name": record.get("file_name"),
        "ext": record.get("ext"),
        "size": record.get("size"),
        "modified_at": record.get("modified_at"),
        "file_hash": record.get("file_hash"),
        "source_type": record.get("source_type"),
    }


def state_path(path: Path | None = None) -> Path:
    return Path(path) if path else config.INDEX_STATE_PATH


def load_state(path: Path | None = None) -> dict:
    target = state_path(path)
    if not target.exists():
        return _default_state()

    with target.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        return _default_state()

    files = data.get("files", {})
    if not isinstance(files, dict):
        files = {}

    return {
        "version": data.get("version", STATE_VERSION),
        "updated_at": data.get("updated_at", _now_iso()),
        "files": files,
    }


def load_files_map(path: Path | None = None) -> dict[str, dict]:
    data = load_state(path)
    files = data.get("files", {})
    if isinstance(files, dict):
        return files
    return {}


def build_files_map(discovered_files: list[dict]) -> dict[str, dict]:
    files: dict[str, dict] = {}
    for item in discovered_files:
        file_path = item.get("file_path")
        if not file_path:
            continue
        files[file_path] = _normalize_record(item)
    return files


def save_state(files_map: dict[str, dict], path: Path | None = None) -> Path:
    target = state_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(f"{target.suffix}.tmp")

    payload = {
        "version": STATE_VERSION,
        "updated_at": _now_iso(),
        "files": files_map,
    }

    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")

    os.replace(tmp_path, target)
    return target
