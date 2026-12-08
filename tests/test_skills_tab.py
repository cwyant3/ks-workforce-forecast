"""The Skills tab renders every view through the real app without an exception."""
import re
from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "dashboard" / "app.py")
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "outputs" / "occupation_skill_profile.parquet").exists(),
                                reason="O*NET tables not built")


def _radio(at, key):
    return next(w for w in at.radio if w.key == key)


@pytest.fixture(scope="module")
def app():
    at = AppTest.from_file(APP, default_timeout=240).run()
    next(w for w in at.sidebar.radio if w.label == "Dashboard mode").set_value("Full Explorer").run()
    assert not at.exception
    return at


def test_every_skills_view_renders(app):
    from dashboard.skills_tab import VIEWS
    for view in VIEWS:
        _radio(app, "skills_view").set_value(view).run()
        assert not app.exception, (view, app.exception)
        titles = " ".join(m.value for m in app.markdown)
        assert "Skills" in titles


def test_matcher_reads_pasted_text_locally(app):
    _radio(app, "skills_view").set_value("Skills matcher").run()
    _radio(app, "skills_m_mode").set_value("Paste a job description").run()
    box = next(w for w in app.text_area if w.key == "skills_m_text")
    box.set_value("Maintenance electrician: troubleshooting, repairing and installation of motor controls; "
                  "programming Allen-Bradley controllers in Rockwell RSLogix.").run()
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "Troubleshooting" in text and "RSLogix" in text
    scores = [p.value for p in app.get("progress")]
    assert len(scores) == 5 and scores == sorted(scores, reverse=True)


def test_ladder_lists_feeders_for_a_chosen_career(app):
    from dashboard.skills_tab import LADDER_MODES
    _radio(app, "skills_view").set_value("Career ladder").run()
    _radio(app, "skills_lad_mode").set_value(LADDER_MODES[0]).run()
    pick = next(w for w in app.selectbox if w.key == "skills_fd_target")
    pick.set_value(next(o for o in pick.options if o.endswith("(29-1141.00)"))).run()
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "Critical skills (12)" in text and "Feeders from O\\*NET" in text
    next(w for w in app.slider if w.key == "skills_fd_n").set_value(20).run()
    next(w for w in app.toggle if w.key == "skills_fd_strict").set_value(True).run()
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    shown = int(re.search(r"Critical skills \((\d+)\)", text).group(1))
    assert 12 < shown <= 20
    pick = next(w for w in app.selectbox if w.key == "skills_fd_target")
    pick.set_value(next(o for o in pick.options if o.startswith("Dishwashers ("))).run()
    assert not app.exception
    assert any("too few to sort feeders" in i.value for i in app.info)


def test_ladder_bundle_checklist_reaches_top_rung(app):
    from dashboard.skills_tab import LADDER_MODES
    _radio(app, "skills_view").set_value("Career ladder").run()
    _radio(app, "skills_lad_mode").set_value(LADDER_MODES[1]).run()
    boxes = [c for c in app.checkbox if c.key and c.key.startswith("skills_lad_mod_")]
    assert boxes
    for box in boxes:
        box.check().run()
    assert not app.exception
    assert any("All modules complete" in s.value for s in app.success)
