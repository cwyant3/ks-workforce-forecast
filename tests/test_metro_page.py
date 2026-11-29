"""The sidebar's county-or-metro choice and the metro area page, run through the real app."""
from pathlib import Path

import pandas as pd
import pytest

import metro_areas as m
from dashboard.metro_areas import (area_option_label, change_reading, county_names, member_table,
                                   overview_table)
from pressure_release import read_active, resolve_output

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "dashboard" / "app.py")
OUTPUTS = ROOT / "data" / "outputs"
STATES = {"Kansas": "20", "Missouri": "29", "Colorado": "08", "Nebraska": "31", "Oklahoma": "40"}
ON_FILE = sorted(p.stem.split("_s")[1] for p in OUTPUTS.glob("projections_s*.parquet"))
NAMES = {v: k for k, v in STATES.items()}
MODES = ["Workforce Outlook", "County Brief", "Executive Narrative", "Full Explorer"]


def stored(name):
    path = resolve_output(OUTPUTS, name, read_active(OUTPUTS))
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


def widget(at, kind, label):
    return next(w for w in getattr(at.sidebar, kind) if w.label == label)


def open_state(state, select_by="Metro area"):
    at = AppTest.from_file(APP, default_timeout=180).run()
    if state != "Kansas":
        widget(at, "selectbox", "State").set_value(state).run()
    if select_by != "County":
        widget(at, "radio", "Select by").set_value(select_by).run()
    assert not at.exception
    return at


def test_county_is_the_default_and_modes_are_unchanged():
    at = AppTest.from_file(APP, default_timeout=180).run()
    assert not at.exception
    assert widget(at, "radio", "Select by").value == "County"
    assert [s.label for s in at.sidebar.selectbox] == ["State", "County"]
    mode = widget(at, "radio", "Dashboard mode")
    assert list(mode.options) == MODES and not mode.disabled


@pytest.mark.parametrize("state", list(STATES))
def test_every_listed_metro_area_renders(state):
    fips = STATES[state]
    at = open_state(state)
    assert [s.label for s in at.sidebar.selectbox] == ["State", "Metro area"]
    assert widget(at, "radio", "Dashboard mode").disabled
    listing = m.metro_areas_touching(fips)
    other = [t for t in at.sidebar.toggle if t.label.startswith("Include other areas")]
    assert bool(other) == (not listing.targeted.all())
    assert list(widget(at, "selectbox", "Metro area").options) == [
        area_option_label(c, fips, ON_FILE) for c in listing.cbsa_code[listing.targeted]]
    if other:
        other[0].set_value(True).run()
        assert len(widget(at, "selectbox", "Metro area").options) == len(listing)
    for code in listing.cbsa_code:
        widget(at, "selectbox", "Metro area").set_value(code).run()
        assert not at.exception, (state, code, [e.value for e in at.exception])
        scope = m.area_scope(code, fips, ON_FILE)
        assert at.title[0].value == scope.title
        text = " ".join(x.value for x in at.markdown)
        assert scope.status(NAMES) in text and f"CBSA {code}" in text
        partial = [w.value for w in at.warning if w.value.startswith("**Partial area.**")]
        assert bool(partial) == (not scope.complete)
        if partial:
            assert f"{len(scope.included)} of {len(scope.member_counties)}" in partial[0]
            assert "not a total for the metropolitan area" in partial[0]
        headings = [x.value for x in at.markdown if x.value.startswith("### ")]
        assert len([h for h in headings if h[4].isdigit()]) == 10
        # No model range is ever drawn or tabulated on the page.
        assert not [x for x in at.markdown if "p10" in x.value or "p90" in x.value]


def test_whole_metro_is_the_default_and_in_state_view_is_optional():
    at = open_state("Kansas")
    widget(at, "selectbox", "Metro area").set_value("28140").run()
    assert any("whole metro area across Kansas and Missouri" in i.value for i in at.info)
    assert not [w for w in at.warning if w.value.startswith("**Partial area.**")]
    only = widget(at, "toggle", "Kansas counties only")
    assert only.value is False
    only.set_value(True).run()
    assert not at.exception
    partial = [w.value for w in at.warning if w.value.startswith("**Partial area.**")]
    assert partial and "5 of 14" in partial[0] and "switched on in the sidebar" in partial[0]


def test_page_reloads_a_stale_copy_of_the_root_module(monkeypatch):
    """A hosted server can re-import the page while keeping an older root module in memory."""
    import importlib
    import dashboard.metro_areas as page
    monkeypatch.delattr(m, "area_range")
    assert not hasattr(m, "area_range")
    importlib.reload(page)
    assert all(hasattr(page.areas, name) for name in page.REQUIRED_FROM_ROOT)
    assert hasattr(m, "area_range")  # the same module object, reloaded in place


def range_lines(at):
    return [x.value for x in at.markdown if "80% model range:**" in x.value]


def test_range_is_drawn_for_one_state_and_for_a_whole_area_across_two():
    at = open_state("Kansas")
    widget(at, "selectbox", "Metro area").set_value("48620").run()
    assert len(range_lines(at)) == 2  # working-age and participating residents
    assert any("80% model range" in c.value for c in at.caption)
    assert not any("share one statewide migration draw" in c.value for c in at.caption)
    widget(at, "selectbox", "Metro area").set_value("28140").run()
    whole = range_lines(at)
    assert len(whole) == 2
    stated = [c.value for c in at.caption if "Kansas and Missouri share one statewide migration draw" in c.value]
    assert len(stated) == 2 and all("Each state's side is shown below" in c for c in stated)
    widget(at, "toggle", "Kansas counties only").set_value(True).run()
    assert not at.exception and len(range_lines(at)) == 2 and range_lines(at) != whole
    assert not any("share one statewide migration draw" in c.value for c in at.caption)


def test_partial_area_shows_a_range_for_the_counties_on_the_page():
    at = open_state("Nebraska")
    widget(at, "selectbox", "Metro area").set_value("36540").run()
    assert len(range_lines(at)) == 2
    label, values = range_lines(at)[0].split(":** ")
    low, high = (float(x.replace(",", "")) for x in values.split(" to "))
    year = label.lstrip("*").split()[0]
    median = float(next(x for x in at.metric if x.label == f"{year} median").value.replace(",", ""))
    assert low < median < high


def test_single_state_area_has_no_in_state_toggle():
    at = open_state("Kansas")
    widget(at, "selectbox", "Metro area").set_value("48620").run()
    assert not [t for t in at.sidebar.toggle if t.label.endswith("counties only")]


@pytest.mark.parametrize("state", list(STATES))
def test_county_modes_still_render(state):
    at = open_state(state, select_by="County")
    for mode in MODES:
        widget(at, "radio", "Dashboard mode").set_value(mode).run()
        assert not at.exception, (state, mode, [e.value for e in at.exception])
        assert [s.label for s in at.sidebar.selectbox] == ["State", "County"]


def test_member_table_lists_counties_not_on_the_page():
    scope = m.area_scope("36540", "31", ON_FILE)
    table = member_table(scope, m.county_rows(stored, "projections", scope), NAMES)
    assert len(table) == len(scope.member_counties)
    off = table[table["On this page"].eq("No")]
    assert len(off) == len(scope.missing) and off["Working-age base"].isna().all()
    assert table.loc[table["On this page"].eq("Yes"), "Working-age base"].notna().all()


def test_overview_counts_a_shared_area_whole_under_both_states():
    kansas = overview_table(stored, "20", ON_FILE, ["28140"], NAMES).iloc[0]
    missouri = overview_table(stored, "29", ON_FILE, ["28140"], NAMES).iloc[0]
    assert kansas["Counties on page"] == missouri["Counties on page"] == 14
    assert kansas["Working-age base"] == missouri["Working-age base"]
    assert kansas["Labor force"] == missouri["Labor force"]
    partial = overview_table(stored, "29", ON_FILE, ["41180"], NAMES).iloc[0]
    assert partial["Coverage"].startswith("Partial: 7 of 15")


def tables_with(at, column_suffix):
    return [d.value for d in at.dataframe if any(str(c).endswith(column_suffix) for c in d.value.columns)]


def test_whole_cross_state_metro_shows_each_side_with_its_own_range():
    at = open_state("Kansas")
    widget(at, "selectbox", "Metro area").set_value("28140").run()
    sides = tables_with(at, "80% range")
    assert len(sides) == 2  # working-age and participating residents
    for table in sides:
        assert table.State.tolist() == ["Kansas", "Missouri"]
        column = next(c for c in table.columns if c.endswith("80% range"))
        for text, median in zip(table[column], table[column.split()[0]]):
            low, high = (float(x.replace(",", "")) for x in text.split(" to "))
            assert low < median < high
    # The whole area has its own range: wider than either side, narrower than the two side ranges added.
    for line, table in zip(range_lines(at), sides):
        low, high = (float(x.replace(",", "")) for x in line.split(":** ")[1].split(" to "))
        column = next(c for c in table.columns if c.endswith("80% range"))
        bounds = [[float(x.replace(",", "")) for x in text.split(" to ")] for text in table[column]]
        widths = [b - a for a, b in bounds]
        assert max(widths) < high - low < sum(widths)
        assert sum(a for a, _ in bounds) < low and high < sum(b for _, b in bounds)


def test_change_section_compares_counties_and_groups():
    at = open_state("Kansas")
    widget(at, "selectbox", "Metro area").set_value("28140").run()
    assert any(x.value.startswith("### 4. Where the change is") for x in at.markdown)
    groups = next(d.value for d in at.dataframe if "Group" in d.value.columns)
    assert groups.Group.tolist() == ["Kansas counties", "Missouri counties", "Central counties", "Outlying counties"]
    assert groups.Counties.iloc[:2].sum() == groups.Counties.iloc[2:].sum() == 14
    share = next(c for c in groups.columns if c.startswith("Share, 2"))
    assert groups[share].iloc[:2].sum() == pytest.approx(100) and groups[share].iloc[2:].sum() == pytest.approx(100)
    scope = m.area_scope("28140", "20", ON_FILE)
    counties = m.county_change(m.county_rows(stored, "projections", scope), scope)
    assert groups.Change.iloc[:2].sum() == pytest.approx(counties.change.sum())


def test_one_county_area_says_there_is_no_shift_to_show():
    at = open_state("Kansas")
    widget(at, "selectbox", "Metro area").set_value("29940").run()
    assert any("one county" in i.value for i in at.info)
    assert not [d for d in at.dataframe if "Group" in d.value.columns]


def test_change_reading_names_the_largest_gain_and_loss():
    scope = m.area_scope("48620", "20", ON_FILE)
    counties = m.county_change(m.county_rows(stored, "projections", scope), scope)
    labels = pd.Series(county_names(counties, scope.cross_state))
    text = change_reading(counties, labels, 2035)
    assert labels[counties.change.idxmax()] in text and f"{len(counties)} counties" in text
    if (counties.change < 0).any():
        assert labels[counties.change.idxmin()] in text
    both = m.area_scope("28140", "20", ON_FILE)
    named = county_names(m.county_change(m.county_rows(stored, "projections", both), both), True)
    assert "Johnson County, KS" in named and "Jackson County, MO" in named  # state shown on a two-state page
    assert all("," not in name for name in labels)                          # and left off a one-state page
