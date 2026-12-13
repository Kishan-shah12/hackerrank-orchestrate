"""Explicit local macOS Vision + AVFoundation + Ollama qwen2.5:3b creative provider."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Optional, Type, TypeVar

from pydantic import BaseModel

from campaign_pilot.config import DEFAULT_PATHS

from .base import AIProvider, ProviderHealth, ProviderResponse, ProviderUnavailableError
from .ollama_provider import OllamaProvider

T = TypeVar("T", bound=BaseModel)


class MacOSVisionProvider(AIProvider):
    """
    Uses native Apple Vision (VNRecognizeTextRequest + VNClassifyImageRequest) and
    AVFoundation (AVAssetImageGenerator) via compiled Swift helper, then structures
    observations with local Ollama `qwen2.5:3b`.
    """

    provider_name = "macos_vision"

    def __init__(
        self,
        ollama_text_provider: Optional[OllamaProvider] = None,
        helper_bin: Optional[Path] = None,
    ) -> None:
        self._ollama = ollama_text_provider or OllamaProvider()
        self._helper_bin = helper_bin or (DEFAULT_PATHS.code_dir / ".cache" / "macos_vision_helper")

    def get_model_for_task(self, task: str) -> str:
        return f"apple_vision+avfoundation+{self._ollama.text_model}"

    def _run_helper(self, flag: str, media_path: Path) -> dict:
        if not self._helper_bin.exists():
            raise ProviderUnavailableError(
                f"macOS Vision helper binary not found at {self._helper_bin}."
            )
        res = subprocess.run(
            [str(self._helper_bin), flag, str(media_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            raise ProviderUnavailableError(
                f"macOS Vision helper failed on {media_path.name}: {res.stderr.strip()}"
            )
        return json.loads(res.stdout)

    def health_check(self) -> ProviderHealth:
        ok = self._helper_bin.exists()
        return ProviderHealth(
            provider="macos_vision",
            available=ok,
            endpoint_or_sdk="Apple Vision + AVFoundation + Ollama",
            configured_models={"vision_fallback": self.get_model_for_task("creative_image")},
            details={"helper_binary_exists": ok},
            error=None if ok else f"Missing helper binary at {self._helper_bin}",
        )

    def generate_structured(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        resp = self._ollama.generate_structured(
            prompt=prompt,
            system_instruction=system_instruction,
            response_schema=response_schema,
            temperature=temperature,
        )
        return ProviderResponse(
            parsed=resp.parsed,
            raw_text=resp.raw_text,
            usage=resp.usage.__class__(
                provider="macos_vision",
                model_id=self.get_model_for_task("text"),
                input_tokens=resp.usage.input_tokens,
                output_tokens=resp.usage.output_tokens,
                total_tokens=resp.usage.total_tokens,
                token_unit=resp.usage.token_unit,
            ),
            latency_ms=resp.latency_ms,
            retry_count=resp.retry_count,
        )

    def analyze_images(
        self,
        *,
        prompt: str,
        image_paths: list[Path],
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        inspections = [self._run_helper("--image", p) for p in image_paths]
        enriched_prompt = (
            f"{prompt}\n\n"
            "Local Apple Vision OCR & visual classification observations (do NOT invent unseen text):\n"
            f"{json.dumps(inspections, ensure_ascii=False)}"
        )
        return self.generate_structured(
            prompt=enriched_prompt,
            system_instruction=system_instruction,
            response_schema=response_schema,
            temperature=temperature,
        )

    def analyze_video(
        self,
        *,
        prompt: str,
        video_path: Path,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        inspection = self._run_helper("--video", video_path)
        enriched_prompt = (
            f"{prompt}\n\n"
            "Local Apple AVFoundation timestamped frames + Apple Vision OCR & labels (do NOT invent unseen text):\n"
            f"{json.dumps(inspection, ensure_ascii=False)}"
        )
        return self.generate_structured(
            prompt=enriched_prompt,
            system_instruction=system_instruction,
            response_schema=response_schema,
            temperature=temperature,
        )
