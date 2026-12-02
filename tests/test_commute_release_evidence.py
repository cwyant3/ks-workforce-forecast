"""Commuting evidence for a county release is staged by script and carries one year."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import build_county_pressure as release  # noqa: E402
import stage_lodes_inbound as inbound  # noqa: E402
from dashboard.commute_wording import release_commuting_label  # noqa: E402


def _partition(root, part, rows, year=2024):
    path = root / f"ks_od_{part}_JT01_{year}.csv.gz"
    pd.DataFrame(rows, columns=["w_geocode", "h_geocode", "S000"]).to_csv(path, index=False, compression="gzip")


def test_inbound_evidence_is_built_from_main_and_aux(tmp_path):
    _partition(tmp_path, "main", [("201730000000001", "201730000000001", 60), ("201730000000001", "200150000000001", 30)])
    _partition(tmp_path, "aux", [("201730000000001", "400010000000001", 10)])
    tables = inbound.build(2024, tmp_path, ["20173"], download=False)

    assert set(tables) == {"lodes_flows.parquet", "commute_snapshot.parquet", "lodes_observations.parquet"}
    flows, snapshot, observations = (tables[n] for n in ("lodes_flows.parquet", "commute_snapshot.parquet",
                                                         "lodes_observations.parquet"))
    assert flows.job_type.eq("JT01").all() and set(flows.partition) == {"main", "aux"} and flows.year.eq(2024).all()
    row = snapshot.iloc[0]
    assert (row.total_jobs_at_worksite, row.jobs_workers_imported, row.year) == (100, 40, 2024)
    total = observations[observations.measure_id.eq("total_jobs_at_worksite")].iloc[0]
    assert total.estimate == 100 and total.reference_label == "LODES 2024 primary jobs"
    assert str(total.period_end)[:4] == "2024"


def test_inbound_evidence_is_refused_without_the_aux_file(tmp_path):
    _partition(tmp_path, "main", [("201730000000001", "201730000000001", 60)])
    with pytest.raises(RuntimeError, match="could not be read completely"):
        inbound.build(2024, tmp_path, ["20173"], download=False)


def test_inbound_evidence_is_refused_when_a_county_has_no_rows(tmp_path):
    _partition(tmp_path, "main", [("201730000000001", "201730000000001", 60)])
    _partition(tmp_path, "aux", [("201730000000001", "400010000000001", 10)])
    with pytest.raises(RuntimeError, match="no workplace rows for 1 counties"):
        inbound.build(2024, tmp_path, ["20173", "20015"], download=False)


def test_resident_evidence_year_is_read_from_the_folder(tmp_path):
    assert release.resident_flow_year(tmp_path) is None
    (tmp_path / "lodes_resident_flows_2024.parquet").write_bytes(b"")
    (tmp_path / "lodes_resident_flows_notes.parquet").write_bytes(b"")   # not a year: ignored
    assert release.resident_flow_year(tmp_path) == 2024
    (tmp_path / "lodes_resident_flows_2023.parquet").write_bytes(b"")
    with pytest.raises(ValueError, match="More than one year of resident outbound evidence"):
        release.resident_flow_year(tmp_path)


def test_commuting_years_and_caption_follow_the_release():
    rows = pd.DataFrame({"source_id": ["lodes", "lodes", "qcew"], "geography_id": ["20173", "20015", "20173"],
                         "period_end": ["2024-12-31", "2024-12-31", "2025-12-31"]})
    assert release.commuting_years(rows) == {2024}
    assert release.commuting_years(pd.DataFrame({"x": [1]})) == set()
    assert release_commuting_label(rows, "20173") == "LODES 2024 primary jobs"
    mixed = pd.concat([rows, pd.DataFrame({"source_id": ["lodes"], "geography_id": ["20173"],
                                           "period_end": ["2023-12-31"]})])
    assert release_commuting_label(mixed, "20173") == "LODES primary jobs"
    assert release_commuting_label(None) == "LODES primary jobs"


def test_no_commuting_caption_names_a_fixed_year():
    source = (ROOT / "dashboard" / "pressure_charts.py").read_text(encoding="utf-8")
    assert "LODES 2023" not in source and "LODES 2024" not in source
    builder = (ROOT / "build_county_pressure.py").read_text(encoding="utf-8")
    assert "lodes_resident_flows_2023" not in builder and "lodes_resident_coverage_2023" not in builder
