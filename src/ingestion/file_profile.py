import re
from pathlib import Path


_TIME_PATTERN_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
_DATE_PATTERN_RE = re.compile(r"\d{4}\s*[년/\-.]\s*\d{1,2}\s*[월/\-.]\s*\d{1,2}")
_NUMBER_PATTERN_RE = re.compile(r"\b\d+(?:[.,]\d+)?\b")
_UPPER_NAME_RE = re.compile(r"\b[A-Z][A-Z]+(?:\s+[A-Z][A-Z]+){1,2}\b")
_MAX_SECTION_CHARS = 420
_MAX_PROFILE_CHARS = 2200
_MAX_SELECTED_DOCS = 4


def _collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _filename_terms(file_name: str) -> str:
    stem = Path(file_name).stem
    stem = re.sub(r"[_\-]+", " ", stem)
    return _collapse_whitespace(stem)


def _score_doc_for_profile(index: int, text: str) -> float:
    score = 0.0
    if index == 0:
        score += 2.0
    if index == 1:
        score += 0.8

    compact = _collapse_whitespace(text)
    if not compact:
        return -1.0

    score += min(len(compact) / 600.0, 1.2)
    score += min(len(_TIME_PATTERN_RE.findall(compact)), 4) * 0.8
    score += min(len(_DATE_PATTERN_RE.findall(compact)), 4) * 0.7
    score += min(len(_UPPER_NAME_RE.findall(compact)), 6) * 0.25
    score += min(len(_NUMBER_PATTERN_RE.findall(compact)), 10) * 0.05
    return score


def _select_profile_docs(docs: list[dict]) -> list[dict]:
    scored: list[tuple[float, int, dict]] = []
    for index, doc in enumerate(docs):
        text = str(doc.get("text", "") or "")
        score = _score_doc_for_profile(index, text)
        if score <= 0:
            continue
        scored.append((score, index, doc))

    scored.sort(key=lambda item: (item[0], -item[1]), reverse=True)

    selected_indices: list[int] = []
    for _, index, _ in scored:
        if index not in selected_indices:
            selected_indices.append(index)
        if len(selected_indices) >= _MAX_SELECTED_DOCS:
            break

    selected_indices.sort()
    return [docs[index] for index in selected_indices]


def _build_profile_sections(selected_docs: list[dict]) -> list[str]:
    sections: list[str] = []
    for doc in selected_docs:
        metadata = dict(doc.get("metadata", {}))
        page_number = metadata.get("page_number")
        prefix = f"page {page_number}: " if page_number else ""
        text = _collapse_whitespace(str(doc.get("text", "") or ""))
        if not text:
            continue
        sections.append(prefix + text[:_MAX_SECTION_CHARS])
    return sections


def build_file_profile(file_record: dict, docs: list[dict]) -> dict | None:
    if not docs:
        return None

    file_path = file_record.get("file_path")
    if not file_path:
        return None

    base_meta = dict(docs[0].get("metadata", {}))
    base_meta.update(
        {
            "source": file_record.get("file_name", base_meta.get("source")),
            "file_path": file_path,
            "ext": file_record.get("ext", base_meta.get("ext")),
            "file_hash": file_record.get("file_hash", base_meta.get("file_hash")),
            "modified_at": file_record.get("modified_at", base_meta.get("modified_at")),
            "source_type": file_record.get("source_type", base_meta.get("source_type", "document")),
            "profile_kind": "file_profile",
            "chunk_index": 0,
        }
    )

    selected_docs = _select_profile_docs(docs)
    if not selected_docs:
        selected_docs = docs[:1]

    sections = _build_profile_sections(selected_docs)
    file_name = file_record.get("file_name", Path(file_path).name)
    name_terms = _filename_terms(file_name)

    lines = [
        f"source: {file_name}",
        f"file type: {base_meta.get('source_type', 'document')} {base_meta.get('ext', '')}",
    ]
    if name_terms:
        lines.append(f"file name terms: {name_terms}")
    lines.extend(sections)

    profile_text = "\n".join(line for line in lines if line).strip()[:_MAX_PROFILE_CHARS]
    if not profile_text:
        return None

    return {
        "text": profile_text,
        "metadata": base_meta,
    }
