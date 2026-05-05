import fitz  # PyMuPDF
import hashlib
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET
from src.core import config


class PDFLoader:
    def __init__(
        self,
        file_path: str,
        file_meta: dict | None = None,
        raise_on_error: bool = False,
        verbose: bool = True,
    ):
        self.file_path = file_path
        self.file_meta = file_meta or {}
        self.raise_on_error = raise_on_error
        self.verbose = verbose

    def _sha256(self) -> str:
        hasher = hashlib.sha256()
        with Path(self.file_path).open("rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
        return hasher.hexdigest()

    def _base_metadata(self) -> dict:
        path = Path(self.file_path).expanduser().resolve()
        stat = path.stat()
        return {
            "source": path.name,
            "file_path": str(path),
            "ext": path.suffix.lower(),
            "file_hash": self.file_meta.get("file_hash", self._sha256()),
            "modified_at": self.file_meta.get(
                "modified_at",
                datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            ),
            "source_type": self.file_meta.get("source_type", "document"),
        }

    def load(self) -> list[dict]:
        """PDF에서 텍스트를 추출합니다."""
        docs: list[dict] = []
        try:
            base_meta = self._base_metadata()
            with fitz.open(self.file_path) as doc:
                for page_number, page in enumerate(doc, start=1):
                    text = page.get_text()
                    if not text.strip():
                        continue
                    docs.append(
                        {
                            "text": text,
                            "metadata": {
                                **base_meta,
                                "page_number": page_number,
                            },
                        }
                    )
            if self.verbose:
                print(f"✅ Successfully loaded: {Path(self.file_path).name}")
            return docs
        except Exception as e:
            if self.raise_on_error:
                raise
            if self.verbose:
                print(f"❌ Error loading PDF: {e}")
            return []


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


class DOCXLoader:
    def __init__(
        self,
        file_path: str,
        file_meta: dict | None = None,
        raise_on_error: bool = False,
        verbose: bool = True,
    ):
        self.file_path = file_path
        self.file_meta = file_meta or {}
        self.raise_on_error = raise_on_error
        self.verbose = verbose

    def _sha256(self) -> str:
        hasher = hashlib.sha256()
        with Path(self.file_path).open("rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
        return hasher.hexdigest()

    def _base_metadata(self) -> dict:
        path = Path(self.file_path).expanduser().resolve()
        stat = path.stat()
        return {
            "source": path.name,
            "file_path": str(path),
            "ext": path.suffix.lower(),
            "file_hash": self.file_meta.get("file_hash", self._sha256()),
            "modified_at": self.file_meta.get(
                "modified_at",
                datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            ),
            "source_type": self.file_meta.get("source_type", "document"),
        }

    def load(self) -> list[dict]:
        docs: list[dict] = []
        try:
            base_meta = self._base_metadata()
            with zipfile.ZipFile(self.file_path) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)

            paragraphs: list[str] = []
            for element in root.iter():
                if _local_name(element.tag) != "p":
                    continue
                texts = [
                    (node.text or "")
                    for node in element.iter()
                    if _local_name(node.tag) == "t" and (node.text or "").strip()
                ]
                paragraph = " ".join(text.strip() for text in texts if text.strip()).strip()
                if paragraph:
                    paragraphs.append(paragraph)

            text = "\n\n".join(paragraphs).strip()
            if not text:
                return []

            docs.append(
                {
                    "text": text,
                    "metadata": {
                        **base_meta,
                        "page_number": 1,
                    },
                }
            )
            if self.verbose:
                print(f"✅ Successfully loaded: {Path(self.file_path).name}")
            return docs
        except Exception:
            if self.raise_on_error:
                raise
            if self.verbose:
                print(f"❌ Error loading DOCX: {Path(self.file_path).name}")
            return []


class XLSXLoader:
    def __init__(
        self,
        file_path: str,
        file_meta: dict | None = None,
        raise_on_error: bool = False,
        verbose: bool = True,
    ):
        self.file_path = file_path
        self.file_meta = file_meta or {}
        self.raise_on_error = raise_on_error
        self.verbose = verbose

    def _sha256(self) -> str:
        hasher = hashlib.sha256()
        with Path(self.file_path).open("rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
        return hasher.hexdigest()

    def _base_metadata(self) -> dict:
        path = Path(self.file_path).expanduser().resolve()
        stat = path.stat()
        return {
            "source": path.name,
            "file_path": str(path),
            "ext": path.suffix.lower(),
            "file_hash": self.file_meta.get("file_hash", self._sha256()),
            "modified_at": self.file_meta.get(
                "modified_at",
                datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            ),
            "source_type": self.file_meta.get("source_type", "document"),
        }

    def _load_shared_strings(self, zf: zipfile.ZipFile) -> list[str]:
        try:
            xml_bytes = zf.read("xl/sharedStrings.xml")
        except KeyError:
            return []

        root = ET.fromstring(xml_bytes)
        values: list[str] = []
        for si in root.iter():
            if _local_name(si.tag) != "si":
                continue
            texts = [
                (node.text or "")
                for node in si.iter()
                if _local_name(node.tag) == "t" and node.text
            ]
            values.append("".join(texts).strip())
        return values

    def _load_sheet_refs(self, zf: zipfile.ZipFile) -> list[tuple[str, str]]:
        workbook = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rels = {}
        for rel in rels_root:
            rel_id = rel.attrib.get("Id")
            target = rel.attrib.get("Target")
            if rel_id and target:
                rels[rel_id] = target.lstrip("/")

        refs: list[tuple[str, str]] = []
        for sheet in workbook.iter():
            if _local_name(sheet.tag) != "sheet":
                continue
            name = sheet.attrib.get("name") or "Sheet"
            rel_id = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = rels.get(rel_id or "", "")
            if target and not target.startswith("xl/"):
                target = f"xl/{target}"
            if target:
                refs.append((name, target))
        return refs

    def _cell_text(self, cell, shared_strings: list[str]) -> str:
        cell_type = cell.attrib.get("t")
        value_node = None
        inline_texts: list[str] = []
        for node in cell:
            name = _local_name(node.tag)
            if name == "v":
                value_node = node
            elif name == "is":
                inline_texts.extend(
                    (child.text or "")
                    for child in node.iter()
                    if _local_name(child.tag) == "t" and child.text
                )

        if inline_texts:
            return "".join(inline_texts).strip()
        if value_node is None or value_node.text is None:
            return ""
        raw = value_node.text.strip()
        if cell_type == "s":
            try:
                return shared_strings[int(raw)]
            except (ValueError, IndexError):
                return ""
        return raw

    def load(self) -> list[dict]:
        docs: list[dict] = []
        try:
            base_meta = self._base_metadata()
            with zipfile.ZipFile(self.file_path) as zf:
                shared_strings = self._load_shared_strings(zf)
                sheet_refs = self._load_sheet_refs(zf)
                for sheet_index, (sheet_name, target) in enumerate(sheet_refs, start=1):
                    try:
                        root = ET.fromstring(zf.read(target))
                    except KeyError:
                        continue

                    rows: list[str] = []
                    for row in root.iter():
                        if _local_name(row.tag) != "row":
                            continue
                        values = [
                            self._cell_text(cell, shared_strings)
                            for cell in row
                            if _local_name(cell.tag) == "c"
                        ]
                        values = [value for value in values if value]
                        if values:
                            rows.append(" | ".join(values))

                    text_lines = [f"sheet: {sheet_name}"]
                    text_lines.extend(f"row {idx}: {row_text}" for idx, row_text in enumerate(rows, start=1))
                    text = "\n".join(text_lines).strip()
                    if not text or len(text_lines) == 1:
                        continue

                    docs.append(
                        {
                            "text": text,
                            "metadata": {
                                **base_meta,
                                "page_number": sheet_index,
                                "sheet_name": sheet_name,
                            },
                        }
                    )

            if self.verbose:
                print(f"✅ Successfully loaded: {Path(self.file_path).name}")
            return docs
        except Exception:
            if self.raise_on_error:
                raise
            if self.verbose:
                print(f"❌ Error loading XLSX: {Path(self.file_path).name}")
            return []


# 테스트 코드 (이 파일만 실행했을 때 작동)
if __name__ == "__main__":
    test_files = list(config.RAW_DOCS_DIR.glob("*.pdf")) if config.RAW_DOCS_DIR.exists() else []
    if test_files:
        loader = PDFLoader(str(test_files[0]))
        docs = loader.load()
        preview = docs[0]["text"][:100] if docs else ""
        print(f"📄 미리보기 (100자): {preview}...")
    else:
        print("⚠️ data/raw_docs 폴더에 PDF 파일을 넣어주세요!")
