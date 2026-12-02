"""Commuting labels follow what the table counts: in-state residents only, or workers from every state."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import metro_areas as m  # noqa: E402
from dashboard import commute_wording as wording  # noqa: E402
from pressure_release import read_active, resolve_output  # noqa: E402

OUTPUTS = ROOT / "data" / "outputs"
NAMES = {"20": "Kansas", "29": "Missouri"}


def scope_of(*counties):
    return m.AreaScope("99999", "Test area", counties[0][:2], tuple(counties), tuple(counties))


def _rows(with_other_states, states=("20", "29")):
    """Each state's county: 70 local jobs, 30 from elsewhere in the state, and (optionally) 20 from the other state."""
    records = []
    for state in states:
        other = "29" if state == "20" else "20"
        records += [(f"{state}001", f"{state}001", 70, "main"), (f"{state}001", f"{state}005", 30, "main")]
        if with_other_states is True or (isinstance(with_other_states, (set, tuple)) and state in with_other_states):
            records.append((f"{state}001", f"{other}001", 20, "aux"))
    frame = pd.DataFrame(records, columns=["w_county_fips", "h_county_fips", "jobs", "partition"])
    return frame.assign(year=2024, job_type="JT00")


def test_one_state_page_names_in_state_residents_only_when_that_is_all_the_table_holds():
    scope = scope_of("20001")
    legacy = m.commuting(_rows(False, ("20",)), scope)
    assert wording.single_side_cards(legacy)[0] == ("Jobs located here held by in-state residents, 2024", 100)
    assert "not counted" in wording.in_state_only_warning(legacy, single=True)
    assert "Only workers who live in the workplace's own state" in wording.source_caption(legacy, "all jobs", "complete")

    full = m.commuting(_rows(True, ("20",)), scope)
    title, jobs = wording.single_side_cards(full)[0]
    assert (title, jobs) == ("Jobs located here, 2024", 120)
    assert wording.in_state_only_warning(full, single=True) == ""
    caption = wording.source_caption(full, "all jobs", "complete")
    assert "2024, all jobs." in caption and "including other states" in caption
    assert wording.single_side_cards(full)[2][1] == pytest.approx(100 * 70 / 120)


def test_two_state_page_gives_whole_area_totals_only_when_state_line_commuters_are_counted():
    scope = scope_of("20001", "29001")
    legacy = m.commuting(_rows(False), scope)
    assert wording.whole_area_cards(legacy) == []
    assert "Jobs held by residents of the same state" in wording.side_table(legacy, NAMES)
    assert "no share of jobs held by area residents" in wording.in_state_only_warning(legacy, single=False)

    full = m.commuting(_rows(True), scope)
    table = wording.side_table(full, NAMES)
    assert table["Workplace side"].tolist() == ["Kansas counties", "Missouri counties"]
    assert table["Jobs located there"].tolist() == [120, 120]
    # A Missouri resident working on the Kansas side is a resident of the page's counties.
    assert table["Held by area residents, either state"].tolist() == [90, 90]
    cards = dict(wording.whole_area_cards(full))
    assert cards["Jobs located in the whole area, 2024"] == 240
    assert cards["Of those, held by residents of the area"] == 180
    assert cards["Share held by residents of the area"] == pytest.approx(75.0)


def test_states_that_count_different_workers_are_not_shown_together():
    mixed = _rows({"20"})
    assert wording.states_counting_other_states(mixed, 2024) == {"20": True, "29": False}
    assert wording.mixed_coverage(mixed, 2024)
    assert not wording.mixed_coverage(_rows(True), 2024) and not wording.mixed_coverage(_rows(False), 2024)


def test_limit_line_matches_the_table():
    scope = scope_of("20001")
    assert "Commuting across state lines" in wording.limit_bullet(m.commuting(_rows(False, ("20",)), scope))
    assert "Commuting across state lines" in wording.limit_bullet(None)
    assert "Where this area's residents work" in wording.limit_bullet(m.commuting(_rows(True, ("20",)), scope))


def test_job_universe_is_read_from_the_table():
    assert wording.job_universe(_rows(True)) == "all jobs"
    assert wording.job_universe(_rows(True).assign(job_type="JT01")).startswith("primary jobs")
    assert wording.job_universe(_rows(True).drop(columns="job_type")) == ""
    assert wording.job_universe(None) == ""


@pytest.mark.parametrize("job_type,complete,lead,files", [
    ("JT01", True, "Primary-job residence patterns", "main and auxiliary files"),
    ("JT00", True, "All-jobs residence patterns", "main and auxiliary files"),
    ("JT00", False, "All-jobs residence patterns", "main file (in-state residents only)"),
])
def test_county_panel_text_follows_the_snapshot(job_type, complete, lead, files):
    snapshot = pd.DataFrame({"county_fips": ["001"], "job_type": [job_type], "inbound_coverage_complete": [complete]})
    text = wording.county_panel_text(snapshot)
    assert text["caption"].startswith(lead) and files in text["subtitle"]


def test_stored_metro_areas_show_state_line_commuters_and_never_mix_coverage():
    states = [p.name[len("projections_s"):-len(".parquet")] for p in OUTPUTS.glob("projections_s*.parquet")]

    def stored(name):
        path = resolve_output(OUTPUTS, name, read_active(OUTPUTS))
        return pd.read_parquet(path) if path.exists() else pd.DataFrame()

    checked = 0
    for state in states:
        for code in m.metro_areas_touching(state).cbsa_code:
            scope = m.area_scope(code, state, states)
            rows = m.flow_rows(stored, scope)
            flows = m.commuting(rows, scope)
            if flows is None:
                continue
            checked += 1
            assert not wording.mixed_coverage(rows, flows["year"]), scope.title
            assert flows["crosses_state_lines"], scope.title
            assert flows["year"] >= 2024, scope.title
            assert wording.single_side_cards(flows)[0][0].startswith("Jobs located here, ")
    assert checked or not states
