# 검색 레이어 설계 (Hybrid Search)

## 목표
- Dense + Sparse 검색 결과를 결합해 안정적인 하이브리드 검색을 제공
- 메타데이터 필터를 통한 문서/페이지 범위 제한 지원
- 검색 결과를 단일 표준 포맷으로 반환

## 주요 구성 파일
- `src/search/hybrid_engine.py`
  - `HybridSearchEngine` 클래스 구현
  - 질의 → 임베딩 → Qdrant 검색 → RRF 병합
- `src/search/__init__.py`
  - `HybridSearchEngine` 공개(export)
- `src/vectorstore/qdrant_repository.py`
  - `search_dense()` / `search_sparse()` 헬퍼 메서드

## 검색 흐름
1) 입력 질의 문자열을 `M4Engine`으로 임베딩 생성
2) Dense 벡터로 Qdrant 검색
3) Sparse 벡터로 Qdrant 검색
4) RRF(Reciprocal Rank Fusion)으로 결과 병합
5) 표준 결과 포맷 반환

## 결과 포맷
```python
{
    "id": "<point_id>",
    "score": 0.1234,
    "payload": {
        "text": "...",
        "source": "...",
        "page_number": 1,
        "chunk_index": 0,
        "indexed_at": "..."
    }
}
```

## 필터 처리
- `metadata_filter`는 다음 두 방식 지원:
  - `dict`: 내부에서 Qdrant `Filter`로 변환
  - `models.Filter`: 그대로 전달

예시:
```python
engine.search(
    "질의",
    metadata_filter={"source": "전자항공권.pdf", "page_number": 3},
)
```

## 사용 예
```python
from src.search import HybridSearchEngine

engine = HybridSearchEngine()
results = engine.search("검색 질의", top_k=5)
```

## 향후 확장 아이디어
- 스코어 정규화(검색 결과 간 편차 보정)
- BM25 vs Dense 가중치 튜닝 파라미터화
- 메타데이터 필터의 범위 조건(날짜/페이지 범위)
- 검색 결과에 대한 rerank 모델 적용
