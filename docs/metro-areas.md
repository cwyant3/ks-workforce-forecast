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
| Working-age forecast | See "Forecast ranges" below |
| Participating residents | See "Forecast ranges" below |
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

1. **One range for a whole metro that spans two states.** Kansas City,
   St. Joseph and Joplin shown whole get a median for the whole area and a
   range for each state's side, not one combined range. See "Still open" under
   "Forecast ranges".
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

## Forecast ranges (built 2026-11-28)

**What is shown.** When the counties on the page are all in one state, the
working-age and participating-residents charts show the median of the area's
simulations and a shaded 80% model range (10th to 90th percentile). That
covers metros inside one state, the in-state counties of a partial metro, and
one state's side of a cross-state metro. Otherwise the line is the sum of
county medians and no range is drawn.

**Why county ranges are not added.** County percentiles other than the median
do not add. On the tables at commit `4ad9b90` (2026-11-18), adding county 10th
and 90th percentiles gave a 2035 Kansas width of 206,522 against the true
statewide width of 115,040. For the 20 multi-county groups in the stored range
tables the simulated 2035 width is 56% to 97% of the added county widths.

**How it is built.** `scripts/build_metro_ranges.py` re-runs a state's
working-age forecast exactly as stored (same ACS table, youth update, settings
and seed) with `run_all_counties(..., return_county_simulations=True)`, which
returns each county's 2,000 simulated paths. It refuses to continue unless the
regenerated county table equals `projections_s{fips}.parquet` value for value.
Then, for each metro area touching the state, it adds the member counties'
paths draw by draw and takes percentiles. Counties in one state run share the
statewide migration draw, so the sum carries the modelled correlation.
Participating residents weight each county's paths by its fixed participation
share from `projections_effective_s{fips}.parquet`; participation is held
constant, so that range reflects population uncertainty only.

**Output.** One new file per state, `data/outputs/metro_projection_s{fips}.parquet`:
one row per area, measure and year with `p5` to `p95`, `mean`, the member
counties, the seed, base year and `county_median_sum`. No other output is
written; on 2026-11-28 every existing file in `data/outputs` and the adopted
Kansas release hashed the same before and after the build.

**Staleness guard.** The page draws a stored range only if `county_median_sum`
equals the sum of county medians in the county table now on file. After any
forecast rerun the range disappears from the page, and
`tests/test_metro_ranges.py` fails, until the build script is run again:

    python scripts/build_metro_ranges.py 20 29 08 31 40
    python scripts/build_metro_ranges.py --check 20 29 08 31 40

The build needs the single-grade enrollment cache in `data/ksde_cache`
(`ksde_grades.parquet` for Kansas, `ccd_grades_s{fips}_novirtual_panel.parquet`
for the refined states). That folder is not tracked.

**Median.** The simulation median differs from the sum of county medians by at
most 0.18% in any year, for either measure. The at-a-glance and member-county
tables use the sum of county medians; the charts with a range use the
simulation median, and say so.

**Kansas.** The Kansas table is new and sits outside adopted release
`20261117T221214_8929b5f9`. It is built from the adopted county forecast,
reproduced exactly, and changes no Kansas figure.

**Each state's side on a whole cross-state page (2026-11-28).** A whole metro
that spans two states shows the area median, then each state's side with its
own stored range: a table column and one chart per side. This needs no
assumption about how the two states move together. Chris chose to show the
sides separately first and leave a combined range for later.

**Still open: whole metros across two states.** Each state's run draws its own
statewide migration shift, so Kansas and Missouri simulations are independent
as run. Adding the two sides needs a decision: treat the two states' shifts as
independent, which narrows the range if the sides in fact move together, or
model a shared metro shift, which changes the model. Until then a whole
cross-state metro shows medians only.

## Where the change is (built 2026-11-28)

Section 4 of the page compares the counties on the page, measured from the ACS
base to the last forecast year:

- **Rate of change by county:** the county's median percent change with that
  county's own 80% range (its stored 10th and 90th percentiles for the last
  year, divided by its base). A county range is valid one county at a time and
  is never added.
- **Residents added or lost by county:** the median change in residents.
- **Change by group of counties:** state sides (on a two-state page) and
  central against outlying counties (the federal designation in the lookup).
  Group rows add county medians and carry no range. Shares are of the counties
  on the page.
- **A one-sentence reading** built from the same table: how many counties gain
  and lose, and which county adds or loses the most.

The section is left out with a note when a county lacks a forecast, and for a
one-county page, where there is no shift between counties to show. Code:
`metro_areas.county_change`, `group_change`, `side_ranges`.

## Found while building (not fixed here)

- `ipeds_s29`, `ipeds_s08`, `ipeds_s31` and `ipeds_s40` label five award levels
  with raw codes (`level_17` to `level_21`) and stop at collection year 2024;
  `ipeds_s20` names them and runs to 2025. The page maps the codes through
  `fetch_ipeds.CREDENTIAL_LEVELS`; the tables themselves are unchanged.
- The stored `lodes_s{fips}` tables have no job-type column, so the page does
  not say whether they count all jobs or primary jobs.
- The page tests add about 70 seconds to the test run, because they drive the
  real app for every metro area and every county mode.
- `run_forecast.py` does not write the range tables; they are a separate build
  step, guarded as described under "Forecast ranges".

## Items Requiring Verification

- Whether OMB has issued a delineation update after Bulletin 23-01. The Census
  delineation directory showed none on 2026-11-18; the OMB bulletin index was
  not checked.
- The job universe of the stored LODES tables (all jobs or primary jobs).
- The target shares use Census Vintage 2025 county population estimates and
  were computed once on 2026-11-18; they are not recomputed by the app.
