from abc import ABC, abstractmethod
from datetime import datetime

class BaseChunker(ABC):
    def __init__(self, chunk_size: int, chunk_overlap: int):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    @abstractmethod
    def split(self, documents: list[dict]) -> list[dict]:
        """
        Input: [{"text": "...", "metadata": {...}}, ...]
        Output: [{"text": "쪼개진텍스트", "metadata": {기존메타 + 청크메타}}, ...]
        """
        pass

    def _prepare_metadata(self, base_metadata: dict, index: int) -> dict:
        """공통 메타데이터 처리 로직"""
        metadata = base_metadata.copy()
        metadata["chunk_index"] = index
        metadata["indexed_at"] = datetime.now().isoformat()
        return metadata