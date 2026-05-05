import uuid


def deterministic_doc_id(file_path: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, file_path))


def deterministic_point_id(file_path: str, chunk_index: int) -> str:
    doc_id = deterministic_doc_id(file_path)
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}:{chunk_index}"))


def _with_file_path(file_path: str, record: dict) -> dict:
    return {
        "file_path": file_path,
        **record,
    }


def _is_modified(current: dict, previous: dict) -> bool:
    current_hash = current.get("file_hash")
    previous_hash = previous.get("file_hash")

    if current_hash and previous_hash:
        return current_hash != previous_hash

    # Fallback when hash is missing in old state.
    return (
        current.get("modified_at") != previous.get("modified_at")
        or current.get("size") != previous.get("size")
    )


def diff_files(current_files: dict[str, dict], previous_files: dict[str, dict]) -> dict[str, list[dict]]:
    current_paths = set(current_files)
    previous_paths = set(previous_files)

    new_paths = sorted(current_paths - previous_paths)
    deleted_paths = sorted(previous_paths - current_paths)
    common_paths = sorted(current_paths & previous_paths)

    new_files = [_with_file_path(path, current_files[path]) for path in new_paths]
    deleted_files = [_with_file_path(path, previous_files[path]) for path in deleted_paths]

    modified_files: list[dict] = []
    unchanged_files: list[dict] = []

    for path in common_paths:
        current = current_files[path]
        previous = previous_files[path]
        if _is_modified(current, previous):
            modified_files.append(_with_file_path(path, current))
        else:
            unchanged_files.append(_with_file_path(path, current))

    return {
        "new": new_files,
        "modified": modified_files,
        "unchanged": unchanged_files,
        "deleted": deleted_files,
    }


def build_sync_plan(diff_result: dict[str, list[dict]]) -> dict[str, list]:
    new_files = diff_result.get("new", [])
    modified_files = diff_result.get("modified", [])
    unchanged_files = diff_result.get("unchanged", [])
    deleted_files = diff_result.get("deleted", [])

    return {
        "new_files": new_files,
        "modified_files": modified_files,
        "unchanged_files": unchanged_files,
        "deleted_files": deleted_files,
        # Modified files must clear old chunks by file_path, then upsert.
        "delete_first_paths": [item["file_path"] for item in modified_files],
        # Deleted files require delete only.
        "delete_only_paths": [item["file_path"] for item in deleted_files],
        # Upsert 대상은 신규 + 수정 파일.
        "upsert_files": [*new_files, *modified_files],
    }
