"""Karpathy LLM-Wiki knowledge operations and write-boundary guards."""

from .guard import HumanPurityError, ImmutableSourceError, VaultAccessGuard
from .ops import WikiEngine

__all__ = ["HumanPurityError", "ImmutableSourceError", "VaultAccessGuard", "WikiEngine"]
