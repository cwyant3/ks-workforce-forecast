"""O*NET skills layer: fetch parsing, profile contract, flows, ledger, trend, matcher and ladder."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import fetch_onet
import skill_flows as sf
import skill_profile as sp
import skill_tools as stl

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "outputs"


# ── Small synthetic O*NET release ────────────────────────────────────────────
def _rated_csv(rows):
    head = ("O*NET-SOC Code,Title,Element ID,Element Name,Scale ID,Scale Name,Data Value,N,Standard Error,"
            "Lower CI Bound,Upper CI Bound,Recommend Suppress,Not Relevant,Date,Domain Source\n")
    body = "".join(f"{c},T,{eid},{name},{scale},S,{v},10,0.1,0,0,{sup},{nr},08/2024,Analyst\n"
                   for c, eid, name, scale, v, sup, nr in rows)
    return head + body


def _release_zip(release="31.0", readme=True):
    skills = _rated_csv([
        ("11-1111.00", "2.A.1.a", "Reading Comprehension", "IM", 4.0, "N", ""),
        ("11-1111.00", "2.A.1.a", "Reading Comprehension", "LV", 4.0, "N", "N"),
        ("11-1111.01", "2.A.1.a", "Reading Comprehension", "IM", 2.0, "N", ""),
        ("11-1111.01", "2.A.1.a", "Reading Comprehension", "LV", 1.0, "N", "Y"),
        ("22-2222.01", "2.A.1.a", "Reading Comprehension", "IM", 3.0, "N", ""),
        ("22-2222.01", "2.A.1.a", "Reading Comprehension", "LV", 3.0, "Y", "N"),
        ("22-2222.02", "2.A.1.a", "Reading Comprehension", "IM", 5.0, "N", ""),
        ("22-2222.02", "2.A.1.a", "Reading Comprehension", "LV", 5.0, "N", "N"),
    ])
    knowledge = _rated_csv([
        ("11-1111.00", "2.C.4.a", "Mathematics", "IM", 3.5, "N", ""),
        ("11-1111.00", "2.C.4.a", "Mathematics", "LV", 3.5, "N", "N"),
    ])
    trans = _rated_csv([("11-1111.00", "2.B.3.a", "Mathematics", "IM", 2.0, "N", ""),
                        ("11-1111.00", "2.B.3.a", "Mathematics", "LV", 2.0, "N", "N")])
    empty_rated = _rated_csv([])
    files = {
        "essential_skills.csv": skills, "transferable_skills.csv": trans, "knowledge.csv": knowledge,
        "abilities.csv": empty_rated, "work_activities.csv": empty_rated,
        "occupation_data.csv": "O*NET-SOC Code,Title,Description\n11-1111.00,Alpha,d\n11-1111.01,Alpha Spec,d\n"
                               "22-2222.01,Beta One,d\n22-2222.02,Beta Two,d\n",
        "job_zones.csv": "O*NET-SOC Code,Title,Job Zone,Date,Domain Source\n11-1111.00,Alpha,3,08/2024,Analyst\n",
        "software_skills.csv": "O*NET-SOC Code,Title,Workplace Example,Element ID,Element Name,Hot Technology,In Demand\n"
                               "11-1111.00,Alpha,Rockwell RSLogix,2.E.1,Industrial control software,Y,N\n",
        "related_occupations.csv": "O*NET-SOC Code,Title,Related O*NET-SOC Code,Related Title,Relatedness Tier,Index\n"
                                   "11-1111.00,Alpha,22-2222.01,Beta One,Primary-Short,1\n",
        "job_titles.csv": "O*NET-SOC Code,Title,Job Title,Short Title,Source(s)\n11-1111.00,Alpha,Alpha Lead,,08\n",
        "sample_of_reported_titles.csv": "O*NET-SOC Code,Title,Reported Job Title,Shown in My Next Move\n"
                                         "11-1111.00,Alpha,Alpha Lead,Y\n",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        if readme:
            zf.writestr("db/Read Me.txt", f"O*NET {release} Database, August 2026 Release")
        for name, text in files.items():
            zf.writestr(f"db/{name}", text)
    return buf.getvalue()


CROSSWALK = pd.DataFrame({
    "onet_code": ["11-1111.00", "11-1111.01", "22-2222.01", "22-2222.02"],
    "onet_title": ["Alpha", "Alpha Spec", "Beta One", "Beta Two"],
    "soc_code": ["11-1111", "11-1111", "22-2222", "22-2222"],
    "soc_title": ["Alpha", "Alpha", "Beta", "Beta"]})


def test_release_zip_must_name_the_pinned_release():
    with pytest.raises(ValueError, match="does not name release"):
        fetch_onet.release_members(_release_zip(release="30.3"))
    with pytest.raises(ValueError, match="no Read Me"):
        fetch_onet.release_members(_release_zip(readme=False))


def test_profile_rollup_prefers_the_base_code_and_zeroes_not_relevant_levels():
    members = fetch_onet.release_members(_release_zip())
    profile = sp.build_profile(fetch_onet.tidy_ratings(members), CROSSWALK)
    assert sp.validate_profile(profile) == []
    soc = profile[profile.occupation_system.eq("soc_2018") & profile.skill_id.eq("2.A.1.a")]
    alpha = soc[soc.occupation_code.eq("11-1111")].set_index("measure_id")
    assert alpha.loc["importance", "value"] == 4.0          # the .00 code, not the mean with .01
    assert alpha.loc["importance", "source_occupation_count"] == 1
    beta = soc[soc.occupation_code.eq("22-2222")].set_index("measure_id")
    assert beta.loc["importance", "value"] == 4.0           # mean of two specialties (no .00 rated)
    assert beta.loc["importance", "source_occupation_count"] == 2
    assert beta.loc["importance", "quality_note"].startswith("mean of rated")
    spec = profile[profile.occupation_code.eq("11-1111.01") & profile.measure_id.eq("level")]
    assert spec.value.iloc[0] == 0.0 and bool(spec.not_relevant.iloc[0])
    w = profile.set_index(["occupation_code", "skill_id", "measure_id"]).weight_normalized
    assert w[("11-1111.00", "2.A.1.a", "importance")] == pytest.approx(0.75)
    assert w[("11-1111.00", "2.A.1.a", "level")] == pytest.approx(4 / 7)


def test_knowledge_named_like_a_skill_is_kept_distinct():
    members = fetch_onet.release_members(_release_zip())
    profile = sp.build_profile(fetch_onet.tidy_ratings(members), CROSSWALK)
    names = set(profile.loc[profile.skill_type.eq("knowledge"), "skill_name"])
    assert names == {"Mathematics (knowledge)"}


def test_validate_profile_catches_scale_and_duplicate_errors():
    members = fetch_onet.release_members(_release_zip())
    profile = sp.build_profile(fetch_onet.tidy_ratings(members), CROSSWALK)
    bad = pd.concat([profile, profile.head(1)])
    bad.loc[bad.index[0], "value"] = 9.0
    errors = sp.validate_profile(bad)
    assert any("duplicate" in e for e in errors)
    assert any("outside" in e for e in errors)


def test_crosswalk_refuses_one_code_mapped_twice():
    raw = pd.DataFrame({"O*NET-SOC 2019 Code": ["11-1111.00", "11-1111.00"],
                        "O*NET-SOC 2019 Title": ["A", "A"], "2018 SOC Code": ["11-1111", "11-1112"],
                        "2018 SOC Title": ["A", "B"]})
    with pytest.raises(ValueError):
        fetch_onet.normalize_crosswalk(raw)


# ── Flows on small frames ────────────────────────────────────────────────────
def _ratings():
    return pd.DataFrame({
        "soc_code": ["11-1111", "11-1111", "22-2222", "22-2222"],
        "skill_id": ["s1", "s2", "s1", "s2"], "skill_name": ["One", "Two", "One", "Two"],
        "skill_type": ["essential_skill"] * 4, "skill_category": [""] * 4,
        "importance": [4.0, 2.0, 3.0, 5.0], "level": [4.0, 1.0, 3.0, 7.0]}).assign(
        intensity=lambda d: (d.importance - 1) / 4 * d.level / 7, important=lambda d: d.importance >= 3)


def _proj(area=None):
    d = pd.DataFrame({"soc_code": ["11-1111", "22-2222", "33-3333", "00-0000"], "occ_title": ["A", "B", "C", "Total"],
                      "codelevel": [6, 6, 6, 1], "base_year": "2024", "proj_year": "2034",
                      "base_emp": [100.0, 200.0, 50.0, 350.0], "proj_emp": [110.0, 190.0, 50.0, 350.0],
                      "annual_openings": [12.0, 20.0, 5.0, 37.0], "annual_exits": [5.0, 10.0, 2.0, 17.0],
                      "annual_transfers": [6.0, 11.0, 3.0, 20.0], "annual_change": [1.0, -1.0, 0.0, 0.0]})
    return d.assign(areaname=area) if area else d


def test_outlook_counts_only_occupations_rating_the_skill_important():
    out = sf.skill_outlook(_ratings(), _proj()).set_index("skill_id")
    assert out.loc["s1", "base_emp"] == 300 and out.loc["s1", "annual_openings"] == 32
    assert out.loc["s2", "base_emp"] == 200                      # importance 2 in 11-1111 does not count
    s1 = out.loc["s1"]
    assert s1.annual_exits + s1.annual_transfers + s1.annual_change == s1.annual_openings
    assert out.loc["s1", "pct_change"] == pytest.approx(0.0)
    assert out.loc["s1", "all_occupations_pct_change"] == pytest.approx(0.0)


def test_coverage_reports_unrated_occupations():
    cov = sf.coverage(_ratings(), _proj())
    assert cov["share"] == pytest.approx(32 / 37) and cov["n_rated"] == 2
    assert list(cov["unrated"].soc_code) == ["33-3333"]


def test_intensity_basis_weights_by_rating():
    out = sf.skill_outlook(_ratings(), _proj(), basis="intensity").set_index("skill_id")
    assert out.loc["s2", "base_emp"] == pytest.approx(100 * 0.25 / 7 + 200 * 1.0)


def test_region_lift_is_one_when_regions_match_the_state():
    reg = pd.concat([_proj("East"), _proj("West")])
    lift = sf.region_lift(_ratings(), reg)
    assert np.allclose(lift.lift, 1.0)


def test_ledger_spreads_retirements_by_the_region_exit_mix():
    reg = _proj("East")
    led = sf.county_ledger(_ratings(), reg, "East", retirements=170.0).set_index("skill_id")
    assert led.loc["s1", "exposure"] == pytest.approx(170 * 15 / 17)
    assert led.loc["s2", "exposure"] == pytest.approx(170 * 10 / 17)
    assert led.mix_coverage.iloc[0] == pytest.approx(15 / 17)
    assert sf.county_ledger(_ratings(), reg, "Nowhere", 170.0).empty


def test_trend_starts_in_2021_and_reports_coverage():
    oes = pd.DataFrame({"year": [2018, 2021, 2021, 2025, 2025], "occ_code": ["11-1111", "11-1111", "33-3333",
                                                                            "11-1111", "33-3333"],
                        "tot_emp": [999, 100, 100, 150, 50]})
    tr = sf.oews_trend(_ratings(), oes)
    assert tr.year.min() == 2021
    s1 = tr[tr.skill_id.eq("s1")].set_index("year")
    assert s1.loc[2021, "share"] == pytest.approx(50.0) and s1.loc[2025, "share"] == pytest.approx(75.0)
    assert sf.trend_change(tr).set_index("skill_id").loc["s1", "change_pp"] == pytest.approx(25.0)


# ── Committed tables (skip when the build has not run) ───────────────────────
needs_outputs = pytest.mark.skipif(not (OUT / sp.PROFILE_FILE).exists(), reason="O*NET tables not built")


@needs_outputs
def test_committed_profile_passes_its_contract():
    profile = pd.read_parquet(OUT / sp.PROFILE_FILE)
    assert sp.validate_profile(profile) == []
    assert set(profile.release_id) == {fetch_onet.ONET_RELEASE}
    soc = profile[profile.occupation_system.eq("soc_2018")]
    assert soc.occupation_code.nunique() >= 780
    assert set(soc.skill_type) == set(sp.ROLLUP_TYPES)


@needs_outputs
def test_kansas_projections_are_mostly_rated():
    profile = pd.read_parquet(OUT / sp.PROFILE_FILE)
    cov = sf.coverage(sf.soc_ratings(profile), pd.read_parquet(OUT / "ks_occ_proj_state_s20.parquet"))
    assert cov["share"] > 0.9


@pytest.fixture(scope="module")
def space():
    if not (OUT / sp.PROFILE_FILE).exists():
        pytest.skip("O*NET tables not built")
    r = lambda n: pd.read_parquet(OUT / n)
    return stl.SkillSpace.from_tables(r(sp.PROFILE_FILE), r("onet_occupations.parquet"),
                                      r("onet_technology.parquet"), r("onet_titles.parquet"),
                                      r("onet_related.parquet"))


def test_matcher_finds_controls_occupations(space):
    skills = {s: 1 for s in ["Programming", "Troubleshooting", "Systems Analysis", "Installation",
                             "Computers and Electronics", "Engineering and Technology", "Mechanical",
                             "Equipment Maintenance"]}
    res, _ = space.match(skills, ["programmable logic controller", "Industrial control software"])
    assert len(res) == 5 and res.soc_code.is_unique
    assert "17-3024" in set(res.soc_code.head(3))
    assert res.score.is_monotonic_decreasing


def test_matcher_ignores_unknown_and_stoplisted_input(space):
    res, hybrid = space.match({"Not a skill": 1})
    assert res.empty and hybrid is None
    _, hits = space._tech_score([])
    assert all(v == [] for v in hits.values())


def test_ladder_bundle_matches_the_recorded_decision(space):
    bundle = space.bundle("49-2094.00", stl.LADDER["top_rung_family"])
    assert {"Engineering and Technology", "Design", "Computers and Electronics"} <= set(bundle.element)
    assert (bundle.support >= 2).all() and (bundle.gap >= stl.GAP_MIN).all()
    gap = space.gap("47-2111.00", "49-2094.00")
    assert gap.element.iloc[0] == "Computers and Electronics"
    mods = stl.modules(gap)
    assert set(mods.proposed_length) <= {"1 week", "2 weeks", "folded into other modules"}


def test_robotics_is_not_related_to_electricians_in_onet(space):
    assert space.related_tier("47-2111.00", "17-3024.01") == "not listed as related"
    assert space.related_tier("49-2094.00", "17-3024.01").startswith("Primary-Short")


@pytest.fixture(scope="module")
def ks_pay():
    return pd.read_parquet(OUT / "oews_pay_percentiles_s20.parquet").set_index("soc_code").a_median


def test_critical_skills_leave_out_skills_most_jobs_share(space):
    common = set(space.common_skills())
    assert {"Active Listening", "Speaking", "Critical Thinking"} <= common
    for n in (stl.CRITICAL_MIN, stl.CRITICAL_MAX):
        crit = space.critical_skills("29-1141.00", n)
        assert len(crit) <= n and not common & set(crit.element)
        assert (crit.importance >= stl.IMPORTANT).all() and crit.score.is_monotonic_decreasing


def test_an_occupation_covers_its_own_critical_skills(space):
    crit = space.critical_skills("49-2094.00")
    cov = space.coverage("49-2094.00", crit, ["49-2094.00"]).iloc[0]
    assert cov.coverage == pytest.approx(1.0) and cov.mean_gap == pytest.approx(0.0)
    assert cov.n_ready == cov.n_critical == len(crit)


def test_feeders_follow_the_recorded_rules(space, ks_pay):
    res = space.feeders("29-1141.00", pay=ks_pay)
    role = res["related"].set_index("onet_code").role
    assert role["29-2061.00"] == "Feeder"            # LPN builds into RN
    assert role["29-1171.00"] == "Step beyond"       # nurse practitioners sit above RN
    feeders = res["related"][res["related"].role.eq("Feeder")]
    assert (feeders.job_zone <= res["job_zone"]).all() and (feeders.pay < res["pay"]).all()
    assert (feeders.mean_gap >= stl.FEEDER_GAP_MIN).all()


def test_related_jobs_sort_by_tier_then_coverage(space, ks_pay):
    rel = space.feeders("29-1141.00", pay=ks_pay)["related"]
    feeders = rel[rel.role.isin(stl.FEEDER_ROLES)]
    tiers = feeders.tier.map(stl.TIER_ORDER)
    assert tiers.is_monotonic_increasing
    for _, g in feeders.groupby("tier"):
        assert g.coverage.is_monotonic_decreasing
    assert feeders.onet_code.iloc[0] == "29-2061.00"  # LPN leads the Primary-Short feeders


def test_strict_job_zone_turns_same_zone_feeders_into_peers(space, ks_pay):
    loose = space.feeders("49-2094.00", pay=ks_pay)["related"].set_index("onet_code")
    strict = space.feeders("49-2094.00", pay=ks_pay, strict_zone=True)["related"].set_index("onet_code")
    assert loose.role["47-2111.00"] == "Feeder"      # the recorded electrician step
    assert strict.role["47-2111.00"] == "Peer" and "same Job Zone" in strict.reasons["47-2111.00"]


def test_fill_ins_are_outside_the_related_list(space, ks_pay):
    res = space.feeders("51-4041.00", pay=ks_pay)
    fill = res["fill_ins"]
    assert len(fill) and fill.soc_code.is_unique
    assert not set(fill.onet_code) & set(res["related"].onet_code)
    assert fill.role.isin(stl.FEEDER_ROLES).all() and (fill.coverage >= stl.FILL_IN_MIN_COVERAGE).all()


def test_too_few_critical_skills_returns_no_feeders(space):
    dish = next(c for c, t in space.title.items() if t == "Dishwashers")
    res = space.feeders(dish)
    assert res["too_few"] and res["related"].empty and res["fill_ins"].empty


def test_missing_pay_is_flagged_not_passed(space):
    res = space.feeders("49-2094.00", pay=pd.Series(dtype=float))
    roles = set(res["related"].role)
    assert "Feeder" not in roles and stl.PAY_UNCHECKED in roles


def test_attribution_names_the_release_and_license():
    assert f"O*NET® {fetch_onet.ONET_RELEASE} Database" in fetch_onet.ONET_ATTRIBUTION
    assert "CC BY 4.0" in fetch_onet.ONET_ATTRIBUTION
    src = (ROOT / "dashboard" / "skills_tab.py").read_text(encoding="utf-8")
    assert "ONET_ATTRIBUTION" in src
