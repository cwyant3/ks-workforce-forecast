"""Build simulated ranges for metro areas from the county forecast run.

    python scripts/build_metro_ranges.py 20 29 08 31 40      # write the tables
    python scripts/build_metro_ranges.py --check 20 29       # compare, write nothing

For each state this re-runs the working-age forecast exactly as stored (same
ACS table, youth update, settings and seed), refuses to continue unless the
regenerated county table equals ``projections_s{fips}.parquet`` value for
value, and then adds the counties' simulated paths within each metro area.

It writes one file per state, ``metro_projection_s{fips}.parquet``, where each
row covers that state's member counties of one area. When a listed state
belongs to a metro area that spans states all on file, it also writes
``metro_projection_combined.parquet``: the whole area, with the states' sides
added on a shared statewide draw (see docs/metro-areas.md). The other states
of those areas are re-run in memory for that table; their own files are left
alone unless they are listed. No other output is touched.

Inputs: ``acs_combined_s{fips}.parquet`` (tracked) and, where the stored
forecast used the youth update, the single-grade enrollment cache in
``data/ksde_cache`` (not tracked).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import metro_areas as areas  # noqa: E402
from cohort_model import run_all_counties, statewide_shift_draws  # noqa: E402
from fetch_ksde import apply_ksde_override, ksde_override_years  # noqa: E402
from forecast_settings import refined  # noqa: E402
from pressure_release import read_active, resolve_output  # noqa: E402

OUTPUTS = ROOT / "data" / "outputs"
GRADE_CACHE = ROOT / "data" / "ksde_cache"
N_SIM = 2000  # run_forecast.py default; the equality check fails if a stored run used another
LEAD = ["state_fips", "cbsa_code", "cbsa_title", "measure", "year"]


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


@lru_cache(maxsize=None)
def run_state(state: str) -> dict:
    """One state's stored forecast, re-run and checked, with what the range tables need."""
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
    medians = on_file.assign(fips5=state + on_file.county_fips.astype(str).str.zfill(3))
    effective = stored(f"projections_effective_s{state}.parquet")
    factor = pd.Series(dtype=float)
    if not effective.empty:
        effective = effective.assign(fips5=state + effective.county_fips.astype(str).str.zfill(3))
        factor = effective.drop_duplicates("fips5").set_index("fips5").participation_adj_factor
    return {
        "years": years, "seed": int(seeds[0]), "base_year": int(bases[0]),
        "sims": {state + str(fips).zfill(3): values for fips, values in county_sims.items()},
        # The draw every county of this run shared, recovered from the seed and the county count.
        "statewide_draws": statewide_shift_draws(int(seeds[0]), len(county_sims), N_SIM),
        "medians": medians, "effective": effective, "factor": factor,
    }


def _jobs(run: dict, counties) -> list[tuple]:
    """(measure, county weights, county table, median column) for the measures these counties support."""
    jobs = [("working_age", None, run["medians"], "p50")]
    if not run["effective"].empty and all(pd.notna(run["factor"].get(c)) for c in counties):
        jobs.append(("participating", run["factor"].to_dict(), run["effective"], "eff_p50"))
    return jobs


def _median_sum(county_table: pd.DataFrame, counties, value: str, label: str) -> pd.Series:
    part = county_table[county_table.fips5.isin(counties)]
    if part.groupby("year").fips5.nunique().ne(len(counties)).any():
        raise ValueError(f"{label}: a county is missing from the county table")
    return part.groupby("year")[value].sum().astype(float)


def build(state: str) -> pd.DataFrame:
    state = str(state).zfill(2)
    run = run_state(state)
    years = run["years"]
    frames = []
    for code, counties in areas.state_area_groups(state).items():
        members = areas.members(code)
        for measure, weights, county_table, value in _jobs(run, counties):
            rows = areas.simulate_area_percentiles(run["sims"], counties, years, weights)
            sums = _median_sum(county_table, counties, value, f"State {state}, area {code}, {measure}")
            rows.insert(0, "measure", measure)
            rows["county_median_sum"] = rows.year.map(sums).astype(float)
            rows["cbsa_code"], rows["cbsa_title"] = code, members.cbsa_title.iloc[0]
            rows["county_fips5"] = ",".join(counties)
            rows["counties_in_state"], rows["counties_total"] = len(counties), len(members)
            frames.append(rows)
    out = pd.concat(frames, ignore_index=True)
    out["state_fips"] = state
    out["n_sim"], out["random_seed"], out["base_year"] = N_SIM, run["seed"], run["base_year"]
    out["aggregate_method"] = areas.RANGE_METHOD
    out["delineation"] = areas.DELINEATION_LABEL
    return out[LEAD + [c for c in out.columns if c not in LEAD]]


def states_on_file() -> list[str]:
    return sorted(p.stem.split("_s")[1] for p in OUTPUTS.glob("projections_s*.parquet"))


def build_combined() -> pd.DataFrame:
    """Whole metro areas across states, the sides added on a shared statewide draw.

    Covers every area whose member states are all on file. An area is left out,
    with a printed note, when its states' runs differ in seed, base year or
    years: the page gives no area total in that case either.
    """
    frames = []
    for code, sides in areas.cross_state_areas(states_on_file()).items():
        runs = {state: run_state(state) for state in sides}
        first = next(iter(runs.values()))
        if any((r["seed"], r["base_year"], r["years"]) != (first["seed"], first["base_year"], first["years"])
               for r in runs.values()):
            print(f"{code}: the states' runs differ in seed, base year or years; no combined range")
            continue
        members = areas.members(code)
        every = sorted(c for counties in sides.values() for c in counties)
        per_state = {state: {job[0]: job for job in _jobs(runs[state], counties)} for state, counties in sides.items()}
        for measure in areas.RANGE_MEASURES:
            if any(measure not in jobs for jobs in per_state.values()):
                continue
            totals, sums = {}, 0.0
            for state, counties in sides.items():
                _, weights, county_table, value = per_state[state][measure]
                totals[state] = areas.area_simulations(runs[state]["sims"], counties, weights)
                sums = sums + _median_sum(county_table, counties, value, f"Area {code}, state {state}, {measure}")
            total = areas.combine_state_sides(totals, {s: runs[s]["statewide_draws"] for s in sides})
            rows = areas.percentile_table(total, first["years"])
            rows.insert(0, "measure", measure)
            rows["county_median_sum"] = rows.year.map(sums).astype(float)
            rows["cbsa_code"], rows["cbsa_title"] = code, members.cbsa_title.iloc[0]
            rows["county_fips5"] = ",".join(every)
            rows["counties_total"] = len(members)
            rows["state_fips"] = ",".join(sorted(sides))
            rows["n_sim"], rows["random_seed"], rows["base_year"] = N_SIM, first["seed"], first["base_year"]
            frames.append(rows)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    out["aggregate_method"] = areas.COMBINED_METHOD
    out["delineation"] = areas.DELINEATION_LABEL
    return out[LEAD + [c for c in out.columns if c not in LEAD]]


def _matches(table: pd.DataFrame, target: Path) -> str:
    """"" when the table equals the file on disk, else the first line of the difference."""
    try:
        pd.testing.assert_frame_equal(_round_trip(table), pd.read_parquet(target), check_exact=True)
        return ""
    except (AssertionError, FileNotFoundError) as exc:
        return str(exc).splitlines()[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("states", nargs="+", help="two-digit state FIPS codes")
    parser.add_argument("--check", action="store_true", help="compare with the tables on file; write nothing")
    args = parser.parse_args()
    status = 0
    listed = [s.zfill(2) for s in args.states]
    for state in listed:
        table = build(state)
        target = OUTPUTS / f"metro_projection_s{state}.parquet"
        if args.check:
            difference = _matches(table, target)
            if difference:
                print(f"{state}: stored ranges DIFFER or are missing: {difference}")
                status = 1
            else:
                print(f"{state}: county forecast reproduced; stored ranges match ({table.cbsa_code.nunique()} areas)")
        else:
            table.to_parquet(target, index=False)
            print(f"{state}: county forecast reproduced exactly; wrote {target.name} "
                  f"({table.cbsa_code.nunique()} areas, {len(table)} rows)")

    crossing = areas.cross_state_areas(states_on_file())
    if any(state in sides for sides in crossing.values() for state in listed):
        combined = build_combined()
        target = OUTPUTS / areas.COMBINED_TABLE
        if combined.empty:
            print("combined: no area qualifies; nothing written")
        elif args.check:
            difference = _matches(combined, target)
            if difference:
                print(f"combined: stored ranges DIFFER or are missing: {difference}")
                status = 1
            else:
                print(f"combined: stored ranges match ({combined.cbsa_code.nunique()} areas across state lines)")
        else:
            combined.to_parquet(target, index=False)
            print(f"combined: wrote {target.name} ({combined.cbsa_code.nunique()} areas across state lines, "
                  f"{len(combined)} rows)")
    return status


if __name__ == "__main__":
    sys.exit(main())
