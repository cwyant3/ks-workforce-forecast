"""The KDOL labor force export parses the same from every format KLIC saves it in."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import parse_manual_kdol_labforce as kdol  # noqa: E402
import refresh_dashboard as driver  # noqa: E402

HEADER = ("Areaname,Area,Areatype,areatypeversion,Stfips,Maparea,Stateabbrv,Periodyear,Periodtype,Period,"
          "Timeperiod,Adjusted,Laborforce,Emplab,Unemp,Unemprate,Clfprate,Emppopratio,Fullperiod,Sortperiod,"
          "Rank,Preliminary,prelim")
ROWS = [
    "Kansas,000000,01,0000,20,20010000000000,KS,2026,03,10,Oct 2026,No,1572150,1512600,59550,3.80,67.8,65.3,20260310,03202610,0,Yes,1",
    "Allen County,000001,04,0000,20,20040000000001,KS,2026,03,10,Oct 2026,No,6131,5878,253,4.10,,,20260310,03202610,1,Yes,1",
    "Wyandotte County,000209,04,0000,20,20040000000209,KS,2026,03,09,Sep 2026,No,81234,77120,4114,5.10,,,20260309,03202609,2,No,0",
    "Allen County,000001,04,0000,20,20040000000001,KS,2025,01,00,2025,No,6100,5850,250,4.10,,,20250100,01202500,1,No,0",
]


def _csv_text():
    return HEADER + "\n" + "\n".join(ROWS) + "\n"


def _write(tmp_path, kind):
    if kind == "csv":
        path = tmp_path / "labforce__99999999.csv"
        path.write_text(_csv_text(), encoding="utf-8")
    elif kind == "csv_bom":
        path = tmp_path / "labforce__99999999.csv"
        path.write_bytes(b"\xef\xbb\xbf" + _csv_text().encode("utf-8"))
    elif kind == "xlsx":
        path = tmp_path / "labforce__99999999.xlsx"
        typed = pd.read_csv(_write(tmp_path, "csv"))
        typed.to_excel(path, index=False, sheet_name="Data")
    elif kind == "html":
        # KLIC's report builder: a bare table whose header sits in <td> cells,
        # saved with an .xls suffix.
        path = tmp_path / "labforce__99999999.xls"
        lines = [HEADER.split(",")] + [row.split(",") for row in ROWS]
        body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in line) + "</tr>" for line in lines)
        path.write_text(f"<table>{body}</table>", encoding="utf-8")
    return path


@pytest.mark.parametrize("kind", ["csv", "csv_bom", "xlsx", "html"])
def test_every_export_format_gives_the_same_counties_and_months(tmp_path, kind):
    if kind == "html":
        # pandas reads the HTML export through lxml, which not every machine has.
        pytest.importorskip("lxml")
    parsed = kdol.parse_kdol_labforce(_write(tmp_path, kind), "20")
    counties = parsed[parsed.Areatype == "04"]
    state = parsed[parsed.Areatype == "01"]

    assert sorted(counties.county_fips.unique()) == ["001", "209"]
    assert len(state) == 1 and state.Laborforce.iloc[0] == 1572150

    monthly = counties[counties.month.notna()]
    assert sorted((monthly.Periodyear * 100 + monthly.month).tolist()) == [202609, 202610]
    # Period 00 is the annual average: kept, but never given a month.
    annual = counties[counties.month.isna()]
    assert len(annual) == 1 and annual.Periodyear.iloc[0] == 2025

    allen = monthly[monthly.county_fips == "001"].iloc[0]
    assert (allen.Laborforce, allen.Emplab, allen.Unemp, allen.Unemprate) == (6131, 5878, 253, 4.10)


def test_csv_and_xlsx_exports_parse_to_identical_tables(tmp_path):
    a = kdol.parse_kdol_labforce(_write(tmp_path, "csv"), "20").reset_index(drop=True)
    b = kdol.parse_kdol_labforce(_write(tmp_path, "xlsx"), "20").reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b, check_dtype=False)


def test_a_different_table_is_refused_by_name(tmp_path):
    path = tmp_path / "labforce__99999999.csv"
    path.write_text("Areaname,Year,Population\nKansas,2025,2950000\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not the KDOL labor force export"):
        kdol.parse_kdol_labforce(path, "20")


def test_driver_picks_the_newest_export_whatever_its_suffix(tmp_path, monkeypatch):
    import os
    cache = tmp_path / "kdol_cache"
    cache.mkdir()
    for age, name in enumerate(["labforce__99999999.csv", "labforce__99999999.xlsx",
                                "labforce__99999999.xls", "labforce__99999999.csv.crdownload"]):
        target = cache / name
        target.write_text("x", encoding="utf-8")
        # The csv is newest among real exports; the partial download is newer still.
        stamp = 1_800_000_000 - 1000 * age if not name.endswith(".crdownload") else 1_900_000_000
        os.utime(target, (stamp, stamp))
    monkeypatch.setattr(driver, "DATA_DIR", tmp_path)

    assert driver.newest_by_mtime(driver.KDOL_LABFORCE_GLOBS).name == "labforce__99999999.csv"
    resolved = driver._resolve_source_files(driver.MANUAL_SOURCES["KDOL labor force"])
    assert resolved == ["kdol_cache/labforce__99999999.csv"]


def test_driver_reports_a_missing_export_as_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "DATA_DIR", tmp_path)
    assert driver.newest_by_mtime(driver.KDOL_LABFORCE_GLOBS) is None
    resolved = driver._resolve_source_files(driver.MANUAL_SOURCES["KDOL labor force"])
    assert resolved == ["kdol_cache/labforce__*.xls*"]
