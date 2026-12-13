"""Local Ollama provider using the official Ollama REST API and FFmpeg for video frames."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional, Type, TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from campaign_pilot.config import DEFAULT_PATHS

from .base import (
    AIProvider,
    ProviderHealth,
    ProviderMalformedResponseError,
    ProviderModelError,
    ProviderResponse,
    ProviderTransientError,
    ProviderUnavailableError,
    ProviderUsage,
)

T = TypeVar("T", bound=BaseModel)

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_TEXT_MODEL = "qwen2.5:3b"
DEFAULT_OLLAMA_VISION_MODEL = "qwen2.5vl:3b"


def extract_video_frames_ffmpeg(
    video_path: Path,
    *,
    num_frames: int = 4,
) -> tuple[list[tuple[Path, str]], Path]:
    """
    Extract evenly spaced frames with timestamps from `video_path` using FFmpeg.

    Returns (list of (frame_path, timestamp_label), temp_dir_path).
    Caller is responsible for cleaning up temp_dir_path.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise ProviderUnavailableError(
            "FFmpeg is not installed or not on PATH. Install ffmpeg (e.g., `brew install ffmpeg`) "
            "to extract timestamped frames for local Ollama video analysis."
        )

    ffprobe_bin = shutil.which("ffprobe")
    duration_sec = 0.0
    if ffprobe_bin:
        probe = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0 and probe.stdout.strip():
            try:
                duration_sec = float(probe.stdout.strip())
            except ValueError:
                duration_sec = 0.0

    tmp_dir = Path(tempfile.mkdtemp(prefix="ollama_frames_"))
    frames: list[tuple[Path, str]] = []

    if duration_sec > 0.5:
        timestamps = [
            round(duration_sec * (i / max(1, num_frames)), 2) for i in range(num_frames)
        ]
    else:
        timestamps = [0.0, 1.0, 2.0, 3.0][:num_frames]

    for idx, ts in enumerate(timestamps, start=1):
        out_frame = tmp_dir / f"frame_{idx:02d}.jpg"
        cmd = [
            ffmpeg_bin,
            "-y",
            "-ss",
            f"{ts:.2f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(out_frame),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0 and out_frame.exists():
            mm = int(ts // 60)
            ss = int(ts % 60)
            frames.append((out_frame, f"{mm:02d}:{ss:02d}"))

    if not frames:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise ProviderUnavailableError(f"FFmpeg failed to extract frames from {video_path.name}.")

    return frames, tmp_dir


class OllamaProvider(AIProvider):
    """Local Ollama REST API provider (no cloud calls, no Gemini dependency)."""

    provider_name = "ollama"

    def __init__(
        self,
        base_url: Optional[str] = None,
        text_model: Optional[str] = None,
        vision_model: Optional[str] = None,
        timeout_seconds: float = 120.0,
        max_retries: int = 2,
        backoff_base_seconds: float = 1.0,
    ) -> None:
        load_dotenv(DEFAULT_PATHS.repo_root / ".env", override=False)
        load_dotenv(DEFAULT_PATHS.code_dir / ".env", override=False)

        self.base_url = (
            base_url or os.environ.get("OLLAMA_BASE_URL", "") or DEFAULT_OLLAMA_BASE_URL
        ).rstrip("/")
        self.text_model = (
            text_model or os.environ.get("OLLAMA_TEXT_MODEL", "") or DEFAULT_OLLAMA_TEXT_MODEL
        ).strip()
        self.vision_model = (
            vision_model or os.environ.get("OLLAMA_VISION_MODEL", "") or DEFAULT_OLLAMA_VISION_MODEL
        ).strip()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds

    def get_model_for_task(self, task: str) -> str:
        if task in ("creative_image", "creative_video"):
            return self.vision_model
        return self.text_model

    def _http_json(self, path: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 404 or "not found" in body.lower():
                raise ProviderModelError(f"Ollama model or endpoint not found ({url}): {body}") from exc
            if exc.code in (429, 500, 502, 503, 504):
                raise ProviderTransientError(f"Ollama HTTP {exc.code}: {body}") from exc
            raise ProviderUnavailableError(f"Ollama HTTP {exc.code}: {body}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            raise ProviderUnavailableError(
                f"Cannot reach local Ollama at {self.base_url}: {exc}. Ensure `ollama serve` is running."
            ) from exc

    def list_local_models(self) -> list[str]:
        data = self._http_json("/api/tags")
        return [m.get("name", "") for m in data.get("models", []) if m.get("name")]

    def _ensure_model_available(self, model_name: str) -> None:
        models = self.list_local_models()
        if model_name not in models:
            raise ProviderUnavailableError(
                f"Ollama model {model_name!r} is not installed locally (available: {models}). "
                f"Run `ollama pull {model_name}` first."
            )

    def health_check(self) -> ProviderHealth:
        ffmpeg_ok = shutil.which("ffmpeg") is not None
        try:
            models = self.list_local_models()
            text_ok = self.text_model in models
            vision_ok = self.vision_model in models
            return ProviderHealth(
                provider="ollama",
                available=text_ok,
                endpoint_or_sdk=self.base_url,
                configured_models={"text": self.text_model, "vision": self.vision_model},
                available_models=models,
                details={
                    "text_model_installed": text_ok,
                    "vision_model_installed": vision_ok,
                    "ffmpeg_installed": ffmpeg_ok,
                },
                error=None if (text_ok and vision_ok) else (
                    f"Missing local model(s): "
                    + ", ".join(
                        m for m, ok in ((self.text_model, text_ok), (self.vision_model, vision_ok)) if not ok
                    )
                ),
            )
        except Exception as exc:
            return ProviderHealth(
                provider="ollama",
                available=False,
                endpoint_or_sdk=self.base_url,
                configured_models={"text": self.text_model, "vision": self.vision_model},
                details={"ffmpeg_installed": ffmpeg_ok},
                error=str(exc),
            )

    def _chat_structured(
        self,
        *,
        model: str,
        prompt: str,
        system_instruction: str,
        response_schema: Type[T],
        images_b64: Optional[list[str]] = None,
        temperature: float = 0.1,
    ) -> ProviderResponse:
        self._ensure_model_available(model)

        schema_json = response_schema.model_json_schema()
        user_msg: dict[str, Any] = {"role": "user", "content": prompt}
        if images_b64:
            user_msg["images"] = images_b64

        payload: dict[str, Any] = {
            "model": model,
            "stream": False,
            "format": schema_json,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_instruction},
                user_msg,
            ],
        }

        retries = 0
        start = time.perf_counter()
        last_exc: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                raw_resp = self._http_json("/api/chat", payload=payload)
                latency_ms = (time.perf_counter() - start) * 1000.0
                content = (raw_resp.get("message") or {}).get("content", "")
                if not content or not isinstance(content, str):
                    raise ProviderMalformedResponseError("Ollama returned empty message content.")

                try:
                    data = json.loads(content)
                    parsed = response_schema.model_validate(data)
                except (json.JSONDecodeError, ValidationError) as exc:
                    raise ProviderMalformedResponseError(
                        f"Ollama response failed {response_schema.__name__} validation: {exc}"
                    ) from exc

                in_tok = raw_resp.get("prompt_eval_count")
                out_tok = raw_resp.get("eval_count")
                tot_tok = (
                    (in_tok + out_tok)
                    if isinstance(in_tok, int) and isinstance(out_tok, int)
                    else None
                )
                usage = ProviderUsage(
                    provider="ollama",
                    model_id=raw_resp.get("model", model),
                    input_tokens=in_tok if isinstance(in_tok, int) else None,
                    output_tokens=out_tok if isinstance(out_tok, int) else None,
                    total_tokens=tot_tok,
                    token_unit="ollama_eval_counts" if tot_tok is not None else "unavailable",
                )
                return ProviderResponse(
                    parsed=parsed,
                    raw_text=content,
                    usage=usage,
                    latency_ms=latency_ms,
                    retry_count=retries,
                )
            except (ProviderMalformedResponseError, ProviderModelError):
                raise
            except ProviderTransientError as exc:
                if attempt < self.max_retries:
                    retries += 1
                    last_exc = exc
                    time.sleep(self.backoff_base_seconds * (2 ** attempt))
                    continue
                raise

        raise ProviderTransientError(f"Ollama transient error: {last_exc}")

    def generate_structured(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> ProviderResponse:
        return self._chat_structured(
            model=self.text_model,
            prompt=prompt,
            system_instruction=system_instruction,
            response_schema=response_schema,
            images_b64=None,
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
        b64_list = [base64.b64encode(p.read_bytes()).decode("ascii") for p in image_paths]
        return self._chat_structured(
            model=self.vision_model,
            prompt=prompt,
            system_instruction=system_instruction,
            response_schema=response_schema,
            images_b64=b64_list,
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
        frames, tmp_dir = extract_video_frames_ffmpeg(video_path, num_frames=4)
        try:
            ts_note = ", ".join(f"frame_{i+1}@{ts}" for i, (_, ts) in enumerate(frames))
            full_prompt = (
                f"{prompt}\n\n"
                f"Extracted video frames in chronological order: {ts_note}. "
                "Report only what is visible in these frames and cite their timestamps."
            )
            b64_list = [base64.b64encode(fp.read_bytes()).decode("ascii") for fp, _ in frames]
            return self._chat_structured(
                model=self.vision_model,
                prompt=full_prompt,
                system_instruction=system_instruction,
                response_schema=response_schema,
                images_b64=b64_list,
                temperature=temperature,
            )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
