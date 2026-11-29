"""Metro area page: one metropolitan statistical area built from the county tables on file.

The whole area is shown by default, across state lines, whenever every member
county's state has tables on file. Otherwise the counties on file are shown and
the area is labelled partial. Arithmetic rules live in ``metro_areas`` (root).
"""
from __future__ import annotations

import importlib

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import metro_areas as areas

# The hosted server picks up a code push by re-importing this page, but it can
# keep the copy of the root module it loaded before the push. On 2026-11-28 that
# left the page calling a function the cached copy did not have. Reload the
# root module whenever it lacks what this page uses.
REQUIRED_FROM_ROOT = ("area_scope", "county_rows", "working_age_forecast", "area_range", "RANGE_MEASURES",
                      "county_change", "group_change", "side_ranges", "combine_state_sides", "COMBINED_TABLE")
if not all(hasattr(areas, name) for name in REQUIRED_FROM_ROOT):
    areas = importlib.reload(areas)

from dashboard.pressure_charts import BLUE, GOLD, TEAL, draw, horizontal, style
from dashboard.responsive import metric_columns
from fetch_lodes import FIPS_TO_ABBR
from fetch_qcew import SECTOR_DISPLAY_NAMES
from geography import county_label

GRAY = "#8A94A0"
RANGE_FILL = "rgba(54,129,107,0.18)"  # TEAL at low opacity
SELECT_BY_COUNTY, SELECT_BY_METRO = "County", "Metro area"


def _abbr(state):
    return FIPS_TO_ABBR.get(state, state).upper()


def _n(value, digits=0, suffix=""):
    return "Not available" if value is None or pd.isna(value) else f"{value:,.{digits}f}{suffix}"


def _change(start, end):
    if start is None or end is None or pd.isna(start) or pd.isna(end) or not start:
        return None
    return 100 * (end / start - 1)


def _signed(value):
    return "Not available" if value is None or pd.isna(value) else f"{value:+.1f}%"


def _place(fips):
    label = county_label(fips)
    return f"{label}, KS" if str(fips).startswith("20") and not label.startswith("County FIPS") else label


def acs_period(base_year):
    return f"ACS {int(base_year) - 4}-{int(base_year)} 5-year"


def area_option_label(code, state_fips, on_file):
    scope = areas.area_scope(code, state_fips, on_file)
    return scope.title if scope.complete else f"{scope.title} (partial)"


def member_table(scope, proj, state_names) -> pd.DataFrame:
    """Every member county, including those in states with no tables on file."""
    rows = areas.members(scope.cbsa_code)
    base = proj.drop_duplicates("fips5").set_index("fips5").workforce_base if not proj.empty else pd.Series(dtype=float)
    last = int(proj.year.max()) if not proj.empty else None
    end = proj[proj.year.eq(last)].set_index("fips5").p50 if last else pd.Series(dtype=float)
    table = pd.DataFrame({
        "County": rows.county_name.values,
        "State": [state_names.get(s, s) for s in rows.state_fips],
        "OMB status": rows.central_outlying.values,
        "On this page": ["Yes" if c in scope.included else "No" for c in rows.county_fips5],
        "Working-age base": [base.get(c) if c in scope.included else None for c in rows.county_fips5],
        "Median forecast, last year": [end.get(c) if c in scope.included else None for c in rows.county_fips5],
    })
    table["Change"] = [_change(a, b) for a, b in zip(table["Working-age base"], table["Median forecast, last year"])]
    return table


def overview_table(reader, state_fips, on_file, codes, state_names) -> pd.DataFrame:
    """One row per listed area for the selected state, each on its own default scope."""
    rows = []
    for code in codes:
        scope = areas.area_scope(code, state_fips, on_file)
        proj = areas.county_rows(reader, "projections", scope)
        forecast = areas.working_age_forecast(proj, scope)
        years = forecast["years"]
        base = areas.base_population(proj, scope)
        end = float(years.value.iloc[-1]) if not years.empty else None
        laus = areas.labor_force(areas.county_rows(reader, "laus", scope), scope)
        latest = laus.iloc[-1] if not laus.empty else None
        rows.append({
            "Metro area": scope.title,
            "Coverage": scope.status(state_names),
            "Counties on page": len(scope.included),
            "Working-age base": base,
            "Median forecast, last year": end,
            "Change": _change(base, end),
            "Labor force": None if latest is None else float(latest.labor_force),
            "Unemployment rate": None if latest is None else float(latest.unemployment_rate),
        })
    return pd.DataFrame(rows)


def select_area(slot, state_fips, state_name, on_file):
    """Fill the sidebar slot under State; return (cbsa_code, whole_area) or None."""
    listing = areas.metro_areas_touching(state_fips)
    with slot.container():
        if listing.empty:
            st.caption(f"No metropolitan statistical area has a county in {state_name}.")
            return None
        other_key = f"metro_other_{state_fips}"
        others = listing[~listing.targeted]
        shown = listing if st.session_state.get(other_key, False) else listing[listing.targeted]
        code = st.selectbox("Metro area", list(shown.cbsa_code), key=f"metro_area_{state_fips}",
                            format_func=lambda c: area_option_label(c, state_fips, on_file))
        if not others.empty:
            st.toggle(f"Include other areas touching {state_name} ({len(others)})", key=other_key,
                      help="Areas where the state holds a small share of the residents: "
                           + "; ".join(others.cbsa_title) + ".")
        whole = True
        if areas.area_scope(code, state_fips, on_file).cross_state:
            whole = not st.toggle(f"{state_name} counties only", key=f"metro_instate_{state_fips}",
                                  help="Off (default): the whole metro area across state lines.")
        st.caption("Metro areas are whole-county groups: OMB Bulletin No. 23-01, July 2023.")
    return code, whole


def _line(frame, columns, title, key, y_title):
    fig = go.Figure()
    for column, (name, color) in columns.items():
        fig.add_trace(go.Scatter(x=frame["year"], y=frame[column], mode="lines+markers", name=name,
                                 line=dict(color=color, width=2.5), marker=dict(size=5),
                                 hovertemplate="%{x}: %{y:,.0f}<extra>" + name + "</extra>"))
    style(fig, height=300)
    fig.update_layout(showlegend=len(columns) > 1, yaxis_title=y_title)
    fig.update_xaxes(tickmode="linear", dtick=1)
    fig.update_yaxes(tickformat=",")
    st.markdown(f"**{title}**")
    draw(fig, key)


def _banded(band, label, title, key):
    """Median of the area's simulations with the 80% model range behind it."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=list(band.year) + list(band.year[::-1]), y=list(band.p90) + list(band.p10[::-1]),
                             fill="toself", fillcolor=RANGE_FILL, line=dict(color="rgba(255,255,255,0)"),
                             name="80% model range", hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=band.year, y=band.p50, mode="lines+markers", name="Median",
                             line=dict(color=TEAL, width=2.5), marker=dict(size=5),
                             customdata=band[["p10", "p90"]].to_numpy(),
                             hovertemplate="%{x}: median %{y:,.0f}<br>80% range %{customdata[0]:,.0f} to "
                                           "%{customdata[1]:,.0f}<extra></extra>"))
    style(fig, height=320)
    fig.update_layout(showlegend=True, yaxis_title=label)
    fig.update_xaxes(tickmode="linear", dtick=1)
    fig.update_yaxes(tickformat=",")
    st.markdown(f"**{title}**")
    draw(fig, key)


def _forecast_block(result, base, scope, state_names, key, label, color, base_label, band=None, side_bands=None):
    """Metrics, chart and state split for an area forecast.

    With ``band`` (the area's simulated percentiles) the line is the median of
    the area's simulations and the 80% range is shaded. Without it the line is
    the sum of county medians and no range is drawn for the whole page. On a
    page that spans states, the state split follows, and ``side_bands`` gives
    each state's side its own range.
    """
    side_bands = side_bands or {}
    years = result["years"]
    split = result["by_state"]
    if not result["combinable"]:
        st.warning(result["reason"] + " No area total is shown.")
        if not split.empty:
            for state in [c for c in split.columns if c != "year"]:
                _line(split, {state: (state_names.get(state, state), color)},
                      f"{label}: {state_names.get(state, state)} counties, sum of county medians",
                      f"{key}_{state}", label)
        return
    source = band.rename(columns={"p50": "value"}) if band is not None else years
    first, last = int(source.year.iloc[0]), int(source.year.iloc[-1])
    start, end = float(source.value.iloc[0]), float(source.value.iloc[-1])
    cards = [(base_label, _n(base)), (f"{first} median", _n(start)), (f"{last} median", _n(end)),
             (f"Change, {first} to {last}", _signed(_change(start, end)))]
    for col, (title, value) in zip(metric_columns(len(cards), key + "-cards"), cards):
        col.metric(title, value)
    if band is not None:
        # Plain text, not a metric card: a card truncates the pair of numbers on a narrow screen.
        st.markdown(f"**{last} 80% model range:** {band.p10.iloc[-1]:,.0f} to {band.p90.iloc[-1]:,.0f}")
        _banded(band, label, f"{label}, {first}-{last}: median and 80% range of the area's simulations", key)
    else:
        _line(years, {"value": (label, color)}, f"{label}, {first}-{last}: sum of county median forecasts", key, label)
    states = [c for c in split.columns if c != "year"]
    if len(states) > 1:
        ends = split.set_index("year")
        table = pd.DataFrame({
            "State": [state_names.get(s, s) for s in states],
            "Counties": [sum(c[:2] == s for c in scope.included) for s in states],
            str(first): [float(ends.loc[first, s]) for s in states],
            str(last): [float(ends.loc[last, s]) for s in states],
        })
        table["Change"] = [_change(a, b) for a, b in zip(table[str(first)], table[str(last)])]
        table[f"Share of area, {last}"] = 100 * table[str(last)] / table[str(last)].sum()
        if side_bands:
            table[f"{last} 80% range"] = [
                f"{side_bands[s].p10.iloc[-1]:,.0f} to {side_bands[s].p90.iloc[-1]:,.0f}" if s in side_bands
                else "Not available" for s in states]
        st.markdown(f"**{label} by state side: sum of county medians**")
        st.dataframe(table, hide_index=True, width="stretch", column_config={
            str(first): st.column_config.NumberColumn(format="%,d"),
            str(last): st.column_config.NumberColumn(format="%,d"),
            "Change": st.column_config.NumberColumn(format="%+.1f%%"),
            f"Share of area, {last}": st.column_config.NumberColumn(format="%.1f%%")})
        shown = [s for s in states if s in side_bands]
        for column, state in zip(st.columns(len(shown)) if shown else [], shown):
            with column:
                _banded(side_bands[state], label,
                        f"{state_names.get(state, state)} counties: median and 80% range", f"{key}_side_{state}")


def _shared_shift_note(scope, state_names):
    """How the range of a whole area across states is built, in one sentence for a caption."""
    names = [state_names.get(s, s) for s in scope.states]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return (f"Each state's counties are simulated in that state's own run. To add the sides, the range assumes "
            f"{listed} share one statewide migration draw (a decade of higher or lower migration than usual is "
            f"shared), while county-level variation is unrelated across the state line.")


def county_names(counties, cross_state):
    """County labels; the state is added only when the page spans two states."""
    if not cross_state:
        return list(counties.county_name)
    return [f"{name}, {_abbr(state)}" for name, state in zip(counties.county_name, counties.state_fips)]


def change_reading(counties, labels, last_year):
    """One plain sentence on where residents are added and lost; counts come from the table."""
    growing = int((counties.change > 0).sum())
    declining = int((counties.change < 0).sum())
    top = counties.change.idxmax()
    text = (f"On the median forecast, {growing} of {len(counties)} counties gain working-age residents by {last_year} "
            f"and {declining} lose them. {labels[top]} adds the most ({counties.change[top]:+,.0f}).")
    if declining:
        bottom = counties.change.idxmin()
        text += f" {labels[bottom]} loses the most ({counties.change[bottom]:+,.0f})."
    return text


def _change_section(counties, scope, state_names, base_year):
    if counties.empty:
        st.info("A forecast is not on file for every county on this page, so counties are not compared.")
        return
    if len(counties) == 1:
        st.info("This page covers one county, so there is no shift between counties to show. "
                "The county's own range is in section 3.")
        return
    last_year = counties.attrs.get("last_year", "")
    base_text = acs_period(base_year) if base_year else "base"
    counties = counties.reset_index(drop=True)
    labels = pd.Series(county_names(counties, scope.cross_state))
    palette = dict(zip(scope.states, [TEAL, BLUE, GOLD, GRAY]))
    st.write(change_reading(counties, labels, last_year))

    left, right = st.columns(2)
    with left:
        order = counties.sort_values("change_pct", ascending=False).index
        ranked = counties.loc[order]
        fig = go.Figure(go.Scatter(
            x=ranked.change_pct, y=labels[order], mode="markers",
            marker=dict(size=9, color=[palette[s] for s in ranked.state_fips]),
            error_x=dict(type="data", symmetric=False, array=ranked.high_pct - ranked.change_pct,
                         arrayminus=ranked.change_pct - ranked.low_pct, color="rgba(90,100,110,0.55)", thickness=1.5),
            customdata=ranked[["low_pct", "high_pct"]].to_numpy(),
            hovertemplate="%{y}<br>median %{x:+.1f}%<br>80% range %{customdata[0]:+.1f}% to "
                          "%{customdata[1]:+.1f}%<extra></extra>"))
        style(fig, height=max(260, 30 * len(counties) + 90), x_title="Percent change")
        fig.update_layout(showlegend=False)
        fig.add_vline(x=0, line_width=1, line_color="rgba(90,100,110,0.6)")
        fig.update_yaxes(autorange="reversed", automargin=True, showgrid=False)
        st.markdown(f"**Rate of change by county, {base_text} to {last_year}: median and each county's 80% range**")
        draw(fig, "metro_change_rate")
    with right:
        order = counties.sort_values("change", ascending=False).index
        ranked = counties.loc[order]
        fig = go.Figure(go.Bar(x=ranked.change, y=labels[order], orientation="h",
                               marker_color=[palette[s] for s in ranked.state_fips],
                               hovertemplate="%{y}<br>%{x:+,.0f} residents<extra></extra>"))
        style(fig, height=max(260, 30 * len(counties) + 90), x_title="Working-age residents")
        fig.update_layout(showlegend=False)
        fig.add_vline(x=0, line_width=1, line_color="rgba(90,100,110,0.6)")
        fig.update_yaxes(autorange="reversed", automargin=True, showgrid=False)
        fig.update_xaxes(tickformat=",")
        st.markdown(f"**Residents added or lost by county, {base_text} to {last_year}: median**")
        draw(fig, "metro_change_count")
    if scope.cross_state:
        st.caption("Colors: " + " · ".join(f"{name} {state_names.get(s, s)}" for s, name in
                                           zip(scope.states, ["teal", "blue", "gold", "gray"])) + ".")

    groups = []
    if scope.cross_state:
        by_state = areas.group_change(counties, "state_fips")
        by_state["Group"] = [state_names.get(s, s) + " counties" for s in by_state.state_fips]
        groups.append(by_state)
    by_status = areas.group_change(counties, "central_outlying")
    if len(by_status) > 1:
        by_status["Group"] = by_status.central_outlying + " counties"
        groups.append(by_status)
    if groups:
        table = pd.concat(groups, ignore_index=True)
        shown = pd.DataFrame({
            "Group": table.Group, "Counties": table.counties, f"Base ({base_text})": table.base,
            f"{last_year} median": table["last"], "Change": table.change, "Change, percent": table.change_pct,
            "Share, base": table.share_base, f"Share, {last_year}": table.share_last})
        st.markdown("**Change by group of counties: sum of county medians**")
        st.dataframe(shown, hide_index=True, width="stretch", column_config={
            f"Base ({base_text})": st.column_config.NumberColumn(format="%,d"),
            f"{last_year} median": st.column_config.NumberColumn(format="%,d"),
            "Change": st.column_config.NumberColumn(format="%+,d"),
            "Change, percent": st.column_config.NumberColumn(format="%+.1f%%"),
            "Share, base": st.column_config.NumberColumn(format="%.1f%%"),
            f"Share, {last_year}": st.column_config.NumberColumn(format="%.1f%%")})
    st.caption(f"MODEL · County median forecasts of working-age residents (18-64), measured from the {base_text} "
               f"base to {last_year}. Each county's bar or whisker is that county's own 80% model range for "
               f"{last_year}; county ranges describe one county at a time and are not added. Group rows add county "
               "medians and carry no range. Central and outlying are the federal designations in the delineation "
               f"file. Shares are of the counties on this page. Coverage: {scope.status(state_names)}.")


def render_metro_area(reader, state_fips, state_name, state_names, on_file, slot):
    """Render the page for the metro area chosen in the sidebar slot."""
    choice = select_area(slot, state_fips, state_name, on_file)
    if choice is None:
        st.info(f"No metropolitan statistical area has a county in {state_name}.")
        return
    code, whole = choice
    scope = areas.area_scope(code, state_fips, on_file, whole_area=whole)
    part = "" if scope.complete else " (counties on this page)"
    listing = areas.metro_areas_touching(state_fips)

    st.caption("METRO AREA · WHOLE-COUNTY GROUP BUILT FROM COUNTY TABLES ON FILE")
    st.title(scope.title)
    st.markdown(f"**{scope.status(state_names)}** · CBSA {scope.cbsa_code} · Metropolitan statistical area, "
                f"{areas.DELINEATION_LABEL}. This is the OMB definition, not a BLS OEWS pay area.")
    if not scope.complete:
        missing = areas.members(scope.cbsa_code)
        missing = missing[missing.county_fips5.isin(scope.missing)]
        named = "; ".join(f"{n}, {_abbr(s)}" for n, s in zip(missing.county_name, missing.state_fips))
        reason = ("their state has no tables on file" if whole
                  else f"the {state_name}-only view is switched on in the sidebar")
        st.warning(f"**Partial area.** This page covers {len(scope.included)} of {len(scope.member_counties)} "
                   f"member counties. Not included because {reason}: {named}. Every figure below is a sum for "
                   "the counties on this page, not a total for the metropolitan area.")
    elif scope.cross_state:
        st.info("This page covers the whole metro area across "
                + " and ".join(state_names.get(s, s) for s in scope.states)
                + ". Tables below split the totals by state.")

    proj = areas.county_rows(reader, "projections", scope)
    forecast = areas.working_age_forecast(proj, scope)
    base = areas.base_population(proj, scope)
    base_label = f"Base, {acs_period(forecast['base_year'])}" if forecast["base_year"] else "Base"

    # ── 1. All listed areas ──────────────────────────────────────────────
    st.divider()
    shown = listing if st.session_state.get(f"metro_other_{state_fips}", False) else listing[listing.targeted]
    st.markdown(f"### 1. {state_name}'s metro areas at a glance")
    overview = overview_table(reader, state_fips, on_file, list(shown.cbsa_code), state_names)
    last_year = int(proj.year.max()) if not proj.empty else ""
    base_name = f"Working-age base ({acs_period(forecast['base_year'])})" if forecast["base_year"] else "Working-age base"
    headings = {"Counties on page": "Counties", "Working-age base": base_name,
                "Median forecast, last year": f"{last_year} median", "Change": f"Change, base to {last_year}",
                "Unemployment rate": "Unemployment"}
    overview = overview.rename(columns=headings)
    st.dataframe(overview, hide_index=True, width="stretch", column_config={
        base_name: st.column_config.NumberColumn(format="%,d"),
        f"{last_year} median": st.column_config.NumberColumn(format="%,d"),
        f"Change, base to {last_year}": st.column_config.NumberColumn(format="%+.1f%%"),
        "Labor force": st.column_config.NumberColumn(format="%,d"),
        "Unemployment": st.column_config.NumberColumn(format="%.1f%%")})
    st.caption("Each row is the whole metro area where every member county is on file, including counties in "
               "another state, so areas shared by two states appear under both. Partial rows cover the counties "
               "on file only and are not area totals. Labor force and unemployment rate are the latest LAUS annual "
               "averages. Labor force and unemployment are for residents age 16 and over.")

    # ── 2. Member counties ───────────────────────────────────────────────
    st.divider()
    st.markdown("### 2. Member counties")
    members = member_table(scope, proj, state_names).rename(columns=headings)
    absent = members[members["On this page"].eq("No")]
    members = members[members["On this page"].eq("Yes")].drop(columns="On this page")
    if not absent.empty:
        st.markdown(f"**On this page: {len(members)} of {len(scope.member_counties)} member counties**")
    st.dataframe(members, hide_index=True, width="stretch", column_config={
        base_name: st.column_config.NumberColumn(format="%,d"),
        f"{last_year} median": st.column_config.NumberColumn(format="%,d"),
        f"Change, base to {last_year}": st.column_config.NumberColumn(format="%+.1f%%")})
    if not absent.empty:
        st.markdown(f"**Member counties not on this page: {len(absent)}**")
        st.dataframe(absent[["County", "State", "OMB status"]], hide_index=True, width="stretch")
    st.caption(f"Membership and central or outlying status: {areas.DELINEATION_SOURCE}. "
               "Working-age figures are residents ages 18-64 from this dashboard's county forecasts.")

    # ── 3. Forecast ──────────────────────────────────────────────────────
    st.divider()
    st.markdown(f"### 3. Working-age residents (18-64){part}")
    band, no_band = areas.area_range(reader, scope, "working_age", proj)
    sides = areas.side_ranges(reader, scope, "working_age", proj)
    hint = (" Each state's side is shown below with its own range, because the counties of one state share "
            "a forecast run." if sides else "")
    shared = _shared_shift_note(scope, state_names)
    if band is not None and scope.cross_state:
        st.caption("MODEL · Cohort-component forecast. The line is the median of the simulations for the whole area; "
                   "the shaded band is the 80% model range (10th to 90th percentile). " + shared
                   + " The tables above add county medians, which can differ slightly from this median."
                   + (" Each state's side is shown below with its own range." if sides else ""))
    elif band is not None:
        st.caption("MODEL · Cohort-component forecast. The line is the median of the simulations for these counties, "
                   "added draw by draw; the shaded band is the 80% model range (10th to 90th percentile). "
                   "The tables above add county medians, which can differ slightly from this median.")
    else:
        st.caption("MODEL · Cohort-component forecast. The area figure is the sum of county median forecasts. "
                   "No range is drawn: " + no_band + " County ranges cannot be added without overstating "
                   "the range." + hint)
    _forecast_block(forecast, base, scope, state_names, "metro_forecast", "Working-age residents", TEAL, base_label,
                    band=band, side_bands=sides)
    methods = {state_names.get(s, s): ", ".join(x.replace("_", " ") for x in v)
               for s, v in forecast["methods"].items()}
    if len(set(methods.values())) > 1:
        st.caption("The states' forecasts use different migration settings ("
                   + "; ".join(f"{k}: {v}" for k, v in methods.items())
                   + "). Their medians are added as published by each state's run.")
    seed = proj.random_seed.iloc[0] if not proj.empty and proj.random_seed.nunique() == 1 else None
    st.caption("Source: county forecasts in this dashboard"
               + (f" (run seed {int(seed)}, {acs_period(forecast['base_year'])} base)" if seed is not None and forecast["base_year"] else "")
               + f". Residence-based. Coverage: {scope.status(state_names)}.")

    # ── 4. Where the change is ───────────────────────────────────────────
    st.divider()
    st.markdown(f"### 4. Where the change is{part}")
    _change_section(areas.county_change(proj, scope), scope, state_names, forecast["base_year"])

    # ── 5. Participating residents ───────────────────────────────────────
    st.divider()
    st.markdown(f"### 5. Participating residents{part}")
    observed = areas.participation_observed(areas.county_rows(reader, "participation", scope), scope)
    effective = areas.county_rows(reader, "projections_effective", scope)
    participating = areas.working_age_forecast(effective, scope, value="eff_p50")
    if observed and observed["acs_civilian_labor_force_18_64"] is not None:
        period = acs_period(observed["year"])
        cards = [(f"In the civilian labor force, ages 18-64 ({period})", _n(observed["acs_civilian_labor_force_18_64"])),
                 (f"Participation rate, ages 18-64 ({period})", _n(observed["participation_rate_pct"], 1, "%"))]
        for col, (title, value) in zip(metric_columns(2, "metro-participation"), cards):
            col.metric(title, value)
        st.caption("OBSERVED · ACS table B23001. The rate is civilian labor force divided by residents with a "
                   "labor-force status, both summed across counties; county rates are not averaged.")
    else:
        st.info("An observed participation count is not available for every county on this page.")
    part_band, _ = areas.area_range(reader, scope, "participating", effective)
    part_sides = areas.side_ranges(reader, scope, "participating", effective)
    if part_band is not None and scope.cross_state:
        st.caption("MODEL · Each county's simulated working-age path multiplied by that county's fixed participation "
                   "share, then added for the whole area. Line: median; shaded band: 80% model range. " + shared
                   + " Participation is held constant, so the range reflects population uncertainty only."
                   + (" Each state's side is shown below with its own range." if part_sides else ""))
    elif part_band is not None:
        st.caption("MODEL · Each county's simulated working-age path multiplied by that county's fixed participation "
                   "share, then added draw by draw. Line: median; shaded band: 80% model range. Participation is "
                   "held constant, so the range reflects population uncertainty only.")
    else:
        st.caption("MODEL · Each county's median working-age forecast multiplied by that county's fixed participation "
                   "share, then summed. Participation is held constant; no range is drawn for the whole area."
                   + (" Each state's side is shown below with its own range." if part_sides else ""))
    _forecast_block(participating, None if not observed else observed["effective_labor_force"], scope, state_names,
                    "metro_participating", "Participating residents", TEAL,
                    f"Observed, {acs_period(observed['year'])}" if observed else "Observed", band=part_band,
                    side_bands=part_sides)

    # ── 6. Labor force and unemployment ──────────────────────────────────
    st.divider()
    st.markdown(f"### 6. Labor force and unemployment{part}")
    laus = areas.labor_force(areas.county_rows(reader, "laus", scope), scope)
    if laus.empty:
        st.info("Annual labor force counts are not on file for every county on this page.")
    else:
        latest = laus.iloc[-1]
        year = int(latest.year)
        cards = [(f"Labor force, {year}", _n(latest.labor_force)), (f"Employed, {year}", _n(latest.employed)),
                 (f"Unemployed, {year}", _n(latest.unemployed)),
                 (f"Unemployment rate, {year}", _n(latest.unemployment_rate, 1, "%"))]
        for col, (title, value) in zip(metric_columns(4, "metro-laus"), cards):
            col.metric(title, value)
        left, right = st.columns(2)
        with left:
            _line(laus, {"labor_force": ("Labor force", TEAL), "employed": ("Employed", BLUE)},
                  f"Residents in the labor force, {int(laus.year.min())}-{year}", "metro_laus_counts", "Residents")
        with right:
            fig = go.Figure(go.Scatter(x=laus.year, y=laus.unemployment_rate, mode="lines+markers",
                                       line=dict(color=GOLD, width=2.5),
                                       hovertemplate="%{x}: %{y:.1f}%<extra></extra>"))
            style(fig, height=300)
            fig.update_layout(yaxis_title="Percent", showlegend=False)
            fig.update_xaxes(tickmode="linear", dtick=1)
            fig.update_yaxes(rangemode="tozero")
            st.markdown(f"**Unemployment rate, {int(laus.year.min())}-{year}**")
            draw(fig, "metro_laus_rate")
        st.caption("OBSERVED · BLS Local Area Unemployment Statistics, annual averages, residents age 16 and over. "
                   "Counts are summed across counties; the rate is unemployed divided by labor force from those sums. "
                   "It is not the BLS-published rate for the metropolitan area. " + f"Coverage: {scope.status(state_names)}.")

    # ── 7. Sector jobs ───────────────────────────────────────────────────
    st.divider()
    st.markdown(f"### 7. Sector jobs{part}")
    sectors = areas.sector_jobs(areas.county_rows(reader, "sector_projections", scope), scope)
    if sectors["reason"]:
        st.info(sectors["reason"])
    else:
        years = sectors["years"]
        first, last = int(years.year.min()), int(years.year.max())
        wide = years.pivot(index="sector", columns="year", values="jobs")
        summary = sectors["summary"].set_index("sector")
        table = pd.DataFrame({
            "Sector": [SECTOR_DISPLAY_NAMES.get(s, s) for s in wide.index],
            f"{sectors['base_year']} observed": [
                f"{row.baseline_jobs:,.0f}" if row.baseline_counties_withheld == 0
                else f"Not available: {int(row.baseline_counties_withheld)} of {int(row.counties)} counties withheld"
                for row in summary.reindex(wide.index).itertuples()],
            f"{first} forecast": wide[first].values, f"{last} forecast": wide[last].values,
            "Change": [_change(a, b) for a, b in zip(wide[first], wide[last])],
            "State-share counties": summary.state_share_counties.reindex(wide.index).values,
        })
        fig = go.Figure()
        for year, color in ((first, GRAY), (last, BLUE)):
            fig.add_trace(go.Bar(y=table.Sector, x=wide[year].values, orientation="h", name=f"{year} forecast",
                                 marker_color=color, hovertemplate="%{y}<br>%{x:,.0f}<extra>" + str(year) + "</extra>"))
        style(fig, height=330, x_title="Workplace jobs")
        fig.update_layout(barmode="group")
        fig.update_yaxes(autorange="reversed", automargin=True, showgrid=False)
        fig.update_xaxes(rangemode="tozero", tickformat=",")
        st.markdown(f"**Sector job forecasts, {first} and {last}: sum of county forecasts**")
        draw(fig, "metro_sectors")
        st.dataframe(table, hide_index=True, width="stretch", column_config={
            f"{first} forecast": st.column_config.NumberColumn(format="%,d"),
            f"{last} forecast": st.column_config.NumberColumn(format="%,d"),
            "Change": st.column_config.NumberColumn(format="%+.1f%%")})
        st.caption(f"MODEL · County sector forecasts built on BLS QCEW annual employment ({sectors['base_year']} baseline), "
                   "summed across counties. Jobs are counted where the work is, not where workers live. "
                   "An observed baseline is shown only when every county has a published one; a withheld county is "
                   "never counted as zero. Counties without usable local history take a share of their state's "
                   "forecast (counted in the last column), so a sum that includes them is not locally measured. County prediction intervals "
                   "cannot be added, so none is shown. The five sectors are not all jobs. "
                   f"Coverage: {scope.status(state_names)}.")

    # ── 8. Training awards ───────────────────────────────────────────────
    st.divider()
    st.markdown(f"### 8. Training awards{part}")
    awards = areas.training_awards(areas.county_rows(reader, "ipeds", scope), scope)
    if awards is None:
        st.info("IPEDS completions are not on file for every state on this page.")
    else:
        year = awards["year"]
        cards = [(f"Awards conferred, {year - 1}-{str(year)[2:]}", _n(awards["total"])),
                 ("Institutions reporting awards", _n(awards["institutions"]))]
        for col, (title, value) in zip(metric_columns(2, "metro-awards"), cards):
            col.metric(title, value)
        left, right = st.columns(2)
        with left:
            fields = awards["by_field"]
            st.markdown("**Awards by field group**")
            draw(horizontal(fields.values.tolist(), [SECTOR_DISPLAY_NAMES.get(f, f) for f in fields.index],
                            "Awards", color=GOLD), "metro_awards_field")
        with right:
            levels = awards["by_level"].head(8)
            st.markdown("**Awards by level (largest eight)**")
            draw(horizontal(levels.values.tolist(), [str(x).replace("_", " ").capitalize() for x in levels.index],
                            "Awards", color=GOLD), "metro_awards_level")
        top = awards["by_institution"].head(15)
        st.dataframe(pd.DataFrame({"Institution": top.institution_name, "County": [_place(c) for c in top.fips5],
                                   "Awards": top.completions.astype(int)}),
                     hide_index=True, width="stretch",
                     column_config={"Awards": st.column_config.NumberColumn(format="%,d")})
        differing = {state_names.get(s, s): y for s, y in awards["latest_by_state"].items() if y != year}
        st.caption(f"OBSERVED · NCES IPEDS Completions, collection year {year} (academic year {year - 1}-{str(year)[2:]}), "
                   "institutions located in the counties on this page. Awards are counted where the institution "
                   "is, and include online and out-of-area students."
                   + (" A later year is on file for " + ", ".join(f"{k} ({v})" for k, v in differing.items())
                      + "; the latest year every state reports is used." if differing else "")
                   + " Field groups follow the dashboard's five sectors; all other fields are grouped together. "
                   + f"Coverage: {scope.status(state_names)}.")

    # ── 9. Commuting ─────────────────────────────────────────────────────
    st.divider()
    st.markdown(f"### 9. Commuting{part}")
    flows = areas.commuting(areas.flow_rows(reader, scope), scope)
    if flows is None:
        st.info("County-to-county commuting flows are not on file for every county on this page.")
    else:
        year = flows["year"]
        single = len(flows["by_side"]) == 1
        if single:
            share = 100 * flows["held_by_area_residents"] / flows["jobs"] if flows["jobs"] else None
            cards = [(f"Jobs located here held by in-state residents, {year}", _n(flows["jobs"])),
                     ("Of those, held by residents of these counties", _n(flows["held_by_area_residents"])),
                     ("Share held by residents of these counties", _n(share, 1, "%"))]
            for col, (title, value) in zip(metric_columns(3, "metro-commute"), cards):
                col.metric(title, value)
        else:
            sides = flows["by_side"]
            st.dataframe(pd.DataFrame({
                "Workplace side": [state_names.get(s, s) + " counties" for s in sides.state],
                "Jobs held by residents of the same state": sides.jobs,
                "Of those, held by residents of the area's counties in that state": sides.held_by_area_residents}),
                hide_index=True, width="stretch")
        if not flows["crosses_state_lines"]:
            st.warning("The commuting tables on file count only workers who live in the same state as their "
                       "workplace. Workers who cross a state line to work here are not counted"
                       + ("." if single else ", so no share of jobs held by area residents is given for the whole area."))
        origins = flows["outside_origins"].head(10)
        if not origins.empty:
            st.markdown("**Largest home counties outside the counties on this page**")
            draw(horizontal(origins.jobs.tolist(), [_place(c) for c in origins.h_county_fips], "Jobs", color=BLUE),
                 "metro_commute_origins")
        st.caption(f"OBSERVED · Census LEHD Origin-Destination Employment Statistics (LODES), {year}. "
                   "Workplace-based job counts by workers' home county. " + f"Coverage: {scope.status(state_names)}.")

    # ── 10. Limits ────────────────────────────────────────────────────────
    st.divider()
    st.markdown("### 10. What this page cannot show yet")
    limits = [
        "**A shock that belongs to the metro area itself.** Each state's forecast is run separately. The range "
        "for a whole area that spans states assumes the states share one statewide migration draw; county-level "
        "variation is unrelated across the state line. The model has no draw that moves both sides of one metro "
        "area together apart from that, so the range may be too narrow if the two sides rise and fall together.",
        "**Counties in states not on file.** An area that reaches into such a state is partial until that state's "
        "tables are added; it then becomes complete with no change to this page.",
        "**Commuting across state lines.** The stored commuting tables cover workers who live in the workplace's "
        "own state.",
        "**Sector prediction intervals and complete observed sector baselines**, for the reasons given in section 7.",
        "**Kansas-only layers.** The adopted Kansas county release, Kansas regional occupation outlooks and BLS "
        "OEWS area wages are county or OEWS-area products and are not part of this page.",
    ]
    if scope.cross_state:
        limits.insert(1, "**One model setting across states.** Each state's counties come from that state's own "
                         "forecast run; where the runs use different settings, the medians are still added.")
    st.markdown("\n".join(f"- {item}" for item in limits))
