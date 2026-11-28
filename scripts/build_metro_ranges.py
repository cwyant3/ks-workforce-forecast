"""Build simulated ranges for metro areas from the county forecast run.

    python scripts/build_metro_ranges.py 20 29 08 31 40      # write the tables
    python scripts/build_metro_ranges.py --check 20 29       # compare, write nothing

For each state this re-runs the working-age forecast exactly as stored (same
ACS table, youth update, settings and seed), refuses to continue unless the
regenerated county table equals ``projections_s{fips}.parquet`` value for
value, and then adds the counties' simulated paths within each metro area.

It writes one new file per state, ``metro_projection_s{fips}.parquet``, and
touches no other output. Inputs: ``acs_combined_s{fips}.parquet`` (tracked)
and, where the stored forecast used the youth update, the single-grade
enrollment cache in ``data/ksde_cache`` (not tracked).

Each row covers the state's member counties of one area. Counties from two
states are never added here: see docs/metro-areas.md.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import metro_areas as areas  # noqa: E402
from cohort_model import run_all_counties  # noqa: E402
from fetch_ksde import apply_ksde_override, ksde_override_years  # noqa: E402
from forecast_settings import refined  # noqa: E402
from pressure_release import read_active, resolve_output  # noqa: E402

OUTPUTS = ROOT / "data" / "outputs"
GRADE_CACHE = ROOT / "data" / "ksde_cache"
N_SIM = 2000  # run_forecast.py default; the equality check fails if a stored run used another


def stored(name: str) -> pd.DataFrame:
    path = resolve_output(OUTPUTS, name, read_active(OUTPUTS))
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


def forecast_inputs(state: str) -> pd.DataFrame:
    """The ACS table as the stored forecast saw it, youth update included."""
    acs = pd.read_parquet(OUTPUTS / f"acs_combined_s{state}.parquet")
    if not (OUTPUTS / f"ksde_youth_adjustment_s{state}.parquet").exists():
        return acs
    stem = "ksde_grades" if state == "20" else f"ccd_grades_s{state}"
    cache = GRADE_CACHE / f"{stem}{'_novirtual_panel' if refined(state) else ''}.parquet"
    if not cache.exists():
        raise FileNotFoundError(f"{cache.name} is needed to repeat the youth update for state {state}")
    grades = pd.read_parquet(cache)
    grades = grades[grades["year"].isin(ksde_override_years(int(acs["year"].max())))].reset_index(drop=True)
    acs, _ = apply_ksde_override(acs, grades, return_diagnostics=True)
    return acs


def _round_trip(frame: pd.DataFrame) -> pd.DataFrame:
    buffer = io.BytesIO()
    frame.to_parquet(buffer, index=False)
    return pd.read_parquet(io.BytesIO(buffer.getvalue()))


def build(state: str) -> pd.DataFrame:
    state = str(state).zfill(2)
    on_file = pd.read_parquet(OUTPUTS / f"projections_s{state}.parquet")
    seeds, bases = on_file.random_seed.unique(), on_file.base_year.unique()
    if len(seeds) != 1 or len(bases) != 1:
        raise ValueError(f"State {state}: the stored forecast mixes seeds or base years")
    years = sorted(int(y) for y in on_file.year.unique())
    with contextlib.redirect_stdout(io.StringIO()):
        proj, _state_sims, county_sims = run_all_counties(
            forecast_inputs(state), start_year=years[0], end_year=years[-1], n_sim=N_SIM,
            return_state_simulations=True, random_seed=int(seeds[0]), refined=refined(state),
            return_county_simulations=True)
    try:
        pd.testing.assert_frame_equal(_round_trip(proj), on_file, check_exact=True)
    except AssertionError as exc:
        raise RuntimeError(f"State {state}: the regenerated county forecast differs from the stored table; "
                           f"no range written.\n{exc}") from None
    sims = {state + str(fips).zfill(3): values for fips, values in county_sims.items()}
    medians = on_file.assign(fips5=state + on_file.county_fips.astype(str).str.zfill(3))
    effective = stored(f"projections_effective_s{state}.parquet")
    factor = pd.Series(dtype=float)
    if not effective.empty:
        effective = effective.assign(fips5=state + effective.county_fips.astype(str).str.zfill(3))
        factor = effective.drop_duplicates("fips5").set_index("fips5").participation_adj_factor
    frames = []
    for code, counties in areas.state_area_groups(state).items():
        members = areas.members(code)
        jobs = [("working_age", None, medians, "p50")]
        if not effective.empty and all(pd.notna(factor.get(c)) for c in counties):
            jobs.append(("participating", factor.to_dict(), effective, "eff_p50"))
        for measure, weights, county_table, value in jobs:
            rows = areas.simulate_area_percentiles(sims, counties, years, weights)
            part = county_table[county_table.fips5.isin(counties)]
            if part.groupby("year").fips5.nunique().ne(len(counties)).any():
                raise ValueError(f"State {state}, area {code}: a county is missing from the {measure} table")
            sums = part.groupby("year")[value].sum()
            rows.insert(0, "measure", measure)
            rows["county_median_sum"] = rows.year.map(sums).astype(float)
            rows["cbsa_code"], rows["cbsa_title"] = code, members.cbsa_title.iloc[0]
            rows["county_fips5"] = ",".join(counties)
            rows["counties_in_state"], rows["counties_total"] = len(counties), len(members)
            frames.append(rows)
    out = pd.concat(frames, ignore_index=True)
    out["state_fips"] = state
    out["n_sim"], out["random_seed"], out["base_year"] = N_SIM, int(seeds[0]), int(bases[0])
    out["aggregate_method"] = areas.RANGE_METHOD
    out["delineation"] = areas.DELINEATION_LABEL
    lead = ["state_fips", "cbsa_code", "cbsa_title", "measure", "year"]
    return out[lead + [c for c in out.columns if c not in lead]]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("states", nargs="+", help="two-digit state FIPS codes")
    parser.add_argument("--check", action="store_true", help="compare with the tables on file; write nothing")
    args = parser.parse_args()
    status = 0
    for state in (s.zfill(2) for s in args.states):
        table = build(state)
        target = OUTPUTS / f"metro_projection_s{state}.parquet"
        if args.check:
            try:
                pd.testing.assert_frame_equal(_round_trip(table), pd.read_parquet(target), check_exact=True)
                print(f"{state}: county forecast reproduced; stored ranges match ({table.cbsa_code.nunique()} areas)")
            except (AssertionError, FileNotFoundError) as exc:
                print(f"{state}: stored ranges DIFFER or are missing: {str(exc).splitlines()[0]}")
                status = 1
        else:
            table.to_parquet(target, index=False)
            print(f"{state}: county forecast reproduced exactly; wrote {target.name} "
                  f"({table.cbsa_code.nunique()} areas, {len(table)} rows)")
    return status


if __name__ == "__main__":
    sys.exit(main())
