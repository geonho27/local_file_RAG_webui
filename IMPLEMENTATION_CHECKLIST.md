# 구현 구조 및 파일 역할

이 문서는 체크박스 중심이 아니라, 현재 프로젝트의 전체 구조와 각 파일 역할을 기록하는 기준 문서다.

/Users/igeonho/Documents → 7개
/Users/igeonho/Desktop → 16,151개
/Users/igeonho/Downloads → 1,888개


## 1) 최상위 구조
```text
M4_Local_RAG/
├── docker/
├── data/
├── scripts/
├── src/
├── .env / .env.example
├── COMMANDS.md
├── TODO.md
├── NEXT_STEPS.md
├── RECENT_UPDATES.md
├── SEARCH_DESIGN.md
├── start.md
├── test_pipeline.py
├── test_rag_pipeline.py
└── tune_search.py
```

## 2) 루트 파일 역할
| 경로 | 역할 |
|---|---|
| `.env` | 로컬 실행 환경변수(스캔 루트, 확장자, 배치, 상태 파일 경로 등) |
| `.env.example` | 공유용 템플릿 환경변수 |
| `COMMANDS.md` | 운영/테스트 명령어 모음 |
| `TODO.md` | 구현 계획 및 단계별 진행 상태 |
| `NEXT_STEPS.md` | 다음 작업 및 완료 이력 |
| `RECENT_UPDATES.md` | 최근 변경 이력 로그 |
| `SEARCH_DESIGN.md` | 검색 레이어 설계 문서 |
| `start.md` | 프로젝트 개요/초기 안내 |
| `test_pipeline.py` | 인덱싱 + 검색 통합 테스트 |
| `test_rag_pipeline.py` | 인덱싱 + 검색 + LLM 응답 통합 테스트 |
| `tune_search.py` | 검색 파라미터 튜닝 실험 스크립트 |

## 3) 인프라/데이터 역할
| 경로 | 역할 |
|---|---|
| `docker/docker-compose.yml` | Qdrant 컨테이너 실행/포트/볼륨 설정 |
| `data/raw_docs/` | 기본 원본 문서 저장 경로 |
| `data/qdrant_storage/` | Qdrant 실제 벡터 DB 저장소 |
| `data/index_state.json` | 증분 인덱싱 상태 파일(기본) |
| `data/reports/` | 벤치 로그/실패 리포트/스캔 프리뷰 저장 |

## 4) src 구조와 파일 역할

### 4-1) `src/core`
| 경로 | 역할 |
|---|---|
| `src/core/config.py` | 공통 설정 로드(.env 기반), 스캔/필터/배치/경로 파라미터 정의 |
| `src/core/m4_check.py` | M4 환경 점검 유틸 |
| `src/core/m4_engine.py` | BGE-M3 임베딩 생성(Dense + Sparse), 배치 사이즈 반영 |
| `src/core/rag_pipeline.py` | 검색 결과를 LLM 프롬프트로 연결하는 RAG 파이프라인 |

### 4-2) `src/ingestion`
| 경로 | 역할 |
|---|---|
| `src/ingestion/pipeline.py` | 기본 ingestion 실행 진입점(raw_docs 기준) |
| `src/ingestion/loader.py` | PDF 로딩, 페이지별 메타데이터 생성 |
| `src/ingestion/file_loader.py` | 파일 타입별 로딩(PDF + 텍스트/코드) |
| `src/ingestion/discovery.py` | 재귀 스캔, 확장자/패턴/크기 필터, 해시/메타 생성 |
| `src/ingestion/state_store.py` | 상태 파일 로드/저장(원자적 저장) |
| `src/ingestion/diff_engine.py` | new/modified/unchanged/deleted 분류 + 동기화 계획 |

### 4-3) `src/ingestion/chunk`
| 경로 | 역할 |
|---|---|
| `src/ingestion/chunk/base.py` | 청커 공통 인터페이스 및 공통 메타(`chunk_index`, `indexed_at`) |
| `src/ingestion/chunk/fixed_chunking.py` | 고정 길이 청킹(문서 fallback/호환 전략) |
| `src/ingestion/chunk/code_chunking.py` | 코드 전용 청킹(AST + 라인 윈도우 fallback + 코드 메타데이터) |
| `src/ingestion/chunk/recursive_chunking.py` | 문서용 재귀 청킹(헤더/문단/문장 우선 + 하드 스플릿 fallback) |
| `src/ingestion/chunk/semantic_chunking.py` | 문서용 의미 청킹(문장 임베딩 유사도 기반 + recursive fallback) |
| `src/ingestion/chunk/agentic_chunking.py` | 에이전틱 청킹 플레이스홀더(미구현) |
| `src/ingestion/chunk/__init__.py` | 전략 선택 + 소스 타입 라우팅(`code`/`document`) |

### 4-4) `src/vectorstore`
| 경로 | 역할 |
|---|---|
| `src/vectorstore/collection_manager.py` | Qdrant 컬렉션 스키마/하이브리드 벡터 설정 |
| `src/vectorstore/data_mapper.py` | Chunk -> Qdrant Point 변환, deterministic point ID |
| `src/vectorstore/qdrant_repository.py` | Qdrant CRUD/검색, 파일 경로 기반 삭제 |
| `src/vectorstore/qdrant_store.py` | 임베딩 -> 업서트 연결 서비스 레이어 |
| `src/vectorstore/__init__.py` | 패키지 export/지연 import |

### 4-5) `src/search`
| 경로 | 역할 |
|---|---|
| `src/search/hybrid_engine.py` | Dense/Sparse 하이브리드 검색 + RRF |
| `src/search/__init__.py` | 검색 모듈 export |

### 4-6) `src/llm`
| 경로 | 역할 |
|---|---|
| `src/llm/ollama_client.py` | 로컬 Ollama 모델 호출 클라이언트 |
| `src/llm/__init__.py` | LLM 모듈 export |

## 5) scripts 구조와 파일 역할
| 경로 | 역할 |
|---|---|
| `scripts/full_sync.py` | scan -> diff -> delete/upsert -> state 커밋 |
| `scripts/index_new.py` | 신규/수정 파일 증분 인덱싱 진입점 |
| `scripts/index_all.py` | 전체 강제 재인덱싱 |
| `scripts/delete_doc.py` | 파일 단위 삭제(Qdrant + state) |
| `scripts/retry_failed.py` | 실패 리포트 기반 재시도 |
| `scripts/check_code_chunking.py` | 코드 청킹 메타데이터/분할 품질 점검 스크립트 |
| `scripts/check_document_chunking.py` | 문서 청킹 메타데이터/분할 품질 점검 스크립트 |
| `scripts/_sync_lib.py` | 동기화 공통 유틸(요약, 업서트, 실패 리포트 I/O) |
| `scripts/__init__.py` | scripts 패키지 초기화 |

## 6) 현재 미구현/개선 예정 포인트
| 항목 | 현재 상태 |
|---|---|
| 코드 최적화 청킹(AST + 함수/클래스 + fallback) | 1차 구현 완료, 검증/튜닝 진행 예정 |
| 문서 청킹(`recursive`/`semantic`) | 구현 완료 (`DOC_CHUNKING_STRATEGY`로 선택) |
| `agentic` 청커 | 플레이스홀더만 존재 |
| 검색/응답 품질 평가셋 자동 회귀 | 미구현 |
| 운영 대시보드/CLI UX | 미구현 |
