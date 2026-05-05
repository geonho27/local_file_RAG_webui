# 최근에 추가/변경된 항목

## 2026-03-31 file-level retrieval + structured answer formatter
- `src/ingestion/file_profile.py`
  - 파일 단위 대표 프로필 생성 로직 추가
- `src/vectorstore/qdrant_store.py`
  - 파일 전용 컬렉션(`m4_files`) 업서트/교체 경로 추가
- `scripts/backfill_file_profiles.py`
  - 기존 문서에 대해 파일 프로필 백필 스크립트 추가
- `src/core/rag_pipeline.py`
  - file-level retrieval 우선 경로 추가
  - broad query 대응 파일 우선 선택 로직 추가
  - `find_file` 질문에 대해 `파일명 -> 핵심 정보 -> 근거` 고정 포맷 적용
  - `ask_info(time/date/person)` 질문에 대해 exact-value formatter 적용
  - 최종 `SOURCES`에서 top file 기준으로 잡음 결과 pruning 적용
  - file-profile 검색에서는 semantic/keyword 보조 질의를 제거하고 원문 질의만 사용하도록 정리

검증 로그(2026-03-31)
- `우리 전에 있던 비행기 시간표를 찾고싶은데`
  - `전자항공권.pdf`가 `SOURCES` 1, 2번으로 고정
  - `find_file` 고정 포맷 정상 출력
- `대만 비행기 출국 시간이 몇시인지 알려줘`
  - `전자항공권.pdf`가 `SOURCES` 1, 2번으로 고정
  - 시간 값 `15:20`이 원문 그대로 유지됨

운영 상태 메모(2026-03-31)
- 문서 전용 state 기준 `unchanged=609`, `new=16`
- `file_profile_backfill` 실패 1건은 encrypted PDF로 확인
- Qdrant collection counts
  - `m4_hybrid`: `5396`
  - `m4_files`: `618`
- 문서 전용 `full_sync` 재개 시 남은 16건은 임베딩 단계에서 장시간 정체되는 운영 병목 확인
- 운영 정책 변경: 잔여 16건 대형 PDF는 즉시 마감 대상에서 제외하고, 이후 릴리즈에서 순차 처리하기로 정리

## 2026-03-19 확장자별 문서 청킹 자동 라우팅
- `src/ingestion/chunk/__init__.py`
  - `CHUNKING_STRATEGY=code`에서 문서 라우팅 규칙 강화
  - 규칙:
    - `.pdf -> semantic`
    - `.md/.txt -> recursive`
    - 매우 짧은 문서(`DOC_SHORT_TEXT_CHARS` 이하) -> fixed fallback
    - 그 외 문서 -> `DOC_CHUNKING_STRATEGY` 기본 전략
- `src/core/config.py`, `.env.example`
  - `DOC_SHORT_TEXT_CHARS` 설정 추가(기본 `220`)

## 2026-03-19 포맷 확장 백로그 정리
- `TODO.md`
  - Phase 9(문서 포맷 확장) 추가
  - 대상 포맷 정리: `hwp`, `hwpx`, `docx`, `xlsx`
  - 완료 기준(성공률/실패리포트/증분 수렴) 추가
- `NEXT_STEPS.md`
  - 다음 백로그로 포맷 확장 항목 추가
  - 즉시 액션 순서 최신화(`full_sync -> 품질 검증 -> TODO 체크 -> 포맷 확장`)

## 2026-03-18 문서 청킹 전략 분리 + 실구현
- `src/ingestion/chunk/__init__.py`
  - `CHUNKING_STRATEGY=code`일 때 `SourceAwareChunker`로 라우팅하도록 변경
  - 코드는 `CodeChunker`, 문서는 `DOC_CHUNKING_STRATEGY`(`fixed|recursive|semantic`)로 분리
- `src/core/config.py`, `.env.example`
  - 문서 청킹 설정 추가
    - `DOC_CHUNKING_STRATEGY`
    - `DOC_SEMANTIC_SIM_THRESHOLD`
    - `DOC_SEMANTIC_MIN_CHARS`
    - `DOC_SEMANTIC_MIN_SENTENCES`
- `src/ingestion/chunk/recursive_chunking.py`
  - 문서용 재귀 청킹 실구현(헤더/문단/문장/단어 순 재귀 분할 + 하드 스플릿 + overlap)
- `src/ingestion/chunk/semantic_chunking.py`
  - 문장 임베딩 유사도 기반 의미 청킹 실구현
  - 의미 분할 실패 시 `recursive` 자동 fallback 추가
- `src/ingestion/chunk/fixed_chunking.py`
  - 공통 메타 보강(`chunk_method=fixed`, `char_start`, `char_end`)
- `scripts/check_document_chunking.py` 신규 추가
  - 문서 샘플 대상 청킹 메타/빈 청크/전략 분포 검증 자동화
- `COMMANDS.md`
  - 문서 청킹 검증 명령 추가

검증 로그(2026-03-18)
- 코드 청킹 점검(`src,scripts`): `missing required metadata=0`
  - `chunk methods: {'line_window': 42, 'ast_symbol': 77, 'ast_line_window': 6}`
- 문서 청킹 점검(`DOC_CHUNKING_STRATEGY=recursive`): `missing required metadata=0`, `empty chunks=0`
  - `chunk methods: {'recursive': 5168}`
- 문서 청킹 점검(`DOC_CHUNKING_STRATEGY=semantic`, 샘플 5): `missing required metadata=0`, `empty chunks=0`
  - `chunk methods: {'semantic': 58}`

## 2026-03-03 Phase 8 1차 구현 (코드 청킹)
- `src/ingestion/chunk/code_chunking.py` 신규 추가
  - Python AST 기반 함수/클래스 우선 분할
  - 과대 심볼 라인 윈도우 재분할
  - AST 실패/비Python 코드 fallback 라인 윈도우
  - 코드 메타데이터 추가(`symbol_type`, `symbol_name`, `parent_symbol`, `start_line`, `end_line`, `chunk_method`)
- `src/ingestion/chunk/__init__.py`
  - `CHUNKING_STRATEGY=code` 전략 추가
- `src/core/config.py`
  - 코드 청킹 파라미터 추가(`CODE_CHUNK_MAX_LINES`, `CODE_CHUNK_OVERLAP_LINES`, `CODE_MAX_SYMBOL_LINES`)
- `src/ingestion/file_loader.py`, `src/ingestion/loader.py`
  - `ext` 메타데이터 반영 및 `source_type=code` 라우팅 보강
- `.env`, `.env.example`
  - 코드 청킹 관련 환경변수 추가(`CHUNKING_STRATEGY=code` 포함)
- `scripts/check_code_chunking.py` 신규 추가
  - 코드 파일 샘플 기준 청킹/메타데이터 검증 자동화
  - 실행 검증: `--limit 5` 기준 `missing required metadata=0`

## 2026-03-03 문서 구조 정리
- `TODO.md`
  - 코드 최적화 청킹 구현 계획(Phase 8) 추가
  - 즉시 착수 순서 갱신(`code_chunking.py` 구현 중심)
- `IMPLEMENTATION_CHECKLIST.md`
  - 체크리스트 중심 문서에서 "전체 구조 + 파일별 역할" 문서로 재구성
  - `src/`, `scripts/`, `docker/`, `data/` 기준으로 파일 책임 명시

## 2026-03-02 검증 업데이트 (Phase 6)
- `scripts.full_sync --dry-run`으로 분류 시나리오 검증 완료
- 테스트 조건
  - `SCAN_ROOTS=/tmp/m4_phase6_case`
  - `INCLUDE_EXTENSIONS=.txt`
  - `--state-path=/tmp/m4_phase6_case/index_state.json`
- 결과
  - 신규 파일: `new=1`
  - 상태 저장 후 재실행: `unchanged=1`
  - 파일 수정 후: `modified=1` + 삭제-후-업서트 계획 생성 확인
  - 파일 삭제 후: `deleted=1` + 파일 경로 기반 삭제 계획 생성 확인

## 2026-03-02 운영 안정화 업데이트
- `src/core/m4_engine.py`
  - `model.encode`에 `batch_size=config.EMBED_BATCH_SIZE` 반영
  - 빈 입력 방어 로직 추가
- `scripts/_sync_lib.py`
  - 파일 처리 실패 수집(`stage`, `error_type`, `error`) 추가
  - 실패 리포트 JSON 저장/로드 유틸 추가
- `scripts/full_sync.py`, `scripts/index_all.py`, `scripts/index_new.py`
  - `--failure-report-path` 옵션 추가
  - 실패 파일이 있으면 state를 갱신하지 않도록 변경(다음 실행에서 재시도 가능)
- `scripts/retry_failed.py`
  - 실패 리포트 기반 재시도 스크립트 신규 추가
  - 재시도 성공 시 state 갱신, 실패 잔존 시 새 실패 리포트 생성
- `src/ingestion/loader.py`, `src/ingestion/file_loader.py`
  - 운영 스크립트 경로에서 PDF 로딩 실패를 예외로 전달해 리포트에 집계되도록 개선

## 2026-03-02 성능/재시도 검증 완료
- 배치 성능 테스트 실행(`EMBED_BATCH_SIZE=2/4/8/16`, `scripts.index_all`)
  - 1차 결과: `batch=8`이 가장 빠름(`real 13.17s`)
  - 메모리는 배치 증가에 따라 소폭 상승(약 `1.42GB -> 1.49GB`)
- 실패 리포트/재시도 경로 검증 완료
  - `scripts.full_sync --failure-report-path ...`
  - `scripts.retry_failed --report-path ...`
  - 실패 파일 존재 시 state 미갱신 정책 확인

## 2026-03-02 다문서 2차 성능 + 누적 재시도 검증
- 다문서(12 PDF) 벤치마크 완료(`scripts.index_all`, 배치별 3회)
  - `batch=2`: `40.39~41.31s` (평균 `40.85s`)
  - `batch=4`: `46.77~46.90s` (평균 `46.85s`)
  - `batch=8`: `52.61~53.22s` (평균 `52.92s`)
  - `batch=16`: `54.66~55.65s` (평균 `55.17s`)
  - 결론: 다문서 운영 기본값은 `EMBED_BATCH_SIZE=2`가 유리
- 다중 실패 후 부분 재시도 시나리오 검증 완료
  - `full_sync`: 실패 3건, `state updated=False`, `exit=1`
  - `retry_failed`(부분 복구): 실패 2건, `state updated=False`, `exit=1`
  - `retry_failed`(전체 복구): 실패 0건, `state updated=True`, `exit=0`

## 새로 추가된 스크립트
- `test_pipeline.py`: ingestion → upsert → 검색 통합 테스트
- `tune_search.py`: 하이브리드 검색 파라미터 튜닝용
- `test_rag_pipeline.py`: ingestion → upsert → 검색 → LLM 응답 통합 테스트
- `scripts/full_sync.py`: scan -> diff -> delete/upsert -> state commit 동기화
- `scripts/index_new.py`: 신규/수정 증분 인덱싱
- `scripts/index_all.py`: 전체 강제 재인덱싱
- `scripts/delete_doc.py`: 파일 단위 삭제(Qdrant + 상태 파일)
- `scripts/_sync_lib.py`: 운영 스크립트 공용 유틸

## 새로 추가된 모듈
- `src/llm/ollama_client.py`: 로컬 Ollama 호출 클라이언트
- `src/llm/__init__.py`
- `src/core/rag_pipeline.py`: 검색 결과 → LLM 응답 파이프라인
- `src/search/hybrid_engine.py`: 하이브리드 검색 + RRF
- `src/search/__init__.py`

## 변경된 주요 파일
- `src/core/m4_engine.py`
  - MPS 텐서를 CPU로 옮겨 sparse 변환 오류 해결
- `src/vectorstore/qdrant_repository.py`
  - `search` 대신 `query_points` 기반 검색으로 변경
- `docker/docker-compose.yml`
  - Qdrant 포트 로컬 바인딩 적용
- `src/ingestion/pipeline.py`
  - raw_docs 고정 경로 사용 및 파일 필터 적용
- `src/core/config.py`
  - 재귀 스캔 준비 설정 추가(`SCAN_ROOTS`, `INCLUDE_EXTENSIONS`, `EXCLUDE_DIRS`, `EXCLUDE_PATTERNS`)
  - macOS 제외 항목 반영(`.Spotlight-V100`, `.Trashes`, `.fseventsd`, `.TemporaryItems`, `.DS_Store`, `._*`, `Icon\\r`)
  - 운영 파라미터 추가(`MAX_FILE_MB`, `EMBED_BATCH_SIZE`, `SOURCE_TYPE_STRATEGY`)
- `.env.example`
  - 스캔/필터/배치 관련 환경변수 템플릿 추가
- `src/ingestion/discovery.py`
  - 재귀 스캔 구현(`os.walk`)
  - 디렉토리 가지치기(`EXCLUDE_DIRS`) 및 파일 패턴 제외(`EXCLUDE_PATTERNS`)
  - 확장자/파일 크기 필터 적용
  - 파일 메타데이터 생성(`file_path`, `file_name`, `ext`, `size`, `modified_at`, `file_hash`, `source_type`)
- `src/ingestion/state_store.py`
  - 상태 파일 로드/저장 유틸 구현
  - 원자적 저장(`tmp -> os.replace`) 반영
- `src/ingestion/diff_engine.py`
  - 증분 분류 엔진 구현(`new`, `modified`, `unchanged`, `deleted`)
  - 동기화 계획 생성(`delete_first_paths`, `delete_only_paths`, `upsert_files`)
  - 결정적 ID 정책 함수 추가(`deterministic_doc_id`, `deterministic_point_id`)
- `src/core/config.py`
  - 상태 파일 경로 설정 추가(`INDEX_STATE_PATH`)
- `src/ingestion/loader.py`
  - 파일 단위 메타데이터 추가(`file_path`, `file_hash`, `modified_at`, `source_type`)
  - `PDFLoader(file_meta=...)` 입력 지원으로 스캔 메타와 연동 가능
- `src/vectorstore/data_mapper.py`
  - 포인트 ID를 파일 경로 + 청크 인덱스 기반 결정적 ID로 변경
- `src/vectorstore/qdrant_repository.py`
  - 파일 경로 기반 삭제 메서드 추가(`delete_by_file_path`)
  - 수정 파일 공통 처리 경로 추가(`replace_file_points`: delete -> upsert)
- `src/vectorstore/qdrant_store.py`
  - 파일 단위 교체 업서트 메서드 추가(`replace_file_chunks`)
- `src/vectorstore/__init__.py`
  - 지연 import 방식으로 변경하여 패키지 import 시 임베딩 모델 초기화 부작용 제거
- `src/ingestion/file_loader.py`
  - PDF/텍스트/코드 파일 공통 로더 추가(운영 스크립트용)
- `TODO.md`
  - Phase 1/2/3/4/5 완료 체크 및 다음 착수 순서 갱신

## 문서 업데이트
- `start.md`: 최신 구조 반영(LLM/RAG 추가)
- `SEARCH_DESIGN.md`: 검색 레이어 설계 문서
- `IMPLEMENTATION_CHECKLIST.md`: 구현 상태 체크리스트
- `NEXT_STEPS.md`: 다음 단계 계획
- `RECENT_UPDATES.md`: 최신 변경 이력 반영
