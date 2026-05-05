import queue
import socket
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import scrolledtext, ttk
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.llm import OllamaClient
    from src.core.rag_pipeline import RagPipeline


class StartMainApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("M4 Local RAG Chat")
        self.root.geometry("1080x760")
        self.root.minsize(900, 640)

        self.project_root = Path(__file__).resolve().parent
        self.pipeline: "RagPipeline | None" = None
        self.ollama_client: "OllamaClient | None" = None
        self.pipeline_lock = threading.Lock()
        self.ollama_lock = threading.Lock()
        self.response_queue: queue.Queue = queue.Queue()
        self.busy = False

        self._build_ui()
        self._bootstrap_services()
        self._append_system("Ready. Ask a question in the input at the bottom.")
        self._run_health_check()
        self.root.after(100, self._drain_response_queue)

    def _build_ui(self):
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill="both", expand=True)

        top_bar = ttk.Frame(container)
        top_bar.pack(fill="x")

        self.doc_only_var = tk.BooleanVar(value=True)
        self.top_k_var = tk.IntVar(value=5)

        ttk.Checkbutton(
            top_bar,
            text="Document only",
            variable=self.doc_only_var,
            command=self._on_mode_change,
        ).pack(side="left")

        ttk.Label(top_bar, text="top_k").pack(side="left", padx=(12, 4))
        ttk.Spinbox(
            top_bar,
            from_=1,
            to=20,
            textvariable=self.top_k_var,
            width=4,
        ).pack(side="left")

        ttk.Button(top_bar, text="Clear", command=self._clear_chat).pack(side="right")
        ttk.Button(top_bar, text="Health Check", command=self._run_health_check).pack(side="right", padx=(0, 8))

        self.chat = scrolledtext.ScrolledText(
            container,
            wrap="word",
            state="disabled",
            font=("Menlo", 12),
        )
        self.chat.pack(fill="both", expand=True, pady=(10, 10))
        self.chat.tag_configure("user", foreground="#1E3A8A")
        self.chat.tag_configure("assistant", foreground="#065F46")
        self.chat.tag_configure("system", foreground="#6B7280")
        self.chat.tag_configure("error", foreground="#B91C1C")

        prompt_frame = ttk.Frame(container)
        prompt_frame.pack(fill="x")

        self.prompt_var = tk.StringVar()
        self.prompt_entry = ttk.Entry(prompt_frame, textvariable=self.prompt_var)
        self.prompt_entry.pack(side="left", fill="x", expand=True)
        self.prompt_entry.bind("<Return>", self._on_enter)

        self.send_btn = ttk.Button(prompt_frame, text="Send", command=self._send_query)
        self.send_btn.pack(side="left", padx=(8, 0))

        self.status_var = tk.StringVar(value="Idle")
        ttk.Label(container, textvariable=self.status_var).pack(anchor="w", pady=(8, 0))

        self.prompt_entry.focus_set()

    def _on_enter(self, _event):
        self._send_query()
        return "break"

    def _on_mode_change(self):
        if self.doc_only_var.get():
            self._append_system("Mode: RAG (documents).")
        else:
            self._append_system("Mode: LLM only (no retrieval).")
        self._run_health_check()

    def _clear_chat(self):
        self.chat.configure(state="normal")
        self.chat.delete("1.0", tk.END)
        self.chat.configure(state="disabled")
        self._append_system("Chat cleared.")

    def _append(self, speaker: str, text: str, tag: str):
        self.chat.configure(state="normal")
        self.chat.insert(tk.END, f"{speaker}\n", tag)
        self.chat.insert(tk.END, f"{text.strip()}\n\n")
        self.chat.configure(state="disabled")
        self.chat.yview_moveto(1.0)

    def _append_user(self, text: str):
        self._append("You", text, "user")

    def _append_assistant(self, text: str):
        self._append("Assistant", text, "assistant")

    def _append_system(self, text: str):
        self._append("System", text, "system")

    def _append_error(self, text: str):
        self._append("Error", text, "error")

    def _set_busy(self, value: bool):
        self.busy = value
        state = "disabled" if value else "normal"
        self.prompt_entry.configure(state=state)
        self.send_btn.configure(state=state)
        self.status_var.set("Running..." if value else "Idle")
        if not value:
            self.prompt_entry.configure(state="normal")
            self.send_btn.configure(state="normal")
            self.prompt_entry.focus_set()

    def _get_pipeline(self) -> "RagPipeline":
        with self.pipeline_lock:
            if self.pipeline is None:
                from src.core.rag_pipeline import RagPipeline

                self.pipeline = RagPipeline()
            return self.pipeline

    def _get_ollama_client(self) -> "OllamaClient":
        with self.ollama_lock:
            if self.ollama_client is None:
                from src.llm import OllamaClient

                self.ollama_client = OllamaClient()
            return self.ollama_client

    def _bootstrap_services(self):
        self._append_system("Bootstrapping local services...")
        self._ensure_qdrant_running()
        self._ensure_ollama_running()

    def _ensure_qdrant_running(self):
        if self._check_port("127.0.0.1", 6333):
            self._append_system("Qdrant already running.")
            return

        try:
            proc = subprocess.run(
                ["docker", "compose", "-f", "docker/docker-compose.yml", "up", "-d"],
                cwd=str(self.project_root),
                capture_output=True,
                text=True,
                timeout=35,
            )
        except FileNotFoundError:
            self._append_error("Docker CLI not found. Install Docker Desktop.")
            return
        except Exception as exc:
            self._append_error(f"Failed to start Qdrant: {exc}")
            return

        if proc.returncode != 0:
            error = (proc.stderr or proc.stdout or "").strip()
            self._append_error(f"Qdrant startup failed: {error}")
            return

        if self._wait_for_port("127.0.0.1", 6333, timeout_seconds=12):
            self._append_system("Qdrant started.")
        else:
            self._append_error("Qdrant did not become ready on 127.0.0.1:6333.")

    def _ensure_ollama_running(self):
        if self._check_port("127.0.0.1", 11434):
            self._append_system("Ollama already running.")
            return

        try:
            subprocess.Popen(
                ["ollama", "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except FileNotFoundError:
            self._append_error("Ollama CLI not found. Install Ollama first.")
            return
        except Exception as exc:
            self._append_error(f"Failed to start Ollama: {exc}")
            return

        if self._wait_for_port("127.0.0.1", 11434, timeout_seconds=12):
            self._append_system("Ollama started.")
        else:
            self._append_error("Ollama did not become ready on 127.0.0.1:11434.")

    def _send_query(self):
        query = self.prompt_var.get().strip()
        if self.busy or not query:
            return

        top_k = self.top_k_var.get()
        doc_only = self.doc_only_var.get()

        ok, msg = self._check_backend_health(require_qdrant=doc_only)
        if not ok:
            self._append_error(msg)
            return

        self.prompt_var.set("")
        self._append_user(query)
        self._set_busy(True)

        thread = threading.Thread(
            target=self._run_query_worker,
            args=(query, top_k, doc_only),
            daemon=True,
        )
        thread.start()

    def _run_query_worker(self, query: str, top_k: int, doc_only: bool):
        try:
            if doc_only:
                pipeline = self._get_pipeline()
                result = pipeline.answer(
                    query,
                    top_k=top_k,
                    metadata_filter={"source_type": "document"},
                )
            else:
                llm = self._get_ollama_client()
                answer = llm.generate(query)
                result = {"answer": answer, "results": []}
            self.response_queue.put(("ok", result))
        except Exception as exc:
            self.response_queue.put(("error", self._format_error(exc)))

    def _run_health_check(self):
        ok, msg = self._check_backend_health(require_qdrant=self.doc_only_var.get())
        if ok:
            self._append_system(msg)
        else:
            self._append_error(msg)

    @staticmethod
    def _check_port(host: str, port: int, timeout: float = 0.7) -> bool:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    @classmethod
    def _wait_for_port(cls, host: str, port: int, timeout_seconds: float) -> bool:
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            if cls._check_port(host, port):
                return True
            time.sleep(0.25)
        return False

    def _check_backend_health(self, require_qdrant: bool) -> tuple[bool, str]:
        qdrant_ok = self._check_port("127.0.0.1", 6333) if require_qdrant else True
        ollama_ok = self._check_port("127.0.0.1", 11434)

        if qdrant_ok and ollama_ok:
            if require_qdrant:
                return True, "Health check OK: Qdrant(6333), Ollama(11434) connected."
            return True, "Health check OK: Ollama(11434) connected. (LLM-only mode)"

        messages = ["Backend connection failed."]
        if require_qdrant and not qdrant_ok:
            messages.append(
                "Qdrant is not reachable on 127.0.0.1:6333. Run: docker compose -f docker/docker-compose.yml up -d"
            )
        if not ollama_ok:
            messages.append(
                "Ollama is not reachable on 127.0.0.1:11434. Run: ollama serve"
            )
        return False, "\n".join(messages)

    @staticmethod
    def _format_error(exc: Exception) -> str:
        text = str(exc).strip() or repr(exc)
        lowered = text.lower()
        if "connection refused" in lowered or "errno 61" in lowered:
            return (
                f"Query failed: {text}\n"
                "Likely cause: Qdrant(6333) or Ollama(11434) is down.\n"
                "Qdrant: docker compose -f docker/docker-compose.yml up -d\n"
                "Ollama: ollama serve"
            )
        return f"Query failed: {text}"

    @staticmethod
    def _format_sources(results: list[dict]) -> str:
        if not results:
            return "(no sources)"

        lines = []
        for i, item in enumerate(results, start=1):
            payload = item.get("payload", {})
            source = payload.get("source")
            page = payload.get("page_number")
            file_path = payload.get("file_path")
            lines.append(f"[{i}] {source} page={page} file={file_path}")
        return "\n".join(lines)

    def _drain_response_queue(self):
        try:
            while True:
                status, payload = self.response_queue.get_nowait()
                if status == "ok":
                    answer = str(payload.get("answer", "")).strip()
                    sources = self._format_sources(payload.get("results", []))
                    if sources == "(no sources)":
                        response = answer
                    else:
                        response = f"{answer}\n\nSOURCES\n{sources}"
                    self._append_assistant(response)
                else:
                    self._append_error(str(payload))
                self._set_busy(False)
        except queue.Empty:
            pass

        self.root.after(100, self._drain_response_queue)


def main():
    root = tk.Tk()
    app = StartMainApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
