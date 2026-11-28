"""Metro area ranges: county simulations from the model, their sums, and the stored tables."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import metro_areas as m
from cohort_model import run_all_counties
from pressure_release import read_active, resolve_output
from test_migration_model import _state

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = ROOT / "data" / "outputs"
STATES_ON_FILE = sorted(p.stem.split("_s")[1] for p in OUTPUTS.glob("projections_s*.parquet"))
RANGE_STATES = sorted(p.stem.split("_s")[1] for p in OUTPUTS.glob("metro_projection_s*.parquet"))
PCTS = [f"p{p}" for p in m.RANGE_PERCENTILES]


def stored(name):
    path = resolve_output(OUTPUTS, name, read_active(OUTPUTS))
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


# ── The model flag ───────────────────────────────────────────────────────────

def test_asking_for_county_simulations_leaves_the_county_table_unchanged():
    acs = _state([20000] * 6, np.linspace(-0.01, 0.01, 6))
    plain = run_all_counties(acs, 2025, 2028, n_sim=60, random_seed=5)
    with_state, state_sims = run_all_counties(acs, 2025, 2028, n_sim=60, random_seed=5,
                                              return_state_simulations=True)
    table, sims_again, county_sims = run_all_counties(acs, 2025, 2028, n_sim=60, random_seed=5,
                                                      return_state_simulations=True,
                                                      return_county_simulations=True)
    only_table, only_county = run_all_counties(acs, 2025, 2028, n_sim=60, random_seed=5,
                                               return_county_simulations=True)
    for other in (with_state, table, only_table):
        pd.testing.assert_frame_equal(plain, other, check_exact=True)
    assert set(county_sims) == set(acs.county_fips) and county_sims["000"].shape == (60, 4)
    assert np.array_equal(sum(county_sims.values()), state_sims["wf"])
    assert np.array_equal(state_sims["wf"], sims_again["wf"])
    assert all(np.array_equal(county_sims[c], only_county[c]) for c in county_sims)
    # A county's own percentiles come back out of its simulations.
    first = plain[plain.county_fips.eq("000")]
    assert np.array_equal(np.percentile(county_sims["000"], 10, axis=0), first.p10.to_numpy())


# ── Adding simulations ───────────────────────────────────────────────────────

def test_one_county_area_returns_that_countys_percentiles():
    sims = {"20001": np.random.default_rng(1).normal(1000, 50, (500, 3))}
    table = m.simulate_area_percentiles(sims, ["20001"], [2026, 2027, 2028])
    assert table.year.tolist() == [2026, 2027, 2028]
    for p in m.RANGE_PERCENTILES:
        assert np.array_equal(table[f"p{p}"], np.percentile(sims["20001"], p, axis=0))


def test_range_of_a_sum_reflects_how_counties_move_together():
    rng = np.random.default_rng(2)
    shared = rng.normal(0, 1, (4000, 1))
    together = {"20001": 1000 + 50 * shared, "20003": 2000 + 100 * shared}
    apart = {"20001": 1000 + 50 * rng.normal(0, 1, (4000, 1)), "20003": 2000 + 100 * rng.normal(0, 1, (4000, 1))}
    width = lambda sims: (lambda t: float(t.p90.iloc[0] - t.p10.iloc[0]))(
        m.simulate_area_percentiles(sims, ["20001", "20003"], [2026]))
    county_widths = lambda sims: sum(float(np.percentile(v, 90) - np.percentile(v, 10)) for v in sims.values())
    assert width(together) == pytest.approx(county_widths(together))   # perfectly linked: widths add
    assert width(apart) < 0.8 * county_widths(apart)                   # unrelated: adding widths overstates


def test_weights_scale_each_county_and_gaps_are_refused():
    sims = {"20001": np.full((10, 1), 100.0), "20003": np.full((10, 1), 200.0)}
    table = m.simulate_area_percentiles(sims, ["20001", "20003"], [2026], weights={"20001": 0.5, "20003": 0.25})
    assert table.p50.iloc[0] == 100.0
    with pytest.raises(KeyError):
        m.simulate_area_percentiles(sims, ["20001", "20005"], [2026])
    with pytest.raises(ValueError):
        m.simulate_area_percentiles(sims, ["20001", "20003"], [2026], weights={"20001": 0.5})
    with pytest.raises(ValueError):
        m.simulate_area_percentiles(sims, ["20001"], [2026, 2027])


# ── The stored tables ────────────────────────────────────────────────────────

def test_every_state_on_file_has_a_range_table():
    assert RANGE_STATES == STATES_ON_FILE


@pytest.mark.parametrize("state", RANGE_STATES)
def test_stored_ranges_match_the_county_forecasts_on_file(state):
    """Fails after a forecast rerun until scripts/build_metro_ranges.py is run again."""
    table = stored(f"metro_projection_s{state}.parquet")
    groups = m.state_area_groups(state)
    assert set(table.cbsa_code) == set(groups)
    assert (table.aggregate_method == m.RANGE_METHOD).all() and (table.state_fips == state).all()
    proj = stored(f"projections_s{state}.parquet")
    assert table.random_seed.unique().tolist() == proj.random_seed.unique().tolist()
    assert table.base_year.unique().tolist() == proj.base_year.unique().tolist()
    for measure, (stem, value) in m.RANGE_MEASURES.items():
        county = stored(f"{stem}_s{state}.parquet")
        county = county.assign(fips5=state + county.county_fips.astype(str).str.zfill(3))
        for code, counties in groups.items():
            rows = table[table.cbsa_code.eq(code) & table.measure.eq(measure)].sort_values("year")
            assert not rows.empty, (state, code, measure)
            assert rows.county_fips5.iloc[0] == ",".join(counties)
            assert rows.counties_in_state.iloc[0] == len(counties)
            assert rows.counties_total.iloc[0] == len(m.members(code))
            sums = county[county.fips5.isin(counties)].groupby("year")[value].sum()
            assert rows.set_index("year").county_median_sum.to_dict() == pytest.approx(sums.astype(float).to_dict())
            ordered = rows[PCTS].to_numpy()
            assert (np.diff(ordered, axis=1) >= 0).all()
            # The simulation median stays close to the sum of county medians.
            assert (rows.p50 / rows.county_median_sum).between(0.99, 1.01).all()
            if measure == "working_age" and len(counties) == 1:
                own = county[county.fips5.eq(counties[0])].sort_values("year")
                assert np.array_equal(rows[PCTS + ["mean"]].to_numpy(), own[PCTS + ["mean"]].to_numpy())


@pytest.mark.parametrize("state", RANGE_STATES)
def test_stored_range_is_narrower_than_added_county_ranges(state):
    table = stored(f"metro_projection_s{state}.parquet")
    proj = stored(f"projections_s{state}.parquet")
    proj = proj.assign(fips5=state + proj.county_fips.astype(str).str.zfill(3))
    last = table.year.max()
    for code, counties in m.state_area_groups(state).items():
        if len(counties) == 1:
            continue
        row = table[table.cbsa_code.eq(code) & table.measure.eq("working_age") & table.year.eq(last)].iloc[0]
        naive = proj[proj.fips5.isin(counties) & proj.year.eq(last)]
        assert row.p90 - row.p10 < naive.p90.sum() - naive.p10.sum()


def test_range_is_given_only_for_counties_from_one_state_run():
    on_file = STATES_ON_FILE
    wichita = m.area_scope("48620", "20", on_file)
    band, reason = m.area_range(stored, wichita, "working_age", m.county_rows(stored, "projections", wichita))
    assert reason == "" and list(band.columns) == ["year"] + PCTS + ["mean"] and len(band) == 10

    whole = m.area_scope("28140", "20", on_file)
    band, reason = m.area_range(stored, whole, "working_age", m.county_rows(stored, "projections", whole))
    assert band is None and "more than one state" in reason

    side = m.area_scope("28140", "20", on_file, whole_area=False)
    band, reason = m.area_range(stored, side, "working_age", m.county_rows(stored, "projections", side))
    assert band is not None and reason == ""

    partial = m.area_scope("36540", "31", on_file)
    effective = m.county_rows(stored, "projections_effective", partial)
    band, reason = m.area_range(stored, partial, "participating", effective)
    assert band is not None and (band.p10 <= band.p50).all() and (band.p50 <= band.p90).all()


def test_a_range_built_from_an_earlier_forecast_is_not_shown():
    scope = m.area_scope("48620", "20", STATES_ON_FILE)
    proj = m.county_rows(stored, "projections", scope)
    moved = proj.assign(p50=proj.p50 + 1.0)
    band, reason = m.area_range(stored, scope, "working_age", moved)
    assert band is None and "earlier county forecast" in reason
    band, reason = m.area_range(lambda name: pd.DataFrame(), scope, "working_age", proj)
    assert band is None and "No simulated range" in reason


def test_kansas_ranges_rebuild_exactly_from_the_stored_forecast():
    """Re-runs the Kansas simulation; needs the enrollment cache, which is not tracked."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_metro_ranges as build
    if not (build.GRADE_CACHE / "ksde_grades.parquet").exists():
        pytest.skip("single-grade enrollment cache is not on this machine")
    rebuilt = build._round_trip(build.build("20"))
    pd.testing.assert_frame_equal(rebuilt, pd.read_parquet(OUTPUTS / "metro_projection_s20.parquet"), check_exact=True)
