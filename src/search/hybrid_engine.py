from qdrant_client.http import models

from src.core.m4_engine import m4_engine
from src.vectorstore.qdrant_repository import QdrantRepository


class HybridSearchEngine:
    def __init__(self, repository: QdrantRepository | None = None):
        self.repository = repository or QdrantRepository()

    def search(
        self,
        query: str,
        top_k: int = 10,
        dense_k: int = 20,
        sparse_k: int = 20,
        rrf_k: int = 60,
        weight_dense: float = 1.0,
        weight_sparse: float = 1.0,
        metadata_filter: dict | models.Filter | None = None,
    ) -> list[dict]:
        dense_vecs, sparse_vecs = m4_engine.get_hybrid_embeddings([query])
        dense_vec = dense_vecs[0]
        sparse_vec = sparse_vecs[0]

        q_filter, post_filter = self._build_filter(metadata_filter)
        overfetch = 4 if post_filter else 1
        dense_limit = max(dense_k * overfetch, top_k)
        sparse_limit = max(sparse_k * overfetch, top_k)

        dense_results = self.repository.search_dense(
            dense_vec,
            limit=dense_limit,
            query_filter=q_filter,
        )
        sparse_results = self.repository.search_sparse(
            sparse_vec,
            limit=sparse_limit,
            query_filter=q_filter,
        )

        fused = self._rrf_fuse(
            dense_results,
            sparse_results,
            top_k=max(top_k * overfetch, top_k),
            rrf_k=rrf_k,
            weight_dense=weight_dense,
            weight_sparse=weight_sparse,
        )
        if post_filter:
            fused = self._apply_post_filter(fused, post_filter)
        return fused[:top_k]

    def _rrf_fuse(
        self,
        dense_results,
        sparse_results,
        top_k: int,
        rrf_k: int,
        weight_dense: float,
        weight_sparse: float,
    ) -> list[dict]:
        scores: dict[str, float] = {}
        payloads: dict[str, dict] = {}

        for rank, point in enumerate(dense_results, start=1):
            key = str(point.id)
            scores[key] = scores.get(key, 0.0) + weight_dense / (rrf_k + rank)
            if point.payload is not None:
                payloads[key] = dict(point.payload)

        for rank, point in enumerate(sparse_results, start=1):
            key = str(point.id)
            scores[key] = scores.get(key, 0.0) + weight_sparse / (rrf_k + rank)
            if key not in payloads and point.payload is not None:
                payloads[key] = dict(point.payload)

        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        results: list[dict] = []
        for point_id, score in ranked[:top_k]:
            results.append(
                {
                    "id": point_id,
                    "score": score,
                    "payload": payloads.get(point_id, {}),
                }
            )
        return results

    @staticmethod
    def _build_filter(metadata_filter: dict | models.Filter | None):
        if metadata_filter is None:
            return None, None
        if isinstance(metadata_filter, models.Filter):
            return metadata_filter, None

        conditions = []
        post_filter = {}
        for key, value in metadata_filter.items():
            if key in {"file_path_prefix", "file_path_prefixes"}:
                post_filter[key] = value
                continue
            conditions.append(
                models.FieldCondition(
                    key=key,
                    match=models.MatchValue(value=value),
                )
            )

        query_filter = models.Filter(must=conditions) if conditions else None
        return query_filter, post_filter or None

    @staticmethod
    def _apply_post_filter(results: list[dict], post_filter: dict) -> list[dict]:
        prefixes = []
        prefix = post_filter.get("file_path_prefix")
        if isinstance(prefix, str) and prefix:
            prefixes.append(prefix)

        values = post_filter.get("file_path_prefixes")
        if isinstance(values, (list, tuple)):
            prefixes.extend(str(value) for value in values if value)

        if not prefixes:
            return results

        normalized_prefixes = [value.strip() for value in prefixes if str(value).strip()]
        if not normalized_prefixes:
            return results

        filtered = []
        for item in results:
            payload = item.get("payload", {})
            file_path = str(payload.get("file_path", "") or "")
            if any(file_path.startswith(prefix) for prefix in normalized_prefixes):
                filtered.append(item)
        return filtered
