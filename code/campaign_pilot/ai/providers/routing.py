"""Operating modes, per-task routing rules, and explicit cloud privacy controls."""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from dotenv import load_dotenv

from campaign_pilot.config import DEFAULT_PATHS

from .base import PrivacyBlockedError, ProviderConfigError


class AIMode(str, Enum):
    LOCAL = "local"
    GEMINI = "gemini"
    HYBRID = "hybrid"


class TaskType(str, Enum):
    CAMPAIGN_REASONING = "campaign_reasoning"
    CREATIVE_IMAGE = "creative_image"
    CREATIVE_VIDEO = "creative_video"
    EXPERIMENT_INTERPRETATION = "experiment_interpretation"


_DEFAULT_HYBRID_ROUTING: dict[TaskType, str] = {
    TaskType.CAMPAIGN_REASONING: "gemini",
    TaskType.CREATIVE_IMAGE: "ollama",
    TaskType.CREATIVE_VIDEO: "ollama",
    TaskType.EXPERIMENT_INTERPRETATION: "gemini",
}


def _parse_bool(val: Optional[str], default: bool = False) -> bool:
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _normalize_provider_name(val: Optional[str]) -> Optional[str]:
    if val is None or val.strip() == "":
        return None
    low = val.strip().lower()
    if low not in ("ollama", "gemini", "macos_vision"):
        raise ProviderConfigError(
            f"Invalid provider name {val!r}; expected 'ollama', 'gemini', or 'macos_vision'."
        )
    return low


@dataclass(frozen=True)
class RoutingConfig:
    mode: AIMode
    allow_cloud_data: bool
    task_providers: dict[TaskType, str]

    @classmethod
    def from_env(
        cls,
        *,
        mode_override: Optional[str] = None,
        allow_cloud_override: Optional[bool] = None,
    ) -> "RoutingConfig":
        load_dotenv(DEFAULT_PATHS.repo_root / ".env", override=False)
        load_dotenv(DEFAULT_PATHS.code_dir / ".env", override=False)

        raw_mode = (mode_override or os.environ.get("AI_MODE", "local") or "local").strip().lower()
        try:
            mode = AIMode(raw_mode)
        except ValueError as exc:
            raise ProviderConfigError(
                f"Invalid AI_MODE={raw_mode!r}; expected 'local', 'gemini', or 'hybrid'."
            ) from exc

        allow_cloud = (
            allow_cloud_override
            if allow_cloud_override is not None
            else _parse_bool(os.environ.get("ALLOW_CLOUD_DATA"), default=False)
        )

        reasoner_ov = _normalize_provider_name(os.environ.get("CAMPAIGN_REASONER_PROVIDER"))
        creative_ov = _normalize_provider_name(os.environ.get("CREATIVE_ANALYZER_PROVIDER"))
        exp_ov = _normalize_provider_name(os.environ.get("EXPERIMENT_ANALYZER_PROVIDER"))

        if mode == AIMode.LOCAL:
            creative_local = creative_ov or (
                "macos_vision"
                if _parse_bool(os.environ.get("ALLOW_LOCAL_VISION_FALLBACK"), default=False)
                else "ollama"
            )
            mapping = {
                TaskType.CAMPAIGN_REASONING: "ollama",
                TaskType.CREATIVE_IMAGE: creative_local,
                TaskType.CREATIVE_VIDEO: creative_local,
                TaskType.EXPERIMENT_INTERPRETATION: "ollama",
            }
        elif mode == AIMode.GEMINI:
            mapping = {
                TaskType.CAMPAIGN_REASONING: "gemini",
                TaskType.CREATIVE_IMAGE: "gemini",
                TaskType.CREATIVE_VIDEO: "gemini",
                TaskType.EXPERIMENT_INTERPRETATION: "gemini",
            }
        else:
            mapping = dict(_DEFAULT_HYBRID_ROUTING)
            if reasoner_ov:
                mapping[TaskType.CAMPAIGN_REASONING] = reasoner_ov
            if creative_ov:
                mapping[TaskType.CREATIVE_IMAGE] = creative_ov
                mapping[TaskType.CREATIVE_VIDEO] = creative_ov
            if exp_ov:
                mapping[TaskType.EXPERIMENT_INTERPRETATION] = exp_ov

        return cls(mode=mode, allow_cloud_data=allow_cloud, task_providers=mapping)

    def resolve_provider_name(self, task: TaskType) -> str:
        provider = self.task_providers[task]
        if provider == "gemini" and self.mode == AIMode.HYBRID and not self.allow_cloud_data:
            raise PrivacyBlockedError(
                f"Task '{task.value}' is routed to Gemini in hybrid mode, but ALLOW_CLOUD_DATA is false. "
                "Set ALLOW_CLOUD_DATA=true to permit sending prompts/media to Google, or route this task to 'ollama'."
            )
        if provider == "gemini" and self.mode == AIMode.GEMINI and os.environ.get("ALLOW_CLOUD_DATA", "").strip().lower() in ("false", "0", "no"):
            raise PrivacyBlockedError(
                f"Task '{task.value}' requires Gemini, but ALLOW_CLOUD_DATA is explicitly set to false."
            )
        return provider
