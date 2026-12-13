"""Centralized repository and dataset path configuration.

All paths are resolved relative to the repository root (derived from this
file's location), never the current working directory.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


def resolve_repo_root() -> Path:
    """Return the repository root directory containing `code/` and `dataset/`."""
    return Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class DatasetPaths:
    """Immutable collection of repository and dataset paths."""

    repo_root: Path
    code_dir: Path
    dataset_dir: Path
    marketing_requests_csv: Path
    sample_marketing_requests_csv: Path
    sample_output_csv: Path
    output_template_csv: Path
    campaign_briefs_dir: Path
    media_dir: Path
    ab_tests_db: Path
    ad_limits_db: Path
    ads_db: Path
    case_scopes_db: Path
    delivery_report_db: Path
    outcome_reports_db: Path
    secondary_reports_db: Path
    video_segment_metrics_db: Path

    @classmethod
    def from_repo_root(cls, repo_root: Path | None = None) -> "DatasetPaths":
        root = (repo_root or resolve_repo_root()).resolve()
        ds = root / "dataset"
        return cls(
            repo_root=root,
            code_dir=root / "code",
            dataset_dir=ds,
            marketing_requests_csv=ds / "marketing_requests.csv",
            sample_marketing_requests_csv=ds / "sample_marketing_requests.csv",
            sample_output_csv=ds / "sample_output.csv",
            output_template_csv=ds / "output.csv",
            campaign_briefs_dir=ds / "campaign_briefs",
            media_dir=ds / "media",
            ab_tests_db=ds / "ab_tests.sqlite",
            ad_limits_db=ds / "ad_limits.sqlite",
            ads_db=ds / "ads.sqlite",
            case_scopes_db=ds / "case_scopes.sqlite",
            delivery_report_db=ds / "delivery_report.sqlite",
            outcome_reports_db=ds / "outcome_reports.sqlite",
            secondary_reports_db=ds / "secondary_reports.sqlite",
            video_segment_metrics_db=ds / "video_segment_metrics.sqlite",
        )


DEFAULT_PATHS = DatasetPaths.from_repo_root()
