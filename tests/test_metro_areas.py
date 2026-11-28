"""Metro areas: the sourced county lookup, scope rules and county-to-area arithmetic."""
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

import metro_areas as m
from geography import OEWS_AREAS
from metro_context import METRO_COUNTIES
from pressure_release import read_active, resolve_output

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = ROOT / "data" / "outputs"
STATES_ON_FILE = sorted(p.stem.split("_s")[1] for p in OUTPUTS.glob("projections_s*.parquet"))
FIVE = {"20": 7, "29": 8, "08": 7, "31": 4, "40": 5}


# ── Lookup and provenance ────────────────────────────────────────────────────

def test_lookup_matches_recorded_provenance():
    record = json.loads((m.CROSSWALKS / "cbsa_delineation_202307-provenance.json").read_text(encoding="utf-8"))
    text = m.DELINEATION_FILE.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == record["normalized_sha256_lf"]
    table = m.delineation()
    assert len(table) == record["county_rows"]
    assert table.cbsa_code.nunique() == record["cbsa_areas"]
    assert table[table.area_type.eq(m.METRO)].cbsa_code.nunique() == record["metropolitan_areas"]
    assert record["source_url"].startswith("https://www2.census.gov/")
    assert "23-01" in record["authority"]


def test_lookup_rebuilds_from_the_census_workbook():
    pytest.importorskip("openpyxl")
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_cbsa_lookup as build
    record = json.loads(build.PROVENANCE.read_text(encoding="utf-8"))
    assert hashlib.sha256(build.WORKBOOK.read_bytes()).hexdigest() == record["original_sha256"]
    assert build.text_sha256(build.csv_text(build.normalize())) == record["normalized_sha256_lf"]


def test_each_county_belongs_to_one_area_with_a_five_digit_code():
    table = m.delineation()
    assert table.county_fips5.str.fullmatch(r"\d{5}").all()
    assert not table.county_fips5.duplicated().any()
    assert (table.county_fips5 == table.state_fips + table.county_fips).all()


def test_metro_counts_for_the_five_states():
    codes = set()
    for state, count in FIVE.items():
        areas = m.metro_areas_touching(state)
        assert len(areas) == count
        assert (areas.counties_in_state >= 1).all()
        codes |= set(areas.cbsa_code)
    assert len(codes) == 28


def test_known_memberships():
    assert tuple(m.members("48620").county_fips5) == ("20015", "20079", "20173", "20191")
    assert set(m.members("28140").county_fips5) == set(METRO_COUNTIES)
    assert m.members("36540").cbsa_title.iloc[0] == "Omaha, NE-IA"
    with pytest.raises(KeyError):
        m.members("15860")  # Cañon City, CO is micropolitan


def test_kansas_omb_members_equal_the_adopted_oews_areas():
    """Documents that the OMB and BLS OEWS definitions agree for Kansas in this vintage."""
    for code, (_, kansas_members) in OEWS_AREAS.items():
        if len(code) != 5:
            continue  # the nonmetropolitan OEWS area has no OMB counterpart
        rows = m.members(code)
        assert sorted(rows.county_fips5[rows.state_fips.eq("20")]) == sorted(kansas_members)


def test_target_file_lists_every_area_touching_the_five_states_once():
    targets = pd.read_csv(m.TARGETS_FILE, dtype=str)
    assert set(targets.targeted) <= {"yes", "no"}
    assert not targets.duplicated(["state_fips", "cbsa_code"]).any()
    for state in FIVE:
        areas = m.metro_areas_touching(state)
        listed = targets[targets.state_fips.eq(state)]
        assert set(listed.cbsa_code) == set(areas.cbsa_code)
        assert dict(zip(listed.cbsa_code, listed.cbsa_title)) == dict(zip(areas.cbsa_code, areas.cbsa_title))
        assert areas.targeted.any()


def test_state_without_a_target_entry_shows_every_area():
    iowa = m.metro_areas_touching("19")
    assert len(iowa) and iowa.targeted.all()


# ── Scope: complete, cross-state, partial ────────────────────────────────────

def test_scope_single_state_area_is_complete():
    scope = m.area_scope("48620", "20", ["20", "29"])
    assert scope.complete and not scope.cross_state and scope.missing == ()
    assert scope.status() == "Complete: all member counties"


def test_scope_uses_the_whole_area_only_when_every_state_is_on_file():
    both = m.area_scope("28140", "20", ["20", "29"])
    assert both.complete and both.cross_state and len(both.included) == 14
    assert both.status({"20": "Kansas", "29": "Missouri"}) == "Complete across Kansas and Missouri"
    alone = m.area_scope("28140", "20", ["20"])
    assert not alone.complete and len(alone.included) == 5 and len(alone.missing) == 9
    assert alone.status({"20": "Kansas"}) == "Partial: 5 of 14 counties (Kansas only)"
    in_state = m.area_scope("28140", "29", ["20", "29"], whole_area=False)
    assert len(in_state.included) == 9 and not in_state.complete


def test_scope_is_partial_when_a_member_state_is_not_on_file():
    st_louis = m.area_scope("41180", "29", ["20", "29", "08", "31", "40"])
    assert not st_louis.complete and {c[:2] for c in st_louis.missing} == {"17"}
    assert {c[:2] for c in st_louis.included} == {"29"}
    sioux = m.area_scope("43580", "31", ["20", "29", "08", "31", "40"])
    assert sioux.included == ("31043",) and {c[:2] for c in sioux.missing} == {"19", "46"}
    with pytest.raises(ValueError):
        m.area_scope("48620", "29", ["20", "29"])


# ── Arithmetic on small synthetic tables ─────────────────────────────────────

def scope_of(*counties):
    return m.AreaScope("99999", "Test area", counties[0][:2], tuple(counties), tuple(counties))


def test_unemployment_rate_is_recomputed_from_summed_counts():
    laus = pd.DataFrame({"fips5": ["20001", "20003"], "year": [2025, 2025],
                         "labor_force": [1000, 100000], "employed": [900, 97000],
                         "unemployed": [100, 3000], "unemployment_rate": [10.0, 3.0]})
    row = m.labor_force(laus, scope_of("20001", "20003")).iloc[0]
    assert row.labor_force == 101000 and row.unemployed == 3100
    assert row.unemployment_rate == pytest.approx(100 * 3100 / 101000)
    assert row.unemployment_rate != pytest.approx(6.5)  # not the average of county rates


def test_a_year_missing_one_county_is_left_out_not_partially_summed():
    laus = pd.DataFrame({"fips5": ["20001", "20003", "20001"], "year": [2024, 2024, 2025],
                         "labor_force": [10, 20, 11], "employed": [9, 19, 10], "unemployed": [1, 1, 1]})
    assert m.labor_force(laus, scope_of("20001", "20003")).year.tolist() == [2024]
    suppressed = laus.assign(unemployed=[1, None, 1])
    assert m.labor_force(suppressed, scope_of("20001", "20003")).empty


def test_duplicate_county_rows_are_refused():
    laus = pd.DataFrame({"fips5": ["20001", "20001"], "year": [2025, 2025],
                         "labor_force": [10, 10], "employed": [9, 9], "unemployed": [1, 1]})
    with pytest.raises(ValueError):
        m.labor_force(laus, scope_of("20001"))


def forecast(fips5, p50, seed=1, base=2024):
    return pd.DataFrame({"fips5": fips5, "year": [2026, 2027], "p50": p50, "p10": [1, 1], "p90": [9, 9],
                         "random_seed": seed, "base_year": base, "workforce_base": p50[0],
                         "migration_method": "state_pooled_shrinkage"})


def test_forecast_adds_medians_and_never_returns_a_range():
    proj = pd.concat([forecast("20001", [100.0, 110.0]), forecast("20003", [50.0, 40.0])])
    result = m.working_age_forecast(proj, scope_of("20001", "20003"))
    assert result["combinable"] and result["years"].value.tolist() == [150.0, 150.0]
    assert list(result["years"].columns) == ["year", "value"]
    assert result["base_year"] == 2024
    assert m.base_population(proj, scope_of("20001", "20003")) == 150.0


def test_forecast_with_a_missing_county_gives_no_area_total():
    proj = forecast("20001", [100.0, 110.0])
    result = m.working_age_forecast(proj, scope_of("20001", "20003"))
    assert not result["combinable"] and result["years"].empty and result["reason"]
    assert m.base_population(proj, scope_of("20001", "20003")) is None


def test_states_with_different_seeds_or_base_years_are_not_added():
    for other in (dict(seed=2), dict(base=2023)):
        proj = pd.concat([forecast("20001", [100.0, 110.0]), forecast("29001", [50.0, 40.0], **other)])
        result = m.working_age_forecast(proj, scope_of("20001", "29001"))
        assert not result["combinable"] and result["years"].empty
        assert "not added together" in result["reason"]
        assert result["by_state"]["20"].tolist() == [100.0, 110.0]  # each side still shown


def test_participation_rate_comes_from_summed_counts_in_a_shared_year():
    part = pd.DataFrame({"fips5": ["20001", "20003", "20001"], "year": [2024, 2024, 2025],
                         "working_age_pop": [100, 900, 101], "effective_labor_force": [50, 810, 51],
                         "acs_civilian_labor_force_18_64": [50, 810, 51],
                         "acs_lf_status_pop_18_64": [100, 900, 101], "acs_lfpr_pct": [50.0, 90.0, 50.5]})
    result = m.participation_observed(part, scope_of("20001", "20003"))
    assert result["year"] == 2024  # 2025 lacks one county
    assert result["participation_rate_pct"] == pytest.approx(86.0)


def sector_rows(fips5, base, jobs, method="option_b"):
    return pd.DataFrame({"fips5": fips5, "sector": "Manufacturing", "year": [2026, 2027], "emp_proj": jobs,
                         "emp_base": base, "base_year": 2025, "method": method,
                         "emp_ci_lo": [1, 1], "emp_ci_hi": [9, 9]})


def test_withheld_sector_baseline_is_missing_not_zero():
    sectors = pd.concat([sector_rows("20001", 500.0, [510.0, 520.0]),
                         sector_rows("20003", None, [40.0, 41.0], method="option_a")])
    result = m.sector_jobs(sectors, scope_of("20001", "20003"))
    row = result["summary"].iloc[0]
    assert row.baseline_counties_withheld == 1 and pd.isna(row.baseline_jobs)
    assert row.state_share_counties == 1
    assert result["years"].jobs.tolist() == [550.0, 561.0]
    assert not {"emp_ci_lo", "emp_ci_hi"} & set(result["years"].columns)


def test_sector_forecast_missing_in_one_county_gives_no_sum():
    sectors = sector_rows("20001", 500.0, [510.0, 520.0])
    result = m.sector_jobs(sectors, scope_of("20001", "20003"))
    assert result["years"].jobs.isna().all()
    different = pd.concat([sectors, sector_rows("29001", 5.0, [5.0, 5.0]).assign(base_year=2024)])
    assert "not added together" in m.sector_jobs(different, scope_of("20001", "29001"))["reason"]


def test_awards_use_a_year_every_state_reports():
    ipeds = pd.DataFrame({"fips5": ["20001", "20001", "29001", "29001"], "year": [2025, 2024, 2024, 2024],
                          "unitid": [1, 1, 2, 3], "institution_name": ["A", "A", "B", "C"],
                          "sector": ["Healthcare", "Healthcare", None, "Manufacturing"],
                          "credential_level": ["associates"] * 4, "completions": [99, 10, 20, 30]})
    ipeds.attrs.update(latest_year={"20": 2025, "29": 2024}, states_absent=[])
    result = m.training_awards(ipeds, scope_of("20001", "29001"))
    assert result["year"] == 2024 and result["total"] == 60 and result["institutions"] == 3
    assert result["by_field"].to_dict() == {"Manufacturing": 30, "Other fields": 20, "Healthcare": 10}
    ipeds.attrs["states_absent"] = ["29"]
    assert m.training_awards(ipeds, scope_of("20001", "29001")) is None


def test_commuting_reports_when_state_line_flows_are_not_on_file():
    lodes = pd.DataFrame({"w_county_fips": ["20001", "20001", "29001", "29001"],
                          "h_county_fips": ["20001", "20005", "29001", "29003"],
                          "jobs": [70, 30, 50, 10], "year": 2023})
    result = m.commuting(lodes, scope_of("20001", "29001"))
    assert result["jobs"] == 160 and result["held_by_area_residents"] == 120
    assert result["crosses_state_lines"] is False and result["home_states"] == ["20", "29"]
    assert result["outside_origins"].h_county_fips.tolist() == ["20005", "29003"]
    assert m.commuting(lodes[lodes.w_county_fips.eq("20001")], scope_of("20001", "29001")) is None


# ── The stored tables ────────────────────────────────────────────────────────

def stored(name):
    path = resolve_output(OUTPUTS, name, read_active(OUTPUTS))
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


AREAS_ON_FILE = [(state, code) for state in STATES_ON_FILE
                 for code in m.metro_areas_touching(state).cbsa_code]


@pytest.mark.parametrize("state,code", AREAS_ON_FILE)
def test_every_area_builds_from_the_stored_tables(state, code):
    scope = m.area_scope(code, state, STATES_ON_FILE)
    proj = m.county_rows(stored, "projections", scope)
    # Every included county exists in the forecast table under the same FIPS code.
    assert set(proj.fips5) == set(scope.included)
    result = m.working_age_forecast(proj, scope)
    if result["combinable"]:
        expected = proj.groupby("year").p50.sum()
        assert result["years"].set_index("year").value.to_dict() == pytest.approx(expected.to_dict())
    else:
        assert result["reason"]
    laus = m.labor_force(m.county_rows(stored, "laus", scope), scope)
    assert not laus.empty
    assert (laus.employed + laus.unemployed == laus.labor_force).all()
    assert laus.unemployment_rate.between(0, 100).all()
    sectors = m.sector_jobs(m.county_rows(stored, "sector_projections", scope), scope)
    if not sectors["reason"]:
        assert (sectors["summary"].counties == len(scope.included)).all()
        published = sectors["summary"].baseline_counties_withheld.eq(0)
        assert sectors["summary"].baseline_jobs.notna().eq(published).all()
    flows = m.commuting(m.flow_rows(stored, scope), scope)
    if flows is not None:
        assert flows["held_by_area_residents"] <= flows["jobs"]


def test_partial_areas_never_include_counties_from_states_not_on_file():
    for state, code in AREAS_ON_FILE:
        scope = m.area_scope(code, state, STATES_ON_FILE)
        assert {c[:2] for c in scope.included} <= set(STATES_ON_FILE)
        assert scope.complete == (set(scope.included) == set(scope.member_counties))


# ── Change within an area ────────────────────────────────────────────────────

def change_rows(fips5, base, p10, p50, p90):
    return pd.DataFrame({"fips5": fips5, "year": [2026, 2035], "p10": [base, p10], "p50": [base, p50],
                         "p90": [base, p90], "workforce_base": base})


def test_county_change_uses_each_countys_own_range_and_page_shares():
    scope = m.area_scope("48620", "20", ["20"])          # Butler, Harvey, Sedgwick, Sumner
    proj = pd.concat([change_rows("20015", 100.0, 100.0, 110.0, 130.0), change_rows("20079", 100.0, 80.0, 90.0, 95.0),
                      change_rows("20173", 700.0, 690.0, 700.0, 720.0), change_rows("20191", 100.0, 99.0, 100.0, 101.0)])
    table = m.county_change(proj, scope)
    assert table.attrs["last_year"] == 2035 and table.fips5.tolist() == list(scope.included)
    butler = table.set_index("fips5").loc["20015"]
    assert (butler.change, butler.change_pct, butler.low_pct, butler.high_pct) == pytest.approx((10, 10, 0, 30))
    assert butler.county_name == "Butler County" and butler.central_outlying in ("Central", "Outlying")
    assert table.share_base.sum() == pytest.approx(100) and table.share_last.sum() == pytest.approx(100)
    assert table.set_index("fips5").share_base["20173"] == pytest.approx(70)
    groups = m.group_change(table, "central_outlying")
    assert groups.counties.sum() == 4 and groups.change.sum() == pytest.approx(table.change.sum())
    assert groups.base.sum() == pytest.approx(1000)


def test_county_change_is_empty_when_a_county_has_no_forecast():
    scope = m.area_scope("48620", "20", ["20"])
    proj = pd.concat([change_rows("20015", 100.0, 100.0, 110.0, 130.0), change_rows("20173", 700.0, 690.0, 700.0, 720.0)])
    assert m.county_change(proj, scope).empty
    assert m.group_change(m.county_change(proj, scope), "state_fips").empty


def test_side_ranges_cover_each_state_of_a_cross_state_page_only():
    whole = m.area_scope("28140", "20", STATES_ON_FILE)
    proj = m.county_rows(stored, "projections", whole)
    sides = m.side_ranges(stored, whole, "working_age", proj)
    assert sorted(sides) == ["20", "29"]
    kansas = m.side_scope(whole, "20")
    assert len(kansas.included) == 5 and not kansas.cross_state and kansas.state_fips == "20"
    direct, _ = m.area_range(stored, m.area_scope("28140", "20", STATES_ON_FILE, whole_area=False),
                             "working_age", proj[proj.fips5.str[:2].eq("20")])
    pd.testing.assert_frame_equal(sides["20"], direct)
    wichita = m.area_scope("48620", "20", STATES_ON_FILE)
    assert m.side_ranges(stored, wichita, "working_age", m.county_rows(stored, "projections", wichita)) == {}
    with pytest.raises(ValueError):
        m.side_scope(wichita, "29")
