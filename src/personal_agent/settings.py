"""Local configuration store bridging environment variables and config/agent.local.json."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

PolicyMode = Literal["off", "observe", "auto"]


@dataclass
class AgentSettings:
    base_url: str = "https://api.deepseek.com/v1"
    api_key: str = ""
    router_model: str = "deepseek-chat"
    worker_model: str = "deepseek-chat"
    proactive_mode: PolicyMode = "observe"
    speaking_cpm: int = 220

    def masked_key(self) -> str:
        effective = self.effective_api_key()
        if not effective:
            return ""
        if len(effective) <= 8:
            return "****"
        return f"{effective[:3]}****{effective[-4:]}"

    def effective_api_key(self) -> str:
        return (self.api_key or os.environ.get("LLM_API_KEY", "")).strip()

    def effective_base_url(self) -> str:
        return (self.base_url or os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")).rstrip("/")


class SettingsStore:
    """Reads and persists user settings in config/agent.local.json (gitignored)."""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path.resolve()

    @classmethod
    def default_for_vault(cls, vault_root: Path) -> "SettingsStore":
        repo_candidate = vault_root.resolve().parent / "config" / "agent.local.json"
        return cls(repo_candidate)

    def load(self) -> AgentSettings:
        settings = AgentSettings(
            base_url=os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1"),
            api_key=os.environ.get("LLM_API_KEY", ""),
            router_model=os.environ.get("LLM_ROUTER_MODEL", "deepseek-chat"),
            worker_model=os.environ.get("LLM_WORKER_MODEL", "deepseek-chat"),
        )
        if not self.config_path.exists():
            return settings

        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return settings

        if isinstance(raw.get("base_url"), str) and raw["base_url"].strip():
            settings.base_url = raw["base_url"].strip()
        if isinstance(raw.get("api_key"), str) and raw["api_key"].strip():
            settings.api_key = raw["api_key"].strip()
        if isinstance(raw.get("router_model"), str) and raw["router_model"].strip():
            settings.router_model = raw["router_model"].strip()
        if isinstance(raw.get("worker_model"), str) and raw["worker_model"].strip():
            settings.worker_model = raw["worker_model"].strip()
        if raw.get("proactive_mode") in ("off", "observe", "auto"):
            settings.proactive_mode = raw["proactive_mode"]
        if isinstance(raw.get("speaking_cpm"), int) and 100 <= raw["speaking_cpm"] <= 450:
            settings.speaking_cpm = raw["speaking_cpm"]
        return settings

    def save(self, incoming: dict[str, object]) -> AgentSettings:
        current = self.load()
        if isinstance(incoming.get("base_url"), str) and incoming["base_url"].strip():
            current.base_url = incoming["base_url"].strip().rstrip("/")
        # Only overwrite api_key when user explicitly passes a non-masked value or clears with "__CLEAR__"
        if "api_key" in incoming and isinstance(incoming["api_key"], str):
            val = incoming["api_key"].strip()
            if val == "__CLEAR__":
                current.api_key = ""
            elif val and "****" not in val:
                current.api_key = val
        if isinstance(incoming.get("router_model"), str) and incoming["router_model"].strip():
            current.router_model = incoming["router_model"].strip()
        if isinstance(incoming.get("worker_model"), str) and incoming["worker_model"].strip():
            current.worker_model = incoming["worker_model"].strip()
        if incoming.get("proactive_mode") in ("off", "observe", "auto"):
            current.proactive_mode = incoming["proactive_mode"]  # type: ignore[assignment]
        if "speaking_cpm" in incoming:
            try:
                cpm = int(incoming["speaking_cpm"])  # type: ignore[arg-type]
                if 100 <= cpm <= 450:
                    current.speaking_cpm = cpm
            except (TypeError, ValueError):
                pass

        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(asdict(current), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return current
