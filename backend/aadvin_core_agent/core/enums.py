"""Shared enums for runtime schemas and contracts."""

from enum import Enum


class LLMProviderType(str, Enum):
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    VLLM = "vllm"
    LM_STUDIO = "lm_studio"


class CommandApprovalMode(str, Enum):
    AUTO = "auto"
    CONFIRM = "confirm"
    SAFE_ONLY = "safe-only"


class CommandSafety(str, Enum):
    SAFE = "safe"
    CAUTION = "caution"
    DANGEROUS = "dangerous"
    UNKNOWN = "unknown"


class StateClassification(str, Enum):
    PROGRESSING = "progressing"
    BLOCKED = "blocked"
    RETRYING = "retrying"
    BACKTRACKING = "backtracking"
    REQUIRES_HUMAN_REVIEW = "requires_human_review"
    COMPLETED = "completed"


class TaskStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    RETRYING = "retrying"
    BACKTRACKING = "backtracking"
    COMPLETED = "completed"
    FAILED = "failed"


class GoalStatus(str, Enum):
    ACTIVE = "active"
    REQUIRES_HUMAN_REVIEW = "requires_human_review"
    COMPLETED = "completed"
    FAILED = "failed"
