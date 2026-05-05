# TODO

## 목적
- 로컬 저장소(문서 + 코드 파일)를 재귀 스캔하고, 증분 인덱싱 기반으로 Qdrant와 동기화한다.
- 신규/수정/삭제를 자동 처리하는 운영 스크립트(`full_sync`)를 완성한다.

## Phase 1. Config 확장
- [x] `src/core/config.py`에 스캔 관련 설정 추가
- [x] `SCAN_ROOTS` (복수 루트 지원)
- [x] `INCLUDE_EXTENSIONS` (`.pdf`, `.md`, `.txt`, `.py`, `.js`, `.ts` 등)
- [x] `EXCLUDE_DIRS` (`.git`, `.venv`, `node_modules`, `Library` 등)
- [x] `EXCLUDE_PATTERNS` (`*.tmp`, `*.log`, `.DS_Store`, `._*`, `Icon\r` 등)
- [x] macOS 시스템 폴더 제외: `.Spotlight-V100`, `.Trashes`, `.fseventsd`, `.TemporaryItems`
- [x] `MAX_FILE_MB`, `EMBED_BATCH_SIZE` 설정
- [x] (선택) 문서/코드 분리 전략: `source_type` 또는 컬렉션 분리

완료 기준
- [x] 설정값만 바꿔 스캔 대상과 필터 규칙을 제어할 수 있다.

## Phase 2. 재귀 스캔 + 파일 지문(Fingerprint)
- [x] `src/ingestion/discovery.py` 생성
- [x] 재귀 스캔 함수 구현 (`Path.rglob` 또는 `os.walk`)
- [x] 디렉토리 가지치기(prune): `EXCLUDE_DIRS` 즉시 제외
- [x] 파일 필터 구현: 확장자/패턴/크기
- [x] 파일 메타데이터 생성: `file_path`, `file_name`, `ext`, `size`, `modified_at`, `file_hash(sha256)`

완료 기준
- [x] 스캔 결과가 표준 dict 리스트로 반환된다.
- [x] 제외 디렉토리/패턴이 의도대로 동작한다.

## Phase 3. 증분 인덱싱 엔진
- [x] 상태 파일 경로 정의: `data/index_state.json`
- [x] 상태 로드/저장 유틸 구현 (`src/ingestion/state_store.py`)
- [x] Diff 엔진 구현 (`src/ingestion/diff_engine.py`)
- [x] 분류: `new`, `modified`, `unchanged`, `deleted`
- [x] 상태 저장은 원자적 갱신(temporary file -> rename)
- [x] ID 정책 확정: `doc_id=UUID5(file_path)`, `point_id=UUID5(doc_id:chunk_index)`
- [x] 변경 파일 처리 정책: `file_path` 기준 기존 포인트 삭제 후 upsert
- [x] `file_hash`는 payload/상태 비교용으로 저장 (ID에 직접 결합하지 않음)

완료 기준
- [x] 같은 데이터 재실행 시 `unchanged` 대부분으로 분류된다.
- [x] 파일 내용 변경 시 `modified`로 정확히 분류된다.
- [x] `modified` 파일 재인덱싱 시 중복 포인트가 남지 않는다.

## Phase 4. 메타데이터 표준화 + 인덱싱 반영
- [x] `loader/chunker/data_mapper`에 파일 단위 메타데이터 반영
- [x] Qdrant payload 표준 필드 추가
- [x] 필수 필드: `file_path`, `file_hash`, `modified_at`, `source_type`, `chunk_index`
- [x] 포인트 ID 정책 구현(파일/청크 기준 deterministic ID)
- [x] 파일 수정 시 `delete(filter:file_path) -> upsert` 경로를 공통 함수화

완료 기준
- [x] Qdrant payload만으로 파일 추적/삭제가 가능하다.
- [x] Qdrant만 조회해도 파일 단위 정합성 확인이 가능하다.

## Phase 5. 운영 스크립트 구현
- [x] `scripts/index_all.py` 생성 (전체 강제 인덱싱)
- [x] `scripts/index_new.py` 생성 (신규/수정만 인덱싱)
- [x] `scripts/delete_doc.py` 생성 (특정 파일 삭제 + 상태 반영)
- [x] `scripts/full_sync.py` 생성 (scan -> diff -> upsert/delete -> state commit)
- [x] 각 스크립트에 `--dry-run` 옵션 추가
- [x] Qdrant 삭제 로직 고정: `qdrant_client.delete(..., points_selector=models.Filter(...file_path...))`

완료 기준
- [x] 한 번의 `full_sync` 실행으로 신규/수정/삭제가 모두 반영된다.
- [x] 로컬에서 삭제된 파일이 Qdrant에서도 파일 단위로 정리된다.

## Phase 6. 테스트 및 검증
- [x] 스모크 테스트: 작은 폴더로 전체 동작 확인
- [x] 변경 테스트: 파일 수정 후 `modified` 처리 확인
- [x] 삭제 테스트: 파일 삭제 후 Qdrant 정리 확인
- [x] 성능 테스트: 배치 사이즈별 처리 시간/메모리 비교

완료 기준
- [x] 3회 이상 반복 실행 시 상태 일관성 유지
- [x] 실패 파일이 리포트에 남고 재시도 가능

검증 로그(2026-03-02, dry-run)
- `SCAN_ROOTS=/tmp/m4_phase6_case`, `INCLUDE_EXTENSIONS=.txt`, `--state-path=/tmp/m4_phase6_case/index_state.json`
- 1회차(신규): `new=1`
- 상태 시드 후 2회차(동일): `unchanged=1`
- 파일 수정 후 3회차: `modified=1` + `delete_by_file_path=1`
- 파일 삭제 후 4회차: `deleted=1` + `delete_by_file_path=1`

성능 로그(2026-03-02, 실제 실행)
- 명령: `for b in 2 4 8 16; do /usr/bin/time -l env EMBED_BATCH_SIZE=$b .venv/bin/python -m scripts.index_all; done`
- 결과 요약
  - batch=2: `real 15.94s`, max RSS `1415495680`
  - batch=4: `real 13.30s`, max RSS `1487273984`
  - batch=8: `real 13.17s`, max RSS `1490485248`
  - batch=16: `real 13.57s`, max RSS `1490976768`
- 1차 결론: 현 데이터셋(1파일/22청크) 기준 `EMBED_BATCH_SIZE=8` 권장

성능 로그(2026-03-02, 다문서 2차 실행: 12파일/반복 3회)
- 명령: `for b in 2 4 8 16; do for r in 1 2 3; do /usr/bin/time -l env SCAN_ROOTS=/tmp/m4_bench_docs INCLUDE_EXTENSIONS=.pdf EMBED_BATCH_SIZE=$b .venv/bin/python -m scripts.index_all; done; done`
- 결과 요약(실측)
  - batch=2: `real 41.31 / 40.86 / 40.39s` (평균 `40.85s`)
  - batch=4: `real 46.87 / 46.77 / 46.90s` (평균 `46.85s`)
  - batch=8: `real 52.94 / 52.61 / 53.22s` (평균 `52.92s`)
  - batch=16: `real 54.66 / 55.20 / 55.65s` (평균 `55.17s`)
  - max RSS: 대체로 `~1.3GB ~ 1.49GB`
- 2차 결론: 다문서 기준 운영 기본값은 `EMBED_BATCH_SIZE=2` 권장

실패 리포트/재시도 검증(2026-03-02)
- `scripts.full_sync --failure-report-path ...`로 실패 리포트 생성 경로 확인
- `scripts.retry_failed --report-path ...`로 재시도 경로 확인
- 실패 파일 존재 시 state 미갱신 정책 동작 확인
- 다중 실패 후 부분 재시도 실측 결과
  - 1차 `full_sync`: `failed files=3`, `state updated=False`, `exit=1`
  - 2차 `retry_failed`(1개 복구): `failed files=2`, `state updated=False`, `exit=1`
  - 3차 `retry_failed`(모두 복구): `failed files=0`, `state updated=True`, `exit=0`

## Phase 7. 문서 업데이트 규칙 반영
- [x] 파일 추가/수정 시 `IMPLEMENTATION_CHECKLIST.md` 갱신
- [x] `NEXT_STEPS.md` 완료 항목에 날짜 이력 누적
- [x] 최근 변경 요약은 `RECENT_UPDATES.md`에 반영

완료 기준
- [x] 코드 변경과 문서 상태가 항상 동기화된다.

## Phase 8. 코드 최적화 청킹(계층형 하이브리드)
- [x] `src/ingestion/chunk/code_chunking.py` 추가
- [x] 1차 분할: Python `ast` 기반 함수/클래스 단위 청킹
- [x] 2차 분할: 과대 청크(토큰/라인 기준) 라인 윈도우 재분할
- [x] 3차 보정: AST 파싱 실패 파일은 라인 윈도우 fallback
- [x] 코드 청크 메타데이터 확장
- [x] 필수: `symbol_type`, `symbol_name`, `parent_symbol`, `start_line`, `end_line`, `chunk_method`
- [x] `src/ingestion/chunk/__init__.py`에 `code` 전략 추가
- [x] `src/ingestion/file_loader.py`의 `source_type=code` 흐름과 청커 라우팅 연결
- [x] `src/core/config.py`에 코드 청킹 파라미터 추가
- [x] 적용: `CODE_CHUNK_MAX_LINES`, `CODE_CHUNK_OVERLAP_LINES`, `CODE_MAX_SYMBOL_LINES`
- [x] 검증 스크립트 추가: 코드 파일 10개 기준 분할/메타/검색 품질 확인

완료 기준
- [ ] 코드 검색 결과에 함수/클래스 단위 컨텍스트가 우선 노출된다.
- [ ] 대형 파일에서도 파싱 실패 없이 fallback으로 인덱싱이 완료된다.
- [ ] Qdrant payload에서 코드 청크 위치(start/end line) 추적이 가능하다.

## 즉시 착수 순서 (권장)
1. 코드 질의 샘플로 검색 품질 확인(함수/클래스 단위 컨텍스트 노출)
2. 결과 기반 파라미터 미세조정(`CODE_CHUNK_MAX_LINES`, `CODE_MAX_SYMBOL_LINES`)
3. 필요 시 언어 확장(Tree-sitter) 설계

## Phase 9. 문서 포맷 확장(백로그)
- [ ] 오피스/한글 포맷 지원 대상 확정
- [ ] 1차 지원: `docx`, `xlsx`, `hwp`, `hwpx`
- [ ] `src/ingestion/file_loader.py`에 포맷별 로더 연결
- [ ] 포맷별 텍스트 추출 실패 리포트 표준화(`stage=load`)
- [ ] 스캔 확장자 기본값/예시 업데이트(`.env.example`)
- [ ] 포맷별 청킹 라우팅 규칙 정의
- [ ] 예: `pdf -> semantic`, `md/txt/docx/hwp/hwpx -> recursive`, `xlsx -> sheet/row 단위`

완료 기준
- [ ] 샘플 파일셋(각 포맷 3개 이상)에서 인덱싱 성공률 95% 이상
- [ ] 실패 파일은 `failure_report`에 원인과 파일 경로가 기록된다
- [ ] `scripts.full_sync` 2회 연속 실행 시 `unchanged`로 수렴한다

## Phase 10. RAG 검색/응답 안정화
- [x] 파일 전용 프로필 컬렉션(`m4_files`) 추가
- [x] broad query 대응용 file-level retrieval 연결
- [x] `find_file` 질문에 대해 `파일명 -> 핵심 정보 -> 근거` 고정 포맷 적용
- [x] `ask_info(time/date/person)` 질문에 대해 근거 기반 exact-value formatter 적용
- [x] 최종 `SOURCES`에서 상위 파일 기준으로 잡음 결과 정리

완료 기준
- [x] 문서명을 말하지 않은 broad query에서도 관련 파일이 상위에 선택된다.
- [x] `find_file` 질문은 자유생성 대신 고정 포맷으로 응답한다.
- [x] 시간/날짜/이름 값이 LLM 생성 중 손실되지 않고 원문 그대로 유지된다.

## Phase 11. 문서 운영 마감
- [ ] 문서 상태파일 기준 잔여 문서 동기화 마감
- [ ] `file_profile_backfill` 실패 1건(encrypted PDF) 처리 정책 확정
- [ ] 대형 PDF 릴리즈 분할 처리 정책 문서화
- [ ] 문서 전용 state/Qdrant 상태 기준으로 재실행 시 `unchanged` 수렴 확인

완료 기준
- [ ] 즉시 운영 대상과 릴리즈 이관 대상(대형 PDF)이 분리되어 관리된다.
- [ ] 문서 동기화 재실행 시 현재 운영 대상만 기준으로 `unchanged` 수렴이 확인된다.
- [ ] 암호화/손상 문서는 failure report에 원인이 명확히 남는다.
- [ ] 운영 상태와 문서(`NEXT_STEPS.md`, `RECENT_UPDATES.md`)가 일치한다.

운영 메모
- 현재 문서 전용 state 기준 `unchanged=609`, `new=16`
- 잔여 16건은 대형 PDF 위주로, 재개 시 임베딩 단계에서 장시간 정체 확인
- 따라서 잔여 대형 PDF는 즉시 마감 대상이 아니라 이후 릴리즈 단위로 순차 처리한다
