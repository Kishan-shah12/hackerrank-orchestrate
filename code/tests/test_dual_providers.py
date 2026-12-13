"""Mocked unit tests for Dual-Provider Architecture (Ollama + Gemini + Hybrid)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from campaign_pilot.ai.cache import PersistentCache
from campaign_pilot.ai.campaign_reasoner import CampaignReasoner
from campaign_pilot.ai.creative_analyzer import CreativeAnalyzer
from campaign_pilot.ai.providers.base import (
    PrivacyBlockedError,
    ProviderMalformedResponseError,
    ProviderModelError,
    ProviderResponse,
    ProviderUnavailableError,
    ProviderUsage,
)
from campaign_pilot.ai.providers.gemini_provider import GeminiProvider
from campaign_pilot.ai.providers.ollama_provider import OllamaProvider, extract_video_frames_ffmpeg
from campaign_pilot.ai.providers.provider_manager import ProviderManager
from campaign_pilot.ai.providers.routing import AIMode, RoutingConfig, TaskType
from campaign_pilot.ai.schemas import CampaignAnalysis, CreativeAnalysisResult
from campaign_pilot.ai.usage_tracker import UsageTracker
from campaign_pilot.evidence_service import get_evidence_bundle


def _fake_campaign_analysis(case_id: str, ref: str) -> CampaignAnalysis:
    return CampaignAnalysis(
        case_id=case_id,
        campaign_understanding="Cost per order.",
        primary_objective_interpretation="Minimize CPA.",
        secondary_constraint_interpretation="Uninstall <= 10%.",
        performance_findings=[],
        ad_assessments=[],
        comparison_assessments=[],
        creative_recommendations=[],
        proposed_tests=[],
        evidence_gaps=[],
        conflicting_evidence=[],
        uncertainty_notes=[],
        strategic_conclusion=f"Grounded in {ref}.",
    )


def _fake_creative(ad_id: str, media_type: str = "image") -> CreativeAnalysisResult:
    return CreativeAnalysisResult(
        ad_id=ad_id,
        media_type=media_type,  # type: ignore[arg-type]
        visual_subject="Cup",
        product_positioning="Center",
        visible_text_and_headline="Order now",
        offer="none",
        cta="Install Now",
        branding="Starbucks",
        composition="Clean",
        audience_relevance="Commuters",
        video_opening="not_applicable",
        product_demonstration="not_applicable",
        cta_timing="not_applicable",
    )


def test_local_mode_routing_and_no_gemini_key_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AI_MODE", "local")
    routing = RoutingConfig.from_env()
    assert routing.mode == AIMode.LOCAL
    for task in TaskType:
        assert routing.resolve_provider_name(task) == "ollama"


def test_gemini_mode_routing() -> None:
    routing = RoutingConfig.from_env(mode_override="gemini", allow_cloud_override=True)
    assert routing.mode == AIMode.GEMINI
    for task in TaskType:
        assert routing.resolve_provider_name(task) == "gemini"


def test_hybrid_mode_routing_and_cloud_privacy_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_MODE", "hybrid")
    monkeypatch.setenv("ALLOW_CLOUD_DATA", "false")
    routing = RoutingConfig.from_env()
    assert routing.resolve_provider_name(TaskType.CREATIVE_IMAGE) == "ollama"
    assert routing.resolve_provider_name(TaskType.CREATIVE_VIDEO) == "ollama"
    with pytest.raises(PrivacyBlockedError, match="ALLOW_CLOUD_DATA"):
        routing.resolve_provider_name(TaskType.CAMPAIGN_REASONING)

    # With ALLOW_CLOUD_DATA=true, Gemini is allowed for reasoning
    routing_allowed = RoutingConfig.from_env(mode_override="hybrid", allow_cloud_override=True)
    assert routing_allowed.resolve_provider_name(TaskType.CAMPAIGN_REASONING) == "gemini"
    assert routing_allowed.resolve_provider_name(TaskType.CREATIVE_IMAGE) == "ollama"


def test_per_task_provider_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_MODE", "hybrid")
    monkeypatch.setenv("ALLOW_CLOUD_DATA", "true")
    monkeypatch.setenv("CAMPAIGN_REASONER_PROVIDER", "ollama")
    monkeypatch.setenv("CREATIVE_ANALYZER_PROVIDER", "gemini")
    routing = RoutingConfig.from_env()
    assert routing.resolve_provider_name(TaskType.CAMPAIGN_REASONING) == "ollama"
    assert routing.resolve_provider_name(TaskType.CREATIVE_IMAGE) == "gemini"
    assert routing.resolve_provider_name(TaskType.CREATIVE_VIDEO) == "gemini"


def test_ollama_provider_unavailable_and_no_silent_fallback() -> None:
    ollama = OllamaProvider(base_url="http://127.0.0.1:19999")
    with pytest.raises(ProviderUnavailableError):
        ollama.list_local_models()

    # ProviderManager must NOT fall back to gemini when ollama is selected and unavailable
    pm = ProviderManager(
        routing=RoutingConfig.from_env(mode_override="local"),
        ollama_provider=ollama,
    )
    selected = pm.get_provider(TaskType.CAMPAIGN_REASONING)
    assert selected.provider_name == "ollama"
    with pytest.raises(ProviderUnavailableError):
        selected.generate_structured(
            prompt="hi", system_instruction="sys", response_schema=CampaignAnalysis
        )


def test_ollama_structured_json_and_eval_tokens() -> None:
    ollama = OllamaProvider()
    fake_analysis = _fake_campaign_analysis("case_01", "delivery_01")
    fake_http_resp = {
        "model": "qwen2.5:3b",
        "message": {"content": fake_analysis.model_dump_json()},
        "prompt_eval_count": 120,
        "eval_count": 45,
    }
    with patch.object(ollama, "list_local_models", return_value=["qwen2.5:3b"]):
        with patch.object(ollama, "_http_json", return_value=fake_http_resp):
            resp = ollama.generate_structured(
                prompt="analyze",
                system_instruction="sys",
                response_schema=CampaignAnalysis,
            )
    assert resp.usage.provider == "ollama"
    assert resp.usage.model_id == "qwen2.5:3b"
    assert resp.usage.input_tokens == 120
    assert resp.usage.output_tokens == 45
    assert resp.usage.total_tokens == 165
    assert resp.usage.token_unit == "ollama_eval_counts"


def test_ollama_incorrect_model_and_malformed_json() -> None:
    ollama = OllamaProvider(text_model="nonexistent:99b")
    with patch.object(ollama, "list_local_models", return_value=["qwen2.5:3b"]):
        with pytest.raises(ProviderUnavailableError, match="not installed locally"):
            ollama.generate_structured(
                prompt="hi", system_instruction="sys", response_schema=CampaignAnalysis
            )

    ollama2 = OllamaProvider(text_model="qwen2.5:3b")
    with patch.object(ollama2, "list_local_models", return_value=["qwen2.5:3b"]):
        with patch.object(ollama2, "_http_json", return_value={"message": {"content": "{bad"}}):
            with pytest.raises(ProviderMalformedResponseError):
                ollama2.generate_structured(
                    prompt="hi", system_instruction="sys", response_schema=CampaignAnalysis
                )


def test_ffmpeg_missing_raises_clear_error(tmp_path: Path) -> None:
    vid = tmp_path / "test.mp4"
    vid.write_bytes(b"fake")
    with patch("shutil.which", return_value=None):
        with pytest.raises(ProviderUnavailableError, match="FFmpeg is not installed"):
            extract_video_frames_ffmpeg(vid)


def test_cache_separation_by_provider(tmp_path: Path) -> None:
    bundle = get_evidence_bundle("case_01")
    cache = PersistentCache(tmp_path)
    tracker = UsageTracker()

    fake_ollama = MagicMock(spec=OllamaProvider)
    fake_ollama.provider_name = "ollama"
    fake_ollama.get_model_for_task.return_value = "qwen2.5:3b"
    fake_ollama.generate_structured.return_value = ProviderResponse(
        parsed=_fake_campaign_analysis("case_01", "delivery_01"),
        raw_text="{}",
        usage=ProviderUsage("ollama", "qwen2.5:3b", 10, 5, 15, "ollama_eval_counts"),
        latency_ms=12.0,
        retry_count=0,
    )

    fake_gemini = MagicMock(spec=GeminiProvider)
    fake_gemini.provider_name = "gemini"
    fake_gemini.get_model_for_task.return_value = "gemini-3.8-flash"
    fake_gemini.generate_structured.return_value = ProviderResponse(
        parsed=_fake_campaign_analysis("case_01", "delivery_01"),
        raw_text="{}",
        usage=ProviderUsage("gemini", "gemini-3.8-flash", 20, 10, 30, "gemini_usage_metadata"),
        latency_ms=25.0,
        retry_count=0,
    )

    pm_local = ProviderManager(
        routing=RoutingConfig.from_env(mode_override="local"),
        ollama_provider=fake_ollama,
    )
    reasoner_local = CampaignReasoner(provider_manager=pm_local, cache=cache, tracker=tracker)
    reasoner_local.analyze(bundle, analyze_media=False, use_cache=True)
    assert fake_ollama.generate_structured.call_count == 1

    # Same bundle, but now Gemini provider -> MUST NOT reuse Ollama's cache entry!
    pm_gemini = ProviderManager(
        routing=RoutingConfig.from_env(mode_override="gemini", allow_cloud_override=True),
        gemini_provider=fake_gemini,
    )
    reasoner_gemini = CampaignReasoner(provider_manager=pm_gemini, cache=cache, tracker=tracker)
    reasoner_gemini.analyze(bundle, analyze_media=False, use_cache=True)
    assert fake_gemini.generate_structured.call_count == 1

    # Second local call -> hits Ollama cache
    reasoner_local.analyze(bundle, analyze_media=False, use_cache=True)
    assert fake_ollama.generate_structured.call_count == 1
    assert tracker.records[-1].cached is True
    assert tracker.records[-1].provider == "ollama"
