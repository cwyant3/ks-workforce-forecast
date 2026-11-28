# Metro areas

The sidebar's Location section lets a viewer select by county or by metro area.
A metro area has a single page; the four modes apply to county selection only.
Code: `metro_areas.py` (definitions and arithmetic), `dashboard/metro_areas.py`
(the page), `tests/test_metro_areas.py` and `tests/test_metro_page.py`.

## Definition

Metropolitan statistical areas as delineated in OMB Bulletin No. 23-01 (July 21,
2023), read from the Census Bureau's delineation file. Source, hashes and the
rebuild command are in `crosswalks/cbsa_delineation_202307-source.md`. These are
OMB areas, not BLS OEWS pay areas. Micropolitan areas are in the lookup but are
not shown.

## Decisions (Chris Wyant, 2026-11-18)

- **Targets.** An area is listed for a state when the state holds at least 25%
  of the area's residents. Other areas touching the state sit behind a sidebar
  switch. The list is `crosswalks/metro_area_targets.csv`.
- **Whole metros by default.** A metro is shown across state lines, with the
  split by state inside it. An in-state-only view is an optional sidebar switch.
- **Select by county or metro area** in the sidebar.

## How an area is built

Membership comes from the lookup. A state is "on file" when it has a
`projections_s{fips}.parquet` table. If every member county's state is on file
the whole area is shown; otherwise the counties on file are shown and the area
is labelled partial, with the missing counties named. Adding a state's tables
completes its areas with no code change.

| Measure | Rule |
|---|---|
| Working-age forecast | Sum of county medians |
| Participating residents | Sum of county medians |
| Participation rate | Summed labor force / summed residents |
| Labor force, unemployed | Summed LAUS annual counts |
| Unemployment rate | Summed unemployed / summed labor force |
| Sector jobs | Sum of county forecasts, by sector |
| Training awards | Sum over institutions in the counties |
| Commuting | Sum of county-to-county job flows |

Rules that apply to every row:

- A sum is given only when every included county has a value. A missing or
  withheld county makes the sum unavailable; it is never counted as zero.
- States are added together only when their forecast runs share a random seed
  and ACS base year (the check `metro_context.forecast_rows` also applies). If
  they differ, each state's counties are summed separately and no area total is
  given.
- A cross-state area uses the latest year every state reports.
- Tables are read through the app's release-aware reader, so Kansas tables come
  from the adopted release where the release holds them.

## What the page cannot show yet

1. **Forecast ranges.** County percentiles other than the median are never
   added. On the stored tables, adding county 10th and 90th percentiles gave a
   2035 Kansas width of 206,522 against the true statewide width of 115,040
   (measured 2026-11-18 at commit `4ad9b90`). The sum of county medians was
   within 0.1% of the true state median in every year in all five states.
2. **Counties in states not on file.** St. Louis and Cape Girardeau (Illinois),
   Omaha (Iowa), Sioux City (Iowa, South Dakota) and Fort Smith (Arkansas) are
   partial.
3. **Commuting across state lines.** The stored `lodes_s{fips}` tables hold
   only workers who live in the workplace's own state. A cross-state area gets
   a table per state side and no area-wide share.
4. **Observed sector baselines and sector intervals.** Most areas have at least
   one county with no published sector baseline. County prediction intervals
   come from separate county regressions and cannot be added.
5. **One model setting across states.** Kansas uses its adopted migration
   settings; Missouri, Colorado, Nebraska and Oklahoma use the refined settings
   published on 2026-11-18. Medians are added as each state's run produced
   them, and the page says so where the settings differ.
6. **Kansas-only layers.** The adopted county release, KDOL regional occupation
   outlooks and OEWS area wages are not part of the page.
7. **BLS-published metro figures.** The unemployment rate is recomputed from
   county counts; it is not the rate BLS publishes for the metropolitan area.

## Design for area ranges (not built)

`run_all_counties` in `cohort_model.py` already adds every county's simulated
paths into `state_sims` when `return_state_simulations` is set. The same loop
can add them into one array per area:

1. Pass `area_groups`, a mapping from CBSA code to the state's member county
   codes, built from the lookup. For each county, add its `sims["wf"]` to every
   area that contains it.
2. No random draw is added or reordered: each county keeps its own child seed
   and the shared statewide draw. County and state tables must therefore come
   out byte-identical; verify by hashing them before and after the rerun.
3. `run_forecast.py` writes a new `metro_projection_s{fips}.parquet` with the
   area percentiles, the member-county count, the seed and base year, and
   `aggregate_method = percentile_of_aggregate_simulations`. No existing table
   changes shape.
4. The page draws the range for an area whose counties are all in one state.

Open questions before building:

- **Cross-state areas.** Each state's run draws its own statewide migration
  shift, so Kansas and Missouri draws are independent as simulated. Adding the
  two sides needs each side's draws saved (2,000 by 10 values per area side)
  and a decision: treat the two states' shifts as independent, which narrows
  the range if the two sides in fact move together, or model a shared metro
  shift, which is a change to the model.
- **Kansas.** A Kansas rerun must leave the adopted release
  `20261117T221214_8929b5f9` untouched; the new table would sit outside it
  until a new release is adopted.
- **Participating residents.** The same pass can weight each county's paths by
  its fixed participation share to give a range for participating residents.

## Found while building (not fixed here)

- `ipeds_s29`, `ipeds_s08`, `ipeds_s31` and `ipeds_s40` label five award levels
  with raw codes (`level_17` to `level_21`) and stop at collection year 2024;
  `ipeds_s20` names them and runs to 2025. The page maps the codes through
  `fetch_ipeds.CREDENTIAL_LEVELS`; the tables themselves are unchanged.
- The stored `lodes_s{fips}` tables have no job-type column, so the page does
  not say whether they count all jobs or primary jobs.
- The page tests add about 70 seconds to the test run, because they drive the
  real app for every metro area and every county mode.

## Items Requiring Verification

- Whether OMB has issued a delineation update after Bulletin 23-01. The Census
  delineation directory showed none on 2026-11-18; the OMB bulletin index was
  not checked.
- The job universe of the stored LODES tables (all jobs or primary jobs).
- The target shares use Census Vintage 2025 county population estimates and
  were computed once on 2026-11-18; they are not recomputed by the app.
