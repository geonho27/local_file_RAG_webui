M4_Private_RAG/
├── docker/                       # 인프라 관리 (Qdrant 서버)
│   └── docker-compose.yml
├── data/                         # 로컬 영구 저장소
│   ├── raw_docs/                 # 사용자 PDF 파일
│   └── qdrant_storage/           # Qdrant 실제 DB 파일
├── src/
│   ├── core/                     # 공통 설정 및 하드웨어 엔진
│   │   ├── config.py             # 환경 변수/경로/필터 설정
│   │   ├── m4_engine.py          # BGE-M3 임베딩 (Dense + Sparse)
│   │   ├── rag_pipeline.py       # 검색 결과 → LLM 응답 파이프라인
│   │   └── m4_check.py
│   ├── ingestion/                # 데이터 주입 레이어
│   │   ├── loader.py             # PDF 로딩 및 페이지 메타데이터
│   │   ├── pipeline.py           # raw_docs → chunking 실행
│   │   └── chunk/                # 청킹 전략 폴더
│   │       ├── base.py
│   │       ├── fixed_chunking.py
│   │       ├── semantic_chunking.py
│   │       ├── recursive_chunking.py
│   │       └── agentic_chunking.py
│   ├── vectorstore/              # 벡터 DB 관리 레이어
│   │   ├── __init__.py
│   │   ├── collection_manager.py # 컬렉션 스키마/하이브리드 설정
│   │   ├── data_mapper.py        # Chunk ↔ Point 변환
│   │   ├── qdrant_repository.py  # 저장/검색 입출력
│   │   └── qdrant_store.py        # 임베딩 → upsert 연결
│   ├── search/                   # 검색 레이어
│   │   ├── __init__.py
│   │   └── hybrid_engine.py       # 하이브리드 검색 + RRF
│   ├── llm/                      # LLM 인터페이스
│   │   ├── __init__.py
│   │   └── ollama_client.py       # 로컬 Ollama 호출
├── .env.example
├── .gitignore
├── IMPLEMENTATION_CHECKLIST.md
└── SEARCH_DESIGN.md

※ .env는 로컬에서만 사용하며 깃에 포함하지 않습니다.

____________________________________________________________________

모듈별 핵심 기능 요약
1) core/m4_engine.py
- BGE-M3 임베딩 생성 (Dense + Sparse)
- MPS 자동 선택 (없으면 CPU)

2) ingestion/loader.py + ingestion/chunk/*
- PDF 로딩 및 페이지 메타데이터 생성
- Fixed 청킹 기본 구현 (다른 전략은 예정)

3) vectorstore/*
- collection_manager: 스키마 및 하이브리드 설정
- data_mapper: Chunk → Qdrant Point 변환
- qdrant_repository: 실제 업서트/검색 처리
- qdrant_store: 임베딩 → 저장 파이프 연결

4) search/hybrid_engine.py
- 하이브리드 검색(Dense + Sparse) + RRF 랭킹
- 사용 예:
```python
from src.search import HybridSearchEngine

engine = HybridSearchEngine()
results = engine.search("검색 질의", top_k=5)
```

5) core/rag_pipeline.py + llm/ollama_client.py
- 검색 결과를 LLM 프롬프트로 연결
- Ollama 로컬 모델을 통한 응답 생성
- 사용 예:
```python
from src.core.rag_pipeline import RagPipeline

rag = RagPipeline()
result = rag.answer("전자항공권에 대해 요약해줘")
print(result["answer"])
```

____________________________________________________________________

메타데이터 기본 스키마
- source: 파일명 (예: M4_Spec.pdf)
- page_number: 페이지 번호
- chunk_index: 파일 내 청크 순서
- indexed_at: 인덱싱 시간
- summary: (Agentic 예정) 한 줄 요약

____________________________________________________________________

예정 구조(계획)
- scripts/: 인덱싱/재인덱싱 CLI

____________________________________________________________________
(1/25일 수정 관련된 내용들 )
[이번에 반영된 코드 수정]

m4_engine.py에서 MPS 텐서를 cpu()로 옮겨 sparse 변환 오류 해결.
qdrant_repository.py에서 search 대신 query_points를 사용하도록 변경(현재 qdrant-client API 기준).
중요

베이스 파이썬(Anaconda)에는 NumPy 호환성 충돌이 있어서, 앞으로는 반드시 venv로 실행해야 안정적이야.
실행 예: python -m src.ingestion.pipeline

search_dense: dense 임베딩(semantic similarity) 기반 검색
search_sparse: sparse 벡터(BM25 유사) 기반 검색
