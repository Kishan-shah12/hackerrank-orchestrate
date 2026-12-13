"""Common normalized interfaces, responses, usage, health, and errors for AI providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ProviderError(RuntimeError):
    """Base exception for all AI provider errors."""


class ProviderConfigError(ProviderError):
    """Raised when required provider configuration or credentials are missing."""


class ProviderUnavailableError(ProviderError):
    """Raised when a selected provider or required local model/tool is unavailable."""


class PrivacyBlockedError(ProviderError):
    """Raised when a cloud provider is blocked by ALLOW_CLOUD_DATA=false."""


class ProviderModelError(ProviderError):
    """Raised when the configured model ID is invalid or unsupported."""


class ProviderTransientError(ProviderError):
    """Raised after retries are exhausted on rate limits, timeouts, or 5xx."""


class ProviderMalformedResponseError(ProviderError):
    """Raised when a provider returns invalid JSON or fails Pydantic validation."""


@dataclass(frozen=True)
class ProviderUsage:
    provider: str  # "ollama" | "gemini"
    model_id: str
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    total_tokens: Optional[int]
    token_unit: str  # "ollama_eval_counts" | "gemini_usage_metadata" | "unavailable"


@dataclass(frozen=True)
class ProviderResponse:
    parsed: Any
    raw_text: str
    usage: ProviderUsage
    latency_ms: float
    retry_count: int


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    available: bool
    endpoint_or_sdk: str
    configured_models: dict[str, str] = field(default_factory=dict)
    available_models: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None


class AIProvider(ABC):
    """Normalized interface implemented by OllamaProvider and GeminiProvider."""

    provider_name: str

    @abstractmethod
    def get_model_for_task(self, task: str) -> str:
        """Return the configured model identifier for `task`."""

    @abstractmethod
    def health_check(self) -> ProviderHealth:
        """Check connectivity and model availability without exposing secrets."""

    @abstractmethod
    def generate_structured(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        """Run structured JSON text reasoning validated against `response_schema`."""

    @abstractmethod
    def analyze_images(
        self,
        *,
        prompt: str,
        image_paths: list[Path],
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        """Analyze one or more local image files and return structured `response_schema`."""

    @abstractmethod
    def analyze_video(
        self,
        *,
        prompt: str,
        video_path: Path,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        """Analyze a local video file (via native upload or FFmpeg frames) into `response_schema`."""
