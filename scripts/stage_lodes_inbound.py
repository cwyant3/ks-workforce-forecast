"""Stage Kansas inbound commuting evidence (primary jobs) for a county pressure release.

    python scripts/stage_lodes_inbound.py --year 2024 --evidence-out data/pressure_sources/FOLDER

Writes the three inbound files ``build_county_pressure.py`` reads from an
evidence folder:

    lodes_flows.parquet         county pairs, Kansas workplaces, main + aux, JT01
    commute_snapshot.parquet    one row per Kansas county for the year
    lodes_observations.parquet  the same figures as normalized observations

The 2023 files in the 2026-11-12 evidence folder were produced by hand from
these same functions; no script recorded how. This one does, and reproduces
those files when run for 2023. Resident outbound evidence is separate:
``scripts/stage_lodes_outbound.py --year YEAR --evidence-out FOLDER``.

Both partitions must be readable. A missing or invalid partition stops the run
instead of staging a snapshot that covers in-state residents only. Nothing is
adopted.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fetch_lodes import commuting_observations, compute_commute_metrics, fetch_lodes_scoped  # noqa: E402

CACHE = ROOT / "data/lodes_cache"
HOME_STATE = "20"


def build(year: int, cache_dir: Path, counties: list[str], download: bool = True) -> dict:
    """The three evidence tables for ``year``; raises unless main and aux are both published."""
    flows, coverage = fetch_lodes_scoped([HOME_STATE], [year], cache_dir, "JT01", download=download)
    failed = coverage[coverage.availability_status.ne("published")]
    if not failed.empty:
        detail = "; ".join(f"{r.partition}: {r.availability_status} ({r.quality_note})" for r in failed.itertuples())
        raise RuntimeError(f"Kansas LODES {year} primary-job files could not be read completely: {detail}")
    if not flows.inbound_complete.all():
        raise RuntimeError(f"Kansas LODES {year} inbound coverage is not complete")
    snapshot = compute_commute_metrics(flows)
    missing = sorted(set(counties) - set(snapshot.w_county_fips))
    if missing:
        raise RuntimeError(f"Kansas LODES {year} has no workplace rows for {len(missing)} counties: {missing[:5]}")
    return {"lodes_flows.parquet": flows, "commute_snapshot.parquet": snapshot,
            "lodes_observations.parquet": commuting_observations(flows, counties)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--evidence-out", type=Path, required=True)
    ap.add_argument("--cache-dir", type=Path, default=CACHE)
    args = ap.parse_args()
    from build_county_pressure import statewide_counties
    tables = build(args.year, args.cache_dir, statewide_counties())
    args.evidence_out.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_parquet(args.evidence_out / name, index=False)
        print(f"{name}: {len(table):,} rows")
    snapshot = tables["commute_snapshot.parquet"]
    print(f"year {args.year}: {len(snapshot)} counties, {int(snapshot.total_jobs_at_worksite.sum()):,} primary jobs at "
          f"Kansas workplaces")


if __name__ == "__main__":
    main()
