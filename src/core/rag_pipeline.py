import json
import math
import re
import unicodedata
from pathlib import Path

from src.core import config
from src.ingestion.file_loader import load_documents_from_file_record
from src.llm import OllamaClient
from src.search import HybridSearchEngine
from src.vectorstore.qdrant_store import QdrantStore


class RagPipeline:
    _MIN_CANDIDATES = 24
    _CANDIDATE_MULTIPLIER = 6
    _MAX_CHUNKS_PER_FILE = 2
    _MAX_TOP_FILE_LOADS = 8
    _MAX_TOP_PAGES_PER_FILE = 2
    _MAX_FILE_RERANK_FILES = 6
    _MAX_FILE_RERANK_SNIPPET_CHARS = 220
    _TIME_PATTERN_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
    _DATE_PATTERN_RE = re.compile(r"\d{4}\s*[년/\-.]\s*\d{1,2}\s*[월/\-.]\s*\d{1,2}")
    _NUMBER_PATTERN_RE = re.compile(r"\b\d+(?:[.,]\d+)?\b")
    _LATIN_NAME_PATTERN_RE = re.compile(r"\b[A-Z][A-Z]+(?:\s+[A-Z][A-Z]+){1,2}\b")
    _ALLOWED_QUERY_PLAN_INTENTS = {"ask_info", "find_file", "summarize", "compare", "unknown"}
    _ALLOWED_QUERY_PLAN_SLOTS = {
        "time",
        "date",
        "person",
        "place",
        "amount",
        "organization",
        "file",
        "schedule",
        "procedure",
        "code",
    }
    _MAX_QUERY_PLAN_SEARCHES = 3
    _QUERY_STOPWORDS = {
        "알려줘",
        "알려주세요",
        "알려",
        "해줘",
        "해주세요",
        "요약",
        "정리",
        "설명",
        "관련",
        "대해",
        "어떤",
        "어떻게",
        "무엇",
        "뭐",
        "좀",
        "있는지",
        "있나요",
        "인가요",
        "하는지",
        "되는지",
        "있는가",
        "문서",
        "파일",
        "내용",
        "검색",
        "검색해",
        "검색해줘",
        "검색합니다",
        "찾습니다",
        "찾아줘",
        "찾아주세요",
        "찾아보",
        "찾아보고",
        "찾아봅니다",
        "보고",
        "우리",
        "전에",
        "있던",
        "찾고",
        "찾기",
        "찾고싶",
        "찾고싶은",
        "찾고싶은데",
        "싶은",
        "싶은데",
    }
    _TRAILING_PARTICLES = (
        "으로",
        "에서",
        "에게",
        "까지",
        "부터",
        "처럼",
        "은",
        "는",
        "이",
        "가",
        "을",
        "를",
        "의",
        "에",
        "와",
        "과",
        "로",
        "도",
        "만",
    )
    _QUESTION_ENDINGS = (
        "인가요",
        "인지요",
        "일까요",
        "을까요",
        "ㄹ까요",
        "인가",
        "인지",
        "일까",
        "을까",
        "ㄹ까",
        "나요",
        "까요",
        "한가요",
        "한가",
        "는가요",
        "는가",
        "되나요",
        "되는지",
        "됐나요",
    )

    def __init__(
        self,
        search_engine: HybridSearchEngine | None = None,
        llm_client: OllamaClient | None = None,
        file_search_engine: HybridSearchEngine | None = None,
    ):
        self._store = None
        if search_engine is None or file_search_engine is None:
            self._store = QdrantStore()
        self.search_engine = search_engine or HybridSearchEngine(
            repository=self._store.repository,
        )
        self.file_search_engine = file_search_engine or HybridSearchEngine(
            repository=self._store.file_repository,
        )
        self.llm_client = llm_client or OllamaClient()

    def answer(
        self,
        query: str,
        top_k: int = 5,
        metadata_filter: dict | None = None,
    ) -> dict:
        query_terms = self._extract_query_terms(query)
        query_plan = self._build_query_plan(query, query_terms)
        search_terms = list(query_terms)
        semantic_query = self._build_semantic_retrieval_query(query, query_terms, query_plan)
        candidate_k = max(top_k * self._CANDIDATE_MULTIPLIER, self._MIN_CANDIDATES)
        file_results = self._collect_file_profile_results(
            query=query,
            query_terms=search_terms,
            semantic_query=semantic_query,
            metadata_filter=metadata_filter,
        )
        file_profile_paths = self._preferred_file_paths_from_results(file_results, limit=4)

        results = self._collect_candidate_results(
            query=query,
            query_terms=search_terms,
            candidate_k=candidate_k,
            metadata_filter=metadata_filter,
            query_plan=query_plan,
            semantic_query=semantic_query,
        )
        results = self._filter_candidate_results(results, metadata_filter=metadata_filter)
        term_weights = self._build_term_weights(search_terms, results)
        preferred_file_paths = self._merge_preferred_file_paths(file_results, results)
        results = self._merge_results(
            results,
            self._load_top_result_file_results(
                results=results,
                file_results=file_results,
                query_terms=search_terms,
                term_weights=term_weights,
                metadata_filter=metadata_filter,
                query_plan=query_plan,
                preferred_file_paths=preferred_file_paths,
                file_profile_paths=file_profile_paths,
            ),
        )

        selected_results = self._select_context_results(
            query_terms=search_terms,
            results=results,
            top_k=top_k,
            term_weights=term_weights,
            query_plan=query_plan,
            preferred_file_paths=preferred_file_paths,
            file_profile_paths=file_profile_paths,
        )
        selected_results = self._prune_selected_results(
            results=selected_results,
            query_plan=query_plan,
        )
        response = self._build_answer(
            query=query,
            query_terms=search_terms,
            selected_results=selected_results,
            query_plan=query_plan,
        )

        return {
            "answer": response,
            "results": selected_results,
            "query_plan": query_plan,
        }

    @classmethod
    def _prune_selected_results(
        cls,
        results: list[dict],
        query_plan: dict | None = None,
    ) -> list[dict]:
        if len(results) <= 2:
            return results

        intent = str((query_plan or {}).get("intent") or "ask_info")
        answer_slots = set((query_plan or {}).get("answer_slots") or [])
        if intent not in {"find_file", "ask_info"}:
            return results
        if intent == "ask_info" and not (answer_slots & {"time", "date", "person", "file", "schedule"}):
            return results

        top_payload = dict(results[0].get("payload", {}))
        top_file_path = str(top_payload.get("file_path", "") or "")
        if not top_file_path:
            return results

        same_file = [
            item
            for item in results
            if str(item.get("payload", {}).get("file_path", "") or "") == top_file_path
        ]
        if len(same_file) < 2:
            return results
        return same_file

    def _build_answer(
        self,
        query: str,
        query_terms: list[str],
        selected_results: list[dict],
        query_plan: dict | None = None,
    ) -> str:
        structured = self._build_structured_answer(
            query_terms=query_terms,
            results=selected_results,
            query_plan=query_plan,
        )
        if structured:
            return structured

        context = self._build_context(selected_results)
        prompt = self._build_prompt(query, context, query_plan=query_plan)
        return self.llm_client.generate(prompt)

    @classmethod
    def _build_structured_answer(
        cls,
        query_terms: list[str],
        results: list[dict],
        query_plan: dict | None = None,
    ) -> str | None:
        if not results:
            return None

        intent = str((query_plan or {}).get("intent") or "ask_info")
        answer_slots = set((query_plan or {}).get("answer_slots") or [])
        if intent != "find_file" and "file" not in answer_slots:
            return cls._build_slot_structured_answer(
                query_terms=query_terms,
                results=results,
                answer_slots=answer_slots,
            )

        top_payload = dict(results[0].get("payload", {}))
        top_file_path = str(top_payload.get("file_path", "") or "")
        if not top_file_path:
            return None

        top_file_results = [
            item
            for item in results
            if str(item.get("payload", {}).get("file_path", "") or "") == top_file_path
        ]
        if not top_file_results:
            return None

        file_name = str(top_payload.get("source") or Path(top_file_path).name)
        page_labels: list[str] = []
        detail_lines: list[str] = []
        seen_pages: set[int] = set()
        seen_snippets: set[str] = set()

        for item in top_file_results:
            payload = dict(item.get("payload", {}))
            page_number = cls._safe_page_number(payload.get("page_number"))
            if page_number > 0 and page_number not in seen_pages:
                seen_pages.add(page_number)
                page_labels.append(str(page_number))

            snippet = cls._extract_highlight_snippet(
                text=str(payload.get("text", "") or ""),
                query_terms=query_terms,
                answer_slots=answer_slots,
            )
            if not snippet or snippet in seen_snippets:
                continue
            seen_snippets.add(snippet)

            if page_number > 0:
                detail_lines.append(f"page {page_number}: {snippet}")
            else:
                detail_lines.append(snippet)

            if len(detail_lines) >= 2:
                break

        lines = [f"가장 관련 높은 파일은 {file_name}입니다."]
        if detail_lines:
            lines.append("확인된 핵심 정보:")
            lines.extend(f"- {line}" for line in detail_lines)

        if page_labels:
            page_text = ", ".join(page_labels)
            lines.append(f"근거: {file_name} page {page_text}")
        else:
            lines.append(f"근거: {file_name}")

        return "\n".join(lines)

    @classmethod
    def _build_slot_structured_answer(
        cls,
        query_terms: list[str],
        results: list[dict],
        answer_slots: set[str],
    ) -> str | None:
        supported_slots = {"time", "date", "person"}
        target_slots = [slot for slot in ("time", "date", "person") if slot in answer_slots]
        if not target_slots:
            return None
        if not supported_slots.intersection(answer_slots):
            return None

        top_payload = dict(results[0].get("payload", {}))
        top_file_path = str(top_payload.get("file_path", "") or "")
        if not top_file_path:
            return None

        top_file_results = [
            item
            for item in results
            if str(item.get("payload", {}).get("file_path", "") or "") == top_file_path
        ]
        search_results = top_file_results or results
        slot_evidence = cls._extract_slot_evidence(
            query_terms=query_terms,
            results=search_results,
            target_slots=target_slots,
        )
        if not slot_evidence:
            return None

        file_name = str(top_payload.get("source") or Path(top_file_path).name)
        lines = ["자료에서 확인된 값입니다."]

        label_map = {
            "time": "시간",
            "date": "날짜",
            "person": "이름",
        }
        used_pages: list[str] = []

        for slot in target_slots:
            evidence = slot_evidence.get(slot)
            if evidence is None:
                continue
            lines.append(f"- {label_map.get(slot, slot)}: {evidence['value']}")
            snippet = evidence.get("snippet")
            if snippet:
                lines.append(f"- 근거 문맥: {snippet}")
            page_number = evidence.get("page_number")
            if page_number and str(page_number) not in used_pages:
                used_pages.append(str(page_number))

        if len(lines) <= 1:
            return None

        if used_pages:
            lines.append(f"근거: {file_name} page {', '.join(used_pages)}")
        else:
            lines.append(f"근거: {file_name}")
        return "\n".join(lines)

    @staticmethod
    def _build_context(results: list[dict], max_chars: int = 3200) -> str:
        lines = []
        current = 0
        for idx, item in enumerate(results, start=1):
            payload = item.get("payload", {})
            source = payload.get("source", "unknown")
            page = payload.get("page_number", "?")
            file_name = Path(payload.get("file_path", source)).name
            text = payload.get("text", "").strip().replace("\n", " ")
            snippet = text[:800]
            line = f"[{idx}] source={source} file={file_name} page={page} text={snippet}"
            if current + len(line) > max_chars:
                break
            lines.append(line)
            current += len(line)
        return "\n".join(lines)

    @staticmethod
    def _build_prompt(query: str, context: str, query_plan: dict | None = None) -> str:
        intent = str((query_plan or {}).get("intent") or "ask_info")
        answer_slots = list((query_plan or {}).get("answer_slots") or [])
        extra_rules: list[str] = []
        if intent == "find_file" or "file" in answer_slots:
            extra_rules.append("질문이 파일/문서를 찾는 의도면 가장 관련 높은 source/file을 먼저 말하세요.")
        if answer_slots:
            extra_rules.append(
                "이번 질문에서 우선 찾아야 할 정보 축: " + ", ".join(answer_slots) + "."
            )
        extra_rule_block = ""
        if extra_rules:
            extra_rule_block = "\n7. " + "\n8. ".join(extra_rules)

        return (
            "당신은 로컬 문서 기반 비서입니다. 아래 자료에서 직접 확인되는 내용만 사용하세요.\n"
            "규칙:\n"
            "1. 자료에 없는 내용은 추측하지 말고 '자료에서 확인되지 않습니다.'라고 답하세요.\n"
            "2. 자료에서 직접 확인되는 값이 있으면 첫 문장에서 바로 그 값을 말하세요.\n"
            "3. 질문에서 요구한 항목만 우선 답하세요.\n"
            "4. 질문과 직접 관련 없는 정보는 가능한 한 제외하세요.\n"
            "5. 답을 이미 제시했다면 '자료에서 확인되지 않습니다.' 같은 모순 문장을 덧붙이지 마세요.\n"
            "6. 답변 마지막에는 근거로 사용한 source와 page를 적으세요."
            f"{extra_rule_block}\n\n"
            f"질문: {query}\n\n"
            "자료:\n"
            f"{context}\n\n"
            "답변:"
        )

    @classmethod
    def _extract_highlight_snippet(
        cls,
        text: str,
        query_terms: list[str],
        answer_slots: set[str] | None = None,
        max_chars: int = 140,
    ) -> str:
        compact = re.sub(r"\s+", " ", text).strip()
        if not compact:
            return ""

        slots = answer_slots or set()
        candidates: list[tuple[int, int]] = []

        if "time" in slots or "schedule" in slots or "date" in slots:
            for pattern in (cls._DATE_PATTERN_RE, cls._TIME_PATTERN_RE):
                match = pattern.search(compact)
                if match:
                    candidates.append(match.span())

        lowered = compact.lower()
        for term in sorted(query_terms, key=len, reverse=True):
            index = lowered.find(term.lower())
            if index >= 0:
                candidates.append((index, index + len(term)))

        if candidates:
            start, end = candidates[0]
            left = max(0, start - 42)
            right = min(len(compact), max(end + 88, left + max_chars))
        else:
            left = 0
            right = min(len(compact), max_chars)

        snippet = compact[left:right].strip()
        if left > 0:
            snippet = "..." + snippet
        if right < len(compact):
            snippet = snippet + "..."
        return snippet

    @classmethod
    def _extract_slot_evidence(
        cls,
        query_terms: list[str],
        results: list[dict],
        target_slots: list[str],
    ) -> dict[str, dict]:
        evidences: dict[str, dict] = {}
        for slot in target_slots:
            best: dict | None = None
            for order, item in enumerate(results):
                payload = dict(item.get("payload", {}))
                text = str(payload.get("text", "") or "")
                page_number = cls._safe_page_number(payload.get("page_number"))
                base_score = float(item.get("score") or 0.0)

                for value, span in cls._extract_slot_values(text, slot):
                    snippet = cls._extract_match_context(text, span)
                    normalized_snippet = cls._normalize_text(snippet)
                    score = base_score
                    score += cls._count_term_hits(query_terms, normalized_snippet) * 0.08
                    if page_number == 1:
                        score += 0.05

                    candidate = {
                        "value": value,
                        "snippet": snippet,
                        "page_number": page_number,
                        "score": score,
                        "order": order,
                    }
                    if best is None or (candidate["score"], -candidate["order"]) > (
                        best["score"],
                        -best["order"],
                    ):
                        best = candidate

            if best is not None:
                best.pop("score", None)
                best.pop("order", None)
                evidences[slot] = best

        return evidences

    @classmethod
    def _extract_slot_values(cls, text: str, slot: str) -> list[tuple[str, tuple[int, int]]]:
        if not text:
            return []

        if slot == "time":
            return [
                (match.group(0), match.span())
                for match in cls._TIME_PATTERN_RE.finditer(text)
            ]
        if slot == "date":
            return [
                (re.sub(r"\s+", " ", match.group(0)).strip(), match.span())
                for match in cls._DATE_PATTERN_RE.finditer(text)
            ]
        if slot == "person":
            return [
                (re.sub(r"\s+", " ", match.group(0)).strip(), match.span())
                for match in cls._LATIN_NAME_PATTERN_RE.finditer(text)
            ]
        return []

    @staticmethod
    def _extract_match_context(text: str, span: tuple[int, int], max_chars: int = 140) -> str:
        raw = text or ""
        if not raw.strip():
            return ""

        start, end = span
        left = max(0, start - 64)
        right = min(len(raw), max(end + 120, left + max_chars))
        snippet = re.sub(r"\s+", " ", raw[left:right]).strip()
        if left > 0:
            snippet = "..." + snippet
        if right < len(raw):
            snippet = snippet + "..."
        return snippet

    @classmethod
    def _select_context_results(
        cls,
        query_terms: list[str],
        results: list[dict],
        top_k: int,
        term_weights: dict[str, float] | None = None,
        query_plan: dict | None = None,
        preferred_file_paths: list[str] | None = None,
        file_profile_paths: list[str] | None = None,
    ) -> list[dict]:
        if not results:
            return []
        if not query_terms:
            return results[:top_k]

        groups: dict[str, list[dict]] = {}
        file_scores: dict[str, float] = {}
        preferred_ranks = {
            file_path: idx
            for idx, file_path in enumerate(preferred_file_paths or [])
        }
        file_profile_ranks = {
            file_path: idx
            for idx, file_path in enumerate(file_profile_paths or [])
        }
        intent = str((query_plan or {}).get("intent") or "ask_info")

        for order, item in enumerate(results):
            payload = item.get("payload", {})
            file_path = str(payload.get("file_path", "") or "")
            source = str(payload.get("source", "") or "")
            text = str(payload.get("text", "") or "")
            page_number = cls._safe_page_number(payload.get("page_number"))

            source_blob = cls._normalize_text(" ".join([source, Path(file_path).name, file_path]))
            text_blob = cls._normalize_text(text)

            source_hits = cls._count_term_hits(query_terms, source_blob)
            text_hits = cls._count_term_hits(query_terms, text_blob)
            weighted_source_hits = cls._weighted_term_hits(query_terms, term_weights, source_blob)
            weighted_text_hits = cls._weighted_term_hits(query_terms, term_weights, text_blob)
            phrase_hits = cls._count_phrase_hits(query_terms, text_blob)
            semantic_source_hits = cls._count_semantic_phrase_hits(query_plan, source_blob)
            semantic_text_hits = cls._count_semantic_phrase_hits(query_plan, text_blob)
            slot_signal = cls._score_answer_slot_signals(text_blob, query_plan)

            rerank_score = float(item.get("score") or 0.0)
            rerank_score += weighted_source_hits * 0.06
            rerank_score += weighted_text_hits * 0.10
            rerank_score += phrase_hits * 0.10
            rerank_score += semantic_source_hits * 0.08
            rerank_score += semantic_text_hits * 0.14

            if any(len(term) >= 4 and term in source_blob for term in query_terms):
                rerank_score += 0.08
            if any(len(term) >= 4 and term in text_blob for term in query_terms):
                rerank_score += 0.10
            if semantic_text_hits or text_hits:
                rerank_score += slot_signal * 0.12
            else:
                rerank_score += min(slot_signal, 1.0) * 0.03
            if len(query_terms) >= 4 and (source_hits + text_hits + semantic_text_hits) <= 1:
                rerank_score -= 0.08
            rerank_score += cls._literal_coverage_bonus(query_terms, source_blob, text_blob)
            if page_number == 1:
                rerank_score += 0.05
            if payload.get("chunk_method") == "raw_top_file":
                rerank_score += 0.06
            rerank_score += cls._preferred_file_bonus(file_path, preferred_ranks)
            rerank_score += cls._preferred_file_bonus(
                file_path,
                file_profile_ranks,
                base=0.48 if intent == "find_file" else 0.30,
                decay=0.08 if intent == "find_file" else 0.05,
            )
            if intent == "find_file" and payload.get("chunk_method") == "raw_top_file":
                rerank_score += cls._preferred_file_bonus(
                    file_path,
                    file_profile_ranks,
                    base=0.18,
                    decay=0.03,
                )

            enriched = {
                **item,
                "_rerank_score": rerank_score,
                "_order": order,
            }

            group_key = file_path or source or f"__result_{order}"
            groups.setdefault(group_key, []).append(enriched)
            file_scores[group_key] = max(file_scores.get(group_key, 0.0), rerank_score)

        if file_profile_ranks:
            ranked_file_keys = sorted(
                file_scores.keys(),
                key=lambda file_path: (
                    0 if file_path in file_profile_ranks else 1,
                    file_profile_ranks.get(file_path, 10**6),
                    -file_scores[file_path],
                ),
            )
        else:
            ranked_file_keys = [
                file_path
                for file_path, _ in sorted(
                    file_scores.items(),
                    key=lambda item: item[1],
                    reverse=True,
                )
            ]

        selected: list[dict] = []
        for group_key in ranked_file_keys:
            ranked_chunks = sorted(
                groups[group_key],
                key=lambda item: (item["_rerank_score"], -item["_order"]),
                reverse=True,
            )
            for chunk in ranked_chunks[: cls._MAX_CHUNKS_PER_FILE]:
                clean_chunk = dict(chunk)
                clean_chunk.pop("_rerank_score", None)
                clean_chunk.pop("_order", None)
                selected.append(clean_chunk)
                if len(selected) >= top_k:
                    return selected

        return selected[:top_k]

    def _collect_candidate_results(
        self,
        query: str,
        query_terms: list[str],
        candidate_k: int,
        metadata_filter: dict | None,
        query_plan: dict | None = None,
        semantic_query: str | None = None,
    ) -> list[dict]:
        result_sets: list[list[dict]] = []
        seen_queries: set[str] = set()

        def add_search_view(
            search_query: str,
            *,
            top_k: int,
            dense_k: int,
            sparse_k: int,
            weight_dense: float,
            weight_sparse: float,
        ) -> None:
            normalized = self._normalize_text(search_query)
            if not normalized or normalized in seen_queries:
                return
            seen_queries.add(normalized)
            result_sets.append(
                self.search_engine.search(
                    search_query,
                    top_k=top_k,
                    dense_k=dense_k,
                    sparse_k=sparse_k,
                    weight_dense=weight_dense,
                    weight_sparse=weight_sparse,
                    metadata_filter=metadata_filter,
                )
            )

        add_search_view(
            query,
            top_k=candidate_k,
            dense_k=max(candidate_k * 3, 64),
            sparse_k=max(candidate_k // 3, 12),
            weight_dense=1.55,
            weight_sparse=0.45,
        )
        add_search_view(
            query,
            top_k=max(candidate_k // 2, 12),
            dense_k=max(candidate_k, 24),
            sparse_k=max(candidate_k, 24),
            weight_dense=1.0,
            weight_sparse=1.0,
        )

        keyword_query = self._build_keyword_query(query_terms)
        if keyword_query:
            add_search_view(
                keyword_query,
                top_k=max(candidate_k // 2, 12),
                dense_k=max(candidate_k // 2, 16),
                sparse_k=max(candidate_k, 24),
                weight_dense=0.85,
                weight_sparse=1.15,
            )

        if semantic_query:
            add_search_view(
                semantic_query,
                top_k=max(candidate_k // 2, 12),
                dense_k=max(candidate_k * 2, 48),
                sparse_k=8,
                weight_dense=1.70,
                weight_sparse=0.20,
            )

        return self._merge_results(*result_sets)

    def _collect_file_profile_results(
        self,
        query: str,
        query_terms: list[str],
        semantic_query: str | None,
        metadata_filter: dict | None,
    ) -> list[dict]:
        result_sets: list[list[dict]] = []
        seen_queries: set[str] = set()

        def add_search_view(
            search_query: str,
            *,
            top_k: int,
            dense_k: int,
            sparse_k: int,
            weight_dense: float,
            weight_sparse: float,
        ) -> None:
            normalized = self._normalize_text(search_query)
            if not normalized or normalized in seen_queries:
                return
            seen_queries.add(normalized)
            result_sets.append(
                self.file_search_engine.search(
                    search_query,
                    top_k=top_k,
                    dense_k=dense_k,
                    sparse_k=sparse_k,
                    weight_dense=weight_dense,
                    weight_sparse=weight_sparse,
                    metadata_filter=metadata_filter,
                )
            )

        add_search_view(
            query,
            top_k=8,
            dense_k=32,
            sparse_k=8,
            weight_dense=1.65,
            weight_sparse=0.35,
        )

        return self._merge_results(*result_sets)

    def _load_top_result_file_results(
        self,
        results: list[dict],
        file_results: list[dict] | None,
        query_terms: list[str],
        term_weights: dict[str, float] | None = None,
        metadata_filter: dict | None = None,
        query_plan: dict | None = None,
        preferred_file_paths: list[str] | None = None,
        file_profile_paths: list[str] | None = None,
    ) -> list[dict]:
        if not results:
            if not file_results:
                return []

        file_records: dict[str, dict] = {}
        file_stats: dict[str, dict] = {}

        candidate_results = [*(file_results or []), *results]

        for rank, item in enumerate(candidate_results, start=1):
            payload = item.get("payload", {})
            file_path = str(payload.get("file_path", "") or "")
            if not file_path:
                continue

            if metadata_filter and isinstance(metadata_filter, dict):
                expected_source_type = metadata_filter.get("source_type")
                source_type = payload.get("source_type")
                if expected_source_type and source_type != expected_source_type:
                    continue

            file_records[file_path] = {
                "file_path": file_path,
                "file_name": payload.get("source") or Path(file_path).name,
                "ext": payload.get("ext") or Path(file_path).suffix.lower(),
                "file_hash": payload.get("file_hash"),
                "modified_at": payload.get("modified_at"),
                "source_type": payload.get("source_type", "document"),
            }
            source_blob = self._normalize_text(
                " ".join(
                    [
                        str(payload.get("source", "") or ""),
                        Path(file_path).name,
                        file_path,
                    ]
                )
            )
            text_blob = self._normalize_text(str(payload.get("text", "") or ""))
            raw_score = float(item.get("score") or 0.0)
            matched_terms = {
                term
                for term in query_terms
                if term in source_blob or term in text_blob
            }
            matched_hints = self._match_semantic_phrases(
                query_plan,
                " ".join([source_blob, text_blob]),
            )
            slot_signal = self._score_answer_slot_signals(text_blob, query_plan)

            stats = file_stats.setdefault(
                file_path,
                {
                    "max_raw_score": 0.0,
                    "score_sum": 0.0,
                    "rank_support": 0.0,
                    "best_rank": rank,
                    "support_count": 0,
                    "matched_terms": set(),
                    "matched_hints": set(),
                    "max_slot_signal": 0.0,
                    "page1_support": 0,
                },
            )
            stats["max_raw_score"] = max(stats["max_raw_score"], raw_score)
            stats["score_sum"] += raw_score
            stats["rank_support"] += 1.0 / (rank + 3)
            stats["best_rank"] = min(stats["best_rank"], rank)
            stats["support_count"] += 1
            stats["matched_terms"].update(matched_terms)
            stats["matched_hints"].update(matched_hints)
            stats["max_slot_signal"] = max(stats["max_slot_signal"], slot_signal)
            if self._safe_page_number(payload.get("page_number")) == 1:
                stats["page1_support"] = 1

        ranked_files = self._rank_candidate_files(
            file_stats=file_stats,
            query_terms=query_terms,
            query_plan=query_plan,
        )
        ranked_file_map = {
            item["file_path"]: item
            for item in ranked_files
        }
        preferred_ranks = {
            file_path: idx
            for idx, file_path in enumerate(preferred_file_paths or [])
        }
        file_profile_ranks = {
            file_path: idx
            for idx, file_path in enumerate(file_profile_paths or [])
        }
        intent = str((query_plan or {}).get("intent") or "ask_info")

        ranked_files.sort(
            key=lambda item: (
                self._preferred_file_sort_key(item["file_path"], file_profile_ranks),
                self._preferred_file_sort_key(item["file_path"], preferred_ranks),
                item["selection_score"],
            ),
            reverse=True,
        )

        ordered_file_paths: list[str] = []
        seen_file_paths: set[str] = set()

        def add_file_path(file_path: str) -> None:
            if not file_path or file_path in seen_file_paths:
                return
            if file_path not in file_records:
                return
            seen_file_paths.add(file_path)
            ordered_file_paths.append(file_path)

        if intent == "find_file":
            for file_path in file_profile_paths or []:
                add_file_path(file_path)
                if len(ordered_file_paths) >= self._MAX_TOP_FILE_LOADS:
                    break
        else:
            for file_path in (file_profile_paths or [])[:3]:
                add_file_path(file_path)

        for item in ranked_files:
            add_file_path(item["file_path"])
            if len(ordered_file_paths) >= self._MAX_TOP_FILE_LOADS:
                break

        direct_results: list[dict] = []
        for file_path in ordered_file_paths[: self._MAX_TOP_FILE_LOADS]:
            file_candidate = ranked_file_map.get(file_path)
            if file_candidate is None:
                continue

            base_score = file_candidate["load_score"] + self._preferred_file_bonus(
                file_path,
                preferred_ranks,
                base=0.12,
                decay=0.03,
            )
            base_score += self._preferred_file_bonus(
                file_path,
                file_profile_ranks,
                base=0.55 if intent == "find_file" else 0.30,
                decay=0.09 if intent == "find_file" else 0.06,
            )
            file_record = file_records.get(file_path)
            if file_record is None:
                continue

            docs = load_documents_from_file_record(file_record, verbose=False)
            ranked_pages = []
            for idx, doc in enumerate(docs):
                payload = dict(doc.get("metadata", {}))
                payload["text"] = doc.get("text", "")
                payload["chunk_method"] = "raw_top_file"

                score = self._score_loaded_document(
                    file_path=file_path,
                    payload=payload,
                    query_terms=query_terms,
                    term_weights=term_weights,
                    query_plan=query_plan,
                )
                if score <= 0:
                    continue

                ranked_pages.append(
                    {
                        "id": f"raw:{file_path}:{payload.get('page_number', idx + 1)}:{idx}",
                        "score": score + base_score,
                        "payload": payload,
                    }
                )

            ranked_pages.sort(key=lambda item: item["score"], reverse=True)
            direct_results.extend(ranked_pages[: self._MAX_TOP_PAGES_PER_FILE])

        return direct_results

    @classmethod
    def _score_loaded_document(
        cls,
        file_path: str,
        payload: dict,
        query_terms: list[str],
        term_weights: dict[str, float] | None = None,
        query_plan: dict | None = None,
    ) -> float:
        source_blob = cls._normalize_text(
            f"{payload.get('source', '')} {Path(file_path).name} {file_path}"
        )
        text_blob = cls._normalize_text(payload.get("text", ""))
        if not text_blob:
            return 0.0

        source_hits = cls._count_term_hits(query_terms, source_blob)
        text_hits = cls._count_term_hits(query_terms, text_blob)
        weighted_source_hits = cls._weighted_term_hits(query_terms, term_weights, source_blob)
        weighted_text_hits = cls._weighted_term_hits(query_terms, term_weights, text_blob)
        phrase_hits = cls._count_phrase_hits(query_terms, text_blob)
        semantic_source_hits = cls._count_semantic_phrase_hits(query_plan, source_blob)
        semantic_text_hits = cls._count_semantic_phrase_hits(query_plan, text_blob)
        slot_signal = cls._score_answer_slot_signals(text_blob, query_plan)

        score = weighted_source_hits * 0.05 + weighted_text_hits * 0.10 + phrase_hits * 0.10
        score += semantic_source_hits * 0.06
        score += semantic_text_hits * 0.14
        score += cls._literal_coverage_bonus(query_terms, source_blob, text_blob)

        if any(len(term) >= 4 and term in text_blob for term in query_terms):
            score += 0.08
        if cls._safe_page_number(payload.get("page_number")) == 1:
            score += 0.08
        if semantic_text_hits or text_hits or source_hits:
            score += slot_signal * 0.14
        else:
            score += min(slot_signal, 1.0) * 0.04
        if len(query_terms) >= 4 and (source_hits + text_hits + semantic_text_hits) <= 1:
            score -= 0.05

        return score

    @classmethod
    def _build_keyword_query(cls, query_terms: list[str], max_terms: int = 6) -> str:
        return " ".join(query_terms[:max_terms]).strip()

    @classmethod
    def _extract_query_terms(cls, query: str) -> list[str]:
        tokens = re.findall(r"[0-9A-Za-z가-힣]+", cls._normalize_text(query))
        seen: set[str] = set()
        terms: list[str] = []

        for token in tokens:
            token = cls._strip_question_ending(token)
            token = cls._strip_trailing_particle(token)
            if len(token) < 2:
                continue
            if token in cls._QUERY_STOPWORDS:
                continue
            if token in seen:
                continue
            seen.add(token)
            terms.append(token)

        return terms

    def _build_query_plan(self, query: str, query_terms: list[str]) -> dict:
        return self._default_query_plan(query, query_terms)

    def _build_semantic_retrieval_query(
        self,
        query: str,
        query_terms: list[str],
        query_plan: dict | None = None,
    ) -> str | None:
        if not query_terms:
            return None
        prompt = self._build_semantic_retrieval_prompt(query, query_terms, query_plan)
        try:
            response = self.llm_client.generate(prompt)
        except Exception:
            return None

        semantic_query = self._parse_semantic_retrieval_response(response)
        if not semantic_query:
            return None
        if semantic_query == self._normalize_text(query):
            return None
        return semantic_query

    @classmethod
    def _default_query_plan(cls, query: str, query_terms: list[str]) -> dict:
        return {
            "intent": cls._infer_query_intent(query),
            "answer_slots": cls._infer_answer_slots(query),
            "keywords": list(query_terms),
            "semantic_hints": [],
            "search_queries": [],
        }

    @classmethod
    def _build_semantic_retrieval_prompt(
        cls,
        query: str,
        query_terms: list[str],
        query_plan: dict | None = None,
    ) -> str:
        answer_slots = ", ".join(list((query_plan or {}).get("answer_slots") or [])) or "(없음)"
        keywords = ", ".join(query_terms[:8]) if query_terms else "(없음)"
        return (
            "당신은 로컬 문서 검색용 semantic query 작성기입니다.\n"
            "사용자 질문과 같은 도메인의 관련 문서를 더 잘 찾기 위한 짧은 retrieval query 한 줄만 출력하세요.\n"
            '설명 없이 반드시 `QUERY: ...` 형식 한 줄만 출력하세요.\n\n'
            "규칙:\n"
            "1. 질문에 없는 사람명, 도시명, 항공사명, 파일명 같은 고유명사를 만들지 마세요.\n"
            "2. 같은 도메인의 일반 표현, 상위 개념, 동의 표현만 쓰세요.\n"
            "3. broad한 질문이면 문서 안에서 실제로 볼 법한 표현을 4~10개 정도로 압축하세요.\n"
            "4. 한국어와 짧은 영어 표현을 함께 써도 되지만, 학술/수업/업무 시간표처럼 다른 도메인으로 넓히지 마세요.\n"
            "5. 원문 질문보다 검색에 유리한 표현으로 바꾸되, 의미는 유지하세요.\n\n"
            f"질문: {query}\n"
            f"핵심어: {keywords}\n"
            f"우선 정보축: {answer_slots}\n"
        )

    @classmethod
    def _build_query_plan_prompt(cls, query: str, query_terms: list[str]) -> str:
        keyword_hint = ", ".join(query_terms[:8]) if query_terms else "(없음)"
        return (
            "당신은 로컬 문서 검색용 질의 분석기입니다.\n"
            "아래 사용자 질문을 보고, 관련 문서를 찾기 위한 검색 계획만 JSON으로 출력하세요.\n"
            "설명 문장 없이 JSON object 하나만 출력하세요.\n\n"
            "규칙:\n"
            "1. 질문에 없는 특정 파일명, 숨은 고유명사, 단정적인 세부사항을 만들지 마세요.\n"
            "2. semantic_hints에는 문서에서 실제로 등장할 법한 일반적 표현, 상위 개념, 유사 표현만 넣으세요.\n"
            "3. 도시명, 회사명, 항공사명, 사람명 같은 고유명사를 새로 만들지 마세요.\n"
            "4. 영문 문서 가능성이 있으면 짧은 영문 힌트를 일부 포함해도 됩니다.\n"
            "5. search_queries는 2~5개, 짧은 검색 질의 형태로 작성하세요.\n"
            "6. keywords는 질문의 핵심 표현 위주로 3~8개 이내로 작성하세요.\n\n"
            "허용 intent: ask_info, find_file, summarize, compare, unknown\n"
            "허용 answer_slots: time, date, person, place, amount, organization, file, schedule, procedure, code\n\n"
            "JSON schema:\n"
            "{\n"
            '  "intent": "ask_info",\n'
            '  "answer_slots": ["time"],\n'
            '  "keywords": ["출국", "시간"],\n'
            '  "semantic_hints": ["항공권", "여정", "departure time"],\n'
            '  "search_queries": ["출국 시간 여정", "항공권 departure time"]\n'
            "}\n\n"
            f"질문: {query}\n"
            f"이미 추출한 핵심어: {keyword_hint}\n"
        )

    @classmethod
    def _parse_query_plan_response(cls, response: str) -> dict:
        if not response:
            return {}
        match = re.search(r"\{.*\}", response, re.DOTALL)
        if not match:
            return {}
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    @classmethod
    def _parse_semantic_retrieval_response(cls, response: str) -> str | None:
        if not response:
            return None
        text = unicodedata.normalize("NFC", response)
        text = re.sub(r"`+", " ", text)
        match = re.search(r"query\s*:\s*(.+)", text, re.IGNORECASE)
        if match:
            text = match.group(1)
        first_line = text.splitlines()[0] if text.splitlines() else text
        text = re.sub(r"[\r\n]+", " ", first_line)
        text = re.sub(r"\s+", " ", text).strip(" -:")
        if not text:
            return None
        if text.startswith("{") and text.endswith("}"):
            return None
        text = re.sub(r"^\d+[.)]\s*", "", text)
        terms = cls._extract_query_terms(text)
        if terms:
            return cls._normalize_text(" ".join(terms[:8]))
        return cls._normalize_text(text)

    @classmethod
    def _infer_query_intent(cls, query: str) -> str:
        normalized = cls._normalize_text(query)
        if any(token in normalized for token in ("찾아", "찾고", "뭐였", "파일", "문서", "pdf", "어디있")):
            return "find_file"
        if any(token in normalized for token in ("요약", "정리", "정리해", "요약해")):
            return "summarize"
        if any(token in normalized for token in ("비교", "차이", "다른 점")):
            return "compare"
        return "ask_info"

    @classmethod
    def _infer_answer_slots(cls, query: str) -> list[str]:
        normalized = cls._normalize_text(query)
        slots: list[str] = []
        if any(token in normalized for token in ("몇시", "시간", "시각", "departure time", "arrival time")):
            slots.append("time")
        if any(token in normalized for token in ("언제", "날짜", "일정", "date")):
            slots.append("date")
        if any(token in normalized for token in ("누구", "이름", "인원", "탑승객", "person", "passenger")):
            slots.append("person")
        if any(token in normalized for token in ("어디", "장소", "공항", "출발지", "도착지", "where")):
            slots.append("place")
        if any(token in normalized for token in ("얼마", "금액", "가격", "요금", "price", "cost")):
            slots.append("amount")
        if any(token in normalized for token in ("파일", "문서", "pdf", "찾아", "뭐였", "어디있")):
            slots.append("file")
        if any(token in normalized for token in ("시간표", "schedule", "timetable")):
            slots.append("schedule")
        return slots

    @classmethod
    def _normalize_answer_slots(cls, values) -> list[str]:
        if not isinstance(values, list):
            return []
        slots: list[str] = []
        seen: set[str] = set()
        for value in values:
            normalized = cls._normalize_text(str(value))
            if normalized not in cls._ALLOWED_QUERY_PLAN_SLOTS:
                continue
            if normalized in seen:
                continue
            seen.add(normalized)
            slots.append(normalized)
        return slots

    @classmethod
    def _merge_answer_slots(cls, *value_lists) -> list[str]:
        merged: list[str] = []
        seen: set[str] = set()
        for value_list in value_lists:
            for value in value_list or []:
                if value not in cls._ALLOWED_QUERY_PLAN_SLOTS:
                    continue
                if value in seen:
                    continue
                seen.add(value)
                merged.append(value)
        return merged

    @classmethod
    def _normalize_phrase_list(cls, values) -> list[str]:
        if not isinstance(values, list):
            return []
        phrases: list[str] = []
        seen: set[str] = set()
        for value in values:
            normalized = cls._normalize_text(str(value))
            if len(normalized) < 2:
                continue
            if normalized in seen:
                continue
            seen.add(normalized)
            phrases.append(normalized)
        return phrases

    @classmethod
    def _normalize_search_queries(cls, query: str, values) -> list[str]:
        if not isinstance(values, list):
            return []
        normalized_query = cls._normalize_text(query)
        queries: list[str] = []
        seen: set[str] = {normalized_query}
        for value in values:
            raw = unicodedata.normalize("NFC", str(value))
            cleaned = re.sub(r"\s+", " ", raw).strip()
            normalized = cls._normalize_text(cleaned)
            if len(normalized) < 3:
                continue
            if normalized in seen:
                continue
            seen.add(normalized)
            queries.append(cleaned)
        return queries

    @classmethod
    def _merge_query_terms(cls, *values) -> list[str]:
        seen: set[str] = set()
        merged: list[str] = []
        for value in values:
            if isinstance(value, str):
                candidates = cls._extract_query_terms(value)
            elif isinstance(value, list):
                candidates = cls._extract_query_terms(" ".join(str(item) for item in value))
            else:
                continue
            for candidate in candidates:
                if candidate in seen:
                    continue
                seen.add(candidate)
                merged.append(candidate)
        return merged

    @staticmethod
    def _preferred_file_paths_from_results(results: list[dict], limit: int = 4) -> list[str]:
        file_best: dict[str, tuple[float, int]] = {}
        for order, item in enumerate(results):
            payload = item.get("payload", {})
            file_path = str(payload.get("file_path", "") or "")
            if not file_path:
                continue
            score = float(item.get("score") or 0.0)
            current = file_best.get(file_path)
            if current is None or score > current[0]:
                file_best[file_path] = (score, order)

        ranked = sorted(
            file_best.items(),
            key=lambda item: (item[1][0], -item[1][1]),
            reverse=True,
        )
        return [file_path for file_path, _ in ranked[:limit]]

    @classmethod
    def _merge_preferred_file_paths(
        cls,
        file_results: list[dict],
        chunk_results: list[dict],
        limit: int = 6,
    ) -> list[str]:
        merged: list[str] = []
        seen: set[str] = set()
        for paths in (
            cls._preferred_file_paths_from_results(file_results, limit=limit),
            cls._preferred_file_paths_from_results(chunk_results, limit=limit),
        ):
            for file_path in paths:
                if file_path in seen:
                    continue
                seen.add(file_path)
                merged.append(file_path)
                if len(merged) >= limit:
                    return merged
        return merged

    @staticmethod
    def _count_term_hits(query_terms: list[str], text: str) -> int:
        return sum(1 for term in query_terms if term in text)

    @classmethod
    def _count_phrase_hits(cls, query_terms: list[str], text: str) -> int:
        hits = 0
        for size in (3, 2):
            for idx in range(0, max(0, len(query_terms) - size + 1)):
                phrase = " ".join(query_terms[idx : idx + size]).strip()
                if len(phrase) < 4:
                    continue
                if phrase in text:
                    hits += 1
        return hits

    @staticmethod
    def _weighted_term_hits(
        query_terms: list[str],
        term_weights: dict[str, float] | None,
        text: str,
    ) -> float:
        if not query_terms:
            return 0.0
        weights = term_weights or {}
        return sum(weights.get(term, 1.0) for term in query_terms if term in text)

    @classmethod
    def _match_semantic_phrases(cls, query_plan: dict | None, text: str) -> set[str]:
        phrases = list((query_plan or {}).get("semantic_hints") or [])
        normalized = cls._normalize_text(text)
        return {phrase for phrase in phrases if phrase in normalized}

    @classmethod
    def _count_semantic_phrase_hits(cls, query_plan: dict | None, text: str) -> int:
        return len(cls._match_semantic_phrases(query_plan, text))

    @classmethod
    def _literal_coverage_bonus(cls, query_terms: list[str], source_blob: str, text_blob: str) -> float:
        if not query_terms:
            return 0.0
        hits = {
            term
            for term in query_terms
            if term in source_blob or term in text_blob
        }
        return (len(hits) / len(query_terms)) * 0.14

    @classmethod
    def _score_answer_slot_signals(cls, text: str, query_plan: dict | None = None) -> float:
        answer_slots = set((query_plan or {}).get("answer_slots") or [])
        if not answer_slots:
            return 0.0

        score = 0.0
        time_hits = len(cls._TIME_PATTERN_RE.findall(text))
        date_hits = len(cls._DATE_PATTERN_RE.findall(text))
        number_hits = len(cls._NUMBER_PATTERN_RE.findall(text))
        latin_name_hits = len(cls._LATIN_NAME_PATTERN_RE.findall(text))

        if "time" in answer_slots or "schedule" in answer_slots:
            score += min(time_hits, 2) * 0.60
            score += min(date_hits, 2) * 0.30
        if "date" in answer_slots:
            score += min(date_hits, 2) * 0.60
            score += min(time_hits, 1) * 0.20
        if "amount" in answer_slots:
            score += min(number_hits, 4) * 0.12
        if "person" in answer_slots:
            score += min(latin_name_hits, 4) * 0.18

        return score

    def _rerank_candidate_files_with_llm(
        self,
        query: str,
        results: list[dict],
        query_plan: dict | None = None,
    ) -> list[str]:
        profiles = self._build_candidate_file_profiles(results)
        if len(profiles) < 2:
            return []

        prompt = self._build_file_rerank_prompt(query, query_plan, profiles)
        try:
            response = self.llm_client.generate(prompt)
        except Exception:
            return []

        return self._parse_file_rerank_response(
            response,
            allowed_paths=[profile["file_path"] for profile in profiles],
        )

    @classmethod
    def _build_candidate_file_profiles(cls, results: list[dict]) -> list[dict]:
        grouped: dict[str, dict] = {}
        ordered_paths: list[str] = []

        for item in results:
            payload = item.get("payload", {})
            file_path = str(payload.get("file_path", "") or "")
            if not file_path:
                continue
            group = grouped.setdefault(
                file_path,
                {
                    "file_path": file_path,
                    "source": payload.get("source") or Path(file_path).name,
                    "snippets": [],
                    "top_score": 0.0,
                },
            )
            if file_path not in ordered_paths:
                ordered_paths.append(file_path)
            group["top_score"] = max(group["top_score"], float(item.get("score") or 0.0))
            text = str(payload.get("text", "") or "").replace("\n", " ").strip()
            if text and len(group["snippets"]) < 2:
                group["snippets"].append(text[: cls._MAX_FILE_RERANK_SNIPPET_CHARS])

        profiles = [grouped[file_path] for file_path in ordered_paths]
        profiles.sort(key=lambda item: item["top_score"], reverse=True)
        return profiles[: cls._MAX_FILE_RERANK_FILES]

    @classmethod
    def _build_file_rerank_prompt(
        cls,
        query: str,
        query_plan: dict | None,
        profiles: list[dict],
    ) -> str:
        semantic_hints = ", ".join(list((query_plan or {}).get("semantic_hints") or [])[:6]) or "(없음)"
        lines = []
        for idx, profile in enumerate(profiles, start=1):
            snippet = " | ".join(profile["snippets"]) if profile["snippets"] else "(snippet 없음)"
            lines.append(
                f"[{idx}] source={profile['source']} file_path={profile['file_path']} snippet={snippet}"
            )

        return (
            "당신은 로컬 문서 검색의 파일 후보 재랭커입니다.\n"
            "질문과 가장 직접적으로 맞는 파일만 고르세요.\n"
            "같은 일반 단어만 맞고 실제 도메인이 다른 파일은 제외하세요.\n"
            "파일명보다 snippet 내용을 더 신뢰하세요.\n"
            "설명 문장 없이 JSON object만 출력하세요.\n\n"
            '형식: {"selected_files":["/abs/path/one.pdf","/abs/path/two.pdf"]}\n\n'
            f"질문: {query}\n"
            f"semantic_hints: {semantic_hints}\n\n"
            "후보 파일:\n"
            + "\n".join(lines)
        )

    @classmethod
    def _parse_file_rerank_response(
        cls,
        response: str,
        allowed_paths: list[str],
    ) -> list[str]:
        if not response:
            return []
        match = re.search(r"\{.*\}", response, re.DOTALL)
        if not match:
            return []
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []
        values = data.get("selected_files")
        if not isinstance(values, list):
            return []

        allowed = set(allowed_paths)
        selected: list[str] = []
        seen: set[str] = set()
        for value in values:
            file_path = str(value)
            if file_path not in allowed:
                continue
            if file_path in seen:
                continue
            seen.add(file_path)
            selected.append(file_path)
        return selected

    @staticmethod
    def _preferred_file_sort_key(file_path: str, preferred_ranks: dict[str, int]) -> tuple[int, float]:
        if file_path not in preferred_ranks:
            return (0, 0.0)
        rank = preferred_ranks[file_path]
        return (1, 1.0 / (rank + 1))

    @staticmethod
    def _preferred_file_bonus(
        file_path: str,
        preferred_ranks: dict[str, int],
        *,
        base: float = 0.16,
        decay: float = 0.03,
    ) -> float:
        rank = preferred_ranks.get(file_path)
        if rank is None:
            return 0.0
        return max(base - (rank * decay), 0.04)

    @staticmethod
    def _normalize_text(text: str) -> str:
        normalized = unicodedata.normalize("NFC", text)
        return re.sub(r"\s+", " ", normalized.lower()).strip()

    @classmethod
    def _strip_question_ending(cls, token: str) -> str:
        stripped = token
        while True:
            changed = False
            for suffix in cls._QUESTION_ENDINGS:
                if len(stripped) <= len(suffix) + 1:
                    continue
                if stripped.endswith(suffix):
                    stripped = stripped[: -len(suffix)]
                    changed = True
                    break
            if not changed:
                return stripped

    @classmethod
    def _strip_trailing_particle(cls, token: str) -> str:
        for suffix in cls._TRAILING_PARTICLES:
            if len(token) <= len(suffix) + 1:
                continue
            if token.endswith(suffix):
                return token[: -len(suffix)]
        return token

    @staticmethod
    def _safe_page_number(value) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _merge_results(*result_sets: list[dict]) -> list[dict]:
        merged: dict[str, dict] = {}

        for set_order, results in enumerate(result_sets):
            for item_order, item in enumerate(results):
                key = str(item.get("id") or "")
                if not key:
                    continue

                score = float(item.get("score") or 0.0)
                entry = merged.get(key)
                if entry is None:
                    merged[key] = {
                        "item": item,
                        "max_score": score,
                        "sum_score": score,
                        "seen_count": 1,
                        "first_seen": (set_order, item_order),
                    }
                    continue

                entry["sum_score"] += score
                entry["seen_count"] += 1
                if score > entry["max_score"]:
                    entry["item"] = item
                    entry["max_score"] = score

        ranked: list[dict] = []
        for entry in merged.values():
            item = dict(entry["item"])
            bonus = (entry["sum_score"] - entry["max_score"]) * 0.55
            bonus += (entry["seen_count"] - 1) * 0.02
            item["score"] = entry["max_score"] + bonus
            item["_first_seen"] = entry["first_seen"]
            ranked.append(item)

        ranked.sort(
            key=lambda item: (
                float(item.get("score") or 0.0),
                -item["_first_seen"][0],
                -item["_first_seen"][1],
            ),
            reverse=True,
        )

        for item in ranked:
            item.pop("_first_seen", None)
        return ranked

    @classmethod
    def _rank_candidate_files(
        cls,
        file_stats: dict[str, dict],
        query_terms: list[str],
        query_plan: dict | None = None,
    ) -> list[dict]:
        if not file_stats:
            return []

        selection_scores = {
            file_path: cls._score_candidate_file(stats, query_terms, query_plan)
            for file_path, stats in file_stats.items()
        }
        load_scores = {
            file_path: cls._score_loaded_file_base(stats, query_terms, query_plan)
            for file_path, stats in file_stats.items()
        }

        ranked_by_raw = sorted(
            file_stats.items(),
            key=lambda item: item[1]["max_raw_score"],
            reverse=True,
        )
        ranked_by_aggregate = sorted(
            file_stats.items(),
            key=lambda item: selection_scores[item[0]],
            reverse=True,
        )

        selected: list[dict] = []
        seen: set[str] = set()
        max_items = min(len(file_stats), cls._MAX_TOP_FILE_LOADS)

        for ranked_list in (ranked_by_raw, ranked_by_aggregate):
            for file_path, stats in ranked_list:
                if file_path in seen:
                    continue
                seen.add(file_path)
                selected.append(
                    {
                        "file_path": file_path,
                        "selection_score": selection_scores[file_path],
                        "load_score": load_scores[file_path],
                    }
                )
                if len(selected) >= max_items:
                    return selected

        return selected

    @classmethod
    def _score_candidate_file(
        cls,
        stats: dict,
        query_terms: list[str],
        query_plan: dict | None = None,
    ) -> float:
        query_term_count = max(1, len(query_terms))
        literal_coverage = len(stats["matched_terms"]) / query_term_count
        rank_bonus = 1.0 / (stats["best_rank"] + 1)
        support_bonus = min(stats["support_count"], 3) * 0.02
        mean_score = stats["score_sum"] / max(1, stats["support_count"])
        return (
            stats["max_raw_score"] * 8.50
            + mean_score * 2.20
            + rank_bonus * 0.70
            + stats["rank_support"] * 0.20
            + literal_coverage * 0.08
            + stats["page1_support"] * 0.04
            + support_bonus
        )

    @classmethod
    def _score_loaded_file_base(
        cls,
        stats: dict,
        query_terms: list[str],
        query_plan: dict | None = None,
    ) -> float:
        query_term_count = max(1, len(query_terms))
        literal_coverage = len(stats["matched_terms"]) / query_term_count
        rank_bonus = 1.0 / (stats["best_rank"] + 1)
        return (
            stats["max_raw_score"] * 5.50
            + rank_bonus * 0.35
            + literal_coverage * 0.08
            + stats["page1_support"] * 0.04
        )

    def _filter_candidate_results(
        self,
        results: list[dict],
        metadata_filter: dict | None = None,
    ) -> list[dict]:
        filtered: list[dict] = []
        for item in results:
            payload = item.get("payload", {})
            file_path = str(payload.get("file_path", "") or "")
            if not file_path:
                continue
            if metadata_filter and isinstance(metadata_filter, dict):
                expected_source_type = metadata_filter.get("source_type")
                source_type = payload.get("source_type")
                if expected_source_type and source_type != expected_source_type:
                    continue
            if not self._is_allowed_result_path(file_path):
                continue
            filtered.append(item)
        return filtered

    @classmethod
    def _build_term_weights(
        cls,
        query_terms: list[str],
        results: list[dict],
    ) -> dict[str, float]:
        if not query_terms:
            return {}
        if not results:
            return {term: 1.0 for term in query_terms}

        file_blobs: dict[str, str] = {}
        for item in results:
            payload = item.get("payload", {})
            file_path = str(payload.get("file_path", "") or "")
            if not file_path:
                continue
            source = str(payload.get("source", "") or "")
            text = str(payload.get("text", "") or "")
            blob = cls._normalize_text(" ".join([source, Path(file_path).name, file_path, text]))
            existing = file_blobs.get(file_path, "")
            file_blobs[file_path] = f"{existing} {blob}".strip()

        num_files = max(1, len(file_blobs))
        weights: dict[str, float] = {}
        for term in query_terms:
            doc_freq = sum(1 for blob in file_blobs.values() if term in blob)
            weights[term] = min(1.35, 0.85 + math.log((num_files + 1) / (doc_freq + 1)))
        return weights

    @staticmethod
    def _is_allowed_result_path(file_path: str) -> bool:
        candidate = Path(file_path).expanduser()
        if not candidate.exists():
            return False
        return RagPipeline._is_under_scan_roots(str(candidate))

    @staticmethod
    def _is_under_scan_roots(file_path: str) -> bool:
        candidate = Path(file_path).expanduser()
        for root in config.SCAN_ROOTS:
            root_path = Path(root).expanduser()
            try:
                candidate.relative_to(root_path)
                return True
            except ValueError:
                continue
        return False
