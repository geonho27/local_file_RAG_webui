from qdrant_client import QdrantClient
from qdrant_client.http import models


class CollectionManager:
    def __init__(self, client: QdrantClient, name: str, dense_dim: int):
        self.client = client
        self.name = name
        self.dense_dim = dense_dim

    def ensure_collection(self) -> None:
        if self.client.collection_exists(self.name):
            return

        self.client.create_collection(
            collection_name=self.name,
            vectors_config={
                "dense": models.VectorParams(
                    size=self.dense_dim,
                    distance=models.Distance.COSINE,
                ),
            },
            sparse_vectors_config={
                "bm25": models.SparseVectorParams(),
            },
        )
