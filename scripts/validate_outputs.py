"""
Validate generated forecast outputs for structural and calculation issues.

Usage:
    python scripts/validate_outputs.py
    python scripts/validate_outputs.py --outputs data/outputs --state 20
    python scripts/validate_outputs.py --outputs data/outputs --state 20 --pressure
"""

from __future__ import annotations

import argparse
import datetime as _dt
from pathlib import Path

import pandas as pd


# ── JOLTS vintage-recency thresholds ──────────────────────────────────────
# JOLTS is monthly, published with a ~1-month reference lag (July data lands
# on ~September 1). So the newest reference month should normally sit 1–2
# months behind today. 120 days allows for the lag plus a release slip (the
# Dec 2025 reference month slipped from 2026-02-03 to 02-05 during the
# appropriations lapse) without tolerating a genuinely stuck layer.
#
# Sized deliberately loose. The failure this is here to catch is not a
# late release — it is a layer frozen for YEARS. This layer sat at
# 2023-12 for 31 months while every scheduled refresh reported success,
# because fetch_jolts.py held a hardcoded year list and returned its
# undated cache on sight. Nothing in this validator looked at JOLTS at
# all, so nothing failed. A recency assertion would have caught it in
# month two. See docs/data-refresh-log.md [2026-09-02].
JOLTS_MAX_STALE_DAYS = 120

JOLTS_SECTORS = {
    "Healthcare",
    "Hospitality & Entertainment",
    "IT/Computer Services",
    "Manufacturing",
    "Skilled Trades",
}


# ── Annual-layer vintage recency ──────────────────────────────────────────
# JOLTS above is monthly and can be checked in days. Every other layer is
# ANNUAL, so recency is measured in YEARS behind the current calendar year and
# the best achievable detection latency is roughly one release cycle. That is
# still worth having: this repo has now hit the same silent-staleness defect
# SIX times (ACS, CBP, BLS projections, JOLTS, QCEW, OES), and in every case
# the fetch succeeded, the pipeline succeeded, validation passed, and the
# dashboard served years-old numbers under a current timestamp.
#
# HOW THE THRESHOLD WORKS. `normal_lag` is how many years behind the current
# calendar year the newest vintage should be once that year's release has
# landed. `released_month` is the month by which we expect it, with a couple of
# months of grace already built in. Before that month the allowance is
# normal_lag + 1, after it normal_lag. That two-tier shape is what lets the
# check be tight enough to catch a freeze without failing every January.
#
# CALIBRATION. Every threshold below is set so that (a) the vintage actually in
# data/outputs on 2026-09-03 passes, and (b) the frozen vintage each source was
# ACTUALLY found at would have failed:
#
#   source  frozen at  lag  allowed  caught?     current  lag  allowed  passes?
#   qcew    2024        2     1      yes         2025      1     1      yes
#   laus    2023        3     2      yes         2025      1     2      yes
#   oes     2023        3     1      yes         2025      1     1      yes
#   ipeds   2023        3     2      yes         2024      2     2      yes
#   cbp     2022        4     3      yes         2023      3     3      yes
#   lodes   2021        5     4      yes         2023      3     4      yes
#
# WHEN THIS FIRES, IT MEANS ONE OF TWO THINGS and the message says so: the
# layer is frozen (a hardcoded year list, or a cache served without a freshness
# check), OR the agency's release genuinely slipped past the grace window. The
# second is a real possibility and the correct response is to confirm against
# the agency, then widen the threshold here WITH the evidence recorded in
# docs/data-source-release-calendar.md — not to delete the check.
#
# Absence is never a failure, matching the JOLTS rule: not every layer is
# written for every state, and run_forecast.py writes some only under flags.
ANNUAL_VINTAGE_CHECKS: tuple[dict, ...] = (
    # QCEW has no output file of its own; its vintage surfaces as the sector
    # model's base_year. Annual averages for year Y publish alongside the Q4 Y
    # file, ~June of Y+1.
    {"label": "qcew (sector base_year)", "file": "sector_projections_s{state}.parquet",
     "year_col": "base_year", "normal_lag": 1, "released_month": 9},
    # LAUS county annual averages (period M13) for year Y land in the first
    # half of Y+1; October is generous.
    {"label": "laus", "file": "laus_s{state}.parquet",
     "year_col": "year", "normal_lag": 1, "released_month": 10},
    # OEWS May Y publishes ~April-May of Y+1 (2026 slipped to May 15 after the
    # appropriations lapse). Both layers share the cadence.
    {"label": "oes state", "file": "oes_state_s{state}.parquet",
     "year_col": "year", "normal_lag": 1, "released_month": 8},
    {"label": "oes sector", "file": "oes_by_sector.parquet", "national": True,
     "year_col": "year", "normal_lag": 1, "released_month": 8},
    # IPEDS provisional completions ≈9 months after the fall collection closes
    # (collection year 2024 closed Oct 2025, provisional landed by Sep 2026).
    # This is the tightest-calibrated entry: normal_lag 2 from September is
    # exactly what separates the current 2024 from the frozen 2023 it was found
    # at. If a future provisional slips past September this will fire; confirm
    # against nces.ed.gov before widening it.
    {"label": "ipeds", "file": "ipeds_s{state}.parquet",
     "year_col": "year", "normal_lag": 2, "released_month": 9},
    # CBP runs ~18 months behind: 2023 CBP released 2025-06-26.
    {"label": "cbp", "file": "cbp_s{state}.parquet",
     "year_col": "year", "normal_lag": 3, "released_month": 9},
    # LODES publishes data year Y late in Y+2: 2022 on 2024-11-19, 2023 on
    # 2025-12-03, 2024 on 2026-10-14. So the newest year is 2 behind from the
    # release until New Year and 3 behind for most of the next year. Held at 3
    # year-round (tightened from 4 on 2026-12-02, when 2024 was adopted): 3 is
    # the lag of a current table, and 4 means a release was missed or the table
    # went backwards. fetch_lodes skips a year that is not published yet, so
    # this limit is what stops that tolerance from hiding a lost year.
    {"label": "lodes", "file": "lodes_s{state}.parquet",
     "year_col": "year", "normal_lag": 3, "released_month": 1},
    # KSDE/CCD via the Urban Institute API, which lags the NCES collection.
    {"label": "ksde", "file": "ksde.parquet", "national": True,
     "year_col": "year", "normal_lag": 2, "released_month": 6},
    # ACS 5-year: the 2020-2024 vintage released 2026-01-29 (historically
    # mid-December; the lapse pushed it late).
    {"label": "acs", "file": "acs_combined_s{state}.parquet",
     "year_col": "year", "normal_lag": 2, "released_month": 6},
)


def _failures_for_annual_vintages(
    outputs: Path,
    state: str | None = None,
    today: _dt.date | None = None,
) -> list[str]:
    """Assert every annual layer's newest vintage is within its release cadence.

    See ANNUAL_VINTAGE_CHECKS for the thresholds and how they were calibrated.
    """
    today = today or _dt.date.today()
    failures: list[str] = []

    for check in ANNUAL_VINTAGE_CHECKS:
        national = check.get("national", False)
        if national:
            paths = [outputs / check["file"]]
        elif state:
            paths = [outputs / check["file"].format(state=state.zfill(2))]
        else:
            # Glob every state's copy so a full run checks the whole bloc.
            paths = sorted(outputs.glob(check["file"].replace("{state}", "*")))

        for path in paths:
            if not path.exists():
                continue        # absence is not a failure — see the note above
            try:
                df = pd.read_parquet(path, columns=[check["year_col"]])
            except Exception as exc:
                failures.append(f"{path.name}: could not read {check['year_col']} ({exc})")
                continue

            years = pd.to_numeric(df[check["year_col"]], errors="coerce").dropna()
            if years.empty:
                failures.append(f"{path.name}: no usable {check['year_col']} values")
                continue

            newest = int(years.max())
            lag = today.year - newest
            allowed = check["normal_lag"]
            if today.month < check["released_month"]:
                allowed += 1

            if lag > allowed:
                failures.append(
                    f"{path.name}: newest {check['year_col']} is {newest}, "
                    f"{lag} years behind {today.year} (limit {allowed} in "
                    f"{today:%B}) — the {check['label']} layer looks frozen. "
                    f"Either a hardcoded year list / a cache served without a "
                    f"freshness check (run scripts/audit_cache_freshness.py), "
                    f"or the release slipped past its grace window. Confirm "
                    f"against the agency, then widen the threshold in "
                    f"ANNUAL_VINTAGE_CHECKS with the evidence recorded in "
                    f"docs/data-source-release-calendar.md."
                )

    return failures


REQUIRED_SUMMARY_COLUMNS = {
    "county_fips",
    "county_name",
    "workforce_base",
    "pop_total_base",
    "wf_end_p10",
    "wf_end_p50",
    "wf_end_p90",
    "pct_change_end",
    "annual_retirements_end",
    "annual_entries_end",
    "state_fips",
}


def _failures_for_summary(path: Path, expected_state: str | None = None) -> list[str]:
    df = pd.read_csv(path, dtype={"county_fips": str, "state_fips": str})
    failures: list[str] = []

    missing = sorted(REQUIRED_SUMMARY_COLUMNS - set(df.columns))
    if missing:
        return [f"{path.name}: missing columns {missing}"]

    state_from_name = path.stem.rsplit("_s", 1)[-1].zfill(2)
    expected = (expected_state or state_from_name).zfill(2)
    states = {str(v).zfill(2) for v in df["state_fips"].dropna().unique()}
    if states != {expected}:
        failures.append(f"{path.name}: state_fips {sorted(states)} != expected {expected}")

    if df["county_fips"].duplicated().any():
        failures.append(f"{path.name}: duplicated county_fips")

    numeric_cols = [
        "workforce_base",
        "pop_total_base",
        "wf_end_p10",
        "wf_end_p50",
        "wf_end_p90",
        "annual_retirements_end",
        "annual_entries_end",
    ]
    if df[numeric_cols].isna().any().any():
        failures.append(f"{path.name}: missing numeric values")
    if (df[numeric_cols] < 0).any().any():
        failures.append(f"{path.name}: negative numeric values")
    if (df["workforce_base"] > df["pop_total_base"]).any():
        failures.append(f"{path.name}: workforce_base exceeds pop_total_base")
    if ((df["wf_end_p10"] > df["wf_end_p50"]) | (df["wf_end_p50"] > df["wf_end_p90"])).any():
        failures.append(f"{path.name}: P10/P50/P90 ordering violation")

    recalc_pct = ((df["wf_end_p50"] - df["workforce_base"]) / df["workforce_base"] * 100).round(2)
    if ((recalc_pct - df["pct_change_end"]).abs() > 0.011).any():
        failures.append(f"{path.name}: pct_change_end does not reconcile")

    return failures


def _failures_for_state_projection(path: Path) -> list[str]:
    try:
        df = pd.read_parquet(path)
    except Exception as exc:
        return [f"{path.name}: could not read parquet ({exc})"]

    failures: list[str] = []
    required = {"year", "p10", "p50", "p90", "pct_change_p50", "aggregate_method", "state_fips"}
    missing = sorted(required - set(df.columns))
    if missing:
        failures.append(f"{path.name}: missing columns {missing}")
    if {"p10", "p50", "p90"}.issubset(df.columns):
        if ((df["p10"] > df["p50"]) | (df["p50"] > df["p90"])).any():
            failures.append(f"{path.name}: P10/P50/P90 ordering violation")
    if "aggregate_method" in df.columns:
        bad = df["aggregate_method"].ne("percentile_of_aggregate_simulations").any()
        if bad:
            failures.append(f"{path.name}: aggregate_method is not simulation-based")
    return failures


def _failures_for_jolts(outputs: Path, today: _dt.date | None = None) -> list[str]:
    """
    Validate the two national JOLTS outputs.

    These are national files (no _s{fips} suffix) — every state in the
    dashboard reads the same pair, so they are checked once per run rather
    than per state.

    Absence is NOT a failure: run_forecast.py only writes these when invoked
    with --jolts, and the dashboard degrades gracefully to "not loaded".
    A file that is present but stale, truncated, or internally inconsistent
    IS a failure.
    """
    monthly_path = outputs / "jolts.parquet"
    annual_path = outputs / "jolts_vacancy_rates.parquet"

    if not monthly_path.exists() and not annual_path.exists():
        return []   # JOLTS layer not generated this run

    failures: list[str] = []
    today = today or _dt.date.today()

    # One file without the other means the pair was written inconsistently.
    for path in (monthly_path, annual_path):
        if not path.exists():
            failures.append(f"{path.name}: missing while the other JOLTS output is present")
    if failures:
        return failures

    try:
        monthly = pd.read_parquet(monthly_path)
        annual = pd.read_parquet(annual_path)
    except Exception as exc:
        return [f"jolts: could not read parquet ({exc})"]

    required_monthly = {"year", "month", "sector", "data_element", "measure", "value"}
    required_annual = {"year", "sector", "vacancy_rate_pct", "vacancy_rate_trend_slope"}
    for name, df, required in (
        ("jolts.parquet", monthly, required_monthly),
        ("jolts_vacancy_rates.parquet", annual, required_annual),
    ):
        if df.empty:
            failures.append(f"{name}: empty")
            continue
        missing = sorted(required - set(df.columns))
        if missing:
            failures.append(f"{name}: missing columns {missing}")
    if failures:
        return failures

    # ── Recency. The check that would have caught the 31-month freeze. ──
    newest = monthly.loc[monthly[["year", "month"]].apply(tuple, axis=1).idxmax()]
    newest_year, newest_month = int(newest["year"]), int(newest["month"])
    # Reference months are whole months; age from the END of that month.
    ref_end = (
        _dt.date(newest_year + (newest_month // 12), (newest_month % 12) + 1, 1)
        - _dt.timedelta(days=1)
    )
    age_days = (today - ref_end).days
    if age_days > JOLTS_MAX_STALE_DAYS:
        failures.append(
            f"jolts.parquet: newest reference month {newest_year}-{newest_month:02d} "
            f"is {age_days}d old (limit {JOLTS_MAX_STALE_DAYS}d) — the layer is "
            f"stale, not merely awaiting a release. Check for a hardcoded year "
            f"list or a cache served without a freshness check in fetch_jolts.py."
        )

    # ── Annual file must contain only COMPLETE years. ──
    # An annual average over a partial year is not an annual average, and the
    # dashboard takes year.max() as its headline vacancy rate and feeds each
    # year to the trend-slope regression as an equally-weighted point.
    months_per_year = monthly.groupby("year")["month"].nunique()
    complete = {int(y) for y, n in months_per_year.items() if n >= 12}
    annual_years = {int(y) for y in annual["year"].unique()}

    incomplete_in_annual = sorted(annual_years - complete)
    if incomplete_in_annual:
        detail = ", ".join(
            f"{y} ({int(months_per_year.get(y, 0))}/12 months)" for y in incomplete_in_annual
        )
        failures.append(
            f"jolts_vacancy_rates.parquet: annual averages include incomplete "
            f"years: {detail}"
        )

    # Complete years present monthly but absent from the annual file mean the
    # aggregation silently dropped data.
    if complete and (dropped := sorted(complete - annual_years)):
        failures.append(
            f"jolts_vacancy_rates.parquet: complete years {dropped} present in "
            f"jolts.parquet but missing from the annual averages"
        )

    # ── Sector coverage and value sanity. ──
    for name, df in (("jolts.parquet", monthly), ("jolts_vacancy_rates.parquet", annual)):
        absent = sorted(JOLTS_SECTORS - set(df["sector"].dropna().unique()))
        if absent:
            failures.append(f"{name}: missing dashboard sectors {absent}")

    # Scoped to the five dashboard sectors on purpose. The frame also carries
    # a "Total" row, and its null rate is CORRECT rather than a defect:
    # _build_series_ids requests only the total-nonfarm openings LEVEL
    # (JT?000000000000000JOL) as a scale reference, with no matching rate
    # series, so Total has openings_thousands and no percentages. Only the
    # five mapped supersectors are required to carry rates.
    sector_rows = annual[annual["sector"].isin(JOLTS_SECTORS)]
    rates = sector_rows["vacancy_rate_pct"]
    if rates.isna().any():
        bad = sorted(sector_rows.loc[rates.isna(), "sector"].unique())
        failures.append(f"jolts_vacancy_rates.parquet: null vacancy_rate_pct for {bad}")
    # JOLTS openings rates have never exceeded ~10% for any supersector; 25%
    # is a wide bound that only trips on a unit or parsing error.
    elif ((rates < 0) | (rates > 25)).any():
        failures.append(
            f"jolts_vacancy_rates.parquet: vacancy_rate_pct outside 0–25 "
            f"(min {rates.min()}, max {rates.max()}) — likely a unit or parse error"
        )

    # A single-year annual file cannot support a trend slope; the fetcher
    # needs >=3 years and returns None below that.
    if len(annual_years) >= 3:
        if sector_rows["vacancy_rate_trend_slope"].isna().any():
            bad = sorted(
                sector_rows.loc[
                    sector_rows["vacancy_rate_trend_slope"].isna(), "sector"
                ].unique()
            )
            failures.append(
                f"jolts_vacancy_rates.parquet: null vacancy_rate_trend_slope for "
                f"{bad} despite {len(annual_years)} years of data"
            )

    return failures


def _failures_for_laus_grain(outputs: Path, state: str | None = None) -> list[str]:
    """
    Assert one row per (county_fips, year) in every LAUS output.

    Nothing covered this until 2026-09-04, which is why a batch-accumulation bug
    in fetch_laus.py published half-populated county rows for eleven vintages
    across all five deployed states without failing anything. The split rows
    carried complementary nulls — labor_force/employed on one, unemployed/
    unemployment_rate on the other — so no range or null check caught them, and
    the affected counties included Shawnee (Topeka) and Jackson County MO.

    Absence is not a failure, matching the rule the other layers follow.
    """
    failures: list[str] = []
    paths = sorted(outputs.glob("laus_s*.parquet"))
    if state:
        paths = [outputs / f"laus_s{state.zfill(2)}.parquet"]

    for path in paths:
        if not path.exists():
            continue
        try:
            df = pd.read_parquet(path, columns=["county_fips", "year"])
        except Exception as exc:                      # noqa: BLE001
            failures.append(f"{path.name}: could not read county_fips/year ({exc})")
            continue
        if df.empty:
            failures.append(f"{path.name}: empty")
            continue

        dup = df.duplicated(["county_fips", "year"], keep=False)
        if dup.any():
            offenders = df.loc[dup, "county_fips"].unique()
            shown = ", ".join(sorted(offenders.astype(str))[:8])
            more = "" if len(offenders) <= 8 else f" (+{len(offenders) - 8} more)"
            failures.append(
                f"{path.name}: {len(offenders)} county_fips have >1 row per year "
                f"[{shown}{more}]. Each county-year must be a single row; "
                "duplicates mean a county's four LAUS measure series were not "
                "merged onto one row (see _parse_series in fetch_laus.py)."
            )

    return failures


KS_REGION_IDS = {"KS-KC", "KS-NC", "KS-NE", "KS-NW", "KS-SC", "KS-SE", "KS-SW"}


def _flag_errors(df: pd.DataFrame, column: str, name: str) -> list[str]:
    if column not in df:
        return [f"{name}: column {column!r} missing — the demand-book join did not run"]
    values = pd.to_numeric(df[column], errors="coerce")
    invalid = df[column].notna() & ~values.isin([0, 1])
    return [f"{name}: {column} must contain only 0, 1 or NA"] if invalid.any() else []


def _failures_for_regional_demand_flags(path: Path) -> list[str]:
    """Validate native region × SOC flags without unioning regions or filling NA."""
    if not path.exists():
        return []
    try:
        df = pd.read_parquet(path)
    except Exception as exc:
        return [f"{path.name}: could not read ({exc})"]
    required = {"region_id", "soc_code", "regional_in_demand", "availability_status"}
    if missing := sorted(required - set(df)):
        return [f"{path.name}: missing columns {missing}"]
    if df.empty:
        return [f"{path.name}: empty"]
    failures = _flag_errors(df, "regional_in_demand", path.name)
    if not df.region_id.isin(KS_REGION_IDS).all():
        failures.append(f"{path.name}: invalid native Kansas region_id")
    if not df.soc_code.astype("string").str.fullmatch(r"\d{2}-\d{4}").fillna(False).all():
        failures.append(f"{path.name}: invalid soc_code")
    if df.duplicated(["region_id", "soc_code"]).any():
        failures.append(f"{path.name}: duplicated region_id × soc_code")
    statuses = df.availability_status
    if not statuses.isin(["published", "not_reported"]).all():
        failures.append(f"{path.name}: invalid flag availability_status")
    if (statuses.eq("published") != df.regional_in_demand.notna()).any():
        failures.append(f"{path.name}: flag availability_status disagrees with value")
    return failures


def _failures_for_ks_demand_flags(outputs: Path, state: str | None = None) -> list[str]:
    """Statewide flags stay statewide; regional flags retain an explicit region.

    An all-region union has no valid meaning on a statewide SOC row. Missing
    regional flags are therefore expected there unless a single named region
    was selected. Native regional flags are checked independently when present.
    """
    if state and state.zfill(2) != "20":
        return []
    failures = _failures_for_regional_demand_flags(outputs / "ks_occ_demand_region_s20.parquet")
    path = outputs / "ks_occ_proj_state_s20.parquet"
    if not path.exists():
        return failures
    try:
        df = pd.read_parquet(path)
    except Exception as exc:
        return failures + [f"{path.name}: could not read ({exc})"]
    if df.empty:
        return failures + [f"{path.name}: empty"]
    failures.extend(_flag_errors(df, "in_demand", path.name))
    if "in_demand" in df and not pd.to_numeric(df.in_demand, errors="coerce").eq(1).any():
        failures.append(f"{path.name}: no statewide High Demand flags reached the output")
    if "regional_in_demand" in df:
        failures.extend(_flag_errors(df, "regional_in_demand", path.name))
        flagged = df.regional_in_demand.notna()
        if flagged.any():
            metadata = next((c for c in ("regional_demand_region_id", "region_id") if c in df), None)
            regions = df.loc[flagged, metadata] if metadata else pd.Series(dtype="string")
            if metadata is None or not regions.isin(KS_REGION_IDS).all() or regions.nunique() != 1:
                failures.append(f"{path.name}: regional_in_demand requires explicit single-region metadata; otherwise use NA")
    if "demand_rank" in df and df.demand_rank.notna().sum() == 0:
        failures.append(f"{path.name}: demand_rank is null on every row — the statewide demand book was not joined")
    return failures


def _failures_for_pressure(outputs: Path, state: str | None = None) -> list[str]:
    """Check exactly the captured adopted release, never superseded legacy files."""
    # Direct invocation puts scripts/ on sys.path, not the project root.
    import sys
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    from pressure_release import read_active, validate_release
    try:
        manifest = read_active(outputs)
        if not manifest:
            return ["pressure: no active release is adopted"]
        scope_state = manifest.get("scope", {}).get("state")
        if state and scope_state is not None and str(scope_state).zfill(2) != state.zfill(2):
            return [f"pressure: active release state {scope_state} != requested {state.zfill(2)}"]
        return [f"pressure: {error}" for error in validate_release(outputs, manifest)]
    except Exception as exc:
        return [f"pressure: could not validate active release ({exc})"]


def validate(outputs: Path, state: str | None = None, *, pressure: bool = False) -> list[str]:
    if pressure:
        return _failures_for_pressure(outputs, state)
    failures: list[str] = []
    summary_files = sorted(outputs.glob("county_summary_s*.csv"))
    if state:
        summary_files = [outputs / f"county_summary_s{state.zfill(2)}.csv"]
    for path in summary_files:
        if path.exists():
            failures.extend(_failures_for_summary(path, state))
        else:
            failures.append(f"{path.name}: missing")

    state_files = sorted(outputs.glob("state_projection_s*.parquet"))
    if state:
        state_files = [outputs / f"state_projection_s{state.zfill(2)}.parquet"]
    for path in state_files:
        if path.exists():
            failures.extend(_failures_for_state_projection(path))

    # National layers — checked once regardless of --state, since every
    # state's dashboard reads the same files.
    failures.extend(_failures_for_jolts(outputs))

    # Annual-layer recency. Handles its own per-state vs national scoping.
    failures.extend(_failures_for_annual_vintages(outputs, state))

    # LAUS county-year grain.
    failures.extend(_failures_for_laus_grain(outputs, state))

    # KDOL in-demand layer populated (Kansas only).
    failures.extend(_failures_for_ks_demand_flags(outputs, state))
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", default=Path(__file__).resolve().parents[1] / "data" / "outputs",
                        type=Path)
    parser.add_argument("--state", default=None, help="Optional 2-digit state FIPS")
    parser.add_argument("--pressure", action="store_true",
                        help="Validate only the active pressure release and its overrides, not superseded legacy outputs")
    args = parser.parse_args()

    failures = validate(args.outputs, args.state, pressure=args.pressure)
    if failures:
        print("Output validation failed:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("Output validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
