from qdrant_client.http import models
import uuid

from src.ingestion.diff_engine import deterministic_point_id


def _to_list(vec):
    if hasattr(vec, "tolist"):
        return vec.tolist()
    return list(vec)


class DataMapper:
    @staticmethod
    def to_point(
        chunk: dict,
        dense_vec,
        sparse_vec: models.SparseVector,
        index: int,
    ) -> models.PointStruct:
        metadata = chunk.get("metadata", {})
        file_path = metadata.get("file_path")
        chunk_index = metadata.get("chunk_index", index)
        if file_path:
            point_id = deterministic_point_id(file_path, int(chunk_index))
        else:
            source = metadata.get("source", "unknown")
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{source}_{chunk_index}"))

        return models.PointStruct(
            id=point_id,
            vector={
                "dense": _to_list(dense_vec),
                "bm25": sparse_vec,
            },
            payload={
                "text": chunk.get("text", ""),
                **metadata,
            },
        )
