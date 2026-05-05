import argparse
from pathlib import Path

from scripts._sync_lib import normalize_state_path
from src.ingestion.state_store import load_files_map, save_state


def _pop_state_entry(files_map: dict[str, dict], resolved_path: str):
    removed = files_map.pop(resolved_path, None)
    if removed is not None:
        return removed

    target = Path(resolved_path)
    for key in list(files_map.keys()):
        try:
            if Path(key).expanduser().resolve() == target:
                return files_map.pop(key)
        except OSError:
            continue
    return None


def run_delete_doc(file_path: str, dry_run: bool = False, state_path: str | None = None) -> int:
    target_state_path = normalize_state_path(state_path)
    resolved_path = str(Path(file_path).expanduser().resolve())

    print(f"[DELETE_DOC] target: {resolved_path}")

    if dry_run:
        print("[DRY-RUN] Qdrant delete will be skipped")
    else:
        from src.vectorstore.qdrant_store import QdrantStore

        store = QdrantStore()
        store.delete_file(resolved_path)
        print("[DELETE_DOC] qdrant delete completed")

    files_map = load_files_map(target_state_path)
    removed = _pop_state_entry(files_map, resolved_path)

    if dry_run:
        if removed is not None:
            print("[DRY-RUN] state file update skipped (target exists in state)")
        else:
            print("[DRY-RUN] target not found in state")
        return 0

    save_state(files_map, target_state_path)
    if removed is not None:
        print("[DELETE_DOC] state updated")
    else:
        print("[DELETE_DOC] target was not present in state")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Delete a single file from Qdrant and state")
    parser.add_argument("--file-path", required=True, type=str, help="Absolute or relative file path")
    parser.add_argument("--dry-run", action="store_true", help="Show plan only")
    parser.add_argument("--state-path", type=str, default=None, help="Override state file path")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    return run_delete_doc(
        file_path=args.file_path,
        dry_run=args.dry_run,
        state_path=args.state_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())
