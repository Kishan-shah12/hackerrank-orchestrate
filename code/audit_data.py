#!/usr/bin/env python3
"""
Read-only, reproducible dataset audit script for CampaignPilot AI
(HackerRank Orchestrate December 2026).

Uses only Python's standard library. Opens all SQLite databases in read-only mode.
Does not modify, delete, or rename any repository or dataset files.
"""

from __future__ import annotations

import csv
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def get_repo_root() -> Path:
    """Resolve repository root relative to code/audit_data.py."""
    return Path(__file__).resolve().parent.parent


def audit_repository(repo_root: Path) -> dict[str, Any]:
    """PART A: Inventory repository files, starter code, CSVs, SQLite DBs, briefs, and media."""
    all_files: list[str] = []
    all_dirs: list[str] = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        rel_root = Path(root).relative_to(repo_root)
        for d in dirs:
            all_dirs.append(str(rel_root / d) if str(rel_root) != "." else d)
        for f in sorted(files):
            if f.startswith("."):
                continue
            rel_file = str(rel_root / f) if str(rel_root) != "." else f
            all_files.append(rel_file)

    dataset_dir = repo_root / "dataset"
    csv_files = sorted(str(p.relative_to(repo_root)) for p in dataset_dir.glob("*.csv"))
    sqlite_files = sorted(str(p.relative_to(repo_root)) for p in dataset_dir.glob("*.sqlite"))
    brief_files = sorted(
        str(p.relative_to(repo_root)) for p in (dataset_dir / "campaign_briefs").glob("*") if p.is_file()
    )
    media_dirs = sorted(
        str(p.relative_to(repo_root)) for p in (dataset_dir / "media").iterdir() if p.is_dir()
    )

    starter_files = []
    code_dir = repo_root / "code"
    if code_dir.exists():
        for p in sorted(code_dir.rglob("*")):
            if p.is_file() and not p.name.startswith(".") and p.name != "audit_data.py":
                starter_files.append({
                    "path": str(p.relative_to(repo_root)),
                    "size_bytes": p.stat().st_size,
                })

    return {
        "total_dirs": len(all_dirs),
        "total_files": len(all_files),
        "top_level_entries": sorted(
            p.name + ("/" if p.is_dir() else "")
            for p in repo_root.iterdir()
            if not p.name.startswith(".")
        ),
        "starter_code": starter_files,
        "csv_files": csv_files,
        "sqlite_files": sqlite_files,
        "brief_files": brief_files,
        "media_dirs": media_dirs,
    }


def _infer_value_type(val: str) -> str:
    if val == "" or val is None:
        return "empty"
    v = val.strip()
    if v.lower() in ("true", "false"):
        return "bool_str"
    if re.fullmatch(r"-?\d+", v):
        return "int_str"
    if re.fullmatch(r"-?\d+\.\d+", v):
        return "float_str"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return "date_str"
    if (v.startswith("[") and v.endswith("]")) or (v.startswith("{") and v.endswith("}")):
        try:
            json.loads(v)
            return "json_str"
        except json.JSONDecodeError:
            pass
    return "str"


def audit_csvs(repo_root: Path) -> dict[str, Any]:
    """PART B: Audit all CSV files in dataset/."""
    dataset_dir = repo_root / "dataset"
    csv_paths = sorted(dataset_dir.glob("*.csv"))
    results: dict[str, Any] = {}

    loaded_rows: dict[str, list[dict[str, str]]] = {}

    for path in csv_paths:
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            columns = list(reader.fieldnames or [])
            rows = list(reader)
        loaded_rows[path.name] = rows

        missing_counts: dict[str, int] = {col: 0 for col in columns}
        type_counts: dict[str, Counter[str]] = {col: Counter() for col in columns}
        samples: dict[str, list[str]] = {col: [] for col in columns}

        for row in rows:
            for col in columns:
                val = row.get(col, "")
                if val is None or val.strip() == "":
                    missing_counts[col] += 1
                else:
                    t = _infer_value_type(val)
                    type_counts[col][t] += 1
                    if len(samples[col]) < 2:
                        preview = val if len(val) <= 90 else val[:87] + "..."
                        if preview not in samples[col]:
                            samples[col].append(preview)

        dup_case_ids: dict[str, int] = {}
        if "case_id" in columns:
            c = Counter(r["case_id"] for r in rows)
            dup_case_ids = {k: v for k, v in c.items() if v > 1}

        results[path.name] = {
            "row_count": len(rows),
            "columns": columns,
            "missing_counts": missing_counts,
            "duplicate_case_ids": dup_case_ids,
            "inferred_types": {col: dict(type_counts[col]) for col in columns},
            "sample_values": samples,
        }

    # Specific statistics for marketing_requests.csv
    mr_rows = loaded_rows.get("marketing_requests.csv", [])
    case_ids = [r["case_id"] for r in mr_rows]
    campaign_ids = [r["campaign_id"] for r in mr_rows]
    as_of_dates = sorted(r["as_of"] for r in mr_rows if r.get("as_of", "").strip())
    deadlines = sorted(r["decision_deadline"] for r in mr_rows if r.get("decision_deadline", "").strip())

    mr_stats = {
        "total_requests": len(mr_rows),
        "unique_case_ids": len(set(case_ids)),
        "unique_campaign_ids": len(set(campaign_ids)),
        "requests_per_campaign": dict(sorted(Counter(campaign_ids).items())),
        "objective_distribution": dict(Counter(r["objective"] for r in mr_rows).most_common()),
        "secondary_metric_distribution": dict(Counter(r["secondary_metric"] for r in mr_rows).most_common()),
        "secondary_operator_distribution": dict(Counter(r["secondary_operator"] for r in mr_rows).most_common()),
        "as_of_min": as_of_dates[0] if as_of_dates else None,
        "as_of_max": as_of_dates[-1] if as_of_dates else None,
        "decision_deadline_min": deadlines[0] if deadlines else None,
        "decision_deadline_max": deadlines[-1] if deadlines else None,
        "missing_by_field": results.get("marketing_requests.csv", {}).get("missing_counts", {}),
    }

    # Compare sample_marketing_requests.csv and sample_output.csv
    smr_rows = loaded_rows.get("sample_marketing_requests.csv", [])
    so_rows = loaded_rows.get("sample_output.csv", [])
    smr_ids = [r["case_id"] for r in smr_rows]
    so_ids = [r["case_id"] for r in so_rows]
    mr_id_set = set(case_ids)

    json_cols = [
        "allocations_json",
        "decision_metrics_json",
        "creative_recommendations_json",
        "comparisons_json",
        "evidence_refs_json",
    ]
    json_parse_errors: list[dict[str, str]] = []
    for r in so_rows:
        for jc in json_cols:
            raw = r.get(jc, "")
            try:
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    json_parse_errors.append({"case_id": r["case_id"], "col": jc, "err": "not a JSON list"})
            except Exception as exc:
                json_parse_errors.append({"case_id": r["case_id"], "col": jc, "err": str(exc)})

    sample_comparison = {
        "sample_requests_count": len(smr_rows),
        "sample_output_count": len(so_rows),
        "sample_requests_unique_ids": len(set(smr_ids)),
        "sample_output_unique_ids": len(set(so_ids)),
        "in_requests_not_output": sorted(set(smr_ids) - set(so_ids)),
        "in_output_not_requests": sorted(set(so_ids) - set(smr_ids)),
        "exact_order_match": smr_ids == so_ids,
        "overlap_with_scored_marketing_requests": sorted(set(smr_ids) & mr_id_set),
        "sample_output_json_errors": json_parse_errors,
    }

    return {
        "files": results,
        "marketing_requests_stats": mr_stats,
        "sample_comparison": sample_comparison,
    }


def _open_sqlite_ro(path: Path) -> sqlite3.Connection:
    uri = f"file:{path.as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def audit_sqlite(repo_root: Path) -> dict[str, Any]:
    """PART C: Read-only audit of every .sqlite file in dataset/."""
    dataset_dir = repo_root / "dataset"
    db_paths = sorted(dataset_dir.glob("*.sqlite"))
    dbs_report: dict[str, Any] = {}

    for db_path in db_paths:
        conn = _open_sqlite_ro(db_path)
        conn.row_factory = sqlite3.Row
        try:
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
            tables_info: dict[str, Any] = {}
            for tbl in tables:
                pragma_cols = [dict(r) for r in conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()]
                pragma_fks = [dict(r) for r in conn.execute(f'PRAGMA foreign_key_list("{tbl}")').fetchall()]
                row_count = conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
                sample_rows = [
                    dict(r) for r in conn.execute(f'SELECT * FROM "{tbl}" LIMIT 3').fetchall()
                ]
                null_counts = {}
                for col_info in pragma_cols:
                    cname = col_info["name"]
                    nc = conn.execute(
                        f'SELECT COUNT(*) FROM "{tbl}" WHERE "{cname}" IS NULL OR TRIM(CAST("{cname}" AS TEXT)) = ""'
                    ).fetchone()[0]
                    null_counts[cname] = nc

                pks = [c["name"] for c in pragma_cols if c["pk"] > 0]
                candidate_keys = [
                    c["name"]
                    for c in pragma_cols
                    if c["name"].endswith("_id") or c["name"].endswith("_ids") or c["name"] == "id"
                ]

                # Distinct summaries for key status/window/date/definition columns
                col_names = [c["name"] for c in pragma_cols]
                special_summaries: dict[str, Any] = {}
                for cname in col_names:
                    cl = cname.lower()
                    if any(k in cl for k in ("status", "window", "source", "type", "definition", "operator", "platform", "placement", "country", "eligible", "metric")):
                        dist = conn.execute(
                            f'SELECT "{cname}", COUNT(*) as cnt FROM "{tbl}" GROUP BY "{cname}" ORDER BY cnt DESC LIMIT 12'
                        ).fetchall()
                        special_summaries[cname] = [(r[0], r[1]) for r in dist]
                    elif any(k in cl for k in ("date", "reported_on", "settles_on", "effective_on", "start_ms", "end_ms")):
                        mm = conn.execute(
                            f'SELECT MIN("{cname}"), MAX("{cname}"), COUNT(DISTINCT "{cname}") FROM "{tbl}"'
                        ).fetchone()
                        special_summaries[cname] = {"min": mm[0], "max": mm[1], "distinct": mm[2]}
                    elif cl in ("event", "stage", "assignment_method", "reason", "brand"):
                        dist = conn.execute(
                            f'SELECT "{cname}", COUNT(*) as cnt FROM "{tbl}" GROUP BY "{cname}" ORDER BY cnt DESC LIMIT 12'
                        ).fetchall()
                        special_summaries[cname] = [(r[0], r[1]) for r in dist]

                tables_info[tbl] = {
                    "row_count": row_count,
                    "schema": pragma_cols,
                    "primary_keys": pks,
                    "declared_foreign_keys": pragma_fks,
                    "candidate_relationship_columns": candidate_keys,
                    "null_or_empty_counts": null_counts,
                    "sample_rows": sample_rows,
                    "special_summaries": special_summaries,
                }

            dbs_report[db_path.name] = {
                "tables": tables,
                "table_details": tables_info,
            }
        finally:
            conn.close()

    return dbs_report


def audit_campaign_briefs(repo_root: Path) -> dict[str, Any]:
    """PART D: Parse and audit all campaign briefs in dataset/campaign_briefs/."""
    briefs_dir = repo_root / "dataset" / "campaign_briefs"
    brief_paths = sorted(briefs_dir.glob("*"))
    briefs: list[dict[str, Any]] = []
    missing_fields_issues: list[dict[str, Any]] = []

    for p in brief_paths:
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        lines = [ln.strip() for ln in text.splitlines()]

        title = None
        for ln in lines:
            if ln.startswith("# "):
                title = ln[2:].strip()
                break

        def extract_bullet(label: str) -> str | None:
            pattern = re.compile(rf"^-\s+\*\*{re.escape(label)}\*\*\s+(.+)$")
            for ln in lines:
                m = pattern.match(ln)
                if m:
                    return m.group(1).strip().strip("`")
            return None

        def extract_section(heading: str) -> str | None:
            in_sec = False
            collected = []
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

        campaign_id = extract_bullet("Campaign ID")
        about = extract_section("What the campaign is about")
        primary_metric = extract_bullet("Primary metric")
        qualifying_outcome = extract_bullet("Qualifying outcome")
        total_budget = extract_bullet("Total budget")
        testing_allowance = extract_bullet("Testing allowance")
        decision_deadline = extract_bullet("Decision deadline")

        # Check for any unexpected headings or bullets
        headings = [ln[3:].strip() for ln in lines if ln.startswith("## ")]
        bullets = []
        for ln in lines:
            m = re.match(r"^-\s+\*\*([^*]+)\*\*", ln)
            if m:
                bullets.append(m.group(1).strip())

        rec = {
            "filename": p.name,
            "campaign_id": campaign_id,
            "title": title,
            "about": about,
            "primary_metric": primary_metric,
            "qualifying_outcome": qualifying_outcome,
            "total_budget": total_budget,
            "testing_allowance": testing_allowance,
            "decision_deadline": decision_deadline,
            "headings": headings,
            "bullet_labels": bullets,
        }
        briefs.append(rec)

        missing = [
            k
            for k in (
                "campaign_id",
                "title",
                "about",
                "primary_metric",
                "qualifying_outcome",
                "total_budget",
                "testing_allowance",
                "decision_deadline",
            )
            if not rec[k]
        ]
        if missing:
            missing_fields_issues.append({"filename": p.name, "missing": missing})

    # Compare campaign_ids against marketing_requests.csv and sample_marketing_requests.csv
    brief_cids = {b["campaign_id"] for b in briefs if b["campaign_id"]}
    mr_cids: set[str] = set()
    smr_cids: set[str] = set()
    with (repo_root / "dataset" / "marketing_requests.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            mr_cids.add(r["campaign_id"])
    with (repo_root / "dataset" / "sample_marketing_requests.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            smr_cids.add(r["campaign_id"])

    return {
        "brief_count": len(briefs),
        "briefs": briefs,
        "missing_fields_issues": missing_fields_issues,
        "brief_campaign_ids_count": len(brief_cids),
        "in_marketing_requests_not_briefs": sorted(mr_cids - brief_cids),
        "in_briefs_not_marketing_requests": sorted(brief_cids - mr_cids),
        "in_sample_requests_not_briefs": sorted(smr_cids - brief_cids),
    }


def audit_media(repo_root: Path) -> dict[str, Any]:
    """PART E: Audit dataset/media/ and ads.sqlite media references."""
    dataset_dir = repo_root / "dataset"
    media_dir = dataset_dir / "media"

    ext_counts: Counter[str] = Counter()
    ext_sizes: defaultdict[str, list[int]] = defaultdict(list)
    disk_files_rel_to_dataset: set[str] = set()
    video_files: list[dict[str, Any]] = []

    image_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
    video_exts = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}

    for p in sorted(media_dir.rglob("*")):
        if p.is_file() and not p.name.startswith("."):
            ext = p.suffix.lower() or "(no_ext)"
            size = p.stat().st_size
            ext_counts[ext] += 1
            ext_sizes[ext].append(size)
            rel = str(p.relative_to(dataset_dir)).replace("\\", "/")
            disk_files_rel_to_dataset.add(rel)
            if ext in video_exts:
                video_files.append({"path": rel, "ext": ext, "size_bytes": size})

    total_images = sum(cnt for ext, cnt in ext_counts.items() if ext in image_exts)
    total_videos = sum(cnt for ext, cnt in ext_counts.items() if ext in video_exts)
    total_other = sum(cnt for ext, cnt in ext_counts.items() if ext not in image_exts and ext not in video_exts)

    # Inspect ads.sqlite media path columns
    ads_conn = _open_sqlite_ro(dataset_dir / "ads.sqlite")
    ads_conn.row_factory = sqlite3.Row
    try:
        cols = [r["name"] for r in ads_conn.execute('PRAGMA table_info("ads")').fetchall()]
        media_cols = [c for c in cols if "media" in c.lower() or "path" in c.lower() or "file" in c.lower() or "video" in c.lower() or "image" in c.lower()]
        ads_rows = [dict(r) for r in ads_conn.execute('SELECT * FROM "ads"').fetchall()]
    finally:
        ads_conn.close()

    referenced_paths: set[str] = set()
    broken_refs: list[dict[str, str]] = []
    multiline_media_rows: list[dict[str, Any]] = []
    non_empty_by_col: Counter[str] = Counter()

    for row in ads_rows:
        ad_id = row.get("ad_id", "")
        for mc in media_cols:
            val = row.get(mc)
            if val is None or str(val).strip() == "":
                continue
            val_str = str(val).strip()
            non_empty_by_col[mc] += 1
            parts = [p.strip() for p in val_str.splitlines() if p.strip()]
            if len(parts) > 1:
                multiline_media_rows.append({"ad_id": str(ad_id), "line_count": len(parts)})
            for part in parts:
                cand_dataset = dataset_dir / part
                cand_repo = repo_root / part
                if cand_dataset.exists() and cand_dataset.is_file():
                    referenced_paths.add(str(cand_dataset.relative_to(dataset_dir)).replace("\\", "/"))
                elif cand_repo.exists() and cand_repo.is_file():
                    if part.startswith("dataset/"):
                        referenced_paths.add(part[len("dataset/"):])
                    else:
                        referenced_paths.add(part)
                else:
                    broken_refs.append({"ad_id": str(ad_id), "column": mc, "path": part})

    unreferenced_on_disk = sorted(disk_files_rel_to_dataset - referenced_paths)

    video_size_stats = {}
    if video_files:
        sizes = [v["size_bytes"] for v in video_files]
        video_size_stats = {
            "count": len(video_files),
            "formats": dict(Counter(v["ext"] for v in video_files)),
            "total_bytes": sum(sizes),
            "min_bytes": min(sizes),
            "max_bytes": max(sizes),
            "avg_bytes": round(sum(sizes) / len(sizes), 1),
        }

    return {
        "total_media_files": len(disk_files_rel_to_dataset),
        "total_images": total_images,
        "total_videos": total_videos,
        "total_other": total_other,
        "counts_by_extension": dict(sorted(ext_counts.items())),
        "total_bytes_by_extension": {k: sum(v) for k, v in sorted(ext_sizes.items())},
        "ads_media_columns": media_cols,
        "non_empty_references_by_column": dict(non_empty_by_col),
        "multiline_media_rows": multiline_media_rows,
        "unique_referenced_files_existing": len(referenced_paths),
        "broken_references": broken_refs,
        "unreferenced_media_files_count": len(unreferenced_on_disk),
        "unreferenced_media_files_sample": unreferenced_on_disk[:20],
        "video_stats": video_size_stats,
    }


def _cardinality(pairs: list[tuple[str, str]]) -> str:
    """Determine 1:1, 1:N, N:1, or N:M among non-empty pairs."""
    if not pairs:
        return "no_matches"
    left_to_right: defaultdict[str, set[str]] = defaultdict(set)
    right_to_left: defaultdict[str, set[str]] = defaultdict(set)
    for l, r in pairs:
        left_to_right[l].add(r)
        right_to_left[r].add(l)
    max_r_per_l = max(len(v) for v in left_to_right.values())
    max_l_per_r = max(len(v) for v in right_to_left.values())
    if max_r_per_l == 1 and max_l_per_r == 1:
        return "1:1"
    if max_r_per_l > 1 and max_l_per_r == 1:
        return "1:N"
    if max_r_per_l == 1 and max_l_per_r > 1:
        return "N:1"
    return "N:M"


def audit_relationships(repo_root: Path) -> dict[str, Any]:
    """PART F: Verify actual join columns, coverage, orphans, and cardinalities across all sources."""
    dataset_dir = repo_root / "dataset"

    with (dataset_dir / "marketing_requests.csv").open("r", encoding="utf-8", newline="") as fh:
        mr_rows = list(csv.DictReader(fh))
    with (dataset_dir / "sample_marketing_requests.csv").open("r", encoding="utf-8", newline="") as fh:
        smr_rows = list(csv.DictReader(fh))

    all_req_case_ids = {r["case_id"] for r in mr_rows} | {r["case_id"] for r in smr_rows}
    scored_req_case_ids = {r["case_id"] for r in mr_rows}

    def fetch_all(db_name: str, table_name: str) -> list[dict[str, Any]]:
        conn = _open_sqlite_ro(dataset_dir / db_name)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(f'SELECT * FROM "{table_name}"').fetchall()]
        finally:
            conn.close()

    case_scopes = fetch_all("case_scopes.sqlite", "case_scopes")
    deliveries = fetch_all("delivery_report.sqlite", "delivery_report")
    ads = fetch_all("ads.sqlite", "ads")
    outcomes = fetch_all("outcome_reports.sqlite", "outcome_reports")
    secondaries = fetch_all("secondary_reports.sqlite", "secondary_reports")
    ab_tests = fetch_all("ab_tests.sqlite", "ab_tests")
    video_segs = fetch_all("video_segment_metrics.sqlite", "video_segment_metrics")
    ad_limits = fetch_all("ad_limits.sqlite", "ad_limits")

    # 1. marketing_requests -> case_scopes (case_id)
    scope_by_case = defaultdict(list)
    for s in case_scopes:
        scope_by_case[s["case_id"]].append(s["scope_id"])
    mr_scope_pairs = [(cid, sid) for cid in scored_req_case_ids for sid in scope_by_case.get(cid, [])]
    mr_without_scope = sorted(cid for cid in scored_req_case_ids if cid not in scope_by_case)
    scope_cases_not_in_all_reqs = sorted(set(scope_by_case.keys()) - all_req_case_ids)

    # 2. scope -> delivery_report (scope_id)
    scope_ids = {s["scope_id"] for s in case_scopes}
    deliv_by_scope = defaultdict(list)
    for d in deliveries:
        deliv_by_scope[d["scope_id"]].append(d["delivery_id"])
    scope_deliv_pairs = [(sid, did) for sid in scope_ids for did in deliv_by_scope.get(sid, [])]
    scopes_without_deliv = sorted(sid for sid in scope_ids if sid not in deliv_by_scope)
    delivs_without_scope = sorted(d["delivery_id"] for d in deliveries if d["scope_id"] not in scope_ids)

    # 3. delivery_report -> ads (ad_id)
    ad_ids = {a["ad_id"] for a in ads}
    deliv_ad_pairs = [(d["delivery_id"], d["ad_id"]) for d in deliveries if d["ad_id"] in ad_ids]
    delivs_without_ad = sorted(d["delivery_id"] for d in deliveries if d["ad_id"] not in ad_ids)
    ads_without_deliv = sorted(aid for aid in ad_ids if aid not in {d["ad_id"] for d in deliveries})

    # 4. delivery_report -> outcome_reports (delivery_id)
    deliv_ids = {d["delivery_id"] for d in deliveries}
    out_by_deliv = defaultdict(list)
    for o in outcomes:
        out_by_deliv[o["delivery_id"]].append(o["report_id"])
    deliv_out_pairs = [(did, oid) for did in deliv_ids for oid in out_by_deliv.get(did, [])]
    delivs_without_outcome = sorted(did for did in deliv_ids if did not in out_by_deliv)
    outcomes_without_deliv = sorted(o["report_id"] for o in outcomes if o["delivery_id"] not in deliv_ids)

    # 5. delivery_report -> secondary_reports (delivery_id)
    sec_by_deliv = defaultdict(list)
    for s in secondaries:
        sec_by_deliv[s["delivery_id"]].append(s["report_id"])
    deliv_sec_pairs = [(did, sid) for did in deliv_ids for sid in sec_by_deliv.get(did, [])]
    delivs_without_sec = sorted(did for did in deliv_ids if did not in sec_by_deliv)
    secs_without_deliv = sorted(s["report_id"] for s in secondaries if s["delivery_id"] not in deliv_ids)

    # 6. delivery_report -> ab_tests (delivery_id)
    ab_col_names = list(ab_tests[0].keys()) if ab_tests else []
    ab_deliv_pairs: list[tuple[str, str]] = []
    ab_unmatched_deliv_refs: list[str] = []
    for ab in ab_tests:
        did = ab["delivery_id"]
        if did in deliv_ids:
            ab_deliv_pairs.append((did, f"{ab['comparison_id']}:{ab['arm_id']}"))
        else:
            ab_unmatched_deliv_refs.append(did)

    # 7. delivery_report -> video_segment_metrics (delivery_id)
    vseg_by_deliv = defaultdict(list)
    for v in video_segs:
        vseg_by_deliv[v["delivery_id"]].append(v["segment_report_id"])
    deliv_vseg_pairs = [(did, vid) for did in deliv_ids for vid in vseg_by_deliv.get(did, [])]
    vseg_without_deliv = [v["delivery_id"] for v in video_segs if v["delivery_id"] not in deliv_ids]

    # 8. ad_limits -> ads (ad_id) and case_scopes (scope_id)
    ad_limits_cols = list(ad_limits[0].keys()) if ad_limits else []
    ad_limits_missing_ad = [r.get("ad_id") for r in ad_limits if r.get("ad_id") and r.get("ad_id") not in ad_ids]
    ad_limits_missing_scope = [r.get("scope_id") for r in ad_limits if r.get("scope_id") and r.get("scope_id") not in scope_ids]

    # 9. ads.campaign_id -> marketing_requests.campaign_id
    req_cids = {r["campaign_id"] for r in mr_rows} | {r["campaign_id"] for r in smr_rows}
    ads_cids = {a["campaign_id"] for a in ads if a.get("campaign_id")}
    ads_missing_req_cid = sorted(ads_cids - req_cids)

    return {
        "marketing_requests_to_case_scopes": {
            "join_key": "case_id",
            "cardinality": _cardinality(mr_scope_pairs),
            "scored_requests_matched": len(scored_req_case_ids) - len(mr_without_scope),
            "scored_requests_without_scope": mr_without_scope,
            "scope_case_ids_not_in_scored_or_sample_requests_count": len(scope_cases_not_in_all_reqs),
            "scope_case_ids_not_in_scored_or_sample_requests_sample": scope_cases_not_in_all_reqs[:10],
        },
        "case_scopes_to_delivery_report": {
            "join_key": "scope_id",
            "cardinality": _cardinality(scope_deliv_pairs),
            "scopes_total": len(scope_ids),
            "scopes_without_delivery_count": len(scopes_without_deliv),
            "deliveries_without_scope_count": len(delivs_without_scope),
        },
        "delivery_report_to_ads": {
            "join_key": "ad_id",
            "cardinality": _cardinality(deliv_ad_pairs),
            "deliveries_without_ad_count": len(delivs_without_ad),
            "ads_without_delivery_count": len(ads_without_deliv),
        },
        "delivery_report_to_outcome_reports": {
            "join_key": "delivery_id",
            "cardinality": _cardinality(deliv_out_pairs),
            "deliveries_without_outcome_count": len(delivs_without_outcome),
            "outcomes_without_delivery_count": len(outcomes_without_deliv),
        },
        "delivery_report_to_secondary_reports": {
            "join_key": "delivery_id",
            "cardinality": _cardinality(deliv_sec_pairs),
            "deliveries_without_secondary_count": len(delivs_without_sec),
            "secondaries_without_delivery_count": len(secs_without_deliv),
        },
        "delivery_report_to_ab_tests": {
            "ab_tests_columns": ab_col_names,
            "join_key": "delivery_id",
            "cardinality": _cardinality(ab_deliv_pairs),
            "matched_delivery_arm_pairs": len(ab_deliv_pairs),
            "unmatched_delivery_ids": ab_unmatched_deliv_refs,
        },
        "delivery_report_to_video_segment_metrics": {
            "join_key": "delivery_id",
            "cardinality": _cardinality(deliv_vseg_pairs),
            "distinct_deliveries_with_video_segments": len(vseg_by_deliv),
            "video_segments_without_delivery_count": len(vseg_without_deliv),
        },
        "ad_limits_audit": {
            "columns": ad_limits_cols,
            "row_count": len(ad_limits),
            "missing_ad_ids": ad_limits_missing_ad,
            "missing_scope_ids": ad_limits_missing_scope,
        },
        "ads_campaign_id_to_requests": {
            "ads_distinct_campaign_ids": len(ads_cids),
            "ads_campaign_ids_not_in_requests": ads_missing_req_cid,
        },
    }


def main() -> int:
    repo_root = get_repo_root()
    report = {
        "part_a_repository": audit_repository(repo_root),
        "part_b_csv": audit_csvs(repo_root),
        "part_c_sqlite": audit_sqlite(repo_root),
        "part_d_campaign_briefs": audit_campaign_briefs(repo_root),
        "part_e_media": audit_media(repo_root),
        "part_f_relationships": audit_relationships(repo_root),
    }
    json.dump(report, sys.stdout, indent=2, ensure_ascii=False, default=str)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
