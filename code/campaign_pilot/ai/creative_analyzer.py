"""Multimodal creative asset analyzer supporting Ollama (local) and Gemini (cloud) providers."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Optional

from campaign_pilot.config import DEFAULT_PATHS
from campaign_pilot.models import AdVariant, EvidenceBundle

from .cache import PersistentCache
from .gemini_client import GeminiClient
from .providers.gemini_provider import GeminiProvider
from .providers.provider_manager import ProviderManager
from .providers.routing import AIMode, RoutingConfig, TaskType
from .schemas import CreativeAnalysisResult, CreativeMediaType
from .usage_tracker import UsageTracker

CREATIVE_PROMPT_VERSION = "creative_v1"
CREATIVE_SCHEMA_VERSION = "creative_schema_v1"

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
    """Inspects local image/carousel/video assets using the routed AIProvider."""

    def __init__(
        self,
        *,
        cache: PersistentCache,
        tracker: UsageTracker,
        provider_manager: Optional[ProviderManager] = None,
        client: Optional[GeminiClient] = None,
        prompt_version: str = CREATIVE_PROMPT_VERSION,
    ) -> None:
        if provider_manager is not None:
            self.provider_manager = provider_manager
        elif client is not None:
            # Legacy compatibility for mocked GeminiClient unit tests
            self.provider_manager = ProviderManager(
                routing=RoutingConfig(
                    mode=AIMode.GEMINI,
                    allow_cloud_data=True,
                    task_providers={
                        TaskType.CAMPAIGN_REASONING: "gemini",
                        TaskType.CREATIVE_IMAGE: "gemini",
                        TaskType.CREATIVE_VIDEO: "gemini",
                        TaskType.EXPERIMENT_INTERPRETATION: "gemini",
                    },
                ),
                gemini_provider=GeminiProvider(client=client, cache=cache),
            )
        else:
            self.provider_manager = ProviderManager()

        self.cache = cache
        self.tracker = tracker
        self.prompt_version = prompt_version
        self.system_prompt = _load_creative_prompt()

    def analyze_ad(
        self,
        ad: AdVariant,
        *,
        case_id: str,
        use_cache: bool = True,
    ) -> CreativeAnalysisResult:
        existing_assets = [a for a in ad.creative_assets if a.exists and a.resolved_path]
        missing_assets = [a for a in ad.creative_assets if not a.exists]

        is_video = any(a.media_type == "video" for a in existing_assets)
        task = TaskType.CREATIVE_VIDEO if is_video else TaskType.CREATIVE_IMAGE
        provider = self.provider_manager.get_provider(task)
        model_id = provider.get_model_for_task(task.value)

        media_chunks: list[bytes] = []
        for asset in existing_assets:
            media_chunks.append(Path(asset.resolved_path).read_bytes())  # type: ignore[arg-type]

        if not media_chunks:
            meta_bytes = f"{ad.ad_id}|{ad.ad_copy or ''}|{ad.cta or ''}|missing={len(missing_assets)}".encode(
                "utf-8"
            )
            media_chunks = [meta_bytes]

        cache_key = self.cache.hash_bytes_list(
            media_chunks,
            model_id,
            self.prompt_version,
            provider=provider.provider_name,
            schema_version=CREATIVE_SCHEMA_VERSION,
        )
        if use_cache:
            cached = self.cache.get("creative_analysis", cache_key)
            if cached is not None:
                result = CreativeAnalysisResult.model_validate(cached)
                self.tracker.record(
                    case_id=case_id,
                    provider=provider.provider_name,
                    model_id=model_id,
                    call_type="creative_analysis",
                    media_calls=len(existing_assets),
                    cached=True,
                    success=True,
                )
                return result

        if not existing_assets:
            mtype_hint = CreativeMediaType.TEXT_ONLY
        elif is_video:
            mtype_hint = CreativeMediaType.VIDEO
        elif len(existing_assets) > 1:
            mtype_hint = CreativeMediaType.CAROUSEL
        else:
            mtype_hint = CreativeMediaType.IMAGE

        prompt_text = (
            f"Analyze ad_id={ad.ad_id} (brand={ad.brand}, expected_media_type={mtype_hint.value}).\n"
            f"Metadata ad_copy: {ad.ad_copy or '(none)'}\n"
            f"Metadata cta: {ad.cta or '(none)'}\n"
            f"Missing media files: {[a.relative_path for a in missing_assets]}"
        )

        try:
            if not existing_assets:
                resp = provider.generate_structured(
                    prompt=prompt_text,
                    system_instruction=self.system_prompt,
                    response_schema=CreativeAnalysisResult,
                )
            elif is_video:
                video_asset = next(a for a in existing_assets if a.media_type == "video")
                resp = provider.analyze_video(
                    prompt=prompt_text,
                    video_path=Path(video_asset.resolved_path),  # type: ignore[arg-type]
                    system_instruction=self.system_prompt,
                    response_schema=CreativeAnalysisResult,
                )
            else:
                img_paths = [Path(a.resolved_path) for a in existing_assets]  # type: ignore[arg-type]
                resp = provider.analyze_images(
                    prompt=prompt_text,
                    image_paths=img_paths,
                    system_instruction=self.system_prompt,
                    response_schema=CreativeAnalysisResult,
                )
        except Exception as exc:
            self.tracker.record(
                case_id=case_id,
                provider=provider.provider_name,
                model_id=model_id,
                call_type="creative_analysis",
                media_calls=len(existing_assets),
                cached=False,
                success=False,
                error=str(exc),
            )
            raise

        parsed: CreativeAnalysisResult = resp.parsed
        self.tracker.record(
            case_id=case_id,
            provider=resp.usage.provider,
            model_id=resp.usage.model_id,
            token_unit=resp.usage.token_unit,
            call_type="creative_analysis",
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            total_tokens=resp.usage.total_tokens,
            media_calls=len(existing_assets),
            cached=False,
            latency_ms=resp.latency_ms,
            success=True,
            retry_count=resp.retry_count,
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
