"""Learn from human edits between AI oral drafts and final recorded scripts (emerging -> validated)."""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from ..frontmatter import dump_markdown_document, parse_markdown_document
from ..wiki.guard import VaultAccessGuard
from .profiler import CLAUSE_SPLIT_RE

ConfidenceTier = Literal["emerging", "established", "validated"]


@dataclass(frozen=True)
class StyleObservation:
    key: str
    description: str
    count: int
    tier: ConfidenceTier


@dataclass(frozen=True)
class DiffEvolutionResult:
    observations_updated: list[StyleObservation]
    newly_validated: list[StyleObservation]
    avg_clause_delta: float


def _tier_for_count(count: int) -> ConfidenceTier:
    if count >= 3:
        return "validated"
    if count == 2:
        return "established"
    return "emerging"


class OralStyleEvolver:
    """Tracks recurring human revisions and promotes validated rules into my-oral-style.md."""

    def __init__(self, vault_root: Path) -> None:
        self.vault_root = vault_root.resolve()
        self.guard = VaultAccessGuard(self.vault_root)
        self.state_path = self.vault_root / "craft" / "voice" / "style-evolution.json"

    def evolve_from_diff(self, draft_text: str, final_text: str) -> DiffEvolutionResult:
        store = self._load_store()
        draft_clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(draft_text) if c.strip()]
        final_clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(final_text) if c.strip()]

        draft_avg = sum(len(c) for c in draft_clauses) / max(1, len(draft_clauses))
        final_avg = sum(len(c) for c in final_clauses) / max(1, len(final_clauses))
        avg_delta = round(final_avg - draft_avg, 1)

        detected: list[tuple[str, str]] = []
        if avg_delta <= -2.5:
            detected.append(
                (
                    "prefer_shorter_clauses",
                    f"定稿倾向进一步拆短气口（平均单句比初稿短约 {abs(avg_delta)} 字，控制在更利落的短句节奏）",
                )
            )
        elif avg_delta >= 2.5:
            detected.append(
                (
                    "prefer_richer_clauses",
                    f"定稿倾向补充具体语境细节（平均单句比初稿长约 {avg_delta} 字）",
                )
            )

        matcher = difflib.SequenceMatcher(a=draft_clauses, b=final_clauses)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "replace":
                for before, after in zip(draft_clauses[i1:i2], final_clauses[j1:j2]):
                    if before != after and len(before) <= 24 and len(after) <= 24:
                        key = f"replace:{before}->{after}"
                        detected.append((key, f"表达替换偏好：倾向把「{before}」改口为更顺嘴的「{after}」"))
            elif tag == "delete":
                for deleted in draft_clauses[i1:i2][:2]:
                    if 2 <= len(deleted) <= 18:
                        key = f"drop:{deleted}"
                        detected.append((key, f"删减冗余偏好：录制前常直接删掉过渡句「{deleted}」"))

        updated_obs: list[StyleObservation] = []
        newly_validated: list[StyleObservation] = []

        for key, desc in detected[:6]:
            prev = store.get(key, {"count": 0, "description": desc})
            prev_tier = _tier_for_count(int(prev["count"]))
            new_count = int(prev["count"]) + 1
            new_tier = _tier_for_count(new_count)
            store[key] = {
                "count": new_count,
                "tier": new_tier,
                "description": desc,
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            }
            obs = StyleObservation(key=key, description=desc, count=new_count, tier=new_tier)
            updated_obs.append(obs)
            if prev_tier != "validated" and new_tier == "validated":
                newly_validated.append(obs)

        self._save_store(store)
        if newly_validated:
            self._promote_to_voice_profile(newly_validated)

        return DiffEvolutionResult(
            observations_updated=updated_obs,
            newly_validated=newly_validated,
            avg_clause_delta=avg_delta,
        )

    def _promote_to_voice_profile(self, validated_items: list[StyleObservation]) -> None:
        profile_path = self.vault_root / "craft" / "voice" / "my-oral-style.md"
        self.guard.check_write(profile_path, actor="agent")
        if not profile_path.exists():
            return

        meta, body = parse_markdown_document(profile_path.read_text(encoding="utf-8"))
        meta["confidence"] = "validated"
        meta["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        section_header = "## 5. 经实战定稿验证的进化规则（Validated）"
        body = body.replace("- 暂无自动晋升条目（运行 `pagent oral-evolve` 比对初稿与定稿后自动累积）。\n", "")
        if section_header not in body:
            body = body.rstrip("\n") + f"\n\n{section_header}\n"

        for item in validated_items:
            bullet = f"- [validated · 命中 {item.count} 次] {item.description}"
            if item.description not in body:
                body = body.rstrip("\n") + "\n" + bullet + "\n"

        profile_path.write_text(dump_markdown_document(meta, body), encoding="utf-8")

    def _load_store(self) -> dict[str, dict[str, object]]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def _save_store(self, data: dict[str, dict[str, object]]) -> None:
        self.guard.check_write(self.state_path, actor="agent")
        self.state_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
