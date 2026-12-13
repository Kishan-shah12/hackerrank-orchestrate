"""Multimodal creative asset analyzer with persistent SHA-256 caching and Gemini Files API reuse."""

from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path
from typing import Any

from campaign_pilot.config import DEFAULT_PATHS
from campaign_pilot.models import AdVariant, EvidenceBundle

from .cache import PersistentCache
from .gemini_client import GeminiClient
from .schemas import CreativeAnalysisResult, CreativeMediaType
from .usage_tracker import UsageTracker

CREATIVE_PROMPT_VERSION = "creative_v1"

_MIME_OVERRIDES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".m4v": "video/mp4",
}


def get_mime_type(path_or_ext: str) -> str:
    if path_or_ext.startswith(".") and "/" not in path_or_ext and "\\" not in path_or_ext:
        ext = path_or_ext.lower()
    else:
        ext = Path(path_or_ext).suffix.lower()
    if ext in _MIME_OVERRIDES:
        return _MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(f"file{ext}")
    return guessed or "application/octet-stream"


def _load_creative_prompt() -> str:
    p = DEFAULT_PATHS.code_dir / "prompts" / "creative_analysis_v1.md"
    return p.read_text(encoding="utf-8")


class CreativeAnalyzer:
    """Inspects local image/carousel/video assets for ads in an EvidenceBundle."""

    def __init__(
        self,
        client: GeminiClient,
        cache: PersistentCache,
        tracker: UsageTracker,
        prompt_version: str = CREATIVE_PROMPT_VERSION,
    ) -> None:
        self.client = client
        self.cache = cache
        self.tracker = tracker
        self.prompt_version = prompt_version
        self.system_prompt = _load_creative_prompt()

    def _get_or_upload_video(self, file_path: Path, mime_type: str, file_bytes: bytes, case_id: str) -> Any:
        file_sha = hashlib.sha256(file_bytes).hexdigest()
        cache_key = f"{file_sha}_{mime_type.replace('/', '_')}"
        cached_ref = self.cache.get("uploaded_files", cache_key)
        if cached_ref and cached_ref.get("name"):
            try:
                existing = self.client.get_uploaded_file(cached_ref["name"])
                self.tracker.record(
                    case_id=case_id,
                    model_id=self.client.model,
                    call_type="file_upload_reuse",
                    media_calls=1,
                    cached=True,
                    success=True,
                )
                return existing
            except Exception:
                pass  # Re-upload if remote file expired or is unavailable

        uploaded = self.client.upload_and_wait_file(file_path, mime_type=mime_type)
        self.cache.set(
            "uploaded_files",
            cache_key,
            {"name": getattr(uploaded, "name", None), "uri": getattr(uploaded, "uri", None)},
        )
        self.tracker.record(
            case_id=case_id,
            model_id=self.client.model,
            call_type="file_upload",
            media_calls=1,
            cached=False,
            success=True,
        )
        return uploaded

    def analyze_ad(
        self,
        ad: AdVariant,
        *,
        case_id: str,
        use_cache: bool = True,
    ) -> CreativeAnalysisResult:
        existing_assets = [a for a in ad.creative_assets if a.exists and a.resolved_path]
        missing_assets = [a for a in ad.creative_assets if not a.exists]

        media_chunks: list[bytes] = []
        for asset in existing_assets:
            media_chunks.append(Path(asset.resolved_path).read_bytes())  # type: ignore[arg-type]

        if not media_chunks:
            # Text-only or missing media: hash ad metadata so we still cache deterministically
            meta_bytes = f"{ad.ad_id}|{ad.ad_copy or ''}|{ad.cta or ''}|missing={len(missing_assets)}".encode(
                "utf-8"
            )
            media_chunks = [meta_bytes]

        cache_key = self.cache.hash_bytes_list(media_chunks, self.client.model, self.prompt_version)
        if use_cache:
            cached = self.cache.get("creative_analysis", cache_key)
            if cached is not None:
                result = CreativeAnalysisResult.model_validate(cached)
                self.tracker.record(
                    case_id=case_id,
                    model_id=self.client.model,
                    call_type="creative_analysis",
                    media_calls=len(existing_assets),
                    cached=True,
                    success=True,
                )
                return result

        # Determine media_type hint
        if not existing_assets:
            mtype_hint = CreativeMediaType.TEXT_ONLY
        elif any(a.media_type == "video" for a in existing_assets):
            mtype_hint = CreativeMediaType.VIDEO
        elif len(existing_assets) > 1:
            mtype_hint = CreativeMediaType.CAROUSEL
        else:
            mtype_hint = CreativeMediaType.IMAGE

        contents: list[Any] = [
            (
                f"Analyze ad_id={ad.ad_id} (brand={ad.brand}, expected_media_type={mtype_hint.value}).\n"
                f"Metadata ad_copy: {ad.ad_copy or '(none)'}\n"
                f"Metadata cta: {ad.cta or '(none)'}\n"
                f"Missing media files: {[a.relative_path for a in missing_assets]}"
            )
        ]

        for asset, chunk in zip(existing_assets, media_chunks):
            mime_type = get_mime_type(asset.extension or asset.relative_path)
            if asset.media_type == "video":
                uploaded = self._get_or_upload_video(
                    Path(asset.resolved_path), mime_type, chunk, case_id=case_id  # type: ignore[arg-type]
                )
                contents.append(uploaded)
            else:
                contents.append(self.client.part_from_bytes(data=chunk, mime_type=mime_type))

        try:
            call_res = self.client.generate_structured(
                contents=contents,
                system_instruction=self.system_prompt,
                response_schema=CreativeAnalysisResult,
            )
        except Exception as exc:
            self.tracker.record(
                case_id=case_id,
                model_id=self.client.model,
                call_type="creative_analysis",
                media_calls=len(existing_assets),
                cached=False,
                success=False,
                error=str(exc),
            )
            raise

        parsed: CreativeAnalysisResult = call_res.parsed
        self.tracker.record(
            case_id=case_id,
            model_id=call_res.model_id,
            call_type="creative_analysis",
            input_tokens=call_res.usage.input_tokens,
            output_tokens=call_res.usage.output_tokens,
            total_tokens=call_res.usage.total_tokens,
            media_calls=len(existing_assets),
            cached=False,
            latency_ms=call_res.latency_ms,
            success=True,
            retry_count=call_res.retry_count,
        )

        if use_cache:
            self.cache.set("creative_analysis", cache_key, parsed.model_dump(mode="json"))
        return parsed

    def analyze_bundle_ads(
        self,
        bundle: EvidenceBundle,
        *,
        use_cache: bool = True,
        include_peer_ads: bool = True,
    ) -> dict[str, CreativeAnalysisResult]:
        results: dict[str, CreativeAnalysisResult] = {}
        for ad_id, ad in sorted(bundle.ads_by_id.items()):
            results[ad_id] = self.analyze_ad(ad, case_id=bundle.request.case_id, use_cache=use_cache)
        if include_peer_ads:
            for pb in bundle.peer_benchmarks:
                if pb.ad.ad_id not in results:
                    results[pb.ad.ad_id] = self.analyze_ad(
                        pb.ad, case_id=bundle.request.case_id, use_cache=use_cache
                    )
        return results
