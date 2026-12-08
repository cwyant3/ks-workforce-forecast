"""
skill_profile.py
Build the committed O*NET skill tables from the O*NET cache.

Run after ``fetch_onet.py``:

    python skill_profile.py [--oes-cache DIR]

Writes to ``data/outputs/``:

- ``occupation_skill_profile.parquet``: the long skill table shared with the
  planned Lightcast layer (``skill_system`` = ``onet_element`` now, ``lightcast``
  later). Two kinds of rows:
    * ``occupation_system = "onet_soc_2019"``: native O*NET occupations (all
      five rated domains), used by the profile page, matcher and ladder;
    * ``occupation_system = "soc_2018"``: six-digit SOC rollups (skills and
      knowledge), used for every join to KDOL, OEWS and the CIP crosswalk.
  Rollup rule: the ``.00`` code's ratings where it is rated, otherwise the mean
  of the rated specialty codes. Averaging the ``.00`` code with its specialties
  would erase distinct occupations such as Robotics Technicians.
- ``onet_occupations.parquet``, ``onet_technology.parquet`` (software 31.0
  plus tools 30.2), ``onet_related.parquet``, ``onet_titles.parquet``.
- ``oews_pay_percentiles_s20.parquet``: Kansas statewide OEWS annual pay
  percentiles for the ladder's pay band, read from the OEWS all-states cache.

Weights use fixed scales so Levels stay comparable across occupations:
``weight_normalized`` = (Importance - 1) / 4, or Level / 7. Level is set to 0
where O*NET marks it Not Relevant (Importance too low to rate a level).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import fetch_onet

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "data" / "outputs"
OES_CACHE = BASE_DIR / "data" / "oes_cache"
PROFILE_FILE = "occupation_skill_profile.parquet"
ROLLUP_TYPES = ("essential_skill", "transferable_skill", "knowledge")
IMPORTANT = 3.0
SCALE = {"importance": (1.0, 5.0), "level": (0.0, 7.0)}

# Content-model groups (O*NET 31.0 content_model_reference). Longest prefix wins.
CATEGORIES = {
    "2.A.1": "Foundational Areas", "2.A.2": "Ways of Working",
    "2.B.1": "Social Skills", "2.B.2": "Complex Problem Solving Skills", "2.B.3": "Technical Skills",
    "2.B.4": "Systems Skills", "2.B.5": "Resource Management Skills",
    "2.C.1": "Business and Management", "2.C.2": "Manufacturing and Production",
    "2.C.3": "Engineering and Technology", "2.C.4": "Mathematics and Science", "2.C.5": "Health Services",
    "2.C.6": "Education and Training", "2.C.7": "Arts and Humanities", "2.C.8": "Law and Public Safety",
    "2.C.9": "Communications", "2.C.10": "Transportation",
    "1.A.1": "Cognitive Abilities", "1.A.2": "Psychomotor Abilities", "1.A.3": "Physical Abilities",
    "1.A.4": "Sensory Abilities",
    "4.A.1": "Information Input", "4.A.2": "Mental Processes", "4.A.3": "Work Output",
    "4.A.4": "Interacting with Others",
}
TYPE_LABELS = {"essential_skill": "Essential skill", "transferable_skill": "Transferable skill",
               "knowledge": "Knowledge", "ability": "Ability", "work_activity": "Work activity"}


def category(element_id: str) -> str:
    parts = element_id.split(".")
    for n in range(len(parts), 0, -1):
        hit = CATEGORIES.get(".".join(parts[:n]))
        if hit:
            return hit
    return ""


def wide_ratings(ratings: pd.DataFrame) -> pd.DataFrame:
    """One row per O*NET occupation and element with Importance and Level side by side."""
    keys = ["onet_code", "skill_type", "element_id", "element_name"]
    im = ratings[ratings.scale_id.eq("IM")]
    lv = ratings[ratings.scale_id.eq("LV")]
    wide = im[keys + ["value", "recommend_suppress", "rating_date", "domain_source"]].rename(
        columns={"value": "importance", "recommend_suppress": "suppress_im"}).merge(
        lv[keys + ["value", "recommend_suppress", "not_relevant"]].rename(
            columns={"value": "level", "recommend_suppress": "suppress_lv"}),
        on=keys, how="outer", validate="one_to_one")
    wide["not_relevant"] = wide.not_relevant.eq("Y")
    wide.loc[wide.not_relevant, "level"] = 0.0
    wide["low_precision"] = wide.suppress_im.eq("Y") | wide.suppress_lv.eq("Y")
    # "Mathematics" is both an Essential Skill and a Knowledge area: keep names distinct.
    clash = wide.skill_type.eq("knowledge") & wide.element_name.isin(
        set(wide.loc[wide.skill_type.ne("knowledge"), "element_name"]))
    wide.loc[clash, "element_name"] = wide.loc[clash, "element_name"] + " (knowledge)"
    wide["skill_category"] = wide.element_id.map(category)
    return wide.drop(columns=["suppress_im", "suppress_lv"])


def rollup_to_soc(wide: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """SOC 2018 rows: the .00 code where rated, else the mean of rated specialty codes."""
    w = wide[wide.skill_type.isin(ROLLUP_TYPES)].merge(
        crosswalk[["onet_code", "soc_code", "soc_title"]], on="onet_code", how="inner")
    rated_base = set(w.loc[w.onet_code.str.endswith(".00"), "soc_code"])
    use = w[w.onet_code.str.endswith(".00") | ~w.soc_code.isin(rated_base)]
    keys = ["soc_code", "soc_title", "skill_type", "skill_category", "element_id", "element_name"]
    out = use.groupby(keys, as_index=False).agg(
        importance=("importance", "mean"), level=("level", "mean"),
        low_precision=("low_precision", "max"), not_relevant=("not_relevant", "min"),
        rating_date=("rating_date", "max"), source_occupation_count=("onet_code", "nunique"),
        domain_source=("domain_source", "first"))
    out["quality_note"] = np.where(out.soc_code.isin(rated_base), "O*NET .00 occupation ratings",
                                   "mean of rated O*NET specialty occupations")
    return out


def _rating_period(dates: pd.Series) -> tuple[pd.Series, pd.Series]:
    parsed = pd.to_datetime(dates, format="%m/%Y", errors="coerce")
    end = parsed + pd.offsets.MonthEnd(0)
    return parsed.dt.strftime("%Y-%m-%d").fillna(""), end.dt.strftime("%Y-%m-%d").fillna("")


def to_long(frame: pd.DataFrame, *, occupation_system: str, code_col: str, title_col: str,
            count: pd.Series | int) -> pd.DataFrame:
    rows = []
    start, end = _rating_period(frame.rating_date)
    for measure, (lo, hi) in SCALE.items():
        value = frame[measure]
        rows.append(pd.DataFrame({
            "occupation_system": occupation_system,
            "occupation_code": frame[code_col].values,
            "occupation_title": frame[title_col].values,
            "source_occupation_count": count.values if isinstance(count, pd.Series) else count,
            "skill_system": "onet_element",
            "skill_id": frame.element_id.values,
            "skill_name": frame.element_name.values,
            "skill_type": frame.skill_type.values,
            "skill_category": frame.skill_category.values,
            "taxonomy_version": fetch_onet.ONET_RELEASE,
            "measure_id": measure,
            "value": value.values,
            "unit": "O*NET importance (1-5)" if measure == "importance" else "O*NET level (0-7)",
            "weight_normalized": ((value - lo) / (hi - lo)).clip(0, 1).values,
            "low_precision": frame.low_precision.values,
            "not_relevant": frame.not_relevant.values,
            "geography_type": "nation", "geography_id": "US",
            "period_start": start.values, "period_end": end.values,
            "source_id": "onet", "release_id": fetch_onet.ONET_RELEASE,
            "method_type": np.where(frame.domain_source.str.startswith("Analyst"), "analyst rating",
                                    "incumbent/expert survey"),
            "quality_note": frame.quality_note.values if "quality_note" in frame else "",
            "availability_status": np.where(value.notna(), "published", "not_reported"),
        }))
    return pd.concat(rows, ignore_index=True)


def build_profile(ratings: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    wide = wide_ratings(ratings)
    titles = crosswalk.set_index("onet_code").onet_title
    detail = wide.assign(onet_title=wide.onet_code.map(titles).fillna(""), quality_note="")
    detail_long = to_long(detail, occupation_system="onet_soc_2019", code_col="onet_code",
                          title_col="onet_title", count=1)
    soc = rollup_to_soc(wide, crosswalk)
    soc_long = to_long(soc, occupation_system="soc_2018", code_col="soc_code", title_col="soc_title",
                       count=soc.source_occupation_count)
    return pd.concat([detail_long, soc_long], ignore_index=True)


def validate_profile(profile: pd.DataFrame) -> list[str]:
    """Contract checks: unique identities, scale ranges, 0-1 weights, valid codes."""
    errors = []
    key = ["occupation_system", "occupation_code", "skill_system", "skill_id", "measure_id",
           "geography_id", "release_id"]
    if profile.duplicated(key).any():
        errors.append(f"{int(profile.duplicated(key).sum())} duplicate profile identities")
    for measure, (lo, hi) in SCALE.items():
        v = profile.loc[profile.measure_id.eq(measure), "value"].dropna()
        if ((v < lo) | (v > hi)).any():
            errors.append(f"{measure} outside {lo}-{hi}")
    w = profile.weight_normalized.dropna()
    if ((w < 0) | (w > 1)).any():
        errors.append("weight_normalized outside 0-1")
    pub = profile.availability_status.eq("published")
    if profile.loc[pub, "value"].isna().any() or not np.isfinite(profile.loc[pub, "value"]).all():
        errors.append("published rows without a finite value")
    soc = profile[profile.occupation_system.eq("soc_2018")]
    if not soc.occupation_code.str.fullmatch(r"\d{2}-\d{4}").all():
        errors.append("malformed SOC 2018 code")
    det = profile[profile.occupation_system.eq("onet_soc_2019")]
    if not det.occupation_code.str.fullmatch(r"\d{2}-\d{4}\.\d{2}").all():
        errors.append("malformed O*NET-SOC code")
    return errors


def build_occupations(occupations: pd.DataFrame, ratings: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    rated = ratings[ratings.skill_type.isin(ROLLUP_TYPES)]
    last = (pd.to_datetime(rated.rating_date, format="%m/%Y", errors="coerce")
            .groupby(rated.onet_code).max().dt.strftime("%m/%Y"))
    out = occupations.merge(crosswalk[["onet_code", "soc_code", "soc_title"]], on="onet_code", how="left")
    out["rated"] = out.onet_code.isin(set(rated.onet_code))
    out["rating_date"] = out.onet_code.map(last).fillna("")
    out["is_base"] = out.onet_code.str.endswith(".00")
    return out[["onet_code", "onet_title", "description", "soc_code", "soc_title", "job_zone",
                "rated", "rating_date", "is_base", "release_id"]]


def build_technology(software: pd.DataFrame, tools: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    tech = pd.concat([software, tools], ignore_index=True)
    tech = tech.merge(crosswalk[["onet_code", "soc_code"]], on="onet_code", how="left")
    tech["skill_system"] = "onet_technology"
    tech["hot_technology"] = tech.hot_technology.eq("Y")
    tech["in_demand"] = tech.in_demand.eq("Y")
    return tech[["onet_code", "soc_code", "skill_system", "skill_type", "example", "class_id",
                 "class_name", "hot_technology", "in_demand", "release_id"]].drop_duplicates(
        ["onet_code", "skill_type", "example"]).reset_index(drop=True)


def kansas_pay_percentiles(oes_cache: Path, year: int | None = None) -> pd.DataFrame:
    """Kansas statewide OEWS annual pay percentiles (detailed SOCs) from the all-states cache."""
    files = sorted(oes_cache.glob("oes_allstates_[0-9][0-9][0-9][0-9].parquet"))
    if year is not None:
        files = [f for f in files if f.stem.endswith(str(year))]
    if not files:
        return pd.DataFrame()
    path = files[-1]
    d = pd.read_parquet(path)
    d = d[d.area.astype(str).str.zfill(2).eq("20") & d.o_group.eq("detailed")]
    cols = ["tot_emp", "a_pct10", "a_pct25", "a_median", "a_pct75", "a_pct90"]
    out = d[["occ_code", "occ_title"] + cols].copy()
    for c in cols:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    out.insert(0, "year", int(path.stem[-4:]))
    out.insert(0, "state_fips", "20")
    return out.rename(columns={"occ_code": "soc_code", "occ_title": "soc_title"}).reset_index(drop=True)


def build_all(output_dir: Path = OUTPUT_DIR, oes_cache: Path = OES_CACHE) -> dict[str, pd.DataFrame]:
    ratings = pd.read_parquet(fetch_onet.cache_path("ratings"))
    occupations = pd.read_parquet(fetch_onet.cache_path("occupations"))
    software = pd.read_parquet(fetch_onet.cache_path("software"))
    related = pd.read_parquet(fetch_onet.cache_path("related"))
    titles = pd.read_parquet(fetch_onet.cache_path("titles"))
    crosswalk = fetch_onet.load_crosswalk()
    profile = build_profile(ratings, crosswalk)
    errors = validate_profile(profile)
    if errors:
        raise ValueError("occupation_skill_profile failed validation: " + "; ".join(errors))
    tables = {
        PROFILE_FILE: profile,
        "onet_occupations.parquet": build_occupations(occupations, ratings, crosswalk),
        "onet_technology.parquet": build_technology(software, fetch_onet.load_tools(), crosswalk),
        "onet_related.parquet": related,
        "onet_titles.parquet": titles,
    }
    pay = kansas_pay_percentiles(oes_cache)
    if not pay.empty:
        tables["oews_pay_percentiles_s20.parquet"] = pay
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_parquet(output_dir / name, index=False)
    return tables


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the committed O*NET skill tables.")
    ap.add_argument("--oes-cache", type=Path, default=OES_CACHE,
                    help="folder holding oes_allstates_YYYY.parquet (default: data/oes_cache)")
    args = ap.parse_args()
    for name, frame in build_all(oes_cache=args.oes_cache).items():
        print(f"[skills] {name}: {len(frame):,} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
