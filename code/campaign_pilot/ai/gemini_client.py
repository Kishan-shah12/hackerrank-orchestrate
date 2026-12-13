"""Gemini Developer API client wrapper using google-genai SDK."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Type, TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from campaign_pilot.config import DEFAULT_PATHS

T = TypeVar("T", bound=BaseModel)

DEFAULT_MODEL = "gemini-3.8-flash"


class GeminiClientError(RuntimeError):
    """Base error for Gemini client failures."""


class GeminiConfigError(GeminiClientError):
    """Raised when GEMINI_API_KEY or configuration is missing/invalid."""


class GeminiModelError(GeminiClientError):
    """Raised when the requested Gemini model is invalid or rejected."""


class GeminiTransientError(GeminiClientError):
    """Raised after retries are exhausted on rate limits, timeouts, or 5xx."""


class GeminiMalformedResponseError(GeminiClientError):
    """Raised when Gemini returns invalid JSON or fails Pydantic validation."""


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


@dataclass(frozen=True)
class GeminiCallResult:
    parsed: Any
    usage: TokenUsage
    latency_ms: float
    retry_count: int
    model_id: str


def _extract_usage(response: Any) -> TokenUsage:
    meta = getattr(response, "usage_metadata", None) or getattr(response, "usage", None)
    if meta is None:
        return TokenUsage(None, None, None)
    in_tok = getattr(meta, "prompt_token_count", None) or getattr(meta, "input_tokens", None)
    out_tok = getattr(meta, "candidates_token_count", None) or getattr(meta, "output_tokens", None)
    tot_tok = getattr(meta, "total_token_count", None) or getattr(meta, "total_tokens", None)
    return TokenUsage(in_tok, out_tok, tot_tok)


def _is_transient_exception(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in ("429", "rate limit", "resource_exhausted", "503", "500", "unavailable", "timeout", "timed out")
    )


def _is_invalid_model_exception(exc: Exception) -> bool:
    msg = str(exc).lower()
    return ("model" in msg and ("not found" in msg or "invalid" in msg or "404" in msg))


class GeminiClient:
    """Wrapper around `google.genai.Client` with retries, Files API, and Pydantic parsing."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 60.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
        sdk_client: Any | None = None,
    ) -> None:
        load_dotenv(DEFAULT_PATHS.repo_root / ".env", override=False)
        load_dotenv(DEFAULT_PATHS.code_dir / ".env", override=False)

        self.api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "").strip()
        self.model = (model or os.environ.get("GEMINI_MODEL", "") or DEFAULT_MODEL).strip()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds

        if sdk_client is not None:
            self._client = sdk_client
        else:
            if not self.api_key:
                raise GeminiConfigError(
                    "GEMINI_API_KEY is not set. Add it to your environment or code/.env."
                )
            self._client = genai.Client(api_key=self.api_key)

    def _call_sdk_structured(
        self,
        *,
        contents: list[Any],
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> Any:
        # Prefer Interactions API when available on the installed google-genai SDK;
        # fall back to models.generate_content on SDK 1.14.0 where client.interactions is absent.
        if hasattr(self._client, "interactions"):
            return self._client.interactions.create(
                model=self.model,
                input=contents,
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=response_schema,
            )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=response_schema,
            http_options=types.HttpOptions(timeout=int(self.timeout_seconds * 1000)),
        )
        return self._client.models.generate_content(
            model=self.model,
            contents=contents,
            config=config,
        )

    def generate_structured(
        self,
        *,
        contents: list[Any],
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> GeminiCallResult:
        """Call Gemini with retries and validate JSON output into `response_schema`."""
        last_exc: Exception | None = None
        retries = 0
        start = time.perf_counter()

        for attempt in range(self.max_retries + 1):
            try:
                response = self._call_sdk_structured(
                    contents=contents,
                    system_instruction=system_instruction,
                    response_schema=response_schema,
                    temperature=temperature,
                )
                latency_ms = (time.perf_counter() - start) * 1000.0
                usage = _extract_usage(response)

                parsed_obj = getattr(response, "parsed", None)
                if isinstance(parsed_obj, response_schema):
                    return GeminiCallResult(
                        parsed=parsed_obj,
                        usage=usage,
                        latency_ms=latency_ms,
                        retry_count=retries,
                        model_id=self.model,
                    )

                raw_text = getattr(response, "text", None)
                if not raw_text or not isinstance(raw_text, str):
                    raise GeminiMalformedResponseError("Gemini returned empty or non-text response.")

                try:
                    data = json.loads(raw_text)
                    validated = response_schema.model_validate(data)
                except (json.JSONDecodeError, ValidationError) as exc:
                    raise GeminiMalformedResponseError(
                        f"Malformed Gemini response for {response_schema.__name__}: {exc}"
                    ) from exc

                return GeminiCallResult(
                    parsed=validated,
                    usage=usage,
                    latency_ms=latency_ms,
                    retry_count=retries,
                    model_id=self.model,
                )
            except GeminiMalformedResponseError:
                raise
            except Exception as exc:
                if _is_invalid_model_exception(exc):
                    raise GeminiModelError(f"Invalid Gemini model {self.model!r}: {exc}") from exc
                if _is_transient_exception(exc) and attempt < self.max_retries:
                    retries += 1
                    last_exc = exc
                    time.sleep(self.backoff_base_seconds * (2 ** attempt))
                    continue
                if _is_transient_exception(exc):
                    raise GeminiTransientError(
                        f"Gemini transient failure after {retries} retries: {exc}"
                    ) from exc
                raise GeminiClientError(f"Gemini API error: {exc}") from exc

        raise GeminiTransientError(f"Gemini transient failure: {last_exc}")

    def upload_and_wait_file(
        self,
        file_path: Path,
        mime_type: str,
        poll_interval_seconds: float = 1.0,
        max_wait_seconds: float = 120.0,
    ) -> Any:
        """Upload a media file via Gemini Files API and wait until ACTIVE."""
        uploaded = self._client.files.upload(
            file=str(file_path),
            config=types.UploadFileConfig(mime_type=mime_type),
        )
        deadline = time.monotonic() + max_wait_seconds
        while True:
            state = getattr(getattr(uploaded, "state", None), "name", None) or str(
                getattr(uploaded, "state", "ACTIVE")
            )
            if "ACTIVE" in state.upper():
                return uploaded
            if "FAILED" in state.upper():
                raise GeminiClientError(f"Gemini file processing failed for {file_path.name}")
            if time.monotonic() >= deadline:
                raise GeminiTransientError(f"Timed out waiting for Gemini file {file_path.name}")
            time.sleep(poll_interval_seconds)
            uploaded = self._client.files.get(name=uploaded.name)

    def get_uploaded_file(self, file_name: str) -> Any:
        return self._client.files.get(name=file_name)

    @staticmethod
    def part_from_bytes(data: bytes, mime_type: str) -> types.Part:
        return types.Part.from_bytes(data=data, mime_type=mime_type)
