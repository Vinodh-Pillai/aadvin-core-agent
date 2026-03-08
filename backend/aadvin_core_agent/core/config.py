"""Typed runtime configuration for AadVin Core Agent."""

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from .enums import CommandApprovalMode, LLMProviderType


class LLMProviderConfig(BaseModel):
    """Provider configuration for one LLM endpoint."""

    model_config = ConfigDict(extra="forbid")

    provider_type: LLMProviderType
    endpoint_url: HttpUrl
    model_name: str = Field(min_length=1)
    api_key: str | None = None
    timeout: int = Field(default=60, ge=5, le=600)
    retry_count: int = Field(default=2, ge=0, le=10)


class ExecutionConfig(BaseModel):
    """Execution and governance safeguards."""

    model_config = ConfigDict(extra="forbid")

    command_approval_mode: CommandApprovalMode = CommandApprovalMode.AUTO
    max_steps_per_goal: int = Field(default=50, ge=1)
    max_retries_per_task: int = Field(default=3, ge=0)
    max_backtracks_per_task: int = Field(default=3, ge=0)
    command_timeout_seconds: int = Field(default=180, ge=5)
    context_compaction_threshold: float = Field(default=0.5, gt=0.0, le=1.0)


class UIConfig(BaseModel):
    """Dashboard preferences."""

    model_config = ConfigDict(extra="forbid")

    theme: str = "dark-neon"
    animation_level: str = "high"
    terminal_font_size: int = Field(default=13, ge=10, le=24)


class RuntimeConfig(BaseModel):
    """Root runtime configuration."""

    model_config = ConfigDict(extra="forbid")

    llm: LLMProviderConfig
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    ui: UIConfig = Field(default_factory=UIConfig)
