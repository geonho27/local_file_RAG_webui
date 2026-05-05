from .base import BaseChunker


class FixedChunker(BaseChunker):
    def split(self, documents: list[dict]) -> list[dict]:
        chunks: list[dict] = []
        step = self.chunk_size - self.chunk_overlap
        if step <= 0:
            step = self.chunk_size

        for doc in documents:
            text = doc.get("text", "")
            metadata = doc.get("metadata", {})
            if not text:
                continue

            chunk_index = 0
            for start in range(0, len(text), step):
                chunk_text = text[start : start + self.chunk_size]
                if not chunk_text:
                    continue
                chunk_meta = self._prepare_metadata(metadata, chunk_index)
                chunk_meta["chunk_method"] = "fixed"
                chunk_meta["char_start"] = start
                chunk_meta["char_end"] = start + len(chunk_text)
                chunks.append({"text": chunk_text, "metadata": chunk_meta})
                chunk_index += 1

        return chunks
