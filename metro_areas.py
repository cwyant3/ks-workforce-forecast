"""Metropolitan statistical areas as whole-county groups, built from county tables on file.

Definition: OMB Bulletin No. 23-01 (July 21, 2023), read from the Census Bureau
delineation file tracked in ``crosswalks/cbsa_delineation_202307.csv``. These are
OMB areas, not BLS OEWS pay areas; the two happen to share the same Kansas
counties in the May 2025 OEWS vintage (tested).

Rules this module enforces:

* Counts are summed; rates are recomputed from summed counts, never averaged.
* A sum is published only when every included county has a value. A missing or
  suppressed county makes the sum unavailable, never a partial total.
* County forecast percentiles other than the median are never added. Adding
  county 10th and 90th percentiles overstates an area's range.
* An area with counties in a state that is not on file is shown for the
  counties on file only and is marked partial.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

CROSSWALKS = Path(__file__).parent / "crosswalks"
DELINEATION_FILE = CROSSWALKS / "cbsa_delineation_202307.csv"
TARGETS_FILE = CROSSWALKS / "metro_area_targets.csv"
DELINEATION_LABEL = "OMB Bulletin No. 23-01 (July 21, 2023)"
DELINEATION_SOURCE = "U.S. Census Bureau, CBSA delineation file List 1, July 2023"
METRO = "Metropolitan Statistical Area"
STATE_SHARE_METHOD = "option_a"  # sector_model: county takes a share of the state forecast


@lru_cache(maxsize=1)
def delineation() -> pd.DataFrame:
    """Every county row of the July 2023 delineation (metropolitan and micropolitan)."""
    return pd.read_csv(DELINEATION_FILE, dtype=str, encoding="utf-8").fillna("")


@lru_cache(maxsize=1)
def _targets() -> pd.DataFrame:
    return pd.read_csv(TARGETS_FILE, dtype=str, encoding="utf-8").fillna("")


def members(cbsa_code) -> pd.DataFrame:
    """All member counties of one area, in every state."""
    table = delineation()
    rows = table[table.cbsa_code.eq(str(cbsa_code)) & table.area_type.eq(METRO)]
    if rows.empty:
        raise KeyError(f"{cbsa_code} is not a metropolitan statistical area in the July 2023 delineation")
    return rows.sort_values("county_fips5").reset_index(drop=True)


def metro_areas_touching(state_fips) -> pd.DataFrame:
    """One row per metropolitan area with at least one county in the state."""
    state = str(state_fips).zfill(2)
    table = delineation()
    metro = table[table.area_type.eq(METRO)]
    codes = metro.loc[metro.state_fips.eq(state), "cbsa_code"].unique()
    listed = _targets()
    listed = listed[listed.state_fips.eq(state)].set_index("cbsa_code")
    rows = []
    for code in codes:
        area = metro[metro.cbsa_code.eq(code)]
        other = sorted(set(area.state_name[area.state_fips.ne(state)]))
        # A state with no entry in the target file shows every area that touches it.
        targeted = listed.targeted.get(code, "yes") == "yes" if not listed.empty else True
        rows.append(dict(cbsa_code=code, cbsa_title=area.cbsa_title.iloc[0],
                         counties_total=len(area), counties_in_state=int(area.state_fips.eq(state).sum()),
                         other_states=", ".join(other), targeted=targeted))
    out = pd.DataFrame(rows, columns=["cbsa_code", "cbsa_title", "counties_total", "counties_in_state",
                                      "other_states", "targeted"])
    return out.sort_values("cbsa_title").reset_index(drop=True)


@dataclass(frozen=True)
class AreaScope:
    """Which counties of an area are shown for a selected state, and what is left out."""
    cbsa_code: str
    title: str
    state_fips: str
    member_counties: tuple[str, ...]
    included: tuple[str, ...]

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(c for c in self.member_counties if c not in self.included)

    @property
    def complete(self) -> bool:
        return not self.missing

    @property
    def states(self) -> tuple[str, ...]:
        return tuple(sorted({c[:2] for c in self.included}))

    @property
    def cross_state(self) -> bool:
        return len(self.states) > 1

    def status(self, state_names=None) -> str:
        names = state_names or {}
        if self.complete and not self.cross_state:
            return "Complete: all member counties"
        if self.complete:
            return "Complete across " + " and ".join(names.get(s, s) for s in self.states)
        return (f"Partial: {len(self.included)} of {len(self.member_counties)} counties "
                f"({names.get(self.state_fips, self.state_fips)} only)")


def area_scope(cbsa_code, state_fips, states_on_file, whole_area=True) -> AreaScope:
    """Whole area when every member county's state is on file, else the selected state's counties."""
    state = str(state_fips).zfill(2)
    rows = members(cbsa_code)
    all_counties = tuple(rows.county_fips5)
    in_state = tuple(c for c in all_counties if c[:2] == state)
    if not in_state:
        raise ValueError(f"{cbsa_code} has no county in state {state}")
    on_file = {str(s).zfill(2) for s in states_on_file} | {state}
    use_all = whole_area and all(c[:2] in on_file for c in all_counties)
    return AreaScope(str(cbsa_code), rows.cbsa_title.iloc[0], state, all_counties,
                     all_counties if use_all else in_state)


# ── County tables ────────────────────────────────────────────────────────────

def county_rows(reader, stem, scope: AreaScope) -> pd.DataFrame:
    """Rows of ``{stem}_s{state}.parquet`` for the included counties, keyed by ``fips5``.

    ``reader(name)`` returns a DataFrame, empty when the file is absent. Per-state
    files can differ in their columns (IPEDS detail does), so columns are unioned.
    """
    frames, latest, absent = [], {}, []
    for state in scope.states:
        frame = reader(f"{stem}_s{state}.parquet")
        if frame is None or frame.empty:
            absent.append(state)
            continue
        frame = frame.copy()
        frame["fips5"] = state + frame.county_fips.astype(str).str.zfill(3).str[-3:]
        if "year" in frame:
            latest[state] = int(frame.year.max())
        frames.append(frame[frame.fips5.isin(scope.included)])
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    # The latest year of each state's whole table, and states with no table at all.
    out.attrs.update(latest_year=latest, states_absent=absent)
    return out


def flow_rows(reader, scope: AreaScope) -> pd.DataFrame:
    """County-to-county LODES rows whose workplace is an included county."""
    frames, latest, absent = [], {}, []
    for state in scope.states:
        frame = reader(f"lodes_s{state}.parquet")
        if frame is None or frame.empty:
            absent.append(state)
            continue
        latest[state] = int(frame.year.max())
        frames.append(frame[frame.w_county_fips.isin(scope.included)])
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    out.attrs.update(latest_year=latest, states_absent=absent)
    return out


def _complete_sum(rows, by, column, counties):
    """Sum ``column`` over counties within each ``by`` group; NaN unless every county has a value."""
    keys = [by] if isinstance(by, str) else list(by)
    if rows.duplicated(keys + ["fips5"]).any():
        raise ValueError(f"More than one {column} row for a county within {keys}")
    frame = rows.assign(_value=pd.to_numeric(rows[column], errors="coerce"))
    total = frame.groupby(by)._value.sum(min_count=1)
    present = (frame[frame._value.notna()].groupby(by).fips5.nunique()
               .reindex(total.index, fill_value=0))
    return total.where(present.eq(len(counties))), present


def _shared(rows, column):
    """A value every state's table agrees on, else None."""
    if column not in rows or rows[column].nunique(dropna=False) != 1:
        return None
    return rows[column].iloc[0]


def working_age_forecast(proj: pd.DataFrame, scope: AreaScope, value="p50") -> dict:
    """Sum of county median forecasts by year.

    States are combined only when their runs share a random seed and ACS base
    year, the same check ``metro_context.forecast_rows`` applies. Otherwise each
    state's counties are summed separately and no area total is given.
    """
    empty = dict(years=pd.DataFrame(), by_state=pd.DataFrame(), combinable=False, base_year=None,
                 reason="No forecast table is on file for these counties.", methods={})
    if proj.empty or value not in proj:
        return empty
    counties = list(scope.included)
    by_state = (proj.assign(state=proj.fips5.str[:2]).groupby(["year", "state"])[value]
                .sum(min_count=1).unstack("state"))
    present = proj[proj[value].notna()].groupby("year").fips5.nunique()
    whole = present.reindex(by_state.index).eq(len(counties))
    reason = ""
    if not whole.all():
        reason = "A member county has no forecast in at least one year."
    seed, base = _shared(proj, "random_seed"), _shared(proj, "base_year")
    if scope.cross_state and (seed is None or base is None):
        reason = "The states' forecast runs differ in random seed or base year, so they are not added together."
    total, _ = _complete_sum(proj, "year", value, counties)
    years = pd.DataFrame({"year": by_state.index, "value": total.reindex(by_state.index).values})
    methods = {}
    if "migration_method" in proj:
        methods = {s: sorted(g.migration_method.dropna().unique())
                   for s, g in proj.groupby(proj.fips5.str[:2])}
    return dict(years=years if not reason else pd.DataFrame(), by_state=by_state.reset_index(),
                combinable=not reason, reason=reason, methods=methods,
                base_year=None if base is None else int(base))


def base_population(proj: pd.DataFrame, scope: AreaScope) -> float | None:
    """Sum of the ACS base-year working-age counts behind the forecasts."""
    if proj.empty or "workforce_base" not in proj:
        return None
    base = proj.drop_duplicates("fips5").set_index("fips5").workforce_base
    base = pd.to_numeric(base.reindex(list(scope.included)), errors="coerce")
    return None if base.isna().any() else float(base.sum())


def participation_observed(part: pd.DataFrame, scope: AreaScope) -> dict | None:
    """Latest ACS year every included county reports; the rate is recomputed from summed counts."""
    needed = {"year", "working_age_pop", "effective_labor_force"}
    if part.empty or not needed.issubset(part):
        return None
    counties = list(scope.included)
    covered = part.groupby("year").fips5.nunique()
    years = covered[covered.eq(len(counties))].index
    if len(years) == 0:
        return None
    year = int(max(years))
    rows = part[part.year.eq(year)]
    out = dict(year=year)
    for column in ("working_age_pop", "effective_labor_force",
                   "acs_civilian_labor_force_18_64", "acs_lf_status_pop_18_64"):
        if column in rows:
            total, _ = _complete_sum(rows.assign(_all=0), "_all", column, counties)
            out[column] = None if total.isna().all() else float(total.iloc[0])
        else:
            out[column] = None
    labor, status = out["acs_civilian_labor_force_18_64"], out["acs_lf_status_pop_18_64"]
    out["participation_rate_pct"] = 100 * labor / status if labor is not None and status else None
    return out


def labor_force(laus: pd.DataFrame, scope: AreaScope) -> pd.DataFrame:
    """Annual LAUS counts summed; unemployment rate = unemployed / labor force, from the sums."""
    columns = ["year", "labor_force", "employed", "unemployed", "unemployment_rate"]
    if laus.empty or not {"year", "labor_force", "employed", "unemployed"}.issubset(laus):
        return pd.DataFrame(columns=columns)
    counties = list(scope.included)
    out = {}
    for column in ("labor_force", "employed", "unemployed"):
        out[column], _ = _complete_sum(laus, "year", column, counties)
    table = pd.DataFrame(out).dropna(how="any").reset_index()
    table["unemployment_rate"] = 100 * table.unemployed / table.labor_force
    return table[columns]


def sector_jobs(sectors: pd.DataFrame, scope: AreaScope) -> dict:
    """Sector job forecasts summed across counties, with baseline coverage.

    ``emp_base`` is missing where BLS withheld the county's sector baseline. The
    observed baseline for the area is given only when every county has one. The
    forecast still has a value for every county, because the sector model gives
    counties without usable local data a share of the state forecast; the count
    of such counties is reported so the sum is not read as locally measured.
    """
    empty = dict(years=pd.DataFrame(), summary=pd.DataFrame(), base_year=None, reason="No sector table is on file.")
    if sectors.empty or not {"sector", "year", "emp_proj"}.issubset(sectors):
        return empty
    counties = list(scope.included)
    base_year = _shared(sectors, "base_year")
    if base_year is None:
        return dict(empty, reason="The states' sector forecasts start from different baseline years, so they are not added together.")
    forecast, present = _complete_sum(sectors, ["sector", "year"], "emp_proj", counties)
    years = pd.DataFrame({"jobs": forecast, "counties_with_forecast": present}).reset_index()
    one = sectors.sort_values("year").drop_duplicates(["sector", "fips5"])
    rows = []
    for sector, group in one.groupby("sector"):
        base = pd.to_numeric(group.emp_base, errors="coerce") if "emp_base" in group else pd.Series(dtype=float)
        withheld = len(counties) - int(base.notna().sum())
        shared = int(group.method.eq(STATE_SHARE_METHOD).sum()) if "method" in group else 0
        rows.append(dict(sector=sector, counties=len(counties), baseline_counties_withheld=withheld,
                         baseline_jobs=float(base.sum()) if withheld == 0 else float("nan"),
                         state_share_counties=shared))
    return dict(years=years, summary=pd.DataFrame(rows), base_year=int(base_year), reason="")


def _award_level(label) -> str:
    """Name an award level the same way in every state's table.

    Some stored state tables carry raw IPEDS codes as ``level_18`` where others
    carry the name ``fetch_ipeds.CREDENTIAL_LEVELS`` gives that code. Without
    this, one award level would appear twice in a cross-state area.
    """
    from fetch_ipeds import CREDENTIAL_LEVELS
    text = str(label)
    code = text[6:] if text.startswith("level_") else ""
    return CREDENTIAL_LEVELS.get(int(code), text) if code.isdigit() else text


def training_awards(ipeds: pd.DataFrame, scope: AreaScope) -> dict | None:
    """IPEDS completions for institutions located in the included counties.

    Uses the latest collection year present for every included state, so a
    cross-state area never mixes years. A county with no institution is a true
    zero; a state with no IPEDS table makes the result unavailable.
    """
    if ipeds.empty or not {"year", "completions", "institution_name"}.issubset(ipeds):
        return None
    if ipeds.attrs.get("states_absent"):
        return None
    latest = ipeds.attrs.get("latest_year") or ipeds.groupby(ipeds.fips5.str[:2]).year.max().to_dict()
    year = int(min(latest.values()))
    rows = ipeds[ipeds.year.eq(year)].copy()
    rows["completions"] = pd.to_numeric(rows.completions, errors="coerce").fillna(0)
    sector = rows.sector.fillna("") if "sector" in rows else pd.Series("", index=rows.index)
    rows["field_group"] = sector.where(sector.ne(""), "Other fields")
    level = rows.credential_level if "credential_level" in rows else pd.Series("not reported", index=rows.index)
    level = level.map(_award_level)
    keys = ["unitid", "institution_name", "fips5"] if "unitid" in rows else ["institution_name", "fips5"]
    return dict(
        year=year, total=float(rows.completions.sum()),
        latest_by_state={s: int(y) for s, y in latest.items()},
        institutions=int(rows.groupby(keys).ngroups),
        by_field=rows.groupby("field_group").completions.sum().sort_values(ascending=False),
        by_level=rows.assign(level=level).groupby("level").completions.sum().sort_values(ascending=False),
        by_institution=(rows.groupby(keys, as_index=False).completions.sum()
                        .sort_values(["completions", "institution_name"], ascending=[False, True])
                        .reset_index(drop=True)),
    )


def commuting(lodes: pd.DataFrame, scope: AreaScope) -> dict | None:
    """Jobs located in the included counties, by where the workers live.

    The per-state LODES tables may hold only workers who live in the workplace's
    own state. ``home_states`` reports what the table actually contains, and
    ``crosses_state_lines`` is False when no flow between two states is on file;
    the caller must then say that state-line commuters are not counted.
    """
    if lodes.empty or not {"w_county_fips", "h_county_fips", "jobs", "year"}.issubset(lodes):
        return None
    counties = set(scope.included)
    flows = lodes[lodes.w_county_fips.isin(counties)]
    if flows.empty:
        return None
    if lodes.attrs.get("states_absent"):
        return None
    latest = lodes.attrs.get("latest_year") or flows.groupby(flows.w_county_fips.str[:2]).year.max().to_dict()
    year = int(min(latest.values()))
    flows = flows[flows.year.eq(year)]
    if set(flows.w_county_fips) != counties:
        return None
    inside = flows.h_county_fips.isin(counties)
    outside = (flows[~inside].groupby("h_county_fips", as_index=False).jobs.sum()
               .sort_values(["jobs", "h_county_fips"], ascending=[False, True]).reset_index(drop=True))
    by_side = []
    for state, group in flows.groupby(flows.w_county_fips.str[:2]):
        local = group.h_county_fips.isin(counties)
        by_side.append(dict(state=state, jobs=int(group.jobs.sum()),
                            held_by_area_residents=int(group.loc[local, "jobs"].sum())))
    total = int(flows.jobs.sum())
    crosses = bool((flows.w_county_fips.str[:2] != flows.h_county_fips.str[:2]).any())
    return dict(year=year, jobs=total, held_by_area_residents=int(flows.loc[inside, "jobs"].sum()),
                outside_origins=outside, by_side=pd.DataFrame(by_side),
                home_states=sorted(set(flows.h_county_fips.str[:2])), crosses_state_lines=crosses)


# ── Change within an area ────────────────────────────────────────────────────

COUNTY_CHANGE_COLUMNS = ["fips5", "county_name", "state_fips", "central_outlying", "base", "last", "low", "high",
                         "change", "change_pct", "low_pct", "high_pct", "share_base", "share_last"]


def county_change(proj: pd.DataFrame, scope: AreaScope) -> pd.DataFrame:
    """One row per county on the page: ACS base, last-year median and that county's own 80% range.

    ``low`` and ``high`` are the county's 10th and 90th percentiles for the last
    forecast year. They are valid one county at a time and are never added.
    Shares are of the counties on the page. Empty unless every county has all
    four values, so a table with a gap is not ranked as if it were complete.
    """
    empty = pd.DataFrame(columns=COUNTY_CHANGE_COLUMNS)
    if proj.empty or not {"fips5", "year", "p10", "p50", "p90", "workforce_base"}.issubset(proj):
        return empty
    last_year = int(proj.year.max())
    rows = proj[proj.year.eq(last_year)].drop_duplicates("fips5").set_index("fips5").reindex(list(scope.included))
    values = rows[["workforce_base", "p10", "p50", "p90"]].apply(pd.to_numeric, errors="coerce")
    if values.isna().any().any() or (values.workforce_base <= 0).any():
        return empty
    info = members(scope.cbsa_code).set_index("county_fips5").reindex(list(scope.included))
    out = pd.DataFrame({"fips5": list(scope.included), "county_name": info.county_name.values,
                        "state_fips": info.state_fips.values, "central_outlying": info.central_outlying.values,
                        "base": values.workforce_base.values, "last": values.p50.values,
                        "low": values.p10.values, "high": values.p90.values})
    out["change"] = out["last"] - out.base
    for name, column in (("change_pct", "last"), ("low_pct", "low"), ("high_pct", "high")):
        out[name] = 100 * (out[column] / out.base - 1)
    out["share_base"] = 100 * out.base / out.base.sum()
    out["share_last"] = 100 * out["last"] / out["last"].sum()
    out = out[COUNTY_CHANGE_COLUMNS]
    out.attrs["last_year"] = last_year
    return out


def group_change(counties: pd.DataFrame, by: str) -> pd.DataFrame:
    """Counties added up by a label (state, or central and outlying): medians only, no range."""
    columns = [by, "counties", "base", "last", "change", "change_pct", "share_base", "share_last"]
    if counties.empty:
        return pd.DataFrame(columns=columns)
    out = counties.groupby(by, sort=True).agg(counties=("fips5", "size"), base=("base", "sum"),
                                             last=("last", "sum")).reset_index()
    out["change"] = out["last"] - out.base
    out["change_pct"] = 100 * (out["last"] / out.base - 1)
    out["share_base"] = 100 * out.base / out.base.sum()
    out["share_last"] = 100 * out["last"] / out["last"].sum()
    return out[columns]


def side_scope(scope: AreaScope, state_fips) -> AreaScope:
    """The counties on the page that belong to one state, as a scope of their own."""
    state = str(state_fips).zfill(2)
    counties = tuple(c for c in scope.included if c[:2] == state)
    if not counties:
        raise ValueError(f"No county of state {state} is on this page")
    return AreaScope(scope.cbsa_code, scope.title, state, scope.member_counties, counties)


def side_ranges(reader, scope: AreaScope, measure: str, county_table: pd.DataFrame) -> dict:
    """State -> stored range for that state's side of a cross-state page; {} for a one-state page."""
    out = {}
    if not scope.cross_state or county_table.empty:
        return out
    for state in scope.states:
        rows = county_table[county_table.fips5.str[:2].eq(state)]
        band, _ = area_range(reader, side_scope(scope, state), measure, rows)
        if band is not None:
            out[state] = band
    return out


# ── Ranges from simulations ──────────────────────────────────────────────────
# A group of counties in ONE state gets a correct range by adding the counties'
# simulated paths draw by draw: every county in a state run shares the statewide
# migration draw, so the sum carries the modelled correlation.
#
# A whole area that spans two or more state runs is added on a SHARED statewide
# draw (Chris, 2026-11-29: "Yes, shared shift"): each state's side is ordered by
# that state's own statewide draw and the sides are added in that order, so a
# decade of high migration in one state meets one in the other. County-level
# variation stays unrelated across the state line. No state's forecast changes.

RANGE_PERCENTILES = (5, 10, 25, 50, 75, 90, 95)
RANGE_MEASURES = {"working_age": ("projections", "p50"), "participating": ("projections_effective", "eff_p50")}
RANGE_METHOD = "percentile_of_aggregate_simulations"
COMBINED_TABLE = "metro_projection_combined.parquet"
COMBINED_METHOD = "shared_statewide_shift"


def state_area_groups(state_fips) -> dict[str, tuple[str, ...]]:
    """CBSA code -> this state's member counties (five-digit), for every metro area touching it."""
    state = str(state_fips).zfill(2)
    table = delineation()
    rows = table[table.area_type.eq(METRO) & table.state_fips.eq(state)]
    return {code: tuple(sorted(group.county_fips5)) for code, group in rows.groupby("cbsa_code")}


def cross_state_areas(states_on_file) -> dict[str, dict[str, tuple[str, ...]]]:
    """CBSA code -> {state: member counties} for metro areas spanning states that are all on file."""
    on_file = {str(s).zfill(2) for s in states_on_file}
    table = delineation()
    out = {}
    for code, group in table[table.area_type.eq(METRO)].groupby("cbsa_code"):
        states = sorted(set(group.state_fips))
        if len(states) > 1 and set(states) <= on_file:
            out[code] = {s: tuple(sorted(group.county_fips5[group.state_fips.eq(s)])) for s in states}
    return out


def area_simulations(county_sims: dict, counties, weights=None):
    """The summed (optionally weighted) simulations of counties from ONE run: array (n_sim, n_years)."""
    missing = [c for c in counties if c not in county_sims]
    if missing:
        raise KeyError(f"No simulations for counties: {missing}")
    if weights is not None and any(pd.isna(weights.get(c)) for c in counties):
        raise ValueError("A county has no weight; a weighted area range cannot be built")
    return sum(county_sims[c] * (1.0 if weights is None else float(weights[c])) for c in counties)


def percentile_table(total, years) -> pd.DataFrame:
    """Percentiles and mean by year of simulated totals, array (n_sim, n_years)."""
    import numpy as np
    if total.shape[1] != len(years):
        raise ValueError("Simulation years do not match the forecast years")
    out = pd.DataFrame({"year": list(years)})
    for p in RANGE_PERCENTILES:
        out[f"p{p}"] = np.percentile(total, p, axis=0)
    out["mean"] = total.mean(axis=0)
    return out


def simulate_area_percentiles(county_sims: dict, counties, years, weights=None) -> pd.DataFrame:
    """Percentiles by year of the summed (optionally weighted) county simulations.

    ``county_sims`` maps five-digit county FIPS to an array (n_sim, n_years).
    Every listed county must be present and from the same run.
    """
    return percentile_table(area_simulations(county_sims, counties, weights), years)


def combine_state_sides(sides: dict, statewide_draws: dict):
    """Add each state's side of an area on a shared statewide draw: array (n_sim, n_years).

    ``sides`` maps state -> that state's summed simulations for the area;
    ``statewide_draws`` maps state -> the run's statewide draw, one per
    simulation. Each side is put in the order of its own state's draw and the
    sides are added in that order, so the simulation with the r-th lowest
    statewide draw in one state meets the r-th lowest in the others. Everything
    else in a simulation (county differences, year-to-year noise) stays with its
    own draw and is unrelated across states.
    """
    import numpy as np
    if len(sides) < 2 or set(sides) != set(statewide_draws):
        raise ValueError("Combining needs two or more states, each with its statewide draws")
    shapes = {np.asarray(v).shape for v in sides.values()}
    if len(shapes) != 1:
        raise ValueError("The states' simulations differ in number or years")
    total = None
    for state in sorted(sides):
        draws = np.asarray(statewide_draws[state], dtype=float)
        side = np.asarray(sides[state], dtype=float)
        if draws.shape != (side.shape[0],):
            raise ValueError(f"State {state}: one statewide draw is needed per simulation")
        ordered = side[np.argsort(draws, kind="stable")]
        total = ordered if total is None else total + ordered
    return total


def area_range(reader, scope: AreaScope, measure: str, county_table: pd.DataFrame):
    """(range table, "") for the counties on the page, or (None, reason).

    One state's counties use that state's stored table. A whole area across
    states uses the combined table, built on a shared statewide draw. Either
    way the stored row must cover exactly the page's counties and its recorded
    sum of county medians must equal the sum from the county table now on file,
    so a range built from an earlier forecast is never drawn over a newer one.
    """
    value = RANGE_MEASURES[measure][1]
    if scope.cross_state:
        table = reader(COMBINED_TABLE)
        if table is None or table.empty:
            return None, "No combined range is on file for areas that cross a state line."
    else:
        table = reader(f"metro_projection_s{scope.states[0]}.parquet")
        if table is None or table.empty:
            return None, "No simulated range is on file for this state."
    rows = table[table.cbsa_code.eq(scope.cbsa_code) & table.measure.eq(measure)].sort_values("year")
    if rows.empty or rows.county_fips5.iloc[0] != ",".join(sorted(scope.included)):
        return None, "No simulated range is on file for exactly these counties."
    if county_table.empty or value not in county_table:
        return None, "The county forecast table is not on file."
    current, _ = _complete_sum(county_table, "year", value, list(scope.included))
    stored = rows.set_index("year").county_median_sum
    current = current.reindex(stored.index)
    if current.isna().any() or not ((current - stored).abs() <= 1e-9 * stored.abs().clip(lower=1)).all():
        return None, "The stored range was built from an earlier county forecast and is not shown."
    columns = ["year"] + [f"p{p}" for p in RANGE_PERCENTILES] + ["mean"]
    return rows[columns].reset_index(drop=True), ""
