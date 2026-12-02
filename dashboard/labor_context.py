"""Statewide monthly labor force context from KDOL: one series, one row per month.

KDOL's state table carries a seasonally adjusted and a not seasonally adjusted
row for every month. The county rows on the same page exist only unadjusted,
so the state figures shown beside them use the unadjusted series too. Mixing
the two put two points on every month of the trend chart and left the headline
cards on whichever row happened to sort last.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

NOT_ADJUSTED = "No"
SERIES_LABEL = "not seasonally adjusted"


def state_monthly_series(state_table: pd.DataFrame, adjusted: str = NOT_ADJUSTED) -> pd.DataFrame:
    """Monthly rows of one series, oldest first, with a sortable ``_period`` (year*100 + month).

    Raises when the chosen series still has two rows for a month, so a table
    that changes shape cannot quietly double the chart again. A table without
    the ``Adjusted`` column is taken as already holding one series.
    """
    rows = state_table[state_table["month"].notna()].copy()
    if "Adjusted" in rows.columns:
        rows = rows[rows["Adjusted"].astype(str).str.strip().str.casefold() == adjusted.casefold()]
    rows["_period"] = rows["Periodyear"].astype("Int64") * 100 + rows["month"].astype("Int64")
    if rows["_period"].duplicated().any():
        repeated = sorted(int(p) for p in rows.loc[rows["_period"].duplicated(), "_period"].unique())
        raise ValueError(f"More than one statewide row per month in the labor force table: {repeated[:6]}")
    return rows.sort_values("_period").reset_index(drop=True)


def year_ago(series: pd.DataFrame, column: str) -> float | None:
    """Value of ``column`` twelve months before the latest row; None when absent or not reported."""
    if series.empty:
        return None
    prior = series.loc[series["_period"] == int(series["_period"].iloc[-1]) - 100, column]
    if prior.empty or pd.isna(prior.iloc[0]):
        return None
    return float(prior.iloc[0])


def trend_figure(series: pd.DataFrame, *, rate_color: str, participation_color: str,
                 background: str, months: int = 24) -> go.Figure:
    """Unemployment rate and participation for the last ``months`` months of one series.

    A month KDOL published no estimate for stays on the axis as a gap; the
    lines are not drawn across it.
    """
    recent = series.tail(months)
    labels = (recent["Periodyear"].astype(int).astype(str) + "-"
              + recent["month"].astype(int).astype(str).str.zfill(2))
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(
        x=labels, y=recent["Unemprate"], mode="lines+markers", name="Unemployment Rate (%)",
        line=dict(color=rate_color, width=2.5), marker=dict(size=5), connectgaps=False,
        hovertemplate="<b>%{x}</b><br>Unemp Rate: %{y:.1f}%<extra></extra>"), secondary_y=False)
    fig.add_trace(go.Scatter(
        x=labels, y=recent["Clfprate"], mode="lines+markers", name="LFPR (%)",
        line=dict(color=participation_color, width=2.5, dash="dot"), marker=dict(size=5), connectgaps=False,
        hovertemplate="<b>%{x}</b><br>LFPR: %{y:.1f}%<extra></extra>"), secondary_y=True)
    fig.update_layout(
        title=dict(text=f"Kansas Unemployment Rate &amp; LFPR — Last {len(recent)} Months ({SERIES_LABEL})",
                   font=dict(size=15, color=participation_color)),
        xaxis=dict(title="Month", type="category", tickangle=-45, title_font=dict(color="black"),
                   tickfont=dict(color="black", size=9)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, font=dict(color="black")),
        plot_bgcolor=background, paper_bgcolor="white",
        margin=dict(t=80, b=80, l=60, r=60), hovermode="x unified")
    fig.update_yaxes(title_text="Unemployment Rate (%)", tickformat=".1f", color="black", secondary_y=False)
    fig.update_yaxes(title_text="LFPR (%)", tickformat=".1f", color="black", secondary_y=True)
    return fig
