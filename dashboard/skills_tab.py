"""Skills tab: O*NET skill outlook, flows, skills at risk, trend, profiles, matcher,
career ladder and program gap check. Presentation only; calculations live in
skill_flows.py and skill_tools.py."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

import fetch_onet
import skill_flows as sf
import skill_tools as stl
from dashboard.pressure_charts import BLUE, GOLD, GRAY, TEAL, draw, style
from dashboard.responsive import metric_columns
from geography import county_region

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "data" / "outputs"
CROSSWALK_PATH = ROOT / "crosswalks" / "cip2020_soc2018.csv"
RED = "#A23B3B"
VIEWS = ["Skill outlook", "Skills at risk", "Recent trend", "Occupation profile",
         "Skills matcher", "Career ladder", "Program gap check"]
TYPE_LABELS = {"essential_skill": "Essential skills", "transferable_skill": "Transferable skills",
               "knowledge": "Knowledge"}
SOURCE_COLORS = {"Retirements and other exits": GOLD, "Moves to other occupations": BLUE, "Growth": TEAL}
DEFAULT_OCCUPATION = "47-2111"
DEFAULT_PROGRAM = "46.0302"
DEFAULT_TARGET = "49-2094.00"
LADDER_MODES = ["Build into a chosen career", "Worked example: electrician to automation"]


# ── Data ─────────────────────────────────────────────────────────────────────
def _read(name: str) -> pd.DataFrame:
    path = OUTPUT_DIR / name
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def load_tables() -> dict[str, pd.DataFrame]:
    names = ["occupation_skill_profile.parquet", "onet_occupations.parquet", "onet_technology.parquet",
             "onet_related.parquet", "onet_titles.parquet", "oews_pay_percentiles_s20.parquet",
             "ks_occ_proj_state_s20.parquet", "ks_occ_proj_region_s20.parquet", "projections_s20.parquet",
             "oes_state_s20.parquet"]
    tables = {n.replace(".parquet", ""): _read(n) for n in names}
    tables["cip"] = (pd.read_csv(CROSSWALK_PATH, dtype=str, keep_default_na=False)
                     if CROSSWALK_PATH.exists() else pd.DataFrame())
    return tables


@st.cache_data(show_spinner=False)
def load_ratings() -> pd.DataFrame:
    return sf.soc_ratings(load_tables()["occupation_skill_profile"])


@st.cache_resource(show_spinner=False)
def load_space() -> stl.SkillSpace:
    t = load_tables()
    return stl.SkillSpace.from_tables(t["occupation_skill_profile"], t["onet_occupations"],
                                      t["onet_technology"], t["onet_titles"], t["onet_related"])


@st.cache_data(show_spinner=False)
def outlook(scope: str, basis: str) -> pd.DataFrame:
    t = load_tables()
    proj = t["ks_occ_proj_state_s20"] if scope == "Kansas" else \
        t["ks_occ_proj_region_s20"][t["ks_occ_proj_region_s20"].areaname.eq(scope)]
    return sf.skill_outlook(load_ratings(), proj, basis)


def _scope_table(scope: str) -> pd.DataFrame:
    t = load_tables()
    if scope == "Kansas":
        return t["ks_occ_proj_state_s20"]
    reg = t["ks_occ_proj_region_s20"]
    return reg[reg.areaname.eq(scope)]


def _period(proj: pd.DataFrame) -> str:
    d = sf.detailed(proj)
    if d.empty:
        return ""
    return f"{d.base_year.iloc[0]}–{d.proj_year.iloc[0]}"


def _filter_types(frame: pd.DataFrame, types: list[str]) -> pd.DataFrame:
    return frame[frame.skill_type.isin(types)] if types else frame


def _fmt(v, digits=0) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:,.{digits}f}"


def _money(v) -> str:
    return "Not published" if v is None or pd.isna(v) else f"${v:,.0f}"


def _md(text: str) -> str:
    """Escape dollar signs so Streamlit markdown does not read them as math."""
    return text.replace("$", "\\$")


def _latest_pay(soc: str) -> float | None:
    oes = load_tables()["oes_state_s20"]
    if oes.empty:
        return None
    rows = oes[oes.occ_code.eq(soc)].sort_values("year")
    return rows.a_median.iloc[-1] if len(rows) else None


def _ks_projection(soc: str) -> pd.Series | None:
    st_ = sf.detailed(load_tables()["ks_occ_proj_state_s20"])
    rows = st_[st_.soc_code.eq(soc)]
    return rows.iloc[0] if len(rows) else None


def _attribution():
    with st.expander("Source and license: O\\*NET data", expanded=False):
        st.caption(fetch_onet.ONET_ATTRIBUTION.replace("O*NET", "O\\*NET"))
        st.caption(f"License: [CC BY 4.0]({fetch_onet.LICENSE_URL}). WSU Tech changes: O\\*NET-SOC codes rolled up to "
                   "SOC 2018 (the .00 occupation where rated, otherwise the mean of rated specialties); Importance "
                   "and Level rescaled to 0–1 on fixed scales; occupations counted against a skill where Importance "
                   "is 3 or more; match scores, gap thresholds and module groupings defined by WSU Tech.")


def _basis_caption(basis: str) -> str:
    return ("Counts jobs in occupations where O\\*NET rates the skill important (Importance 3 or more of 5)."
            if basis == "important" else
            "Weights each occupation by its O\\*NET rating intensity: (Importance − 1) / 4 × Level / 7.")


# ── Shared controls ──────────────────────────────────────────────────────────
def _controls(key: str, *, show_top: bool = True) -> tuple[list[str], str, int]:
    c1, c2, c3 = st.columns([3, 2, 2]) if show_top else (*st.columns([3, 2]), None)
    with c1:
        labels = st.multiselect("Skill groups", list(TYPE_LABELS.values()), default=list(TYPE_LABELS.values()),
                                key=key + "types")
        types = [k for k, v in TYPE_LABELS.items() if v in labels]
    with c2:
        b = st.radio("Count jobs where the skill is", ["Rated important", "Weighted by rating"],
                     key=key + "basis", horizontal=False,
                     help="Rated important: occupations with O\\*NET Importance 3 or more count in full. "
                          "Weighted: each occupation counts by (Importance − 1)/4 × Level/7.")
    top = 15
    if c3 is not None:
        with c3:
            top = st.slider("Skills shown", 5, 40, 15, key=key + "top")
    return types, ("important" if b == "Rated important" else "intensity"), top


# ── View 1: outlook and flows ────────────────────────────────────────────────
def render_outlook(region_name: str):
    st.markdown("### Skill outlook and flows")
    st.write("Which skills Kansas jobs will need over the projection period, and where the openings come from: "
             "workers retiring or otherwise leaving the labor force, workers moving to other occupations, "
             "and growth.")
    regions = sorted(load_tables()["ks_occ_proj_region_s20"].areaname.dropna().unique())
    opts = ["Kansas"] + regions
    default = opts.index(region_name + " Area") if region_name + " Area" in opts else 0
    scope = st.selectbox("Area", opts, index=default, key="skills_out_scope",
                         format_func=lambda s: "Kansas (statewide)" if s == "Kansas" else s)
    types, basis, top = _controls("skills_out_")
    proj = _scope_table(scope)
    table = _filter_types(outlook(scope, basis), types)
    if table.empty:
        st.info("No projection rows for this area.")
        return
    cov = sf.coverage(load_ratings(), proj)
    period = _period(proj)
    cols = metric_columns(3, "skills_out_metrics")
    total_open = float(sf.detailed(proj).annual_openings.sum())
    with cols[0]:
        st.metric(f"Annual openings, all occupations ({period})", _fmt(total_open))
    with cols[1]:
        st.metric("All occupations, 10-year change", f"{table.all_occupations_pct_change.iloc[0]:+.1f}%")
    with cols[2]:
        st.metric("Openings in O\\*NET-rated occupations", f"{100 * cov['share']:.1f}%")
    st.caption(f"KDOL {'statewide' if scope == 'Kansas' else 'regional'} occupational projections {period}. "
               + _basis_caption(basis) + " Openings are projected annual averages, not job vacancies.")

    shown = table.head(top)
    st.markdown(f"#### Openings by source, top {len(shown)} skills by annual openings")
    fig = go.Figure()
    for label, col in (("Retirements and other exits", "annual_exits"),
                       ("Moves to other occupations", "annual_transfers"), ("Growth", "annual_change")):
        fig.add_bar(y=shown.skill_name, x=shown[col], name=label, orientation="h",
                    marker_color=SOURCE_COLORS[label],
                    hovertemplate="%{y}<br>" + label + ": %{x:,.0f} a year<extra></extra>")
    style(fig, height=max(320, len(shown) * 26 + 90), x_title="Projected openings per year")
    fig.update_layout(barmode="relative", margin=dict(t=56),
                      legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0))
    fig.update_yaxes(autorange="reversed", automargin=True, gridcolor="rgba(0,0,0,0)")
    draw(fig, "skills_out_sources")
    st.caption("Exits are workers leaving the labor force, mostly through retirement. Moves are workers leaving "
               "for a different occupation. Growth can be negative. The three add up to openings. A worker can "
               "count under many skills, so the bars do not add up across skills.")

    st.markdown("#### Size and growth")
    allrows = table.copy()
    avg = float(allrows.all_occupations_pct_change.iloc[0])
    fig = go.Figure(go.Scatter(
        x=allrows.annual_openings, y=allrows["pct_change"], mode="markers",
        marker=dict(size=9, color=np.where(allrows["pct_change"] >= avg, TEAL, GOLD), opacity=.8),
        text=allrows.skill_name, customdata=np.c_[allrows.base_emp, allrows.exit_share],
        hovertemplate="%{text}<br>%{x:,.0f} openings a year<br>%{y:+.1f}% employment change<br>"
                      "%{customdata[0]:,.0f} jobs in the base year<br>%{customdata[1]:.0f}% of openings from exits"
                      "<extra></extra>"))
    fig.add_hline(y=avg, line_dash="dot", line_color=GRAY,
                  annotation_text=f"All occupations {avg:+.1f}%", annotation_position="top left")
    label = pd.concat([allrows.nlargest(3, "pct_change"), allrows.nsmallest(2, "pct_change"),
                       allrows.nlargest(1, "annual_openings")]).drop_duplicates("skill_id")
    positions = ["top center", "bottom center", "middle right", "middle left"]
    fig.add_scatter(x=label.annual_openings, y=label["pct_change"], mode="text", text=label.skill_name,
                    textposition=[positions[i % 4] for i in range(len(label))], textfont=dict(size=11),
                    hoverinfo="skip", showlegend=False)
    style(fig, height=430, x_title="Projected openings per year (log scale)")
    fig.update_layout(showlegend=False)
    fig.update_xaxes(type="log")
    fig.update_yaxes(title_text="Employment change over the period, %")
    draw(fig, "skills_out_scatter")
    st.caption("Teal dots grow faster than all occupations together, gold dots slower. Change comes only from "
               "shifts between occupations: O\\*NET ratings are national and fixed, so skills changing inside an "
               "occupation do not show here.")

    st.markdown("#### Where a skill's openings come from")
    choice = st.selectbox("Skill", table.skill_name.tolist(), key="skills_out_flow_skill")
    sid = table.loc[table.skill_name.eq(choice), "skill_id"].iloc[0]
    groups = sf.skill_group_flows(load_ratings(), proj, sid, basis)
    _flow_sankey(groups, choice)
    with st.expander(f"Occupations behind {choice}"):
        occ = sf.skill_occupations(load_ratings(), proj, sid, basis)
        st.dataframe(occ.rename(columns={
            "soc_code": "SOC", "occ_title": "Occupation", "importance": "O*NET importance", "level": "O*NET level",
            "weight": "Weight", "base_emp": "Base jobs", "proj_emp": "Projected jobs",
            "annual_openings": "Openings/yr", "annual_exits": "Exits/yr", "annual_transfers": "Moves/yr",
            "annual_change": "Growth/yr"}), hide_index=True, width="stretch")

    if scope == "Kansas":
        _region_heatmap(types, basis, top)
    st.download_button("Download this skill table (CSV)", table.to_csv(index=False).encode(),
                       file_name=f"skill_outlook_{scope.replace(' ', '_').lower()}.csv", key="skills_out_dl")


def _flow_sankey(groups: pd.DataFrame, skill: str):
    g = groups.head(10).copy()
    if len(groups) > 10:
        rest = groups.iloc[10:][sf.FLOW_COLUMNS].sum()
        g = pd.concat([g, pd.DataFrame([{"major_group": "All other groups", **rest.to_dict()}])], ignore_index=True)
    sources = list(g.major_group)
    sinks = ["Retirements and other exits", "Moves to other occupations", "Growth"]
    labels = sources + sinks
    s, t, v, c = [], [], [], []
    for i, row in g.iterrows():
        for j, (sink, col) in enumerate(zip(sinks, ["annual_exits", "annual_transfers", "annual_change"])):
            if row[col] > 0:
                s.append(i), t.append(len(sources) + j), v.append(row[col])
                c.append(_rgba(SOURCE_COLORS[sink], .45))
    fig = go.Figure(go.Sankey(
        textfont=dict(size=12, color="#1F2933"),
        node=dict(label=labels, pad=12, thickness=14,
                  color=[GRAY] * len(sources) + [SOURCE_COLORS[k] for k in sinks]),
        link=dict(source=s, target=t, value=v, color=c,
                  hovertemplate="%{source.label} → %{target.label}: %{value:,.0f} a year<extra></extra>")))
    style(fig, height=max(320, 32 * len(sources) + 60))
    draw(fig, "skills_out_sankey")
    neg = g.loc[g.annual_change < 0]
    note = (" Groups shrinking over the period (" + ", ".join(neg.major_group) + ") show no growth flow."
            if len(neg) else "")
    st.caption(f"Annual openings in occupations that need {skill}, by occupation group and source." + note)


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def _region_heatmap(types: list[str], basis: str, top: int):
    st.markdown("#### Regional skill mix")
    col = st.radio("Compare regions on", ["Annual openings", "Annual exits"], horizontal=True,
                   key="skills_out_heat_col")
    column = "annual_openings" if col == "Annual openings" else "annual_exits"
    lift = sf.region_lift(load_ratings(), load_tables()["ks_occ_proj_region_s20"], column, basis)
    lift = _filter_types(lift, types)
    if lift.empty:
        return
    order = (lift.groupby("skill_name")[column].sum().sort_values(ascending=False).head(top).index)
    m = lift[lift.skill_name.isin(order)].pivot(index="skill_name", columns="areaname", values="lift").loc[order]
    m.columns = [c.replace(" Area", "") for c in m.columns]
    z = m.values
    fig = go.Figure(go.Heatmap(z=z, x=list(m.columns), y=list(m.index), zmid=1.0,
                               colorscale=[[0, "#B5651D"], [.5, "#F7F7F7"], [1, "#1F6F5C"]],
                               zmin=0.6, zmax=1.4, text=np.round(z, 2), texttemplate="%{text}",
                               hovertemplate="%{y}, %{x}: %{z:.2f} × the statewide share<extra></extra>",
                               colorbar=dict(title="Lift")))
    style(fig, height=max(320, 24 * len(m) + 90))
    fig.update_yaxes(autorange="reversed", automargin=True)
    draw(fig, "skills_out_heat")
    reg = load_tables()["ks_occ_proj_region_s20"]
    st.caption(f"Each cell is the region's share of {col.lower()} in occupations needing the skill, divided by the "
               f"same share for all seven KDOL regions together. Above 1 (green) means the region leans on the "
               f"skill more than Kansas does. Rows are the top {top} skills by {col.lower()}. KDOL regional "
               f"projections {_period(reg)}.")


# ── View 2: skills at risk ───────────────────────────────────────────────────
def render_ledger(county_fips5: str, county_name: str, region_name: str):
    st.markdown("### Skills at risk from retirements")
    st.write(f"Skills most exposed to retirements in {county_name}: the county's forecast retirements, spread "
             f"across occupations using the {region_name} region's mix of workers projected to leave the labor force.")
    t = load_tables()
    years = sorted(t["projections_s20"].year.unique())
    if not years or not region_name:
        st.info("No retirement forecast or region for this county.")
        return
    lo, hi = int(min(years)), int(max(years))
    window = st.slider("Years", lo, hi, (lo, min(hi, lo + 9)), key="skills_led_years")
    types, basis, top = _controls("skills_led_")
    retire = sf.county_retirements(t["projections_s20"], county_fips5[-3:], *window)
    region_area = region_name + " Area"
    ledger = _filter_types(sf.county_ledger(load_ratings(), t["ks_occ_proj_region_s20"], region_area,
                                            retire, basis), types)
    if ledger.empty:
        st.info("No ledger for this county.")
        return
    cols = metric_columns(3, "skills_led_metrics")
    with cols[0]:
        st.metric(f"Forecast retirements, {window[0]}–{window[1]}", _fmt(retire))
    with cols[1]:
        st.metric("Occupation mix", f"{region_name} region")
    with cols[2]:
        st.metric("Exits in O\\*NET-rated occupations", f"{100 * ledger.mix_coverage.iloc[0]:.1f}%")
    shown = ledger.head(top)
    fig = go.Figure(go.Bar(
        y=shown.skill_name, x=shown.exposure, orientation="h", marker_color=GOLD,
        text=[f"{v:,.0f} ({p:.0f}%)" for v, p in zip(shown.exposure, shown.exposure_share)],
        textposition="auto", hovertemplate="%{y}<br>%{x:,.0f} retiring workers in occupations needing this skill"
                                           "<extra></extra>"))
    style(fig, height=max(320, len(shown) * 26 + 80),
          x_title=f"Retiring workers in occupations needing the skill, {window[0]}–{window[1]} (median forecast)")
    fig.update_yaxes(autorange="reversed", automargin=True)
    draw(fig, "skills_led_bar")
    st.caption("Exposure is retiring workers in occupations where the skill matters. It is not a count of people "
               "who hold the skill; one worker counts under many skills, so do not add bars together. "
               "Percentages are shares of the county's forecast retirements. "
               f"The occupation mix is the {region_name} region's, from KDOL projected exits "
               f"{_period(t['ks_occ_proj_region_s20'])}, so counties in the same region share a skill ranking "
               "and differ in size. Retirements are residents aged 60–64 leaving the workforce (cohort model "
               "median); KDOL exits are workplace-based and all ages. " + _basis_caption(basis))
    choice = st.selectbox("Occupations behind a skill", shown.skill_name.tolist(), key="skills_led_skill")
    sid = shown.loc[shown.skill_name.eq(choice), "skill_id"].iloc[0]
    occ = sf.ledger_occupations(load_ratings(), t["ks_occ_proj_region_s20"], region_area, retire, sid, basis)
    st.dataframe(occ.assign(exit_share=100 * occ.exit_share).rename(columns={
        "soc_code": "SOC", "occ_title": "Occupation", "importance": "O*NET importance", "level": "O*NET level",
        "exit_share": "Share of region exits, %", "exposure": "Retirement exposure"}).round(2),
        hide_index=True, width="stretch")
    st.download_button("Download this ledger (CSV)", ledger.to_csv(index=False).encode(),
                       file_name=f"skills_at_risk_{county_fips5}.csv", key="skills_led_dl")


# ── View 3: recent trend ─────────────────────────────────────────────────────
def render_trend():
    st.markdown("### Recent trend: skills in the Kansas job mix, 2021–2025")
    st.write("How the share of Kansas jobs in occupations that need each skill has moved. This tracks changes "
             "in which occupations employ people, not changes in what employers ask for.")
    types, basis, top = _controls("skills_tr_")
    trend = _filter_types(sf.oews_trend(load_ratings(), load_tables()["oes_state_s20"], basis=basis), types)
    if trend.empty:
        st.info("No OEWS rows on file.")
        return
    change = sf.trend_change(trend)
    n = max(3, top // 2)
    pick = pd.concat([change.head(n), change.tail(n)]).drop_duplicates("skill_id")
    fig = go.Figure(go.Bar(y=pick.skill_name, x=pick.change_pp, orientation="h",
                           marker_color=np.where(pick.change_pp >= 0, TEAL, GOLD),
                           hovertemplate="%{y}: %{x:+.2f} points<extra></extra>"))
    first, last = int(change.first_year.iloc[0]), int(change.last_year.iloc[0])
    style(fig, height=max(320, len(pick) * 26 + 80), x_title=f"Change in share of Kansas jobs, {first}–{last}, points")
    fig.update_yaxes(autorange="reversed", automargin=True)
    draw(fig, "skills_tr_bar")
    default = list(pick.skill_name.head(2)) + list(pick.skill_name.tail(1))
    chosen = st.multiselect("Skills to plot", change.skill_name.tolist(), default=default, key="skills_tr_pick")
    if chosen:
        fig = go.Figure()
        for name in chosen:
            rows = trend[trend.skill_name.eq(name)].sort_values("year")
            fig.add_scatter(x=rows.year, y=rows.share, mode="lines+markers", name=name,
                            hovertemplate=name + " %{x}: %{y:.1f}%<extra></extra>")
        style(fig, height=340)
        fig.update_yaxes(title_text="Share of Kansas jobs, %")
        fig.update_xaxes(dtick=1)
        draw(fig, "skills_tr_lines")
    cov = trend.groupby("year").coverage.first()
    st.caption(f"BLS OEWS Kansas, May {first}–{last}; detailed occupations. O\\*NET-rated occupations hold "
               f"{cov.min():.0f}–{cov.max():.0f}% of jobs each year. Years before 2021 are left out: OEWS used SOC "
               "2010 codes until 2019, which would show coding changes as skill change, and 2020 is not on file. "
               + _basis_caption(basis))


# ── View 4: occupation profile ───────────────────────────────────────────────
def _occupation_options() -> pd.DataFrame:
    t = load_tables()
    occ = t["onet_occupations"]
    rated_soc = occ[occ.rated].drop_duplicates("soc_code")[["soc_code", "soc_title"]]
    return rated_soc.sort_values("soc_title").reset_index(drop=True)


def _pick_occupation(key: str, default_soc: str = DEFAULT_OCCUPATION) -> tuple[str, str]:
    opts = _occupation_options()
    labels = [f"{r.soc_title} ({r.soc_code})" for r in opts.itertuples()]
    idx = int(opts.index[opts.soc_code.eq(default_soc)][0]) if opts.soc_code.eq(default_soc).any() else 0
    label = st.selectbox("Occupation (SOC 2018)", labels, index=idx, key=key + "soc")
    soc = opts.soc_code.iloc[labels.index(label)]
    occ = load_tables()["onet_occupations"]
    detail = occ[occ.soc_code.eq(soc) & occ.rated].sort_values("onet_code")
    if len(detail) > 1:
        dl = [f"{r.onet_title} ({r.onet_code})" for r in detail.itertuples()]
        pick = st.selectbox("O\\*NET occupation within this SOC code", dl, key=key + "onet")
        return soc, detail.onet_code.iloc[dl.index(pick)]
    return soc, detail.onet_code.iloc[0]


def _rating_bars(rows: pd.DataFrame, key: str, title: str):
    rows = rows.sort_values("importance", ascending=False)
    fig = make_subplots(rows=1, cols=2, shared_yaxes=True, horizontal_spacing=0.03,
                        column_titles=["Importance (1–5)", "Level (0–7)"])
    colors = np.where(rows.importance >= stl.IMPORTANT, BLUE, GRAY)
    fig.add_bar(y=rows.skill_name, x=rows.importance, orientation="h", marker_color=colors, row=1, col=1,
                hovertemplate="%{y}: importance %{x:.2f}<extra></extra>", showlegend=False)
    fig.add_bar(y=rows.skill_name, x=rows.level, orientation="h", marker_color=TEAL, row=1, col=2,
                hovertemplate="%{y}: level %{x:.2f}<extra></extra>", showlegend=False)
    style(fig, height=max(300, len(rows) * 21 + 80))
    fig.update_yaxes(autorange="reversed", automargin=True)
    fig.update_xaxes(range=[1, 5], row=1, col=1)
    fig.update_xaxes(range=[0, 7], row=1, col=2)
    fig.add_vline(x=stl.IMPORTANT, line_dash="dot", line_color=GRAY, row=1, col=1)
    st.markdown(f"#### {title}")
    draw(fig, key)
    flagged = rows[rows.low_precision]
    if len(flagged):
        st.caption("Low precision (O\\*NET suggests caution): " + ", ".join(flagged.skill_name) + ".")


def render_profile(region_name: str):
    st.markdown("### Occupation skill profile")
    st.write("The skills, knowledge, software and tools O\\*NET data lists for an occupation, with Kansas pay and "
             "projected openings.")
    soc, onet = _pick_occupation("skills_prof_")
    t = load_tables()
    occ = t["onet_occupations"].set_index("onet_code").loc[onet]
    proj = _ks_projection(soc)
    reg = sf.detailed(t["ks_occ_proj_region_s20"])
    reg_row = reg[reg.soc_code.eq(soc) & reg.areaname.eq(region_name + " Area")]
    cols = metric_columns(4, "skills_prof_metrics")
    with cols[0]:
        st.metric("Kansas median pay (OEWS)", _money(_latest_pay(soc)))
    with cols[1]:
        st.metric("Kansas openings a year (KDOL)", _fmt(proj.annual_openings) if proj is not None else "—")
    with cols[2]:
        st.metric(f"{region_name} region openings a year", _fmt(reg_row.annual_openings.iloc[0]) if len(reg_row) else "—")
    with cols[3]:
        st.metric("O\\*NET Job Zone", "1–2" if str(occ.job_zone) == "2" else (str(occ.job_zone) or "—"))
    st.caption(f"{occ.onet_title} ({onet}; SOC {soc}). {occ.description} O\\*NET ratings last updated "
               f"{occ.rating_date}. "
               + (f"Typical entry education (BLS via KDOL): {proj.education}. " if proj is not None
                  and isinstance(proj.education, str) else "")
               + "Ratings are national, not Kansas requirements.")
    prof = t["occupation_skill_profile"]
    p = prof[prof.occupation_system.eq("onet_soc_2019") & prof.occupation_code.eq(onet)]
    wide = p.pivot_table(index=["skill_name", "skill_type", "low_precision"], columns="measure_id",
                         values="value", aggfunc="first").reset_index()
    skills = wide[wide.skill_type.isin(["essential_skill", "transferable_skill"])]
    know = wide[wide.skill_type.eq("knowledge")]
    c1, c2 = st.columns(2)
    with c1:
        _rating_bars(skills, "skills_prof_skills", "Skills")
    with c2:
        _rating_bars(know, "skills_prof_knowledge", "Knowledge")
    st.caption("Blue bars are rated important (3 or more). Level is how much of the skill the job needs.")
    tech = t["onet_technology"][t["onet_technology"].onet_code.eq(onet)]
    sw, tools = tech[tech.skill_type.eq("software")], tech[tech.skill_type.eq("tool")]
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Software")
        if sw.empty:
            st.caption("None listed.")
        else:
            st.dataframe(sw.assign(flags=np.where(sw.in_demand, "In demand", np.where(sw.hot_technology, "Hot technology", "")))
                         [["class_name", "example", "flags"]].sort_values(["class_name", "example"])
                         .rename(columns={"class_name": "Type", "example": "Example", "flags": "Flag"}),
                         hide_index=True, width="stretch", height=300)
            st.caption("Flags are O\\*NET's national markers from employer job postings.")
    with c2:
        st.markdown("#### Tools")
        if tools.empty:
            st.caption("None listed.")
        else:
            st.dataframe(tools[["class_name", "example"]].sort_values(["class_name", "example"])
                         .rename(columns={"class_name": "Type", "example": "Example"}),
                         hide_index=True, width="stretch", height=300)
            st.caption("From the O\\*NET 30.2 database (February 2026), the last release that published tools.")
    with st.expander("Abilities and work activities"):
        other = wide[wide.skill_type.isin(["ability", "work_activity"])].sort_values("importance", ascending=False)
        st.dataframe(other.rename(columns={"skill_name": "Element", "skill_type": "Type",
                                           "importance": "Importance", "level": "Level",
                                           "low_precision": "Low precision"}).round(2),
                     hide_index=True, width="stretch")
    st.markdown("#### Related occupations")
    rel = t["onet_related"][t["onet_related"].onet_code.eq(onet)].sort_values("rank")
    if rel.empty:
        st.caption("O\\*NET lists no related occupations for this code.")
    else:
        names = t["onet_occupations"].set_index("onet_code")
        rel = rel.assign(title=rel.related_code.map(names.onet_title),
                         soc=rel.related_code.map(names.soc_code))
        rel["Kansas median pay"] = [_money(_latest_pay(s)) for s in rel.soc]
        st_ = sf.detailed(t["ks_occ_proj_state_s20"]).set_index("soc_code")
        rel["Kansas openings/yr"] = rel.soc.map(st_.annual_openings)
        st.dataframe(rel[["rank", "tier", "title", "related_code", "Kansas median pay", "Kansas openings/yr"]]
                     .rename(columns={"rank": "Rank", "tier": "Tier", "title": "Occupation", "related_code": "O*NET"}),
                     hide_index=True, width="stretch")
        st.caption("O\\*NET's related occupations are similar jobs, built from what people do, know and are called. "
                   "They are not observed career moves.")
    cip = t["cip"]
    progs = cip[cip.occupation_code.eq(soc)]
    st.markdown("#### Related programs (CIP 2020)")
    if progs.empty:
        st.caption("The NCES CIP–SOC crosswalk links no programs to this occupation.")
    else:
        st.dataframe(progs[["program_code", "program_title"]].rename(
            columns={"program_code": "CIP", "program_title": "Program"}), hide_index=True, width="stretch")
        st.caption("Official NCES CIP 2020–SOC 2018 crosswalk: membership, not a count of graduates.")


# ── View 5: matcher ──────────────────────────────────────────────────────────
def render_matcher():
    st.markdown("### Skills matcher: what do we call this job?")
    st.write("Enter the skills a job takes, or paste a job description, to see the five closest occupations, "
             "what matched, what the role also needs, and the programs and Kansas pay tied to each.")
    space = load_space()
    mode = st.radio("Input", ["Pick skills", "Paste a job description"], horizontal=True, key="skills_m_mode")
    skills: dict[str, float] = {}
    terms: list[str] = []
    if mode == "Pick skills":
        picked = st.multiselect("Skills and knowledge the job needs", space.skills, key="skills_m_skills",
                                default=["Troubleshooting", "Repairing", "Equipment Maintenance", "Installation",
                                         "Programming", "Computers and Electronics", "Mechanical"])
        core = st.multiselect("Core skills (counted double)", picked, key="skills_m_core")
        skills = {s: (2.0 if s in core else 1.0) for s in picked}
        terms = st.multiselect("Software and tools used (optional)", space.tech_terms(), key="skills_m_terms",
                               placeholder="Type to search, for example 'programmable logic'")
    else:
        text = st.text_area("Job description", key="skills_m_text", height=160,
                            placeholder="Paste the description here.")
        st.caption("The text is matched inside this app against O\\*NET skill names, software and tool examples and "
                   "job titles. It is not sent anywhere or saved. Do not paste confidential employer material.")
        if text.strip():
            skills, terms, titles = space.from_text(text)
            st.write("**Skills found:** " + (", ".join(sorted(skills)) or "none"))
            st.write("**Software and tools found:** " + (", ".join(terms) or "none"))
            if not titles.empty:
                names = space.title
                st.write("**Job titles found (shown, not scored):** " + "; ".join(
                    f"{r.job_title} → {names.get(r.onet_code, '')}" for r in titles.head(6).itertuples()))
    if not skills:
        st.info("Add at least one skill to see matches.")
        return
    results, hybrid = space.match(skills, terms)
    t = load_tables()
    cip = t["cip"]
    for i, r in enumerate(results.itertuples(), 1):
        with st.container(border=True):
            a, b = st.columns([3, 1])
            with a:
                st.markdown(f"**{i}. {r.title}** · O\\*NET {r.onet_code} · SOC {r.soc_code} · Job Zone {r.job_zone}")
            with b:
                st.progress(min(1.0, r.score / 100), text=f"Match {r.score:.0f}")
            st.write("**Matched:** " + (", ".join(r.matched) or "none"))
            if r.below_important:
                st.write("**Picked but not rated important here:** " + ", ".join(r.below_important))
            st.write("**This role also needs:** " + ", ".join(r.also_needs))
            if r.technology_hits:
                st.write("**Software and tools matched:** " + ", ".join(r.technology_hits))
            proj = _ks_projection(r.soc_code)
            st.caption(_md(f"Kansas median pay {_money(_latest_pay(r.soc_code))} · Kansas openings a year "
                       f"{_fmt(proj.annual_openings) if proj is not None else '—'}"))
            progs = cip[cip.occupation_code.eq(r.soc_code)]
            if len(progs):
                st.caption("Related programs: " + "; ".join(
                    f"{c} {p.rstrip('.')}" for c, p in zip(progs.program_code.head(6), progs.program_title.head(6)))
                    + (" …" if len(progs) > 6 else ""))
    if hybrid:
        st.info(f"This looks like a hybrid of **{hybrid['titles'][0]}** and **{hybrid['titles'][1]}**: a worker "
                f"with both skill sets fits the list better than either occupation alone.")
    st.caption("The score ranks relative fit (100 = identical rating pattern); it is not a probability. Skills that "
               "separate occupations count more than skills every job needs. Results are suggestions: naming a "
               "credit program still goes through WSU Tech's normal approval process.")


# ── View 6: career ladder ────────────────────────────────────────────────────
def render_ladder():
    mode = st.radio("Career ladder", LADDER_MODES, horizontal=True, key="skills_lad_mode",
                    label_visibility="collapsed")
    if mode == LADDER_MODES[0]:
        render_feeders()
    else:
        render_worked_example()
    _compare_any_two()


def _kansas_pay() -> pd.Series:
    pay = load_tables()["oews_pay_percentiles_s20"]
    return pay.set_index("soc_code").a_median if not pay.empty else pd.Series(dtype=float)


def _kansas_openings() -> pd.Series:
    proj = load_tables()["ks_occ_proj_state_s20"]
    if proj.empty:
        return pd.Series(dtype=float)
    return sf.detailed(proj).drop_duplicates("soc_code").set_index("soc_code").annual_openings


def _onet_labels(space: stl.SkillSpace) -> list[str]:
    occ = load_tables()["onet_occupations"]
    rated = occ[occ.rated & occ.onet_code.isin(space.IM.index)].sort_values("onet_title")
    return [f"{r.onet_title} ({r.onet_code})" for r in rated.itertuples()]


def _code_of(label: str) -> str:
    return label.rsplit("(", 1)[1].rstrip(")")


def _feeder_table(frame: pd.DataFrame, openings: pd.Series, *, related: bool, reasons: bool = False):
    out = pd.DataFrame({"Occupation": frame.title, "Role": frame.role,
                        "Critical skills covered": (frame.coverage * 100).round(0),
                        "At target level": [f"{a} of {b}" for a, b in zip(frame.n_ready, frame.n_critical)],
                        "Average gap": frame.mean_gap.round(2)})
    if reasons:
        out["Why not a feeder"] = frame.reasons
    out["Job Zone"] = frame.job_zone.map(_fmt)
    out["Kansas median pay"] = frame.pay.map(_money)
    out["Kansas openings a year"] = frame.soc_code.map(openings).map(_fmt)
    if related:
        out["O*NET related"] = frame.tier + " · " + frame.listed
    out["O*NET code"] = frame.onet_code
    st.dataframe(out, hide_index=True, width="stretch", column_config={
        "Critical skills covered": st.column_config.ProgressColumn(
            "Critical skills covered", min_value=0, max_value=100, format="%d%%",
            help="Share of the target's critical-skill profile already rated important here, counting each "
                 "skill up to the target's level and weighting distinctive skills more.")})


def render_feeders():
    st.markdown("### Career ladder: which jobs build into this career?")
    st.write("Pick a target career. The view finds the skills that set it apart, sorts O\\*NET's related "
             "occupations into feeders, peers and steps beyond, then adds other occupations that already "
             "share most of those skills.")
    space = load_space()
    labels = _onet_labels(space)
    default = next((i for i, l in enumerate(labels) if l.endswith(f"({DEFAULT_TARGET})")), 0)
    a, b = st.columns([3, 1])
    with a:
        target = _code_of(st.selectbox("Target career", labels, index=default, key="skills_fd_target"))
    with b:
        n = st.slider("Critical skills", stl.CRITICAL_MIN, stl.CRITICAL_MAX, stl.CRITICAL_MIN, key="skills_fd_n")
    strict = st.toggle("Feeders must be in a lower Job Zone (leave off to allow the same Job Zone)",
                       key="skills_fd_strict")
    pay, openings = _kansas_pay(), _kansas_openings()
    res = space.feeders(target, n, pay, strict_zone=strict)
    soc = space.soc.get(target)
    cards = [("Job Zone", _fmt(res["job_zone"])), ("Kansas median pay", _money(res["pay"])),
             ("Kansas openings a year", _fmt(openings.get(soc)))]
    for col, (head, value) in zip(metric_columns(3, "skills_fd_cards"), cards):
        with col:
            with st.container(border=True):
                st.caption(head)
                st.markdown(f"**{_md(value)}**")

    crit = res["critical"]
    st.markdown(f"#### 1. Critical skills ({len(crit)})")
    st.caption("Skills and knowledge the target rates important (3 or more of 5) that set it apart, ranked by its "
               "rating times how much the skill varies across occupations. Left out as common to most jobs "
               "(rated important by two-thirds or more of occupations): "
               + ", ".join(space.common_skills()) + ".")
    if len(crit) < n:
        st.caption(f"This career rates only {len(crit)} skills important that are not common to most jobs, so the "
                   f"list has {len(crit)} rather than {n}.")
    if len(crit):
        st.dataframe(crit.assign(skill_type=crit.skill_type.map(TYPE_LABELS)).rename(columns={
            "element": "Skill or knowledge", "skill_type": "Type", "importance": "Importance (1–5)",
            "level": "Target level (0–7)"})[["Skill or knowledge", "Type", "Importance (1–5)",
                                             "Target level (0–7)"]].round(2), hide_index=True, width="stretch")
    if res["too_few"]:
        st.info(f"Fewer than {stl.CRITICAL_FLOOR} distinctive skills: too few to sort feeders from peers "
                "reliably. Use the comparison below to check a specific move.")
        return

    rel = res["related"]
    feeders = rel[rel.role.isin(stl.FEEDER_ROLES)]
    st.markdown(f"#### 2. Feeders from O\\*NET's related occupations ({len(feeders)})")
    zone = "a lower Job Zone" if strict else "the same or a lower Job Zone"
    st.caption(_md(f"Starting point: occupations O\\*NET lists as related to the target, or that list it. A feeder is "
                   f"in {zone}, pays less in Kansas, and is on average at least {stl.FEEDER_GAP_MIN} O\\*NET level "
                   "points below the target across the critical skills. Sorted by O\\*NET tier (Primary-Short, "
                   "then Primary-Long, then Supplemental), then by how much of the target's critical-skill profile "
                   "it already covers."))
    if feeders.empty:
        st.info("No related occupation passes the feeder rules for this career.")
    else:
        show_all = len(feeders) > 15 and st.toggle(f"Show all {len(feeders)} feeders", key="skills_fd_all")
        _feeder_table(feeders if show_all or len(feeders) <= 15 else feeders.head(15), openings, related=True)
        if feeders.role.eq(stl.PAY_UNCHECKED).any():
            st.caption("'Feeder, pay not checked': Kansas publishes no median pay for this occupation or the target, "
                       "so only the Job Zone and skill-gap rules were applied.")
    others = rel[~rel.role.isin(stl.FEEDER_ROLES)]
    if len(others):
        with st.expander(f"Related occupations that are peers or steps beyond ({len(others)})"):
            _feeder_table(others, openings, related=True, reasons=True)

    fill = res["fill_ins"]
    st.markdown(f"#### 3. Other possible feeders: skill overlap only ({len(fill)})")
    st.caption(f"Occupations not on O\\*NET's related list that pass the same feeder rules and already cover at least "
               f"{stl.FILL_IN_MIN_COVERAGE:.0%} of the target's critical skills. Skill overlap does not show "
               "licensing, certification or hiring barriers: check these with employers and faculty before "
               "advising anyone.")
    if fill.empty:
        st.info("No other occupation passes the rules at that coverage.")
    else:
        _feeder_table(fill, openings, related=False)

    pool = pd.concat([feeders, fill], ignore_index=True)
    if len(pool):
        st.markdown("#### 4. Skill gap from a feeder")
        names = [f"{r.title} ({r.onet_code})" for r in pool.itertuples()]
        src = _code_of(st.selectbox("Feeder", names, key="skills_fd_src"))
        st.caption(f"O\\*NET related occupations: {space.related_tier(src, target)}.")
        _gap_block(space, src, target, "skills_fd_gap")
    st.caption("Feeders come from O\\*NET skill and knowledge ratings and related-occupation lists, which measure "
               "similarity, not observed career moves. Pay is Kansas OEWS median annual pay; a feeder list is a "
               "starting point for faculty and employer review, not a promised pathway.")


def render_worked_example():
    st.markdown("### Career ladder: industrial electrician to automation control specialist")
    space = load_space()
    t = load_tables()
    L = stl.LADDER
    (l1, c1), (l2, c2) = L["main"]
    ol, oc = L["offshoot"]
    title = space.title
    _ladder_diagram(space, t)
    st.caption("The path is from WSU Tech field experience. O\\*NET related occupations measure similarity, not "
               "observed career moves, so the path still needs career-transition evidence before pay "
               "progression is promised.")

    st.markdown("#### 1. Base skills shared by the starting jobs")
    base = space.base_skills(L["entry"])
    st.caption("Starting jobs: " + "; ".join(f"{title.get(c, c)} ({c})" for c in L["entry"])
               + ". Skills all three rate important, with the lowest level among them. This becomes the "
                 "entry program's content.")
    st.dataframe(base.rename(columns={"element": "Skill or knowledge", "lowest_level": "Level (lowest of the three)",
                                      "skill_type": "Type"}).round(2), hide_index=True, width="stretch")

    st.markdown(f"#### 2. Step: {l1} → {l2}")
    _gap_block(space, c1, c2, "skills_lad_step1")

    st.markdown(f"#### 3. Top rung: {L['top_rung_label']}")
    st.write("The top rung is defined by a group of skills, not one job title. Modules can be earned in any "
             "order; completing all of them marks a worker as top-rung pay eligible.")
    fam = L["top_rung_family"]
    st.caption("Skills come from the controls family: " + "; ".join(f"{title.get(c, c)} ({c})" for c in fam)
               + ". A skill joins when at least two of the three rate it important and the family's highest level "
                 "is at least 0.5 above the automation technician's.")
    bundle = space.bundle(c2, fam)
    mods = stl.modules(bundle)
    done = 0
    trainable = mods[~mods.proposed_length.str.startswith("folded")]
    for m in mods.itertuples():
        folded = m.proposed_length.startswith("folded")
        label = f"{m.theme} · {m.proposed_length}" + ("" if folded else f" · {', '.join(m.elements)}")
        if folded:
            st.caption(f"{m.theme}: {', '.join(m.elements)} (built into each module).")
            continue
        if st.checkbox(label, key=f"skills_lad_mod_{m.Index}"):
            done += 1
    st.progress(done / max(1, len(trainable)), text=f"{done} of {len(trainable)} modules complete")
    st.dataframe(bundle.drop(columns=["raised_by", "weight"]).rename(columns={
        "element": "Skill or knowledge", "level_now": "Technician level", "level_target": "Top-rung level",
        "gap": "Gap", "support": "Important in (of 3)", "theme": "Module"}).round(2),
        hide_index=True, width="stretch")
    sw = space.new_technology([c2], fam, min_support=2)
    if len(sw):
        with st.expander(f"Software the bundle adds ({len(sw)} items listed by 2 or more family occupations)"):
            for klass, g in sw.groupby("class_name"):
                st.write(f"**{klass}:** " + ", ".join(g.example))
    _pay_band(space, t, done == len(trainable) and len(trainable) > 0)

    st.markdown(f"#### Offshoot: {ol}")
    st.write("Robotics is an alternative path for someone from the same background, not a main-line rung.")
    tab_a, tab_b = st.tabs([f"From {l2.lower()}", f"Directly from {l1.lower()}"])
    with tab_a:
        st.caption(f"O\\*NET related occupations: {space.related_tier(c2, oc)}.")
        _gap_block(space, c2, oc, "skills_lad_rob_a")
    with tab_b:
        st.caption(f"O\\*NET related occupations: {space.related_tier(c1, oc)}. The direct jump is longer.")
        _gap_block(space, c1, oc, "skills_lad_rob_b")


def _compare_any_two():
    space = load_space()
    (_, c1), (_, c2) = stl.LADDER["main"]
    title = space.title
    st.markdown("#### Compare any two occupations")
    occ = load_tables()["onet_occupations"]
    rated = occ[occ.rated].sort_values("onet_title")
    labels = [f"{r.onet_title} ({r.onet_code})" for r in rated.itertuples()]
    a, b = st.columns(2)
    with a:
        src = st.selectbox("From", labels, index=labels.index(f"{title[c1]} ({c1})"), key="skills_lad_src")
    with b:
        dst = st.selectbox("To", labels, index=labels.index(f"{title[c2]} ({c2})"), key="skills_lad_dst")
    s_code, d_code = src.rsplit("(", 1)[1].rstrip(")"), dst.rsplit("(", 1)[1].rstrip(")")
    if s_code != d_code:
        st.caption(f"O\\*NET related occupations: {space.related_tier(s_code, d_code)}.")
        _gap_block(space, s_code, d_code, "skills_lad_any")
    st.caption("Gap = skills the next job rates important where its level is at least 0.5 higher. Module themes and "
               "lengths (over 1.5 gap load = 2 weeks) are placeholders for faculty and employer review; O\\*NET "
               "levels do not convert to contact hours.")


def _ladder_diagram(space: stl.SkillSpace, t: dict):
    L = stl.LADDER
    (l1, c1), (l2, c2) = L["main"]
    ol, oc = L["offshoot"]
    pay = t["oews_pay_percentiles_s20"].set_index("soc_code") if not t["oews_pay_percentiles_s20"].empty else None

    def med(code):
        soc = space.soc.get(code)
        return _money(pay.a_median.get(soc)) if pay is not None and soc in pay.index else "Not published"

    fam = [space.soc.get(c) for c in L["top_rung_family"]]
    p75 = pay.a_pct75.reindex(fam).dropna() if pay is not None else pd.Series(dtype=float)
    band = f"${p75.min():,.0f}–${p75.max():,.0f}" if len(p75) else "Not published"
    cards = [(f"1. {l1}", f"O\\*NET {c1}", f"Kansas median {med(c1)}"),
             (f"2. {l2}", f"O\\*NET {c2}", f"Kansas median {med(c2)}"),
             (f"3. {L['top_rung_label']}", "Skill bundle from the controls family",
              f"Kansas 75th percentile {band}")]
    for col, (head, code, pay_line) in zip(metric_columns(3, "skills_lad_cards"), cards):
        with col:
            with st.container(border=True):
                st.markdown(f"**{head}**")
                st.caption(code)
                st.markdown(_md(pay_line))
    with st.container(border=True):
        st.markdown(f"**Offshoot: {ol}** · O\\*NET {oc}")
        st.caption(_md(f"Reached from step 2, or directly from step 1 (a longer path). SOC {space.soc.get(oc)} "
                       f"Kansas pay: {med(oc)}."))
    st.caption("Kansas OEWS annual pay.")


def _gap_block(space: stl.SkillSpace, src: str, dst: str, key: str):
    g = space.gap(src, dst)
    if g.empty:
        st.caption("No skill passes the gap threshold: in O\\*NET ratings this is a lateral move.")
    else:
        fig = go.Figure()
        fig.add_bar(y=g.element, x=g.level_now, orientation="h", name="Now", marker_color=GRAY)
        fig.add_bar(y=g.element, x=g.gap, orientation="h", name="Gap to next job", marker_color=TEAL,
                    base=g.level_now, hovertemplate="%{y}: +%{x:.2f}<extra></extra>")
        style(fig, height=max(240, len(g) * 26 + 80), x_title="O*NET level (0–7)")
        fig.update_layout(barmode="overlay")
        fig.update_yaxes(autorange="reversed", automargin=True)
        draw(fig, key + "_bar")
        mods = stl.modules(g)
        st.dataframe(mods.assign(elements=mods.elements.map(", ".join)).rename(columns={
            "theme": "Module", "elements": "Covers", "gap_load": "Gap load", "proposed_length": "Draft length"}),
            hide_index=True, width="stretch")
    tech = space.new_technology([src], [dst])
    for kind, label in (("software", "New software at the next job"),
                        ("tool", "New tools at the next job (O\\*NET 30.2)")):
        rows = tech[tech.skill_type.eq(kind)]
        if len(rows):
            st.caption(f"{label} ({len(rows)}): " + ", ".join(rows.example.head(15))
                       + (" …" if len(rows) > 15 else ""))


def _pay_band(space: stl.SkillSpace, t: dict, eligible: bool):
    L = stl.LADDER
    socs = [space.soc.get(c) for c in [L["main"][0][1], L["main"][1][1]] + L["top_rung_family"]]
    band = stl.pay_band(t["oews_pay_percentiles_s20"], list(dict.fromkeys(socs)))
    if band.empty:
        st.caption("Kansas pay percentiles are not on file.")
        return
    fam = band[band.soc_code.isin([space.soc.get(c) for c in L["top_rung_family"]])]
    p75 = fam.a_pct75.dropna()
    head = f"${p75.min():,.0f} to ${p75.max():,.0f}" if len(p75) else "not published"
    p90 = fam.a_pct90.dropna()
    room = f"up to ${p90.max():,.0f}" if len(p90) else "not published"
    msg = (f"**Top-rung pay range (Kansas 75th percentile of the controls family): {head}.** "
           f"Headroom at the 90th percentile: {room}.")
    (st.success if eligible else st.info)(_md(msg + (" All modules complete." if eligible else "")))
    fig = go.Figure()
    names = band.soc_title.fillna(band.soc_code)
    for col, name, color in (("a_pct25", "25th", GRAY), ("a_median", "Median", BLUE),
                             ("a_pct75", "75th", TEAL), ("a_pct90", "90th", GOLD)):
        fig.add_scatter(x=band[col], y=names, mode="markers", name=name, marker=dict(size=12, color=color),
                        hovertemplate="%{y}: %{x:$,.0f}<extra>" + name + "</extra>")
    style(fig, height=280, x_title=f"Kansas annual pay, OEWS May {int(band.year.dropna().iloc[0]) if band.year.notna().any() else ''}")
    fig.update_yaxes(automargin=True, autorange="reversed")
    draw(fig, "skills_lad_pay")
    missing = band[band.a_median.isna()].soc_code.tolist()
    st.caption("Pay range for senior roles in these occupations, not a promised wage: OEWS has no skill "
               "dimension, so it does not show that holders of this bundle earn it. "
               + (f"Kansas publishes no figure for SOC {', '.join(missing)}. " if missing else "")
               + "The link from bundle to pay still needs testing with posting salary data and employer pay scales.")


# ── View 7: program gap check ────────────────────────────────────────────────
def render_gap(region_name: str):
    st.markdown("### Program gap check (crosswalk-implied)")
    st.write("Compare a program's related occupations with the skills its region needs most. A skill is "
             "'implied' when at least one occupation the program is linked to rates it important.")
    t = load_tables()
    cip = t["cip"]
    progs = cip.drop_duplicates("program_code").sort_values("program_code")
    labels = [f"{r.program_code} {r.program_title.rstrip('.')}" for r in progs.itertuples()]
    default = next((i for i, l in enumerate(labels) if l.startswith(DEFAULT_PROGRAM)), 0)
    label = st.selectbox("Program (CIP 2020)", labels, index=default, key="skills_gap_cip")
    code = label.split(" ", 1)[0]
    regions = sorted(t["ks_occ_proj_region_s20"].areaname.unique())
    opts = ["Kansas"] + regions
    idx = opts.index(region_name + " Area") if region_name + " Area" in opts else 0
    c1, c2 = st.columns(2)
    with c1:
        scope = st.selectbox("Area", opts, index=idx, key="skills_gap_scope",
                             format_func=lambda s: "Kansas (statewide)" if s == "Kansas" else s)
    with c2:
        rank = st.radio("Rank the area's skills by", ["Annual openings", "Growth"], horizontal=True,
                        key="skills_gap_rank")
    types, basis, top = _controls("skills_gap_")
    region = _filter_types(outlook(scope, basis), types)
    if rank == "Growth":
        region = region.sort_values("pct_change", ascending=False)
    cov = stl.program_skill_coverage(load_ratings(), cip, code)
    gap = stl.program_gap(cov, region, top)
    socs = cip[cip.program_code.eq(code)]
    st.caption(f"Related occupations ({len(socs)}): " + "; ".join(
        f"{s} {n}" for s, n in zip(socs.occupation_code, socs.occupation_title)))
    view = gap[["skill_name", "annual_openings", "pct_change", "important_in_related", "status"]].rename(columns={
        "skill_name": "Skill", "annual_openings": "Openings/yr in occupations needing it",
        "pct_change": "Change, %", "important_in_related": "Related occupations rating it important",
        "status": "Status"})
    st.dataframe(view.round(1), hide_index=True, width="stretch")
    n_gap = int((gap.status != "Implied by related occupations").sum())
    st.caption(f"{n_gap} of {len(gap)} listed skills are not implied by this program's related occupations. "
               "Coverage is inferred from the NCES CIP–SOC crosswalk and O\\*NET ratings; it is not a curriculum "
               "audit and says nothing about what a course teaches. An analyst reviews any gap before it reaches "
               "a program decision.")


# ── Entry point ──────────────────────────────────────────────────────────────
def render_skills(state_fips: str, county_fips5: str, county_name: str):
    st.markdown("## Skills")
    if str(state_fips).zfill(2) != "20":
        st.info("The skills views use Kansas Department of Labor occupational projections, so they are "
                "available for Kansas counties only for now.")
        _attribution()
        return
    t = load_tables()
    if t["occupation_skill_profile"].empty:
        st.warning("The O\\*NET skill tables are not on file. Run fetch_onet.py and skill_profile.py.")
        return
    region_id, region_name, _ = county_region(county_fips5)
    st.caption(f"{county_name} · KDOL region: {region_name or 'not mapped'} · O\\*NET {fetch_onet.ONET_RELEASE} "
               "occupation ratings (national) joined to Kansas occupation data. Skill figures show where the "
               "job mix points; they do not measure what employers ask for in postings.")
    view = st.radio("View", VIEWS, horizontal=True, key="skills_view", label_visibility="collapsed")
    if view == "Skill outlook":
        render_outlook(region_name)
    elif view == "Skills at risk":
        render_ledger(county_fips5, county_name, region_name)
    elif view == "Recent trend":
        render_trend()
    elif view == "Occupation profile":
        render_profile(region_name)
    elif view == "Skills matcher":
        render_matcher()
    elif view == "Career ladder":
        render_ladder()
    else:
        render_gap(region_name)
    _attribution()
