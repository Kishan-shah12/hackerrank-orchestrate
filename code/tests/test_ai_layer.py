"""Mocked unit tests for CampaignPilot AI Phase 3 (no live Gemini API calls)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from campaign_pilot.ai.cache import PersistentCache
from campaign_pilot.ai.campaign_reasoner import CampaignReasoner
from campaign_pilot.ai.creative_analyzer import CreativeAnalyzer, get_mime_type
from campaign_pilot.ai.experiment_analyzer import analyze_experiments
from campaign_pilot.ai.providers.base import ProviderModelError
from campaign_pilot.ai.gemini_client import (
    GeminiClient,
    GeminiConfigError,
    GeminiMalformedResponseError,
    GeminiModelError,
    GeminiTransientError,
)
from campaign_pilot.ai.schemas import (
    AdAssessment,
    CampaignAnalysis,
    ComparisonAssessment,
    ConfidenceLevel,
    CreativeAnalysisResult,
    CreativeMediaType,
    EvidenceFinding,
    EvidenceStatus,
    normalize_evidence_refs,
    validate_campaign_analysis_against_bundle,
)
from campaign_pilot.ai.usage_tracker import UsageTracker
from campaign_pilot.evidence_service import get_evidence_bundle


def _make_fake_sdk(response_obj_or_exc):
    sdk = MagicMock()
    del sdk.interactions  # Force models.generate_content path matching google-genai 1.14.0
    if isinstance(response_obj_or_exc, Exception):
        sdk.models.generate_content.side_effect = response_obj_or_exc
    elif isinstance(response_obj_or_exc, list):
        sdk.models.generate_content.side_effect = response_obj_or_exc
    else:
        sdk.models.generate_content.return_value = response_obj_or_exc
    return sdk


def _valid_creative_json(ad_id: str, media_type: str = "image") -> str:
    return json.dumps(
        {
            "ad_id": ad_id,
            "media_type": media_type,
            "visual_subject": "Coffee cup on counter",
            "product_positioning": "Foreground product focus",
            "visible_text_and_headline": "Order ahead",
            "offer": "none",
            "cta": "Install Now",
            "branding": "Starbucks logo",
            "composition": "Centered",
            "audience_relevance": "iPhone commuters",
            "video_opening": "not_applicable",
            "product_demonstration": "not_applicable",
            "cta_timing": "not_applicable",
            "timestamps": [],
            "uncertainty_notes": [],
        }
    )


def _valid_campaign_analysis_dict(case_id: str, valid_ad_id: str, valid_deliv_id: str, valid_ref: str) -> dict:
    return {
        "case_id": case_id,
        "campaign_understanding": "Goal is cost per fulfilled first order.",
        "primary_objective_interpretation": "Minimize cost_per_outcome.",
        "secondary_constraint_interpretation": "Keep seven_day_uninstall_rate <= 10%.",
        "performance_findings": [
            {
                "finding": "Pending secondary report on delivery_04.",
                "evidence_refs": [valid_ref],
                "evidence_status": "pending",
                "confidence": "medium",
                "reasoning": "Secondary report settles after as_of.",
            }
        ],
        "ad_assessments": [
            {
                "ad_id": valid_ad_id,
                "delivery_ids": [valid_deliv_id],
                "eligible": True,
                "summary": "Eligible ad.",
                "primary_metric_assessment": "Confirmed outcomes.",
                "secondary_metric_assessment": "Meets limit.",
                "evidence_refs": [valid_ref],
                "evidence_status": "confirmed",
                "confidence": "high",
            }
        ],
        "comparison_assessments": [],
        "creative_recommendations": [],
        "proposed_tests": [],
        "evidence_gaps": ["delivery_04 secondary report pending"],
        "conflicting_evidence": [],
        "uncertainty_notes": ["Secondary result pending settlement."],
        "strategic_conclusion": "Rely on confirmed deliveries and await pending settlement.",
    }


def test_missing_api_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(GeminiConfigError):
        GeminiClient(api_key="")


def test_schema_validation_rejects_extra_and_invalid_enum() -> None:
    with pytest.raises(ValidationError):
        EvidenceFinding(
            finding="x",
            evidence_refs=["ref1"],
            evidence_status="not_a_status",  # type: ignore[arg-type]
            confidence=ConfidenceLevel.HIGH,
            reasoning="r",
        )
    with pytest.raises(ValidationError):
        EvidenceFinding(
            finding="x",
            evidence_refs=[],  # min_length=1 violated
            evidence_status=EvidenceStatus.CONFIRMED,
            confidence=ConfidenceLevel.HIGH,
            reasoning="r",
        )


def test_malformed_model_output_raises() -> None:
    resp = SimpleNamespace(text="{not valid json", usage_metadata=None)
    client = GeminiClient(api_key="dummy", sdk_client=_make_fake_sdk(resp))
    with pytest.raises(GeminiMalformedResponseError):
        client.generate_structured(
            contents=["hi"],
            system_instruction="sys",
            response_schema=CreativeAnalysisResult,
        )


def test_invalid_model_and_transient_error_handling() -> None:
    client_bad_model = GeminiClient(
        api_key="dummy",
        model="bad-model",
        sdk_client=_make_fake_sdk(RuntimeError("404 model not found")),
    )
    with pytest.raises(GeminiModelError):
        client_bad_model.generate_structured(
            contents=["hi"], system_instruction="sys", response_schema=CreativeAnalysisResult
        )

    client_rate = GeminiClient(
        api_key="dummy",
        max_retries=1,
        backoff_base_seconds=0.0,
        sdk_client=_make_fake_sdk(RuntimeError("429 rate limit exceeded")),
    )
    with pytest.raises(GeminiTransientError):
        client_rate.generate_structured(
            contents=["hi"], system_instruction="sys", response_schema=CreativeAnalysisResult
        )


def test_hallucinated_source_ids_rejected() -> None:
    bundle = get_evidence_bundle("case_01")
    bad = CampaignAnalysis.model_validate(
        _valid_campaign_analysis_dict("case_01", "ad_12", "delivery_02", "FAKE_REPORT_999")
    )
    with pytest.raises(ValueError, match="Hallucinated evidence_refs"):
        validate_campaign_analysis_against_bundle(bad, bundle)

    bad_ad = CampaignAnalysis.model_validate(
        _valid_campaign_analysis_dict("case_01", "FAKE_AD_999", "delivery_02", "delivery_02")
    )
    with pytest.raises(ValueError, match="Unknown ad_id"):
        validate_campaign_analysis_against_bundle(bad_ad, bundle)


def test_evidence_refs_normalization_and_single_retry(tmp_path: Path) -> None:
    bundle = get_evidence_bundle("case_01")
    valid = {"ad_12", "delivery_02", "secondary-report_04"}
    # Valid comma-joined + whitespace + duplicate -> splits, trims, deduplicates preserving order
    assert normalize_evidence_refs([" ad_12 , delivery_02, ad_12 ", "secondary-report_04"], valid) == [
        "ad_12",
        "delivery_02",
        "secondary-report_04",
    ]
    # Invalid token inside comma-joined string -> NOT split/repaired, rejected by validator
    assert normalize_evidence_refs(["ad_12, FAKE_999"], valid) == ["ad_12, FAKE_999"]

    joined = CampaignAnalysis.model_validate(
        _valid_campaign_analysis_dict("case_01", "ad_12", "delivery_02", "ad_12, delivery_02")
    )
    validated = validate_campaign_analysis_against_bundle(joined, bundle)
    assert validated.performance_findings[0].evidence_refs == ["ad_12", "delivery_02"]

    # Single retry on malformed/invalid evidence_refs succeeds on 2nd attempt
    bad_json = json.dumps(_valid_campaign_analysis_dict("case_01", "ad_12", "delivery_02", "FAKE_ID"))
    good_json = json.dumps(_valid_campaign_analysis_dict("case_01", "ad_12", "delivery_02", "delivery_02"))
    resp1 = SimpleNamespace(text=bad_json, usage_metadata=None)
    resp2 = SimpleNamespace(text=good_json, usage_metadata=None)
    sdk = _make_fake_sdk([resp1, resp2])
    client = GeminiClient(api_key="dummy", sdk_client=sdk)
    tracker = UsageTracker()
    reasoner = CampaignReasoner(
        client=client, cache=PersistentCache(tmp_path), tracker=tracker, creative_analyzer=None
    )
    res, _, _ = reasoner.analyze(bundle, analyze_media=False, use_cache=False)
    assert res.case_id == "case_01"
    assert sdk.models.generate_content.call_count == 2


def test_creative_cache_hit_and_invalidation(tmp_path: Path) -> None:
    bundle = get_evidence_bundle("case_01")
    ad = bundle.ads_by_id["ad_13"]  # video ad

    resp = SimpleNamespace(
        text=_valid_creative_json("ad_13", "video"),
        usage_metadata=SimpleNamespace(prompt_token_count=100, candidates_token_count=50, total_token_count=150),
    )
    sdk = _make_fake_sdk(resp)
    sdk.files.upload.return_value = SimpleNamespace(name="files/abc123", uri="uri://abc", state="ACTIVE")
    sdk.files.get.return_value = SimpleNamespace(name="files/abc123", uri="uri://abc", state="ACTIVE")

    cache = PersistentCache(tmp_path)
    tracker = UsageTracker()
    client = GeminiClient(api_key="dummy", model="gemini-3.8-flash", sdk_client=sdk)
    analyzer = CreativeAnalyzer(client=client, cache=cache, tracker=tracker, prompt_version="v1")

    res1 = analyzer.analyze_ad(ad, case_id="case_01", use_cache=True)
    assert res1.ad_id == "ad_13"
    assert sdk.models.generate_content.call_count == 1
    assert tracker.records[-1].cached is False
    assert tracker.records[-1].input_tokens == 100

    # Second call: cache hit -> 0 new generate_content calls
    res2 = analyzer.analyze_ad(ad, case_id="case_01", use_cache=True)
    assert res2.ad_id == "ad_13"
    assert sdk.models.generate_content.call_count == 1
    assert tracker.records[-1].cached is True

    # Prompt version change -> cache invalidated -> 2nd generate_content call (and video file reused!)
    analyzer_v2 = CreativeAnalyzer(client=client, cache=cache, tracker=tracker, prompt_version="v2")
    res3 = analyzer_v2.analyze_ad(ad, case_id="case_01", use_cache=True)
    assert res3.ad_id == "ad_13"
    assert sdk.models.generate_content.call_count == 2
    assert sdk.files.upload.call_count == 1  # Video upload reused via files.get!


def test_errors_are_not_cached(tmp_path: Path) -> None:
    bundle = get_evidence_bundle("case_01")
    ad = bundle.ads_by_id["ad_12"]
    sdk = _make_fake_sdk(RuntimeError("404 model not found"))
    cache = PersistentCache(tmp_path)
    tracker = UsageTracker()
    client = GeminiClient(api_key="dummy", sdk_client=sdk)
    analyzer = CreativeAnalyzer(client=client, cache=cache, tracker=tracker)

    with pytest.raises((GeminiModelError, ProviderModelError)):
        analyzer.analyze_ad(ad, case_id="case_01", use_cache=True)

    # Cache directory for creative_analysis must have 0 json entries
    ca_dir = tmp_path / "creative_analysis"
    assert not ca_dir.exists() or len(list(ca_dir.glob("*.json"))) == 0


def test_mime_types_and_missing_assets(tmp_path: Path) -> None:
    assert get_mime_type(".jpg") == "image/jpeg"
    assert get_mime_type(".png") == "image/png"
    assert get_mime_type(".mp4") == "video/mp4"

    bundle = get_evidence_bundle("case_01")
    ad_text = bundle.ads_by_id["ad_12"]  # text-only ad (no media)
    resp = SimpleNamespace(text=_valid_creative_json("ad_12", "text_only"), usage_metadata=None)
    sdk = _make_fake_sdk(resp)
    client = GeminiClient(api_key="dummy", sdk_client=sdk)
    tracker = UsageTracker()
    analyzer = CreativeAnalyzer(client=client, cache=PersistentCache(tmp_path), tracker=tracker)
    res = analyzer.analyze_ad(ad_text, case_id="case_01")
    assert res.media_type == CreativeMediaType.TEXT_ONLY
    assert tracker.records[-1].token_status == "unavailable"


def test_experiment_analyzer_and_causal_safeguards() -> None:
    bundle = get_evidence_bundle("case_01")
    exps = analyze_experiments(bundle)
    assert len(exps) == 1
    ab01 = exps[0]
    assert ab01.comparison_id == "ab-test_01"
    assert ab01.isolates_single_variable is True
    assert ab01.causal_attribution_supported is True
    assert len(ab01.arms) == 2


def test_campaign_reasoner_pending_evidence_and_no_hallucination(tmp_path: Path) -> None:
    bundle = get_evidence_bundle("case_01")
    valid_json = json.dumps(
        _valid_campaign_analysis_dict("case_01", "ad_12", "delivery_02", "secondary-report_04")
    )
    resp = SimpleNamespace(
        text=valid_json,
        usage_metadata=SimpleNamespace(prompt_token_count=500, candidates_token_count=200, total_token_count=700),
    )
    sdk = _make_fake_sdk(resp)
    client = GeminiClient(api_key="dummy", sdk_client=sdk)
    tracker = UsageTracker()
    reasoner = CampaignReasoner(
        client=client, cache=PersistentCache(tmp_path), tracker=tracker, creative_analyzer=None
    )
    analysis, _, _ = reasoner.analyze(bundle, analyze_media=False, use_cache=True)
    assert analysis.case_id == "case_01"
    assert analysis.performance_findings[0].evidence_status == EvidenceStatus.PENDING
    assert tracker.records[-1].total_tokens == 700
