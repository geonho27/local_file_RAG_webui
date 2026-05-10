const mockHealth = {
  latency: "1.8s",
};

const mockResults = [
  {
    id: "flight-ticket-001",
    score: 0.151,
    payload: {
      source: "전자항공권.pdf",
      page_number: 1,
      chunk_index: 3,
      source_type: "document",
      text: "출국 시간 15:20, 도착 시간 17:05로 표시되어 있습니다.",
    },
  },
  {
    id: "travel-schedule-002",
    score: 0.126,
    payload: {
      source: "여행일정.pdf",
      page_number: 2,
      chunk_index: 7,
      source_type: "document",
      text: "항공 일정은 오후 출국 기준으로 정리되어 있으며, 세부 시간은 전자항공권을 기준으로 확인합니다.",
    },
  },
  {
    id: "rag-pipeline-003",
    score: 0.097,
    payload: {
      source: "rag_pipeline.py",
      page_number: "-",
      chunk_index: 18,
      source_type: "code",
      text: "file-level retrieval 결과를 우선 병합하고, exact-value formatter로 시간/날짜/사람 값을 보존합니다.",
    },
  },
];

const sourceFiles = [
  {
    id: "file-001",
    name: "전자항공권.pdf",
    path: "/data/raw_docs/전자항공권.pdf",
    type: "document",
    chunks: 22,
    status: "indexed",
    modified: "2026-03-31",
    score: "file",
    page: 1,
    chunk: 22,
    snippet: "출국 시간 15:20, 도착 시간 17:05로 표시되어 있습니다.",
  },
  {
    id: "file-002",
    name: "rag_pipeline.py",
    path: "/src/core/rag_pipeline.py",
    type: "code",
    chunks: 88,
    status: "indexed",
    modified: "2026-03-31",
    score: "file",
    page: "-",
    chunk: 88,
    snippet: "검색 결과를 LLM 프롬프트로 연결하고 구조화된 응답을 생성합니다.",
  },
  {
    id: "file-003",
    name: "SEARCH_DESIGN.md",
    path: "/SEARCH_DESIGN.md",
    type: "document",
    chunks: 8,
    status: "indexed",
    modified: "2026-01-22",
    score: "file",
    page: 3,
    chunk: 8,
    snippet: "질문 의도와 exact value를 분리해 검색 정확도를 높이는 설계 문서입니다.",
  },
  {
    id: "file-004",
    name: "encrypted_policy.pdf",
    path: "/data/raw_docs/encrypted_policy.pdf",
    type: "document",
    chunks: 0,
    status: "failed",
    modified: "2026-03-30",
    score: "-",
    page: "-",
    chunk: 0,
    snippet: "암호화된 PDF라서 현재 인덱싱에 실패했습니다.",
  },
];

let selectedSourceId = "file-002";
let sessions = [];
let activeSessionId = "";
let isComposingQuery = false;
let pendingRequest = false;
const settingsStorageKey = "m4-local-rag-settings";
const chatSessionsStorageKey = "m4-local-rag-chat-sessions";
const activeSessionStorageKey = "m4-local-rag-active-session";
const emptyStateCopy = {
  ask: {
    eyebrow: "Local LLM",
    title: "무엇을 도와드릴까요?",
    description: "문서 검색 없이 로컬 LLM이 일반 답변으로 대화를 이어갑니다.",
  },
  search: {
    eyebrow: "M4 Local RAG",
    title: "무엇을 찾아볼까요?",
    description: "질문을 입력하면 대화가 이 영역에 순서대로 쌓입니다.",
  },
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function autoResizeInput() {
  const input = $("#query-input");
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 180)}px`;
}

function currentMode() {
  return $("#mode-select").value === "search" ? "search" : "ask";
}

function updateEmptyStateCopy() {
  const mode = currentMode();
  const copy = emptyStateCopy[mode] || emptyStateCopy.ask;
  $("#empty-eyebrow").textContent = copy.eyebrow;
  $("#empty-title").textContent = copy.title;
  $("#empty-description").textContent = copy.description;
}

function updateComposerState() {
  const mode = currentMode();
  const hasQuery = $("#query-input").value.trim().length > 0;
  const composerForm = $("#composer-form");

  composerForm.classList.toggle("has-query", hasQuery);
  composerForm.classList.toggle("is-answer-mode", mode === "ask");
  composerForm.classList.toggle("is-search-mode", mode === "search");
}

function createId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
}

function createSession() {
  const now = new Date().toISOString();
  return {
    id: createId("session"),
    title: "새 대화",
    mode: "ask",
    createdAt: now,
    updatedAt: now,
    messages: [],
  };
}

function normalizeSession(session) {
  const fallback = createSession();
  const mode = session?.mode === "search" ? "search" : "ask";
  return {
    ...fallback,
    ...session,
    mode,
    messages: Array.isArray(session?.messages) ? session.messages : [],
  };
}

function getActiveSession() {
  let session = sessions.find((item) => item.id === activeSessionId);
  if (session) return session;

  session = createSession();
  sessions.unshift(session);
  activeSessionId = session.id;
  saveSessions();
  return session;
}

function buildSessionTitle(query) {
  const compact = query.replace(/\s+/g, " ").trim();
  if (!compact) return "새 대화";
  return compact.length > 26 ? `${compact.slice(0, 26)}...` : compact;
}

function sessionMeta(session) {
  const questionCount = session.messages.filter((message) => message.role === "user").length;
  const modeLabel = session.mode === "search" ? "Search" : "Ask";
  const countLabel = session.mode === "search" ? "검색" : "질문";
  return questionCount > 0 ? `${modeLabel} · ${questionCount}개 ${countLabel}` : "새 채팅";
}

function sessionBadge(session) {
  return session.mode === "search" ? "RAG" : "LLM";
}

function normalizeSearchValue(value) {
  return String(value ?? "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function messageSearchParts(message) {
  const parts = [message.role, message.text, message.title, message.body, message.mode];

  if (Array.isArray(message.sources)) {
    message.sources.forEach((result) => {
      const payload = result?.payload || {};
      parts.push(
        result.id,
        result.score,
        payload.source,
        payload.source_type,
        payload.text,
        payload.page_number,
        payload.chunk_index,
      );
    });
  }

  return parts.filter((part) => part !== undefined && part !== null && part !== "");
}

function sessionSearchIndex(session) {
  const parts = [
    session.title,
    session.mode,
    sessionMeta(session),
    sessionBadge(session),
    ...session.messages.flatMap(messageSearchParts),
  ];

  return normalizeSearchValue(parts.join(" "));
}

function visibleHistorySessions() {
  const keyword = normalizeSearchValue($("#sidebar-search-input").value);
  const tokens = keyword.split(" ").filter(Boolean);

  return sessions
    .filter((session) => session.messages.length > 0)
    .filter((session) => tokens.length === 0 || tokens.every((token) => sessionSearchIndex(session).includes(token)))
    .sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt));
}

function renderSessionHistory() {
  const history = visibleHistorySessions();

  if (history.length === 0) {
    const hasSearchKeyword = $("#sidebar-search-input").value.trim().length > 0;
    const emptyMessage = hasSearchKeyword ? "검색 결과가 없습니다." : "아직 저장된 대화가 없습니다.";
    $("#session-list").innerHTML = `<p class="history-empty">${emptyMessage}</p>`;
    return;
  }

  $("#session-list").innerHTML = history
    .map(
      (session) => {
        const modeClass = session.mode === "search" ? "is-search" : "is-answer";
        const badgeClass = session.mode === "search" ? "rag" : "llm";
        return `
        <div
          class="session-item ${modeClass} ${session.id === activeSessionId ? "is-active" : ""}"
          data-session-id="${escapeHtml(session.id)}"
        >
          <button class="session-select" type="button" data-session-id="${escapeHtml(session.id)}">
            <span class="session-title">${escapeHtml(session.title)}</span>
            <span class="session-meta">
              <span class="session-badge ${badgeClass}">${escapeHtml(sessionBadge(session))}</span>
              <span>${escapeHtml(sessionMeta(session))}</span>
            </span>
          </button>
          <button
            class="session-delete"
            type="button"
            data-delete-session-id="${escapeHtml(session.id)}"
            aria-label="${escapeHtml(session.title)} 삭제"
          >
            <svg aria-hidden="true" viewBox="0 0 24 24">
              <path d="M9 4h6l1 2h4v2H4V6h4l1-2Z"></path>
              <path d="M7 10h10l-.6 9.2A2 2 0 0 1 14.4 21H9.6a2 2 0 0 1-2-1.8L7 10Z"></path>
              <path d="M10 12v6M14 12v6"></path>
            </svg>
          </button>
        </div>
      `;
      },
    )
    .join("");
}

function deleteSession(sessionId) {
  const deletedActiveSession = sessionId === activeSessionId;
  sessions = sessions.filter((session) => session.id !== sessionId);

  if (sessions.length === 0) {
    const session = createSession();
    sessions = [session];
    activeSessionId = session.id;
  } else if (deletedActiveSession) {
    activeSessionId = sessions[0].id;
  }

  saveSessions();
  applySessionMode();
  setActiveView("ask");
  renderMessages();
  renderSessionHistory();
}

function saveSessions() {
  localStorage.setItem(chatSessionsStorageKey, JSON.stringify(sessions));
  localStorage.setItem(activeSessionStorageKey, activeSessionId);
}

function loadSessions() {
  try {
    const storedSessions = JSON.parse(localStorage.getItem(chatSessionsStorageKey));
    sessions = Array.isArray(storedSessions) ? storedSessions.map(normalizeSession) : [];
    activeSessionId = localStorage.getItem(activeSessionStorageKey) || "";
  } catch {
    sessions = [];
    activeSessionId = "";
    localStorage.removeItem(chatSessionsStorageKey);
    localStorage.removeItem(activeSessionStorageKey);
  }

  if (!sessions.some((session) => session.id === activeSessionId)) {
    activeSessionId = sessions[0]?.id || "";
  }

  if (!activeSessionId) {
    const session = createSession();
    sessions = [session];
    activeSessionId = session.id;
  }

  saveSessions();
}

function sourceLocation(payload) {
  if (payload.source_type === "code") {
    return `chunk ${payload.chunk_index}`;
  }
  return `page ${payload.page_number} · chunk ${payload.chunk_index}`;
}

function filteredSources() {
  const sourceFilter = $("#source-filter").value;
  const topK = Number($("#top-k").value) || 5;
  return mockResults
    .filter((result) => sourceFilter === "all" || result.payload.source_type === sourceFilter)
    .slice(0, topK);
}

function buildRagSearchMessage(query) {
  const sources = filteredSources();
  const topSource = sources[0] || mockResults[0];
  const sourceName = topSource.payload.source;

  return {
    role: "assistant",
    title: "RAG 검색 기반 답변",
    body: `${query} 질의에 대해 ${sourceName}를 우선 근거로 사용했습니다. 아래에서 검색된 파일, 점수, 청크 위치와 원문 스니펫을 확인할 수 있습니다.`,
    mode: "search",
    latency: mockHealth.latency,
    sources,
  };
}

function formatLatency(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric) || numeric < 0) return "-";
  if (numeric >= 1000) return `${(numeric / 1000).toFixed(1)}s`;
  return `${Math.round(numeric)}ms`;
}

function buildRequestHistory(messages) {
  return messages
    .slice(-12)
    .map((message) => ({
      role: message.role,
      content: message.role === "user" ? message.text : message.body,
    }))
    .filter((message) => message.role && message.content);
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }

  if (!response.ok) {
    const message = data.message || data.error || `HTTP ${response.status}`;
    throw new Error(message);
  }

  return data;
}

async function buildLocalAskMessage(query, history) {
  const data = await postJson("/api/ask", {
    message: query,
    history,
  });

  return {
    role: "assistant",
    title: "로컬 LLM 답변",
    body: data.answer || "",
    mode: "ask",
    latency: formatLatency(data.latency_ms),
    sources: [],
  };
}

function buildErrorMessage(error, mode) {
  return {
    role: "assistant",
    title: mode === "search" ? "검색 연결 오류" : "Ask 연결 오류",
    body: error?.message || "요청 처리 중 오류가 발생했습니다.",
    mode,
    latency: "-",
    sources: [],
  };
}

async function buildAssistantMessage(query, history, mode) {
  if (mode === "search") {
    return buildRagSearchMessage(query);
  }

  return buildLocalAskMessage(query, history);
}

function buildPendingMessage(mode) {
  return {
    role: "assistant",
    title: mode === "search" ? "검색 중" : "로컬 LLM 응답 생성 중",
    body: mode === "search" ? "인덱스에서 결과를 가져오고 있습니다." : "Ollama 로컬 모델에서 답변을 생성하고 있습니다.",
    mode,
    latency: "...",
    sources: [],
  };
}

function setComposerBusy(value) {
  pendingRequest = value;
  $("#query-input").disabled = value;
  $("#send-button").disabled = value;
}

function renderLatency(latency) {
  if (latency !== "...") {
    return `<span>${escapeHtml(String(latency ?? "-"))}</span>`;
  }

  return `
    <span class="latency-wave" aria-label="응답 생성 중">
      <span aria-hidden="true">.</span>
      <span aria-hidden="true">.</span>
      <span aria-hidden="true">.</span>
    </span>
  `;
}

function renderMessages() {
  const thread = $("#thread");
  const emptyState = $("#empty-state");
  const messages = getActiveSession().messages;
  emptyState.classList.toggle("is-hidden", messages.length > 0);

  const messageHtml = messages
    .map((message) => {
      if (message.role === "user") {
        return `
          <article class="message user">
            <div class="bubble">${escapeHtml(message.text)}</div>
          </article>
        `;
      }

      const messageSources = Array.isArray(message.sources) ? message.sources : [];
      const sourcesHtml = messageSources.length
        ? `
          <div class="source-stack">
            ${messageSources
              .map((result) => {
                const payload = result.payload;
                return `
                  <div class="source-card">
                    <strong>${escapeHtml(payload.source)}</strong>
                    <div class="source-meta">
                      <span>score ${escapeHtml(result.score)}</span>
                      <span>${escapeHtml(payload.source_type)}</span>
                      <span>${escapeHtml(sourceLocation(payload))}</span>
                    </div>
                    <p>${escapeHtml(payload.text)}</p>
                  </div>
                `;
              })
              .join("")}
          </div>
        `
        : "";

      return `
        <article class="message assistant">
          <div class="message-meta">
            <span>${escapeHtml(message.mode)}</span>
            ${renderLatency(message.latency)}
          </div>
          <div class="bubble">
            <h2 class="answer-title">${escapeHtml(message.title)}</h2>
            <p class="answer-body">${escapeHtml(message.body)}</p>
          </div>
          ${sourcesHtml}
        </article>
      `;
    })
    .join("");

  thread.querySelectorAll(".message").forEach((node) => node.remove());
  thread.insertAdjacentHTML("beforeend", messageHtml);
  requestAnimationFrame(() => window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" }));
}

async function submitQuery() {
  const input = $("#query-input");
  const query = input.value.trim();
  if (!query || pendingRequest) return;

  const session = getActiveSession();
  const mode = currentMode();
  const history = buildRequestHistory(session.messages);

  session.messages.push({ role: "user", text: query });
  const pendingIndex = session.messages.length;
  session.messages.push(buildPendingMessage(mode));
  session.mode = mode;
  session.updatedAt = new Date().toISOString();

  if (session.title === "새 대화") {
    session.title = buildSessionTitle(query);
  }

  input.value = "";
  autoResizeInput();
  updateComposerState();
  saveSessions();
  renderMessages();
  renderSessionHistory();

  setComposerBusy(true);
  try {
    session.messages[pendingIndex] = await buildAssistantMessage(query, history, mode);
  } catch (error) {
    session.messages[pendingIndex] = buildErrorMessage(error, mode);
  } finally {
    session.updatedAt = new Date().toISOString();
    saveSessions();
    renderMessages();
    renderSessionHistory();
    setComposerBusy(false);
  }
}

function startNewSession() {
  const activeSession = getActiveSession();

  if (activeSession.messages.length > 0) {
    const session = createSession();
    sessions.unshift(session);
    activeSessionId = session.id;
    saveSessions();
  }

  applySessionMode();
  setActiveView("ask");
  $("#query-input").value = "";
  autoResizeInput();
  updateComposerState();
  renderMessages();
  renderSessionHistory();
  $("#query-input").focus();
}

function activateSession(sessionId) {
  if (!sessions.some((session) => session.id === sessionId)) return;
  activeSessionId = sessionId;
  saveSessions();
  applySessionMode();
  setActiveView("ask");
  renderMessages();
  renderSessionHistory();
  $("#query-input").focus();
}

function getVisibleSourceFiles() {
  const typeFilter = $("#source-type-filter").value;
  const keyword = $("#source-search").value.trim().toLowerCase();

  return sourceFiles.filter((file) => {
    const matchesType = typeFilter === "all" || file.type === typeFilter;
    const matchesKeyword =
      !keyword || file.name.toLowerCase().includes(keyword) || file.path.toLowerCase().includes(keyword);
    return matchesType && matchesKeyword;
  });
}

function renderSourceInspector(file) {
  const statusClass = file.status === "indexed" ? "indexed" : "failed";
  $("#source-inspector").innerHTML = `
    <div class="inspector-top">
      <div>
        <p>INSPECTOR</p>
        <h2>${escapeHtml(file.name)}</h2>
      </div>
      <span class="status-pill ${statusClass}">${escapeHtml(file.status)}</span>
    </div>

    <div class="metric-grid">
      <div class="metric-card">
        <span>SCORE</span>
        <strong>${escapeHtml(file.score)}</strong>
      </div>
      <div class="metric-card">
        <span>PAGE</span>
        <strong>${escapeHtml(file.page)}</strong>
      </div>
      <div class="metric-card">
        <span>CHUNK</span>
        <strong>${escapeHtml(file.chunk)}</strong>
      </div>
    </div>

    <section class="inspector-section">
      <h3>원문 스니펫</h3>
      <p class="snippet-box">${escapeHtml(file.snippet)}</p>
    </section>

    <section class="inspector-section">
      <h3>Metadata</h3>
      <div class="metadata-list">
        <p><strong>SOURCE_TYPE</strong><span>${escapeHtml(file.type)}</span></p>
        <p><strong>MODIFIED_AT</strong><span>${escapeHtml(file.modified)}</span></p>
        <p><strong>FILE_PATH</strong><span>${escapeHtml(file.path)}</span></p>
        <p><strong>FILE_ID</strong><span>${escapeHtml(file.id)}</span></p>
      </div>
    </section>
  `;
}

function renderSourceExplorer() {
  const files = getVisibleSourceFiles();
  const selectedStillVisible = files.some((file) => file.id === selectedSourceId);
  if (!selectedStillVisible && files[0]) {
    selectedSourceId = files[0].id;
  }

  $("#source-table-body").innerHTML = files
    .map((file) => {
      const statusClass = file.status === "indexed" ? "indexed" : "failed";
      const selectedClass = file.id === selectedSourceId ? "is-selected" : "";
      return `
        <tr class="${selectedClass}" data-source-id="${escapeHtml(file.id)}" tabindex="0">
          <td class="file-cell">
            <strong>${escapeHtml(file.name)}</strong>
            <span>${escapeHtml(file.path)}</span>
          </td>
          <td>${escapeHtml(file.type)}</td>
          <td>${escapeHtml(file.chunks)}</td>
          <td><span class="status-pill ${statusClass}">${escapeHtml(file.status)}</span></td>
          <td>${escapeHtml(file.modified)}</td>
        </tr>
      `;
    })
    .join("");

  const selectedFile = files.find((file) => file.id === selectedSourceId);
  if (selectedFile) {
    renderSourceInspector(selectedFile);
    return;
  }

  $("#source-inspector").innerHTML = `
    <div class="inspector-top">
      <div>
        <p>INSPECTOR</p>
        <h2>선택된 소스 없음</h2>
      </div>
    </div>
  `;
}

function setActiveView(view) {
  $$(".nav-item").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.section === view);
  });
  $$(".view-panel").forEach((panel) => {
    panel.classList.toggle("is-active", panel.dataset.view === view);
  });

  $("#composer-form").classList.toggle("is-hidden", view !== "ask");

  if (view === "sources") {
    renderSourceExplorer();
  }

  if (view === "ask") {
    $("#query-input").focus();
  }

  window.scrollTo({ top: 0, behavior: "auto" });
}

function updateModeControls() {
  const isSearchMode = currentMode() === "search";
  $$(".rag-control").forEach((control) => {
    control.classList.toggle("is-hidden", !isSearchMode);
  });
  updateEmptyStateCopy();
  updateComposerState();
}

function applySessionMode(session = getActiveSession()) {
  $("#mode-select").value = session.mode === "search" ? "search" : "ask";
  updateModeControls();
}

function readSettingsForm() {
  return {
    provider: $("#llm-provider").value,
    endpoint: $("#llm-endpoint").value,
    model: $("#llm-model").value,
    embeddingModel: $("#embedding-model").value,
    vectorStore: $("#vector-store").value,
    defaultTopK: $("#default-top-k").value,
    temperature: $("#llm-temperature").value,
    contextWindow: $("#context-window").value,
  };
}

function applySettingsForm(settings) {
  if (!settings) return;
  $("#llm-provider").value = settings.provider || $("#llm-provider").value;
  $("#llm-endpoint").value = settings.endpoint || $("#llm-endpoint").value;
  $("#llm-model").value = settings.model || $("#llm-model").value;
  $("#embedding-model").value = settings.embeddingModel || $("#embedding-model").value;
  $("#vector-store").value = settings.vectorStore || $("#vector-store").value;
  $("#default-top-k").value = settings.defaultTopK || $("#default-top-k").value;
  $("#llm-temperature").value = settings.temperature || $("#llm-temperature").value;
  $("#context-window").value = settings.contextWindow || $("#context-window").value;
}

function loadSettings() {
  try {
    applySettingsForm(JSON.parse(localStorage.getItem(settingsStorageKey)));
  } catch {
    localStorage.removeItem(settingsStorageKey);
  }
}

function saveSettings() {
  localStorage.setItem(settingsStorageKey, JSON.stringify(readSettingsForm()));
}

function bindEvents() {
  $("#composer-form").addEventListener("submit", (event) => {
    event.preventDefault();
    submitQuery();
  });

  $("#query-input").addEventListener("input", () => {
    autoResizeInput();
    updateComposerState();
  });
  $("#query-input").addEventListener("compositionstart", () => {
    isComposingQuery = true;
  });
  $("#query-input").addEventListener("compositionend", () => {
    isComposingQuery = false;
    autoResizeInput();
    updateComposerState();
  });
  $("#query-input").addEventListener("keydown", (event) => {
    if (event.isComposing || isComposingQuery || event.keyCode === 229) return;

    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submitQuery();
    }
  });

  $("#mode-select").addEventListener("change", updateModeControls);

  $("#sidebar-new-chat").addEventListener("click", startNewSession);
  $("#sidebar-search-input").addEventListener("input", renderSessionHistory);

  $("#session-list").addEventListener("click", (event) => {
    const deleteButton = event.target.closest("[data-delete-session-id]");
    if (deleteButton) {
      event.stopPropagation();
      deleteSession(deleteButton.dataset.deleteSessionId);
      return;
    }

    const sessionButton = event.target.closest("[data-session-id]");
    if (!sessionButton) return;
    activateSession(sessionButton.dataset.sessionId);
  });

  $$(".nav-item").forEach((button) => {
    button.addEventListener("click", () => {
      setActiveView(button.dataset.section);
    });
  });

  $("#source-table-body").addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-source-id]");
    if (!row) return;
    selectedSourceId = row.dataset.sourceId;
    renderSourceExplorer();
  });

  $("#source-table-body").addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const row = event.target.closest("tr[data-source-id]");
    if (!row) return;
    selectedSourceId = row.dataset.sourceId;
    renderSourceExplorer();
  });

  $("#source-type-filter").addEventListener("change", renderSourceExplorer);
  $("#source-search").addEventListener("input", renderSourceExplorer);

  $("#save-settings").addEventListener("click", (event) => {
    const button = event.currentTarget;
    saveSettings();
    button.textContent = "저장됨";
    setTimeout(() => {
      button.textContent = "설정 저장";
    }, 1400);
  });
}

loadSettings();
loadSessions();
bindEvents();
renderSourceExplorer();
setActiveView("ask");
applySessionMode();
renderMessages();
renderSessionHistory();
autoResizeInput();
