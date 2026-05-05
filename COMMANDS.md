# M4_Local_RAG 명령어 정리

## 0) 기본 위치/가상환경
```bash
cd /Users/igeonho/Desktop/projects/M4_Local_RAG
source .venv/bin/activate
set -a; source .env; set +a
```

## 1) Qdrant 실행/중지
```bash
docker compose -f docker/docker-compose.yml up -d
docker compose -f docker/docker-compose.yml ps
docker compose -f docker/docker-compose.yml logs -f qdrant
docker compose -f docker/docker-compose.yml down
```

## 2) 기본 파이프라인 테스트
```bash
.venv/bin/python -m src.ingestion.pipeline
.venv/bin/python test_pipeline.py
.venv/bin/python test_rag_pipeline.py
```

## 3) 운영 동기화 스크립트

### 3-1) 전체 동기화(권장 기본)
```bash
.venv/bin/python -m scripts.full_sync --dry-run
.venv/bin/python -m scripts.full_sync
```

### 3-2) 신규/수정만 동기화
```bash
.venv/bin/python -m scripts.index_new --dry-run
.venv/bin/python -m scripts.index_new
```

### 3-3) 전체 강제 재인덱싱
```bash
.venv/bin/python -m scripts.index_all --dry-run
.venv/bin/python -m scripts.index_all
```

### 3-4) 특정 파일 삭제(Qdrant + state)
```bash
.venv/bin/python -m scripts.delete_doc --file-path "/absolute/path/to/file.pdf" --dry-run
.venv/bin/python -m scripts.delete_doc --file-path "/absolute/path/to/file.pdf"
```

### 3-5) 실패 리포트 기반 재시도
```bash
.venv/bin/python -m scripts.retry_failed --report-path /tmp/m4_fail_report_1.json --dry-run
.venv/bin/python -m scripts.retry_failed --report-path /tmp/m4_fail_report_1.json
```

### 3-6) 코드 청킹 검증
```bash
.venv/bin/python -m scripts.check_code_chunking --limit 10
```

### 3-7) 문서 청킹 검증
```bash
.venv/bin/python -m scripts.check_document_chunking --limit 20
```

### 3-8) 문서 부분 완료 상태 기준 재확인/재개
```bash
# 현재 Qdrant에 반영된 문서 기준 상태파일(data/index_state.docs.json)로 남은 문서 확인
env \
  INCLUDE_EXTENSIONS=".pdf,.md,.txt" \
  INDEX_STATE_PATH="data/index_state.docs.json" \
  .venv/bin/python -m scripts.full_sync --dry-run

# 실제로 남은 문서만 재개 실행
env \
  INCLUDE_EXTENSIONS=".pdf,.md,.txt" \
  INDEX_STATE_PATH="data/index_state.docs.json" \
  .venv/bin/python -m scripts.full_sync

# 현재 문서 상태파일에 몇 개가 저장되어 있는지 확인
env INDEX_STATE_PATH="data/index_state.docs.json" \
  .venv/bin/python -c "import json, pathlib; p=pathlib.Path('data/index_state.docs.json'); data=json.loads(p.read_text()); print({'state_entries': len(data.get('files', {}))})"
```

### 3-9) RAG 질의 검증(현재 추천)
```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python - <<'PY'
from src.core.rag_pipeline import RagPipeline

queries = [
    "우리 전에 있던 비행기 시간표를 찾고싶은데",
    "대만 비행기 출국 시간이 몇시인지 알려줘",
]

pipeline = RagPipeline()
for query in queries:
    result = pipeline.answer(query, top_k=5, metadata_filter={"source_type": "document"})
    print("\n=== QUERY ===")
    print(query)
    print("=== ANSWER ===")
    print(result["answer"])
    print("=== SOURCES ===")
    for i, item in enumerate(result["results"], 1):
        p = item.get("payload", {})
        print(i, round(float(item.get("score") or 0.0), 4), p.get("source"), p.get("page_number"), p.get("file_path"), p.get("chunk_method"))
PY
```

### 3-10) 문서 잔여 건수 확인 + 실제 재개
```bash
# 현재 문서 전용 state 기준 잔여 건수 확인
env \
  INCLUDE_EXTENSIONS=".pdf,.md,.txt" \
  INDEX_STATE_PATH="data/index_state.docs.json" \
  .venv/bin/python -m scripts.full_sync --dry-run

# 남은 문서 실제 반영
RUN_TS=$(date +%Y%m%d_%H%M%S)
env \
  INCLUDE_EXTENSIONS=".pdf,.md,.txt" \
  INDEX_STATE_PATH="data/index_state.docs.json" \
  .venv/bin/python -m scripts.full_sync \
  --failure-report-path "data/reports/full_sync_docs_fail_${RUN_TS}.json"

# 파일 프로필 백필 실패 리포트 확인
sed -n '1,200p' data/reports/file_profile_backfill_failures_20260330_134726.json
```

### 3-11) 대형 PDF 릴리즈 분할 처리
```bash
# 원칙:
# - 현재 운영 기준은 data/index_state.docs.json 의 609건으로 본다
# - 잔여 대형 PDF는 별도 릴리즈 배치로 소량씩 처리한다

# 1) 특정 폴더/파일군만 따로 dry-run
env \
  SCAN_ROOTS="/Users/igeonho/Downloads/23498" \
  INCLUDE_EXTENSIONS=".pdf" \
  INDEX_STATE_PATH="data/index_state.large_pdf_release.json" \
  .venv/bin/python -m scripts.full_sync --dry-run

# 2) 실제 릴리즈 처리
env \
  SCAN_ROOTS="/Users/igeonho/Downloads/23498" \
  INCLUDE_EXTENSIONS=".pdf" \
  INDEX_STATE_PATH="data/index_state.large_pdf_release.json" \
  .venv/bin/python -m scripts.full_sync

# 3) 장시간 정체 시 중단 후 다음 릴리즈로 이관
# Ctrl + C
```

### 3-12) GPT 스타일 로컬 GUI 실행(start_main)
```bash
cd /Users/igeonho/Desktop/projects/M4_Local_RAG
source .venv/bin/activate
set -a; source .env; set +a

# 권장: start_main
.venv/bin/python start_main.py

# 오타 호환 엔트리(strat_main)
.venv/bin/python strat_main.py

# 오프라인 캐시 모드(권장)
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python start_main.py
```

메모:
- `start_main.py` 실행 시 Qdrant/Ollama 자동 기동을 시도한다.
- `Document only=ON`: RAG(검색+근거) 모드
- `Document only=OFF`: Ollama 직접 응답(LLM only) 모드

## 4) 환경변수 오버라이드 실행 예시
```bash
env \
  SCAN_ROOTS="/Volumes/MyDisk,/Users/igeonho/Documents" \
  INCLUDE_EXTENSIONS=".pdf,.md,.txt,.py,.js,.ts" \
  DOC_CHUNKING_STRATEGY=recursive \
  EMBED_BATCH_SIZE=2 \
  .venv/bin/python -m scripts.full_sync --dry-run
```

## 5) 다문서 성능 테스트(배치 비교)
```bash
GOOD_PDF=$(ls data/raw_docs/*.pdf | head -n 1)
mkdir -p /tmp/m4_bench_docs data/reports/bench
for i in $(seq -w 1 12); do cp "$GOOD_PDF" "/tmp/m4_bench_docs/doc_$i.pdf"; done

for b in 2 4 8 16; do
  for r in 1 2 3; do
    echo "=== b=$b r=$r ==="
    /usr/bin/time -l env \
      SCAN_ROOTS=/tmp/m4_bench_docs \
      INCLUDE_EXTENSIONS=.pdf \
      EMBED_BATCH_SIZE=$b \
      INDEX_STATE_PATH="/tmp/m4_bench_state_b${b}_r${r}.json" \
      .venv/bin/python -m scripts.index_all \
      > "data/reports/bench/b${b}_r${r}.log" 2>&1
  done
done

grep -H -E "real|maximum resident set size|failed files|state updated" data/reports/bench/*.log
```

## 6) 실패 리포트 누적/부분 재시도 시나리오
```bash
GOOD_PDF=$(ls data/raw_docs/*.pdf | head -n 1)
mkdir -p /tmp/m4_failcase
cp "$GOOD_PDF" /tmp/m4_failcase/good.pdf
for i in 1 2 3; do printf 'broken %s' "$i" > "/tmp/m4_failcase/broken_$i.pdf"; done

env SCAN_ROOTS=/tmp/m4_failcase INCLUDE_EXTENSIONS=.pdf INDEX_STATE_PATH=/tmp/m4_fail_state.json \
.venv/bin/python -m scripts.full_sync --failure-report-path /tmp/m4_fail_report_1.json
echo "full_sync_exit=$?"

cp "$GOOD_PDF" /tmp/m4_failcase/broken_1.pdf
env SCAN_ROOTS=/tmp/m4_failcase INCLUDE_EXTENSIONS=.pdf INDEX_STATE_PATH=/tmp/m4_fail_state.json \
.venv/bin/python -m scripts.retry_failed --report-path /tmp/m4_fail_report_1.json --failure-report-path /tmp/m4_fail_report_2.json
echo "retry1_exit=$?"

cp "$GOOD_PDF" /tmp/m4_failcase/broken_2.pdf
cp "$GOOD_PDF" /tmp/m4_failcase/broken_3.pdf
env SCAN_ROOTS=/tmp/m4_failcase INCLUDE_EXTENSIONS=.pdf INDEX_STATE_PATH=/tmp/m4_fail_state.json \
.venv/bin/python -m scripts.retry_failed --report-path /tmp/m4_fail_report_2.json
echo "retry2_exit=$?"
```

## 7) 저장 위치 확인 명령어
```bash
du -sh data/qdrant_storage
ls -lh data/index_state.json
ls -lh data/reports
```

## 8) 자주 나오는 오류

### zsh에서 `#` 주석 에러
- 증상: `zsh: command not found: #`
- 해결:
```bash
setopt interactive_comments
```
또는 주석 줄 없이 명령어만 실행.
