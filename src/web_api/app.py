import json
import os
import shutil
import socket
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from src.core import config
from src.llm import OllamaClient


PROJECT_ROOT = Path(__file__).resolve().parents[2]
WEB_ROOT = PROJECT_ROOT / "web"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_BODY_BYTES = 512 * 1024

_client_lock = threading.Lock()
_ollama_client: OllamaClient | None = None
_ollama_process: subprocess.Popen | None = None


def _get_ollama_client() -> OllamaClient:
    global _ollama_client
    with _client_lock:
        if _ollama_client is None:
            _ollama_client = OllamaClient(keep_alive="30m")
        return _ollama_client


def _ollama_reachable(timeout: float = 0.7) -> bool:
    client = _get_ollama_client()
    parsed = urlparse(client.base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _auto_start_enabled() -> bool:
    value = os.getenv("M4_AUTO_START_OLLAMA", "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _ensure_ollama_running(timeout_seconds: float = 12) -> bool:
    global _ollama_process
    if _ollama_reachable():
        return True
    if not _auto_start_enabled():
        return False

    ollama_bin = shutil.which("ollama")
    if not ollama_bin:
        print("Ollama CLI was not found. Start Ollama manually before using Ask.")
        return False

    try:
        _ollama_process = subprocess.Popen(
            [ollama_bin, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as exc:
        print(f"Failed to start Ollama automatically: {exc}")
        return False

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if _ollama_reachable():
            return True
        time.sleep(0.25)
    return False


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _history_lines(history: list[dict[str, Any]], limit: int = 12) -> list[str]:
    lines: list[str] = []
    for item in history[-limit:]:
        role = str(item.get("role") or "").strip().lower()
        content = str(item.get("content") or item.get("text") or "").strip()
        if not content:
            continue
        speaker = "User" if role == "user" else "Assistant"
        lines.append(f"{speaker}: {content}")
    return lines


def _build_prompt(message: str, history: list[dict[str, Any]]) -> str:
    lines = [
        "You are a concise, practical local AI assistant.",
        "Answer in the user's language unless they ask otherwise.",
        "Do not claim you searched local documents in this Ask mode.",
        "",
    ]
    history_block = _history_lines(history)
    if history_block:
        lines.append("Conversation so far:")
        lines.extend(history_block)
        lines.append("")
    lines.extend([f"User: {message}", "Assistant:"])
    return "\n".join(lines)


class M4WebHandler(SimpleHTTPRequestHandler):
    server_version = "M4LocalRAG/0.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json(
                {
                    "status": "ok" if _ollama_reachable() else "degraded",
                    "ollama": _ollama_reachable(),
                    "ollama_url": _get_ollama_client().base_url,
                    "model": _get_ollama_client().model,
                    "mode": "ask",
                }
            )
            return
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/ask":
            self._handle_ask()
            return
        self._send_json({"error": "not_found"}, status=404)

    def do_OPTIONS(self):
        self.send_response(204)
        self._send_common_headers(content_type="application/json")
        self.end_headers()

    def _handle_ask(self):
        started_at = time.perf_counter()
        try:
            payload = self._read_json_body()
            message = str(payload.get("message") or payload.get("query") or "").strip()
            history = payload.get("history") if isinstance(payload.get("history"), list) else []
            if not message:
                self._send_json({"error": "message_required"}, status=400)
                return
            if not _ollama_reachable():
                self._send_json(
                    {
                        "error": "ollama_unreachable",
                        "message": "Ollama is not reachable on the configured local endpoint.",
                        "ollama_url": _get_ollama_client().base_url,
                    },
                    status=503,
                )
                return

            client = _get_ollama_client()
            answer = client.generate(_build_prompt(message, history))
            latency_ms = round((time.perf_counter() - started_at) * 1000)
            self._send_json(
                {
                    "mode": "ask",
                    "answer": answer,
                    "latency_ms": latency_ms,
                    "model": client.model,
                    "sources": [],
                }
            )
        except json.JSONDecodeError:
            self._send_json({"error": "invalid_json"}, status=400)
        except ValueError as exc:
            self._send_json({"error": "invalid_request", "message": str(exc)}, status=413)
        except Exception as exc:
            self._send_json(
                {
                    "error": "ask_failed",
                    "message": str(exc),
                },
                status=500,
            )

    def _read_json_body(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length") or "0"
        length = int(raw_length)
        if length > MAX_BODY_BYTES:
            raise ValueError("request body too large")
        raw = self.rfile.read(length)
        if not raw:
            return {}
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise json.JSONDecodeError("JSON body must be an object", "", 0)
        return payload

    def _send_json(self, payload: dict[str, Any], status: int = 200):
        body = _json_bytes(payload)
        self.send_response(status)
        self._send_common_headers(content_type="application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_common_headers(self, content_type: str):
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")


def run(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT):
    if not WEB_ROOT.exists():
        raise FileNotFoundError(f"Web directory not found: {WEB_ROOT}")
    ollama_ready = _ensure_ollama_running()
    server = ThreadingHTTPServer((host, port), M4WebHandler)
    print(f"M4 Local RAG Ask server running at http://{host}:{port}")
    print(f"Ollama endpoint: {_get_ollama_client().base_url}")
    print(f"Ollama model: {config.LLM_MODEL}")
    print(f"Ollama ready: {ollama_ready}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down M4 Local RAG Ask server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
