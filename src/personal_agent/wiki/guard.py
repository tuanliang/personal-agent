"""Code-enforced directory write boundaries for the personal LLM-Wiki vault."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

ActorKind = Literal["human", "agent"]


class HumanPurityError(PermissionError):
    """Raised when an automated agent attempts to write into the human-only ideas/ zone."""


class ImmutableSourceError(PermissionError):
    """Raised when attempting to overwrite an already-archived raw file under sources/."""


class VaultAccessGuard:
    """Enforces architectural rules in code rather than relying solely on prompt compliance.

    1. vault/ideas/** is strictly human-authored to protect personal originality.
    2. vault/sources/** is append-only (new files allowed; overwriting existing files blocked).
    """

    def __init__(self, vault_root: Path) -> None:
        self.vault_root = vault_root.resolve()

    def check_write(self, target_path: Path, actor: ActorKind, allow_append_ideas: bool = False) -> Path:
        resolved = target_path.resolve()
        try:
            rel = resolved.relative_to(self.vault_root)
        except ValueError as exc:
            raise PermissionError(f"Target path escapes vault root: {resolved}") from exc

        parts = rel.parts
        if not parts:
            raise PermissionError("Cannot write directly to vault root directory.")

        top_dir = parts[0]
        if top_dir == "ideas" and actor != "human":
            raise HumanPurityError(
                f"Blocked agent write to '{rel}': ideas/ is a human-only originality zone. "
                "Agents may read ideas/ when drafting into writing/, never write to ideas/."
            )

        if top_dir == "sources" and resolved.exists() and not allow_append_ideas:
            raise ImmutableSourceError(
                f"Blocked overwrite of raw source '{rel}': sources/ is immutable once ingested."
            )

        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved
