import json
import os
import urllib.request

from src.core import config


class OllamaClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        keep_alive: str | int | None = None,
        timeout: int = 60,
    ):
        self.base_url = (base_url or os.getenv("OLLAMA_URL") or "http://localhost:11434").rstrip(
            "/"
        )
        self.model = model or config.LLM_MODEL
        self.keep_alive = keep_alive
        self.timeout = timeout

    def generate(self, prompt: str) -> str:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }
        if self.keep_alive is not None:
            payload["keep_alive"] = self.keep_alive

        req = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        return data.get("response", "").strip()
