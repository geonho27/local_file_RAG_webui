import ast
from pathlib import Path

from .base import BaseChunker


CODE_EXTENSIONS = {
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


class CodeChunker(BaseChunker):
    """Code-aware chunker.

    - Python: AST 기반 심볼(함수/클래스) 우선 분할
    - 과대 심볼: 라인 윈도우 재분할
    - 파싱 실패/비Python 코드: 라인 윈도우 fallback
    - 문서 타입(source_type=document): fixed 방식 fallback
    """

    def __init__(
        self,
        chunk_size: int,
        chunk_overlap: int,
        code_chunk_max_lines: int,
        code_chunk_overlap_lines: int,
        code_max_symbol_lines: int,
    ):
        super().__init__(chunk_size, chunk_overlap)
        self.code_chunk_max_lines = max(1, int(code_chunk_max_lines))
        self.code_chunk_overlap_lines = max(0, int(code_chunk_overlap_lines))
        self.code_max_symbol_lines = max(1, int(code_max_symbol_lines))

    def split(self, documents: list[dict]) -> list[dict]:
        chunks: list[dict] = []
        for doc in documents:
            text = doc.get("text", "")
            metadata = doc.get("metadata", {})
            if not text:
                continue

            if self._is_code_document(metadata):
                chunks.extend(self._split_code_document(text, metadata))
            else:
                chunks.extend(self._split_fixed_document(text, metadata))
        return chunks

    def _is_code_document(self, metadata: dict) -> bool:
        if metadata.get("source_type") == "code":
            return True

        ext = (metadata.get("ext") or "").lower()
        if not ext:
            ext = Path(metadata.get("file_path", "")).suffix.lower()
        return ext in CODE_EXTENSIONS

    def _split_fixed_document(self, text: str, metadata: dict) -> list[dict]:
        chunks: list[dict] = []
        step = self.chunk_size - self.chunk_overlap
        if step <= 0:
            step = self.chunk_size

        chunk_index = 0
        for start in range(0, len(text), step):
            chunk_text = text[start : start + self.chunk_size]
            if not chunk_text.strip():
                continue

            chunk_meta = self._prepare_metadata(metadata, chunk_index)
            chunk_meta["chunk_method"] = "fixed"
            chunks.append({"text": chunk_text, "metadata": chunk_meta})
            chunk_index += 1
        return chunks

    def _split_code_document(self, text: str, metadata: dict) -> list[dict]:
        ext = (metadata.get("ext") or "").lower()
        if not ext:
            ext = Path(metadata.get("file_path", "")).suffix.lower()

        if ext == ".py":
            try:
                return self._split_python_ast(text, metadata, ext)
            except Exception:
                # 파싱 실패 시 라인 윈도우 fallback
                pass

        lines = text.splitlines()
        chunks, _ = self._line_window_chunks(
            lines=lines,
            base_metadata=metadata,
            initial_chunk_index=0,
            start_line=1,
            ext=ext,
            symbol_type="module",
            symbol_name=None,
            parent_symbol=None,
            chunk_method="line_window",
        )
        return chunks

    def _split_python_ast(self, text: str, metadata: dict, ext: str) -> list[dict]:
        lines = text.splitlines()
        tree = ast.parse(text)

        symbols: list[dict] = []
        for node in tree.body:
            symbol = self._symbol_from_node(node)
            if symbol:
                symbols.append(symbol)
        symbols.sort(key=lambda item: (item["start_line"], item["end_line"]))

        if not symbols:
            chunks, _ = self._line_window_chunks(
                lines=lines,
                base_metadata=metadata,
                initial_chunk_index=0,
                start_line=1,
                ext=ext,
                symbol_type="module",
                symbol_name=None,
                parent_symbol=None,
                chunk_method="line_window",
            )
            return chunks

        chunks: list[dict] = []
        chunk_index = 0
        cursor = 1
        total_lines = len(lines)

        for symbol in symbols:
            start_line = max(1, min(total_lines or 1, symbol["start_line"]))
            end_line = max(start_line, min(total_lines or start_line, symbol["end_line"]))

            # 심볼 이전 영역(import/global 등)
            if start_line > cursor and total_lines:
                pre_lines = lines[cursor - 1 : start_line - 1]
                pre_chunks, chunk_index = self._line_window_chunks(
                    lines=pre_lines,
                    base_metadata=metadata,
                    initial_chunk_index=chunk_index,
                    start_line=cursor,
                    ext=ext,
                    symbol_type="module",
                    symbol_name=None,
                    parent_symbol=None,
                    chunk_method="line_window",
                )
                chunks.extend(pre_chunks)

            symbol_lines = lines[start_line - 1 : end_line]
            symbol_line_count = (end_line - start_line) + 1

            if symbol_line_count > self.code_max_symbol_lines:
                oversized_chunks, chunk_index = self._line_window_chunks(
                    lines=symbol_lines,
                    base_metadata=metadata,
                    initial_chunk_index=chunk_index,
                    start_line=start_line,
                    ext=ext,
                    symbol_type=symbol["symbol_type"],
                    symbol_name=symbol["symbol_name"],
                    parent_symbol=symbol["parent_symbol"],
                    chunk_method="ast_line_window",
                )
                chunks.extend(oversized_chunks)
            else:
                chunk_text = "\n".join(symbol_lines).strip()
                if chunk_text:
                    chunk_meta = self._prepare_metadata(metadata, chunk_index)
                    chunk_meta.update(
                        {
                            "ext": ext,
                            "symbol_type": symbol["symbol_type"],
                            "symbol_name": symbol["symbol_name"],
                            "parent_symbol": symbol["parent_symbol"],
                            "start_line": start_line,
                            "end_line": end_line,
                            "chunk_method": "ast_symbol",
                        }
                    )
                    chunks.append({"text": chunk_text, "metadata": chunk_meta})
                    chunk_index += 1

            cursor = max(cursor, end_line + 1)

        if cursor <= total_lines:
            tail_lines = lines[cursor - 1 :]
            tail_chunks, chunk_index = self._line_window_chunks(
                lines=tail_lines,
                base_metadata=metadata,
                initial_chunk_index=chunk_index,
                start_line=cursor,
                ext=ext,
                symbol_type="module",
                symbol_name=None,
                parent_symbol=None,
                chunk_method="line_window",
            )
            chunks.extend(tail_chunks)

        return chunks

    def _line_window_chunks(
        self,
        lines: list[str],
        base_metadata: dict,
        initial_chunk_index: int,
        start_line: int,
        ext: str,
        symbol_type: str | None,
        symbol_name: str | None,
        parent_symbol: str | None,
        chunk_method: str,
    ) -> tuple[list[dict], int]:
        chunks: list[dict] = []
        if not lines:
            return chunks, initial_chunk_index

        overlap = min(self.code_chunk_overlap_lines, max(0, self.code_chunk_max_lines - 1))
        step = max(1, self.code_chunk_max_lines - overlap)

        chunk_index = initial_chunk_index
        for offset in range(0, len(lines), step):
            window = lines[offset : offset + self.code_chunk_max_lines]
            chunk_text = "\n".join(window).strip()
            if not chunk_text:
                continue

            s_line = start_line + offset
            e_line = s_line + len(window) - 1

            chunk_meta = self._prepare_metadata(base_metadata, chunk_index)
            chunk_meta.update(
                {
                    "ext": ext,
                    "symbol_type": symbol_type,
                    "symbol_name": symbol_name,
                    "parent_symbol": parent_symbol,
                    "start_line": s_line,
                    "end_line": e_line,
                    "chunk_method": chunk_method,
                }
            )
            chunks.append({"text": chunk_text, "metadata": chunk_meta})
            chunk_index += 1

        return chunks, chunk_index

    def _symbol_from_node(self, node) -> dict | None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return {
                "symbol_type": "function",
                "symbol_name": node.name,
                "parent_symbol": None,
                "start_line": self._node_start_line(node),
                "end_line": getattr(node, "end_lineno", node.lineno),
            }

        if isinstance(node, ast.ClassDef):
            return {
                "symbol_type": "class",
                "symbol_name": node.name,
                "parent_symbol": None,
                "start_line": self._node_start_line(node),
                "end_line": getattr(node, "end_lineno", node.lineno),
            }

        return None

    @staticmethod
    def _node_start_line(node) -> int:
        start = getattr(node, "lineno", 1)
        decorators = getattr(node, "decorator_list", []) or []
        for dec in decorators:
            dec_line = getattr(dec, "lineno", start)
            if dec_line < start:
                start = dec_line
        return start
