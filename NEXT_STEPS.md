# 다음 진행 단계 (2026-03-31 기준)

## 현재 상태
- Qdrant 로컬 운영 중
- 문서 전용 state 기준 현재 `unchanged=609`, `new=16`
- 파일 프로필 컬렉션(`m4_files`) 운영 중
- broad query 대응 file-level retrieval + structured answer formatter 적용 완료
- 문서 잔여 16건은 대형 PDF 위주이며 재개 시 임베딩 단계에서 장시간 정체됨
- `file_profile_backfill` 실패 1건은 encrypted PDF로 확인됨

## 바로 할 일
1. 대형 PDF를 운영 마감 대상에서 제외하고 릴리즈 분할 처리 정책 확정
2. `file_profile_backfill` 실패 1건(encrypted PDF) 처리 정책 정리
3. 코드 청킹 Phase 8 완료 기준 검증
4. 포맷 확장 백로그(`docx`, `xlsx`, `hwp`, `hwpx`) 착수 여부 결정

## 권장 순서
1. 현재 문서 전용 `full_sync --dry-run` 결과를 기준 상태로 유지
2. 대형 PDF 16건은 릴리즈 백로그로 이관
3. encrypted PDF 1건은 skip/failure 정책으로 유지
4. 코드 검색 품질/대형 파일 fallback/라인 메타 Phase 8 체크
5. 포맷 확장 설계 착수

## 대형 PDF 처리 원칙
- 지금 운영 마감은 `609`건 기준으로 본다
- 잔여 `16`건 대형 PDF는 추후 릴리즈에서 소량씩 처리한다
- 릴리즈 단위 처리 시에는 폴더 또는 파일 목록을 좁혀서 별도 state로 실행한다
- 대형 PDF 처리 중 장시간 정체가 생기면 즉시 중단하고 다음 릴리즈로 넘긴다

## 완료 이력
- 2026-03-02: 통합 테스트 스크립트 추가 완료 (`test_pipeline.py`)
- 2026-03-02: 검색 품질 1차 튜닝 완료 (`tune_search.py`)
- 2026-03-02: LLM 응답 파이프라인 연결 완료 (`src/core/rag_pipeline.py`, `src/llm/ollama_client.py`, `test_rag_pipeline.py`)
- 2026-03-02: 운영용 스크립트 추가 완료 (`scripts/index_all.py`, `scripts/index_new.py`, `scripts/delete_doc.py`, `scripts/full_sync.py`)
- 2026-03-02: Phase 6 검증/재시도 시나리오 완료
- 2026-03-03: Phase 8 1차 구현 완료 (`code_chunking.py`, `scripts/check_code_chunking.py`)
- 2026-03-18: 문서 청킹 실구현 완료 (`recursive_chunking.py`, `semantic_chunking.py`, `scripts/check_document_chunking.py`)
- 2026-03-19: 문서 포맷 확장 백로그 정리 (`hwp/hwpx/docx/xlsx`)
- 2026-03-31: file-level retrieval + `m4_files` 운영 적용
- 2026-03-31: `find_file` structured answer formatter 적용
- 2026-03-31: `ask_info(time/date/person)` exact-value formatter 적용
- 2026-03-31: 최종 `SOURCES` 노이즈 pruning 적용
- 2026-03-31: 대형 PDF는 운영 마감 대상에서 분리하고 릴리즈 단위 처리 정책으로 전환
