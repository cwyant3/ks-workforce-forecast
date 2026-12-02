"""The statewide labor force section shows one series, one point per month."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dashboard.labor_context import state_monthly_series, trend_figure, year_ago  # noqa: E402

COLORS = dict(rate_color="#C0392B", participation_color="#003F87", background="#F5F7FA")


def _state_table(months=30, skip=()):
    """Both series for each month, as KDOL publishes them, in shuffled order, plus an annual row."""
    rows = []
    for i, stamp in enumerate(pd.period_range(end="2026-10", periods=months, freq="M")):
        blank = (stamp.year, stamp.month) in skip
        for adjusted, offset in (("Yes", 0.0), ("No", 0.3)):
            rows.append(dict(Periodyear=stamp.year, month=stamp.month, Adjusted=adjusted,
                             Unemprate=None if blank else 3.0 + offset + i / 100,
                             Clfprate=None if blank else 66.0 + offset,
                             Laborforce=None if blank else 1_500_000 + i))
    rows.append(dict(Periodyear=2025, month=None, Adjusted="No", Unemprate=3.9, Clfprate=66.9,
                     Laborforce=1_555_555))
    table = pd.DataFrame(rows).sample(frac=1, random_state=7).reset_index(drop=True)
    return table.astype({"Periodyear": "Int64", "month": "Int64"})


def test_one_unadjusted_row_per_month_in_order():
    series = state_monthly_series(_state_table())
    assert len(series) == 30
    assert set(series.Adjusted) == {"No"}
    assert series._period.is_monotonic_increasing and series._period.is_unique
    assert int(series._period.iloc[-1]) == 202610
    # The latest row is the unadjusted October value whatever order the file came in.
    assert series.Unemprate.iloc[-1] == pytest.approx(3.0 + 0.3 + 29 / 100)


def test_two_rows_for_a_month_in_one_series_is_refused():
    table = _state_table()
    doubled = pd.concat([table, table[(table.Adjusted == "No") & (table.month == 10)
                                      & (table.Periodyear == 2026)]])
    with pytest.raises(ValueError, match="More than one statewide row per month"):
        state_monthly_series(doubled)


def test_a_table_without_the_adjusted_column_is_one_series():
    table = _state_table()
    single = table[table.Adjusted == "No"].drop(columns="Adjusted")
    assert len(state_monthly_series(single)) == 30


def test_year_ago_reads_the_same_series_twelve_months_back():
    series = state_monthly_series(_state_table())
    assert year_ago(series, "Unemprate") == pytest.approx(3.0 + 0.3 + 17 / 100)


def test_year_ago_is_none_when_that_month_was_not_reported():
    series = state_monthly_series(_state_table(skip={(2025, 10)}))
    assert year_ago(series, "Unemprate") is None
    assert year_ago(state_monthly_series(_state_table(months=6)), "Unemprate") is None


def test_trend_chart_has_24_months_once_each():
    fig = trend_figure(state_monthly_series(_state_table()), **COLORS)
    for trace in fig.data:
        assert len(trace.x) == 24 and len(set(trace.x)) == 24
        assert list(trace.x) == sorted(trace.x)
        assert trace.x[0] == "2024-11" and trace.x[-1] == "2026-10"
    assert "Last 24 Months (not seasonally adjusted)" in fig.layout.title.text


def test_trend_chart_keeps_an_unreported_month_as_a_gap():
    fig = trend_figure(state_monthly_series(_state_table(skip={(2025, 10)})), **COLORS)
    rate = fig.data[0]
    position = list(rate.x).index("2025-10")
    assert pd.isna(rate.y[position])
    assert rate.connectgaps is False
    assert fig.layout.xaxis.type == "category"


def test_stored_kansas_table_gives_a_single_series():
    path = ROOT / "data" / "outputs" / "kdol_labforce_state_s20.parquet"
    if not path.exists():
        pytest.skip("Kansas labor force table not on file")
    series = state_monthly_series(pd.read_parquet(path))
    assert series._period.is_unique
    fig = trend_figure(series, **COLORS)
    assert len(set(fig.data[0].x)) == 24
