import re

import numpy as np

from .base import BaseChunker
from .recursive_chunking import RecursiveChunker


class SemanticChunker(BaseChunker):
    """Semantic sentence grouping chunker for document sources.

    - 문장 임베딩 간 유사도가 급감하는 지점에서 경계 생성
    - 최대 청크 길이(`chunk_size`) 초과 시 강제 분할
    - 의미 분할 실패 시 RecursiveChunker로 안전 fallback
    """

    SENTENCE_BOUNDARY_RE = re.compile(r"(?:\n{2,}|(?<=[.!?])\s+)")

    def __init__(
        self,
        chunk_size: int,
        chunk_overlap: int,
        similarity_threshold: float = 0.55,
        min_chunk_chars: int = 180,
        min_sentences: int = 2,
    ):
        super().__init__(chunk_size, chunk_overlap)
        self.similarity_threshold = float(similarity_threshold)
        self.min_chunk_chars = max(1, int(min_chunk_chars))
        self.min_sentences = max(1, int(min_sentences))
        self.recursive_fallback = RecursiveChunker(chunk_size, chunk_overlap)

    def split(self, documents: list[dict]) -> list[dict]:
        chunks: list[dict] = []
        for doc in documents:
            text = doc.get("text", "")
            metadata = doc.get("metadata", {})
            if not text or not text.strip():
                continue

            try:
                doc_chunks = self._split_semantic_document(text, metadata)
            except Exception as exc:  # pragma: no cover - safety fallback path
                doc_chunks = self._fallback_recursive(text, metadata, reason=f"exception:{exc.__class__.__name__}")

            chunks.extend(doc_chunks)
        return chunks

    def _split_semantic_document(self, text: str, metadata: dict) -> list[dict]:
        sentence_spans = self._sentence_spans(text)
        if len(sentence_spans) < 2:
            return self._fallback_recursive(text, metadata, reason="insufficient_sentences")

        sentence_texts = [self._normalize_sentence(text[start:end]) for start, end in sentence_spans]
        if len([value for value in sentence_texts if value]) < 2:
            return self._fallback_recursive(text, metadata, reason="empty_sentences")

        embeddings = self._encode_sentences(sentence_texts)
        if embeddings.shape[0] < 2:
            return self._fallback_recursive(text, metadata, reason="embedding_short")

        similarities = self._adjacent_similarities(embeddings)
        grouped_spans = self._semantic_group_spans(sentence_spans, similarities)
        grouped_spans = self._apply_overlap(grouped_spans)

        chunks: list[dict] = []
        chunk_index = 0
        for start, end in grouped_spans:
            chunk_text = text[start:end].strip()
            if not chunk_text:
                continue

            sentence_count = self._count_sentences_in_span(sentence_spans, start, end)
            mean_similarity = self._mean_similarity_in_span(sentence_spans, similarities, start, end)

            chunk_meta = self._prepare_metadata(metadata, chunk_index)
            chunk_meta.update(
                {
                    "chunk_method": "semantic",
                    "char_start": start,
                    "char_end": end,
                    "sentence_count": sentence_count,
                    "semantic_score_mean": mean_similarity,
                }
            )
            chunks.append({"text": chunk_text, "metadata": chunk_meta})
            chunk_index += 1

        if not chunks:
            return self._fallback_recursive(text, metadata, reason="empty_semantic_chunks")
        return chunks

    def _sentence_spans(self, text: str) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        start = 0

        for match in self.SENTENCE_BOUNDARY_RE.finditer(text):
            end = match.end()
            if end > start:
                spans.append((start, end))
            start = end

        if start < len(text):
            spans.append((start, len(text)))

        cleaned: list[tuple[int, int]] = []
        for s, e in spans:
            if text[s:e].strip():
                cleaned.append((s, e))
        return cleaned

    @staticmethod
    def _normalize_sentence(sentence: str) -> str:
        return " ".join(sentence.split())

    @staticmethod
    def _adjacent_similarities(embeddings: np.ndarray) -> list[float]:
        similarities: list[float] = []
        for idx in range(embeddings.shape[0] - 1):
            sim = float(np.dot(embeddings[idx], embeddings[idx + 1]))
            similarities.append(sim)
        return similarities

    def _semantic_group_spans(
        self,
        sentence_spans: list[tuple[int, int]],
        similarities: list[float],
    ) -> list[tuple[int, int]]:
        if not sentence_spans:
            return []

        ranges: list[tuple[int, int]] = []
        group_start = 0
        sentence_count = 1

        for idx in range(1, len(sentence_spans)):
            span_start = sentence_spans[group_start][0]
            next_end = sentence_spans[idx][1]
            projected_len = next_end - span_start
            current_sim = similarities[idx - 1] if idx - 1 < len(similarities) else 1.0

            enough_context = (
                projected_len >= self.min_chunk_chars
                or sentence_count >= self.min_sentences
            )
            should_break = False

            if projected_len > self.chunk_size:
                should_break = True
            elif enough_context and current_sim < self.similarity_threshold:
                should_break = True

            if should_break:
                ranges.extend(
                    self._split_oversized_span(
                        start=sentence_spans[group_start][0],
                        end=sentence_spans[idx - 1][1],
                    )
                )
                group_start = idx
                sentence_count = 1
            else:
                sentence_count += 1

        ranges.extend(
            self._split_oversized_span(
                start=sentence_spans[group_start][0],
                end=sentence_spans[-1][1],
            )
        )
        return ranges

    def _split_oversized_span(self, start: int, end: int) -> list[tuple[int, int]]:
        if end - start <= self.chunk_size:
            return [(start, end)]

        spans: list[tuple[int, int]] = []
        cursor = start
        step = max(1, self.chunk_size - self.chunk_overlap)
        while cursor < end:
            next_end = min(end, cursor + self.chunk_size)
            spans.append((cursor, next_end))
            if next_end == end:
                break
            cursor += step
        return spans

    def _apply_overlap(self, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
        if not spans or self.chunk_overlap <= 0:
            return spans

        overlapped: list[tuple[int, int]] = [spans[0]]
        for start, end in spans[1:]:
            new_start = max(0, start - self.chunk_overlap)
            if new_start >= end:
                new_start = start

            candidate = (new_start, end)
            if candidate != overlapped[-1]:
                overlapped.append(candidate)

        return overlapped

    @staticmethod
    def _count_sentences_in_span(
        sentence_spans: list[tuple[int, int]],
        start: int,
        end: int,
    ) -> int:
        return sum(1 for s, e in sentence_spans if s < end and e > start)

    @staticmethod
    def _mean_similarity_in_span(
        sentence_spans: list[tuple[int, int]],
        similarities: list[float],
        start: int,
        end: int,
    ) -> float | None:
        covered_indices: list[int] = []
        for idx in range(len(sentence_spans) - 1):
            left = sentence_spans[idx]
            right = sentence_spans[idx + 1]
            if left[0] < end and right[1] > start:
                covered_indices.append(idx)

        if not covered_indices:
            return None

        values = [similarities[idx] for idx in covered_indices if idx < len(similarities)]
        if not values:
            return None
        return round(float(np.mean(values)), 6)

    def _fallback_recursive(self, text: str, metadata: dict, reason: str) -> list[dict]:
        base_doc = {"text": text, "metadata": metadata}
        chunks = self.recursive_fallback.split([base_doc])
        for chunk in chunks:
            chunk_meta = chunk.get("metadata", {})
            chunk_meta["chunk_method"] = "semantic_fallback_recursive"
            chunk_meta["semantic_fallback_reason"] = reason
        return chunks

    def _encode_sentences(self, sentence_texts: list[str]) -> np.ndarray:
        # Lazy import to avoid model init overhead when semantic chunking is not used.
        from src.core import config
        from src.core.m4_engine import m4_engine

        dense = m4_engine.model.encode(
            sentence_texts,
            normalize_embeddings=True,
            batch_size=max(1, int(config.EMBED_BATCH_SIZE)),
            show_progress_bar=False,
        )
        return np.asarray(dense, dtype=np.float32)
