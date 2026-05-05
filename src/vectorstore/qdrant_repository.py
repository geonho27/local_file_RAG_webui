from qdrant_client import QdrantClient
from qdrant_client.http import models

from src.core import config
from src.vectorstore.collection_manager import CollectionManager
from src.vectorstore.data_mapper import DataMapper


class QdrantRepository:
    def __init__(
        self,
        client: QdrantClient | None = None,
        manager: CollectionManager | None = None,
        mapper: DataMapper | None = None,
    ):
        self.client = client or QdrantClient(
            host=config.QDRANT_HOST,
            port=config.QDRANT_PORT,
        )
        self.manager = manager or CollectionManager(
            self.client,
            config.QDRANT_COLLECTION,
            config.DENSE_VECTOR_SIZE,
        )
        self.mapper = mapper or DataMapper()
        self.manager.ensure_collection()

    def upsert_hybrid_points(
        self,
        chunks: list[dict],
        dense_vectors: list,
        sparse_vectors: list,
    ):
        """Dense와 Sparse 벡터를 모두 포함하여 저장합니다."""
        points = []
        for i, (chunk, d_vec, s_vec) in enumerate(
            zip(chunks, dense_vectors, sparse_vectors)
        ):
            sparse_dict = self._format_sparse(s_vec)
            points.append(self.mapper.to_point(chunk, d_vec, sparse_dict, i))

        return self.client.upsert(
            collection_name=self.manager.name,
            points=points,
        )

    def delete_by_file_path(self, file_path: str, wait: bool = True):
        return self.client.delete(
            collection_name=self.manager.name,
            points_selector=self._file_path_filter(file_path),
            wait=wait,
        )

    def replace_file_points(
        self,
        file_path: str,
        chunks: list[dict],
        dense_vectors: list,
        sparse_vectors: list,
    ):
        self.delete_by_file_path(file_path=file_path, wait=True)
        return self.upsert_hybrid_points(
            chunks=chunks,
            dense_vectors=dense_vectors,
            sparse_vectors=sparse_vectors,
        )

    def search_dense(
        self,
        dense_vector,
        limit: int = 10,
        query_filter: models.Filter | None = None,
    ):
        response = self.client.query_points(
            collection_name=self.manager.name,
            query=self._to_list(dense_vector),
            using="dense",
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        return response.points

    def search_sparse(
        self,
        sparse_vector,
        limit: int = 10,
        query_filter: models.Filter | None = None,
    ):
        sparse_vec = self._format_sparse(sparse_vector)
        response = self.client.query_points(
            collection_name=self.manager.name,
            query=sparse_vec,
            using="bm25",
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        return response.points

    def _format_sparse(self, raw_sparse):
        if raw_sparse is None:
            return models.SparseVector(indices=[], values=[])

        if isinstance(raw_sparse, models.SparseVector):
            return raw_sparse

        if isinstance(raw_sparse, dict) and "indices" in raw_sparse and "values" in raw_sparse:
            return models.SparseVector(
                indices=raw_sparse["indices"],
                values=raw_sparse["values"],
            )

        if hasattr(raw_sparse, "tolist"):
            raw_sparse = raw_sparse.tolist()

        if not isinstance(raw_sparse, (list, tuple)):
            raise TypeError("Sparse vector must be a list, tuple, dict, or SparseVector.")

        if raw_sparse and isinstance(raw_sparse[0], (list, tuple)):
            raise ValueError(
                "Sparse vector looks like token embeddings; convert to indices/values first."
            )

        indices = [i for i, v in enumerate(raw_sparse) if v]
        values = [float(v) for v in raw_sparse if v]
        return models.SparseVector(indices=indices, values=values)

    @staticmethod
    def _to_list(vec):
        if hasattr(vec, "tolist"):
            return vec.tolist()
        return list(vec)

    @staticmethod
    def _file_path_filter(file_path: str) -> models.Filter:
        return models.Filter(
            must=[
                models.FieldCondition(
                    key="file_path",
                    match=models.MatchValue(value=file_path),
                )
            ]
        )
