# M4 Local RAG 웹 제품 기획서

- 작성일: 2026-04-24
- 전제: 여기서 말하는 "웹"은 기존 로컬 RAG 엔진을 브라우저 기반 제품으로 확장하는 것을 의미한다. 단순 소개용 사이트를 뜻하지 않는다.
- 목표: 현재 로컬 RAG 코어를 채팅, 검색, 인덱싱 운영이 가능한 웹 제품으로 전환한다.

## 1. 제품 요약

`M4 Local RAG Web`은 개인 문서와 코드 파일을 검색하고, 근거 기반 질문응답을 수행하며, 인덱싱 상태를 브라우저에서 관리할 수 있는 로컬 퍼스트 지식 워크스페이스다.

이 제품은 현재 저장소의 강점을 그대로 활용해야 한다.

- 하이브리드 검색: `src/search/hybrid_engine.py`
- 근거 기반 응답 파이프라인: `src/core/rag_pipeline.py`
- 증분 인덱싱 및 동기화: `scripts/full_sync.py`
- 파일 단위 retrieval 및 구조화된 응답 포맷: `RECENT_UPDATES.md`
- 로컬 추론 및 저장소: Ollama + Qdrant

권장 포지셔닝:

- "개인 문서와 코드를 위한 프라이빗 지식 검색 챗"
- "내 PC에서 실행되고, 내 파일을 근거로 답변하는 로컬 RAG"
- "실무에서 쓸 만큼 빠르고, 근거를 확인할 수 있어 신뢰 가능한 도구"

## 2. 지금 이 제품이 유효한 이유

2026-04-24 기준으로 확인한 자료를 보면, 현재 방향은 최신 RAG 제품 흐름과 잘 맞는다.

- Microsoft Learn은 최신 RAG 시스템이 모호한 질의, 토큰 제한, 다중 데이터 소스, 응답 속도, 접근 제어를 모두 다뤄야 한다고 설명한다.
- Qdrant는 공식 문서에서 dense+sparse 기반 하이브리드 검색과 RRF 결합을 지원하며, 이는 현재 저장소의 검색 전략과 일치한다.
- Ollama는 `http://localhost:11434/api` 기반의 로컬 API를 제공하므로 웹 백엔드와 연결하기 쉽다.
- Ollama는 로컬 실행 시 프롬프트와 데이터가 로컬에 머문다고 명시하고 있어, 프라이버시 중심 제품 포지셔닝에 유리하다.
- Microsoft Foundry는 답변 품질뿐 아니라 retrieval 품질 자체를 따로 평가해야 한다고 권장하므로, 제품 초기에 검색 품질 지표와 추적성을 함께 노출하는 게 맞다.
- AWS Prescriptive Guidance는 문서 구조 품질이 RAG 성능에 직접 영향을 준다고 설명하므로, 인덱싱과 문서 운영을 UI에서 관리하는 방향이 타당하다.

## 3. 제품 원칙

1. 기본값은 로컬 퍼스트
2. 모든 답변은 근거가 보여야 한다
3. 사용자는 몇 초 안에 결과를 봐야 한다
4. 동기화, 실패, 모델 상태는 숨기지 않고 드러낸다
5. 처음에는 개인용 localhost 제품으로 시작하되, 이후 소규모 팀용 내부 서비스로 확장 가능해야 한다

## 4. 타깃 사용자

### 주요 사용자

- PDF, Markdown, 텍스트, 코드 파일을 직접 관리하는 개인 개발자 또는 운영자
- SaaS 업로드 없이 사내 지식 검색 도구가 필요한 소규모 내부 팀

### 보조 사용자

- 답변 생성보다 먼저 "어떤 파일이 있는지"를 찾고 싶은 사용자
- 검색 결과가 왜 나왔는지 근거를 확인해야 하는 팀

## 5. 사용자의 핵심 문제

- "문서가 있는 건 아는데 어떤 파일인지 빨리 못 찾겠다."
- "키워드 검색만으로는 의미를 놓치고, 의미 검색만으로는 정확한 값이 빠진다."
- "시간, 날짜, 사람 이름, 파일명 같은 정확한 값을 근거와 함께 알고 싶다."
- "출처를 못 보면 AI 답변을 신뢰하기 어렵다."
- "현재는 CLI와 데스크톱 UI 중심이라 일상 운영용으로 쓰기 불편하다."

## 6. 제안 MVP

### 핵심 약속

로컬 파일을 동기화하거나 업로드하고, 자연어 질문을 입력하면, 근거가 붙은 답변과 검색 결과를 브라우저에서 바로 확인할 수 있어야 한다.

### MVP 페이지 구성

1. 워크스페이스 대시보드
2. 채팅 + 검색 화면
3. 소스 탐색기
4. Sync Center
5. 설정 / 헬스 체크

### MVP 기능

#### A. 채팅 + 근거 기반 답변

- 자연어 질문 입력
- 스트리밍 응답 영역
- 파일명, 페이지 또는 라인 메타데이터, 스니펫이 포함된 소스 리스트
- `답변 모드`와 `검색 전용 모드`
- `top_k` 제어와 소스 필터

#### B. 파일 찾기

- 전용 `find file` 성격의 검색 흐름
- 결과를 청크보다 파일 중심으로 우선 정렬
- `source_type`, 확장자, 경로 prefix, 최근 수정일 기준 필터

#### C. 인덱싱 및 동기화

- 브라우저에서 전체 sync 실행
- 실제 실행 전 dry-run 미리보기
- 진행률, 처리 건수, 실패 건수, 마지막 실행 요약 표시
- failure report 조회

#### D. 소스 탐색기

- 인덱싱된 파일 목록
- 파일 메타데이터 조회
- 청크 또는 소스 미리보기
- 인덱싱 상태와 마지막 수정 시각 표시

#### E. 헬스 및 진단

- Qdrant 상태
- Ollama 상태
- 현재 모델명과 컬렉션 건수
- 응답 지연 시간과 sync 결과 요약

## 7. MVP 이후로 미루는 기능

- 다중 사용자 RBAC
- 클라우드 동기화
- 사용자별 대화 히스토리
- 고급 reranker
- HWP/HWPX/DOCX/XLSX 전체 UI 워크플로우
- 주석/피드백 루프
- 모바일 우선 경험
- Qdrant Edge 전환

## 8. 권장 UX 방향

이 제품은 "그냥 챗봇"으로 출시하면 안 된다. 현재 시장 흐름은 빈 채팅창 하나보다, 작업 맥락과 운영 정보가 함께 있는 워크스페이스형 인터페이스를 선호한다.

권장 레이아웃:

- 왼쪽 사이드바: 워크스페이스, 파일 필터, sync 진입점
- 중앙 메인 패널: 채팅/검색 대화 영역
- 오른쪽 증거 패널: 소스 청크, 파일 메타데이터, 정확값 하이라이트

핵심 UX 원칙:

- 답변 옆에는 항상 근거를 같이 보여준다
- "생성된 답변"과 "검색된 원문"을 명확히 구분한다
- sync/admin 동작은 메인 채팅 흐름과 분리한다
- 시간, 날짜, 사람 이름 같은 정확값은 가능하면 카드 형태로 구조화해 보여준다
- 로컬 모델이 아직 메모리에 안 올라온 상태라면 warm/cold 상태와 예상 대기 시간을 알려준다

## 9. 기능 요구사항

### 검색 및 답변

- 사용자는 질문을 입력하고 아래 둘 중 하나를 받아야 한다.
  - 소스가 포함된 근거 기반 답변
  - 검색 결과 목록만 반환하는 검색 전용 결과
- 사용자는 `top_k`를 조정할 수 있어야 한다
- 사용자는 메타데이터 필터를 적용할 수 있어야 한다
- 사용자는 파일/페이지/청크 단위로 provenance를 확인할 수 있어야 한다

### 파일 작업

- 사용자는 전체 sync를 실행할 수 있어야 한다
- 사용자는 dry-run sync를 실행할 수 있어야 한다
- 사용자는 실패 파일 목록을 확인하고 재시도할 수 있어야 한다
- 사용자는 인덱싱된 특정 파일을 삭제할 수 있어야 한다

### 운영 및 관측

- 사용자는 Qdrant/Ollama 상태를 확인할 수 있어야 한다
- 사용자는 컬렉션 건수를 볼 수 있어야 한다
- 사용자는 응답 지연 시간 지표를 볼 수 있어야 한다
- 사용자는 최근 성공/실패 sync 이력을 볼 수 있어야 한다

## 10. 비기능 요구사항

- 기본 배포는 localhost 기반이어야 한다
- 핵심 질의응답 흐름은 외부 네트워크 없이 동작해야 한다
- 응답 목표:
  - warm 상태에서 첫 답변 시작은 3초 이내
  - 일반 질의 기준 전체 grounded response는 8초 이내
- 신뢰성:
  - 실패는 터미널에만 남기지 않고 UI에 드러나야 한다
  - state 파일은 현재 스크립트와 동일하게 원자적으로 유지돼야 한다
- 추적성:
  - 모든 답변은 소스 참조를 보여줘야 한다
  - 모든 sync는 `new`, `modified`, `unchanged`, `deleted`, `failed` 건수를 보여줘야 한다

## 11. 기술 실현 가능성

현재 저장소는 이미 웹 MVP 직전 단계에 가깝다. 부족한 것은 검색 엔진 자체가 아니라, 전달 계층과 웹 오케스트레이션이다.

### 이미 구현된 것

- `src/llm/ollama_client.py` 기반 로컬 LLM 호출
- `src/search/hybrid_engine.py` 기반 하이브리드 검색
- `src/core/rag_pipeline.py` 기반 구조화된 답변 선택과 파일 단위 retrieval
- `src/ingestion/*` 및 `scripts/full_sync.py` 기반 재귀 스캔, diff, sync
- `start_main.py` 기반 데스크톱 프로토타입

### 추가가 필요한 것

- 웹 API 서버 레이어
- 브라우저 프론트엔드
- sync 작업 상태 저장소 또는 메모리 기반 job tracker
- 채팅과 장기 sync 작업을 위한 스트리밍 전송 계층
- localhost 외부에 노출할 경우 최소한의 인증 경계

## 12. 권장 아키텍처

### 프론트엔드

- React + Next.js 또는 React + Vite
- 권장안: 빠른 MVP가 목적이면 `React + Vite`
- 예외: SSR이나 마케팅 페이지를 즉시 같이 만들 계획이면 Next.js

### 백엔드

- FastAPI
- 이유:
  - 현재 코드베이스가 Python이다
  - 기존 모듈을 감싸기 쉽다
  - REST와 SSE/WebSocket 패턴을 다루기 좋다

### 서비스 계층

- 답변 생성: `RagPipeline`
- 검색 전용 모드: `HybridSearchEngine`
- 웹에서 sync를 호출할 수 있도록 `scripts/full_sync.py` 로직을 서비스 함수로 분리

### 저장소

- 기존 Qdrant + 로컬 state 파일 유지
- job history나 feedback tracking이 필요해질 때만 소규모 앱 메타 저장소 추가

### 스트리밍

- 답변 토큰과 sync 진행률 이벤트는 SSE 사용

## 13. 권장 정보 구조

### 1. 대시보드

- 마지막 sync 상태
- 인덱싱 파일 수
- 컬렉션 건수
- 빠른 실행 버튼: 질문하기, 검색하기, sync

### 2. 채팅/검색 워크스페이스

- 질의 입력창
- `답변 / 검색` 모드 토글
- 결과 리스트
- 증거 패널

### 3. 소스 탐색기

- 인덱싱된 파일 테이블
- 파일 상세 드로어
- 청크 미리보기

### 4. Sync Center

- sync 실행
- dry-run 미리보기
- 실패 항목 확인
- 재시도 액션

### 5. 설정

- 모델명
- 호스트/포트
- include/exclude 규칙
- 고급 검색 파라미터

## 14. 마일스톤 계획

### 마일스톤 1. 웹 기반 뼈대 구축

- API 계약 정의
- FastAPI 앱 셸 추가
- health endpoint 추가
- 현재 chat/search 파이프라인을 서비스 계층으로 래핑

산출물:

- 브라우저에서 `/api/health`, `/api/search`, `/api/chat` 호출 가능

### 마일스톤 2. 채팅 및 근거 UI

- 메인 채팅/검색 페이지 구현
- 소스 증거 패널 추가
- 스트리밍 응답 UI 추가
- query mode toggle 및 top-k 제어 추가

산출물:

- 사용자가 브라우저에서 근거 기반 질문응답을 수행하고 소스를 확인할 수 있음

### 마일스톤 3. Sync Center

- full sync 및 dry-run endpoint 노출
- 진행 상태 관리 추가
- failure report UI 구현

산출물:

- 사용자가 터미널 없이 인덱싱 작업을 운영할 수 있음

### 마일스톤 4. 소스 탐색기 및 운영 폴리시 강화

- 인덱싱 파일 탐색기
- 파일 메타데이터/상세 보기
- 기본 메트릭 및 latency 표시
- empty/error/loading 상태 정리

산출물:

- 내부 테스트용으로 일상 사용 가능한 수준의 제품 완성

### 마일스톤 5. 베타 하드닝

- retrieval 평가셋 구축
- latency 튜닝
- localhost 외부 노출 전 보안 점검
- 패키징 및 실행 문서 정리

산출물:

- 실제 사용자 대상 베타 릴리즈 후보 버전

## 15. API 초안

### `GET /api/health`

목적:

- 웹 서버, Qdrant, Ollama, 모델, 컬렉션 준비 상태를 점검한다

응답 예시:

```json
{
  "status": "ok",
  "qdrant": true,
  "ollama": true,
  "model": "gemma3",
  "collections": {
    "m4_hybrid": 5396,
    "m4_files": 618
  }
}
```

### `POST /api/search`

목적:

- 생성 없이 retrieval 결과만 반환한다

요청 예시:

```json
{
  "query": "대만 비행기 출국 시간이 몇시인지",
  "top_k": 5,
  "metadata_filter": {
    "source_type": "document"
  }
}
```

응답 예시:

```json
{
  "results": [
    {
      "id": "point-id",
      "score": 0.123,
      "payload": {
        "source": "전자항공권.pdf",
        "page_number": 1,
        "file_path": "/abs/path.pdf",
        "text": "..."
      }
    }
  ]
}
```

### `POST /api/chat`

목적:

- 근거 기반 답변과 선택된 evidence를 함께 반환한다

요청 예시:

```json
{
  "query": "대만 비행기 출국 시간이 몇시인지 알려줘",
  "top_k": 5,
  "metadata_filter": null
}
```

응답 예시:

```json
{
  "answer": "출국 시간은 15:20입니다.",
  "query_plan": {
    "intent": "ask_info",
    "answer_slots": ["time", "schedule"]
  },
  "results": [
    {
      "id": "point-id",
      "score": 0.151,
      "payload": {
        "source": "전자항공권.pdf",
        "page_number": 1,
        "file_path": "/abs/path.pdf",
        "text": "..."
      }
    }
  ]
}
```

### `POST /api/chat/stream`

목적:

- 부분 응답 토큰과 최종 소스를 스트리밍한다

SSE 이벤트 타입:

- `status`
- `token`
- `sources`
- `done`
- `error`

### `POST /api/sync/run`

목적:

- 전체 sync 작업을 실행한다

요청 예시:

```json
{
  "dry_run": false
}
```

응답 예시:

```json
{
  "job_id": "sync_20260424_001",
  "status": "queued"
}
```

### `GET /api/sync/jobs/{job_id}`

목적:

- sync 진행 상황과 결과를 조회한다

응답 예시:

```json
{
  "job_id": "sync_20260424_001",
  "status": "running",
  "summary": {
    "new": 3,
    "modified": 1,
    "deleted": 0,
    "failed": 0
  }
}
```

### `GET /api/files`

목적:

- 인덱싱된 파일 목록과 메타데이터를 반환한다

### `GET /api/files/{file_id}`

목적:

- 파일 메타데이터, 대표 청크, 인덱싱 정보를 반환한다

### `DELETE /api/files/{file_id}`

목적:

- 특정 인덱싱 파일을 제거하고 state를 갱신한다

## 16. 성공 지표

### 제품 지표

- 내부 테스트 사용자의 일간 활성 사용량
- 세션당 반복 질의 수
- sync 완료율

### 검색 품질 지표

- Top-3 파일 hit rate
- 소규모 라벨링 셋 기준 NDCG
- 시간/날짜/사람/파일 질의의 정확값 응답 정확도

### UX 품질 지표

- 첫 토큰 표시까지 걸리는 시간
- 답변 후 사용자가 소스를 클릭한 비율
- 실패가 조용히 묻히지 않는 비율: silent failure 0건 목표

## 17. 주요 리스크

### 리스크 1. 로컬 하드웨어별 지연 시간 편차

대응:

- 모델 warm preload
- 로딩 상태 명시
- 경량 메타데이터 캐시 적용

### 리스크 2. sync 작업이 웹 응답성을 막을 가능성

대응:

- 백그라운드 작업 실행기 분리
- 별도 job 상태 추적
- UI 점진 업데이트

### 리스크 3. 답변이 불투명하게 느껴져 신뢰를 잃는 문제

대응:

- citation-first UI
- 정확값 구조화 카드
- 답변 모드와 검색 모드 분리

### 리스크 4. localhost 외부 노출 시 보안 문제

대응:

- 기본 바인딩은 localhost
- LAN 또는 외부 노출 전 인증 추가
- 제품 기본 자세는 local-only 유지

## 18. 즉시 실행 권장안

아래 순서로 좁고 신뢰도 높은 MVP를 만드는 것이 가장 안전하다.

1. 기존 `RagPipeline` 위에 FastAPI 래퍼를 올린다
2. 채팅, 소스, health를 보여주는 React 웹 UI를 만든다
3. `full_sync`와 dry-run을 다루는 Sync Center를 만든다
4. Ollama usage 필드와 sync 요약을 이용한 기본 메트릭 패널을 추가한다

이 경로가 안전한 이유는 검색 엔진을 새로 만들지 않고, 이미 검증된 retrieval 코어를 그대로 재사용하기 때문이다.

## 19. 참고 링크

- Qdrant Hybrid Queries: https://qdrant.tech/documentation/search/hybrid-queries/
- Qdrant Edge: https://qdrant.tech/documentation/edge/
- Ollama API Introduction: https://docs.ollama.com/api/introduction
- Ollama API Usage: https://docs.ollama.com/api/usage
- Ollama FAQ: https://docs.ollama.com/faq
- Azure AI Search RAG Overview: https://learn.microsoft.com/en-us/azure/search/retrieval-augmented-generation-overview
- Microsoft Foundry RAG Evaluators: https://learn.microsoft.com/en-us/azure/foundry/concepts/evaluation-evaluators/rag-evaluators
- AWS RAG Document Best Practices: https://docs.aws.amazon.com/prescriptive-guidance/latest/writing-best-practices-rag/best-practices.html
- Vercel v0.app article: https://vercel.com/blog/v0-app
