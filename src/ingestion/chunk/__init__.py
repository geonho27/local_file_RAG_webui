from src.core import config
from .code_chunking import CodeChunker
from .fixed_chunking import FixedChunker
from .recursive_chunking import RecursiveChunker
from .semantic_chunking import SemanticChunker
from .agentic_chunking import AgenticChunker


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

DOCUMENT_SEMANTIC_EXTENSIONS = {".pdf"}
DOCUMENT_RECURSIVE_EXTENSIONS = {".md", ".txt"}


class SourceAwareChunker:
    """Route documents by source type and extension."""

    def __init__(
        self,
        code_chunker,
        fixed_document_chunker,
        recursive_document_chunker,
        semantic_document_chunker,
        default_document_chunker,
        short_text_chars: int,
    ):
        self.code_chunker = code_chunker
        self.fixed_document_chunker = fixed_document_chunker
        self.recursive_document_chunker = recursive_document_chunker
        self.semantic_document_chunker = semantic_document_chunker
        self.default_document_chunker = default_document_chunker
        self.short_text_chars = max(0, int(short_text_chars))

    def split(self, documents: list[dict]) -> list[dict]:
        chunks: list[dict] = []
        for doc in documents:
            metadata = doc.get("metadata", {})
            if self._is_code(metadata):
                target = self.code_chunker
            else:
                target = self._select_document_chunker(doc)
            chunks.extend(target.split([doc]))
        return chunks

    @staticmethod
    def _is_code(metadata: dict) -> bool:
        if metadata.get("source_type") == "code":
            return True
        ext = (metadata.get("ext") or "").lower()
        return ext in CODE_EXTENSIONS

    def _select_document_chunker(self, doc: dict):
        text = (doc.get("text") or "").strip()
        if text and len(text) <= self.short_text_chars:
            return self.fixed_document_chunker

        metadata = doc.get("metadata", {})
        ext = (metadata.get("ext") or "").lower()
        if ext in DOCUMENT_SEMANTIC_EXTENSIONS:
            return self.semantic_document_chunker
        if ext in DOCUMENT_RECURSIVE_EXTENSIONS:
            return self.recursive_document_chunker
        return self.default_document_chunker


def _build_code_chunker():
    return CodeChunker(
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
        code_chunk_max_lines=config.CODE_CHUNK_MAX_LINES,
        code_chunk_overlap_lines=config.CODE_CHUNK_OVERLAP_LINES,
        code_max_symbol_lines=config.CODE_MAX_SYMBOL_LINES,
    )


def _build_fixed_document_chunker():
    return FixedChunker(config.CHUNK_SIZE, config.CHUNK_OVERLAP)


def _build_recursive_document_chunker():
    return RecursiveChunker(config.CHUNK_SIZE, config.CHUNK_OVERLAP)


def _build_semantic_document_chunker():
    return SemanticChunker(
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
        similarity_threshold=config.DOC_SEMANTIC_SIM_THRESHOLD,
        min_chunk_chars=config.DOC_SEMANTIC_MIN_CHARS,
        min_sentences=config.DOC_SEMANTIC_MIN_SENTENCES,
    )


def _build_document_chunker(strategy: str):
    if strategy == "fixed":
        return _build_fixed_document_chunker()
    if strategy == "recursive":
        return _build_recursive_document_chunker()
    if strategy == "semantic":
        return _build_semantic_document_chunker()

    raise ValueError(f"Unsupported document chunking strategy: {strategy}")


def get_chunker():
    strategy = config.CHUNKING_STRATEGY

    if strategy == "fixed":
        return FixedChunker(config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    if strategy == "code":
        return SourceAwareChunker(
            code_chunker=_build_code_chunker(),
            fixed_document_chunker=_build_fixed_document_chunker(),
            recursive_document_chunker=_build_recursive_document_chunker(),
            semantic_document_chunker=_build_semantic_document_chunker(),
            default_document_chunker=_build_document_chunker(config.DOC_CHUNKING_STRATEGY),
            short_text_chars=config.DOC_SHORT_TEXT_CHARS,
        )
    if strategy == "recursive":
        return RecursiveChunker(config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    if strategy == "semantic":
        return _build_semantic_document_chunker()
    if strategy == "agentic":
        return AgenticChunker(config.CHUNK_SIZE, config.CHUNK_OVERLAP)

    raise ValueError(f"Unknown chunking strategy: {strategy}")
