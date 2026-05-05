from .base import BaseChunker


class AgenticChunker(BaseChunker):
    def split(self, documents: list[dict]) -> list[dict]:
        raise NotImplementedError("AgenticChunker is not implemented yet.")
