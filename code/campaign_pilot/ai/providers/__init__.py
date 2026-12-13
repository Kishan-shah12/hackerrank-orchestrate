"""Dual-provider AI abstraction (Ollama local + Gemini cloud + Hybrid routing)."""

from .base import (
    AIProvider,
    PrivacyBlockedError,
    ProviderConfigError,
    ProviderError,
    ProviderHealth,
    ProviderMalformedResponseError,
    ProviderModelError,
    ProviderResponse,
    ProviderTransientError,
    ProviderUnavailableError,
    ProviderUsage,
)
from .provider_manager import ProviderManager
from .routing import AIMode, RoutingConfig, TaskType

__all__ = [
    "AIMode",
    "AIProvider",
    "PrivacyBlockedError",
    "ProviderConfigError",
    "ProviderError",
    "ProviderHealth",
    "ProviderMalformedResponseError",
    "ProviderManager",
    "ProviderModelError",
    "ProviderResponse",
    "ProviderTransientError",
    "ProviderUnavailableError",
    "ProviderUsage",
    "RoutingConfig",
    "TaskType",
]
