"""Parser for the 30 Markdown campaign briefs in dataset/campaign_briefs/."""

from __future__ import annotations

import re
from pathlib import Path

from .config import DEFAULT_PATHS, DatasetPaths
from .models import CampaignBrief


def _extract_title(lines: list[str]) -> str | None:
    for ln in lines:
        if ln.startswith("# "):
            return ln[2:].strip()
    return None


def _extract_bullet(lines: list[str], label: str) -> str | None:
    pattern = re.compile(rf"^-\s+\*\*{re.escape(label)}\*\*\s+(.+)$")
    for ln in lines:
        m = pattern.match(ln)
        if m:
            return m.group(1).strip().strip("`")
    return None


def _extract_section(lines: list[str], heading: str) -> str | None:
    in_sec = False
    collected: list[str] = []
    for ln in lines:
        if ln.startswith("## "):
            if in_sec:
                break
            if ln[3:].strip().lower() == heading.lower():
                in_sec = True
                continue
        elif in_sec and ln:
            collected.append(ln)
    return "\n".join(collected) if collected else None


def parse_brief_file(path: Path) -> CampaignBrief:
    """Parse one Markdown campaign brief without inventing missing values."""
    raw_text = path.read_text(encoding="utf-8")
    lines = [ln.strip() for ln in raw_text.splitlines()]
    campaign_id = _extract_bullet(lines, "Campaign ID")
    if not campaign_id:
        raise ValueError(f"Campaign brief missing Campaign ID: {path}")

    return CampaignBrief(
        source_table=f"campaign_briefs/{path.name}",
        primary_key=campaign_id,
        filename=path.name,
        campaign_id=campaign_id,
        title=_extract_title(lines),
        about=_extract_section(lines, "What the campaign is about"),
        primary_metric=_extract_bullet(lines, "Primary metric"),
        qualifying_outcome=_extract_bullet(lines, "Qualifying outcome"),
        total_budget=_extract_bullet(lines, "Total budget"),
        testing_allowance=_extract_bullet(lines, "Testing allowance"),
        decision_deadline=_extract_bullet(lines, "Decision deadline"),
        raw_text=raw_text,
    )


class BriefIndex:
    """In-memory index of all campaign briefs keyed by campaign_id."""

    def __init__(self, briefs_by_id: dict[str, CampaignBrief]) -> None:
        self._briefs = briefs_by_id

    @classmethod
    def load(cls, paths: DatasetPaths | None = None) -> "BriefIndex":
        p = paths or DEFAULT_PATHS
        briefs: dict[str, CampaignBrief] = {}
        for md_path in sorted(p.campaign_briefs_dir.glob("*.md")):
            brief = parse_brief_file(md_path)
            if brief.campaign_id in briefs:
                raise ValueError(
                    f"Duplicate campaign_id {brief.campaign_id} in {md_path.name} and {briefs[brief.campaign_id].filename}"
                )
            briefs[brief.campaign_id] = brief
        return cls(briefs)

    def get(self, campaign_id: str) -> CampaignBrief:
        if campaign_id not in self._briefs:
            raise KeyError(f"No campaign brief found for campaign_id={campaign_id}")
        return self._briefs[campaign_id]

    def all_briefs(self) -> list[CampaignBrief]:
        return list(self._briefs.values())
