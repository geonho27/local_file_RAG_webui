import numpy as np
import torch
from sentence_transformers import SentenceTransformer
from src.core import config


class M4Engine:
    def __init__(self):
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        # BGE-M3는 다국어 및 하이브리드(Dense/Sparse/ColBERT)를 지원하는 만능 모델입니다.
        self.model = SentenceTransformer(config.EMBEDDING_MODEL, device=self.device)

    def _build_sparse_vectors(self, texts: list[str], token_embeddings) -> list[dict]:
        tokenizer = self.model.tokenizer
        sparse_vectors: list[dict] = []
        skip_ids = {
            tokenizer.cls_token_id,
            tokenizer.sep_token_id,
            tokenizer.pad_token_id,
            tokenizer.unk_token_id,
        }

        for text, emb in zip(texts, token_embeddings):
            token_ids = tokenizer(
                text, truncation=True, return_tensors="pt"
            )["input_ids"][0].tolist()
            # sparse 백터를 만들고 파이썬 리스트/Numpy 연산으로 가중치를 계산하고 결과를 Qdrant 넣음
            # but MPS 텐서는 Numpy로 바로 변환이 안되어 먼저 MPU를 돌리고 후처리(가중치 집계)는 CPU로 처리함
            # MPU를 쓰면 임배딩 계산용 GPU 가속기라 보면 됨
            if isinstance(emb, torch.Tensor):
                emb_array = emb.detach().cpu().numpy()
            else:
                emb_array = np.asarray(emb)
            if emb_array.ndim == 1:
                weights = emb_array.tolist()
            else:
                weights = np.linalg.norm(emb_array, axis=1).tolist()

            if len(weights) != len(token_ids):
                min_len = min(len(weights), len(token_ids))
                weights = weights[:min_len]
                token_ids = token_ids[:min_len]

            aggregated: dict[int, float] = {}
            for token_id, weight in zip(token_ids, weights):
                if token_id in skip_ids:
                    continue
                if weight <= 0:
                    continue
                aggregated[token_id] = aggregated.get(token_id, 0.0) + float(weight)

            if aggregated:
                indices = sorted(aggregated)
                values = [aggregated[i] for i in indices]
            else:
                indices = []
                values = []

            sparse_vectors.append({"indices": indices, "values": values})

        return sparse_vectors

    @staticmethod
    def _effective_batch_size(batch_size: int | None) -> int:
        if batch_size is not None and batch_size > 0:
            return batch_size
        if config.EMBED_BATCH_SIZE > 0:
            return config.EMBED_BATCH_SIZE
        return 8

    def get_hybrid_embeddings(self, texts: list[str], batch_size: int | None = None):
        """Dense 벡터와 Sparse(BM25용) 벡터를 동시에 생성합니다."""
        if not texts:
            return [], []

        effective_batch_size = self._effective_batch_size(batch_size)

        # 1. Dense 벡터 생성
        dense_vecs = self.model.encode(
            texts,
            normalize_embeddings=True,
            batch_size=effective_batch_size,
            show_progress_bar=False,
        )

        # 2. Sparse 벡터(BM25 역할) 생성
        # BGE-M3의 토큰 임베딩을 활용해 단어 가중치를 계산합니다.
        token_embeddings = self.model.encode(
            texts,
            output_value="token_embeddings",  # 토큰별 가중치 계산을 위함
            batch_size=effective_batch_size,
            show_progress_bar=False,
        )

        sparse_vecs = self._build_sparse_vectors(texts, token_embeddings)
        return dense_vecs, sparse_vecs


# 어디서든 불러다 쓸 수 있게 인스턴스 생성
m4_engine = M4Engine()
