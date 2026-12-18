"""Model-agnostic OpenAI-compatible client supporting both env vars and local SettingsStore."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from .settings import AgentSettings


@dataclass(frozen=True)
class LLMConfig:
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    api_key: str = ""
    api_key_env: str = "LLM_API_KEY"
    timeout_seconds: int = 60

    @classmethod
    def from_env(cls, role: str = "worker") -> "LLMConfig":
        base_url = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")
        default_model = "deepseek-chat" if role == "router" else os.environ.get("LLM_WORKER_MODEL", "deepseek-chat")
        model = os.environ.get(f"LLM_{role.upper()}_MODEL", default_model)
        return cls(base_url=base_url.rstrip("/"), model=model)

    @classmethod
    def from_settings(cls, settings: AgentSettings, role: str = "worker") -> "LLMConfig":
        model = settings.router_model if role == "router" else settings.worker_model
        return cls(
            base_url=settings.effective_base_url(),
            model=model,
            api_key=settings.effective_api_key(),
        )


class LLMClient:
    """Lightweight chat-completion wrapper. Falls back gracefully when no API key is configured."""

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or LLMConfig.from_env()

    def _resolve_key(self) -> str:
        return (self.config.api_key or os.environ.get(self.config.api_key_env, "")).strip()

    @property
    def is_live(self) -> bool:
        # Local Ollama endpoints often run without an API key on localhost:11434
        if "11434" in self.config.base_url or "localhost" in self.config.base_url:
            return True
        return bool(self._resolve_key())

    def complete(self, system_prompt: str, user_prompt: str, temperature: float = 0.4) -> str | None:
        """Call live LLM endpoint if configured; return None to let caller run local synthesis."""
        api_key = self._resolve_key()
        if not api_key and not ("11434" in self.config.base_url or "localhost" in self.config.base_url):
            return None

        reply, _ = self.complete_with_diagnostics(system_prompt, user_prompt, temperature=temperature)
        return reply

    def complete_with_diagnostics(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> tuple[str | None, str]:
        """Return (content_or_none, diagnostic_message) for UI connectivity checks."""
        api_key = self._resolve_key()
        is_local = "11434" in self.config.base_url or "localhost" in self.config.base_url or "127.0.0.1" in self.config.base_url
        if not api_key and not is_local:
            return None, "尚未配置 API Key（当前运行在本地启发式离线模式）"

        url = f"{self.config.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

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

        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                content = str(data["choices"][0]["message"]["content"]).strip()
                return content, "连接正常"
        except urllib.error.HTTPError as exc:
            return None, f"HTTP {exc.code}: {exc.reason}"
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError, json.JSONDecodeError) as exc:
            return None, f"请求异常: {exc}"
