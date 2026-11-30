"""The dashboard's name appears in its titles with the state after it (Chris, 2026-11-28 and 2026-11-30)."""
from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

APP_PATH = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"
NAME = "WSU Tech Strategic Workforce Partnership Dashboard"


def test_no_title_is_built_from_the_old_name():
    source = APP_PATH.read_text(encoding="utf-8")
    assert f'DASHBOARD_NAME = "{NAME}"' in source
    assert "page_title=DASHBOARD_NAME" in source
    assert "} Workforce Dashboard" not in source
    assert "Workforce Funnel Dashboard" not in source


def test_full_explorer_heading_shows_the_name_and_the_state():
    at = AppTest.from_file(str(APP_PATH), default_timeout=180).run()
    mode = next(w for w in at.sidebar.radio if w.label == "Dashboard mode")
    mode.set_value("Full Explorer").run()
    assert not at.exception
    headings = [m.value for m in at.markdown if "<h1>" in m.value]
    assert any(f"{NAME} · Kansas" in value for value in headings)
