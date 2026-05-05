from importlib import import_module
from typing import Any

__all__ = [
    "CollectionManager",
    "DataMapper",
    "QdrantRepository",
    "QdrantStore",
]


def __getattr__(name: str) -> Any:
    if name == "CollectionManager":
        return getattr(import_module("src.vectorstore.collection_manager"), name)
    if name == "DataMapper":
        return getattr(import_module("src.vectorstore.data_mapper"), name)
    if name == "QdrantRepository":
        return getattr(import_module("src.vectorstore.qdrant_repository"), name)
    if name == "QdrantStore":
        return getattr(import_module("src.vectorstore.qdrant_store"), name)
    raise AttributeError(f"module 'src.vectorstore' has no attribute {name!r}")
