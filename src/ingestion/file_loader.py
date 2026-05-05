from pathlib import Path

from src.ingestion.loader import DOCXLoader, PDFLoader, XLSXLoader

TEXT_EXTENSIONS = {
    ".md",
    ".txt",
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


def _base_metadata(file_record: dict, file_path: Path) -> dict:
    ext = file_record.get("ext", file_path.suffix.lower())
    source_type = file_record.get("source_type")
    if not source_type:
        source_type = "code" if ext in TEXT_EXTENSIONS and ext not in {".md", ".txt"} else "document"

    return {
        "source": file_record.get("file_name", file_path.name),
        "file_path": str(file_path),
        "ext": ext,
        "file_hash": file_record.get("file_hash"),
        "modified_at": file_record.get("modified_at"),
        "source_type": source_type,
    }


def load_documents_from_file_record(file_record: dict, verbose: bool = True) -> list[dict]:
    file_path = Path(file_record["file_path"]).expanduser().resolve()
    ext = file_record.get("ext", file_path.suffix.lower())

    if ext == ".pdf":
        return PDFLoader(
            str(file_path),
            file_meta=file_record,
            raise_on_error=True,
            verbose=verbose,
        ).load()

    if ext == ".docx":
        return DOCXLoader(
            str(file_path),
            file_meta=file_record,
            raise_on_error=True,
            verbose=verbose,
        ).load()

    if ext == ".xlsx":
        return XLSXLoader(
            str(file_path),
            file_meta=file_record,
            raise_on_error=True,
            verbose=verbose,
        ).load()

    if ext in TEXT_EXTENSIONS:
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return []

        if not text.strip():
            return []

        metadata = _base_metadata(file_record, file_path)
        metadata["page_number"] = 1
        return [{"text": text, "metadata": metadata}]

    return []
