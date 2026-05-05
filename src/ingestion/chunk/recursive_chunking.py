from .base import BaseChunker


class RecursiveChunker(BaseChunker):
    """문서 소스를 위한 계층형 텍스트 청커.

    전략:
    1) 큰 구분자(헤더/문단/줄바꿈)부터 먼저 분할
    2) 아직 길면 더 작은 구분자(문장/공백)로 재귀 분할
    3) 어떤 구분자도 동작하지 않으면 고정 길이 문자 윈도우로 강제 분할
    4) 이전 청크의 일부를 다음 청크 시작에 겹쳐서(overlap) 문맥 유지
    """

    # Ordered from coarse to fine.
    SEPARATORS = (
        "\n# ",
        "\n## ",
        "\n### ",
        "\n#### ",
        "\n\n",
        "\n",
        ". ",
        "? ",
        "! ",
        "; ",
        ", ",
        " ",
    )

    def split(self, documents: list[dict]) -> list[dict]:
        chunks: list[dict] = []
        for doc in documents:
            text = doc.get("text", "")
            metadata = doc.get("metadata", {})
            if not text or not text.strip():
                continue

            spans = self._split_spans(text, 0, len(text), separator_index=0)
            spans = self._apply_overlap(spans)

            chunk_index = 0
            for start, end in spans:
                chunk_text = text[start:end].strip()
                if not chunk_text:
                    continue

                chunk_meta = self._prepare_metadata(metadata, chunk_index)
                chunk_meta.update(
                    {
                        "chunk_method": "recursive",
                        "char_start": start,
                        "char_end": end,
                    }
                )
                chunks.append({"text": chunk_text, "metadata": chunk_meta})
                chunk_index += 1
        return chunks

    def _split_spans(
        self,
        text: str,
        start: int,
        end: int,
        separator_index: int,
    ) -> list[tuple[int, int]]:
        if end - start <= self.chunk_size:
            return [(start, end)]

        if separator_index >= len(self.SEPARATORS):
            return self._hard_split(start, end)

        separator = self.SEPARATORS[separator_index]
        split_points = self._find_split_points(text, start, end, separator)
        if not split_points:
            return self._split_spans(text, start, end, separator_index + 1)

        units: list[tuple[int, int]] = []
        cursor = start
        for point in split_points:
            if point > cursor:
                units.append((cursor, point))
                cursor = point
        if cursor < end:
            units.append((cursor, end))

        if len(units) <= 1:
            return self._split_spans(text, start, end, separator_index + 1)

        merged: list[tuple[int, int]] = []
        current_start, current_end = units[0]
        for unit_start, unit_end in units[1:]:
            if unit_end - current_start <= self.chunk_size:
                current_end = unit_end
                continue

            merged.extend(
                self._finalize_span(
                    text=text,
                    start=current_start,
                    end=current_end,
                    next_separator_index=separator_index + 1,
                )
            )
            current_start, current_end = unit_start, unit_end

        merged.extend(
            self._finalize_span(
                text=text,
                start=current_start,
                end=current_end,
                next_separator_index=separator_index + 1,
            )
        )
        return merged

    def _finalize_span(
        self,
        text: str,
        start: int,
        end: int,
        next_separator_index: int,
    ) -> list[tuple[int, int]]:
        if end - start <= self.chunk_size:
            return [(start, end)]
        return self._split_spans(text, start, end, next_separator_index)

    def _find_split_points(self, text: str, start: int, end: int, separator: str) -> list[int]:
        points: list[int] = []
        cursor = start
        sep_len = len(separator)

        while True:
            idx = text.find(separator, cursor, end)
            if idx == -1:
                break
            cut = idx + sep_len
            if cut > start and cut < end:
                points.append(cut)
            cursor = idx + max(1, sep_len)

        return points

    def _hard_split(self, start: int, end: int) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        cursor = start
        while cursor < end:
            next_end = min(end, cursor + self.chunk_size)
            spans.append((cursor, next_end))
            cursor = next_end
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
