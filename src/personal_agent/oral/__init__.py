"""Personal-voice oral script profiling, generation, read-aloud auditing, and diff evolution."""

from .evolver import DiffEvolutionResult, OralStyleEvolver
from .profiler import CadenceMetrics, OralVoiceProfiler, analyze_oral_cadence
from .writer import (
    DEFAULT_BANNED_AI_WORDS,
    OralAuditReport,
    OralScriptBundle,
    OralScriptWriter,
    sanitize_and_audit_oral_text,
)

__all__ = [
    "CadenceMetrics",
    "DEFAULT_BANNED_AI_WORDS",
    "DiffEvolutionResult",
    "OralAuditReport",
    "OralScriptBundle",
    "OralScriptWriter",
    "OralStyleEvolver",
    "OralVoiceProfiler",
    "analyze_oral_cadence",
    "sanitize_and_audit_oral_text",
]
