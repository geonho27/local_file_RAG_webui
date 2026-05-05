import fnmatch
import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

from src.core import config


CODE_EXTENSIONS = {".py", ".js", ".ts", ".java", ".go", ".rs", ".cpp", ".c", ".h"}


def _normalize_extensions(extensions: set[str]) -> set[str]:
    normalized = set()
    for ext in extensions:
        clean = ext.strip().lower()
        if not clean:
            continue
        if not clean.startswith("."):
            clean = f".{clean}"
        normalized.add(clean)
    return normalized


def _to_posix(path: Path) -> str:
    return path.as_posix()


def _matches_patterns(path: Path, patterns: set[str]) -> bool:
    name = path.name
    as_posix = _to_posix(path)
    for pattern in patterns:
        if fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(as_posix, pattern):
            return True
    return False


def _sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    hasher = hashlib.sha256()
    with file_path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _source_type_for_extension(ext: str) -> str:
    if ext in CODE_EXTENSIONS:
        return "code"
    return "document"


def discover_files(
    scan_roots: list[Path] | None = None,
    include_extensions: set[str] | None = None,
    exclude_dirs: set[str] | None = None,
    exclude_patterns: set[str] | None = None,
    max_file_mb: int | None = None,
) -> list[dict]:
    roots = scan_roots or config.SCAN_ROOTS
    allowed_exts = _normalize_extensions(include_extensions or config.INCLUDE_EXTENSIONS)
    blocked_dirs = exclude_dirs or config.EXCLUDE_DIRS
    blocked_patterns = exclude_patterns or config.EXCLUDE_PATTERNS
    max_bytes = (max_file_mb if max_file_mb is not None else config.MAX_FILE_MB) * 1024 * 1024

    discovered: list[dict] = []

    for root in roots:
        root_path = Path(root).expanduser().resolve()
        if not root_path.exists() or not root_path.is_dir():
            continue

        for current_dir, dir_names, file_names in os.walk(root_path):
            current_path = Path(current_dir)

            # Skip excluded directory trees as early as possible.
            dir_names[:] = [
                d
                for d in dir_names
                if d not in blocked_dirs and not _matches_patterns(Path(d), blocked_patterns)
            ]

            for name in file_names:
                candidate = current_path / name
                if _matches_patterns(candidate, blocked_patterns):
                    continue

                ext = candidate.suffix.lower()
                if ext not in allowed_exts:
                    continue

                try:
                    stat = candidate.stat()
                except OSError:
                    continue

                if stat.st_size > max_bytes:
                    continue

                modified_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                try:
                    rel_path = str(candidate.relative_to(root_path))
                except ValueError:
                    rel_path = candidate.name

                discovered.append(
                    {
                        "file_path": str(candidate),
                        "rel_path": rel_path,
                        "file_name": candidate.name,
                        "ext": ext,
                        "size": stat.st_size,
                        "modified_at": modified_at,
                        "file_hash": _sha256(candidate),
                        "source_type": _source_type_for_extension(ext),
                    }
                )

    discovered.sort(key=lambda item: item["file_path"])
    return discovered
