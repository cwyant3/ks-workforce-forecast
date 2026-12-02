"""What the commuting figures count, said in the words the tables support.

A state's LODES table is built from its "main" file (workers who live in the
state) and, since the 2024 adoption, its "aux" file (workers who live in any
other state). A table built from main alone counts in-state residents only, and
the page has to say so. These helpers read which of the two a table is and
return the matching labels, so a table and its wording cannot drift apart.
"""
from __future__ import annotations

import pandas as pd

JOB_UNIVERSE = {"JT00": "all jobs", "JT01": "primary jobs (each worker's highest-paying job)"}


def job_universe(frame: pd.DataFrame | None) -> str:
    """'all jobs', 'primary jobs (...)', or '' when the table does not say or mixes universes."""
    if frame is None or "job_type" not in frame or frame.job_type.nunique() != 1:
        return ""
    return JOB_UNIVERSE.get(str(frame.job_type.iloc[0]), "")


def states_counting_other_states(rows: pd.DataFrame, year: int) -> dict[str, bool]:
    """Workplace state -> whether its table holds workers who live in another state, for ``year``."""
    if rows is None or rows.empty:
        return {}
    at = rows[rows.year.eq(year)]
    work, home = at.w_county_fips.str[:2], at.h_county_fips.str[:2]
    return {state: bool((home[work.eq(state)] != state).any()) for state in sorted(work.unique())}


def mixed_coverage(rows: pd.DataFrame, year: int) -> bool:
    """True when some states' tables count out-of-state workers and others do not."""
    return len(set(states_counting_other_states(rows, year).values())) > 1


def single_side_cards(flows: dict) -> list[tuple[str, float | None]]:
    """(title, value) for a page whose workplaces are all in one state."""
    year, jobs, local = flows["year"], flows["jobs"], flows["held_by_area_residents"]
    share = 100 * local / jobs if jobs else None
    first = (f"Jobs located here, {year}" if flows["crosses_state_lines"]
             else f"Jobs located here held by in-state residents, {year}")
    return [(first, jobs), ("Of those, held by residents of these counties", local),
            ("Share held by residents of these counties", share)]


def side_table(flows: dict, state_names: dict) -> pd.DataFrame:
    """One row per workplace state on a page that spans states."""
    sides = flows["by_side"]
    whole = flows["crosses_state_lines"]
    return pd.DataFrame({
        "Workplace side": [state_names.get(s, s) + " counties" for s in sides.state],
        ("Jobs located there" if whole else "Jobs held by residents of the same state"): sides.jobs,
        ("Held by area residents, either state" if whole
         else "Of those, held by residents of the area's counties in that state"): sides.held_by_area_residents})


def whole_area_cards(flows: dict) -> list[tuple[str, float | None]]:
    """Whole-area totals for a page that spans states; empty unless state-line commuters are counted."""
    if not flows["crosses_state_lines"]:
        return []
    jobs, local = flows["jobs"], flows["held_by_area_residents"]
    return [(f"Jobs located in the whole area, {flows['year']}", jobs),
            ("Of those, held by residents of the area", local),
            ("Share held by residents of the area", 100 * local / jobs if jobs else None)]


def in_state_only_warning(flows: dict, single: bool) -> str:
    """Warning for tables that leave out state-line commuters; '' when they are counted."""
    if flows["crosses_state_lines"]:
        return ""
    return ("The commuting tables on file count only workers who live in the same state as their workplace. "
            "Workers who cross a state line to work here are not counted"
            + ("." if single else ", so no share of jobs held by area residents is given for the whole area."))


MIXED_NOTICE = ("The commuting tables on file for these states do not count the same workers: some include "
                "workers who live in another state and some do not. They are not shown together.")


def source_caption(flows: dict, universe: str, coverage: str) -> str:
    counted = ("Workers are counted wherever they live, including other states. " if flows["crosses_state_lines"]
               else "Only workers who live in the workplace's own state are counted. ")
    return (f"OBSERVED · Census LEHD Origin-Destination Employment Statistics (LODES), {flows['year']}"
            + (f", {universe}" if universe else "") + ". Workplace-based job counts by workers' home county. "
            + counted + f"Coverage: {coverage}.")


def limit_bullet(flows: dict | None) -> str:
    """The 'cannot show yet' line about commuting; '' when nothing is left out."""
    if flows is not None and flows["crosses_state_lines"]:
        return ("**Where this area's residents work.** Commuting is shown by workplace: who holds the jobs "
                "located here. Jobs that residents of these counties hold elsewhere are not on this page.")
    return ("**Commuting across state lines.** The stored commuting tables cover workers who live in the "
            "workplace's own state.")


def release_commuting_label(observations: pd.DataFrame, county: str | None = None) -> str:
    """'LODES 2024 primary jobs' for the county panels, read from the release's own LODES rows.

    The captions carried a literal 2023 until 2026-12-02 and would have kept
    saying so over a 2024 release. Falls back to no year when the rows do not
    agree on one.
    """
    if observations is None or not {"source_id", "period_end"}.issubset(observations.columns):
        return "LODES primary jobs"
    rows = observations[observations.source_id.eq("lodes")]
    if county is not None and "geography_id" in rows:
        rows = rows[rows.geography_id.eq(county)]
    years = {str(value)[:4] for value in rows.period_end.dropna().unique()}
    return f"LODES {years.pop()} primary jobs" if len(years) == 1 else "LODES primary jobs"


def county_panel_text(snapshot: pd.DataFrame) -> dict[str, str]:
    """Subtitle and caption for the county commute panel, from the table's own coverage and job universe."""
    complete = "inbound_coverage_complete" in snapshot and bool(snapshot.inbound_coverage_complete.all())
    universe = job_universe(snapshot)
    files = ("Census LEHD OD main and auxiliary files (workers living in any state)" if complete
             else "Census LEHD OD main file (in-state residents only)")
    lead = {"all jobs": "All-jobs", "": "Job"}.get(universe, "Primary-job")
    return {
        "subtitle": f"Share of county jobs filled by local residents vs. in-commuters · {files}",
        "caption": (f"{lead} residence patterns describe existing commuting relationships, not additional "
                    "available workers. Where county residents work is not included."),
    }
