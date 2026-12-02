"""A refresh named for one source leaves every other table as it was."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import refresh_dashboard as driver  # noqa: E402
import refresh_scope as scope  # noqa: E402
from refresh_scope import OutputGuard  # noqa: E402

TABLES = {
    "jolts.parquet": pd.DataFrame({"year": [2026, 2026], "month": [7, 8], "value": [4.5, 4.4]}),
    "jolts_vacancy_rates.parquet": pd.DataFrame({"year": [2025], "rate": [4.6]}),
    "lodes_s20.parquet": pd.DataFrame({"w": ["20001", "20003"], "jobs": [10, 20]}),
    "acs_combined_s20.parquet": pd.DataFrame({"county_fips": ["001"], "pop": [12000.0]}),
    "sector_projections_s20.parquet": pd.DataFrame({"sector": ["Manufacturing"], "emp_proj": [100.0]}),
    "sector_projections_s29.parquet": pd.DataFrame({"sector": ["Manufacturing"], "emp_proj": [300.0]}),
}


def _outputs(tmp_path):
    out = tmp_path / "data" / "outputs"
    out.mkdir(parents=True)
    for name, frame in TABLES.items():
        frame.to_parquet(out / name, index=False)
    (out / "county_summary_s20.csv").write_text("county_fips,pop\n001,12000\n", encoding="utf-8")
    return out


def _rewrite_same_content(path):
    """Same rows and columns, different file bytes, as a pipeline rerun produces."""
    before = path.read_bytes()
    pd.read_parquet(path).to_parquet(path, index=False, compression="gzip")
    assert path.read_bytes() != before


def _guard(tmp_path, out, sources, **kwargs):
    return OutputGuard.take(out, tmp_path / "snapshot", sources, **kwargs)


def test_single_source_run_keeps_its_own_table_and_restores_the_rest(tmp_path):
    out = _outputs(tmp_path)
    original = {p.name: p.read_bytes() for p in out.iterdir()}
    guard = _guard(tmp_path, out, ["jolts"])

    # The pipeline rewrites everything: new JOLTS months, an unrelated table
    # changed by newer code, and the others with the same content.
    pd.concat([TABLES["jolts.parquet"], pd.DataFrame({"year": [2026], "month": [9], "value": [4.6]})]
              ).to_parquet(out / "jolts.parquet", index=False)
    TABLES["lodes_s20.parquet"].assign(job_type="JT00").to_parquet(out / "lodes_s20.parquet", index=False)
    for name in ("jolts_vacancy_rates.parquet", "acs_combined_s20.parquet", "sector_projections_s20.parquet"):
        _rewrite_same_content(out / name)
    guard.settle()

    assert set(guard.changed) == {"jolts.parquet"}
    assert len(pd.read_parquet(out / "jolts.parquet")) == 3
    assert set(guard.held_back) == {"lodes_s20.parquet"}
    assert guard.identical == {"jolts_vacancy_rates.parquet", "acs_combined_s20.parquet",
                               "sector_projections_s20.parquet"}
    for name, data in original.items():
        if name != "jolts.parquet":
            assert (out / name).read_bytes() == data, name
    report = "\n".join(guard.report("sources=jolts"))
    assert "HELD BACK (1)" in report and "lodes_s20.parquet" in report
    assert "put back byte for byte: 3" in report


def test_full_refresh_holds_nothing_back_but_undoes_identical_rewrites(tmp_path):
    out = _outputs(tmp_path)
    unchanged = (out / "acs_combined_s20.parquet").read_bytes()
    guard = _guard(tmp_path, out, None)
    TABLES["lodes_s20.parquet"].assign(job_type="JT00").to_parquet(out / "lodes_s20.parquet", index=False)
    _rewrite_same_content(out / "acs_combined_s20.parquet")
    guard.settle()

    assert set(guard.changed) == {"lodes_s20.parquet"} and not guard.held_back
    assert "job_type" in pd.read_parquet(out / "lodes_s20.parquet")
    assert (out / "acs_combined_s20.parquet").read_bytes() == unchanged


def test_allow_unrelated_changes_keeps_them(tmp_path):
    out = _outputs(tmp_path)
    guard = _guard(tmp_path, out, ["jolts"], hold_back=False)
    TABLES["lodes_s20.parquet"].assign(job_type="JT00").to_parquet(out / "lodes_s20.parquet", index=False)
    guard.settle()
    assert set(guard.changed) == {"lodes_s20.parquet"} and not guard.held_back


def test_a_state_table_is_in_scope_for_every_state(tmp_path):
    out = _outputs(tmp_path)
    guard = _guard(tmp_path, out, ["qcew"])
    for name in ("sector_projections_s20.parquet", "sector_projections_s29.parquet"):
        TABLES[name].assign(emp_proj=999.0).to_parquet(out / name, index=False)
    # Settled after each state, as the driver does.
    guard.settle()
    guard.settle()
    assert set(guard.changed) == {"sector_projections_s20.parquet", "sector_projections_s29.parquet"}
    assert not guard.held_back


def test_new_tables_are_kept_and_a_removed_table_comes_back(tmp_path):
    out = _outputs(tmp_path)
    guard = _guard(tmp_path, out, ["jolts"])
    pd.DataFrame({"a": [1]}).to_parquet(out / "pc_occ_proj_s20.parquet", index=False)
    (out / "lodes_s20.parquet").unlink()
    guard.settle()
    assert guard.created == {"pc_occ_proj_s20.parquet"} and (out / "pc_occ_proj_s20.parquet").exists()
    assert (out / "lodes_s20.parquet").exists() and "lodes_s20.parquet" in guard.held_back


def test_a_changed_csv_outside_the_scope_is_restored(tmp_path):
    out = _outputs(tmp_path)
    guard = _guard(tmp_path, out, ["jolts"])
    (out / "county_summary_s20.csv").write_text("county_fips,pop\n001,13000\n", encoding="utf-8")
    guard.settle()
    assert "county_summary_s20.csv" in guard.held_back
    assert "12000" in (out / "county_summary_s20.csv").read_text(encoding="utf-8")


def test_scopes_cover_every_source_the_driver_accepts():
    assert set(driver.SOURCE_CACHES) == set(scope.SOURCE_OUTPUTS)
    assert scope.allowed_patterns(None) == ("*",)
    assert scope.allowed_patterns(["acs"]) == ("*",)
    with pytest.raises(KeyError):
        scope.allowed_patterns(["not-a-source"])


def test_manual_run_may_change_manual_tables_only(tmp_path):
    out = _outputs(tmp_path)
    guard = _guard(tmp_path, out, ["none"])
    for name in ("kdol_labforce_state_s20.parquet", "ks_occ_proj_state_s20.parquet", "ssa_disability_s20.parquet",
                 "participation_s20.parquet", "bls_proj_occupations.parquet"):
        assert guard.in_scope(name), name
    for name in ("jolts.parquet", "lodes_s20.parquet", "sector_projections_s20.parquet",
                 "projections_s20.parquet", "acs_combined_s20.parquet"):
        assert not guard.in_scope(name), name


def test_every_committed_output_table_has_an_owner_or_is_never_rewritten():
    """A table no source claims would be held back on every single-source run; name the ones meant to be."""
    outputs = ROOT / "data" / "outputs"
    if not outputs.exists():
        pytest.skip("no output tables on file")
    claimed = [p for patterns in scope.SOURCE_OUTPUTS.values() for p in patterns if p != "*"]
    from fnmatch import fnmatch
    base_only = ("acs_combined_s", "projections_s", "county_summary_s", "state_projection_s",
                 "ksde.parquet", "ksde_youth_adjustment_s",          # acs / ksde: whole-forecast sources
                 "metro_projection_", "pressure-current.json", "_refresh_log_")  # not written by the pipeline
    unowned = sorted(p.name for p in outputs.iterdir() if p.is_file()
                     and not any(fnmatch(p.name, pattern) for pattern in claimed)
                     and not p.name.startswith(base_only))
    assert unowned == []


def test_driver_settles_between_the_pipeline_and_validation(tmp_path, monkeypatch, capsys):
    out = _outputs(tmp_path)
    original_lodes = (out / "lodes_s20.parquet").read_bytes()
    monkeypatch.setattr(driver, "BASE_DIR", tmp_path)
    monkeypatch.setattr(driver, "DATA_DIR", tmp_path / "data")
    seen_at_validation = {}

    class Done:
        returncode = 0

    def fake_run(command, **kwargs):
        if "run_forecast.py" in command:
            pd.concat([TABLES["jolts.parquet"], pd.DataFrame({"year": [2026], "month": [9], "value": [4.6]})]
                      ).to_parquet(out / "jolts.parquet", index=False)
            TABLES["lodes_s20.parquet"].assign(job_type="JT00").to_parquet(out / "lodes_s20.parquet", index=False)
            _rewrite_same_content(out / "acs_combined_s20.parquet")
        if "scripts/validate_outputs.py" in command:
            seen_at_validation["lodes"] = (out / "lodes_s20.parquet").read_bytes()
        return Done()

    monkeypatch.setattr(driver.subprocess, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["refresh_dashboard.py", "--sources", "jolts", "--states", "20", "--skip-tests"])
    assert driver.main() == 0

    assert seen_at_validation["lodes"] == original_lodes          # restored before validation ran
    assert (out / "lodes_s20.parquet").read_bytes() == original_lodes
    assert len(pd.read_parquet(out / "jolts.parquet")) == 3
    printed = capsys.readouterr().out
    assert "HELD BACK (1)" in printed and "1 table(s) HELD BACK" in printed
    assert "put back byte for byte: 1" in printed
