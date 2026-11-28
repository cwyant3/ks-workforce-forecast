# Metropolitan area county lookup (OMB, July 2023)

`cbsa_delineation_202307.csv` lists every county of every core based statistical
area, metropolitan and micropolitan, in the United States and Puerto Rico. It is
a column-renamed copy of the Census Bureau workbook `list1_2023.xlsx`, which is
kept beside it unchanged.

- **Authority:** Office of Management and Budget, OMB Bulletin No. 23-01,
  "Revised Delineations of Metropolitan Statistical Areas, Micropolitan
  Statistical Areas, and Combined Statistical Areas, and Guidance on Uses of the
  Delineations of These Areas", July 21, 2023, applying the 2020 Standards for
  Delineating Core Based Statistical Areas.
- **File:** U.S. Census Bureau, Population Division, "List 1. Core Based
  Statistical Areas (CBSAs), Metropolitan Divisions, and Combined Statistical
  Areas (CSAs), July 2023".
  <https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/list1_2023.xlsx>
- **File date on the Census server:** 2023-08-04. **Retrieved:** 2026-11-18.
- **Currency check, 2026-11-18:** the Census delineation-file directory
  (<https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/>)
  lists 2023 as its newest folder.
- **Hashes and counts:** `cbsa_delineation_202307-provenance.json`. 1,915 county
  rows, 935 areas, of which 393 are metropolitan (including Puerto Rico) and 542
  micropolitan.

Rebuild or verify with `python scripts/build_cbsa_lookup.py` (`--check` compares
the tracked CSV with the workbook and writes nothing). `tests/test_metro_areas.py`
verifies both hashes on every test run.

## What the dashboard uses

The Metro Areas mode uses metropolitan statistical areas only, as whole-county
groups. Twenty-eight touch the five states on file:

| State | Areas | Reaching a state not on file |
|---|---|---|
| Kansas | 7 | none |
| Missouri | 8 | St. Louis, Cape Girardeau (Illinois) |
| Colorado | 7 | none |
| Nebraska | 4 | Omaha (Iowa), Sioux City (Iowa, South Dakota) |
| Oklahoma | 5 | Fort Smith (Arkansas) |

Kansas City, St. Joseph and Joplin span Kansas and Missouri, both on file.

## OMB areas and BLS OEWS areas

These are OMB areas. The BLS OEWS pay areas in `geography.py` (`OEWS_AREAS`,
May 2025 definitions, see `oews-areas-source.md`) are a separate definition
maintained by BLS. For the seven Kansas metropolitan areas the two list the
same Kansas counties in these vintages; a test asserts it, so a future OEWS or
OMB revision that separates them will fail loudly instead of drifting.

## Target list

`metro_area_targets.csv` records, for each of the five states, which areas the
mode lists by default (`targeted` = `yes`) and which appear only behind the
"other areas touching this state" switch (`no`). It is a display choice, not
part of the federal definition, and can be edited by hand. A state with no rows
in the file shows every area that touches it.

Status: **accepted by Chris Wyant on 2026-11-18** ("I can concur with number
one", relayed by the dashboard review session). The
rule marks an area as targeted when the state holds at least 25% of
the area's residents (Census Vintage 2025 county population estimates, July 1,
2025, from `data/demographic_inputs/births_co-est2025-alldata.utf8.csv`). Four
areas fall below it: Joplin and St. Joseph for Kansas, Sioux City for Nebraska,
Fort Smith for Oklahoma.

## Items Requiring Verification

- Whether OMB has issued a delineation update after Bulletin 23-01. The Census
  directory shows none as of 2026-11-18; the OMB bulletin index itself was not
  checked.
- The bulletin's full title is quoted from memory of the published bulletin and
  was not re-read from the OMB PDF on 2026-11-18; the bulletin number and date
  are as printed in the Census workbook's source note.
