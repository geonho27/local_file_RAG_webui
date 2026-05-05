from qdrant_client import QdrantClient

from src.core import config
from src.core.m4_engine import m4_engine
from src.vectorstore.collection_manager import CollectionManager
from src.vectorstore.data_mapper import DataMapper
from src.vectorstore.qdrant_repository import QdrantRepository


class QdrantStore:
    def __init__(self, client: QdrantClient | None = None):
        self.client = client or QdrantClient(
            host=config.QDRANT_HOST,
            port=config.QDRANT_PORT,
        )
        self.manager = CollectionManager(
            self.client,
            config.QDRANT_COLLECTION,
            config.DENSE_VECTOR_SIZE,
        )
        self.repository = QdrantRepository(
            self.client,
            self.manager,
            DataMapper(),
        )
        self.file_manager = CollectionManager(
            self.client,
            config.QDRANT_FILE_COLLECTION,
            config.DENSE_VECTOR_SIZE,
        )
        self.file_repository = QdrantRepository(
            self.client,
            self.file_manager,
            DataMapper(),
        )

    def upsert_chunks(self, chunks: list[dict]):
        texts = [chunk.get("text", "") for chunk in chunks]
        dense_vecs, sparse_vecs = m4_engine.get_hybrid_embeddings(texts)
        return self.repository.upsert_hybrid_points(chunks, dense_vecs, sparse_vecs)

    def replace_file_chunks(self, file_path: str, chunks: list[dict]):
        texts = [chunk.get("text", "") for chunk in chunks]
        dense_vecs, sparse_vecs = m4_engine.get_hybrid_embeddings(texts)
        return self.repository.replace_file_points(
            file_path=file_path,
            chunks=chunks,
            dense_vectors=dense_vecs,
            sparse_vectors=sparse_vecs,
        )

    def upsert_file_profile(self, profile: dict):
        texts = [profile.get("text", "")]
        dense_vecs, sparse_vecs = m4_engine.get_hybrid_embeddings(texts)
        return self.file_repository.upsert_hybrid_points([profile], dense_vecs, sparse_vecs)

    def replace_file_profile(self, file_path: str, profile: dict):
        texts = [profile.get("text", "")]
        dense_vecs, sparse_vecs = m4_engine.get_hybrid_embeddings(texts)
        return self.file_repository.replace_file_points(
            file_path=file_path,
            chunks=[profile],
            dense_vectors=dense_vecs,
            sparse_vectors=sparse_vecs,
        )

    def delete_file(self, file_path: str, wait: bool = True):
        self.repository.delete_by_file_path(file_path, wait=wait)
        self.file_repository.delete_by_file_path(file_path, wait=wait)
