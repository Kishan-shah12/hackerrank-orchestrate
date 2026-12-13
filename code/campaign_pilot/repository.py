"""Safe, read-only data repository for SQLite databases and CSVs."""

from __future__ import annotations

import csv
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import DEFAULT_PATHS, DatasetPaths
from .models import MarketingRequest


def _parse_optional_float(val: str | None) -> float | None:
    if val is None or val.strip() == "":
        return None
    return float(val)


class EvidenceRepository:
    """Read-only accessor for all CampaignPilot AI dataset files."""

    def __init__(self, paths: DatasetPaths | None = None) -> None:
        self.paths = paths or DEFAULT_PATHS

    @contextmanager
    def _connect_ro(self, db_path: Path) -> Iterator[sqlite3.Connection]:
        if not db_path.exists():
            raise FileNotFoundError(f"SQLite database not found: {db_path}")
        uri = f"file:{db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _load_requests_csv(self, csv_path: Path, source_name: str) -> list[MarketingRequest]:
        out: list[MarketingRequest] = []
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                out.append(
                    MarketingRequest(
                        source_table=source_name,
                        primary_key=row["case_id"],
                        case_id=row["case_id"],
                        campaign_id=row["campaign_id"],
                        question=row["question"],
                        as_of=row["as_of"],
                        decision_deadline=row["decision_deadline"],
                        budget_usd=float(row["budget_usd"]),
                        objective=row["objective"],
                        success_event=row["success_event"],
                        outcome_value_usd=_parse_optional_float(row.get("outcome_value_usd")),
                        incentive_cost_usd=_parse_optional_float(row.get("incentive_cost_usd")),
                        secondary_metric=row["secondary_metric"],
                        secondary_operator=row["secondary_operator"],
                        secondary_limit_pct=float(row["secondary_limit_pct"]),
                    )
                )
        return out

    def get_scored_requests(self) -> list[MarketingRequest]:
        return self._load_requests_csv(self.paths.marketing_requests_csv, "marketing_requests.csv")

    def get_sample_requests(self) -> list[MarketingRequest]:
        return self._load_requests_csv(
            self.paths.sample_marketing_requests_csv, "sample_marketing_requests.csv"
        )

    def get_request(self, case_id: str, include_sample: bool = True) -> MarketingRequest:
        for req in self.get_scored_requests():
            if req.case_id == case_id:
                return req
        if include_sample:
            for req in self.get_sample_requests():
                if req.case_id == case_id:
                    return req
        raise KeyError(f"case_id not found: {case_id}")

    def get_scopes_for_case(self, case_id: str) -> list[sqlite3.Row]:
        with self._connect_ro(self.paths.case_scopes_db) as conn:
            return conn.execute(
                "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
                (case_id,),
            ).fetchall()

    def get_scopes_by_ids(self, scope_ids: list[str]) -> list[sqlite3.Row]:
        if not scope_ids:
            return []
        placeholders = ",".join("?" for _ in scope_ids)
        with self._connect_ro(self.paths.case_scopes_db) as conn:
            return conn.execute(
                f"SELECT * FROM case_scopes WHERE scope_id IN ({placeholders}) ORDER BY scope_id",
                tuple(scope_ids),
            ).fetchall()

    def get_deliveries_for_scopes(
        self, scope_ids: list[str], as_of: str | None = None
    ) -> list[sqlite3.Row]:
        if not scope_ids:
            return []
        placeholders = ",".join("?" for _ in scope_ids)
        with self._connect_ro(self.paths.delivery_report_db) as conn:
            if as_of is not None:
                return conn.execute(
                    f"SELECT * FROM delivery_report WHERE scope_id IN ({placeholders}) AND delivery_date <= ? ORDER BY delivery_date, delivery_id",
                    (*scope_ids, as_of),
                ).fetchall()
            return conn.execute(
                f"SELECT * FROM delivery_report WHERE scope_id IN ({placeholders}) ORDER BY delivery_date, delivery_id",
                tuple(scope_ids),
            ).fetchall()

    def get_deliveries_for_ads(
        self, ad_ids: list[str], as_of: str | None = None
    ) -> list[sqlite3.Row]:
        if not ad_ids:
            return []
        placeholders = ",".join("?" for _ in ad_ids)
        with self._connect_ro(self.paths.delivery_report_db) as conn:
            if as_of is not None:
                return conn.execute(
                    f"SELECT * FROM delivery_report WHERE ad_id IN ({placeholders}) AND delivery_date <= ? ORDER BY delivery_date, delivery_id",
                    (*ad_ids, as_of),
                ).fetchall()
            return conn.execute(
                f"SELECT * FROM delivery_report WHERE ad_id IN ({placeholders}) ORDER BY delivery_date, delivery_id",
                tuple(ad_ids),
            ).fetchall()

    def get_ads_by_ids(self, ad_ids: list[str]) -> list[sqlite3.Row]:
        if not ad_ids:
            return []
        placeholders = ",".join("?" for _ in ad_ids)
        with self._connect_ro(self.paths.ads_db) as conn:
            return conn.execute(
                f"SELECT * FROM ads WHERE ad_id IN ({placeholders}) ORDER BY ad_id",
                tuple(ad_ids),
            ).fetchall()

    def get_peer_ads_for_campaign(self, campaign_id: str) -> list[sqlite3.Row]:
        with self._connect_ro(self.paths.ads_db) as conn:
            return conn.execute(
                "SELECT * FROM ads WHERE campaign_id = ? AND ad_source = 'peer' ORDER BY ad_id",
                (campaign_id,),
            ).fetchall()

    def get_outcome_reports_for_deliveries(
        self, delivery_ids: list[str], as_of: str | None = None
    ) -> list[sqlite3.Row]:
        if not delivery_ids:
            return []
        placeholders = ",".join("?" for _ in delivery_ids)
        with self._connect_ro(self.paths.outcome_reports_db) as conn:
            if as_of is not None:
                return conn.execute(
                    f"SELECT * FROM outcome_reports WHERE delivery_id IN ({placeholders}) AND reported_on <= ? ORDER BY reported_on, report_id",
                    (*delivery_ids, as_of),
                ).fetchall()
            return conn.execute(
                f"SELECT * FROM outcome_reports WHERE delivery_id IN ({placeholders}) ORDER BY reported_on, report_id",
                tuple(delivery_ids),
            ).fetchall()

    def get_secondary_reports_for_deliveries(
        self, delivery_ids: list[str], as_of: str | None = None
    ) -> list[sqlite3.Row]:
        if not delivery_ids:
            return []
        placeholders = ",".join("?" for _ in delivery_ids)
        with self._connect_ro(self.paths.secondary_reports_db) as conn:
            if as_of is not None:
                return conn.execute(
                    f"SELECT * FROM secondary_reports WHERE delivery_id IN ({placeholders}) AND reported_on <= ? ORDER BY reported_on, report_id",
                    (*delivery_ids, as_of),
                ).fetchall()
            return conn.execute(
                f"SELECT * FROM secondary_reports WHERE delivery_id IN ({placeholders}) ORDER BY reported_on, report_id",
                tuple(delivery_ids),
            ).fetchall()

    def get_ad_limits(
        self, scope_ids: list[str], ad_ids: list[str], as_of: str | None = None
    ) -> list[sqlite3.Row]:
        if not scope_ids or not ad_ids:
            return []
        sp = ",".join("?" for _ in scope_ids)
        ap = ",".join("?" for _ in ad_ids)
        with self._connect_ro(self.paths.ad_limits_db) as conn:
            if as_of is not None:
                return conn.execute(
                    f"SELECT * FROM ad_limits WHERE scope_id IN ({sp}) AND ad_id IN ({ap}) AND reported_on <= ? ORDER BY effective_on, reported_on, limit_id",
                    (*scope_ids, *ad_ids, as_of),
                ).fetchall()
            return conn.execute(
                f"SELECT * FROM ad_limits WHERE scope_id IN ({sp}) AND ad_id IN ({ap}) ORDER BY effective_on, reported_on, limit_id",
                (*scope_ids, *ad_ids),
            ).fetchall()

    def get_ab_tests_for_deliveries(
        self, delivery_ids: list[str], as_of: str | None = None
    ) -> list[sqlite3.Row]:
        if not delivery_ids:
            return []
        placeholders = ",".join("?" for _ in delivery_ids)
        with self._connect_ro(self.paths.ab_tests_db) as conn:
            # First find comparison_ids involving any of these deliveries (and reported_on <= as_of)
            if as_of is not None:
                comp_rows = conn.execute(
                    f"SELECT DISTINCT comparison_id FROM ab_tests WHERE delivery_id IN ({placeholders}) AND reported_on <= ?",
                    (*delivery_ids, as_of),
                ).fetchall()
            else:
                comp_rows = conn.execute(
                    f"SELECT DISTINCT comparison_id FROM ab_tests WHERE delivery_id IN ({placeholders})",
                    tuple(delivery_ids),
                ).fetchall()
            comp_ids = [r["comparison_id"] for r in comp_rows]
            if not comp_ids:
                return []
            cp = ",".join("?" for _ in comp_ids)
            if as_of is not None:
                return conn.execute(
                    f"SELECT * FROM ab_tests WHERE comparison_id IN ({cp}) AND reported_on <= ? ORDER BY comparison_id, arm_id, delivery_id",
                    (*comp_ids, as_of),
                ).fetchall()
            return conn.execute(
                f"SELECT * FROM ab_tests WHERE comparison_id IN ({cp}) ORDER BY comparison_id, arm_id, delivery_id",
                tuple(comp_ids),
            ).fetchall()

    def get_video_segments_for_deliveries(
        self, delivery_ids: list[str], as_of: str | None = None
    ) -> list[sqlite3.Row]:
        if not delivery_ids:
            return []
        placeholders = ",".join("?" for _ in delivery_ids)
        with self._connect_ro(self.paths.video_segment_metrics_db) as conn:
            if as_of is not None:
                return conn.execute(
                    f"SELECT * FROM video_segment_metrics WHERE delivery_id IN ({placeholders}) AND reported_on <= ? ORDER BY delivery_id, segment_start_ms, segment_report_id",
                    (*delivery_ids, as_of),
                ).fetchall()
            return conn.execute(
                f"SELECT * FROM video_segment_metrics WHERE delivery_id IN ({placeholders}) ORDER BY delivery_id, segment_start_ms, segment_report_id",
                tuple(delivery_ids),
            ).fetchall()
