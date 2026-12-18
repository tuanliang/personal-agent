"""Model-agnostic OpenAI-compatible client with offline deterministic fallback."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMConfig:
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    api_key_env: str = "LLM_API_KEY"
    timeout_seconds: int = 60

    @classmethod
    def from_env(cls, role: str = "worker") -> "LLMConfig":
        base_url = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")
        default_model = "deepseek-chat" if role == "router" else os.environ.get("LLM_WORKER_MODEL", "deepseek-chat")
        model = os.environ.get(f"LLM_{role.upper()}_MODEL", default_model)
        return cls(base_url=base_url.rstrip("/"), model=model)


class LLMClient:
    """Lightweight chat-completion wrapper. Falls back gracefully when no API key is set."""

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or LLMConfig.from_env()

    @property
    def is_live(self) -> bool:
        return bool(os.environ.get(self.config.api_key_env, "").strip())

    def complete(self, system_prompt: str, user_prompt: str, temperature: float = 0.4) -> str | None:
        """Call live LLM endpoint if configured; return None to let caller run local synthesis."""
        api_key = os.environ.get(self.config.api_key_env, "").strip()
        if not api_key:
            return None

        url = f"{self.config.base_url}/chat/completions"
        payload = json.dumps(
            {
                "model": self.config.model,
                "temperature": temperature,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return str(data["choices"][0]["message"]["content"]).strip()
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError, json.JSONDecodeError):
            return None
