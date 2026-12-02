"""The commuting layer asks for the newest LODES year by itself and never hides a gap."""
import datetime as dt
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_lodes as lodes  # noqa: E402
import validate_outputs as validator  # noqa: E402

OUTPUTS = ROOT / "data" / "outputs"
BLOC = ["20", "08", "29", "31", "40"]


def test_years_are_computed_from_the_date_not_frozen():
    assert lodes.default_lodes_years(dt.date(2026, 12, 2))[-1] == 2024
    assert lodes.default_lodes_years(dt.date(2027, 1, 5))[-1] == 2025
    assert lodes.default_lodes_years(dt.date(2026, 12, 2))[0] == 2015
    assert lodes.LODES_YEARS == lodes.default_lodes_years()


def _flows(years):
    return pd.DataFrame({"w_county_fips": "20001", "h_county_fips": "20001", "jobs": 10, "year": years})


def _coverage(rows):
    return pd.DataFrame([dict(destination_state="20", year=y, partition=p, job_type="JT00", availability_status=s,
                              source_url="", quality_note=note, http_status=code) for y, p, s, note, code in rows])


def test_a_year_census_has_not_published_is_skipped(capsys):
    cov = _coverage([(2024, "main", "published", "", None), (2024, "aux", "published", "", None),
                     (2025, "main", "access_failed", "HTTPError: 404", 404),
                     (2025, "aux", "access_failed", "HTTPError: 404", 404)])
    kept = lodes.keep_complete_years(_flows([2024, 2025]), cov, today=dt.date(2027, 1, 5))
    assert kept.year.tolist() == [2024]
    assert "2025 not published yet" in capsys.readouterr().out


def test_a_half_published_newest_year_is_left_out_whole():
    cov = _coverage([(2025, "main", "published", "", None), (2025, "aux", "access_failed", "HTTPError: 404", 404)])
    assert lodes.keep_complete_years(_flows([2024, 2025]), cov, today=dt.date(2027, 11, 1)).year.tolist() == [2024]


@pytest.mark.parametrize("row,reason", [
    ((2019, "main", "access_failed", "HTTPError: 404", 404), "an older year went missing"),
    ((2025, "main", "access_failed", "ReadTimeout", None), "a timeout is not 'not published'"),
    ((2025, "main", "cannot_compute", "ValueError: LODES block geocodes must contain 15 digits", None),
     "a changed layout must be loud"),
])
def test_every_other_gap_stops_the_build(row, reason):
    with pytest.raises(RuntimeError, match=f"LODES {row[0]} could not be read completely"):
        lodes.keep_complete_years(_flows([2019, 2025]), _coverage([row]), today=dt.date(2027, 1, 5))


def test_fetch_lodes_raises_when_a_cached_partition_is_missing_for_an_old_year(tmp_path, monkeypatch):
    """The published entry point used to return whatever years it could read."""
    def no_network(*args, **kwargs):
        raise lodes.requests.ConnectionError("offline")
    monkeypatch.setattr(lodes.requests, "get", no_network)
    with pytest.raises(RuntimeError, match="could not be read completely"):
        lodes.fetch_lodes("20", years=[2019], cache_dir=tmp_path)


def test_vintage_limit_passes_a_current_table_and_fails_a_lost_year(tmp_path):
    check = next(c for c in validator.ANNUAL_VINTAGE_CHECKS if c["label"] == "lodes")
    assert (check["normal_lag"], check["released_month"]) == (3, 1)
    pd.DataFrame({"year": [2023, 2024]}).to_parquet(tmp_path / "lodes_s20.parquet")
    assert not validator._failures_for_annual_vintages(tmp_path, "20", today=dt.date(2027, 11, 30))
    assert validator._failures_for_annual_vintages(tmp_path, "20", today=dt.date(2028, 1, 15))
    pd.DataFrame({"year": [2022, 2023]}).to_parquet(tmp_path / "lodes_s20.parquet")
    assert validator._failures_for_annual_vintages(tmp_path, "20", today=dt.date(2027, 3, 1))


@pytest.mark.parametrize("state", BLOC)
def test_stored_tables_hold_2024_and_count_out_of_state_workers(state):
    path = OUTPUTS / f"lodes_s{state}.parquet"
    if not path.exists():
        pytest.skip("commuting table not on file")
    flows = pd.read_parquet(path)
    assert int(flows.year.max()) >= 2024
    assert set(flows.partition) == {"main", "aux"} and flows.inbound_complete.all()
    assert flows.job_type.eq("JT00").all()
    # One row per workplace county, home county, year and partition.
    assert not flows.duplicated(["w_county_fips", "h_county_fips", "year", "partition"]).any()
    assert flows.w_county_fips.str.startswith(state).all()
    snapshot = pd.read_parquet(OUTPUTS / f"commute_snapshot_s{state}.parquet")
    assert snapshot.year.eq(flows.year.max()).all() and snapshot.inbound_coverage_complete.all()
    # The snapshot's totals are the flow table's, county by county.
    latest = flows[flows.year.eq(flows.year.max())].groupby("w_county_fips").jobs.sum()
    assert snapshot.set_index("w_county_fips").total_jobs_at_worksite.to_dict() == pytest.approx(latest.to_dict())


def test_stored_tables_agree_on_year_and_coverage_across_states():
    tables = {s: pd.read_parquet(OUTPUTS / f"lodes_s{s}.parquet") for s in BLOC
              if (OUTPUTS / f"lodes_s{s}.parquet").exists()}
    if len(tables) < 2:
        pytest.skip("fewer than two commuting tables on file")
    assert len({int(t.year.max()) for t in tables.values()}) == 1
    assert len({frozenset(t.partition) for t in tables.values()}) == 1
