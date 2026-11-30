"""One county selection carries across the four modes (decision of 2026-11-30), run through the real app."""
from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

APP = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")
MODES = ["Workforce Outlook", "County Brief", "Executive Narrative", "Full Explorer"]


def widget(at, kind, label):
    return next(w for w in getattr(at.sidebar, kind) if w.label == label)


def county(at):
    return widget(at, "selectbox", "County").value


def pick(at, name):
    widget(at, "selectbox", "County").set_value(name).run()
    assert not at.exception
    return at


def set_mode(at, mode):
    widget(at, "radio", "Dashboard mode").set_value(mode).run()
    assert not at.exception
    return at


@pytest.fixture()
def app():
    at = AppTest.from_file(APP, default_timeout=180).run()
    assert not at.exception
    return at


def test_first_load_uses_the_executive_county(app):
    assert county(app) == "Sedgwick County"


def test_a_chosen_county_is_kept_in_every_mode(app):
    pick(app, "Greeley County")
    for mode in MODES[1:] + MODES[:1]:
        set_mode(app, mode)
        assert county(app) == "Greeley County", mode


def test_the_default_county_is_also_kept_on_entering_full_explorer(app):
    # Before the change Full Explorer replaced Sedgwick with the largest county.
    set_mode(app, "Full Explorer")
    assert county(app) == "Sedgwick County"


def test_consecutive_choices_are_each_kept(app):
    for name in ("Greeley County", "Johnson County", "Riley County"):
        pick(app, name)
        assert county(app) == name
    set_mode(app, "Full Explorer")
    assert county(app) == "Riley County"


def test_the_county_survives_a_metro_page_and_another_state(app):
    pick(app, "Greeley County")
    select_by = widget(app, "radio", "Select by")
    select_by.set_value("Metro area").run()
    assert not app.exception
    widget(app, "radio", "Select by").set_value("County").run()
    assert not app.exception and county(app) == "Greeley County"

    widget(app, "selectbox", "State").set_value("Missouri").run()
    assert not app.exception
    missouri_county = county(app)
    assert missouri_county != "Greeley County"
    widget(app, "selectbox", "State").set_value("Kansas").run()
    assert not app.exception and county(app) == "Greeley County"
