"""
skill_flows.py
Skill outlook, skill flows, a regional skills-at-risk ledger and a job-mix trend,
computed from the committed O*NET profile and the dashboard's occupation tables.

Every function here is pure (DataFrames in, DataFrames out) so the dashboard and
the tests share one implementation, and no derived skill table can drift from
the occupation tables it rests on.

What the numbers mean
---------------------
For a skill s, an occupation counts when O*NET rates s important in it
(Importance >= 3 of 5) on the "important" basis, or contributes its rating
intensity ((Importance-1)/4 x Level/7) on the "intensity" basis.

- Outlook: employment and annual openings in occupations that need s, from
  KDOL projections. Openings split into exits (leaving the labor force),
  transfers (leaving for another occupation) and change (growth, which can be
  negative); the three sum to openings.
- Ledger: the cohort model's county retirements, spread over occupations with
  the county's KDOL region exit mix, then counted against s. It is exposure:
  retiring workers in occupations where s matters. It is NOT a count of people
  who hold s and must never be added across skills.
- Trend: Kansas OEWS employment share in occupations that need s. It moves only
  when the job mix moves. It is not a measure of employer skill requests.

O*NET ratings are national and fixed at their rating date, so every figure is a
job-mix (composition) estimate. Skills changing inside an occupation need
posting data (the planned Lightcast layer).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

IMPORTANT = 3.0
FLOW_COLUMNS = ["base_emp", "proj_emp", "annual_openings", "annual_exits", "annual_transfers", "annual_change"]
SKILL_KEYS = ["skill_id", "skill_name", "skill_type", "skill_category"]
SOC_PATTERN = r"\d{2}-\d{4}"
TREND_START = 2021   # OEWS before 2019 uses SOC 2010; 2020 is not in the cache
MAJOR_GROUPS = {
    "11": "Management", "13": "Business and financial", "15": "Computer and mathematical",
    "17": "Architecture and engineering", "19": "Science", "21": "Community and social service",
    "23": "Legal", "25": "Education", "27": "Arts, media and sports", "29": "Healthcare practitioners",
    "31": "Healthcare support", "33": "Protective service", "35": "Food preparation and serving",
    "37": "Building and grounds", "39": "Personal care and service", "41": "Sales",
    "43": "Office and administrative support", "45": "Farming, fishing and forestry",
    "47": "Construction and extraction", "49": "Installation, maintenance and repair",
    "51": "Production", "53": "Transportation and material moving",
}


def soc_ratings(profile: pd.DataFrame) -> pd.DataFrame:
    """SOC 2018 x skill with importance, level, intensity and the important flag."""
    p = profile[profile.occupation_system.eq("soc_2018") & profile.skill_system.eq("onet_element")]
    wide = p.pivot_table(index=["occupation_code"] + SKILL_KEYS, columns="measure_id",
                         values="value", aggfunc="first").reset_index()
    wide = wide.rename(columns={"occupation_code": "soc_code"})
    wide["level"] = wide["level"].fillna(0.0)
    wide["intensity"] = ((wide.importance - 1) / 4).clip(0, 1) * (wide.level / 7).clip(0, 1)
    wide["important"] = wide.importance >= IMPORTANT
    return wide


def detailed(proj: pd.DataFrame) -> pd.DataFrame:
    """Detailed (six-digit) SOC rows of a KDOL projection table."""
    if proj is None or proj.empty:
        return pd.DataFrame(columns=["soc_code"] + FLOW_COLUMNS)
    mask = pd.to_numeric(proj.codelevel, errors="coerce").eq(6) & proj.soc_code.astype(str).str.fullmatch(SOC_PATTERN)
    return proj.loc[mask].copy()


def _weights(ratings: pd.DataFrame, basis: str) -> pd.Series:
    if basis == "important":
        return ratings.important.astype(float)
    if basis == "intensity":
        return ratings.intensity.astype(float)
    raise ValueError(f"unknown basis {basis!r}")


def coverage(ratings: pd.DataFrame, proj: pd.DataFrame, column: str = "annual_openings") -> dict:
    """Share of a projection table's total that falls in O*NET-rated occupations."""
    d = detailed(proj)
    total = float(d[column].sum())
    rated = d.soc_code.isin(set(ratings.soc_code))
    return {"total": total, "rated": float(d.loc[rated, column].sum()),
            "share": float(d.loc[rated, column].sum() / total) if total else np.nan,
            "n_occupations": int(len(d)), "n_rated": int(rated.sum()),
            "unrated": d.loc[~rated, ["soc_code", "occ_title", column]].sort_values(column, ascending=False)}


def skill_outlook(ratings: pd.DataFrame, proj: pd.DataFrame, basis: str = "important") -> pd.DataFrame:
    """Per skill: employment then and projected, change, and openings by source."""
    d = detailed(proj)
    j = ratings.merge(d[["soc_code"] + FLOW_COLUMNS], on="soc_code", how="inner")
    w = _weights(j, basis)
    for c in FLOW_COLUMNS:
        j[c] = j[c].astype(float) * w
    j["n_occupations"] = (w > 0).astype(int)
    out = j.groupby(SKILL_KEYS, as_index=False)[FLOW_COLUMNS + ["n_occupations"]].sum()
    out["pct_change"] = 100 * (out.proj_emp / out.base_emp.replace(0, np.nan) - 1)
    total_open = float(d.annual_openings.sum())
    out["share_of_openings"] = 100 * out.annual_openings / total_open if total_open else np.nan
    for c, name in (("annual_exits", "exit_share"), ("annual_transfers", "transfer_share")):
        out[name] = 100 * out[c] / out.annual_openings.replace(0, np.nan)
    total_base, total_proj = float(d.base_emp.sum()), float(d.proj_emp.sum())
    out["all_occupations_pct_change"] = 100 * (total_proj / total_base - 1) if total_base else np.nan
    out["basis"] = basis
    return out.sort_values("annual_openings", ascending=False).reset_index(drop=True)


def skill_group_flows(ratings: pd.DataFrame, proj: pd.DataFrame, skill_id: str,
                      basis: str = "important") -> pd.DataFrame:
    """For one skill: openings by SOC major group and source (for a flow diagram)."""
    d = detailed(proj)
    r = ratings[ratings.skill_id.eq(skill_id)]
    j = r.merge(d[["soc_code", "occ_title"] + FLOW_COLUMNS], on="soc_code", how="inner")
    w = _weights(j, basis)
    for c in FLOW_COLUMNS:
        j[c] = j[c].astype(float) * w
    j = j[w > 0]
    j["major_group"] = j.soc_code.str[:2].map(MAJOR_GROUPS).fillna("Other")
    return (j.groupby("major_group", as_index=False)[FLOW_COLUMNS].sum()
            .sort_values("annual_openings", ascending=False).reset_index(drop=True))


def skill_occupations(ratings: pd.DataFrame, proj: pd.DataFrame, skill_id: str,
                      basis: str = "important") -> pd.DataFrame:
    """Occupations behind a skill's totals, largest openings first."""
    d = detailed(proj)
    r = ratings[ratings.skill_id.eq(skill_id)]
    j = r.merge(d[["soc_code", "occ_title"] + FLOW_COLUMNS], on="soc_code", how="inner")
    j["weight"] = _weights(j, basis)
    j = j[j.weight > 0]
    return j[["soc_code", "occ_title", "importance", "level", "weight"] + FLOW_COLUMNS].sort_values(
        "annual_openings", ascending=False).reset_index(drop=True)


def region_lift(ratings: pd.DataFrame, regional: pd.DataFrame, column: str = "annual_openings",
                basis: str = "important") -> pd.DataFrame:
    """Region x skill: the region's share of `column` in occupations needing the skill,
    divided by the same share for all regions together. 1.0 = the state pattern."""
    d = detailed(regional)
    if d.empty:
        return pd.DataFrame()
    j = ratings.merge(d[["areaname", "soc_code", column]], on="soc_code", how="inner")
    j["v"] = j[column].astype(float) * _weights(j, basis)
    by = j.groupby(["areaname"] + SKILL_KEYS, as_index=False).v.sum()
    region_total = d.groupby("areaname")[column].sum()
    state_share = by.groupby("skill_id").v.sum() / float(d[column].sum())
    by["region_share"] = by.v / by.areaname.map(region_total)
    by["state_share"] = by.skill_id.map(state_share)
    by["lift"] = by.region_share / by.state_share.replace(0, np.nan)
    return by.rename(columns={"v": column})


def region_exit_mix(regional: pd.DataFrame, region_name: str) -> pd.DataFrame:
    """Each detailed occupation's share of the region's projected exits."""
    d = detailed(regional)
    d = d[d.areaname.eq(region_name)]
    total = float(d.annual_exits.sum())
    out = d[["soc_code", "occ_title", "annual_exits"]].copy()
    out["exit_share"] = out.annual_exits / total if total else np.nan
    return out


def county_retirements(projections: pd.DataFrame, county_fips3: str, start: int, end: int) -> float:
    rows = projections[projections.county_fips.astype(str).str.zfill(3).eq(str(county_fips3).zfill(3))
                       & projections.year.between(start, end)]
    return float(rows.retirements_p50.sum())


def county_ledger(ratings: pd.DataFrame, regional: pd.DataFrame, region_name: str,
                  retirements: float, basis: str = "important") -> pd.DataFrame:
    """Skills exposed to a county's retirements, using its KDOL region's exit mix."""
    mix = region_exit_mix(regional, region_name)
    if mix.empty or not retirements:
        return pd.DataFrame()
    j = ratings.merge(mix, on="soc_code", how="inner")
    j["exposure"] = retirements * j.exit_share * _weights(j, basis)
    j = j[j.exposure > 0]
    out = j.groupby(SKILL_KEYS, as_index=False).agg(exposure=("exposure", "sum"),
                                                     n_occupations=("soc_code", "nunique"))
    out["exposure_share"] = 100 * out.exposure / retirements
    out["retirements"] = retirements
    out["mix_coverage"] = float(mix.loc[mix.soc_code.isin(set(ratings.soc_code)), "exit_share"].sum())
    return out.sort_values("exposure", ascending=False).reset_index(drop=True)


def ledger_occupations(ratings: pd.DataFrame, regional: pd.DataFrame, region_name: str,
                       retirements: float, skill_id: str, basis: str = "important") -> pd.DataFrame:
    mix = region_exit_mix(regional, region_name)
    j = ratings[ratings.skill_id.eq(skill_id)].merge(mix, on="soc_code", how="inner")
    j["exposure"] = retirements * j.exit_share * _weights(j, basis)
    j = j[j.exposure > 0]
    return j[["soc_code", "occ_title", "importance", "level", "exit_share", "exposure"]].sort_values(
        "exposure", ascending=False).reset_index(drop=True)


def oews_trend(ratings: pd.DataFrame, oes: pd.DataFrame, start: int = TREND_START,
               basis: str = "important") -> pd.DataFrame:
    """Year x skill: share of Kansas OEWS employment in occupations needing the skill.

    Only detailed SOCs are used, and the denominator is all detailed employment
    that year, so the yearly O*NET coverage is reported alongside.
    """
    o = oes[oes.year.ge(start) & oes.occ_code.astype(str).str.fullmatch(SOC_PATTERN)
            & ~oes.occ_code.astype(str).str.endswith("0000")].copy()
    o["tot_emp"] = pd.to_numeric(o.tot_emp, errors="coerce")
    o = o.dropna(subset=["tot_emp"])
    total = o.groupby("year").tot_emp.sum()
    rated = o[o.occ_code.isin(set(ratings.soc_code))].groupby("year").tot_emp.sum()
    j = ratings.merge(o[["year", "occ_code", "tot_emp"]], left_on="soc_code", right_on="occ_code")
    j["v"] = j.tot_emp * _weights(j, basis)
    out = j.groupby(["year"] + SKILL_KEYS, as_index=False).v.sum().rename(columns={"v": "employment"})
    out["share"] = 100 * out.employment / out.year.map(total)
    out["coverage"] = 100 * out.year.map(rated / total)
    return out


def trend_change(trend: pd.DataFrame) -> pd.DataFrame:
    """First-to-last-year change in share, in percentage points, per skill."""
    if trend.empty:
        return pd.DataFrame()
    first, last = trend.year.min(), trend.year.max()
    a = trend[trend.year.eq(first)].set_index("skill_id")
    b = trend[trend.year.eq(last)].set_index("skill_id")
    out = b[SKILL_KEYS[1:] + ["employment", "share"]].copy()
    out["share_first"] = a.share
    out["change_pp"] = out.share - out.share_first
    out["first_year"], out["last_year"] = first, last
    return out.reset_index().sort_values("change_pp", ascending=False).reset_index(drop=True)
