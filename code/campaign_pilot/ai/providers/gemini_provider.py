"""Cloud Gemini provider wrapping `GeminiClient` and `google-genai` SDK."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel

from campaign_pilot.ai.gemini_client import (
    GeminiClient,
    GeminiConfigError,
    GeminiMalformedResponseError,
    GeminiModelError,
    GeminiTransientError,
)

from .base import (
    AIProvider,
    ProviderConfigError,
    ProviderHealth,
    ProviderMalformedResponseError,
    ProviderModelError,
    ProviderResponse,
    ProviderTransientError,
    ProviderUnavailableError,
    ProviderUsage,
)

T = TypeVar("T", bound=BaseModel)


def _mime_for_path(p: Path) -> str:
    ext = p.suffix.lower()
    overrides = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".webm": "video/webm",
    }
    if ext in overrides:
        return overrides[ext]
    guessed, _ = mimetypes.guess_type(str(p))
    return guessed or "application/octet-stream"


class GeminiProvider(AIProvider):
    """Gemini Developer API provider via `GeminiClient`."""

    provider_name = "gemini"

    def __init__(
        self,
        model: Optional[str] = None,
        client: Optional[GeminiClient] = None,
        cache: Optional[Any] = None,
    ) -> None:
        self._model_override = model
        self._client = client
        self._cache = cache
        self._uploaded_video_cache: dict[str, str] = {}

    def _get_client(self) -> GeminiClient:
        if self._client is None:
            try:
                self._client = GeminiClient(model=self._model_override)
            except GeminiConfigError as exc:
                raise ProviderConfigError(str(exc)) from exc
        return self._client

    def get_model_for_task(self, task: str) -> str:
        if self._client is not None:
            return self._client.model
        import os
        return (self._model_override or os.environ.get("GEMINI_MODEL", "") or "gemini-3.8-flash").strip()

    def health_check(self) -> ProviderHealth:
        try:
            client = self._get_client()
            available_models: list[str] = []
            try:
                models_iter = client._client.models.list()
                available_models = [
                    getattr(m, "name", "") for m in models_iter if getattr(m, "name", "")
                ][:20]
            except Exception as exc:
                return ProviderHealth(
                    provider="gemini",
                    available=False,
                    endpoint_or_sdk="google-genai",
                    configured_models={"default": client.model},
                    error=f"Gemini API key present, but model listing failed: {exc}",
                )
            return ProviderHealth(
                provider="gemini",
                available=True,
                endpoint_or_sdk="google-genai",
                configured_models={"default": client.model},
                available_models=available_models,
            )
        except ProviderConfigError as exc:
            return ProviderHealth(
                provider="gemini",
                available=False,
                endpoint_or_sdk="google-genai",
                configured_models={"default": self.get_model_for_task("campaign_reasoning")},
                error=str(exc),
            )

    def _invoke(
        self,
        *,
        contents: list[Any],
        system_instruction: str,
        response_schema: Type[T],
        temperature: float,
    ) -> ProviderResponse:
        client = self._get_client()
        try:
            res = client.generate_structured(
                contents=contents,
                system_instruction=system_instruction,
                response_schema=response_schema,
                temperature=temperature,
            )
        except GeminiConfigError as exc:
            raise ProviderConfigError(str(exc)) from exc
        except GeminiModelError as exc:
            raise ProviderModelError(str(exc)) from exc
        except GeminiMalformedResponseError as exc:
            raise ProviderMalformedResponseError(str(exc)) from exc
        except GeminiTransientError as exc:
            raise ProviderTransientError(str(exc)) from exc
        except Exception as exc:
            raise ProviderUnavailableError(str(exc)) from exc

        has_tok = (
            res.usage.input_tokens is not None
            or res.usage.output_tokens is not None
            or res.usage.total_tokens is not None
        )
        return ProviderResponse(
            parsed=res.parsed,
            raw_text=res.parsed.model_dump_json(),
            usage=ProviderUsage(
                provider="gemini",
                model_id=res.model_id,
                input_tokens=res.usage.input_tokens,
                output_tokens=res.usage.output_tokens,
                total_tokens=res.usage.total_tokens,
                token_unit="gemini_usage_metadata" if has_tok else "unavailable",
            ),
            latency_ms=res.latency_ms,
            retry_count=res.retry_count,
        )

    def generate_structured(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        return self._invoke(
            contents=[prompt],
            system_instruction=system_instruction,
            response_schema=response_schema,
            temperature=temperature,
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
        client = self._get_client()
        contents: list[Any] = [prompt]
        for p in image_paths:
            contents.append(client.part_from_bytes(data=p.read_bytes(), mime_type=_mime_for_path(p)))
        return self._invoke(
            contents=contents,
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
        import hashlib

        client = self._get_client()
        vid_sha = hashlib.sha256(video_path.read_bytes()).hexdigest()
        uploaded = None
        cached_name = self._uploaded_video_cache.get(vid_sha)
        if not cached_name and self._cache is not None:
            entry = self._cache.get("uploaded_files", vid_sha)
            if entry:
                cached_name = entry.get("name")
        if cached_name:
            try:
                uploaded = client.get_uploaded_file(cached_name)
            except Exception:
                uploaded = None
        if uploaded is None:
            uploaded = client.upload_and_wait_file(video_path, mime_type=_mime_for_path(video_path))
            uname = getattr(uploaded, "name", None)
            if uname:
                self._uploaded_video_cache[vid_sha] = uname
                if self._cache is not None:
                    self._cache.set("uploaded_files", vid_sha, {"name": uname})
        return self._invoke(
            contents=[prompt, uploaded],
            system_instruction=system_instruction,
            response_schema=response_schema,
            temperature=temperature,
        )
