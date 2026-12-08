# Data refresh log

Append-only record of what each scheduled refresh routine did. One entry per run,
newest at the bottom. Written by the `ks-refresh-*` routines described in
[data-source-release-calendar.md](data-source-release-calendar.md).

Entry format — keep it parseable:

```
## [YYYY-MM-DD] {source} | {refreshed | no-op | blocked | failed}
Vintage before: {what was in data/outputs}
Vintage after:  {what is there now, or "unchanged"}
Checked:        {how publication was verified}
Outputs changed: {git status --short summary, or "none"}
Validation:     {pass | fail + detail}
Notes:          {anything a human needs to act on}
```

Status meanings:

- **refreshed** — new data published, pulled, validated. Needs a human commit.
- **no-op** — checked, nothing new published yet. No changes made.
- **blocked** — a manual download is required before this source can advance.
- **failed** — the fetch, pipeline, or validation errored. Do not commit.

---

## [2026-08-20] all | routines established
Vintage before: n/a
Vintage after:  n/a
Checked:        release calendars reviewed for all 14 sources
Outputs changed: none
Validation:     n/a
Notes:          Per-source routines created and `refresh_dashboard.py` given
                `--sources` / `--states` targeting. See
                data-source-release-calendar.md. Flagged on creation: the KDOL
                labor force export was 91 days old (three monthly vintages
                behind) and the BLS 2025-35 national projections cycle was
                expected imminently.

## [2026-08-20] KDOL labor force | refreshed
Vintage before: monthly through 2026-03 (labforce__99999999.xls, HTML export, 2026-05-21)
Vintage after:  monthly through 2026-06 (labforce__99999999.xlsx, 2026-08-20)
Checked:        new KLIC export confirmed to carry the same 23-column KDOL schema;
                66,978 monthly rows, 1976-2026, Areatype 01/04 present
Outputs changed: kdol_labforce_county_s20.parquet, kdol_labforce_state_s20.parquet,
                kdol_labforce_county_recent_s20.parquet (24-month window
                2024-07 -> 2026-06, 105 counties)
Validation:     parser sanity checks pass (105 counties, 3-char county_fips,
                24 distinct months); full pipeline not yet re-run
Notes:          Export was saved as .xlsx while the pipeline hardcoded .xls, so it
                would have been ignored — the stale .xls would have kept parsing
                silently. Fixed three format assumptions in
                parse_manual_kdol_labforce.py: read_html cannot open a real xlsx,
                the header-shift is HTML-only, and Areatype arrives as int (4) not
                str ("04") — that last one would have produced EMPTY county and
                state outputs without erroring. Driver now picks the most recently
                downloaded labforce__*.xls* by mtime. Also fixed a misleading print
                that reported the recent window's newest month as "2026/12" by
                taking max(year) and max(month) independently. Legacy .xls path
                regression-tested and still works.

## [2026-08-24] KDOL labor force | blocked
Vintage before: monthly through 2026-06 (labforce__99999999.xlsx, downloaded 2026-08-20)
Vintage after:  unchanged — monthly through 2026-06
Checked:        KDOL published the July 2026 Kansas Labor Market Report, statewide
                *and sub-state*, on 2026-08-21 (3rd Friday, as the calendar predicts).
                Confirmed via Hays Post, 2026-08-21, reporting KDOL county-level July
                figures ("Unemployment in Ellis County was up .1% in July from 3.5% in
                June"); KS statewide July rate 3.8% SA, LFPR 66.7%. dol.ks.gov and
                bls.gov both return HTTP 403 to the fetch tool, so the agency's own
                release page could not be read directly — see Notes.
                On-disk state verified two ways: the raw export
                data/kdol_cache/labforce__99999999.xlsx maxes at Periodyear*100+Period
                = 202606 (72,432 rows, 23-column KDOL schema intact), and
                kdol_labforce_county_recent_s20.parquet holds a 24-month window
                2024-07 -> 2026-06 across 105 counties.
Outputs changed: none — parser not run
Validation:     n/a (no refresh attempted)
Notes:          ONE monthly vintage behind. Chris needs to re-export the LAUS labor
                force report from https://klic.dol.ks.gov/ into data/kdol_cache/ as
                labforce__*.xls or .xlsx, then re-run this routine. Either format is
                fine — do not rename the extension.

                Staleness check gave a FALSE GREEN: the dry-run reported "KDOL labor
                force: ok 4d" because the 40-day window measures the file's *download*
                mtime, not the newest month inside it. The 2026-08-20 download landed
                one day before the 2026-08-21 release, so a freshly-downloaded file is
                nonetheless a vintage behind. The mtime heuristic cannot catch this
                class of miss on its own; the parquet max-period check in STEP 1 is
                what caught it, and is the check that actually matters. Worth
                considering a vintage-aware staleness signal (newest month in the
                parquet vs. the month expected for today's date) rather than file age.

                Pre-existing uncommitted work in the tree is from the 2026-08-20 run,
                not this one: the three kdol_labforce_*_s20.parquet files plus
                parse_manual_kdol_labforce.py, refresh_dashboard.py, README.md,
                fetch_ipeds.py, fetch_qcew.py, and the two untracked docs/ files still
                await a human commit. Whoever re-exports should expect the July refresh
                to stack on top of that diff rather than produce a clean one.

                No benchmark-revision signal this cycle — the annual revision landed
                2026-05-22 and is already in the adopted history.

## [2026-08-27] CBP | blocked
Vintage before: reference years 2015–2022 (data/outputs/cbp_estab_trends_s20.parquet
                year_range maxes at "2015–2022", n_years 8; data/cbp_cache/cbp_s20.parquet
                holds years 2015…2022, 5,686 rows, cached 2026-08-02)
Vintage after:  unchanged — 2015–2022
Checked:        No new vintage published. census.gov CBP updates page states "2023 CBP
                and ZBP were released June 26, 2025" and lists no 2024 release; the
                newest reference year advertised is 2023. Corroborated against the API
                catalog: api.census.gov/data.json advertises CBP vintages 1986…2023 with
                no 2024 endpoint. So the calendar's expectation holds — 2024 CBP is
                still not out as of today, and the Jun/Jul/Aug fire window found nothing.
Outputs changed: none — cache NOT cleared, pipeline not run (see Notes)
Validation:     n/a (no refresh attempted)
Notes:          **We are one published vintage behind, and STEP 2 cannot fix it.** The
                2023 vintage published 14 months ago (2025-06-26) and we never picked it
                up, because `fetch_cbp.py:39` hardcodes the year list:

                    CBP_YEARS = list(range(2015, 2023))   # 2015–2022

                CBP is therefore the same *notify-only* class as ACS (#1) — a cache clear
                alone re-downloads the identical years — but it is NOT listed in the
                calendar's "Sources that need a code change, not just a cache clear"
                section. That omission is why this went unnoticed for a year: every
                automated check compared "newest published" against "what the fetcher was
                told to want" rather than against the vintage actually on disk.

                I deliberately did NOT run `refresh_dashboard.py --sources cbp --states
                bloc`. It would have cleared data/cbp_cache and re-pulled 2015–2022 for
                all five states — the exact waste the ACS carve-out exists to prevent —
                and advanced nothing. Cache left intact.

                REQUIRED HUMAN ACTION — one-line change, then a normal refresh:
                  1. fetch_cbp.py:39 → `CBP_YEARS = list(range(2015, 2024))  # 2015–2023`
                  2. `python refresh_dashboard.py --sources cbp --states bloc`
                  3. README §5 row 6: "County×NAICS, 2015–2022" → "2015–2023"

                Pre-verified so step 1 is safe: CBP 2023 uses **NAICS2017**, so
                `_NAICS_VAR` (year >= 2017 → NAICS2017) is already correct and needs no
                edit. All five bloc states return 2023 county data — NAICS 23 county row
                counts, 2022 → 2023: KS 99→99, CO 61→62, MO 114→114, NE 83→81, OK 77→77.
                Expect n_years to go 8 → 9 and year_range to become "2015–2023", which
                shifts every estab_slope / estab_pct_chg — i.e. a forecast-affecting
                change, which is why this routine reports it rather than making it.

                ENVIRONMENT — CORRECTED, same session. Earlier in this run outbound HTTPS
                from the Bash tool failed repeatedly with WinError 10054 (curl reported
                000, `requests` raised ConnectionResetError on api.census.gov and
                pypi.org), while PowerShell returned 200, and I wrote that Bash was
                broken and routines should use PowerShell. **That was wrong — the failure
                was transient and has cleared.** Re-tested from Bash: `requests`, stdlib
                `urllib`, `curl`, and a raw `ssl` handshake all return 200, both sandboxed
                and with the sandbox disabled. No proxy env vars are set, and the raw
                handshake shows a genuine DigiCert chain (TLSv1.2, ECDHE-RSA-AES256-GCM-
                SHA384) — no TLS interception, nothing to reconfigure. **Do not re-route
                routines to PowerShell.** Most likely a cold sandbox network path at
                session start; if it recurs, retry before concluding anything.

                WHAT THE BLIP ACTUALLY EXPOSED — worth fixing, unlike the above.
                `fetch_cbp.py` turns transient network failure into silently truncated
                data that then gets frozen in cache:
                  - `_fetch_year` issues one request per NAICS code (~19/year, by design —
                    Census 204s on long NAICS lists). It has no error handling, so a
                    single blip on any one of them raises.
                  - That raise is swallowed by the year-level `except Exception` at
                    fetch_cbp.py:175, which prints "Warning … — skipping" and **drops the
                    whole year**, then keeps going.
                  - There is no retry or backoff anywhere.
                  - The cache parquet is written from whatever survived, so a partial
                    fetch is cached and every later run prints `[cache] CBP 20` and
                    returns the truncated data until someone manually clears it.
                At 9 years x ~19 NAICS x 5 states the adopted refresh is ~855 requests —
                ample surface for one blip to quietly cost a year. Same failure class as
                the 2026-08-24 KDOL `Areatype`-as-int bug: wrong data, no error raised.
                Suggested fix: retry with backoff inside the NAICS loop, and refuse to
                write the cache unless every requested year is present.

                Working tree unchanged by this run. The 12 uncommitted entries in
                `git status --short` are all pre-existing from the 2026-08-20 and
                2026-08-24 runs and still await a human commit.

                Next CBP fire is 2027-06-27 unless the cron is widened. If 2024 CBP holds
                the ~18-month lag it should land around June 2026 — already past — so
                2024 may be running late; the Jun/Jul/Aug window is correct but the
                Items Requiring Verification row for "CBP 2024 vintage" should stay open.

## [2026-08-27] CBP | refreshed
Vintage before: 2015–2022 (see the `blocked` entry above from the same day)
Vintage after:  **2015–2023** — the 2023 vintage is now adopted
Checked:        Human unblocked it by authorising the code change. fetch_cbp.py:39
                `CBP_YEARS` 2015–2022 → 2015–2023 (plus the matching docstring default);
                `_NAICS_VAR[2023]` verified to resolve to NAICS2017, no edit needed.
                Then `python refresh_dashboard.py --sources cbp --states bloc`, exit 0.
Outputs changed: 111 modified parquets in data/outputs + 3 new untracked
                (pc_occ_by_sector_s29/s31/s40). Content-level comparison against HEAD:
                **92 byte-identical, 19 genuinely changed** — see Notes for the split.
Validation:     PASS — "Output validation passed." x5, one per state;
                "REFRESH COMPLETE — 5 state(s) regenerated and validated."
Notes:          CBP fetched live for all five states, 9 years each, no dropped years.
                Cache coverage confirmed 2015–2023 / n=9 / MISSING=none for s20, s08,
                s29, s31, s40. Row growth ties out exactly to the fetch log — e.g. KS
                5,686 → 6,356 (+670) against a logged "CBP 2023 (state 20) … 670
                county-NAICS rows"; CO 3,646 → 4,092 (+446) against a logged 446. That
                one-year-exactly match is the check that proves nothing else moved
                inside CBP. `cbp_estab_trends_s*` shifted on estab_slope,
                estab_pct_chg, estab_latest, year_range, n_years in all five states,
                with year_range now "2015–2023" for 411/420 KS rows (the remainder are
                sparse counties Census suppresses in later years — pre-existing pattern).
                The silent-year-drop risk flagged in the `blocked` entry did not fire:
                zero `Warning: CBP` lines.

                **`--sources cbp` did not isolate the diff, and 6 unrelated layers
                drifted.** `--sources` gates cache clearing, but the run still calls
                `run_forecast.py --all`, so everything regenerates. Of the 19 real
                content changes: 10 are CBP (intended), 3 are the pre-existing
                uncommitted KDOL labor-force work from 2026-08-20, and **6 are drift
                a human must review before committing**:
                  - jolts_vacancy_rates.parquet — 9 cells in vacancy_rate_trend_slope
                    (JOLTS re-fetched live, 31 series; upstream revision)
                  - ks_occ_in_demand_top_s20.parquet — 305 cells in work_experience,
                    on_the_job_training
                  - ks_occ_proj_state_s20.parquet — 1,067 cells in education,
                    work_experience, on_the_job_training
                  - pc_occ_proj_s29 / s31 / s40.parquet — **(0,14) → 705 / 782 / 655
                    rows**: Projections Central occupational data for MO/NE/OK was
                    EMPTY in HEAD and is now populated. An improvement, but a
                    substantive one that arrived as a side effect of a CBP refresh.
                Corrected the release calendar, which claimed the diff "isolates the
                source that actually moved" — it does not.

                DRIVER REPORTING BUG: the run printed `[skip] cbp_cache (not present)`
                for a directory that demonstrably existed and was in fact cleared
                (`data/cbp_cache/` went empty, mtime 09:24, then refilled with 5 live
                files). clear_caches() at refresh_dashboard.py:238 is a plain
                `(DATA_DIR / name).exists()`, so this looks like a transient
                OneDrive-path stat miss — the same flakiness class as the network
                resets earlier in the session. Outcome was correct, but a routine that
                reports "skip" while actually clearing will eventually mislead someone
                into a wrong diagnosis. Worth making the message reflect the action.

                NOT COMMITTED, per routine rules. A human must review the 6 drift items
                above — especially the three pc_occ_proj files — before `git add`.

                Two pre-existing UserWarnings fired again and are unrelated to CBP:
                KDOL *UI claims* (data/kdol_cache/kdol_ui_manual.csv, a different
                dataset from the labor-force export) and a legacy Kansas-projections
                path (data/bls_proj_cache/ks_proj_manual.xlsx) that the adopted
                KDOL 2024–2034 workbooks in data/kdol_proj/ have superseded. The
                latter is a stale check worth deleting so it stops crying wolf.

## [2026-08-27] CBP | hardened (code change, no data change)
Vintage before: 2015–2023
Vintage after:  unchanged — 2015–2023
Checked:        n/a — this closes the silent-truncation risk flagged in the two
                entries above. Authorised by Chris after the refresh landed.
Outputs changed: none. fetch_cbp.py only; all five caches verified byte-intact and
                still served offline (6356/4092/7413/4971/5072 rows, 2015–2023, n=9).
Validation:     8/8 behavioural checks pass; `python -m py_compile` clean.
Notes:          Three changes to fetch_cbp.py, all aimed at the same failure mode —
                a transient blip silently costing a year and then freezing it in cache.

                1. `_get_with_retry()` — exponential backoff (4 attempts, 1.5x) on
                   connection resets, timeouts, and 429/5xx. Deliberately does NOT
                   retry other 4xx, which are deterministic. Every per-NAICS request
                   in `_fetch_year` now goes through it.
                2. Partial-pull guard — `fetch_cbp` tracks which years actually
                   returned and raises `CBPPartialFetchError` if any requested year is
                   absent, instead of the old behaviour (print "Warning … skipping",
                   drop the year, cache the remainder). New `allow_partial=True`
                   escape hatch returns the short series but STILL refuses to cache.
                   The old year-level handler printed "Warning"; it now prints "ERROR"
                   so the log line matches the severity.
                3. Stale-cache detection — a cache lacking any requested year is no
                   longer served as if complete; it re-fetches. This makes the
                   original bug self-healing: bumping CBP_YEARS now invalidates the
                   old cache automatically instead of silently returning short data.
                   Note it re-fetches the whole state, not just the missing year,
                   since the cache is one file per state.

                Verified by simulation (not just inspection): retry recovers after 2
                resets; gives up and raises after exhausting attempts; does not retry
                a 404; the guard raises with the missing year named and writes no
                cache; allow_partial returns data and still writes no cache; a
                complete cache is served with zero network calls; a cache missing a
                year triggers re-fetch.

                Behavioural change worth knowing: CBP is an *optional* step
                (`run_cbp`) called bare at run_forecast.py:278, so the guard turns an
                incomplete CBP pull into a hard failure for that state's refresh
                rather than a quiet partial. That is the intent — a wrong forecast is
                worse than a failed run — but it means a genuinely retired upstream
                year will now block the refresh until someone passes explicit `years=`
                or `allow_partial=True`.

## [2026-08-29] BLS national projections | blocked
Vintage before: 2024–2034 cycle (base_year=2024, proj_year=2034 in both
                bls_proj_sector_outlook.parquet — 5 sectors — and
                bls_proj_occupations.parquet — 1,113 occupations)
Vintage after:  unchanged
Checked:        WebSearch (bls.gov 403s WebFetch). The **2025–2035 cycle published
                2026-08-27** at 10:00 ET — confirmed by two independent searches
                landing on bls.gov/news.release/ecopro.nr0.htm ("Employment
                Projections: 2025-2035 Summary", 2025 A01 Results) and reported
                headline figures: total employment 170.3M -> 176.2M, +5.9M jobs,
                +3.5% over the decade vs +10.9% for 2015–25, growth led by private
                healthcare and social assistance. Date is consistent with cadence
                (2024–34 landed 2025-08-28; both are the last Thursday of August).
                Held workbook data/bls_proj_cache/bls_proj_national_manual.xlsx is
                dated 2026-05-21 — the 2024–34 cycle. Outputs (2026-08-27 10:08)
                are newer than the workbook, so the held cycle was already parsed.
Outputs changed: none. `git status --short` shows only the three pre-existing
                uncommitted files unrelated to this run (fetch_bls_proj.py,
                refresh_dashboard.py, run_forecast.py — the 2026-08-27 CBP/refresh
                work). No data/ path touched.
Validation:     n/a — no pipeline run.
Notes:          ACTION REQUIRED, and it is NOT just a download. Two blockers, both
                in fetch_bls_proj.py:

                1. Download the 2025–35 workbook to
                   data/bls_proj_cache/bls_proj_national_manual.xlsx from
                   https://www.bls.gov/emp/tables/occupational-projections-and-characteristics.htm

                2. **This source belongs in the calendar's "need a code change, not
                   just a cache clear" list** alongside ACS and CBP. Dropping the new
                   workbook in place alone changes nothing, and would then parse to
                   nothing:

                   - `fetch_national_projections()` (fetch_bls_proj.py:247-248)
                     defaults `base_year=2024, proj_year=2034`, and run_forecast.py:385
                     calls it with no year arguments. The cache filename is
                     cycle-keyed — `bls_proj_national_{base}_{proj}.parquet` — so the
                     existing bls_proj_national_2024_2034.parquet is served on sight
                     and the manual workbook is never opened. Bumping the defaults to
                     2025/2035 changes the cache key, which is what forces the reread;
                     deleting the old parquet without bumping would just reparse the
                     old cycle under the old label.
                   - The column hints are **year-literal**: `_BASE_EMP_HINTS`
                     (:165) matches "employment, 2024"/"2022" and `_PROJ_EMP_HINTS`
                     (:169) "employment, 2034"/"2032". A 2025–35 workbook labels those
                     columns "Employment, 2025" / "Employment, 2035", so neither
                     matches. `_parse_proj_df` returns an empty frame when
                     base_emp_col is None (:208-209) and the caller only prints
                     "Warning: could not parse BLS projections file" (:308) — a
                     non-fatal warning. Add the 2025/2035 hints, or make the hints
                     year-agnostic.

                Failure mode if step 2 is skipped: no exception, just a warning in
                the log and an empty projections frame — the same silent-emptiness
                class of bug as the KDOL Areatype int/str issue on 2026-08-20.

                When the cycle does advance, check the display labels by hand: the
                dashboard labels this layer by cycle, and Executive Narrative mode
                suppresses unvalidated demand claims. Display layer only — no effect
                on the cohort population model.

                One-state note for the eventual refresh run: this layer writes only
                national files (no _s{fips} suffix) that every state reads, so
                `--states 20` regenerates them for all five deployed states.

## [2026-09-01] BLS national projections + SSA disability | refreshed
Vintage before: BLS national 2024–2034 (bls_proj_occupations.parquet, 1,113 occupations);
                SSA data year 2023 (oasdi_sc24.xlsx, downloaded 2026-05-21)
Vintage after:  BLS national **2025–2035** (1,112 occupations);
                SSA data year **2024** (oasdi_sc25.xlsx, downloaded 2026-09-01)
Checked:        Both workbooks were placed by hand by Chris on 2026-09-01, closing the
                two STALE-103d flags from that morning's supervisor sweep. Cycle read
                from the workbooks themselves, not assumed: Table 1.2 of the BLS book
                carries "Employment, 2025" / "Employment, 2035" columns, and the SSA
                book is named for its publication year (2025 edition = data year 2024).
Outputs changed: 17 files, and — unusually — all 17 are genuinely attributable.
                  - bls_proj_occupations.parquet, bls_proj_sector_outlook.parquet
                    (national, no _s{fips} suffix; every state reads them)
                  - ssa_disability_s{08,20,29,31,40}.parquet
                  - participation_s*, projections_effective_s* (5 each) — downstream
                    of the disability decrement
                No unrelated drift this run, unlike the 2026-08-27 CBP refresh which
                rewrote 111 parquets for 10 CBP files. The difference is that
                `--sources ssa,bls-proj` cleared no API cache at all, so every other
                layer was served from cache and rewrote identically.
Validation:     8/8 per state, all five states pass. Content-diffed against HEAD rather
                than trusting `git status`:
                  - BLS cycle label 2024–2034 -> 2025–2035 in both national files.
                    Sector growth: Healthcare 9.2%->10.1%, Hospitality 3.8%->4.6%,
                    Manufacturing 0.3%->1.2%, Skilled Trades 4.9%->5.2%, and
                    IT/Computer Services 7.2%->**6.3%** — the one sector BLS revised
                    DOWN this cycle. Worth knowing before anyone quotes the IT number.
                  - SSA year 2023 -> 2024 with county counts unchanged (105/64/115/93/77)
                    and SSDI totals down 0.7%–2.6% per state.
                  - projections_effective eff_p50 moved +11 on average and is positive
                    in 63.8% of county-years — the right direction for a shrinking
                    disability decrement. Max delta 314 people; no row-count changes.
Notes:          THREE code changes were required first. Dropping the files in place
                alone would have adopted neither, and would have failed silently in
                both cases — the same class of bug as the 2026-08-20 KDOL Areatype
                int/str issue.

                1. fetch_bls_proj.py — the year-literal column hints are GONE. The
                   old _BASE_EMP_HINTS/_PROJ_EMP_HINTS matched "employment, 2024" /
                   "employment, 2034" literally, so a 2025–35 workbook matched
                   neither, _parse_proj_df returned empty, and the caller printed a
                   warning instead of raising. Replaced with `_EMP_YEAR_RE` matching
                   "Employment, <4 digits>" anchored to the full column name, plus
                   `detect_cycle()`, which takes the earliest year as base and the
                   latest as projection target. The next cycle needs no edit here.
                   The anchor matters: without it the regex would also swallow
                   "Employment distribution, percent, 2025" and "Employment change,
                   numeric, 2025–35", which sit adjacent in the same table.
                2. fetch_bls_proj.py — defaults bumped 2024/2034 -> 2025/2035, which
                   is what changes the cache key and forces the reread, and
                   `_find_manual_workbook()` now accepts a vintage-named workbook
                   (bls_proj_national_2025_2035.xlsx) in preference to the legacy
                   vintage-less bls_proj_national_manual.xlsx. The vintage glob
                   requires a leading digit — a bare `bls_proj_national_*.xlsx` would
                   sort "manual" above "2025_2035" ("m" > "2") and pin the legacy file
                   forever.
                   Added a **cycle-mismatch guard**: if the workbook's detected years
                   disagree with the requested ones, it raises instead of writing a
                   mislabelled parquet. Verified by simulation — requesting 2024–34
                   against the 2025–35 workbook now raises ValueError; requesting the
                   defaults parses 1,112 occupations; a second call hits the parquet
                   cache and returns an identical frame.
                3. scripts/parse_manual_ssa.py — two hardcodings, both silent.
                   `candidates[0]` took whichever workbook the glob listed first, which
                   with oasdi_sc24 and oasdi_sc25 side by side is the OLD one; now
                   `newest_workbook()` sorts and takes the last, preferring the
                   oasdi_sc* naming so a legacy `oasdi_2024.xlsx` cannot sort ahead of
                   it ("2" < "s"). And `--pub-year` defaulted to 2024 while
                   refresh_dashboard.py never passes the flag, so the 2025 edition
                   would have been stamped year=2023 — the previous vintage's label on
                   the new numbers. It is now inferred from the filename, with the flag
                   kept as an override.

                Also fixed, smaller: the BLS UserWarning fired on EVERY refresh telling
                the operator to place a file that was already sitting there, because it
                was emitted before the manual-file lookup. It now fires only when no
                workbook is found. This is the third "warning that cries wolf" removed
                from this pipeline in two weeks; the pattern to watch is a warning
                emitted on the *expected* path rather than the failure path.

                Staleness reporting fixed too: refresh_dashboard.py pinned
                `ssa_cache/oasdi_sc24.xlsx` and `bls_proj_national_manual.xlsx` by exact
                filename, so once the new editions landed beside the old ones the report
                would have kept measuring the age of the SUPERSEDED file and read STALE
                forever. Both are now globs that take the newest match. All six manual
                sources currently report ok.

                NOT COMMITTED, per routine rules. The Streamlit dashboard still serves
                2024–34 BLS and 2023 SSA until someone reviews and pushes. Note the
                dashboard's cycle captions are data-driven (`vintage_label()` reads
                base_year/proj_year off the frame), so they will follow the new vintage
                with no display-layer edit.

                Kansas state projections are unaffected and remain on the KDOL 2024–2034
                cycle — a different source from the BLS national book. README §5 row 12
                now records both cycles separately so the two are not confused.

## [2026-09-02] JOLTS | refreshed
Vintage before: monthly through 2023-12; annual vacancy rates 2015–2023
Vintage after:  monthly through 2026-07; annual vacancy rates 2015–2025
Checked:        WebSearch (bls.gov returns 403 to WebFetch) — JOLTS news release
                "Job Openings and Labor Turnover — July 2026" (2026 M07 results),
                published 2026-09-01, job openings 7.3M / openings rate 4.4%.
                Matches the calendar's expected 2026-09-01 date for Jul 2026.
Outputs changed: data/outputs/jolts.parquet (3,348 -> 4,309 rows),
                data/outputs/jolts_vacancy_rates.parquet (54 -> 66 rows),
                fetch_jolts.py (code change, see Notes).
                No per-state parquets moved — unusually clean for a run that
                invokes run_forecast.py --all. git status --short showed exactly
                those three paths.
Validation:     pass ("Output validation passed"). Content diff confirms no
                historical revision: all 2015–2023 vacancy_rate_pct values are
                bit-identical across the overlap (0 of 54 rows changed), so the
                new years are additive rather than a restatement.
Notes:          THIS WAS NOT A MISSED REFRESH — it was the fourth instance of the
                hardcoded-vintage pattern, and the routine as written could never
                have advanced it. `fetch_jolts.py` had `JOLTS_YEARS =
                list(range(2015, 2024))` and `run_forecast.py` passes no `years`,
                so `--sources jolts` re-downloaded the same nine years every month.
                A monthly source sat 31 months behind while every fire reported
                success. Per the calendar's own lesson (§"Sources that need a code
                change"): compare the newest PUBLISHED vintage against what is in
                data/outputs/, never against what the fetcher is configured to want.

                Two fixes, both permanent — no year bump will be needed next cycle:

                1. `JOLTS_YEARS` replaced with `default_jolts_years()`, computing
                   2015 -> current calendar year. Requesting a partly-published
                   year is harmless (the API returns the months that exist).
                2. Cache self-invalidation. The cache filename `jolts_{seasonal}
                   .parquet` carries NO vintage, and the old code returned it on
                   sight if it existed. That is what made the staleness silent and
                   survivable. It now compares the held years against the requested
                   ones and re-fetches when short — the same guard CBP received
                   2026-08-27. It earned itself immediately on this run: the cache
                   clear FAILED (`[WARN] jolts_cache — could not clear: [WinError 5]
                   Access is denied`, a OneDrive lock), so the refresh advanced only
                   because the guard invalidated the stale parquet. Without it this
                   run would have reported success and changed nothing.

                Third change, methodological — incomplete years are now excluded
                from the annual averages. JOLTS 2026 has 7 of 12 months, and
                `compute_annual_averages` took a plain mean over whatever was
                present. Unguarded, a Jan–Jul mean would have been published as
                "2026", and the dashboard takes `year.max()` as its HEADLINE
                vacancy rate and feeds each year to the trend-slope regression as
                an equally-weighted point. `complete_years()` now gates it (12
                months required) and prints what it dropped. This changes nothing
                for 2015–2025, which are all complete. The monthly jolts.parquet
                still carries all of 2026 — nothing is discarded, it just does not
                masquerade as an annual figure.

                FOR THE REVIEWER — the forecast-relevant part. Trend slopes roughly
                halved in every sector, because the old series ended at the tail of
                the 2021–22 vacancy spike and the model was extrapolating a rising
                trend from it. 2024–25 unwind most of that:

                  Healthcare                  0.457 -> 0.247
                  Hospitality & Entertainment  0.525 -> 0.233
                  IT/Computer Services         0.425 -> 0.236
                  Manufacturing                0.406 -> 0.174
                  Skilled Trades               0.312 -> 0.129

                Headline vacancy rates fall correspondingly (Healthcare 7.5% in
                2023 -> 5.7% in 2025; Hospitality 7.1% -> 5.6%). The dashboard's
                demand-pressure signal will read materially cooler after this is
                pushed. That is the data, not a modelling change — but it is a
                visible shift in the public forecast and worth a look before it
                ships.

                NOT COMMITTED, per routine rules.

                Follow-ups for a human, not done here:
                - The calendar's §"Sources that need a code change" list should
                  gain JOLTS as instance #4 (now self-healing, so it belongs as a
                  resolved note rather than a standing warning). Not edited: that
                  file is the routines' shared authority and a data-refresh run
                  should not rewrite it unreviewed.
                - `scripts/validate_outputs.py` checks nothing about JOLTS at all.
                  A vintage-recency assertion there (newest month within ~90 days
                  of run date) would have caught this in month two instead of
                  month 31. This is the class of defect no amount of scheduling
                  fixes.
                - The failed cache clear is a real operational hazard beyond JOLTS:
                  `--sources X` silently degrades to "serve from cache" for any
                  source whose cache is locked by OneDrive and whose fetcher lacks
                  a freshness guard. Worth auditing which other fetchers return an
                  unvalidated cache on sight.

## [2026-09-02] JOLTS follow-up | tooling
Vintage before: n/a — no data refresh in this entry
Vintage after:  unchanged (data outputs untouched since the entry above)
Checked:        n/a
Outputs changed: docs/data-source-release-calendar.md,
                scripts/validate_outputs.py,
                scripts/audit_cache_freshness.py (new)
Validation:     pass — validate_outputs.py --state 20 passes on current outputs;
                JOLTS guards individually exercised against synthetic bad data
                (see Notes)
Notes:          Closes the three follow-ups left open by the JOLTS entry above.

                1. RELEASE CALENDAR. JOLTS recorded as instance #4 of the
                   hardcoded-vintage class, marked resolved. Two additions beyond
                   the bare record: the note that JOLTS is the only MONTHLY source
                   in that list (which is why 31 months elapsed rather than one
                   annual cycle), and the generalised operational lesson — that
                   `--sources X` silently degrades to "serve from cache" for any
                   source whose cache directory is OneDrive-locked and whose
                   fetcher lacks a freshness guard. A cache clear is best-effort
                   on this machine and cannot be the only thing between a refresh
                   and stale output. §1 now warns that its own "check before
                   working" step is weaker than it appears, since it compares
                   outputs against what the FETCHER wants.

                2. VALIDATOR. `_failures_for_jolts()` added to
                   scripts/validate_outputs.py, wired into validate() as a
                   national check that runs regardless of --state (every state
                   reads the same two files). Asserts: newest reference month
                   within JOLTS_MAX_STALE_DAYS (120); annual file holds only
                   12-month-complete years; no complete year present monthly is
                   absent from the annual averages; all five dashboard sectors
                   present; rates non-null and within 0-25%. Absence of both files
                   is NOT a failure — run_forecast.py writes them only under
                   --jolts and the dashboard degrades to "not loaded".

                   Each guard was exercised against synthetic bad data rather than
                   assumed: the historical bug (frozen at 2023-12) now fails with
                   "976d old (limit 120d)"; a partial 2026 leaked into the annual
                   file fails; a dropped complete year fails; a missing sector, a
                   x100 unit error, an empty frame, and one file present without
                   the other all fail; both-absent correctly passes.

                   One real quirk found while testing, worth knowing before
                   anyone extends this: the annual frame carries a "Total" row
                   whose vacancy_rate_pct is legitimately NULL. _build_series_ids
                   requests only the total-nonfarm openings LEVEL (…JOL) as a
                   scale reference and no matching rate series. The first version
                   of the check failed on it. Null-rate and trend-slope checks are
                   therefore scoped to the five mapped supersectors, and the
                   reason is commented in place so it is not "fixed" back.

                3. CACHE AUDIT — scripts/audit_cache_freshness.py (new).
                   Classifies every .exists()-guarded cache read in every
                   fetch_*.py as VINTAGE-KEYED (filename carries a year, so a new
                   vintage misses the cache — safe by construction), VALIDATED
                   (fixed name but contents checked against requested years), or
                   UNVALIDATED (fixed name returned on sight — the defect). Then
                   cross-checks requested years against years in data/outputs/.
                   --strict exits 1 on any UNVALIDATED read, for CI.

                   THE AUDIT'S FINDING IS THAT JOLTS WAS NOT ISOLATED. 9
                   UNVALIDATED cache reads across 8 modules. Five sources have
                   BOTH halves of the bug in place today — an unvalidated cache
                   AND a year list ending well before the present:

                     laus    year list ends 2023 (3y behind) — fetch_laus.py:156
                     oes     year list ends 2023 (3y behind) — fetch_oes.py:233,336
                     lodes   year list ends 2021 (5y behind) — fetch_lodes.py:144
                     ipeds   year list ends 2023 (3y behind) — fetch_ipeds.py:304
                     ksde    year list ends 2023 (3y behind) — fetch_ksde.py:262

                   Two of those are confirmed unadopted from this calendar's own
                   records, with no further research needed: OEWS May 2025
                   estimates released 2026-05-15, and LODES 8.3 (2022 data)
                   released 2024-11-19. LAUS is the highest priority of the five
                   because its routine fires MONTHLY, so it looks the most
                   actively maintained while being three years behind.

                   Note the counter-intuitive part, called out in the tool's own
                   output because the intuitive reading is backwards: these five
                   show NO shortfall between requested and output years. Both
                   numbers agree precisely BECAUSE both are frozen. A matching
                   pair is not evidence of currency, which is why the contract
                   column exists alongside the year columns.

                   LODES is the instructive case: its per-year sub-caches ARE
                   correctly vintage-keyed, and a combined-cache shortcut checked
                   before the loop bypasses them entirely. Getting the sub-caches
                   right does not help if a fixed-name aggregate short-circuits
                   ahead of them.

                   Registry modelling note: SSA is marked manual: True. Its live
                   path is scripts/parse_manual_ssa.py reading a hand-placed
                   workbook, so SSA_YEARS is vestigial for the API path and
                   comparing it against the single-data-year output produced a
                   false STALE flag in the first run. Contract is still audited;
                   year math is skipped.

                NOT COMMITTED, per routine rules. No data outputs were touched by
                this entry — the diff is one doc, one validator, one new script.

                DELIBERATELY NOT DONE: the five flagged sources were not fixed.
                Each needs its vintage confirmed against its agency first (this
                routine's remit is JOLTS, and three of the five have no confirmed
                published-vintage evidence yet), and each is a separate forecast
                diff a human should review on its own. They are now recorded as
                rows in the calendar's "Items Requiring Verification" table rather
                than left as a paragraph in a log entry. Extending
                validate_outputs.py's recency assertion to those layers is the
                cheapest next step — the machinery is in _failures_for_jolts() and
                per-source thresholds are the only new input needed.

## [2026-09-03] QCEW | refreshed
Vintage before: annual averages 2015-2024; sector base_year 2024 in all five
                sector_projections_s{08,20,29,31,40}.parquet; qcew_cache held
                s{fips}_2015..2024.parquet (50 files)
Vintage after:  annual averages 2015-2025; sector base_year **2025** in all five
                states; qcew_cache holds s{fips}_2015..2025.parquet (55 files)
Checked:        Two things, and only the second one mattered.
                (1) Quarterly release, per the routine's remit: Q1 2026 published
                **2026-08-28** 10:00 ET, confirmed via WebSearch against the BLS
                release archive (bls.gov/news.release/archives/cewqtr_08282026.pdf,
                USDL-26-1424) and the BLS August 2026 schedule list. Matches the
                date this calendar already predicted.
                (2) **The release that actually moved this layer is the ANNUAL
                file, not the quarterly one.** This module consumes
                {year}_annual_by_area.zip, so a new quarter does not advance it.
                Direct probe of data.bls.gov with the pipeline's own UA:
                2024 -> 200 (136,138,122 B, ZIP magic PK/x03/x04),
                2025 -> **200 (114,997,862 B, valid ZIP)**,
                2026 -> 404 (193 B text/html).
                So 2025 annual averages were published (they land with the Q4 2025
                release, ~June 2026) and had been sitting unadopted.
Outputs changed: 57 genuine content changes vs HEAD out of 57 modified data files
                — 0 byte-identical rewrites, which is the reverse of the
                2026-08-27 CBP run and is explained below.
                **The tree was already dirty when this run started**: 43 data
                files carried the uncommitted 2026-09-02 LAUS/LODES/IPEDS/KSDE/
                JOLTS adoptions. So "57 changes vs HEAD" conflates two sessions
                and is NOT this run's footprint.
                This run's own footprint is the 14 paths newly appearing in
                git status between session start and now, and they are exactly
                the QCEW-driven sector layer and nothing else:
                  sector_projections_s{08,29,31,40}         (4)
                  state_sector_projection_s{08,20,29,31,40} (5)
                  state_total_projection_s{08,20,29,31,40}  (5)
                sector_projections_s20 was already dirty, but it did change here —
                its base_year read 2024 at session start and reads 2025 now.
                Note mtime cannot separate the two sessions: --sources qcew still
                invokes run_forecast.py --all, so ~140 outputs carry today's
                timestamp regardless of whether their content moved.
Validation:     pass. scripts/validate_outputs.py passed inline for all five
                states during the run, and was re-run standalone for KS
                afterwards. scripts/audit_cache_freshness.py now reports qcew as
                VINTAGE-KEYED, requested 2015-2025.
Notes:          **SECTOR BASELINE YEAR ADVANCED 2024 -> 2025 IN ALL FIVE STATES.**
                Flagged per routine because the dashboard's baseline labels are
                dynamic — a human should eyeball them. The label plumbing is
                already correct and needs no edit: dashboard/app.py:1023-1029
                reads sec_base_year from the sector outputs' own base_year column
                (falling back to the ACS base_year), deliberately separate from
                the ACS cohort baseline, and sector_model.py:321 derives base_year
                from the QCEW data's max year rather than a literal. Note the ACS
                cohort baseline did NOT move; the two baselines legitimately
                differ now and the UI shows both.

                **FIFTH INSTANCE OF THE FROZEN-YEAR-LIST DEFECT — fixed
                permanently, no bump needed next cycle.** fetch_qcew.py:34 held
                QCEW_YEARS = list(range(2015, 2025)) and run_forecast.py:159
                passes no years, so the request set could never advance past 2024
                no matter what BLS published. Same shape as ACS, CBP, the BLS
                projections cycle, and JOLTS. It is now:
                  - default_qcew_years() computes QCEW_START_YEAR -> last calendar
                    year. Deliberately optimistic: a year's annual averages land
                    ~5 months after its Q4 closes, so asking for last calendar
                    year is right most of the year and merely early in Q1.
                  - _in_publication_window() plus a requests.HTTPError catch at
                    the download call site make that early ask safe: a 404 on one
                    of the two most recent calendar years prints "not published
                    yet" and skips the year; a 404 on anything OLDER re-raises.
                    That asymmetry is deliberate — OES lost its 2024+ files to
                    exactly that kind of silent per-file 403/404, and quietly
                    shrinking the history the trend regression fits on would be
                    worse than failing loudly.
                  - QCEW_YEARS is retained as a module attribute because
                    scripts/audit_cache_freshness.py:98 reads it by name.
                Verified by construction: as of 2027-01-15 the list ends 2026, as
                of 2030-07-01 it ends 2029.

                **The cache clear FAILED and the refresh advanced anyway** —
                the same OneDrive lock JOLTS hit on 2026-09-02:
                  [WARN] qcew_cache - could not clear: [WinError 5] Access is
                  denied: ...\data\qcew_cache
                It removed the files but could not remove the directory itself
                (observed live: the file count fell from 50 to 10, then climbed
                back to 55), so all 11 years did re-fetch and QCEW's routine
                historical revisions were picked up. The refresh was safe
                regardless because this cache is VINTAGE-KEYED —
                s{fips}_{year}.parquet means 2025 is a cache miss by
                construction. Restating the standing lesson: a cache clear is
                best-effort on this machine and must never be the only thing
                standing between a refresh and stale output.

                **Suppression rose 5-9 points in every state for 2025** — worth a
                human look, though it is not a defect and not a blocker. Area and
                sector coverage are identical year over year (KS 107 areas /
                5 sectors in both) and row counts are within 4, but the suppressed
                share moved KS 39.3->44.8, CO 23.6->31.2, MO 27.8->36.3,
                NE 37.3->41.5, OK 25.8->34.9. That uniform jump is what accounts
                for the 2025 archive being 21 MB smaller than 2024's. It is
                concentrated in small rural counties: Kansas STATEWIDE (area
                20000) is fully disclosed for 2025 with entirely plausible
                year-over-year moves — Healthcare 196,320 -> 200,436 (+2.1%),
                Manufacturing 174,495 -> 173,891 (-0.3%), Hospitality ~flat,
                IT ~flat, Skilled Trades +2-3%, and wages +3-5% across all five.
                The model absorbs the extra suppression without gaps: KS
                sector_projections has 0 null emp_proj across 5,250 rows and all
                105 counties retain a projection (method mix option_a 3,960 /
                option_b 1,290). Expect newest-vintage suppression to relax when
                BLS revises.

                NOT COMMITTED, per routine rules. The diff a human is reviewing
                spans two sessions: this QCEW adoption plus the uncommitted
                2026-09-02 work. Worth committing them separately.

## [2026-09-03] LAUS + LODES + IPEDS + KSDE | refreshed (BACKFILL for 2026-09-02)
Vintage before: LAUS  annual averages through 2023 (LAUS_YEARS  = range(2015, 2024))
                LODES through 2021                (LODES_YEARS = range(2015, 2022))
                IPEDS collection year 2023        (IPEDS_YEARS = range(2015, 2024))
                KSDE  collection year 2023        (KSDE_YEARS  = range(2010, 2024))
Vintage after:  LAUS  2015-2025  (laus_s20.parquet,  1,199 rows)
                LODES 2015-2023  (lodes_s20.parquet, 64,486 rows)
                IPEDS 2015-2024  (ipeds_s20.parquet, 16,502 rows)
                KSDE  2010-2024  (ksde.parquet,      6,300 rows)
                OES   unchanged on 2023 — still BLOCKED
Checked:        **Read this entry's provenance before trusting its detail.** The
                work was done on 2026-09-02; this entry was reconstructed on
                2026-09-03 from the diff of commit 9d29cdc, not written by the
                session that did it. The per-source publication evidence is
                therefore second-hand — it is recorded in the resolved rows of
                the calendar's "Items Requiring Verification" table, which that
                session did write and which carries the actual probe results
                (LAUS via LAUCN201730000000003 over 2022-2026; LODES via
                ks_od_main_JT00_{year}.csv.gz returning 200 for 2021/2022/2023
                and 404 for 2024; IPEDS via C2024_A.zip + HD2024.zip at 200 and
                C2025_A/HD2025 at 404; KSDE via ccd/enrollment counts for
                2022/2023/2024 with 2025 at HTTP 500). What IS first-hand here
                is the code and data diff, and every figure above was read back
                out of the committed outputs on 2026-09-03.
Outputs changed: 42 data files, committed as part of 9d29cdc:
                  laus_s{08,20,29,31,40}, lodes_s{...}, ipeds_s{...},
                  ipeds_by_sector_s{...}, participation_s{...},
                  commute_metrics_s{...}, commute_snapshot_s{...} (5 each),
                  ksde, jolts, jolts_vacancy_rates, county_summary_s20.csv,
                  projections_s20, projections_effective_s20, state_projection_s20
Validation:     pass — but re-established rather than observed. The original run's
                validation result was not recorded. `scripts/validate_outputs.py`
                passed for all five states during the 2026-09-03 QCEW refresh,
                which regenerated every one of these outputs from the same caches,
                and `scripts/audit_cache_freshness.py` reports all four sources
                VALIDATED with requested years matching output years.
Notes:          **WHY THIS ENTRY EXISTS: the log above it says this work was not
                done.** The preceding entry, "[2026-09-02] JOLTS follow-up |
                tooling", closes with "DELIBERATELY NOT DONE: the five flagged
                sources were not fixed", and gives sound reasons — each needed its
                vintage confirmed against its agency first, and each is a separate
                forecast diff worth reviewing on its own. That was accurate when
                written and was then superseded **later the same session**: four of
                the five were confirmed, fixed, and adopted, and no entry was added
                saying so. The result is that the log's own record contradicted the
                working tree for a day, and a reader would have concluded these
                four layers were still years stale. Found 2026-09-03 while
                splitting the uncommitted tree into per-session commits.

                The lesson is narrow and worth stating: **an entry that says
                "deliberately not done" ages badly, because the natural next step
                is to go do it.** When a session reverses one of its own decisions,
                the reversal needs its own entry — editing the earlier one would
                violate append-only, and leaving it alone makes the log actively
                misleading rather than merely incomplete.

                WHAT THE DIFF SHOWS WAS DONE (9d29cdc, 927 insertions across 9
                Python files):

                1. Four year lists advanced. LODES moved **two** vintages
                   (2021 -> 2023), not one, which matches the calendar's finding
                   that the 8.4 tech-doc hint was right and two vintages were
                   unadopted. LAUS also moved two (2023 -> 2025).

                2. New `cache_freshness.py` (129 lines) factoring out the guard CBP
                   grew 2026-08-27 and JOLTS 2026-09-02, exporting
                   `load_fresh_cache` / `save_if_complete`. All five fetchers had
                   the pattern
                       if cache_file.exists(): return pd.read_parquet(cache_file)
                   replaced with a call that compares the cache's held years
                   against the requested years and re-fetches when short. That
                   pattern is the half that made JOLTS's 31-month staleness silent,
                   and it was present in fetch_{laus,lodes,ipeds,ksde,oes} too.

                3. `save_if_complete` also refuses to cache a **partial** pull, so
                   a run that half-fails cannot poison the cache with a short
                   parquet that later reads as complete. Called out in comments in
                   fetch_laus.py and fetch_oes.py.

                4. KSDE got a deliberate exemption: its cache may hold a file an
                   operator placed by hand, so it passes `None if used_manual else
                   years` and skips the completeness check in that case rather than
                   judging a manual file against KSDE_YEARS.

                5. **OES was fixed structurally but NOT advanced, on purpose.** It
                   received the freshness guard and a BLOCKER note above
                   `OES_YEARS`, but the list stays at 2023 so the config does not
                   claim a vintage the data lacks. May 2024/2025 are published and
                   403 at this module's `oesm{yy}st.zip`; adopting 2024 needs the
                   URL moved to `oesm{yy}all.zip` plus an `AREA_TYPE == 2` filter
                   in `_parse_state_oes`, because the existing AREA-prefix mask
                   would otherwise admit CBSA codes like 20020 as Kansas. This
                   remains the one unresolved source.

                6. New `scripts/audit_cache_freshness.py` (433 lines) and +165 lines
                   to `scripts/validate_outputs.py`. The validator additions are
                   JOLTS-only (`JOLTS_MAX_STALE_DAYS = 120`, `_failures_for_jolts`,
                   sector coverage, rate bounds), plus the hook that runs national
                   layers once regardless of `--state`. Extending that recency
                   assertion to LAUS/LODES/IPEDS/KSDE is still the cheapest
                   available next check and is still not done.

                COMMITTED AND PUSHED 2026-09-03 as 9d29cdc (this work) and f3bb2d2
                (the QCEW adoption), d65d6c1..f3bb2d2 -> origin/master. This
                departs from the standing "routines never commit or push" rule at
                explicit human instruction, not routine behaviour; the forecast
                diff was reviewed first. Streamlit Cloud will rebuild from f3bb2d2.

## [2026-09-03] OES/OEWS | refreshed
Vintage before: state layer 2015-2023 (OES_YEARS capped, BLOCKER comment);
                sector layer 2021-2023, and inflated 3-4x by a granularity
                double-count (see below)
Vintage after:  state layer **2015-2025** in all five states (s20 6,825 rows,
                s08 7,437, s29 7,454, s31 6,645, s40 7,133);
                sector layer **2021-2025** (oes_by_sector.parquet, 18,900 rows:
                3,704 / 3,784 / 3,793 / 3,817 / 3,802 by year)
Checked:        Re-probed every URL pattern with the pipeline's own UA. Results
                identical to the 2026-09-02 sweep, so the 403s are stable and
                were worked around rather than fixed:
                  2021 all 200 (78,047,282 B)   2021 in4 200 (31,451,833 B)
                  2022 all 200 (78,529,122 B)   2022 in4 200 (31,356,007 B)
                  2023 all 200 (80,129,309 B)   2023 in4 200 (31,801,148 B)
                  2023 st  200 (7,445,440 B)
                  2024 all 200 (79,846,301 B)   2024 in4 403, st 403, nat 403
                  2025 all 403                  2025 in4 403, st 403, nat 403
                So 2025 has NO reachable URL under any probed pattern. It is
                served by data/oes_manual/all_data_M_2025.xlsx (80,657,033 B),
                which already existed in the vault's raw/ layer from a hand
                download dated 2026-05-28; copied into the project so the
                pipeline is self-contained. All three tiers were exercised live
                for BOTH layers in this run.
Outputs changed: exactly SIX files, all OES — oes_by_sector.parquet
                (270,169 -> 18,900 rows, the granularity fix removing nested
                rows) and oes_state_s{20,08,29,31,40}.parquet (each +2 years:
                5,461->6,825, 5,945->7,437, 5,953->7,454, 5,301->6,645,
                5,706->7,133). Verified by content diff against HEAD, all six
                genuinely CHANGED, nothing else in data/outputs differs.
                Notably the downstream ks_occ_by_sector_s20 and
                pc_occ_by_sector_* layers did NOT change, so nothing consuming
                oes_by_sector propagated the correction — worth knowing, since
                it means those layers do not read the inflated employment
                figures. --sources oes still invokes run_forecast.py --all and
                rewrote ~140 outputs, so this tight diff is a content result,
                not a git-status one.
Validation:     pass — inline for all five states during the run, and re-run
                standalone for KS afterwards. audit_cache_freshness now reports
                oes VALIDATED, requested 2015-2025, output 2015-2025 (it had
                correctly flagged "output SHORT of requested: 2024,2025" in
                between the code change and the refresh). Independent checks:
                0 duplicate (year, naics, occ_code) keys in oes_by_sector, and
                exactly the 9 expected sector NAICS codes
                (22, 23, 31-33, 51, 54, 62, 71, 72, 81).
Notes:          **SIXTH INSTANCE OF THE YEAR-LIST DEFECT — but the honest one.**
                OES_YEARS deliberately stopped at 2023 with a BLOCKER comment
                explaining why, so unlike ACS/CBP/BLS-proj/JOLTS/QCEW the config
                never claimed a vintage the data lacked. The fix was not a bump
                but making acquisition fall through tiers instead of trusting a
                single URL.

                **STATE LAYER — three-tier acquisition.**
                st ZIP -> all-areas ZIP -> hand-placed workbook. Observed in
                this run: 2015-2023 state-only, 2024 all-areas, 2025 manual.

                Four things the 2026-09-02 plan did not anticipate:

                1. *The AREA convention was documented wrong.* The old comment
                   claimed a 7-char "2000000" form and matched a 2-char PREFIX
                   of the zero-stripped value. AREA for a state row is actually
                   a bare 2-char FIPS in every tier, and all three tiers share
                   an IDENTICAL 32-column schema. Replaced with exact FIPS
                   equality. The AREA_TYPE==2 filter mattered exactly as
                   predicted: 2,922 MSA rows in the 2024 file have CBSA codes
                   starting "20" (Dothan AL 20020, Duluth MN-WI 20260, Dubuque
                   IA 20220...) and the old mask would have counted them as
                   Kansas.
                2. *_read_oes_excel_from_zip never matched anything.* It
                   compared candidates against the full member path, but every
                   archive nests its payload ("oesm24all/all_data_M_2024.xlsx",
                   "oesm23st/state_M2023_dl.xlsx"), so EVERY year silently fell
                   through to the largest-xlsx fallback. It picked correctly by
                   luck. Now matches on basename — which is what made the
                   sector fix below possible at all.
                3. *The manual workbook cannot live in data/oes_cache/.* That
                   directory is in ANNUAL_API_CACHES and clear_caches() removes
                   it with shutil.rmtree, so the first `--sources oes` refresh
                   would have deleted the only copy of 2025. It lives in
                   data/oes_manual/ (gitignored, 80 MB) and is registered in
                   refresh_dashboard.MANUAL_SOURCES with a 400-day window
                   rather than the flat 100-day default, which would false-alarm
                   on an annual source within months of a correct download.
                4. *run_forecast.py is a separate SUBPROCESS per state.* An
                   in-process memo therefore buys nothing across a five-state
                   refresh — the 80 MB workbook would be parsed 5x for 2024 and
                   5x for 2025. The parsed AREA_TYPE slices are now cached to
                   disk (vintage-keyed, ~1.6 MB each), so bulk_cache shares the
                   download and these share the parse.

                **SECTOR LAYER — the granularity double-count, fixed.** This was
                the substantive find and it was worse than recorded. The
                diagnosis "in4 mixes granularity in one file" was wrong:
                oesm{yy}in4.zip ships EIGHT workbooks already split by level
                (natsector, nat3d, nat4d, nat5d_6d, three *_owner_* variants,
                file_descriptions) and the old reader concatenated ALL of them.
                The nesting came from stitching together files BLS had
                deliberately separated. The natsector member is now named
                explicitly — and note that without fix #2 above, the
                largest-xlsx fallback would have picked nat4d: 4-digit rows with
                no sector totals at all.

                THREE nesting axes had to be collapsed, not one:
                  - *Industry* — I_GROUP=='sector'. Lands exactly one code set
                    per dashboard sector. Manufacturing arrives as the combined
                    "31-33", matching QCEW's convention, so the two layers agree.
                  - *Occupation* — O_GROUP=='detailed'. **51.9% of rows were
                    minor/broad/major group rows**, so the "top occupations"
                    tables were ranking aggregates against their own children:
                    Registered Nurses appeared twice, as broad 29-1140 and
                    detailed 29-1141, with identical employment. The old regex
                    (^\d{2}-\d{4}$ plus the 24 major codes in _GROUP_CODES)
                    removes only MAJOR groups. That filter is harmless in the
                    state file — KS 2024 gives 687 rows either way, because OEWS
                    state output publishes no minor/broad rows — and badly wrong
                    in the industry file. Same buggy filter, opposite
                    consequences, purely from file contents.
                  - *Ownership* — needs no filter, but is now ASSERTED. OWN_CODE
                    values are overlapping aggregates rather than a partition
                    (57 Private+Postal contains 5 Private; 123 Fed+State+Local
                    contains 235 State+Local), so summing them would be a third
                    double-count. It does not arise because BLS publishes
                    exactly one aggregate per sector (62->58, 71/72->57, the
                    rest->5), verified on 2023. _parse_industry_oes now raises
                    if any (naics, occ_code) key repeats, so if the all-areas
                    fallback ever differs a human decides rather than the sum
                    silently inflating. **The guard held on the 2024 and 2025
                    all-areas runs**, which is what proves the two tiers are
                    equivalent.

                Measured effect on 2023: electricians (47-2111) in Skilled
                Trades went from 2,245,100 to 569,740; inflation ranged 3.0-4.4x
                across sectors. Corrected Healthcare top 5 is now Home Health
                and Personal Care Aides 3,575,980 / RNs 2,675,320 / Nursing
                Assistants 1,231,380 / Medical Assistants 715,860 / Medical
                Secretaries 675,060 — real occupations at levels that track
                BLS's published national figures. Before, the top entry was the
                aggregate group "Healthcare Diagnosing or Treating
                Practitioners" at 20,631,030. Coverage cost is negligible: 0-7
                occupations dropped per sector out of ~1,000, being ones that
                exist in a sub-industry but are suppressed at sector level.

                Row counts are smooth across BOTH source switches — 3,704 /
                3,784 / 3,793 (in4 natsector) / 3,817 (all-areas) / 3,802
                (manual) — which is the continuity check that the tiers are
                interchangeable.

                **Retired:** _read_oes_industry_excel_from_zip (the
                concatenate-everything reader, now dead) and the ~900 MB of in4
                downloads that a full sector refresh used to need; in4 is still
                the preferred tier for 2021-2023 because it is smaller (~31 MB
                vs ~79 MB), but one 80 MB all-areas file now serves both layers
                for 2024-2025 and the opportunistic cross-slice cache means it
                is read once, not twice.

                **A WEIGHTED-vs-UNWEIGHTED TRAP worth knowing.** The KS "median
                of the 687 occupation medians" jumped +9.7% from 2024 to 2025,
                which looks alarming and is not the published statistic. The
                official all-occupations median (the 00-0000 row this parser
                filters out) moved 46,850 -> 48,010, **+2.5%**, with employment
                1,431,180 -> 1,437,520 (+0.4%). The unweighted median is a
                composition artifact. Do not quote it as wage growth.

                STILL OPEN, deliberately: extending validate_outputs.py's
                recency assertion beyond JOLTS. Nothing in the validator would
                have caught either OES defect — the layer sat 2 vintages behind
                with a 4x double-count and validation passed every run. That
                remains the cheapest available guard against instance seven.

## [2026-09-03] all layers | tooling — annual vintage-recency assertions
Vintage before: n/a — no data changed
Vintage after:  unchanged
Checked:        n/a. This closes the "STILL OPEN" item carried in the
                2026-09-02 JOLTS follow-up entry and repeated in today's QCEW
                and OES entries: extending the recency assertion beyond JOLTS.
Outputs changed: none. One file: scripts/validate_outputs.py (+ the calendar).
Validation:     `validate_outputs.py --state 20` and the full-bloc run both
                pass against current outputs.
Notes:          **WHY: six instances, and the validator would have caught none
                of them.** ACS, CBP, BLS projections, JOLTS, QCEW and OES all
                failed the same way — fetch succeeded, pipeline succeeded,
                validation passed, dashboard served years-old numbers under a
                current timestamp. JOLTS got a recency assertion on 2026-09-02
                and it is the only reason that layer is now honest. Nine more
                layers now have the equivalent: QCEW (via the sector model's
                base_year), LAUS, OES state, OES sector, IPEDS, CBP, LODES,
                KSDE, ACS.

                **DESIGN: years, not days, and two-tier.** JOLTS is monthly so
                it can be checked in days. Everything else is annual, which
                means the best achievable detection latency is about one release
                cycle — you cannot distinguish "not published yet" from "frozen"
                faster than the publication cadence. Each entry in
                ANNUAL_VINTAGE_CHECKS carries a `normal_lag` (years behind the
                current calendar year once that year's release has landed) and a
                `released_month` (when we expect it, with a couple of months of
                grace already built in). Before that month the allowance is
                normal_lag + 1; after it, normal_lag.

                That two-tier shape is the whole trick. A flat threshold cannot
                work: tight enough to catch QCEW frozen one vintage back also
                fails every January when last year's data legitimately is not
                out yet. Making the allowance tighten once the release month
                passes gives both properties.

                **CALIBRATED AGAINST THIS REPO'S OWN HISTORY, not guessed.**
                Every threshold is set so the vintage actually in data/outputs
                today passes AND the frozen vintage each source was really found
                at would have failed:

                  source  frozen  lag  allowed  caught   now   lag  passes
                  qcew    2024     2      1      yes    2025    1    yes
                  laus    2023     3      2      yes    2025    1    yes
                  oes     2023     3      1      yes    2025    1    yes
                  ipeds   2023     3      2      yes    2024    2    yes
                  cbp     2022     4      3      yes    2023    3    yes
                  lodes   2021     5      4      yes    2023    3    yes
                  ksde    2023     3      2      yes    2024    2    yes
                  acs     2023     3      2      yes    2024    2    yes

                Verified end-to-end rather than only on paper: rolling
                oes_state_s20 back to 2023 and lodes_s20 back to 2021 in a
                scratch copy of data/outputs/ makes the validator fail on
                exactly those two layers and nothing else.

                **A DELIBERATE SECOND EFFECT: it is also an "overdue for a
                refresh" alarm.** Because the allowance tightens when a release
                month passes, today's outputs begin failing through 2027 as each
                agency's next vintage comes due — ACS and KSDE in June, OES in
                August, CBP/IPEDS/QCEW in September. Confirmed by running the
                check against every month of 2026 and 2027: zero failures for
                the rest of 2026, then that staggered escalation. This is
                intended. A layer nobody refreshed for a year should not
                validate silently — that is the exact condition all six
                instances shared.

                **HOW TO READ A FAILURE — two possibilities, and the message
                says both.** Either the layer is frozen (hardcoded year list, or
                a cache served without a freshness check — run
                audit_cache_freshness.py next), OR the agency's release slipped
                past the grace window. The second is genuinely possible, and the
                correct response is to confirm against the agency and widen the
                threshold WITH the evidence recorded in the calendar — not to
                delete the check. Written into the failure string so nobody has
                to remember it.

                **KNOWN TIGHT SPOT: IPEDS.** normal_lag 2 from September is
                exactly what separates the current 2024 from the frozen 2023 it
                was found at, so there is no slack there. IPEDS provisional
                timing is also the least well established of the nine (the
                calendar still lists its exact release date as unverified). If a
                future provisional slips past September this will fire; confirm
                against nces.ed.gov before widening. Flagged rather than
                silently loosened, because loosening it to 3 would have made it
                miss the real historical case.

                LODES got the opposite treatment — held flat at 4 year-round
                with no month tier, because its publisher is the most irregular
                here (8.3 shipped 2024-11-19; the 2023 data appeared with no
                announcement anyone caught). Better an honest loose threshold
                than a precise-looking month that is fiction.

                Absence is never a failure, matching the JOLTS rule: not every
                layer is written for every state, and some are written only
                under a flag.

                NOT COVERED, deliberately: the manual sources (SSA, KDOL labour
                force, KDOL/BLS projections, Projections Central). Their
                staleness is already reported by refresh_dashboard's
                MANUAL_SOURCES file-age check, which measures the right thing
                for a hand-placed file, and duplicating it here would produce
                two alarms for one condition.

## [2026-09-03] all sources | refreshed — full live re-fetch, zero drift
Vintage before: qcew 2025 · laus 2025 · oes state 2025 · oes sector 2025 ·
                ipeds 2024 · cbp 2023 · lodes 2023 · ksde 2024 · acs 2024 ·
                bls_proj 2025 · pc 2024 · ssa 2024 · jolts 2026-07
Vintage after:  identical — every layer confirmed current by LIVE re-fetch
                rather than by reading its own cache
Checked:        `python refresh_dashboard.py --states bloc` (no --sources), the
                full monthly refresh. Cleared and re-fetched all eight
                API-backed caches — laus, jolts, qcew, ipeds, lodes, oes, cbp,
                pc — across all five deployed states. acs_cache and ksde_cache
                are excluded by the driver's own design: both read hardcoded
                year lists, so clearing them re-downloads identical vintages.
                Confirmed via --dry-run before running.
Outputs changed: **NONE. `git status` is completely clean.** Every one of ~140
                outputs was rewritten (mtimes 13:12-13:53) and every one came
                out byte-identical to HEAD. Content-diffed as well: 0 genuine
                changes, 0 content-identical-but-byte-different rewrites.
Validation:     pass, 5/5 states.
Notes:          **THIS RUN IS THE STRONGEST EVIDENCE THE TREE IS HONEST that
                this project has produced.** Everything committed today was
                validated against caches that the same session had just written.
                This run threw all of those away and re-pulled from the
                agencies, and reproduced the committed outputs exactly. Three
                things follow:

                1. Every vintage is genuinely current, established by live
                   re-fetch rather than by a fetcher reading its own cache —
                   which is the precise failure mode that hid six instances of
                   silent staleness.
                2. The pipeline is byte-reproducible for unchanged inputs. That
                   is a stronger property than the 2026-08-27 CBP entry assumed
                   ("parquet is not byte-reproducible"); on this toolchain,
                   identical inputs do produce identical bytes. Worth knowing,
                   because it means a non-empty `git status` after a refresh is
                   ALWAYS real drift and never noise.
                   **[CORRECTED 2026-09-29 — do not act on the sentence above.**
                   Byte-reproducibility holds only while the library versions
                   hold still. Parquet embeds `pandas_version` and the pyarrow
                   `creator` in its footer, so any bump rewrites every output
                   with identical data and different bytes. The 2026-08-27 entry
                   was right and this one over-generalised from a run that
                   happened to sit on unchanged versions. Diff by CONTENT, as
                   the calendar has always said. See the 2026-09-29 entry.**
                3. The annual recency assertions added earlier today passed
                   5/5 against a completely rebuilt tree — their first test
                   against data they did not help produce.

                **ALL EIGHT CACHE CLEARS FAILED, and the refresh was still
                genuine.** Every one reported
                  [WARN] {name}_cache — could not clear: [WinError 5] Access is
                  denied
                This is the OneDrive lock documented for JOLTS on 2026-09-02 and
                for QCEW earlier today — but this run shows it hitting **100% of
                caches, not intermittently.** The refresh worked anyway because
                `shutil.rmtree` deletes a directory's CONTENTS before failing to
                remove the directory itself, so the caches were emptied and
                every fetcher missed. Proof it was a real re-fetch, not a
                cache-serve: the log shows "Downloading 2015 QCEW ZIP (~140 MB)"
                through 2025 and "Cached {year}: ... saved" for all eleven years
                — lines that only appear on a cache miss.

                **Do not read that as "the warning is harmless."** It means the
                clear is succeeding by accident, one filesystem call short of
                failing. If the lock ever lands on the file deletions rather
                than the directory removal, every `--sources X` run silently
                degrades to serve-from-cache with no error — and the ONLY thing
                standing between that and stale published output is the
                per-fetcher freshness guard in cache_freshness.py plus the
                vintage-keyed cache filenames. That is exactly what saved the
                JOLTS refresh on 2026-09-02. The message wording is also
                misleading: "could not clear" reads as "nothing happened", when
                in fact the contents did go.

                Worth fixing properly at some point: have clear_caches() delete
                contents explicitly and treat a surviving-but-empty directory as
                success, so the common case stops emitting a warning that a
                reader has to know folklore to interpret. Not done here —
                it is unrelated to a data refresh and wants its own diff.

                One unrelated pre-existing warning, unchanged: run_forecast.py
                line 314 emits the KDOL UI notice. That path is the abandoned UI
                claims source (fetch_kdol_ui.py returns empty by design; the
                labour-force export replaced it), and it warns on every run.

## [2026-09-03] all sources | tooling — cache clear reports emptiness, not directory removal
Vintage before: n/a — no data changed
Vintage after:  unchanged
Checked:        n/a. Follows directly from the full-refresh entry above, which
                recorded all eight caches reporting "could not clear" while the
                refresh was demonstrably genuine.
Outputs changed: none. refresh_dashboard.py + the calendar.
Validation:     pass 5/5 — verified end-to-end by running
                `--sources pc --states bloc` through the real driver after the
                change. pc_cache emptied, re-fetched live (5 files restored),
                all five states regenerated and validated, and the data outputs
                came back byte-identical again.
Notes:          **THE BUG WAS IN THE REPORTING, NOT THE CLEARING.**
                `clear_caches()` called `shutil.rmtree(cache)`. On this machine
                that deletes the directory's CONTENTS and then raises WinError 5
                removing the now-empty directory, because OneDrive holds a
                handle on the directory itself. The old code caught that OSError
                and printed "could not clear", which reads as "nothing
                happened" — when in fact the cache had been emptied and the
                refresh that followed was completely genuine.

                Evidence it was misreporting rather than failing: on the
                2026-09-03 full refresh all EIGHT caches printed the warning and
                QCEW still re-downloaded all eleven annual archives. The
                "Downloading 2015 QCEW ZIP (~140 MB)" / "Cached {year}" lines
                only appear on a cache miss.

                **THE FIX: success now means the cache is EMPTY, not that the
                directory is gone.** That is the property the fetch layer
                actually depends on — a surviving *empty* directory forces a
                cache miss exactly as a missing one does, while a surviving
                *file* does not. New `_empty_cache_dir()` deletes entries
                individually and collects per-entry errors; `clear_caches()`
                then checks for survivors, removes the directory
                opportunistically, and stays silent when only that last step is
                blocked.

                **WHY IT WAS WORTH FIXING EVEN THOUGH IT WAS CRYING WOLF.** The
                old message was one filesystem call away from being wrong in the
                dangerous direction. Had the OneDrive lock landed on the file
                deletions instead of the directory removal, the IDENTICAL
                warning would have appeared over a cache that was still fully
                populated, and every fetcher would have served it. The two cases
                were indistinguishable from the output. They no longer are:

                  benign (what actually happens here):
                    [clear] pc_cache (5 entries removed)
                  dangerous (previously looked the same):
                    [WARN] pc_cache — 1 entry SURVIVED the clear
                           (LOCKED.parquet). The fetch layer will serve them, so
                           this refresh may publish a stale vintage for this
                           source...
                           delete errors: LOCKED.parquet (The process cannot
                           access the file because it is being used by another
                           process)

                Both paths were tested against the real lock — the survivor case
                by holding a file handle open during a clear, which also
                confirmed that the three deletable files in the same directory
                were still removed. Partial failure is now visible WITH the
                filenames, where before it was invisible.

                A secondary benefit: the eight spurious warnings are gone from
                every future refresh log, so a warning in that section now means
                something. Eight lines of routine noise is exactly how a real
                one gets skimmed past.

                **What has NOT changed, and should not be forgotten:** a cache
                clear still cannot be the only thing standing between a refresh
                and stale output. A fetcher without a freshness guard will serve
                whatever survives, and clear_caches can only report the
                survivors — not prevent them. cache_freshness.py and
                vintage-keyed cache filenames remain the actual protection. The
                correction here is that the JOLTS entry of 2026-09-02 credited
                the guard with rescuing a run from a *failed* clear; the clear
                had not failed. The guard was still the right fix for the right
                reason.

                Also corrected the calendar's JOLTS section, which stated the
                clear failed and that `--sources X` "silently degrades to serve
                from cache" whenever the directory is locked. The degradation
                risk is real but was mis-attributed to a condition that does not
                actually produce it here.

## [2026-09-04] LAUS (county) | no-op
Vintage before: annual averages (M13) 2015-2025; newest year 2025
Vintage after:  unchanged
Checked:        BLS API v2 probe of LAUCN201730000000003 (Sedgwick County
                unemployment rate) with `annualaverage: true`, 2024-2026:
                M13 present for 2024 (3.9) and 2025 (4.1), ABSENT for 2026,
                which returned 7 monthly observations (M01-M07) and no annual
                average. Corroborated by WebSearch: the Metropolitan Area
                Employment and Unemployment release of 2026-07-29 (USDL-26-1269)
                carries June 2026, and the current release carries July 2026 --
                so the MONTHLY county/metro series has advanced as the calendar
                predicted, but this layer consumes M13 only.
Outputs changed: none (`git status --short` empty; cache NOT cleared, per the
                no-op rule)
Validation:     not run -- no refresh performed. Spot-check of the held values
                against the live API found zero drift: Sedgwick 2024 = 3.9 /
                2025 = 4.1 in `laus_s20.parquet` match the API exactly, so the
                2025 annual averages have not been revised since adoption on
                2026-09-02.
Notes:          Nothing was due, and nothing can be until roughly Feb-Mar 2027.
                The 2026 annual average cannot exist until all twelve 2026
                months publish, so the next nine fires of this routine are
                expected no-ops. This is the lag the calendar already documents
                ("the layer uses annual averages (period M13), so the usable
                vintage lags a full year behind the monthly release") -- worth
                restating because the monthly release DID advance this week,
                which is exactly the signal that could be mistaken for a due
                refresh.

                **Unrelated pre-existing defect found while spot-checking, NOT
                caused by this run and NOT fixed here.** `laus_s20.parquet`
                holds 109 rows per year against 105 distinct Kansas counties.
                Four counties are split across two rows in EVERY year 2015-2025:
                039, 097, 175 and 177. One row carries `labor_force` with null
                `unemployed`/`unemployment_rate`; the sibling row carries
                `unemployed`/`unemployment_rate` with null `labor_force`. For
                2025: 039 (1,434 LF | 46 unemp, 3.2%), 097 (1,211 | 40, 3.3%),
                175 (11,095 | 354, 3.2%), 177 (93,752 | 3,603, 3.8%). County 177
                is Shawnee -- Topeka -- so this is not a rounding-error county.
                The shape (complementary nulls, stable count of exactly 4 across
                eleven years) points at a pivot or merge key that fails to unify
                the labor-force and unemployment series for these four, rather
                than at anything vintage-related. Validation passes today
                because no assertion covers per-county row uniqueness. Left for
                a human: this routine's remit is the vintage check, and the
                fix belongs with whoever owns the LAUS pivot.

## [2026-09-04] LAUS (county) | refreshed
Vintage before: annual averages 2015-2025 (unchanged by this run)
Vintage after:  annual averages 2015-2025 -- VINTAGE UNCHANGED. This run fixed
                the county-year GRAIN, not the vintage. Row counts fell to
                exactly counties x 11 years in every state: KS 1199->1155,
                CO 737->704, MO 1320->1265, NE 1067->1023, OK 880->847.
Checked:        not a publication check -- this run was triggered by the defect
                recorded in the no-op entry immediately above, at Chris's
                request to fix it rather than defer it.
Outputs changed: 5 files, all of them LAUS: data/outputs/laus_s{08,20,29,31,40}
                .parquet. Content-diffed every changed file against HEAD:
                5 genuine drift, 0 byte-differing-but-identical, 0 other layers
                touched. Each delta equals dupes x 11 years exactly (-44, -33,
                -55, -44, -33).
Validation:     pass. `scripts/validate_outputs.py` exit 0 across all five
                states, including the new grain assertion described below.
Notes:          ROOT CAUSE -- `_parse_series` in fetch_laus.py was called once
                per BLS request batch and the per-batch row dicts concatenated
                via `all_rows.extend(...)`. A county contributes FOUR series
                (labor_force, employed, unemployed, unemployment_rate) while the
                batch size is 50, which is not a multiple of four, so every
                batch boundary that is not a multiple of 4 splits one county's
                measures across two batches -- yielding two half-populated rows.

                This is arithmetic, not inference. Predicted split counts from
                batch geometry match the observed duplicates in all five states
                exactly: KS 105 counties/420 series -> 4; CO 64/256 -> 3;
                MO 115/460 -> 5; NE 93/372 -> 4; OK 77/308 -> 3. Every splitting
                boundary is congruent to 2 mod 4, which is why the break ALWAYS
                fell after the second measure and the sibling rows always held
                labor_force+employed vs unemployed+unemployment_rate.

                CORRECTION TO THE ENTRY ABOVE, which overstated the impact.
                The forecast was NOT corrupted and no published forecast number
                moved. `participation_model.py` (~line 137) joins LAUS via
                `groupby(...).agg("mean")`, and pandas' mean SKIPS nulls, so
                mean([93752, NaN]) == 93752 -- the split rows collapsed
                correctly by luck of the aggregation choice. The dashboard also
                never reads laus_s*.parquet directly. Confirmed empirically:
                zero non-LAUS outputs changed in this run, county_summary and
                the participation table included. The real defect was therefore
                (a) a wrong-grain published artifact that any future consumer
                summing or joining on county-year would have gotten wrong, and
                (b) inflated row counts in run_forecast.py's console output.
                Worth stating plainly because "Shawnee County is broken" was the
                wrong reading of it.

                FIXES, all three permanent:
                1. fetch_laus.py -- `_parse_series` now takes and mutates a
                   shared accumulator across every batch. No year bump or
                   per-cycle maintenance needed.
                2. fetch_laus.py -- raises RuntimeError on any duplicate
                   (county_fips, year) after parse, BEFORE save_if_complete, so
                   a regression can never be cached or published.
                3. scripts/validate_outputs.py -- new `_failures_for_laus_grain`
                   asserts one row per county-year in every laus_s*.parquet.
                   Verified it FAILS on the pre-fix outputs, naming exactly the
                   right counties in all five states, and passes after.
                   Absence-is-not-failure, matching the other layers.

                A new internal-consistency identity is now checkable and holds:
                labor_force == employed + unemployed on all 1,155 Kansas rows,
                max absolute residual 0. That identity was IMPOSSIBLE to test
                before, because the split rows carried complementary nulls --
                which is the clearest evidence the merge is correct rather than
                merely deduplicated. Values were preserved, not recomputed:
                039/097/175/177 for 2025 hold identical LF, employed, unemployed
                and rate to the pre-fix pair of rows.

                THIS IS A DIFFERENT DEFECT CLASS from the six vintage freezes
                the calendar catalogues. Those were "current pipeline, stale
                input". This was "current input, wrong shape" -- and none of the
                three existing checks could see it: audit_cache_freshness.py
                asks about vintage, ANNUAL_VINTAGE_CHECKS asks about recency,
                and both were satisfied. The general lesson is that vintage
                checks do not imply grain checks, and every layer keyed by an
                entity-period pair should assert that pair is unique.

                Regression tests added to tests/test_calculations.py: one
                reproducing the batch straddle, two covering the validator in
                both directions. NOTE: pytest is NOT installed on this machine,
                so they were executed via a direct harness (all pass) rather
                than by installing a package unasked. Running the full file that
                way surfaced ONE PRE-EXISTING failure unrelated to this work --
                `test_acs_labor_force_status_uses_civilian_18_64_denominator`;
                fetch_acs.py is untouched by this change (git diff confirms).
                Left alone, but it needs somebody's attention and no scheduled
                routine runs the test suite.

                Uncommitted for review, per the never-commit rule.

## [2026-09-04] ACS | tooling — the failing B23001 test was wrong, not the code
Vintage before: n/a — no data changed
Vintage after:  unchanged
Checked:        Closes the open item from the LAUS entry above, which recorded
                `test_acs_labor_force_status_uses_civilian_18_64_denominator`
                failing and left it alone.

                Resolved against a PRIMARY source rather than by reading the
                code and guessing which side was right:
                `api.census.gov/data/2023/acs/acs5/groups/B23001.json`.
Outputs changed: none. One file: tests/test_calculations.py.
Validation:     full test module now 14/14. Was 13/14.
Notes:          **THE CODE WAS CORRECT ALL ALONG. The fixture was wrong.**

                B23001 publishes each age block in a fixed order: total,
                in-labor-force, in-Armed-Forces, civilian, civilian-employed,
                civilian-unemployed, not-in-labor-force. Confirmed labels:

                  _005E / _091E  "In labor force: In Armed Forces"
                  _006E / _092E  "In labor force: Civilian:"
                  _008E / _094E  "In labor force: Civilian: Unemployed"
                  _012E / _098E  "In labor force: In Armed Forces"  (20-21)
                  _013E / _099E  "In labor force: Civilian:"        (20-21)

                `fetch_acs.B23001_18_64_WEIGHTS` maps all ten of those exactly
                right. The test supplied the ARMED FORCES variables where it
                meant civilian labour force, and civilian-UNEMPLOYED where it
                meant armed forces — so it never supplied a civilian-LF column
                at all, and asserted 195 against a sum of nothing. Its
                armed-forces assertion (5) would have failed too, since the code
                read its 40/50/80/70 as Armed Forces and totalled 195 there.

                Fixed by correcting the fixture to the real variables, keeping
                every intended number so all four assertions are unchanged:
                total 300, civilian LF 195, armed forces 5, LFPR 195/295.

                **WHY IT SURVIVED, which is the more useful finding.**
                `_weighted_sum` does
                  present = [v for v in groups[field] if v in df.columns]
                and skips whatever is absent, so a frame missing a variable
                silently contributes ZERO for that field instead of raising.
                The caller only guards the all-absent case
                (`if not any(v in df.columns for v in B23001_VARS): return df`,
                which exists to no-op on legacy cached files). A frame with
                SOME B23001 columns therefore under-counts without complaint —
                which is exactly what turned a mis-written fixture into a
                plausible-looking wrong number rather than a KeyError.

                Not reachable from production today: `fetch_year` requests the
                whole of `B23001_VARS` in one call, so either all arrive or the
                request fails. But it is the same silent-wrongness shape this
                repo has now been bitten by seven times, and the trigger would
                be a Census schema change dropping or renaming one variable —
                LFPR would quietly shift and nothing would fail.
                **Recommended, not done here:** have
                `_add_labor_force_status` raise when *some but not all* of
                `B23001_VARS` are present, keeping the all-absent no-op for
                legacy caches. Deliberately left out of this commit because it
                changes production behaviour and does not belong in a test fix.

                **Also worth knowing: no scheduled routine runs the test
                suite,** and `pytest` is not installed on this machine (the
                suite was run through a direct harness that imports the module
                and calls each `test_*`, using `tempfile` for `tmp_path`
                fixtures). So a broken test can sit indefinitely — this one did,
                and it was only noticed because an unrelated LAUS change touched
                the same file. Wiring the suite into `refresh_dashboard.py`, or
                into a routine, would be the durable fix.

## [2026-09-15] SSA disability | no-op
Vintage before: oasdi_sc25.xlsx (2025 edition, placed 2026-09-01), parsed into
                ssa_disability_s{08,20,29,31,40}.parquet on 2026-09-04 08:30–08:34
Vintage after:  unchanged
Checked:        Newest held edition = oasdi_sc25 (data/ssa_cache also holds sc24).
                SSA index page 403s to WebFetch as documented; WebSearch
                (allowed_domains=ssa.gov) returns the live index page titled
                "OASDI Beneficiaries by State and County, 2025", with archived
                editions at /oasdi_sc/2024/ and /oasdi_sc/2023/ and no /2026/ —
                so the 2025 edition is the newest published and we hold it.
                Parse status: every participation_s* and ssa_disability_s* for
                the five bloc states is dated 2026-09-04, after the workbook's
                2026-09-01 mtime, so sc25 is already in outputs. Nothing to run.
Outputs changed: none (`git status --short` empty before and after)
Validation:     pass — `python scripts/validate_outputs.py` → "Output validation
                passed.", exit 0 (run read-only; no pipeline invoked this fire)
Notes:          **Found while confirming the parse — the SSA `year` stamp is
                one year too early, and three places agree on the wrong rule.**
                Read from the workbooks themselves, not inferred: the Table 4 -
                Kansas header in oasdi_sc25.xlsx reads "…December 2025", and in
                oasdi_sc24.xlsx "…December 2024". So edition YY holds December
                YY data — the routine task file has this right ("each edition
                reports data as of December of its reference year"). But
                scripts/parse_manual_ssa.py:111 stamps `year = pub_year - 1`
                (its header comment at :34–35 asserts "oasdi_sc25 … reporting
                data as of December 2024"), and the parquets therefore carry
                year=2024 for December 2025 counts. The release calendar row #9
                and the 2026-09-01 log entry above repeat the same
                "2025 edition = data year 2024" assumption.

                **Forecast impact today: none.** Both consumers
                (fetch_ssa_disability.compute_disability_rate :312–316 and
                participation_model.py :100–111) map the SSA year to the
                *nearest* ACS midpoint year; acs_combined_s20 holds midpoints
                {2013, 2017, 2019, 2022}, and nearest(2024) == nearest(2025)
                == 2022, so the counts divide by the same denominator either
                way and every published number is identical. The dashboard
                never renders the SSA year (no year/ssa pairing in app.py).
                The defect is a provenance label, not a wrong number — but it
                becomes a wrong number the day an ACS midpoint of 2024 lands
                (2022–2026 5-year), when 2025-labelled counts would correctly
                pick it and 2024-labelled ones would sit at a tie.

                **Not fixed here** — a routine does not change production
                parsing. Recommended, in order: (1) change :111 to
                `year = pub_year` and correct the :34–39 comment, or better,
                read the "December YYYY" from the Table 4 header so the label
                comes from the source rather than the filename; (2) re-run
                `python refresh_dashboard.py --sources none --states bloc` so
                the five ssa_disability_s*.parquet carry year=2025 (expect
                byte changes there and downstream in participation_s* /
                projections_effective_s*, with identical values); (3) correct
                calendar row #9 and its §4 line — the §4 item is then largely
                answered: the 2025 edition's publication month was August 2026
                per the search result's own summary, which is consistent with
                the task-file cadence, though the page date itself was not read
                directly [VERIFY against the index page in a browser].
                Also worth noting: oasdi_sc24 (December 2024) is still in the
                cache and would give the layer a second data year if the parser
                ever kept history rather than newest-only.

## [2026-09-15] KDOL KS projections | blocked
Vintage before: projections 2024–2034 statewide (industry + occupational,
                workbooks placed 2026-08-03), regional 2022–2032; demand flags
                from the combined 2025 book. All three workbooks present,
                `--sources none --dry-run` reports "ok 43d" for each.
Vintage after:  unchanged — nothing downloaded, nothing parsed, no pipeline run.
Checked:        **The documented URL is dead.** `www.dol.ks.gov/lmis/employment-projections`
                (the URL in `MANUAL_SOURCES` for all three entries) returns
                KDOL's "Page Not Found". WebFetch also 403s on `dol.ks.gov`, so
                the browser pane was used. Content has moved into KLIC, split
                across two pages: Employment Outlook (`?enc=bZzHuxoek0NJ0T158TW3mQ%3D%3D`)
                and Occupational Employment Demand (`?docid=403`). Both were read
                directly. Each publication carries its own release date on-page,
                and the statewide download filenames match ours byte-for-byte
                (`2024-2034 KS Occupational Projections.xlsx`,
                `2024-2034 KS Industry Projections.xlsx`).
Outputs changed: none (`git status --short` shows only this log and
                data-source-release-calendar.md, both documentation)
Validation:     pass — `python scripts/validate_outputs.py --state 20` →
                "Output validation passed.", exit 0 (read-only; no pipeline run)
Notes:          **Two of three workbooks are current. The third has a newer
                edition we cannot safely take yet — hence blocked, not no-op.**

                *Projections: current, and already parsed.* KLIC's newest
                statewide cycle is 2024–2034, released **2026-07-07** — exactly
                what we hold. `ks_proj_industry`, `ks_occ_proj_state_s20`,
                `ks_occ_by_sector_s20` and `ks_occ_in_demand_top_s20` are all
                dated 2026-09-04 08:30, after the workbooks' 2026-08-03 mtime,
                so step 2b does not apply. `ks_occ_proj_region_s20` is dated
                2026-08-02 and sits at 2022–2032 — **older by design, not drift**:
                the published statewide book has no region dimension, and the
                parser deliberately declines to clobber the regional file with an
                empty one. 2022–2032 *is* KDOL's current regional cycle
                (released 2025-07-07); the next one is due ~2027-07-07.

                *Demand book: one edition behind, and blocked on a code change.*
                KDOL released **2026 Occupational Employment Demand (Kansas)** on
                **2026-08-20**. We hold the 2025 edition. It cannot simply be
                dropped in, because the publication **changed shape**: what was
                one combined workbook — ours, `2025 … (Kansas and Regions).xlsx`,
                sheets `Kansas` + seven LWDA regions — is now two files,
                `2026 … (Kansas).xlsx` and `2025 … (Kansas Regions).xlsx`.
                `load_demand_flags()` takes a single path and unions High Demand
                across the non-`Kansas` sheets *of that same file* to build
                `regional_in_demand`; the driver picks it with a **lexical**
                `newest_glob`. So `2026…` would outsort `2025…` and the flags
                would be rebuilt from a book with no region sheets.

                **Measured against the current outputs, the cost of a naive
                drop-in:** `regional_in_demand` **384 → 0**, silently. `in_demand`
                (250) and `demand_rank` (798 ranked of 821 state rows) would
                survive — they come from the `Kansas` sheet. Nothing errors and
                `validate_outputs.py` still passes; it has no assertion on this
                layer. That is the same failure signature as the §2 stale-year
                family, from a different cause: not a frozen year list, but a
                publication that changed shape under a reader assuming the old
                one. **So the partial download really is worse than none here,
                exactly as the routine warns — do not fetch the 2026 book until
                the parser can take two demand files.**

                **Cadence is now confirmed and the calendar is updated.** KLIC
                states it outright: long-term projections every two years,
                statewide in even-numbered years, regional in odd. Observed
                dates: statewide 2026-07-07, regional 2025-07-07, statewide
                demand 2026-08-20, regional demand 2025-10-10. The demand book
                is **not** on the projections cycle — it is annual, same parity.

                **The cron watches the wrong months.** `0 8 15 9,10,11 *` fires
                Sep/Oct/Nov 15 against releases on Jul 7, Aug 20 and Oct 10, so
                it catches none of them — which is why the 2026 demand book sat
                unnoticed for 26 days. Suggested `0 8 10,22 7,8,10 *`. Not
                changed here: a routine does not rewrite its own schedule.

                **For a human, in order:** (1) teach `load_demand_flags` /
                the driver to take a statewide *and* a regional demand workbook;
                (2) then download `2026 Occupational Employment Demand (Kansas).xlsx`
                and `2025 Occupational Employment Demand (Kansas Regions).xlsx`
                into `data/kdol_proj/` and re-run
                `python refresh_dashboard.py --sources none --states 20`;
                (3) repoint the three `MANUAL_SOURCES` URLs at the two KLIC
                pages — the old one 404s and now misdirects anyone following the
                "download from" hint; (4) update the routine's cron. Consider
                also asserting a non-zero `regional_in_demand` in
                `validate_outputs.py`, since that is the signal that would have
                gone quietly to zero.

## [2026-09-15] SSA disability | refreshed — year label corrected 2024 -> 2025, values unchanged
Vintage before: oasdi_sc25.xlsx parsed with year=2024 in ssa_disability_s{08,20,29,31,40}
Vintage after:  same workbook, year=**2025** — the label now matches the data
Checked:        Not a publication check. This closes item (1) of the SSA no-op
                entry above, at Chris's request. The rule was verified against
                the workbooks themselves before any code moved: the Table 4
                title row in oasdi_sc25.xlsx reads "... December 2025" and in
                oasdi_sc24.xlsx "... December 2024" (both opened directly with
                openpyxl). Edition YY holds December YY data.
Outputs changed: exactly 5 files, all ssa_disability_s*.parquet. Content-diffed
                against HEAD: the ONLY column that moved is `year`
                (2024 -> 2025 on every row: 64 / 105 / 115 / 93 / 77 rows).
                ssdi_18_64 and every other column are identical. Nothing
                downstream changed — participation_s*, projections_effective_s*
                and every other output came back byte-identical, as the no-op
                entry predicted (nearest ACS midpoint is 2022 for both labels).
Validation:     pass, 5/5 states, inline during the run and standalone
                afterwards. 29/29 unit tests, run by the driver itself (see the
                test-suite entry below).
Notes:          scripts/parse_manual_ssa.py now reads the data year FROM THE
                SHEET TITLE (`data_year_from_title`, matching "December YYYY"
                with SSA's non-breaking space allowed for) and cross-checks it
                against the edition year in the filename. A disagreement raises
                rather than writing a mislabelled parquet — the same shape as
                fetch_bls_proj's cycle-mismatch guard. Only if no title year is
                found does it fall back to the filename, and it says so. The
                docstring, the comment block, the --pub-year help and the
                progress print all carried the wrong "pub_year - 1" rule and
                were corrected together; the release calendar's row #9, its
                naming section, and its Items Requiring Verification row were
                corrected in the same session. Three regression tests cover the
                title read, the stamp, and the mismatch refusal.

                The 2026-09-01 entry above states "2025 edition = data year
                2024" as fact. It is wrong and is left as written, per
                append-only; this entry supersedes it.

                Run as `python refresh_dashboard.py --sources none --states
                bloc`. No API cache was touched. NOT COMMITTED — Chris reviews.

## [2026-09-15] KDOL KS projections | tooling — two-file demand book, KLIC URLs, validator, cron
Vintage before: n/a — no data changed (statewide demand still the 2025 edition)
Vintage after:  unchanged. ks_occ_proj_state_s20 re-parsed from the same combined
                2025 book: 250 in-demand, **384 regional in-demand**, 798/832
                ranked — identical to before, byte-identical output.
Checked:        Closes items (1), (3), (4) and the validator suggestion of the
                KDOL "blocked" entry above, at Chris's request. Item (2), the
                download, remains — see Notes.
Outputs changed: none in data/. Code: scripts/parse_manual_ks_occproj.py,
                refresh_dashboard.py, scripts/validate_outputs.py,
                tests/test_calculations.py; docs/data-source-release-calendar.md;
                the ks-refresh-kdol-projections routine (prompt + schedule).
Validation:     pass — full bloc run through the real driver after the change;
                29/29 tests including nine new ones for this layer.
Notes:          1. PARSER. `load_demand_flags(path, regional_path=None,
                   allow_no_regional=False)`. Statewide flags come from the
                   "Kansas" sheet of `path`; regional_in_demand is the High
                   Demand union across the region sheets of `regional_path`
                   when given, else of `path` — so the legacy combined book
                   parses exactly as before, and can also serve as the regional
                   source beside a newer statewide-only book (its own Kansas
                   sheet is ignored in that role). It now RAISES when no region
                   sheet contributed, because that is precisely the silent
                   384 -> 0 the blocked entry measured. `--allow-no-regional`
                   is the deliberate override; the routine is told never to
                   pass it.

                2. PAIRING. `select_demand_workbooks()` takes the newest
                   "(Kansas)"/"(Kansas and Regions)" book as statewide and the
                   newest book whose scope mentions "Regions" as regional,
                   preferring a dedicated "(Kansas Regions)" file on a vintage
                   tie. refresh_dashboard.py calls it instead of a lexical
                   newest_glob and passes `--regional-demand-file` when the
                   pair is two files. Verified against the three real
                   filenames: with the 2026 statewide book dropped in beside
                   the combined 2025 book, the pair is (2026 Kansas, 2025 Kansas
                   and Regions) — which is why the download can now happen
                   without a code step.

                3. VALIDATOR. `_failures_for_ks_demand_flags` fails when
                   in_demand or regional_in_demand sums to zero, when either
                   column is missing, or when demand_rank is null throughout,
                   in ks_occ_proj_state_s20.parquet. Kansas-only; absence is
                   not a failure. Exercised both ways against synthetic
                   parquets.

                4. URLS. MANUAL_SOURCES carries KLIC_OUTLOOK_URL for the two
                   projections books and KLIC_DEMAND_URL for the demand books,
                   the latter split into "(statewide)" and "(regional)" entries
                   so the staleness report shows both. The two projections
                   entries got an 800-day window: they publish biennially, and
                   the 100-day default would report STALE for ~19 of every 24
                   months — the same false-alarm shape OES carried before its
                   400-day window. The "download from" hint now names the
                   page that actually holds the file.

                5. CRON. ks-refresh-kdol-projections retargeted from
                   `0 8 15 9,10,11 *` to `0 8 10,22 7,8,10 *` (Jul/Aug/Oct
                   10 + 22, a few days after each observed release with a
                   second fire as a hedge). Its prompt was rewritten for the
                   four-workbook layout, the confirmed cadence, the two KLIC
                   pages, and the new guards. Done at Chris's explicit
                   instruction — a routine still does not rewrite its own
                   schedule.

                REMAINING, FOR CHRIS: download
                `2026 Occupational Employment Demand (Kansas).xlsx` from the
                KLIC demand page into data/kdol_proj/ and run
                `python refresh_dashboard.py --sources none --states 20`. The
                parser will pair it with the combined 2025 book for the
                regional flags; expect in_demand / demand_rank to move and
                regional_in_demand to stay 384 until the 2026 "(Kansas
                Regions)" book appears (~Oct 2026). This session did not fetch
                the file: downloads are a human step under the vault's rules.
                NOT COMMITTED.

## [2026-09-15] all layers | tooling — ACS partial-schema guard; unit tests run on every refresh
Vintage before: n/a — no data changed
Vintage after:  unchanged
Checked:        Closes the two "recommended, not done here" items of the
                2026-09-04 ACS entry, at Chris's request.
Outputs changed: none in data/. Code: fetch_acs.py, refresh_dashboard.py,
                tests/test_calculations.py.
Validation:     pass — 29/29 tests; full bloc refresh completed through the new
                test step; validate_outputs 5/5.
Notes:          1. ACS. `_add_labor_force_status` still no-ops when NO B23001
                   variable is present (legacy caches), but now RAISES when some
                   are present and others missing, naming the missing ones and
                   pointing at the Census group definition. `_weighted_sum`
                   skips absent variables silently, so a partial frame was a
                   plausibly-wrong LFPR with no error — the Census schema-change
                   scenario the 09-04 entry described. The existing
                   civilian-denominator test supplied only 12 of the 60
                   variables and so tripped the new guard; it now supplies the
                   other 48 as zeros, which leaves every asserted number
                   unchanged. Three new tests: all-absent no-op, partial
                   raises, complete passes.

                2. TESTS ON EVERY REFRESH. `pytest` was in requirements.txt but
                   not installed in the pipeline's interpreter
                   (Python 3.12, AppData\Local\Programs); installed it.
                   refresh_dashboard.py now runs `python -m pytest tests -q`
                   ONCE per invocation, before any cache is cleared, and aborts
                   on failure so a broken tree cannot destroy a good cache and
                   publish from a half-working pipeline. A missing pytest is
                   reported as a failure with the install command, not skipped
                   — a refresh that silently skips its tests is the condition
                   this ends. `--skip-tests` exists for a deliberate bypass;
                   dry-run prints that tests would run and does not run them.
                   The step added ~3 s to the bloc run and its "29 passed"
                   line is the second line of this run's log.

                Both are production behaviour changes, which is why the 09-04
                entry declined to bundle them with a test fix; they were done
                here on explicit instruction. NOT COMMITTED.

                Also observed, not acted on: the ks-refresh-ipeds routine
                fired this morning (lastRunAt 07:02 local) and wrote no entry
                to this log. Every fire is supposed to append one. Worth
                checking that run's session before its next fire on 10-15.

## [2026-09-15] KDOL labor force | refreshed
Vintage before: monthly through 2026-06 (labforce__99999999.xlsx, downloaded 2026-08-20)
Vintage after:  monthly through **2026-07** (labforce__99999999.xlsx, re-exported by
                Chris 2026-09-15 13:17 over the previous file of the same name)
Checked:        Export inspected before parsing: real .xlsx, the 23-column KDOL
                schema, 72,587 rows, Periodyear*100+Period spanning 197600 ->
                202607, area types 01/04/11/15/17/24/81/82 present. One monthly
                vintage adopted (July 2026, published 2026-08-21). August 2026
                publishes 2026-09-18, so this layer will be one vintage behind
                again on Friday; the routine's next fire is 2026-09-22.
Outputs changed: kdol_labforce_county_s20.parquet 49,770 -> 49,875 rows (+105,
                one month x 105 counties); kdol_labforce_state_s20.parquet
                1,262 -> 1,264 (+2: one month x adjusted/unadjusted);
                kdol_labforce_county_recent_s20.parquet 24-month window rolled
                2024-07..2026-06 -> **2024-08..2026-07**, 2,520 rows, 105
                counties. Content-diffed against HEAD; no other output moved.
Validation:     pass — validate_outputs --state 20 inline and standalone;
                31/31 unit tests run by the driver first.
Notes:          Run as `python refresh_dashboard.py --sources none --states 20`
                (twice — the first run's KDOL occupational parse failed for the
                reason in the next entry; the labor-force parse succeeded both
                times with identical output). No benchmark-revision signal.
                NOT COMMITTED.

## [2026-09-15] KDOL KS projections | refreshed — 2026 statewide demand book adopted
Vintage before: demand flags from the combined 2025 book (Kansas + regions)
Vintage after:  statewide flags from **2026 Occupational Employment Demand
                (Kansas).xlsx** (downloaded by Chris 2026-09-15 13:11; its
                "About the Data" sheet prints "Published: August 2026");
                regional flags still from the 2025 combined book, which is the
                only regional source until KDOL publishes the 2026 "(Kansas
                Regions)" book (~Oct). Projections books unchanged (2024-2034).
Checked:        The driver paired the two files exactly as the tooling entry
                above intended — statewide 2026, regional 2025 — and the parser
                reported "250 in-demand, 384 regional in-demand, 798/832 SOC
                codes matched". The counts match 2025 but the CONTENT does not:
                compared SOC-by-SOC against HEAD, in_demand flipped on **42**
                occupations (21 gained, 21 lost), emerging_demand on 106,
                high_wage on 60, and demand_rank changed on **781 of 798**
                ranked occupations. Regional flipped on 0, as expected from an
                unchanged source. Top five by 2026 rank: Fast Food and Counter
                Workers (1), Cashiers (2), Stockers and Order Fillers (3, was 4),
                Registered Nurses (4, was 8), Customer Service Representatives
                (5, was 6). Newly in-demand include Administrative Services
                Managers and Human Resources Managers; dropped include Software
                Quality Assurance Analysts and Testers and Civil Engineering
                Technologists.
Outputs changed: ks_occ_proj_state_s20.parquet and ks_occ_in_demand_top_s20
                .parquet (246 detail occupations). ks_occ_by_sector_s20 did NOT
                change — the sector roll-up sums employment, not flags. Plus
                the labor-force files in the entry above.
Validation:     pass, including the new demand-flags assertion; 31/31 tests.
Notes:          **THE GUARD FIRED FIRST, AND WAS RIGHT TO.** The first run
                failed the occupational parse with "No statewide 'Kansas'
                sheet" and left the existing outputs intact. The 2026 book
                changed more than the file split anticipated: its sheets are
                `About the Data` and `Occupational Employment Demand` (no sheet
                named `Kansas`; the scope sits in the title row, "Kansas - 2026
                Occupational Employment Demand"), and the SOC column is headed
                **"Occupation Code"** with "Occupation Title" beside it, where
                the 2025 book had "SOC" / "SOC Title". Under the pre-09-15 code
                this file would have been picked by lexical sort and parsed to
                an empty join or a crash; under the morning's code it was
                refused cleanly. Either way no wrong number reached an output.

                Second tooling change, same day: `load_demand_flags` resolves
                the statewide sheet by name, then by title row, then (for a
                book scoped "(Kansas)" by filename) as the sole data sheet; a
                new `_soc_col` accepts either header convention; "Map - ..."
                sheets join Notes / About the Data as non-data. The regional
                loop skips the regional book's own statewide sheet by the same
                resolution. Two new tests reproduce the real 2026 layout and a
                regional book carrying it; 31/31 pass. Verified against the
                real files in a scratch directory before re-running the driver.

                Expect the eventual 2026 "(Kansas Regions)" book to carry the
                2026 headers too; the parser is ready for that. When it lands,
                regional_in_demand will move for the first time since 2025.
                README §5 row 13 still describes the demand book as one file;
                worth a line when the README is next touched.

                NOT COMMITTED. The diff a human is reviewing now spans: the
                morning's seven fixes, the SSA re-stamp (5 files), this KDOL
                labor-force month (3 files), and this demand adoption (2 files).

## [2026-09-29] all layers | tooling — Python 3.14 rebuild, openpyxl declared, byte-reproducibility claim corrected
Vintage before: n/a — no data changed
Vintage after:  unchanged
Checked:        Found while asking why the `ks-refresh-qcew` fire of 07:27 this
                morning produced nothing. Two unrelated faults, and they masked
                each other — the stuck run meant the fire never got far enough
                to discover the broken environment.
Outputs changed: none. requirements.txt + this log.
Validation:     pass. Rebuilt environment verified rather than assumed:
                `pytest tests/` 31 passed; `validate_outputs.py` passes for all
                states; `audit_cache_freshness.py` runs clean;
                `refresh_dashboard.py --dry-run` completes with all manual
                sources fresh.
Notes:          **FAULT 1 — the QCEW routine cannot fire while this session
                lives.** `list_task_runs` for `ks-refresh-qcew` shows
                `totalRuns: 1`, and that one run is the interactive session
                started 2026-09-03T13:38Z, still `status: "running"` 26 days
                later. The 2026-09-29 trigger updated `lastRunAt` and spawned no
                new session. Contrast `ks-refresh-laus`: one run, `succeeded`,
                13 minutes. The monthly supervisor has two clean runs. So this
                is not systemic — it is one long-lived conversation holding its
                task open.

                Cost this time: nothing. 2026-09-29 is the second, hedge fire of
                the September window; Q1 2026 published 2026-08-28 and was
                handled on 09-03, and the ANNUAL file that actually drives this
                layer sits at 2025 with the 2026 annual not due until ~June 2027.
                **The December fire is the one that matters** — `nextRunAt` is
                2026-12-03 and Q2 2026 lands 2026-12-02. If a session is still
                open on that task then, it is skipped again. Ending the session
                is the whole fix; the cron and the enabled flag are correct.

                **FAULT 2 — the interpreter changed underneath the project.**
                `python` now resolves to `C:\Python314\python.exe` (3.14.7). The
                3.12 install every earlier traceback in this log came from is
                GONE, there is no venv, and none of the dependencies existed on
                the new interpreter. Both entry points died at import:
                  refresh_dashboard.py --list-sources -> ModuleNotFoundError: pandas
                  scripts/validate_outputs.py        -> ModuleNotFoundError: pandas
                Every routine would have failed the same way, not just QCEW —
                jolts (Oct 2), laus (Oct 4), kdol-projections (Oct 10), ipeds
                (Oct 15). Reinstalled from requirements.txt. Resulting stack:
                pandas 3.0.6, numpy 2.5.3, scipy 1.18.1, pyarrow 25.0.1,
                requests 2.34.2, plotly 7.1.0, streamlit 1.64.0, openpyxl 3.1.5,
                pytest 9.1.1.

                **openpyxl was never declared.** requirements.txt listed eight
                packages and not that one, although `pandas.read_excel` needs it
                for every .xlsx — which is to say for every manual source: KDOL
                labour force and projections, SSA OASDI-SC, the BLS national
                projections workbook, and the OES all-data workbook. Nothing
                imports it by name, so its absence never raises ImportError at
                startup; it surfaces as a parser failure deep in a refresh. It
                survived only because the old environment had it transitively.
                Now declared, with the reason written next to it.

                **A CLAIM IN THE 2026-09-03 ENTRY IS WRONG AND IS NOW MARKED SO
                IN PLACE.** That entry said the pipeline is byte-reproducible
                and therefore "a non-empty `git status` after a refresh is ALWAYS
                real drift and never noise." Measured today: re-writing
                laus_s20.parquet from its own contents gives the same length
                (46,728 B) and `df.equals()` True, but a different SHA. The
                difference is confined to two footer metadata keys —
                  pandas_version   3.0.5          -> 3.0.6
                  creator          pyarrow 24.0.0 -> pyarrow 25.0.1
                — with no change to any column. Parquet embeds the writer
                versions, so byte-reproducibility holds only while the libraries
                hold still. The 2026-09-03 run satisfied that by accident, not
                by design.

                Note this also corrects that entry's side-swipe at the
                2026-08-27 CBP entry: "parquet is not byte-reproducible" was
                right, and the later entry over-generalised from one lucky run.
                The calendar's long-standing instruction — **diff by content,
                never by `git status`** — is the guidance that survives.

                **Practical consequence for the next refresh:** the December
                QCEW run will show all ~140 outputs modified with identical
                content. Whoever reviews that diff must content-diff it or they
                will read a version-string bump as five states' worth of drift.
                The committed outputs were written by pandas 3.0.5 / pyarrow
                24.0.0; anything regenerated from here carries 3.0.6 / 25.0.1.

                Deliberately NOT done: pinning pandas. requirements.txt says
                `pandas>=2.0.0` and resolved to 3.0.6, one patch above the 3.0.5
                that produced the committed outputs, and the suite passes on it.
                Pinning would trade a known-good floating version for a
                maintenance burden nobody has asked for. Revisit if a future
                bump breaks something rather than pre-emptively.

## [2026-09-29] BLS national projections | no-op
Vintage before: 2025–35 (base_year 2025, proj_year 2035 in both
                bls_proj_sector_outlook.parquet and bls_proj_occupations.parquet;
                outputs written 2026-09-15, cycle adopted 2026-09-01)
Vintage after:  unchanged
Checked:        WebSearch (bls.gov): newest cycle is 2025–35, released
                2026-08-27 (bls.gov/news.release/ecopro.nr0.htm). Its 170.3M
                2025 total employment matches our file's 170,280.8K. The
                2026–36 cycle is not expected until late August 2027. Cache
                holds bls_proj_national_2025_2035.xlsx (2026-09-01) and its
                parquet. The legacy bls_proj_national_manual.xlsx (2026-05-21)
                is the 2024–34 fallback and is not read while the vintage-named
                file is present.
Outputs changed: none (`git status --short` empty)
Validation:     n/a (no pipeline run)
Notes:          Nothing to act on. Next scheduled check: 2027-08-29.

## [2026-10-02] JOLTS | refreshed
Vintage before: reference month 2026-07 (jolts.parquet, 4,309 rows)
Vintage after:  reference month 2026-08 (jolts.parquet, 4,340 rows; +31 rows,
                all 2026-08). jolts_vacancy_rates.parquet content unchanged —
                expected: it is an annual table whose newest year is still
                2025, and partial-year 2026 months do not add a row.
Checked:        WebSearch (bls.gov): the release page bls.gov/news.release/jolts.htm
                is titled "2026 M08 Results"; August 2026 published 2026-09-29
                (openings 7.1M, rate 4.3%). Ran
                `python refresh_dashboard.py --sources jolts --states 20`;
                jolts_cache cleared (1 entry) and re-fetched live.
Outputs changed: `git status --short` lists 34 data/outputs parquets (M),
                including 31 per-state/other files: acs_combined_s20, cbp_*_s20,
                commute_*_s20, ipeds*_s20, kdol_labforce_*_s20, ks_occ_*_s20,
                ks_proj_*, ksde, laus_s20, lodes_s20, oes_*, participation_s20,
                pc_occ_*_s20, projections*_s20, sector_projections_s20,
                ssa_disability_s20, state_*projection_s20, bls_proj_*.
                Content-diffed every one against HEAD with pandas `.equals`:
                only jolts.parquet differs in data. The other 33 are identical
                in content; their bytes moved only because the embedded
                creator metadata changed (pandas 3.0.5 → 3.0.6, pyarrow
                24.0.0 → 25.0.1) — the churn predicted in the 2026-08-20 entry.
                Also pre-existing and not touched by this run: dashboard/app.py,
                docs/data-source-release-calendar.md, and the 2026-09-29 entry
                in this file (uncommitted work from another session).
Validation:     pass (unit tests ran; validate_outputs passed; "REFRESH
                COMPLETE — 1 state(s) regenerated and validated"; manual
                sources all present and fresh)
Notes:          Reviewer: committing only jolts.parquet is the minimal real
                change. The 33 metadata-only parquets can be committed or
                restored with `git checkout -- <file>` at your discretion; they
                carry no data change. Next JOLTS release (Sep 2026 data)
                expected around early November 2026 (estimate; not checked
                against the BLS release schedule).

## [2026-10-04] LAUS (county) | no-op
Vintage before: annual averages (M13) 2015-2025; laus_s20.parquet max year 2025, 105 counties/year
Vintage after:  unchanged
Checked:        WebSearch: the BLS Metropolitan Area Employment and Unemployment
                release for Jul 2026 came out 2026-09-02, and Aug 2026 was scheduled for
                2026-09-30. Neither adds a usable vintage, because the layer
                consumes annual averages (M13) and the 2026 annual average needs
                Dec 2026 data (early 2027). bls.gov not fetched directly (403).
Outputs changed: none from this run. The working tree was already dirty from
                earlier uncommitted refreshes (laus_s20.parquet among them,
                from the 2026-09-04 refresh), and this run left it untouched
Validation:     n/a (no refresh run; cache not cleared)
Notes:          Monthly runs will keep returning no-op until the 2026 annual
                average publishes. Earlier refresh outputs are still waiting for a human commit.

## [2026-10-19] IPEDS completions | blocked
Vintage before: data/ipeds_cache holds completions_2015..2024_s{08,20,29,31,40}; collection year 2024 (AY2023-24) is the newest. `IPEDS_YEARS = range(2015, 2025)` in fetch_ipeds.py.
Vintage after:  unchanged (cache NOT cleared, no refresh run)
Checked:        NCES data-release-schedule page (read 2026-10-19): the 2025-26 fall
                collection (IC, Completions, E12) lists a provisional data (PD)
                release of **2026-07-28**, with a release memo confirming it
                (collection window 2025-09-03 to 2025-10-15). So the release
                the calendar was waiting on HAS happened. But the bulk files the
                fetcher reads are not there: HEAD on
                nces.ed.gov/ipeds/datacenter/data/C2025_A.zip and HD2025.zip -> 404
                (also /ipeds/data-center/data/ and C2025_A_RV.zip -> 404);
                C2024_A.zip -> 200 as a control. The memo says provisional data
                are served through the "Use the Data" portal, so the bulk zips
                may be posted under another name or later.
Outputs changed: none from this run (tree was already dirty from earlier uncommitted refreshes).
Validation:     n/a (no refresh run)
Notes:          Two things need a human before this source can advance:
                (1) Locate the actual download for 2025-26 provisional
                completions + HD (Use the Data portal / Complete Data Files) and
                confirm the file names. Running `refresh_dashboard.py --sources
                ipeds` now would re-download 2015-2024 only: IPEDS_YEARS stops at
                2024, so the refresh could not adopt 2025 even once the zips exist
                (the same frozen-year-list defect as ACS/CBP; bump the list
                first). It would also clear the cache for nothing.
                (2) The memo reports file-structure changes in Completions:
                "gender" -> "sex", "men/women" -> "male/female" in column and
                documentation terms. The parser in fetch_ipeds.py likely keys on the
                old names (CTOTALM/CTOTALW or similar) [VERIFY against the
                2025 file before bumping]. Validation allowance: the
                ANNUAL_VINTAGE_CHECKS IPEDS entry allows lag 2 from September, so
                a 2024 vintage still passes until 2027 releases are due.
                The calendar's "IPEDS provisional date" verification item is
                now answered: PD 2026-07-28 (fall components).

## [2026-11-02] JOLTS | no-op
Vintage before: jolts.parquet newest reference month 2026-08 (2024-01..2026-08 monthly); jolts_vacancy_rates.parquet complete years through 2025
Vintage after:  unchanged
Checked:        WebSearch 2026-11-02: the BLS JOLTS news release (bls.gov/news.release/jolts.htm)
                is the "2026 M08 Results" edition, published 2026-09-29. The next release
                (Sep 2026 data) is scheduled for Tue 2026-11-03 10:00 ET, per the
                release schedule and a secondary calendar (financecalendar.com).
                bls.gov not fetched directly (403).
Outputs changed: none from this run. jolts.parquet and jolts_vacancy_rates.parquet already
                show as modified in the working tree from the earlier uncommitted
                Aug 2026 refresh. This run left them untouched, and no per-state
                parquets were touched either.
Validation:     n/a (no refresh run; cache not cleared)
Notes:          The routine fires on the 2nd, and this month the 2nd came a day before the
                release, so Sep 2026 data will not be picked up until the 2026-12-02 run
                unless someone triggers a manual run on or after 2026-11-03. If release
                timing keeps landing just after the 2nd, consider moving the cron
                to the 4th-5th. The earlier Aug 2026 refresh output is still awaiting a human commit.

## [2026-11-08] KSDE youth cohorts | tooling — override rebuilt as a single-grade ratio update
Vintage before: ksde.parquet grade groups 2010-2024; override wrote groups over ACS bands
Vintage after:  unchanged grade groups; new ksde_cache/ksde_grades.parquet (single grades
                K-12, CCD 2022 and 2024, 2,730 rows; totals match the grade-group cache
                exactly: 460,067 and 452,185)
Checked:        Urban Institute CCD API, ccd/enrollment/{year}/grade-{0..12} with fips=20;
                directory filtered with fips=20 (the API ignores state_fips_code and was
                returning all 19,636 U.S. districts; harmless, but about 20 pages).
Outputs changed: none. data/outputs was NOT regenerated; the published projections still
                carry the old override until a full --ksde/--all run is adopted.
Validation:     pytest tests: 175 passed (five new KSDE tests replace the old one).
Notes:          Why: the old apply_ksde_override replaced ACS youth bands with grade-group
                enrollment one-for-one. Bands did not match (6-8, three grades, over ages
                10-14, five ages: statewide 105,580 vs 206,240 ACS, -49%; 9-12, four grades,
                over ages 15-17, three ages: +17%), public enrollment covers only ~81% of
                resident children, and each district counted in its office county (Butler
                enrollment = 1.30x resident children). The old test checked arithmetic only.
                New method: ACS band x enrollment(2024, band grades)/enrollment(2022, band
                grades), fall grade g = age g+5 (K-4 = 5-9, 5-9 = 10-14, 10-12 = 15-17).
                Anchor = ACS period midpoint; target = baseline year capped at the latest
                CCD year. ACS keeps level and residence geography; coverage cancels.
                Anchor band < 100 keeps ACS (22 county-bands); ratios outside 0.85-1.15 are
                clipped and flagged (17, all small counties). Diagnostics are written to
                ksde_youth_adjustment_s20.parquet on the next run.
                Effect (re-run of run_all_counties, seed 20260424, 2,000 draws; published
                old override / ACS only / rebuilt): Kansas working age 2035 -4.25% / -1.03% /
                -1.31%; counties declining 95 / 92 / 92; down >10% 74 / 62 / 62; 2035 entries
                vs retirements 27,844 / 31,678 / 31,111 vs 29,642; four-county Wichita MSA
                373,494 / 387,873 / 386,927; Butler +7.3 / -0.1 / -0.1; Sedgwick -3.2 / +1.8 /
                +1.7. Needs a human decision to regenerate outputs and adopt a release.

## [2026-11-08] Cohort population forecast (KSDE youth update) | refreshed
Vintage before: projections_s20 / state_projection_s20 / county_summary_s20 from the
                2026-10-02 --all run (old grade-group override)
Vintage after:  same three files regenerated with the single-grade ratio update; new
                ksde_youth_adjustment_s20.parquet (315 county-band rows). Kansas working age
                2035 median 1,724,217 (-1.3%), 92 of 105 counties declining.
Checked:        Chris approved regeneration in session (2026-11-08). Ran
                `run_forecast.py --all --state 20 --sims 2000` (log .tmp/run_forecast_20261108_ksde.log),
                after copying all 140 outputs to .tmp/outputs-snapshot-20261108-pre-ksde/.
Outputs changed: the --all run changed 13 files. Ten were restored byte-for-byte from the
                snapshot because their changes were NOT this fix: schema growth from other
                uncommitted pipeline work (acs_combined 37->170 columns, lodes, commute,
                participation, projections_effective, both sector files) and an IPEDS regression
                (see Notes). Their regenerated copies are kept in .tmp/ksde-rebuild-run-20261108/
                for whoever owns that work. Net change vs the pre-run tree: projections_s20,
                state_projection_s20, county_summary_s20.csv (values only; schemas identical) and
                the new diagnostics file. 137 files byte-identical.
Validation:     pytest 175 passed. validate_outputs --pressure: pass. Legacy validate_outputs:
                fails only on ks_occ_proj_state_s20 regional_in_demand, a file this run left
                byte-identical (the known superseded any-region flags). Streamlit AppTest with the
                staged release previewed: no exceptions in default, County Brief, Full Explorer,
                Sedgwick.
Notes:          (1) Staged, NOT adopted: pressure release 20261109T031552_270d1605. It differs from
                the adopted 20261020T215651_b4a47fdc in projections_effective_s20 only (Kansas
                eff_p50 2035 1,314,320 -> 1,355,104; four-county MSA 290,196 -> 300,711). Adopt with
                `build_county_pressure.py` adopt path or rollback tooling after review.
                (2) build_county_pressure.py fixes: the participation migration table read the
                ADOPTED participation as "previous" after the first adoption (every change = 0);
                it now reads the legacy file. Release scope now records the projections_s20
                sha256 instead of the hard-coded "population_forecast: unchanged".
                (3) IPEDS: the current fetch_ipeds.py (uncommitted edits) re-fetched because the
                cache lacks 2015-2022 under its new year list, and nces.ed.gov/ipeds/complete-data-files/
                HD2015..HD2022.zip return 404. The run wrote ipeds_s20 with 3 years (11,680 rows vs
                16,502). Restored. Any further --all run will repeat this until the older-year URLs
                are fixed; the adopted release's ipeds tables are unaffected.
                (4) Legacy projections_effective_s20 and the legacy sector files still reflect the
                old population run (restored, superseded by release tables).

## [2026-11-08] IPEDS completions | tooling — two-path download fallback; 2015-2025 restored to the cache
Vintage before: ipeds_cache had v3 detail only for 2023-2025; outputs ipeds_s20 legacy grain 2015-2024
Vintage after:  ipeds_cache v3 detail for 2015-2025 (combined ipeds_detail_v3_s20_all.parquet, 41,193
                rows, 100 institutions, all FLAGS published). data/outputs NOT changed.
Checked:        HEAD requests 2026-11-08 for HD, C_A and FLAGS zips: complete-data-files serves
                2023-2025 and 404s 2015-2022; datacenter/data serves 2015-2024 and 404s 2025.
                fetch_ipeds.py now tries complete-data-files, then datacenter/data, and moves on
                only on a 404 (a 5xx still raises). Older HD/C/FLAGS files parse under the v2/v3
                schema with FLAGS published. Verified into .tmp/ipeds-fix-cache first, then the
                2015-2022 per-year caches and the combined cache were copied into data/ipeds_cache.
Outputs changed: none.
Validation:     pytest tests: 179 passed (4 new in tests/test_fetch_ipeds_urls.py).
Notes:          Found while verifying: the legacy outputs ipeds_s20 (and the years < 2025 that
                the adopted pressure release copies from it) include every institution's CIP 99
                grand-total row next to its program rows, so all-field sums are exactly 2x
                (Kansas 2024: 110,502 vs 55,251). Release ipeds_s20 therefore shows 2015-2024 at
                about 105-110K and 2025 at 56,560. Sector tables are correct (CIP 99 maps to no
                sector) and the dashboard reads only ipeds_by_sector, so no chart was affected.
                The v3 detail excludes CIP 99 and hierarchy subtotals. Fix needs a human decision:
                regenerate ipeds_s20 / ipeds_by_sector_s20 from the v3 cache and restage the release
                (build_county_pressure.py also labels earlier years "Legacy historical aggregation",
                which would need updating). The vault's Part 1 State of the Trade deck quoted the
                doubled four-county total and has been corrected (8,252 to 10,196).

## [2026-11-08] Pressure release 20261109T034237_d5325ec1 | refreshed — adopted (KSDE youth update + IPEDS history)
Vintage before: adopted 20261020T215651_b4a47fdc; outputs ipeds_s20 legacy grain 2015-2024 (CIP 99
                totals included), ipeds_by_sector_s20 2015-2024
Vintage after:  adopted 20261109T034237_d5325ec1. Outputs ipeds_s20 (41,193 rows, 96 columns,
                2015-2025) and ipeds_by_sector_s20 (1,694 rows) regenerated from the v3 cache.
Checked:        Chris approved folding the IPEDS fix into the release, then adopting (session
                2026-11-08). By-sector values match the old file on all 1,469 overlapping rows; the
                225 new rows are 2025 plus zero-award program cells the v3 detail keeps.
Outputs changed: ipeds_s20.parquet, ipeds_by_sector_s20.parquet (in addition to the three population
                files from the earlier entry). Pointer: data/outputs/pressure-current.json (previous
                copy at .tmp/pressure-current.before-20261109T034237.json).
Validation:     pytest 179 passed; validate_release pass; validate_outputs --pressure pass (before and
                after adoption); legacy validate_outputs fails only on the known ks_occ_proj_state_s20
                regional flag. Streamlit AppTest with the release previewed and after adoption: no
                exceptions in default, County Brief, Full Explorer, Sedgwick, Butler, Greeley.
Notes:          Release vs 20261020T215651_b4a47fdc: three tables changed. projections_effective_s20
                (KSDE update; Kansas eff_p50 2035 1,314,320 -> 1,355,104). ipeds_s20 history no longer
                doubled (Kansas 2024 110,502 -> 55,251; 2025 unchanged at 56,560, so the false 49% 2025
                drop is gone). ipeds_by_sector_s20 totals unchanged (+70 zero cells). Other nine tables
                byte-identical. build_county_pressure.py now reads IPEDS history and the participation
                comparison from the legacy files (read_optional resolved through the adopted release and
                copied the previous release forward) and labels v3 history accurately. The superseded
                unadopted staging 20261109T031552_270d1605 was removed. Audit script now points at the v3
                combined IPEDS cache. Roll back with:
                `.venv/Scripts/python.exe build_county_pressure.py --rollback 20261020T215651_b4a47fdc`.
                Nothing committed.

## [2026-11-09] ACS B07001 (migrant age mix) | tooling — working-age share for all-age migration
Vintage before: no migrant age data; all-age net migration entered the cohort engine as if every migrant were 18-64
Vintage after:  2024 ACS 5-year (2020-24) B07001, 105 Kansas counties + Wichita metro (CBSA 48620),
                saved to data/demographic_inputs/acs2024_5yr_B07001_{labels,response,msa48620_response}.json
                with provenance in source_manifest.json
Checked:        api.census.gov/data/2024/acs/acs5, group(B07001); key read from .env, never written or printed.
                Metro check reproduces 12,694 of 17,294 movers from another state or abroad aged 18-64 (73.4%).
Outputs changed: none in data/outputs. Code: migration_age_mix.py (new), demographic_pipeline.project_cohorts
                and fertility_model.project_fertility_paths (new all_age_net_migrants + working_age_share
                inputs), scripts/build_migration_age_inputs.py (new), census_key() factored out of
                scripts/build_demographic_inputs.py, tests/test_migration_age_mix.py (12 tests).
Validation:     pass — full suite 196 passed.
Notes:          Method. project_cohorts adds or removes residents ages 18-64. Its annual_net_migrants
                input is an 18-64 count, and the dashboard sliders already state that basis, so they are
                unchanged. An all-age total (Census PEP net migration) now goes in all_age_net_migrants
                with working_age_share; only that share enters the cohorts, and the output records both.
                The share is the 18-64 fraction of people who moved in from outside the county in the
                past year (other Kansas county, other state, abroad), from migration_age_mix.county_shares().
                A county uses its own share when it has at least 1,000 in-movers and a 90% MOE no wider
                than 10 points; the other 79 counties use the pooled Kansas share (74.8%), because tiny
                counties' own shares run from 16% to 100%.
                Wichita MSA shares (own basis): Butler 69.2% (+/-4.5), Harvey 71.1% (+/-6.6),
                Sedgwick 72.3% (+/-2.3), Sumner 64.8% (+/-9.4). Metro, outside-county basis 71.5%;
                state-or-abroad only 73.4%.
                Limits. B07001 counts in-movers only. It does not observe out-movers or net migration
                by age, so the same share is applied to net gains and net losses; if leavers skew older
                or younger than arrivals, the true working-age net differs. The 5-year table pools
                2020-24 movers, which includes pandemic-era moves. The share converts migrant counts
                only: arrivals still take the baseline 18-64 age-sex mix inside the engine, and child
                and 65+ migrants are dropped rather than aged in, so a few child migrants who would
                turn 18 before the horizon are omitted (small over 10 years).
                Not applied to the cohort model's trend migration. CountyCohortModel.mig_mean is a
                residual measured on the 18-64 population itself, so it is already working-age;
                scaling it again would double-count.
                Effect on the State of the Trade Part 2 scenarios (four-county MSA, change in 2035
                age-18+ participants vs no net migration, PEP MSA totals split by 18-64 population):
                2021-25 pace (+2,137 all-age/yr): +17,059 -> +12,223
                  (Butler +1,734 -> +1,200; Harvey +885 -> +629; Sedgwick +13,911 -> +10,052; Sumner +529 -> +343)
                2015-19 pace (-1,041 all-age/yr): -8,389 -> -6,011
                  (Butler -853 -> -590; Harvey -435 -> -309; Sedgwick -6,837 -> -4,940; Sumner -265 -> -172)
                Trends (cohort-model residual, already 18-64): +5,947, unchanged.
                The deck's extract_forecast.py still passes PEP totals as annual_net_migrants; a refresh
                should pass all_age_net_migrants=..., working_age_share=county_shares()[fips]["share_applied"].
                The dashboard release was not republished.

## [2026-11-10] Projections Central | no-op
Vintage before: long-term cycle 2024–2034 for all five deployed states, read from
                data/outputs/pc_occ_by_sector_s{08,20,29,31,40}.parquet and
                pc_occ_proj_s* (base_year=2024, proj_year=2034, single cycle per
                file). Occupation rows: KS 633, CO 709, MO 705, NE 782, OK 655.
                data/pc_cache/pc_longterm_s* holds the same cycle and row counts.
Vintage after:  unchanged — 2024–2034 for all five
Checked:        Live probe of the PC REST API the fetcher uses
                (public.projectionscentral.org/Projections/LongTermRestJson/{fips},
                page 0, the pipeline's own UA). All five returned 200 JSON, and
                every row on page 0 carried BaseYear 2024 / ProjYear 2034. The
                pager total_items equals the cached row count exactly in every
                state (633/709/705/782/655), so no state has re-filed or
                restated within the cycle either.
Outputs changed: none. `git status --short` was empty before the run and only
                this log file changed.
Validation:     n/a (no refresh attempted)
Notes:          No state advanced, and none is behind any other: all five are on
                the same 2024–2034 cycle, so the multi-state comparison is
                currently like for like. That is a change from the fetcher's
                docstring (fetch_projections_central.py:26-28), which says that
                as of 2026-06 only Colorado had filed 2024–34 among the bloc
                and KS/NE/MO/OK were gap states. That note is now stale: the
                2026-08-27 entry shows MO/NE/OK populated, and today all five
                are populated. No state is a gap state any more. The docstring
                was not edited by this routine.
                The next cycle (2025–2035) would be the first point at which
                the states can split again. Expect it to arrive state by state.

## [2026-11-10] pressure release | staged statewide (not adopted)
Vintage before: adopted `20261109T034237_d5325ec1` (7-county pilot for QCEW, QWI, LAUS, LODES observations, IPEDS totals)
Vintage after:  staged `20261110T170437_16937bcf` (all 105 counties); adopted pointer unchanged
Checked:        evidence folder `data/pressure_sources/2026-11-10` built by `scripts/stage_statewide_sources.py` (BLS QCEW area slices 2025Q1/2026Q1 for 98 added counties; BLS LAUS API 420 series, 2026-01 to 2026-09; QWI and LODES flows already statewide, LODES observations regenerated for 105 counties; IPEDS totals now emitted for every county)
Outputs changed: new release folder, `crosswalks/county_areas_20261020.csv` extended to 105 counties (KDOL projection regions; OEWS pay area stays Wichita-only), UI pilot gates removed, `scripts/extend_county_areas.py`, tests
Validation:     pass (197 tests; `validate_outputs.py --state 20 --pressure`; Streamlit runtime check on 8 counties in both modes)
Notes:          Coverage of published counties: QCEW 104, QWI 100, LAUS 105, LODES 105, IPEDS 36 (counties with no reporting institution show not_reported). Pilot-county values for QCEW, QWI and LODES are byte-for-byte equal to the adopted release; LAUS August 2026 values were revised by BLS and September added. Regional occupation tables already held all seven KDOL regions. To adopt after review, rerun the same build with `--adopt` (this creates a new release ID); roll back with `--rollback 20261109T034237_d5325ec1`.

## [2026-11-10] oews | Kansas City MO-KS area adopted
Vintage before: adopted `20261110T170437_16937bcf` (OEWS: Wichita four-SOC sample only)
Vintage after:  adopted `20261110T181958_da021927` (rollback target `20261110T170437_16937bcf`)
Checked:        BLS OEWS bulk files and web pages return 403 to scripts; BLS API v2 (registered) used instead via `scripts/stage_oews_area.py --area 28140`. Area code and Kansas members (Johnson, Leavenworth, Linn, Miami, Wyandotte) read from https://www.bls.gov/oes/current/msa_def.htm (May 2025 definitions) in a browser on 2026-11-10. API check: area 00-0000 May 2025 = 1,096,110 jobs, median $50,820.
Outputs changed: 3,880 series requested for 776 candidate SOCs (all cross-industry detailed SOCs published for KS or MO); 619 SOCs have published values, 477 rows not reported, 27 suppressed. Crosswalk maps the five Kansas members to 28140. All non-OEWS observations and the Wichita sample are unchanged.
Validation:     pass (197 tests; `validate_outputs.py --pressure` with preview; Streamlit runtime check on Johnson, Linn, Wyandotte, Sedgwick, Greeley in both modes)
Notes:          Values describe the whole bistate metro, not the Kansas portion. Linn is in the Kansas City pay area but KDOL's Southeast projection region. Topeka, Lawrence, Manhattan, St. Joseph, Joplin and nonmetro areas remain unadopted.

## [2026-11-10] lodes | resident outbound commuting adopted
Vintage before: adopted `20261110T181958_da021927` (resident_outbound_jobs incomplete for every county)
Vintage after:  adopted `20261110T183520_64aec587` (rollback target `20261110T181958_da021927`)
Checked:        `scripts/stage_lodes_outbound.py --year 2023` downloaded every other state's LODES8 JT01 aux file (raw files to a temp folder outside OneDrive, deleted after aggregation; Kansas-origin county pairs kept in `data/lodes_cache/ks_residents_aux_*`). 48 states + DC published; Alaska and Michigan have no 2023 files (Alaska none recent; Michigan none for 2022-2023). Michigan 2021 held 86 Kansas residents' primary jobs (~0.007%), so Chris chose on 2026-11-10 to publish with the gap disclosed rather than hide outbound totals. Destination county names from the Census ACS 2023 API.
Outputs changed: five measures per county (resident_primary_jobs, resident_outbound_jobs, pct_residents_work_outside_county, resident_out_of_state_jobs, pct_residents_work_out_of_state) plus `pressure_resident_flows.parquet`; dashboards add a "Where residents work" section. All other observations unchanged.
Validation:     pass (198 tests; `validate_outputs.py --pressure` with preview; runtime check on Johnson, Wyandotte, Sedgwick, Greeley, Doniphan in both modes)
Notes:          Kansas residents held 1,271,780 primary jobs in 2023; 9.4% were out of state (95,000 in Missouri). Johnson: 36.1% work outside the county, 19.1% in Missouri. Wyandotte: 67.7% / 21.7%. Any future access failure leaves outbound unavailable.

## [2026-11-10] qwi | hiring for all dashboard industries adopted
Vintage before: adopted `20261110T183520_64aec587` (QWI manufacturing 31-33 only)
Vintage after:  adopted `20261110T191204_8be07183` (rollback target `20261110T183520_64aec587`)
Checked:        `scripts/stage_qwi.py --periods 2025-Q2 2025-Q3 2025-Q4` saved 24 Census QWI API payloads (industries 22, 23, 51, 54, 62, 71, 72, 81; all Kansas counties; private A05, unadjusted, all ages/sexes/firm sizes/ages), same QWI release R2026Q3 as the manufacturing files. The parser now reads each file's industry from the payload and rejects duplicate industry/quarter evidence.
Outputs changed: QWI observations for nine industries; hiring panels follow the selected industry instead of showing only for manufacturing. Manufacturing QWI and all non-QWI observations unchanged.
Validation:     pass (200 tests; `validate_outputs.py --pressure` with preview; runtime check on Johnson, Sedgwick, Greeley x health care, food service, construction, arts in both modes)
Notes:          Suppression is heavy in small sectors (arts 94 of 315 county-quarters suppressed, utilities 80, information 81). Year-over-year and four-quarter hiring stay incomplete until earlier quarters are staged (next item).

## [2026-11-10] qwi | R2026Q4 history 2024Q1-2026Q1 adopted; corrects mixed vintage
Vintage before: adopted `20261110T191204_8be07183`. Correction: that release mixes QWI vintages. Its manufacturing files are R2026Q3, but its eight other industries were pulled from the API on 2026-11-10, after LEHD published R2026Q4 (2026-11-05), and all were labeled R2026Q3 by a hard-coded release ID. 65 of 100 counties' 2025Q4 manufacturing values differ between the two releases.
Vintage after:  adopted `20261110T192715_83b8d358` (rollback target `20261110T191204_8be07183`, which carries the mixed vintage)
Checked:        new evidence folder `data/pressure_sources/2026-11-10-qwi-r2026q4` (non-QWI files copied unchanged from `2026-11-10`; 81 QWI payloads = 9 industries x 2024Q1-2026Q1, pulled in one sitting via `scripts/stage_qwi.py`; `qwi-version.txt` saved from lehd.ces.census.gov latest_release before the pull and re-checked unchanged after). The release ID now comes from that file, and a build fails without it or with more than one release named.
Outputs changed: QWI observations for all nine industries now R2026Q4, 2024Q1-2026Q1; year-over-year and four-quarter hiring measures publish; hiring panels add "change from a year earlier" and "past four quarters" cards. All non-QWI observations unchanged.
Validation:     pass (201 tests; `validate_outputs.py --pressure` with preview; runtime check on Johnson, Sedgwick, Greeley x four industries in both modes; Johnson health care cards show 7,406 hires in 2026Q1, +0.7% y/y, 31,595 over four quarters)
Notes:          2026Q1 separations and earnings are not computable yet (they need the following quarter). The newest quarters revise in later releases. Any future QWI refresh must re-pull every quarter in one folder rather than adding new quarters beside old ones.

## [2026-11-10] cbp | County Business Patterns 2023 adopted as labeled alternatives
Vintage before: adopted `20261110T192715_83b8d358` (QCEW withholds 413 county-industry employment cells in 2026Q1)
Vintage after:  adopted `20261110T195547_86448b7e` (rollback target `20261110T192715_83b8d358`)
Checked:        `scripts/stage_cbp.py` saved nine Census CBP 2023 API payloads (one per NAICS sector, all Kansas counties) into `data/pressure_sources/2026-11-10-qwi-r2026q4`. Flag meanings from the Census CBP county record layout (www2.census.gov .../records-layouts/noise-layout/county_layout.txt): D = withheld for disclosure, S = below publication standards, both with EMP set to zero; these and N map to suppressed/not_reported, never a published zero. Only legal form 001 and size class 001 rows are used.
Outputs changed: new source `cbp` (cbp_employment, cbp_establishments). When QCEW withholds a county's industry jobs, the employment panel shows QWI jobs and CBP employees as separately labeled cards; neither feeds QCEW growth, pay or county rankings. 258 of the 413 withheld cells now have at least one alternative (QWI 203, CBP 239). All other observations unchanged.
Validation:     pass (203 tests, incl. new CBP flag tests; `validate_outputs.py --pressure` with preview; runtime check on six county/industry pairs in both modes)
Notes:          The sources can disagree widely because of definitions and dates: Johnson information is 6,946 QWI jobs (2026Q1) vs 12,805 CBP employees (March 2023). Wyandotte utilities and 154 other cells remain unavailable in every source.

## [2026-11-10] kc metro | Kansas City metro panel, both states, adopted
Vintage before: adopted `20261110T195547_86448b7e` (Kansas counties only)
Vintage after:  adopted `20261110T200509_c512f8b3` (rollback target `20261110T195547_86448b7e`)
Checked:        `scripts/stage_kc_metro.py` built `data/pressure_sources/2026-11-10-kc-metro` (Kansas evidence copied unchanged, plus 21 `metro-` files for the 9 Missouri counties of OEWS area 28140: ACS 2024 5-year B23025 and S2301, BLS LAUS monthly 2026, QCEW 2025Q1 and 2026Q1 area slices). Missouri membership from https://www.bls.gov/oes/current/msa_def.htm (read 2026-11-10). Chris chose the metro-panel option on 2026-11-10.
Outputs changed: new table `pressure_kc_metro.parquet` (14 counties, same parsers as Kansas). Outlook and Brief (new "Kansas City metro" tab) show metro labor force, unemployment rate and private jobs with Kansas shares, a selected-industry jobs chart and a 14-county table, only for Johnson, Leavenworth, Linn, Miami and Wyandotte. Kansas observations unchanged.
Validation:     pass (206 tests; `validate_outputs.py --pressure` with preview; runtime check on Johnson, Linn, Wyandotte (panel shown) and Sedgwick, Greeley (hidden) in both modes). September 2026 metro labor force 1,217,692 (Kansas 41.4%), unemployment 3.4%; 2026Q1 private jobs 928,818.
Notes:          Metro totals publish only when all 14 counties are published for the same period. Population forecasts are excluded from the cross-state comparison; see the forecast re-run entry below for why.

## [2026-11-10] forecast | re-run Kansas and Missouri population forecasts on the current model (no change)
Vintage before: `projections_s20.parquet` (2026-11-08, commit b63e04b), `projections_s29.parquet` (2026-09-15)
Vintage after:  unchanged
Checked:        Chris asked to re-run on the current model before adopting the metro panel. `run_forecast.py --state 20 --ksde --no-sectors` reproduced projections_s20, county_summary_s20 and state_projection_s20 byte for byte. `run_forecast.py --state 29 --no-sectors` reproduced projections_s29 and state_projection_s29 value for value (file bytes differed; Missouri ACS cache was refetched for schema v3 with identical populations). `cohort_model.py` is unchanged since 2026-09-01. Commit fd8a48a (working-age migration) changed only `demographic_pipeline.py` / `fertility_model.py`, the dashboard's live 18-year pipeline, not these forecast files.
Outputs changed: none kept. Both runs also rewrote legacy acs_combined, participation and projections_effective files in the newer schema/method; these were restored from git, because the legacy files are the audit baseline and the adopted pressure release already carries current-method Kansas participation.
Validation:     forecast values compared old vs new for every county-year (Kansas byte-identical, Missouri all values equal).
Notes:          The two states' forecasts still differ by design: only Kansas updates youth cohorts with KSDE single-grade enrollment (statewide 2035 working age -4.25% -> -1.31% when it was introduced). Missouri's legacy participation/effective files remain in the pre-2026-11-08 method; refreshing them is a separate decision.

## [2026-11-10] forecast | Missouri youth cohorts updated with NCES CCD; forecasts added to the metro panel (adopted)
Vintage before: `projections_s29.parquet` (2026-09-15, ACS youth cohorts unchanged); adopted pressure release `20261110T200509_c512f8b3` (metro panel without forecasts)
Vintage after:  `projections_s29.parquet` regenerated (seed 20260424, ACS base 2024); adopted release `20261110T202805_ec5cdfee` (rollback target `20261110T200509_c512f8b3`; the old Missouri forecast is recoverable from git)
Checked:        Chris asked on 2026-11-10 to give Missouri the same school-data update. The "KSDE" update was already NCES Common Core of Data through the Urban Institute Education Data API, so `fetch_ksde.fetch_ksde_grades` and its helpers now take `state_fips` (Kansas keeps `ksde_grades.parquet`; other states cache as `ccd_grades_s{state}.parquet`; directory county codes from another state are dropped). `run_forecast.py` applies the single-grade update for any state; the grade-group trend file stays Kansas-only. Missouri: 566 CCD districts; ratios applied 336, clipped 8 (e.g. Sullivan, raw 0.32), kept ACS 1. After the refactor, `run_forecast.py --state 20 --ksde --no-sectors` reproduced Kansas forecasts byte for byte.
Outputs changed: Missouri `projections_s29`, `county_summary_s29`, `state_projection_s29`, new `ksde_youth_adjustment_s29`; `run_forecast.py --state 29 --ksde --ssa --laus --no-sectors` also regenerated `acs_combined_s29` (schema v3, identical populations), `participation_s29` and `projections_effective_s29` in the current method so Missouri's legacy files stay consistent with its new forecast (Kansas legacy files were restored, as before, since the adopted release carries Kansas's current method). LAUS and SSA inputs were value-identical and restored. Missouri statewide working age 2035 -3.57% -> -3.62%; metro counties shift by up to 1.9 points (Caldwell -6.5% -> -8.4%).
Validation:     pass (209 tests incl. state-parameter and forecast-run-mismatch tests; `validate_outputs.py --pressure` with preview; runtime check: metro panel on Johnson, Linn, Wyandotte, hidden on Sedgwick, Greeley in both modes). Every non-metro release table is identical to `20261110T200509_c512f8b3`; observed metro rows unchanged.
Notes:          Metro working-age residents (18-64), sum of county medians: 1,351,726 (2026) -> 1,394,534 (2035), +3.2%; Kansas counties +4.5%, Missouri counties +2.2%. The metro builder refuses forecasts whose seed or base year differ between states.

## [2026-11-12] oews | remaining Kansas pay areas adopted locally
Vintage before: release `20261110T202805_ec5cdfee`; Wichita four-SOC sample plus Kansas City inventory.
Vintage after: release `20261112T154042_8f2556d5`; all eight May 2025 Kansas OEWS pay areas, all 105 counties mapped once. Rollback: `20261110T202805_ec5cdfee`.
Checked: BLS May 2025 definitions (https://www.bls.gov/oes/current/msa_def.htm), OEWS area registry (https://download.bls.gov/pub/time.series/oe/oe.area), and live API all-occupation employment probes. Added Topeka 45820, Lawrence 29940, Manhattan 31740, St. Joseph 41140, Joplin 27900 and Kansas nonmetro 2000006. The single nonmetro area covers 85 counties and uses type M, not national N.
Outputs changed: added OEWS observations from `data/pressure_sources/2026-11-12-oews-kansas`; registries, county crosswalk, captions, source provenance and resumable per-batch staging. Published median-wage counts: Topeka 334, Lawrence 231, Manhattan 236, St. Joseph 233, Joplin 284, nonmetro 486. Same 776-candidate KS/MO state SOC universe as the Kansas City workflow. Unreported/suppressed values stay unavailable.
Validation: 213 tests passed; 12 Streamlit runtime checks across six counties in County Brief and Workforce Outlook; adopted pressure validator passed. Non-OEWS observations and 13 other release tables have unchanged values/schema, existing Wichita/KC observations unchanged, and 141 original output files retain their hashes. Forecasts not rerun.
Notes: Wichita remains a four-SOC sample. Bistate pay includes Missouri counties; area estimates are not county pay. The metadata-corrected release has the same table values/schema as preview `20261112T153853_8dea1cff`; Parquet serialization hashes can differ. No commit, push or hosted deployment. Full report: vault `raw/output/kansas-workforce-dashboard-oews-2026-11-12/implementation-report.md`.

## [2026-11-12] oews | Wichita detailed inventory adopted locally
Vintage before: release `20261112T154042_8f2556d5`, Wichita four-SOC sample.
Vintage after: local release `20261112T193557_923d1ce9`; rollback `20261112T154042_8f2556d5`. May 2025 vintage unchanged.
Checked: held official all_data_M_2025.xlsx, source SHA-256 bf8e6ff5072a5b37e053d1d47220a73164168d2ed2a5fd22336abfd4761fa429; vault preprocess produced a full streaming profile. Exact AREA 48620 slice retains 508 rows and all 32 columns; adapter selects 485 detailed occupations plus All occupations at cross-industry/all covered ownership. BLS catalog: https://www.bls.gov/oes/tables.htm.
Outputs changed: Wichita normalized observations expanded to 1,458 rows; 480 published median annual wages. Full CSV supersedes the sample without duplication; old sample-only source folders still load. Lower-bound and hourly-only wage explanations are visible; unavailable values stay blank and median pay has no inherited mean-wage RSE.
Validation: 216 tests; 16 Streamlit runtime checks across four counties/two views; adopted pressure validator passes. Original sample's 12 values match. Non-Wichita observations/13 other tables unchanged in values/types; 141 original output files keep their hashes. No forecast rerun.
Notes: Uses the existing May 2025 workbook, not a new publication. Source bundle data/pressure_sources/2026-11-12-oews-wichita. Expansion not committed, pushed or deployed. Full report in vault raw/output/wichita-oews-inventory-2026-11-12/implementation-report.md.

## [2026-11-12] verification | Wichita inventory published and hosted checks passed
Dashboard commit 0df157f pushed to feat/cognitive-layer and master; vault publication documentation commit 94b673e pushed. Chris restarted the hosted app. Data tab reports adopted release 20261112T193557_923d1ce9. Sedgwick County Brief visibly offers 486 occupations and published-inventory scope. Registered Nurses median/mean 76540/77800; Software Developers 105980/107440; Aircraft Mechanics median 65640. Anesthesiologists retain the annual lower-bound explanation and Musicians retain hourly-only/no-annualization treatment. Workforce Outlook Registered Nurses median 76540 also verified. Hosted checks cover Sedgwick in both views; the 16 prior local checks cover all four member counties. Validated release inventory has 480 published medians. No source or forecast rerun. Evidence retained in the vault's raw/output/wichita-oews-inventory-2026-11-12/hosted-verification.json and hosted-nurse-pay.jpg.

## [2026-11-12] ui | Map extent, card reflow and narrative navigation fixed locally
The map's original Albers USA view did not frame Kansas usefully. Mercator now uses explicit bounds derived from county geometry, with the same view on initial load, Reset and resize; title dates/basis wrap to two lines. Shared scoped metric grids replace compressed fixed-count metric rows. Narrative and Explorer tab identities are separate, preventing stale Population/Data selection on narrative entry. No observation, forecast, crosswalk or release-pointer rebuild; adopted release stays 20261112T193557_923d1ce9. Validation: 222 tests, eight AppTest checks, eleven browser checks across 1440/1280 desktop, 768 tablet and 390/360 phone widths, plus output validation. County values and all 105 map shapes retained. Changes remain local/uncommitted/unpublished. Remaining visual findings and hosted publication/retest are separate. Evidence: maintainer vault raw/output/kansas-dashboard-visual-fixes-2026-11-12/implementation-report.md.

## [2026-11-12] ui | First-open map correction after hosted review
Initial UI commit e989897 was pushed to working/deployment branches. Hosted card and narrative checks passed, but a fresh session still initialized the map too small until Reset. Population now mounts the map only while selected, using st.tabs state tracking (on_change=rerun), so geo sizing occurs in a visible panel. Fresh local and repeated entry show all 105 counties at the intended extent without Reset. Six map regression tests and all eight AppTest checks pass again. Adopted data release remains 20261112T193557_923d1ce9. Hosted verification pending publication of this correction.

## [2026-11-12] ui | Self-contained county map renderer
Hosted first-open geometry remained inconsistent with the native Streamlit renderer after visible-tab mounting, selected-panel initialization, explicit chart identity and projection initialization. The county map now embeds the figure with its bundled Plotly JavaScript in a responsive st.iframe; no external JavaScript CDN is needed. Native data/hover/zoom/Reset and all 105 county shapes are retained. The map mounts only in the selected Population panel. This adds a bundled renderer payload when the map opens. Local first-open checks pass; hosted acceptance pending publication. Data release remains unchanged.

## [2026-11-12] verification | Hosted V01-V03 UI fixes accepted
Code through cf3051a pushed to feat/cognitive-layer and master. Fifteen hosted checks pass at 1440x900, 1280x800, 768x1024, 390x844 and 360x800. Self-contained Plotly map opens correctly in fresh desktop/phone sessions without Reset, retains all 105 counties, hover, Reset and responsive extent. Population cards reflow 4/3/1 columns across widths; Greeley unavailable values stay intact at 768 with sidebar open. Desktop Population/Data and phone Population mode transitions select Executive Narrative. Data tab retains release 20261112T193557_923d1ce9. Final 222 tests, eight AppTest checks, four tab lifecycle checks and output validation pass. Viewport override reset. Exact upstream native geo initialization cause remains unverified; bundled runtime adds payload when the map opens. V04-V06/U01 remain open. This is responsive viewport verification, not physical-device certification.

## [2026-11-12] ui | Contrast, wrapping headings and occupation context fixed locally
V04-V06: explicit card text colors; shared wrapping page headings instead of clipped SVG titles; SOC-first selectors and complete selected occupation/SOC context for OEWS pay, regional projections and Outlook training. Data release remains 20261112T193557_923d1ce9, with no observations, forecasts, crosswalk or pointer rebuild. Validation: 222 tests, eight AppTest checks, four tab lifecycle checks, alternate-directory import, adopted validator and 18 browser checks across four desktop/phone sizes and Dark/Light themes. Existing map and 486-option Wichita inventory retained. Chart-only PNG exports omit page headings. No commit/push/hosted rollout. U01 remains open.

## [2026-11-12] verification | Hosted readability fixes accepted after owner restart
Code e91b22f pushed to feat/cognitive-layer and master; initial vault publication notes 75d33da pushed. Chris restarted the app after an initial Cloud startup failure. Nineteen hosted checks pass at four desktop/phone sizes and Dark/Light themes: contrast, full Population/sector/2042 titles, full selected title/SOC for all three occupation contexts, retained 486-option Wichita inventory, 105-shape map and narrative navigation. Hosted Data retains release 20261112T193557_923d1ce9. No source/model changes. System theme and viewport restored. Prior 222 tests, eight runtime checks, four tab lifecycle checks and adopted validator apply to unchanged code. U01, physical-device/full accessibility certification and chart-only PNG title formatting remain separate limitations.

## [2026-11-17] cohort-model | Migration estimator and model ranges revised (not adopted)
Vintage before: projections_s20 / state_projection_s20 / county_summary_s20 from the 2026-11-10 run.
Vintage after:  unchanged. Code only, on branch fix/cohort-migration-uncertainty; no output regenerated.
Finding: run_all_counties passed history without age cohorts, so every county used the legacy aggregate rule (growth + 0.3%), from the single 2015->2019 pair, with the 0.5% floor as its only spread and counties simulated independently. Backtest 2019 base -> 2024: median county error 4.6%, 80% band held 21% of counties.
Change: age-structured residual over the non-overlapping chain 2015 -> 2019 -> 2024; state-pooled shrinkage fitted by maximum likelihood; ranges add long-run rate uncertainty, a shared statewide shift, annual shocks and baseline sampling error. Bands relabelled "model range"; the app's migration and range text follows the forecast on file, so it describes the old method until outputs are regenerated. Method, sensitivity and limits: docs/cohort-migration-model.md.
Checked: 240 tests pass (12 in tests/test_migration_model.py). scripts/backtest_cohort_migration.py: Kansas median county error 2.8%, 80% range holds 75%; CO/MO/NE/OK 59-69%; 66% over all 454 counties. The backtest runs single-period default settings; with the production spreads Kansas coverage is about 68%. Independent review 2026-11-17 re-derived the estimator and reproduced the figures; no arithmetic or indexing defect. It found small-county rates depend on two structural choices (see the doc): Morton -1.27%/yr as coded against -0.56% under a better-fitting alternative.
Effect if regenerated (same inputs and seed): Kansas 2035 median 1,724,635 -> 1,731,277; P10-P90 1.711M-1.739M -> 1.673M-1.788M; counties down >10% 62 -> 18; largest county decline -45.1% -> -22.6%; Wichita MSA 386,927 -> 386,053.
Needs a human decision to regenerate outputs and adopt a release. Sector forecasts were not changed and carry separate findings.

## [2026-11-17] cohort-model | Kansas forecast regenerated on the fix branch for review (not adopted)
Vintage before: projections_s20 / state_projection_s20 / county_summary_s20 from the 2026-11-10 run (adopted model).
Vintage after:  same three files regenerated with the revised model on branch fix/cohort-migration-uncertainty only. Seed 20260424, 2,000 draws, 2026-2035.
Checked: inputs are the committed acs_combined_s20 plus the cached single-grade youth update; running the previous model on them reproduces the adopted projections exactly (max difference 0 on every percentile), so the comparison is like for like. scripts/validate_outputs.py --state 20 passes; 240 tests pass.
Preview release: 20261117T214752_1e1cf231 staged with build_county_pressure.py from evidence folder 2026-11-12-oews-wichita (all 354 input hashes match the adopted manifest). Not adopted; the pointer still names 20261112T193557_923d1ce9. Twelve of fourteen tables are identical to the adopted release. Changed: projections_effective_s20 (follows the population forecast) and 15 Kansas rows of pressure_kc_metro. Preview with WORKFORCE_PRESSURE_PREVIEW_RELEASE=20261117T214752_1e1cf231.
Effect: Kansas 2035 median 1,724,635 -> 1,731,277 (-1.29% -> -0.91%); P10-P90 1.711M-1.739M -> 1.673M-1.788M; counties declining 92 -> 91; down >10% 62 -> 18; 62 counties move more than 5 points and 13 change direction.
Not rebuilt: sector projections are retained from the adopted release, so the 209 population-proxy county-sectors still use the old population shares. Missouri's forecast is unchanged, so the Kansas City metro panel mixes revised Kansas counties with old-model Missouri counties. Other states' outputs are unchanged.
Needs a human decision to adopt.

## [2026-11-17] cohort-model | Kansas sector table and Missouri forecast rebuilt on the revised population (not adopted)
Vintage before: Kansas sector tables carried unchanged since release 20261020T215651_b4a47fdc; Missouri projections_s29 / state_projection_s29 / county_summary_s29 / projections_effective_s29 from the 2026-11-10 run.
Vintage after:  on branch fix/cohort-migration-uncertainty only. Missouri's four tables regenerated with the revised model (seed 20260424, 2,000 draws). Kansas sector tables rebuilt with demand_pressure.recompute_sector_from_cache from the QCEW 2015-2025 cache and supplied as a reviewed correction.
Finding: the adopted Kansas county sector table was built on the September population forecast (commit 9d29cdc), not the one adopted on 2026-11-08. Current code and cache reproduce it exactly with the September population and differ on 228 county-sectors with the 2026-11-08 one. Those 228 take their county share from projected working-age population (209 with no local observations, 19 with too few). The statewide sector table does not depend on population and is unchanged.
Checked: the previous cohort model on Missouri's offline inputs (acs_combined_s29 plus cached CCD grades) reproduces the stored Missouri forecast exactly. scripts/validate_outputs.py passes for states 20 and 29; 240 tests pass; headless app render shows no errors for Kansas (three modes) and Missouri.
Preview release: 20261117T221214_8929b5f9, staged with --correction-dir from evidence folder 2026-11-12-oews-wichita; it supersedes preview 20261117T214752_1e1cf231. Not adopted; the pointer still names 20261112T193557_923d1ce9. Against the adopted release, eleven of fourteen tables are identical; changed are projections_effective_s20, sector_projections_s20 (228 county-sectors) and pressure_kc_metro (all 14 counties).
Effect, Kansas sectors: 2035 jobs change by -21.6% to +17.4% across the 228 county-sectors (median +3.2%; largest -210 and +105 jobs). County forecasts still sum 5-6% above the state forecast; the sector model itself is unchanged.
Effect, Missouri: 2035 median 3,567,902 (-3.61%) -> 3,660,085 (-1.12%); P10-P90 3.546M-3.590M -> 3.582M-3.736M; counties down >10% 55 -> 30; 45 counties move more than 5 points and 13 change direction. Missouri's fit is the least stable of the five states: annual shock sd 0.08 points, most counties keep 90% or more of their own history, and its backtest 80% range held 59%.
Effect, Kansas City metro panel (2026 -> 2035): metro +3.17% -> +3.23%; Kansas counties +4.49% -> +2.38%; Missouri counties +2.24% -> +3.83%.
Not rebuilt: Missouri's sector tables. They predate the current sector code (suppression handling) and would change for reasons unrelated to the population model: 127 county-sector baselines and 210 methods differ on a like-for-like rebuild. Colorado, Nebraska and Oklahoma are unchanged.
Needs a human decision to adopt.

## [2026-11-17] cohort-model | Colorado, Nebraska and Oklahoma forecasts rebuilt on the revised model (not adopted)
Vintage before: projections / state_projection / county_summary / projections_effective for s08, s31 and s40, last committed 2026-08-27 (512b70c).
Vintage after:  on branch fix/cohort-migration-uncertainty only. The four tables per state regenerated with the revised model (seed 20260424, 2,000 draws, 2026-2035).
Checked: the previous model on each state's committed acs_combined table reproduces its stored forecast exactly (max difference 0). These three states' stored runs applied no single-grade youth update, and none was added here, so the comparison is like for like. scripts/validate_outputs.py passes for 08, 31 and 40; 240 tests pass; headless app render shows no errors for each state.
Effect, Colorado (64 counties): 2035 median 4,185,678 (+12.62%) -> 4,088,200 (+10.00%); P10-P90 4.155M-4.217M -> 3.871M-4.332M; counties down >10% 26 -> 2; county change range -43.3..+36.5 -> -10.4..+30.5; 42 counties move more than 5 points, 18 change direction.
Effect, Nebraska (93): 2035 median 1,204,161 (+3.53%) -> 1,211,625 (+4.17%); P10-P90 1.192M-1.216M -> 1.188M-1.236M; counties down >10% 45 -> 13; range -58.2..+57.7 -> -23.2..+13.9; 60 move more than 5 points, 19 change direction.
Effect, Oklahoma (77): 2035 median 2,491,364 (+3.55%) -> 2,495,283 (+3.71%); P10-P90 2.472M-2.510M -> 2.456M-2.534M; counties down >10% 26 -> 14; range -29.1..+31.0 -> -16.8..+33.5; 17 move more than 5 points, 7 change direction.
Fit by state (points per year): Colorado statewide +1.45 (sd 0.45), persistent county sd 1.04, annual shock 0.54, share of own history kept 0.22-0.95; Nebraska +0.51 (0.14), 0.67, 0.26, 0.15-0.97; Oklahoma +0.51 (0.07), 1.04, 0.57, 0.65-0.95. Backtest 80% range held 69% (Colorado), 62% (Nebraska) and 65% (Oklahoma); Colorado's 2024 state total fell outside its 80% range.
App: the methodology text now reads each state's own range of shares kept; it previously quoted the Kansas figures for every state.
Not rebuilt: these states' participation tables still use the retired disability-subtracted formula, so projections_effective keeps that basis and the app continues to hide participation for them. Their sector tables predate the current sector code (610, 890 and 810 county-sector baseline rows differ on a like-for-like rebuild) and were left alone. No youth update was added.
Needs a human decision to adopt.

## [2026-11-17] sectors, participation | Missouri, Colorado, Nebraska and Oklahoma tables rebuilt on current code and the revised population (not adopted)
Vintage before: sector_projections / state_sector_projection for s29, s08, s31, s40 built by sector code that predates the 2026-11-08 suppression handling; participation for s08, s31, s40 on the retired disability-subtracted formula.
Vintage after:  on branch fix/cohort-migration-uncertainty only. Sector tables rebuilt with the current sector model from the QCEW 2015-2025 cache and the revised population; state_total_projection rebuilt and identical for all four states. Participation for s08, s31, s40 rebuilt with build_participation_table from the stored ACS, SSA and LAUS tables, and projections_effective rebuilt from it.
Checked: current participation code on stored inputs reproduces Missouri's stored table and the Kansas release copy exactly, so Missouri's participation was not touched. Sector tables pass the release checks (finite, non-negative, bands ordered, one row per county-sector-year). scripts/validate_outputs.py passes for 08, 20, 29, 31 and 40; 240 tests pass; headless app render shows no errors for all five states.
Finding: the stored sector tables for these four states were built from partial sums. Where BLS withheld one component of a sector, the old code added the remaining components and showed the result as the sector. Missouri's statewide 2025 Skilled Trades baseline of 91,108 was utilities plus other services, with construction (146,623 in 2024) left out. Partial baselines withdrawn: Missouri 127 of 403, Colorado 61 of 225, Nebraska 89 of 261, Oklahoma 81 of 265. No baseline value changed otherwise and none was added.
Effect, state level: Missouri Skilled Trades 2035 132,639 -> 276,470 and IT/Computer Services 191,817 -> 241,833, both now fitted on 2015-2024 because BLS withheld NAICS 23 and 51 statewide for 2025; Nebraska Skilled Trades 111,728 -> 111,003 (NAICS 22 withheld for 2025). Colorado and Oklahoma state tables are unchanged.
Effect, county level (county-sectors changed by newer code and data / further changed by the population): Missouri 261 / 172 of 575; Colorado 90 / 74 of 320; Nebraska 156 / 221 of 465; Oklahoma 131 / 113 of 385. Among withdrawn baselines the forecast rose in 317 of 358 cases, as expected when a partial sum is replaced by complete years.
Effect, participation (2024 baseline, share of working-age residents): Colorado 2,948,815 -> 2,974,729 (79.3% -> 80.0%); Nebraska 927,346 -> 953,154 (79.7% -> 81.9%); Oklahoma 1,689,547 -> 1,754,986 (70.2% -> 72.9%). The app now shows the participation panel for these states.
App: the statewide sector totals card added every sector's projection but only the baselines that exist, which would have shown Missouri with about 590,000 "net new jobs". A sector without a baseline is now left out of both totals and named in a caption. Kansas is unchanged (720,721 -> 773,353).
Limits: the sector model itself is unchanged and still extrapolates county trends freely (Logan County, Oklahoma IT: 800 jobs in 2025 to 12,217 in 2035). County-sectors with no usable local data take a population share of the state forecast and can be far from reality. The 2025 statewide suppression for Missouri and Nebraska is as recorded in the cached BLS files and was not re-fetched.
Needs a human decision to adopt.

## [2026-11-17] release | Revised working-age forecast adopted; release 20261117T221214_8929b5f9
Decision: Chris, in session on 2026-11-17: adopt the preview release, then publish to main and master and bring the working branch level.
Vintage before: adopted release 20261112T193557_923d1ce9 with the 2026-11-10 population forecast.
Vintage after:  adopted release 20261117T221214_8929b5f9; rollback target 20261112T193557_923d1ce9. Population forecast, Missouri, Colorado, Nebraska and Oklahoma tables as recorded in the four entries above.
Checked: adopt_release re-hashed and re-validated all fourteen tables and confirmed the active release matched the staged manifest's previous release. scripts/validate_outputs.py --state 20 --pressure passes; 240 tests pass; headless app render shows no errors in Workforce Outlook, County Brief and Full Explorer and reports the new release.
Changed for a Kansas viewer: working-age forecast and ranges (now labelled model ranges), participating residents, 228 population-share county-sector forecasts, the Kansas City metro panel, and the methodology text. Kansas 2035 median 1,724,635 -> 1,731,277; counties down more than 10%: 62 -> 18.
Known limits carried into this release: small-county rates depend on two modeling choices that two historical periods cannot settle; the 80% range held about three in four Kansas counties in the backtest and fewer elsewhere; the sector model is unchanged. See docs/cohort-migration-model.md.
Pending: hosted verification after publication and app restart.

## [2026-11-18] cohort-model | Youth update and refined ranges for Colorado, Missouri, Nebraska and Oklahoma (Kansas unchanged)
Vintage before: projections / state_projection / county_summary / projections_effective / participation / sector_projections / state_total_projection for s08, s29, s31, s40 as published at 4ad9b90; acs_combined with vintages 2015, 2019, 2021, 2024 (no margins for s08, s31, s40); no youth update for s08, s31, s40.
Vintage after:  on branch fix/neighbour-state-caveats only, working tree, nothing committed. Same tables regenerated (seed 20260424, 2,000 draws, 2026-2035); acs_combined gains the 2005-2009 vintage, published margins and working_age_survey_cv; new ksde_youth_adjustment_s08 / s31 / s40. Kansas files and release 20261117T221214_8929b5f9 are byte-identical.
Checked first: the 2026-11-17 estimator on offline inputs reproduced every stored forecast for 20, 29, 08, 31, 40 exactly (max difference 0); current code reproduced the stored sector and participation tables for the four states (all numeric values equal). Baseline backtest and 240 tests matched the record.
Sources: NCES Common Core of Data through the Urban Institute Education Data API (district and school enrollment by grade, district and school directories, collection years 2022 and 2024), fetched 2026-11-18. K-12 state totals match NCES exactly: fall 2022 Digest table 203.40 (https://nces.ed.gov/programs/digest/d23/tables/dt23_203.40.asp) and fall 2024 CCD state membership file (https://nces.ed.gov/ccd/Data/zip/ccd_sea_052_2425_l_1a_073025.zip): Colorado 838,666 / 833,228; Nebraska 309,723 / 311,047; Oklahoma 663,461 / 660,639. Nebraska and Oklahoma agency counts agree (Oklahoma within 25); Colorado's own October count is 12,393 and 15,976 higher and the reason is not verified. ACS 5-year 2005-2009 (B01001, B23001 and margins) from api.census.gov with the project key; refetched 2015, 2019, 2021, 2024 for s08, s31, s40 with margins, populations identical to the stored tables (max difference 0).
Change, youth: Colorado, Nebraska and Oklahoma get the single-grade ratio update. All four states leave out schools NCES classes as fully virtual (Colorado 48, Missouri 10, Nebraska 4, Oklahoma 18), because CCD counts a statewide online school in its district office's county. Found on Colorado: Colorado Connections Academy at Durango (964 students in 2022, closed by 2024) cut La Plata County's enrollment 18% and the 0.85 floor would have removed 15% of its youth. Missouri: Jefferson County loses about 2,550 phantom youth (Missouri Virtual Academy), Boone 1,500, Greene 1,350, Pulaski 940. Ratios applied / clipped / kept ACS: Colorado 157 / 8 / 27; Missouri 339 / 4 / 2; Nebraska 210 / 3 / 66; Oklahoma 226 / 4 / 1.
Change, youth, district breaks: a district present in only one of the two CCD district files is left out of both years where such districts hold a tenth or more of the county's enrollment (fetch_ksde.find_district_breaks, DISTRICT_BREAK_SHARE 0.10). Found after the first commit of this work (0d806d5) and fixed before anything was pushed. Three counties: Sullivan, Missouri (Milan C-2, 628 students in 2022, is missing from the 2024 district file; the county's enrollment fell from 954 to 300 and all three youth bands sat at the 0.85 floor; this error was already live in the 2026-11-17 Missouri table), and Clay and Nuckolls, Nebraska (South Central Nebraska Unified 5, 618 students counted in Clay County, became Sandy Creek in Clay and Lawrence-Nelson in Nuckolls; Clay's bands sat at the floor and two of Nuckolls's at the 1.15 cap). After: Sullivan ratios 0.94, 0.94 and ACS kept; Clay 0.89, 0.97, 0.93; Nuckolls 1.14, 0.99 and ACS kept. 2035 working-age change: Sullivan -14.5% -> -12.3%; Clay -8.7% -> -6.6%; Nuckolls -13.1% -> -14.5%. No other county in the four states changes; Colorado and Oklahoma tables are byte-identical to 0d806d5. Smaller openings and closings (charters in Tulsa, Oklahoma and St. Louis; Holt County, Missouri at 9%) stay in the count. The threshold is a judgment and Holt County is unverified.
Change, ranges: forecast_settings.py lists the four states. They add the 2005-2009 vintage (chain 2009 -> 2015 -> 2019 -> 2024) and use cohort_model.fit_refined_migration_model: survey error from published margins, size-related volatility that does not reverse, and a mean tilted by county size around the population-weighted statewide rate. Method and limits: docs/cohort-migration-model.md, last section.
Backtest (median county error / 80% holds), 2019 -> 2024: Colorado 4.54 / 68.8 -> 3.45 / 76.6; Missouri 3.37 / 59.1 -> 3.34 / 54.8; Nebraska 3.13 / 62.4 -> 3.28 / 68.8; Oklahoma 3.46 / 64.9 -> 3.46 / 68.8. Colorado's 2024 state total is now inside its range. New window 2015 -> 2019, after: Colorado 3.40 / 70.3; Missouri 1.75 / 91.3; Nebraska 1.90 / 87.1; Oklahoma 2.62 / 92.2. Kansas unchanged at 2.76 / 75.2.
Effect, 2035 statewide median: Colorado 4,088,200 (+10.00%) -> 4,060,415 (+9.25%); Missouri 3,660,085 (-1.12%) -> 3,635,658 (-1.78%); Nebraska 1,211,625 (+4.17%) -> 1,220,239 (+4.91%); Oklahoma 2,495,283 (+3.71%) -> 2,535,106 (+5.37%). P10-P90: Colorado 3.871M-4.332M -> 3.896M-4.229M; Missouri 3.582M-3.736M -> 3.555M-3.719M; Nebraska 1.188M-1.236M -> 1.190M-1.253M; Oklahoma 2.456M-2.534M -> 2.426M-2.643M. Counties moving more than 5 points / changing direction: Colorado 29 / 19; Missouri 30 / 12; Nebraska 19 / 13; Oklahoma 12 / 7. The added vintage accounts for most of each state's move; the youth update moves state totals by under 0.2 points.
Dependent tables: participation and projections_effective rebuilt with unchanged code from the new ACS table, stored SSA and LAUS; sector_projections and state_total_projection rebuilt with the unchanged sector model from the QCEW 2015-2025 cache and the new population. state_sector_projection is byte-identical for all four. Participation tables now carry a 2009 row per county.
App: methodology text for these states describes the refined estimator and both backtests; the header and source table show 2009-2024; the CCD row no longer says Kansas only. Kansas text unchanged.
Validation: 255 tests pass, 1 skipped (15 new in tests/test_refined_forecast.py); scripts/validate_outputs.py passes for 08, 20, 29, 31, 40; headless app render shows no errors for Colorado, Missouri, Nebraska and Oklahoma in every industry focus, and for Kansas in all four dashboard modes.
Not done: Kansas. The same settings would move its 2035 median 1,731,277 -> 1,743,167 and 11 counties by more than 5 points (largest 11.8); leaving out virtual schools alone moves 25 county age bands. Decision, 2026-11-18 (Chris, relayed through the dashboard review session): "Let's leave Kansas as adopted then"; Kansas keeps its settings and release 20261117T221214_8929b5f9. One setting at a time the move would have been -641 (virtual schools), +12,728 (2005-2009 vintage; statewide rate used +0.16% -> +0.25% a year) and -197 (refined estimator). Applying the virtual-school exclusion to Kansas alone is still open. The Kansas City metro panel in the adopted release still holds the 2026-11-17 Missouri forecast, so it will differ from Missouri's own page until a new release is built.
Still unreliable: Missouri's ranges (55% held across the 2020 re-base); every state's ranges in a re-base window (55-77%); small-county ranges in Colorado (up to +/-40% by 2035); the sector model is unchanged. Review files: vault raw/output/neighbour-state-forecast-caveats-2026-11-18/.
Publication: Chris's instruction, 2026-11-18, relayed through the dashboard review session: "Publish the four states and push to master and main". Branches named: main and master only; feat/cognitive-layer was not named and is left behind. Kansas: decided, stays as adopted.
Known at publication, and accepted:
- No independent review. This work was checked by the session that did it (reproduction, tests, validator, headless render) and by nobody else. That same session found the district-break errors above after its first commit; Chris's instruction on seeing them, typed in the session: "Fix the three county errors and then push to main and master".
- Missouri's ranges got worse on the main backtest. From the 2015-2019 ACS to the 2020-2024 ACS the 80% range held 59.1% of counties before and 54.8% after, against 80% intended. Missouri's county ranges should not be read as 80% ranges.
- The Kansas City metro panel disagrees with Missouri's own page. The adopted Kansas release 20261117T221214_8929b5f9 still holds the 2026-11-17 Missouri forecast for the Missouri counties in that panel; Missouri's page now shows the revised forecast. They will differ until a new Kansas release is built.

## [2026-11-25] KDOL labor force | blocked
Vintage before: monthly through 2026-07 (labforce__99999999.xlsx, downloaded 2026-09-15 13:17);
                kdol_labforce_county_recent_s20.parquet window 2024-08..2026-07, 105 counties,
                24 months, 2,520 rows (max of Periodyear*100+month = 202607)
Vintage after:  unchanged — monthly through 2026-07
Checked:        `refresh_dashboard.py --sources none --dry-run` reports
                "KDOL labor force: STALE 71d (kdol_cache/labforce__99999999.xlsx)" — the
                newest labforce__* export is the 2026-09-15 one; no new file has landed.
                Expected publications by the 3rd-Friday cadence in the release calendar:
                Aug 2026 data on 2026-09-18, Sep on 2026-10-16, Oct on 2026-11-20. Not
                read off KDOL's own release page in this run (dol.ks.gov 403s to the
                fetch tool; the KLIC report needs an interactive session). Indirect
                corroboration from this log: the 2026-11-10 KC metro entry already
                carries September 2026 LAUS labor force figures.
Outputs changed: none — parser not run. `git status --short` shows only the pre-existing
                untracked data/pressure_releases/20261112T153853_8dea1cff/, not from this run.
Validation:     n/a (no refresh attempted)
Notes:          **THREE monthly vintages behind** (Aug, Sep, Oct 2026 unadopted), matching
                the drift this layer showed before the 40-day window existed. The window
                did its job this time — the file has read STALE since ~2026-10-25.
                Chris needs to re-export the LAUS labor force report from
                https://klic.dol.ks.gov/ into data/kdol_cache/ as labforce__*.xls or .xlsx
                (either format; do not rename the extension), then re-run this routine.
                The re-export should end at 2026-10; if it ends earlier, KDOL's schedule
                has slipped and the expected-date list above needs a [VERIFY].
                No benchmark-revision signal — the next annual revision is expected
                spring 2027.

## [2026-11-25] lodes | blocked
Vintage before: 2015–2023 (lodes_s20.parquet years 2015…2023; commute_snapshot_s20.parquet
                year 2023; data/lodes_cache holds ks_od_{main,aux}_JT00_2015…2023 and
                county_v2_20_*_2015…2023, plus the 2023 JT01 resident-outbound files)
Vintage after:  unchanged — 2015–2023
Checked:        **LODES 2024 is published, in format version 8.5.** Direct requests to
                lehd.ces.census.gov/data/lodes/LODES8/{st}/od/{st}_od_main_JT00_2024.csv.gz
                returned 200 for all five bloc states (KS, CO, MO, NE, OK). The KS file is a
                real gzip (application/x-gzip, 6,656,389 bytes, Last-Modified 2026-10-14),
                and the KS od/ directory listing shows main+aux 2024. Version: the LEHD
                data page's citation example reads "LODES, 8.5", and the data/lodes/
                directory lists LODESTechDoc8.5.pdf dated 2026-10-28 (after 8.4 on
                2025-12-03). The 2026-09-02 probe found 2024 at 404, so it published
                between then and mid-October.
Outputs changed: none. Cache NOT cleared, pipeline not run. `git status --short` shows only
                the pre-existing untracked data/pressure_releases/20261112T153853_8dea1cff/
                plus this log edit.
Validation:     n/a — no refresh attempted.
Notes:          **STEP 2 cannot adopt 2024. A code change is needed first.** fetch_lodes.py:15
                hardcodes `LODES_YEARS = list(range(2015, 2024))`, and run_forecast.py:250
                calls fetch_lodes() without `years`. So `refresh_dashboard.py --sources
                lodes --states bloc` would clear data/lodes_cache, re-download 2015–2023 for
                five states (the most expensive bulk pull in the pipeline) and change
                nothing. That is the same frozen-year-list defect CBP hit on 2026-08-27 and
                scripts/audit_cache_freshness.py flagged on 2026-09-02. Following the CBP
                precedent, I left the cache alone and did not run the refresh.

                REQUIRED HUMAN ACTION:
                  1. fetch_lodes.py:15 → `range(2015, 2025)`, or better, a computed default
                     with a 404 tolerance for the newest year only, as QCEW and JOLTS now
                     have.
                  2. **Check the 8.5 layout first.** A new LODES version can change columns
                     or geography. Before refreshing, compare the 8.5 tech doc
                     (LODESTechDoc8.5.pdf) with 8.4, and check that one 2024 KS OD file
                     has the expected header (w_geocode, h_geocode, S000…, createdate).
                  3. Then `python refresh_dashboard.py --sources lodes --states bloc`.
                  4. The adopted pressure release keeps the 2023 resident-outbound flows
                     (scripts/stage_lodes_outbound.py --year 2023). Advancing those to 2024
                     is a separate staging step. Also check Alaska/Michigan 2024 coverage,
                     since both were missing for 2023.
                Expect the commute snapshot year to move 2023 → 2024 in all five states.
                That is a visible change on the public dashboard, so a human should review
                it.

                Calendar row 7 ("2024 returns 404") is now out of date. I did not edit it,
                because it is the routines' shared reference.

## [2026-11-30] release | Kansas City metro panel rebuilt on the published Missouri forecast; release 20261130T222240_ccacf6e7
Decision: Chris, in session on 2026-11-30, asked whether to adopt the staged release and publish to feat/cognitive-layer, main and master: "Adopt and publish (Recommended)".
Vintage before: adopted release 20261117T221214_8929b5f9. Its Kansas City metro panel held the 2026-11-17 Missouri forecast, so the panel and the metro area page disagreed (Missouri side, 2035 median: 826,039 against 795,758).
Vintage after:  adopted release 20261130T222240_ccacf6e7; rollback target 20261117T221214_8929b5f9. Built with build_county_pressure.py from the same evidence folder (2026-11-12-oews-wichita), no correction directory, no forecast rerun.
Changed: pressure_kc_metro.parquet only. 27 values differ, all cohort_forecast rows for the nine Missouri counties (18 medians for 2026 and 2035, 9 percent changes). Missouri side 2026: 795,560 -> 789,204; 2035: 826,039 -> 795,758. Kansas side unchanged (555,864 and 569,090). The other thirteen tables hash the same as the previous release.
Checked: every panel forecast row now equals the p50 in projections_s20.parquet and projections_s29.parquet; adopt_release re-hashed and re-validated all fourteen tables and confirmed the active release matched the staged manifest's previous release; scripts/validate_outputs.py --state 20 --pressure passes; scripts/build_metro_ranges.py --check 20 29 08 31 40 reproduces all five county tables and the stored ranges (31 areas, 3 across state lines).
Also on 2026-11-30: 18 untracked June 2026 benchmark tables for Alabama, Hawaii and Minnesota were moved from data/outputs to data/outputs_parked/2026-06-partial-states/ (ignored by git). They made 25 metro tests fail on this machine only, because the tests and the app treat any projections_s*.parquet as a state on file. Nothing was deleted.
Closes: decision 4 of the 2026-11-18 neighbour-state entry (the panel disagreeing with Missouri's own page).
Pending: hosted verification after publication.

## [2026-11-30] verification | Release 20261130T222240_ccacf6e7 confirmed on the hosted app
Commit 06a8189 on feat/cognitive-layer, main and master. Hosted app read about 25 minutes after the push, Workforce Outlook, Johnson County, "Kansas City metro, both states": metro working-age residents 2026 to 2035 read 1,345,069 -> 1,364,847 (+1.5%), Kansas counties +2.4%, Missouri counties +0.8%. That matches the release (555,864 + 789,204 and 569,090 + 795,758) and the metro area page's +1.5%. Before the push the hosted metro area page for Kansas City showed the whole-area 2035 range 1,318,314 to 1,415,564, as documented in docs/metro-areas.md. Not checked on the hosted app: phone widths, the other four cross-state or Kansas City member counties, CSV download.

## [2026-11-30] dashboard | One county across modes; visible name changed (branch fix/county-selection-and-name, not published)
Decisions: Chris, in session on 2026-11-30: "Keep one county (Recommended)" for review finding U01, and "Rename visible text (Recommended)" for the name he gave on 2026-11-28.
Changed: the county selector is keyed per state and remembers the last county shown, so entering Full Explorer no longer replaces the chosen county with the largest one (commit e4f29d5, tests/test_county_selection.py, five cases of which four fail on the previous code). Browser tab title, README and build-document headings and the refresh driver's description and banner now read "WSU Tech Strategic Workforce Partnership Dashboard" (commit 913c4b4). Repository name and hosted address unchanged.
Checked: 362 tests pass and 3 skip in a worktree without the local-only caches. No data, model or release change.
Pending: Chris's approval to publish; hosted check afterwards.

## [2026-11-30] verification | One-county selection and visible rename confirmed on the hosted app
Decision: Chris, in session on 2026-11-30: "Publish both". Commit 73e9e9e fast-forwarded to feat/cognitive-layer, main and master; he then redeployed the hosted app. Hosted read afterwards: the browser tab title is "WSU Tech Strategic Workforce Partnership Dashboard"; with Greeley County chosen in Workforce Outlook, entering Full Explorer keeps Greeley County. Not repeated on the hosted app: the other two modes, the metro area round trip, a second state, phone widths. Those cases are covered by tests/test_county_selection.py locally.

## [2026-11-30] dashboard | Four in-app titles carry the new name (not published)
Decision: Chris, in session on 2026-11-30: "Yes, rename them". The Full Explorer heading, the no-data heading and the two handoff downloads were built as "{State} Workforce Dashboard" and were missed by the first rename. They now read "WSU Tech Strategic Workforce Partnership Dashboard · {State}", from one constant, DASHBOARD_NAME, that the browser tab title also uses. tests/test_dashboard_name.py checks the source and the rendered Full Explorer heading.
Checked: 364 tests pass and 3 skip in a worktree without the local-only caches. No data, model or release change.
Pending: Chris's approval to publish; hosted check afterwards.

## [2026-12-02] JOLTS | refreshed
Vintage before: jolts.parquet newest reference month 2026-08 (4,340 rows);
                jolts_vacancy_rates.parquet complete years through 2025
Vintage after:  jolts.parquet newest reference month **2026-10** (4,402 rows; +62 =
                31 rows each for 2026-09 and 2026-10). Two months adopted in one run,
                because the 2026-11-02 fire landed a day before the September release.
                jolts_vacancy_rates.parquet content unchanged (66 rows, newest year
                2025): it is an annual table and 2026 has 10 of 12 months, so
                `complete_years()` excluded it, as logged by the run.
Checked:        WebSearch 2026-12-02 (bls.gov not fetched directly, 403). The BLS
                release page bls.gov/news.release/jolts.nr0.htm is titled "2026 M10
                Results"; October 2026 published 2026-12-01 10:00 ET as scheduled
                (openings about 7.7M, rate 4.6%). September 2026 published 2026-11-03
                (archive jolts_11032026.htm; openings 7.5M, rate 4.5%). Next release
                (Nov 2026 data) is reported as 2027-01-05 by a search summary; not
                read off the BLS schedule page directly [VERIFY].
                Ran `python refresh_dashboard.py --sources jolts --states 20`, exit 0;
                jolts_cache cleared (1 entry) and re-fetched live, 31 series 2015-2026.
Outputs changed: `git status --short` lists 28 modified data/outputs parquets. Content-
                diffed each against HEAD with pandas `.equals`:
                  - 19 identical in content (bytes only), including
                    jolts_vacancy_rates.parquet.
                  - jolts.parquet: the intended change. Besides the 62 new rows, 28 of
                    the 31 rows for 2026-08 were revised by BLS (normal one-month
                    revision); no row before 2026-08 changed.
                  - **8 per-state Kansas parquets changed in content. This is the
                    unexpected movement the routine asks to be called out:**
                    acs_combined_s20 (37 -> 171 columns), lodes_s20 (64,486 x 5 ->
                    166,488 x 10), commute_metrics_s20 and commute_snapshot_s20
                    (10 -> 16 columns), participation_s20 (18 -> 23),
                    projections_effective_s20 (29 -> 37), sector_projections_s20
                    (14 -> 18), state_sector_projection_s20 (11 -> 15, shared columns
                    unchanged). No column was dropped anywhere. Values in shared
                    columns moved too: joined on county and year,
                    projections_effective_s20 p50 differs on all 1,050 rows (mean
                    6.1%), eff_p50 on 1,049 (mean 10.5%); the statewide eff_p50 sum
                    for 2035 reads 1,358,641 against 1,286,732 in HEAD.
                Pre-existing and not touched by this run:
                docs/data-source-release-calendar.md (M) and the untracked
                data/pressure_releases/20261112T153853_8dea1cff/.
Validation:     pass. 367 unit tests passed; "Output validation passed."; "REFRESH
                COMPLETE — 1 state(s) regenerated and validated."
Notes:          **Commit only data/outputs/jolts.parquet from this run.** That is the
                whole JOLTS change. Do not use `git add -A data/`.

                The 8 Kansas files did not move because of JOLTS. My reading, not
                confirmed: the copies in HEAD were last committed on 2026-09-03
                (9d29cdc), before the November pipeline commits (8545ed9, 7f9e542,
                0d806d5: participation method, LODES coverage and outbound commuting,
                the youth update). `--sources jolts` still runs `run_forecast.py
                --all`, so this run regenerated them under the current code for
                Kansas only. Committing them would publish a changed Kansas forecast
                nobody has reviewed and leave the other four states on the older
                layout. They can be put back with `git checkout -- <file>`; I left
                them in place because the routine says not to attempt fixes. A human
                should decide whether these committed files are meant to trail the
                code, and whether the app still reads them now that pressure
                releases exist.

                The refresh driver also reported KDOL labor force as STALE 78d
                (kdol_cache/labforce__99999999.xlsx). That belongs to the
                ks-refresh-kdol-labforce routine and needs a manual KLIC export.

                NOT COMMITTED, per routine rules.

## [2026-12-02] JOLTS | review of the run above; JOLTS table committed alone
Decision: Chris, in session on 2026-12-02: "Yes, JOLTS only". Commit ee3cc86 holds jolts.parquet and the entry above. The 27 other rewritten tables were put back to their committed versions.
Reviewed by content before the restore, which answers the question the entry above left open:
  - projections_effective_s20, sector_projections_s20 and state_sector_projection_s20 came out identical to adopted release 20261130T222240_ccacf6e7, and participation_s20 matched it on every shared value (one added column, effective_labor_force_moe). The app reads these from the release folder, so the copies in data/outputs are September leftovers it does not serve. The 1,358,641 against 1,286,732 statewide difference is against those leftovers, not against anything published.
  - commute_snapshot_s20 regenerated as all jobs (JT00) where the release holds primary jobs (JT01). The app serves the release copy.
  - acs_combined_s20 (134 added margin-of-error and method columns; existing values unchanged apart from acs_lf_schema_version) and commute_metrics_s20 are not read by the app.
  - **lodes_s20 is the one that would have changed the hosted app.** The regenerated table adds the aux partition (workers who live outside Kansas): 166,488 rows against 64,486, 2023 jobs 1,408,766 against 1,248,210. The other four states' tables are main-only, and section 9 of the metro area page labels its figures "held by in-state residents". Kansas side of Kansas City would read 504,257 against 388,342 while the Missouri side stayed at 527,612; Wichita 300,232 against 292,091. The state-line warning would also disappear. No test checks this. Adopting cross-state commuting needs all five states rebuilt together and the page wording revised.
Checked: scripts/build_metro_ranges.py --check 20 29 08 31 40 reproduced every state and the three cross-state areas with the regenerated files in place; scripts/validate_outputs.py --state 20 --pressure passes after the restore.
Still open: `--sources <name>` reruns the whole Kansas forecast, so every single-source routine run rewrites these tables again. Until that changes, commit only the named source's table.

## [2026-12-02] KDOL labor force | refreshed
Vintage before: monthly through 2026-07 (labforce__99999999.xlsx, downloaded 2026-09-15);
                kdol_labforce_county_recent_s20.parquet window 2024-08..2026-07
Vintage after:  monthly through **2026-10** (labforce__99999999.csv, downloaded by Chris
                2026-12-02 09:35 from KLIC's Local Area Unemployment Statistics report).
                Recent window 2024-11..2026-10, 105 counties, 24 months, 2,520 rows.
                County table 49,875 -> 50,190 rows (+315 = 105 counties x 3 months);
                state table 1,264 -> 1,270 (+6 = adjusted and unadjusted x 3 months).
Checked:        **The export arrived as a CSV, which neither the driver nor the parser
                accepted.** The driver globbed labforce__*.xls* and would have gone on
                reporting the September workbook as the newest file; the parser tried
                the HTML reader on anything that was not a zip. The CSV has the same 23
                columns as the workbook. Both now accept it (see Code below).
                Parsed to a scratch folder first and compared with the tables on file:
                same columns and types; no row removed from the county or state table;
                the only revised values are for 2026-07 (73 county labor force values,
                largest change 184; state labor force by 235), which is the normal
                revision of the last month held. One row per area, period and
                adjustment. Labor force equals employed plus unemployed on every row
                of the recent window. Unemployment rates range 1.9 to 7.8.
                October 2026 is marked preliminary for all 105 counties and the state.
                Statewide, seasonally adjusted, 2026-10: labor force 1,547,624,
                employed 1,487,080, unemployed 60,544, rate 3.9%.
                October 2025 is empty for every county and the state, in this export
                and in the one it replaces. Not caused by this run; consistent with the
                2025-10-01 to 11-12 appropriations lapse [VERIFY against KDOL].
Outputs changed: the three kdol_labforce_*_s20.parquet tables only. The parser was run on
                its own (scripts/parse_manual_kdol_labforce.py), not through
                refresh_dashboard.py, so the forecast was not rerun and no other table
                was touched.
Code:           scripts/parse_manual_kdol_labforce.py reads a CSV export and refuses, by
                name, a file that lacks the report's columns. refresh_dashboard.py
                picks the newest export among .xls, .xlsx and .csv (named suffixes, so
                a half-written browser download is never picked).
                tests/test_kdol_labforce_formats.py covers the formats, the refusal
                and the pick. The HTML case is skipped on this machine: pandas needs
                lxml for it and the environment does not have it, so the May 2026
                HTML-as-.xls export could not be parsed here either.
Validation:     371 tests pass and 4 skip; scripts/validate_outputs.py --state 20
                --pressure passes. Run in a worktree on branch fix/kdol-labforce-csv.
Notes:          Not read off KDOL's release page: whether November 2026 is already out
                (expected by the 3rd-Friday cadence on 2026-12-18). The routine's own
                instructions and docs/data-source-release-calendar.md still say
                ".xls or .xlsx"; the calendar has an uncommitted edit in the main
                checkout, so it was left alone here.
                Not published: the hosted app shows this layer only after the branch
                is merged and pushed.

## [2026-12-02] verification | JOLTS and KDOL labor force confirmed on the hosted app
Decision: Chris, in session on 2026-12-02: "Publish". Commits ee3cc86 and 4d3aa2d pushed without force to feat/cognitive-layer, main and master at about 15:53 UTC, after 374 tests passed and 1 skipped in the main checkout. Hosted app read a few minutes later, after waking it from sleep: Full Explorer, Demand Pressure reads "Kansas Cached Labor Market Context — October 2026" with labor force 1,548,864, employed 1,487,463, 61,401 unemployed, rate 4.0%, participation 66.3%, which are the not-seasonally-adjusted October values in kdol_labforce_state_s20.parquet. The county snapshot heading reads October 2026. The JOLTS change has nothing visible to check: the app reads jolts_vacancy_rates.parquet, which did not change. Not checked on the hosted app: county snapshot rows, other counties, phone widths.

## [2026-12-02] dashboard | Statewide labor force section shows one series (branch fix/labor-force-one-series, not published)
Decision: Chris, in session on 2026-12-02: "Yes, fix chart".
Found on the hosted app during the check above, and present before that publish: the state table holds a seasonally adjusted and an unadjusted row for every month, and the section did not choose between them. The "Last 24 Months" chart took the last 24 rows, which is 12 months with the two series interleaved, drawn as one zigzag line. The headline cards took whichever October row sorted last.
Changed: dashboard/labor_context.py selects the not-seasonally-adjusted series, one row per month, and refuses a table with two rows for a month in that series. That is the series the page's source note already names and the only one the county rows have. The chart shows 24 months, says "not seasonally adjusted" in its title, and leaves a month with no estimate as a gap, with a caption naming it (October 2025 at present). The year-ago comparisons read the same series.
Not changed: the headline figures. They were already the unadjusted October values (1,548,864 and 4.0%), by sort order and not by choice. The year-ago lines still read "no data", because October 2025 is empty in KDOL's export.
Checked: 379 tests pass and 4 skip in a worktree, among them tests/test_labor_context.py (8 cases, including the stored Kansas table); the app run locally from the worktree shows 24 single points, the October 2025 gap and its caption, and the same headline figures as the hosted app.
Pending: Chris's approval to commit and publish; hosted check afterwards.

## [2026-12-02] verification | Labor force chart fix confirmed on the hosted app
Decision: Chris, in session on 2026-12-02: "Commit and publish". Commit 258fc90 pushed without force to feat/cognitive-layer, main and master at about 16:15 UTC, after 382 tests passed and 1 skipped in the main checkout. Hosted app read a few minutes later, Full Explorer, Demand Pressure: the chart title reads "Kansas Unemployment Rate & LFPR — Last 24 Months (not seasonally adjusted)"; both lines hold 24 distinct months, 2024-11 to 2026-10; the caption names October 2025; the heading still reads October 2026 with labor force 1,548,864. Read from the page structure and the chart's data; no screenshot of the hosted chart was taken. Not checked: phone widths.

## [2026-12-02] driver | A single-source refresh now stays inside the tables its source feeds
Decision: Chris, in session on 2026-12-02: "fix the refresh driver before tomorrow's QCEW run". Commit be4f131, merged into feat/cognitive-layer in the main checkout. Not pushed.
Changed: refresh_dashboard.py copies data/outputs before the pipeline and settles it between the pipeline and validation (refresh_scope.py). A table rewritten with the same content gets its earlier bytes back. Under --sources, a table that changed although no named source feeds it is restored and listed as HELD BACK at the end of the run. A full refresh holds nothing back. --sources none may change the tables the manual sources feed. --allow-unrelated-changes turns the holding back off for one run. The source-to-table map is refresh_scope.SOURCE_OUTPUTS.
Checked on a real run in the main checkout: `python refresh_dashboard.py --sources jolts --states 20 --skip-tests` (tests had just passed on the same commit: 389 pass, 4 skip in a worktree). jolts_cache was cleared and re-fetched live. Result: exit 0, output validation passed, and `git status --short` showed no output table modified. The driver reported 16 tables rewritten with the same content and put back, none changed and kept (JOLTS was already current from this morning's run), and 8 HELD BACK: acs_combined_s20, commute_metrics_s20, commute_snapshot_s20, lodes_s20, participation_s20, projections_effective_s20, sector_projections_s20, state_sector_projection_s20. Those are the same 8 the review entry above describes. The same command this morning left 28 tables modified.
Limits: a table a named source does feed is still produced by the current code, so it carries any code change since it was last committed along with the new data. The 8 held-back Kansas tables will be reported on every single-source Kansas run until someone decides what to do with them: five are copies the adopted release overrides, and lodes_s20 must not be adopted without the other four states and a change to the metro page wording.
For routines: nothing to change. A run's `git status --short` should now list only its own source's tables; copy the driver's "Output tables" section into the log entry when it lists anything held back.

## [2026-12-02] lodes | refreshed through 2024, all five states (branch feat/lodes-2024, not published)
Decision: Chris, in session on 2026-12-02: "adopt LODES 2024". Closes the 2026-11-25 "blocked" entry.
Vintage before: 2015–2023 in lodes_s{20,08,29,31,40}.parquet; commute_snapshot year 2023. All five
                tables held the main file only (workers who live in the workplace's state).
Vintage after:  2015–**2024** in all five; commute_snapshot year 2024. All five now hold main and
                aux (workers who live in any state), all jobs (JT00), inbound coverage complete.
Checked:        Census server, 2026-12-02: {st}_od_main_JT00_2024 and {st}_od_aux_JT00_2024 return
                200 for KS, CO, MO, NE and OK, all dated 2026-10-14; ks 2025 returns 404. The KS
                files for 2015, 2022 and 2023 carry their original dates and the same byte sizes as
                the cached copies, so 8.5 did not re-issue earlier years and the cache was not
                cleared.
                Layout: the 2024 KS main and aux files have the same 13-column header as 2023
                (w_geocode, h_geocode, S000, SA01-03, SE01-03, SI01-03, createdate), 15-digit
                geocodes. LODESTechDoc8.5.pdf (rev. 20261019) against 8.4 (rev. 20251203): the OD
                file structure is unchanged, the data are still on 2020 census blocks, and the
                year range moves from 2002-2023 to 2002-2024. The only structural change is that
                checksum files now accompany each data file. States without data for 2022-2024:
                Alaska and Michigan, as before.
Code:           fetch_lodes.py computes its year list (default_lodes_years, 2015 to two years
                before the current year) in place of LODES_YEARS = range(2015, 2024).
                fetch_lodes no longer returns whatever years it could read: a year is skipped
                only when every failed partition returned HTTP 404 and it is one of the two
                newest that could be unpublished; any other gap raises. validate_outputs.py
                tightens the LODES vintage limit from 4 years to 3. dashboard/commute_wording.py
                supplies the commuting labels from what the table counts.
Outputs changed: lodes_s*, commute_metrics_s* and commute_snapshot_s* for the five states (15
                tables). Built by calling fetch_lodes, compute_commute_metrics and
                latest_commute_snapshot as run_forecast.py step 9 does, so the forecast was not
                rerun and no other table changed. Neighbour-state files for 2015-2024 were
                downloaded (their caches were not on this machine); Kansas needed 2024 only.
                Reviewed against the committed tables:
                  - Main-file rows for 2015-2023 are identical in all five states (zero value
                    differences; KS 64,486 rows, CO 27,913, MO 90,525, NE 46,858, OK 45,245).
                    Everything that changed is the added aux rows and the 2024 year.
                  - Statewide jobs, 2023 -> 2024 (main + aux): KS 1,408,766 -> 1,426,176;
                    CO 2,806,464 -> 2,784,211; MO 2,863,992 -> 2,890,795; NE 998,142 ->
                    1,012,017; OK 1,640,586 -> 1,654,699. Share held by out-of-state residents
                    in 2024: KS 11%, MO 8%, NE 7%, OK 3%, CO 2%.
                  - Metro page, section 9, published (2023, in-state residents) -> rebuilt
                    (2024, all residents): Kansas City 915,954 -> 1,136,820 jobs (Kansas side
                    388,342 -> 509,559, Missouri side 527,612 -> 627,261), share held by area
                    residents 85.7%; Wichita 292,091 -> 306,254; Topeka 113,173 -> 119,135;
                    Lawrence 48,403 -> 51,918; Manhattan 47,307 -> 49,865. Most of each
                    increase is the change in who is counted, not growth from 2023 to 2024.
Page changes:   Metro area page, section 9: one-state areas read "Jobs located here, 2024";
                areas across a state line show each side and, for the first time, whole-area
                totals and the share held by area residents; the warning that state-line
                commuters are not counted no longer appears; the source line names the job
                universe. A page whose states disagree on coverage shows a notice in place of
                figures. Full Explorer, Local Action: the county commute panel now appears for
                Colorado, Missouri, Nebraska and Oklahoma (their older tables lacked the
                coverage flag the panel requires), and its subtitle and caption follow the
                table's coverage and job universe.
Not changed:    the Kansas county commute panel. The app serves it from adopted release
                20261130T222240_ccacf6e7 (2023, primary jobs). Advancing it to 2024 means
                staging a new release from 2024 evidence, a separate adoption decision. Until
                then Kansas's county panel (2023, primary jobs) and metro page (2024, all jobs)
                differ in year and job universe; each says which it is.
Validation:     412 tests pass and 4 skip; scripts/validate_outputs.py passes for each of the
                five states and for Kansas with --pressure; scripts/audit_cache_freshness.py
                reads lodes as VINTAGE-KEYED, requested 2015-2024, on file 2015-2024.
                Checked in a local run of the app: Kansas City and Wichita metro pages and
                Missouri's county commute panel.
Pending:        Chris's approval to commit and publish; hosted check afterwards.

## [2026-12-02] verification | LODES 2024 confirmed on the hosted app
Decision: Chris, in session on 2026-12-02: "Commit and publish". Commit 8e76841 pushed without force to feat/cognitive-layer, main and master at about 17:24 UTC, after 415 tests passed and 1 skipped in the main checkout, output validation passed for all five states, and scripts/build_metro_ranges.py --check reproduced every state and the three cross-state areas. The uncommitted 2026-12-01 edit to the LODES row of docs/data-source-release-calendar.md in the main checkout was discarded before the merge, because this commit rewrites that row.
Hosted app read about three minutes later. Metro area page, Kansas City, section 9: the table reads "Jobs located there" and "Held by area residents, either state"; "Jobs located in the whole area, 2024" reads 1,136,820 and the share held by area residents 85.7%; the source line reads "LODES, 2024, all jobs"; the warning that state-line commuters are not counted is gone. Full Explorer, Missouri, Local Action: the panel reads "Missouri — Commute Flows (LODES) · 2024" with the main-and-auxiliary subtitle and the "All-jobs residence patterns" caption, where it previously read that no commute data was available. Read from the page structure; no screenshot of the hosted pages was taken. Not checked on the hosted app: Wichita and the other one-state areas, Colorado, Nebraska and Oklahoma, the Kansas county panel, phone widths.

## [2026-12-02] release | Kansas county commuting moved to LODES 2024; release 20261202T180748_1326de40 STAGED, not adopted
Decision: Chris, in session on 2026-12-02: "Yes, stage it". Adoption is a separate decision and has not been made.
Vintage before: adopted release 20261130T222240_ccacf6e7, county commuting from LODES 2023 primary jobs (JT01).
Vintage staged: 20261202T180748_1326de40, county commuting from LODES 2024 primary jobs; rollback target if adopted is 20261130T222240_ccacf6e7.
Evidence: data/pressure_sources/2026-12-02-lodes-2024 (local-only), a copy of 2026-11-12-oews-wichita with its five 2023 commuting files replaced:
  - Inbound (lodes_flows, commute_snapshot, lodes_observations): scripts/stage_lodes_inbound.py --year 2024, new in this change. No script had recorded how the 2023 files were made. Run for 2023, it reproduces all three files in the 2026-11-12 folder exactly, which is the check that it is the same recipe.
  - Resident outbound (lodes_resident_flows_2024, lodes_resident_coverage_2024): scripts/stage_lodes_outbound.py --year 2024. 48 destination states published, Alaska and Michigan not published, none failed; the same coverage as 2023.
  - source-verification.json records 2026-12-02 for LODES, so the manifest does not date the 2024 files to the October review.
Code: build_county_pressure.py reads the resident-outbound year from the evidence folder (it was a literal 2023, so a 2024 folder would have been built without outbound figures and without an error), refuses a folder with two years or with inbound and outbound years that differ, and takes per-source verification dates from source-verification.json. The two county commuting captions read their year from the release (they were a literal "LODES 2023").
Compared with the adopted release, table by table:
  - Ten of fourteen tables have the same hash: both IPEDS tables, participation, effective projections, both sector tables, the Kansas City metro panel, regional context, training detail, participation migration.
  - Four changed: commute_snapshot_s20, pressure_lodes_flows, pressure_resident_flows, and pressure_observations, where only the 840 LODES rows differ. ACS, CBP, IPEDS, LAUS, OEWS, QCEW and QWI rows are identical.
  - Statewide, 2023 -> 2024: primary jobs at Kansas workplaces 1,300,916 -> 1,315,379 (+1.1%); held by incoming commuters 553,894 -> 563,741 (+1.8%); primary jobs held by Kansas residents 1,271,780 -> 1,283,541 (+0.9%); residents working outside their county 524,758 -> 531,903 (+1.4%); residents working out of state 119,222 -> 118,796 (-0.4%).
  - By county, primary jobs at workplaces: median change +0.5%, range -11.0% (Kingman, 2,508 -> 2,232) to +9.0%. Sedgwick 243,477 -> 248,246; Johnson 351,923 -> 353,635; Wyandotte 86,530 -> 88,307.
Checked: 418 tests pass and 4 skip with the staged release on file; scripts/validate_outputs.py --state 20 --pressure passes (against the adopted release, which is still the active one); validate_release reports no failures for the staged release; the manifest's previous release is the adopted one; a local run with WORKFORCE_PRESSURE_PREVIEW_RELEASE set to the staged id shows Sedgwick County with 248,246 primary jobs at workplaces and both commuting captions reading "LODES 2024 primary jobs".
Known and unchanged: 20 Connecticut destination counties carry no name in the resident table (25 in 2023), because LODES and the Census name list use different Connecticut county codes; the chart falls back to its own label.
Pending: Chris's decision to adopt and publish. Until then the hosted Kansas county panel stays on 2023.

## [2026-12-02] release | Release 20261202T180748_1326de40 adopted (Kansas county commuting on LODES 2024)
Decision: Chris, in session on 2026-12-02: "Adopt and publish". This closes the "staged, not adopted" entry above.
Adopted with pressure_release.adopt_release on the staged manifest, which re-hashed and re-validated all fourteen tables and confirmed the active release was still the one the staged manifest names as previous. data/outputs/pressure-current.json now points to 20261202T180748_1326de40. Rollback target: 20261130T222240_ccacf6e7 (`python build_county_pressure.py --rollback 20261130T222240_ccacf6e7`).
Checked with the new release active: scripts/validate_outputs.py --state 20 --pressure passes; 418 tests pass and 4 skip.
Pending: hosted verification after publication.

## [2026-12-02] verification | Release 20261202T180748_1326de40 confirmed on the hosted app
Commit 7ad1966 pushed without force to feat/cognitive-layer, main and master at about 18:18 UTC, after 421 tests passed and 1 skipped in the main checkout and the active release validated there. The hosted app still showed the 2023 figures about three minutes after the push and the 2024 figures about six minutes after it. Workforce Outlook, Sedgwick County, "Where workers commute from": the caption reads "LODES 2024 primary jobs" and primary jobs at workplaces read 248,246, the release's value. "Where residents work": the caption reads "LODES 2024 primary jobs by home county". No "LODES 2023" label remains on the page and no error is shown. Read from the page structure; no screenshot. Not checked on the hosted app: other counties, the County Brief and Full Explorer copies of the section, the Data tab's release listing, phone widths.

## [2026-12-03] QCEW | no-op
Vintage before: annual averages 2015-2025; sector base_year 2025 in all five
                sector_projections_s{08,20,29,31,40}.parquet; qcew_cache holds
                s{fips}_2015..2025 (5 states x 11 years = 55 files)
Vintage after:  unchanged
Checked:        (1) Quarterly: WebSearch confirms BLS scheduled the Q2 2026 release for
                2026-12-02 10:00 ET (per the Q1 2026 release, cewqtr_08282026). The
                Q2 release document itself was not returned by search, so it is not
                independently confirmed as published. That doesn't change the outcome,
                because this layer reads the ANNUAL file, not the quarterly one.
                (2) Annual ZIP probe of data.bls.gov (HEAD): 2025_annual_by_area.zip ->
                200 (114,997,862 B, same size as at adoption 2026-09-03);
                2026_annual_by_area.zip -> 404. No newer annual vintage exists.
Outputs changed: none (cache not cleared, pipeline not run). git status --short shows
                only the pre-existing untracked data/pressure_releases/20261112T153853_8dea1cff/
Validation:     n/a (no refresh attempted)
Notes:          The sector baseline year did not move; it is still 2025. The 2026 annual
                averages should arrive with the Q4 2026 release, around June 2027
                (BLS still lists that date as TBD). The next run that can move this
                layer is the June 2027 window.

## [2026-12-04] LAUS (county) | no-op
Vintage before: annual averages (M13) 2015-2025; laus_s20.parquet max year 2025
Vintage after:  unchanged
Checked:        WebSearch (bls.gov not fetched directly, 403): the September 2026
                Metropolitan Area Employment and Unemployment release was scheduled
                for 2026-10-28; the state-level October 2026 release came out
                2026-11-20; the BLS metro schedule lists the next metro release for
                2026-12-30. Search did not confirm whether an October 2026 metro
                release was published (BLS skipped the October 2025 metro release).
                Either way no usable vintage exists: the layer consumes annual
                averages (M13), and the 2026 annual average needs December 2026
                data, so it cannot publish before early 2027.
Outputs changed: none from this run (cache not cleared, pipeline not run).
                git status --short before the entry: ` M docs/data-refresh-log.md`
                (the uncommitted 2026-12-03 QCEW entry) and untracked
                data/pressure_releases/20261112T153853_8dea1cff/
Validation:     n/a (no refresh attempted)
Notes:          No LAUS entry exists for the 2026-11-04 firing because that run never
                started: the scheduler's run history for ks-refresh-laus has sessions
                on 2026-09-04, 2026-10-04 and 2026-12-04 only. The other two 07:00
                tasks (vault ingestion, private project ingestions) also have no
                session on 2026-11-04. The app was up later that day (the 21:00
                FDE sync caught up at 15:58 UTC) but did not catch up the morning
                tasks, and nothing caught up the LAUS run afterwards. No data was
                lost: a November run would also have been a no-op, since the 2026
                annual average is not yet published. Monthly runs will keep
                returning no-op until it publishes (early 2027).

## [2026-12-08] O*NET | refreshed (new source; Skills tab published)
Vintage before: none (no O*NET layer)
Vintage after:  O*NET 31.0 Database (August 2026, CC BY 4.0) + O*NET-SOC 2019 to SOC 2018
                crosswalk; tools from the O*NET 30.2 archive (last release with Tools Used);
                Kansas OEWS May 2025 pay percentiles for the career ladder
Checked:        fetch_onet.py confirmed the ZIP's Read Me names release 31.0; the releases
                page (db_releases.html) names 31.0 as the current production release
Outputs changed: commit b475408 added occupation_skill_profile.parquet, onet_occupations,
                onet_technology, onet_related, onet_titles and oews_pay_percentiles_s20
                (data/outputs), crosswalks/onet_soc2019_soc2018.csv, the Skills tab
                (dashboard/skills_tab.py), skill_flows.py, skill_tools.py and tests.
                Pressure release 20261202T180748_1326de40 unchanged.
Validation:     pass. validate_outputs.py --state 20 --pressure passed; pytest 439 passed,
                4 skipped (fresh --basetemp); Skills tab checked locally at desktop and
                375px widths. Hosted check: origin feat/cognitive-layer, main and master
                fast-forwarded 291cf83 -> b475408 on Chris's word; the app was asleep and
                was woken; Full Explorer > Skills shows the career ladder top-rung pay
                headline $82,040-$89,740 with 4 bundle modules, and Sedgwick County
                forecast retirements 2026-2035 of 56,066, matching the local app.
Notes:          The Skills tab appears in Full Explorer and Executive Narrative modes only
                (Kansas). Chris confirmed the ladder modules on b475408; module lengths
                remain drafts for faculty and employer review, and the bundle-to-pay link
                still needs posting salary data. Methods: docs/skills-layer.md. Release
                watch: fetch_onet.py warns when a release newer than 31.0 is listed.

## [2026-12-08] Skills career ladder | published (method and presentation change; no data change)
Vintage before: O*NET 31.0 layer as published in b475408 (fixed electrician ladder only)
Vintage after:  same data; Career ladder view gains "Build into a chosen career" (feeder
                careers for any rated O*NET occupation); the electrician ladder becomes
                the "Worked example" mode
Checked:        rules per Chris, 2026-12-08: critical skills = important and distinctive,
                top 12 to 20; O*NET related occupations first; feeder = same or lower Job
                Zone, lower Kansas OEWS median pay, mean level gap of at least 0.3; related
                jobs sorted by tier (Primary-Short, Primary-Long, Supplemental), then
                coverage; skill-overlap fill-ins at 75% coverage or more
Outputs changed: commits 04f0e63 and ab73fe7 changed skill_tools.py, dashboard/skills_tab.py,
                tests and docs/skills-layer.md only. Pressure release
                20261202T180748_1326de40 and all data tables unchanged.
Validation:     pass. validate_outputs.py --state 20 --pressure passed; pytest 448 passed,
                4 skipped (fresh --basetemp) at ab73fe7; view checked locally. Hosted check:
                origin feat/cognitive-layer, main and master fast-forwarded 7a63047 ->
                ab73fe7 on Chris's word; the first load after the push returned HTTP 502
                while the app restarted, then loaded. Full Explorer > Skills > Career
                ladder shows 43 feeders and 6 skill-overlap feeders for the default career
                (49-2094.00), led by Robotics Technicians, Broadcast Technicians and
                Electrical and Electronic Engineering Technologists, matching the local
                run; checked at desktop and 375px widths.
Notes:          Chris reviewed the registered nurse list (asked for the tier sort; LPN now
                leads) and chose to keep Robotics Technicians in the automation feeder
                list. The 0.3 gap, 75% fill-in coverage and floor of 5 critical skills
                are analyst choices still open for review. Methods: docs/skills-layer.md.
