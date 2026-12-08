"""
refresh_dashboard.py
Monthly refresh driver for the WSU Tech Strategic Workforce Partnership Dashboard
(formerly the KS Workforce Dashboard).

Why this exists
---------------
The fetch_*.py modules are *cache-on-exists*: each one returns its cached
parquet whenever the file is present, without checking the source for newer
data. A plain `python run_forecast.py --all` therefore regenerates the SAME
numbers month to month. To actually pull fresh data we must delete the
API-backed caches first, then re-run the pipeline.

This script:
  0. Runs the unit test suite (tests/) once, before anything else. A failing
     test aborts the refresh before any cache is touched. Until 2026-09-15
     nothing scheduled ran the tests, so a broken test sat unnoticed for
     weeks; --skip-tests exists for a deliberate bypass, never as a default.
  1. Clears the API-backed caches so the next run re-fetches live data.
  2. Parses the manual-download inputs (KDOL labor force, SSA disability, KDOL
     industry + occupational projections). run_forecast.py does not regenerate
     these — their parsers are standalone, so they must run here or their
     outputs silently keep whatever vintage was last parsed by hand.
  3. Runs run_forecast.py --all for the target state.
  4. Runs scripts/validate_outputs.py.
  5. Reports which MANUAL-download sources are stale (no public API).

Caches that are PRESERVED (never auto-cleared):
  - acs_cache    : ACS vintages are bound to the hardcoded ACS_YEARS list in
                   fetch_acs.py and self-stale via B23001_SCHEMA_VERSION.
                   A new ACS vintage requires editing ACS_YEARS by hand, so
                   clearing this monthly only re-fetches identical years.
  - kdol_cache   : KDOL UI claims — manual file (kdol_ui_manual.csv).
  - ssa_cache    : SSA disability — manual file (ssa_manual.csv).
  - bls_proj_cache : BLS/KS employment projections — manual .xlsx files.
  - ksde_cache   : KSDE K-12 enrollment (trend alerts + single-grade youth update) — annual, leave intact.
Deleting any of those would destroy user-placed manual downloads.

Per-source refresh (added 2026-08-20)
------------------------------------
Each upstream agency publishes on its own calendar, so refreshing everything
whenever any one source updates is wasteful and blurs the audit trail. --sources
narrows the cache clear to one source's cache, leaving every other cache intact
so the pipeline re-fetches ONLY the source that actually published. The pipeline
itself still runs `--all` (the tested path), which rewrites every table. That
alone does NOT isolate the source: parquet bytes are not reproducible, and a
table whose committed copy trails the code comes out different although the
named source never touched it (2026-12-02: a JOLTS run rewrote 28 tables, 19
of them byte-only and 8 with unrelated content changes).

So the driver settles the tables after the pipeline (refresh_scope.py, added
2026-12-02): a table rewritten with the same content gets its earlier bytes
back, and under --sources a table that changed but is not fed by a named
source is restored and reported as HELD BACK. What is left modified is what
the named source changed. A full refresh holds nothing back.
--allow-unrelated-changes turns the holding back off for one run. See
docs/data-source-release-calendar.md for the release calendar the scheduled
routines are built from.

Usage:
    python refresh_dashboard.py                 # Kansas (state 20), full refresh
    python refresh_dashboard.py --state 20
    python refresh_dashboard.py --dry-run       # show what would be cleared, do nothing
    python refresh_dashboard.py --keep-annual-cache   # only clear monthly series (LAUS/JOLTS)
    python refresh_dashboard.py --sources laus --states bloc   # one source, all 5 deployed states
    python refresh_dashboard.py --sources none --states bloc   # manual sources only: re-parse + rerun
    python refresh_dashboard.py --list-sources  # print the source -> cache map and exit
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import bulk_cache
from refresh_scope import OutputGuard
from scripts.parse_manual_ks_occproj import select_demand_workbooks

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"

# Caches re-fetched from a live API. Safe to delete — they regenerate.
# Split so --keep-annual-cache can skip the heavy annual re-downloads.
MONTHLY_API_CACHES = ["laus_cache", "jolts_cache"]
# pc_cache (Projections Central) is a live REST API on an annual cadence; clearing
# it lets states that have newly published their cycle get picked up. Gap states
# aren't cached anyway, so they re-fetch every run regardless.
ANNUAL_API_CACHES = ["qcew_cache", "ipeds_cache", "lodes_cache", "oes_cache",
                     "cbp_cache", "pc_cache"]

# ── Per-source cache map (for --sources) ──────────────────────────────────────
# Keys are the source names used by the scheduled refresh routines, one per row
# of README §5. A source whose caches list is empty has no API cache to clear:
# either it is a manual download (the parsers run every non-dry-run invocation
# regardless) or its cache is deliberately preserved.
#
# acs and ksde are opt-in ONLY. Clearing acs_cache re-downloads every vintage in
# fetch_acs.ACS_YEARS, which is a hardcoded list — so it is worth clearing only
# right after that list has been edited to add a newly published ACS vintage.
# Clearing it on any other occasion re-fetches identical years for nothing.
SOURCE_CACHES: dict[str, list[str]] = {
    "acs":            ["acs_cache"],      # opt-in; requires editing ACS_YEARS first
    "qcew":           ["qcew_cache"],
    "laus":           ["laus_cache"],
    "jolts":          ["jolts_cache"],
    "ipeds":          ["ipeds_cache"],
    "cbp":            ["cbp_cache"],
    "lodes":          ["lodes_cache"],
    "oes":            ["oes_cache"],
    "pc":             ["pc_cache"],
    "ksde":           ["ksde_cache"],     # opt-in; annual K-12 youth update
    # O*NET database release (Kansas skills views). Not in ANNUAL_API_CACHES: a
    # release changes only when fetch_onet.ONET_RELEASE is raised, so a routine
    # refresh must not re-download an unchanged release.
    "onet":           ["onet_cache"],
    # Manual downloads — no API cache to clear. Named so a routine can say what
    # it is refreshing, and so --sources rejects nothing a routine legitimately
    # passes. The manual parsers run on every non-dry-run invocation.
    "ssa":            [],
    "kdol-labforce":  [],
    "bls-proj":       [],
    "kdol-proj":      [],
    # Explicit "clear nothing" — the manual-source routines' normal setting.
    "none":           [],
}

# The deployed bloc: every state whose outputs are tracked in git and therefore
# served by the Streamlit app (see .gitignore). Kansas first so a partial run
# still leaves the primary state current. AL 01 / HI 15 / MN 27 are test builds
# with untracked outputs and are deliberately excluded.
BLOC_STATES = ["20", "08", "29", "31", "40"]  # KS, CO, MO, NE, OK

# Manual-download sources (no public API). Checked for staleness, never cleared.
# KDOL moved its projections content into KLIC on two pages; the old
# www.dol.ks.gov/lmis/employment-projections URL 404s as of 2026-09-15.
KLIC_OUTLOOK_URL = ("https://klic.dol.ks.gov/vosnet/gsipub/documentView.aspx"
                    "?enc=bZzHuxoek0NJ0T158TW3mQ%3D%3D")   # Employment Outlook
KLIC_DEMAND_URL = ("https://klic.dol.ks.gov/vosnet/gsipub/documentView.aspx"
                   "?docid=403")                            # Occ. Employment Demand

# Every suffix KLIC saves the labor force export under. Named suffixes, not a
# bare "labforce__*.*", so a half-written browser download (.crdownload, .part)
# can never be picked as the newest export.
KDOL_LABFORCE_GLOBS = ("kdol_cache/labforce__*.xls*", "kdol_cache/labforce__*.csv")

MANUAL_SOURCES = {
    # KDOL labor force export from KLIC's Telerik report builder (HTML-as-.xls).
    # NOTE: This REPLACES the abandoned "KDOL UI claims" source. KDOL does not
    # expose UI claims by county x NAICS publicly (see parse_manual_kdol_labforce.py
    # docstring); fetch_kdol_ui.py is a dead path that returns empty. The labor
    # force file is the dataset that actually feeds the dashboard's pulse layer.
    "KDOL labor force": {
        # KLIC exports this as HTML-as-.xls (Telerik report builder), as a real
        # .xlsx, or as .csv. Glob all three: the filename carries a fixed
        # 99999999 sentinel rather than a vintage, so the newest download is
        # whichever file was written last — see the mtime pick in refresh_state().
        "glob": KDOL_LABFORCE_GLOBS,
        "glob_by": "mtime",
        "url": "https://klic.dol.ks.gov/",
        # KDOL publishes the KS labor report monthly (3rd Friday). A single
        # flat 100-day threshold let this file drift three vintages behind
        # while still reporting "ok", so it carries its own cadence-sized
        # window: one month plus slack for a late report.
        "stale_days": 40,
    },
    # SSA OASDI "Beneficiaries by State and County" workbook (oasdi_sc{YY}.xlsx),
    # downloaded manually from SSA (the site 403-blocks scripted requests).
    # NOTE: This REPLACES the abandoned "ssa_manual.csv" fallback. The auto-
    # downloader fetch_ssa_disability.py is a dead path (403 + legacy format);
    # the real input is this workbook parsed by parse_manual_ssa.py. SSA renamed
    # the publication from /oasdi_county/ to /oasdi_sc/ and publishes annually
    # with ~18mo lag, so this only needs re-downloading once a year.
    # Globbed, not pinned: the filename carries the publication year
    # (oasdi_sc24 -> oasdi_sc25), and editions sort chronologically, so the
    # newest match wins. Pinning the 2024 filename made this report STALE
    # forever once the 2025 edition landed beside it, because it kept measuring
    # the age of the superseded file.
    "SSA disability": {
        "glob": "ssa_cache/oasdi_sc*.xlsx",
        "url": "https://www.ssa.gov/policy/docs/statcomps/oasdi_sc/index.html",
    },
    # Same fix, same reason. The glob requires a leading digit after the prefix
    # so it matches vintage-named workbooks (bls_proj_national_2025_2035.xlsx)
    # and never the legacy vintage-less bls_proj_national_manual.xlsx, which
    # would otherwise sort last ("m" > "2") and win permanently.
    "BLS national projections": {
        "glob": "bls_proj_cache/bls_proj_national_[0-9]*.xlsx",
        "url": "https://www.bls.gov/emp/tables/occupational-projections-and-characteristics.htm",
    },
    # OEWS all-data workbook, the ONLY route to May 2025 state estimates: every
    # oesm25*.zip pattern returns 403 (see the URL notes in fetch_oes.py), so
    # unlike the other manual sources this one is a partial fallback — the state
    # layer fetches 2015-2024 live and needs a hand-placed file for 2025 alone.
    # Lives in data/oes_manual/ rather than data/oes_cache/ because
    # ANNUAL_API_CACHES rmtree's the latter, which would delete it.
    #
    # 400-day window, not the flat 100-day default: OEWS publishes annually, so
    # a 100-day threshold would report this file stale within months of a
    # correct download and stay that way until the next edition — the same
    # false-alarm shape that made the KDOL labour-force file carry its own
    # 40-day window for the opposite reason.
    "OES state all-data workbook": {
        "glob": "oes_manual/all_data_M_[0-9]*.xls*",
        "url": "https://www.bls.gov/oes/tables.htm",
        "stale_days": 400,
    },
    # KDOL industry projections (KLIC Telerik report builder, HTML-as-.xls).
    # NOTE: This REPLACES the abandoned "KS state projections" source, which
    # pointed at bls_proj_cache/ks_proj_manual.xlsx — a file that never existed.
    # fetch_bls_proj.fetch_ks_state_projections() was that dead path: it called
    # pd.ExcelFile() on what is actually an HTML <table>, so it raised
    # "Excel file format cannot be determined" no matter what the file was
    # renamed to. It was DELETED 2026-08-27 — it had been warning on every
    # refresh while contributing zero rows. The real input is the .xls below,
    # parsed by scripts/parse_manual_ks_proj.py into ks_proj_industry.parquet.
    # Since the 2024-2034 cycle KDOL publishes clean .xlsx workbooks whose names
    # lead with the vintage ("2024-2034 KS Industry Projections.xlsx"), so a
    # lexical sort of the glob picks the newest cycle. Drop them in data/kdol_proj/
    # under their published filenames — no renaming needed. Both parsers still
    # accept the legacy Telerik HTML-as-.xls export as a fallback
    # (bls_proj_cache/ks_proj_manual.xls and data/occproj__*.xls).
    # Statewide projections publish in EVEN years on ~July 7 (regional in odd
    # years); 2024-2034 released 2026-07-07. Annual sources by default carry a
    # 100-day window, which would cry STALE for most of a biennial cycle, so
    # these two get a window sized to the cadence with slack for a late July.
    "KS industry projections": {
        "glob": "kdol_proj/*Industry Projections*.xlsx",
        "url": KLIC_OUTLOOK_URL,
        "stale_days": 800,
    },
    "KS occupational projections": {
        "glob": "kdol_proj/*Occupational Projections*.xlsx",
        "url": KLIC_OUTLOOK_URL,
        "stale_days": 800,
    },
    # Supplies the in-demand / rank flags the published projections book omits.
    # Without it the dashboard's in-demand layer is empty. Since 2026 this is
    # TWO books — "(Kansas)" statewide and "(Kansas Regions)" — where it used
    # to be one combined "(Kansas and Regions)" file; select_demand_workbooks()
    # pairs the newest of each. Statewide is annual (~Aug 20), so the default
    # 100-day window is right for it; the regional book is annual too (~Oct).
    "KS occupational demand flags (statewide)": {
        "glob": "kdol_proj/*Occupational Employment Demand (Kansas*.xlsx",
        "url": KLIC_DEMAND_URL,
        "stale_days": 400,
    },
    "KS occupational demand flags (regional)": {
        "glob": "kdol_proj/*Occupational Employment Demand (Kansas*Regions).xlsx",
        "url": KLIC_DEMAND_URL,
        "stale_days": 400,
    },
}

# Default staleness window for a manual source, in days. Sized for the annual
# publications (SSA, BLS/KDOL projections): well inside a year, so a missed
# download surfaces long before the next cycle. Sources that publish faster
# override it with their own "stale_days" — see KDOL labor force above.
STALE_AFTER_DAYS = 100


def _mtime_age_days(path: Path, today: float) -> float | None:
    if not path.exists():
        return None
    return (today - path.stat().st_mtime) / 86400.0


def _resolve_source_files(meta: dict) -> list[str]:
    """Resolve a MANUAL_SOURCES entry to DATA_DIR-relative file paths.

    Entries normally list explicit "files". An entry may instead (or also)
    carry a "glob" for sources whose filename encodes a vintage — the newest
    match by name wins, since KDOL's vintage codes sort chronologically
    (202201002032 < 202501002035). An entry whose filename does NOT encode a
    vintage sets "glob_by": "mtime" instead, so the most recently downloaded
    file wins regardless of extension. A "glob" may be one pattern or several
    (one source saved under more than one suffix). An unmatched glob is returned
    as-is so it reports MISSING rather than silently passing.
    """
    rels = list(meta.get("files", []))
    pattern = meta.get("glob")
    if pattern:
        patterns = _as_patterns(pattern)
        key = (lambda p: p.stat().st_mtime) if meta.get("glob_by") == "mtime" else None
        matches = sorted(_glob_all(patterns), key=key)
        # Must stay DATA_DIR-relative (not just .name) so globs that reach into a
        # subdirectory still resolve when re-joined to DATA_DIR.
        rels.append(matches[-1].relative_to(DATA_DIR).as_posix()
                    if matches else patterns[0])
    return rels


def _as_patterns(pattern) -> tuple[str, ...]:
    return (pattern,) if isinstance(pattern, str) else tuple(pattern)


def _glob_all(patterns) -> list[Path]:
    """Every DATA_DIR file matching any of `patterns`, each file once."""
    return list({p for pattern in _as_patterns(patterns) for p in DATA_DIR.glob(pattern)})


def newest_glob(pattern: str) -> Path | None:
    """Newest DATA_DIR file matching `pattern` by name, or None."""
    matches = sorted(DATA_DIR.glob(pattern))
    return matches[-1] if matches else None


def newest_by_mtime(pattern) -> Path | None:
    """Most recently modified DATA_DIR file matching `pattern`, or None.

    `pattern` is one glob or several. For sources whose filename carries no
    vintage (KDOL's labor force export uses a fixed 99999999 sentinel),
    download time is the only ordering available — and it must not be confused
    by the extension, since KLIC emits .xls, .xlsx and .csv for the same report.
    """
    matches = sorted(_glob_all(pattern), key=lambda p: p.stat().st_mtime)
    return matches[-1] if matches else None


def _reads_as_absent(path: Path, probes: int = 3, delay: float = 0.4) -> bool:
    """True only if `path` reads as absent on every probe.

    The vault lives under OneDrive, where a stat can transiently fail on a
    directory that is really there. On 2026-08-27 a CBP refresh printed
    "[skip] cbp_cache (not present)" for a cache that demonstrably existed; the
    fetch layer then also read it as absent and re-downloaded, so the outcome
    was right by luck rather than by design. Probing more than once keeps a sync
    hiccup from being reported — or acted on — as a missing cache.
    """
    for attempt in range(probes):
        if path.exists():
            return False
        if attempt < probes - 1:
            time.sleep(delay)
    return True


def _empty_cache_dir(cache: Path) -> tuple[int, list[str]]:
    """Delete everything inside `cache`. Returns (entries removed, errors).

    Deliberately empties the directory rather than removing it, because
    EMPTINESS IS WHAT THE FETCH LAYER CARES ABOUT. A surviving empty directory
    forces a cache miss exactly as a missing one does; a surviving *file* does
    not. Reporting on the directory instead of its contents is what made the
    old implementation misreport (see clear_caches).
    """
    removed = 0
    errors: list[str] = []
    for child in sorted(cache.iterdir()):
        try:
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
            removed += 1
        except FileNotFoundError:
            continue                      # already gone; that is the goal
        except OSError as exc:
            errors.append(f"{child.name} ({exc.strerror or exc})")
    return removed, errors


def clear_caches(cache_names: list[str], dry_run: bool) -> list[str]:
    """Clear the named caches, reporting what actually happened.

    Every message below follows the action rather than a separate pre-check, so
    "[skip]" can never be printed for a cache that was in fact removed.

    SUCCESS MEANS "THE CACHE IS EMPTY", NOT "THE DIRECTORY IS GONE." That
    distinction is the whole point of this function's shape, and getting it
    wrong misreported every clear on this machine.

    data/ lives under OneDrive, which holds a handle on the directory itself.
    `shutil.rmtree(cache)` therefore deletes the CONTENTS and then raises
    WinError 5 removing the now-empty directory. The old implementation caught
    that OSError and printed "could not clear", which reads as "nothing
    happened" — when in fact the cache had been emptied and the refresh that
    followed was completely genuine. Measured on the 2026-09-03 full refresh:
    all EIGHT caches reported that warning, and QCEW still re-downloaded all
    eleven annual archives, because the files really were gone.

    So the warning was wrong in the direction that matters least (crying wolf)
    — but it was one filesystem call away from being wrong in the direction
    that matters most. Had the lock landed on the file deletions instead, the
    same message would have appeared over a cache that was still fully
    populated, and every fetcher would have served it. Emptying explicitly and
    reporting per-entry failures makes the two cases distinguishable.
    """
    cleared = []
    for name in cache_names:
        cache = DATA_DIR / name

        if _reads_as_absent(cache):
            print(f"  [skip] {name} (not present)")
            continue

        if dry_run:
            print(f"  [dry-run] would clear {name}")
            cleared.append(name)
            continue

        try:
            removed, errors = _empty_cache_dir(cache)
        except FileNotFoundError:
            print(f"  [skip] {name} (vanished before it could be cleared)")
            continue
        except OSError as exc:
            print(f"  [WARN] {name} — could not read the cache to clear it: {exc}")
            continue

        # Survivors are the real failure: the fetch layer will serve them.
        try:
            leftovers = sorted(p.name for p in cache.iterdir())
        except OSError:
            leftovers = []

        if leftovers:
            detail = ", ".join(leftovers[:5]) + ("…" if len(leftovers) > 5 else "")
            print(f"  [WARN] {name} — {len(leftovers)} entr"
                  f"{'y' if len(leftovers) == 1 else 'ies'} SURVIVED the clear "
                  f"({detail}). The fetch layer will serve them, so this "
                  f"refresh may publish a stale vintage for this source. Only "
                  f"a per-fetcher freshness guard can catch that — see "
                  f"cache_freshness.py.")
            if errors:
                print(f"           delete errors: {'; '.join(errors[:5])}")
            continue

        # Empty. Removing the directory is optional — fetchers mkdir(exist_ok)
        # — so a lock on the directory itself is genuinely harmless and must
        # NOT be reported as a failure. This is the case that used to warn.
        try:
            cache.rmdir()
        except OSError:
            pass

        print(f"  [clear] {name} ({removed} entr"
              f"{'y' if removed == 1 else 'ies'} removed)")
        cleared.append(name)

    return cleared


def report_manual_sources(now_ts: float) -> list[str]:
    stale = []
    print("\n=== Manual-download sources (no public API) ===")
    for label, meta in MANUAL_SOURCES.items():
        statuses = []
        worst_missing = False
        worst_stale = False
        stale_days = meta.get("stale_days", STALE_AFTER_DAYS)
        for rel in _resolve_source_files(meta):
            age = _mtime_age_days(DATA_DIR / rel, now_ts)
            if age is None:
                statuses.append(f"MISSING ({rel})")
                worst_missing = True
            elif age > stale_days:
                statuses.append(f"STALE {age:.0f}d ({rel})")
                worst_stale = True
            else:
                statuses.append(f"ok {age:.0f}d")
        flag = "  !! " if (worst_missing or worst_stale) else "     "
        print(f"{flag}{label}: {'; '.join(statuses)}")
        if worst_missing or worst_stale:
            stale.append(f"{label} -> {meta['url']}")
    if not stale:
        print("     All manual sources present and fresh.")
    return stale


def resolve_sources(names: list[str]) -> list[str]:
    """Map --sources names to the caches they own, rejecting unknown names.

    Returns caches in SOURCE_CACHES declaration order (deduped) so the printed
    clear list is stable regardless of the order the routine passed them in.
    """
    unknown = [n for n in names if n not in SOURCE_CACHES]
    if unknown:
        raise SystemExit(
            f"Unknown --sources value(s): {', '.join(unknown)}\n"
            f"Valid: {', '.join(SOURCE_CACHES)}"
        )
    selected = {c for n in names for c in SOURCE_CACHES[n]}
    ordered: list[str] = []
    for cache_list in SOURCE_CACHES.values():
        for cache in cache_list:
            if cache in selected and cache not in ordered:
                ordered.append(cache)
    return ordered


def refresh_state(state: str, sims: int, guard: OutputGuard | None = None) -> int:
    """Run the manual parsers, pipeline, and validation for one state.

    Cache clearing is NOT done here — it happens once, before the state loop, so
    a multi-state refresh re-fetches each source once instead of once per state.

    `guard` settles the output tables between the pipeline and validation, so
    validation checks the tables as they will be left on disk.
    """
    print("\n" + "-" * 60)
    print(f"  State {state}")
    print("-" * 60)

    # ── Prepare manual inputs BEFORE the pipeline ─────────────────────────
    # These parsers must run before run_forecast.py so their outputs are present
    # when the pipeline consumes them. In particular the SSA parser writes the
    # ssa_cache file that run_forecast's Step 15 reads to build the participation
    # model's disability layer — if it ran after, the disability adjustment would
    # be a cycle stale (or absent on a fresh cache).

    # KDOL labor force export (KS-only). run_forecast.py does NOT regenerate the
    # KDOL labor-force outputs — the parser is standalone. A missing export is a
    # warning, not a failure (outputs persist from the prior run).
    if state.zfill(2) == "20":
        # KLIC exports HTML-as-.xls, a real .xlsx or .csv and the filename
        # carries no vintage, so take whichever was downloaded most recently
        # rather than pinning an extension. The parser detects the format by
        # content, so any of them is fine from here.
        labforce_src = newest_by_mtime(KDOL_LABFORCE_GLOBS)
        if labforce_src is not None:
            print(f"\n=== Parsing KDOL labor force export ({labforce_src.name}) ===")
            lf = subprocess.run(
                [sys.executable, "scripts/parse_manual_kdol_labforce.py",
                 "--state", state, "--input", str(labforce_src)],
                cwd=str(BASE_DIR),
            )
            if lf.returncode != 0:
                print(f"  !! KDOL labforce parse FAILED (exit {lf.returncode}) — "
                      f"continuing; existing kdol_labforce outputs left intact.")
        else:
            print("\n=== KDOL labor force export MISSING — skipping parse ===")
            print(f"     Re-export from {MANUAL_SOURCES['KDOL labor force']['url']} "
                  f"into data/kdol_cache/ (labforce__*.xls, .xlsx or .csv)")

        # KDOL industry + occupational projections (KS-only, same Telerik
        # HTML-as-.xls family as the labor force export). run_forecast.py does
        # NOT regenerate these — the parsers are standalone and the dashboard
        # reads their parquet outputs directly, so without this block the
        # ks_proj_industry / ks_occ_* outputs stay frozen at whatever vintage
        # was last parsed by hand. A missing export or a failing parse is a
        # warning, not a failure: existing outputs are left intact.
        # Prefer KDOL's published .xlsx workbooks (newest vintage wins) and fall
        # back to the legacy Telerik HTML-as-.xls exports. The published books are
        # statewide-only and carry no in-demand flags, so the occupational parser
        # also gets the companion demand workbook to join those flags back on.
        ind_src = (newest_glob("kdol_proj/*Industry Projections*.xlsx")
                   or DATA_DIR / "bls_proj_cache" / "ks_proj_manual.xls")
        occ_src = (newest_glob("kdol_proj/*Occupational Projections*.xlsx")
                   or newest_glob("occproj__*.xls"))
        # The demand flags come from one combined book (through 2025) or a
        # statewide + regional pair (2026 on). A lexical newest-glob here would
        # hand the parser the 2026 statewide-only book and silently zero every
        # regional flag, so the pairing is delegated to the parser module.
        demand_src, regional_src = select_demand_workbooks(
            sorted(DATA_DIR.glob("kdol_proj/*Occupational Employment Demand*.xlsx")))
        occ_extra = ["--demand-file", str(demand_src)] if demand_src else []
        if regional_src is not None:
            occ_extra += ["--regional-demand-file", str(regional_src)]

        for label, script, src, extra, url in (
            ("KDOL industry projections",
             "scripts/parse_manual_ks_proj.py", ind_src, [], KLIC_OUTLOOK_URL),
            ("KDOL occupational projections",
             "scripts/parse_manual_ks_occproj.py", occ_src, occ_extra, KLIC_OUTLOOK_URL),
        ):
            if src is None or not src.exists():
                print(f"\n=== {label} export MISSING — skipping parse ===")
                print(f"     Download from {url} "
                      f"into data/kdol_proj/ (published filename is fine)")
                continue
            print(f"\n=== Parsing {label} ({src.name}) ===")
            proc = subprocess.run(
                [sys.executable, script,
                 "--state", state, "--input", str(src), *extra],
                cwd=str(BASE_DIR),
            )
            if proc.returncode != 0:
                print(f"  !! {label} parse FAILED (exit {proc.returncode}) — "
                      f"continuing; existing outputs left intact.")

    # SSA disability workbook (multi-state). fetch_ssa_disability.py is a dead path
    # (SSA 403-blocks scripts + renamed the publication); the real input is the
    # oasdi_sc{YY}.xlsx workbook parsed by parse_manual_ssa.py, which reads the
    # per-state "Table 4 - {State}" sheet — the SAME workbook serves every state.
    # The parser writes the ssa_cache copy that run_forecast Step 15 then reads.
    ssa_workbooks = list((DATA_DIR / "ssa_cache").glob("oasdi_sc*.xlsx"))
    if ssa_workbooks:
        print("\n=== Parsing SSA disability workbook ===")
        ssa = subprocess.run(
            [sys.executable, "scripts/parse_manual_ssa.py", "--state", state],
            cwd=str(BASE_DIR),
        )
        if ssa.returncode != 0:
            print(f"  !! SSA parse FAILED (exit {ssa.returncode}) — "
                  f"continuing; existing ssa_disability output left intact.")
    else:
        print("\n=== SSA disability workbook MISSING — skipping parse ===")
        print(f"     Download (in a browser) from "
              f"{MANUAL_SOURCES['SSA disability']['url']} into data/ssa_cache/")

    # ── Run the pipeline ──────────────────────────────────────────────────
    print("\n=== Running run_forecast.py --all ===")
    run = subprocess.run(
        [sys.executable, "run_forecast.py", "--all",
         "--state", state, "--sims", str(sims)],
        cwd=str(BASE_DIR),
    )
    if run.returncode != 0:
        print(f"\n!! run_forecast.py FAILED (exit {run.returncode}) — aborting before validation.")
        return run.returncode

    # ── O*NET skill tables (Kansas skills tab) ────────────────────────────
    # fetch_onet.py reuses its cache unless the onet source cleared it, and only
    # warns when the O*NET Center lists a newer release than the pinned one.
    # skill_profile.py rebuilds the committed O*NET tables and the Kansas OEWS
    # pay percentiles. A failure leaves the existing tables in place.
    if state.zfill(2) == "20":
        for script in ("fetch_onet.py", "skill_profile.py"):
            print(f"\n=== Running {script} ===")
            proc = subprocess.run([sys.executable, script], cwd=str(BASE_DIR))
            if proc.returncode != 0:
                print(f"  !! {script} FAILED (exit {proc.returncode}) — "
                      f"continuing; existing O*NET skill tables left intact.")
                break

    # ── Keep the run inside its source's tables ───────────────────────────
    if guard is not None:
        guard.settle()

    # ── Validate ──────────────────────────────────────────────────────────
    print("\n=== Validating outputs ===")
    val = subprocess.run(
        [sys.executable, "scripts/validate_outputs.py", "--state", state],
        cwd=str(BASE_DIR),
    )
    if val.returncode != 0:
        print(f"\n!! Output validation FAILED (exit {val.returncode}). "
              f"Do NOT commit — investigate above.")
        return val.returncode

    return 0


def run_test_suite() -> int:
    """Run tests/ with pytest; return its exit code.

    Runs once per driver invocation, before any cache is cleared, so a broken
    tree cannot destroy a good cache and then publish from a half-working
    pipeline. pytest is in requirements.txt; its absence is an environment
    defect, reported as a failure rather than skipped — a refresh that silently
    skips its tests is the condition this step exists to end.
    """
    print("\n=== Running unit tests (tests/) ===")
    try:
        import pytest  # noqa: F401
    except ImportError:
        print("  !! pytest is not installed in this interpreter "
              f"({sys.executable}). Install it (`python -m pip install pytest`, "
              "it is in requirements.txt) or pass --skip-tests to bypass "
              "deliberately.")
        return 2
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"],
        cwd=str(BASE_DIR),
    )
    if proc.returncode != 0:
        print(f"\n!! Unit tests FAILED (pytest exit {proc.returncode}). "
              f"Refresh aborted before touching any cache or output.")
    return proc.returncode


def resolve_states(spec: str) -> list[str]:
    """Parse --states into a list of zero-padded FIPS codes.

    "bloc" expands to BLOC_STATES (every state the deployed dashboard serves).
    Anything else is a comma-separated list of FIPS codes.
    """
    if spec.strip().lower() == "bloc":
        return list(BLOC_STATES)
    states = [s.strip().zfill(2) for s in spec.split(",") if s.strip()]
    if not states:
        raise SystemExit("--states resolved to an empty list")
    return states


def main() -> int:
    parser = argparse.ArgumentParser(description="WSU Tech Strategic Workforce Partnership Dashboard refresh driver")
    parser.add_argument("--state", default="20", help="State FIPS (default 20 = Kansas)")
    parser.add_argument("--states", default=None,
                        help="Comma-separated FIPS list, or 'bloc' for every deployed "
                             f"state ({','.join(BLOC_STATES)}). Overrides --state.")
    parser.add_argument("--sources", default=None,
                        help="Comma-separated source names to refresh; only their caches "
                             "are cleared. 'none' clears nothing (manual-source runs). "
                             "Omit for the full monthly refresh. "
                             f"Valid: {','.join(SOURCE_CACHES)}")
    parser.add_argument("--list-sources", action="store_true",
                        help="Print the source -> cache map and exit")
    parser.add_argument("--dry-run", action="store_true", help="Show actions, change nothing")
    parser.add_argument("--keep-annual-cache", action="store_true",
                        help="Only clear monthly series (LAUS/JOLTS); keep annual caches")
    parser.add_argument("--sims", default=2000, type=int, help="Monte Carlo sims per county")
    parser.add_argument("--skip-tests", action="store_true",
                        help="Do not run tests/ before refreshing. For a deliberate "
                             "bypass only; the default runs them every time.")
    parser.add_argument("--allow-unrelated-changes", action="store_true",
                        help="With --sources: keep tables that changed although no named "
                             "source feeds them, instead of restoring them. For a reviewed "
                             "catch-up only; the default holds them back and reports them.")
    parser.add_argument("--pressure-only", type=Path, metavar="EVIDENCE_DIR",
                        help="Stage county pressure from verified source artifacts without clearing caches or rerunning population")
    parser.add_argument("--pressure-corrections", type=Path,
                        help="Reviewed sector correction directory for pressure staging")
    parser.add_argument("--adopt-pressure", action="store_true",
                        help="Adopt the validated pressure release after staging")
    args = parser.parse_args()

    if args.pressure_only:
        if args.dry_run:
            print(f"Would stage county pressure from {args.pressure_only}; adopt={args.adopt_pressure}. Population is unchanged.")
            return 0
        if not args.skip_tests:
            with tempfile.TemporaryDirectory(prefix="pressure-tests-", dir=BASE_DIR) as test_temp:
                result = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "--basetemp", test_temp], cwd=BASE_DIR)
                if result.returncode:
                    return result.returncode
        from build_county_pressure import build
        from pressure_release import adopt_release
        manifest = build(args.pressure_only, DATA_DIR / "outputs", correction_dir=args.pressure_corrections)
        if args.adopt_pressure:
            adopt_release(DATA_DIR / "outputs", manifest)
        print(f"{'Adopted' if args.adopt_pressure else 'Staged'} pressure release {manifest['release_id']}")
        return 0
    if args.adopt_pressure or args.pressure_corrections:
        parser.error("Pressure adoption/corrections require --pressure-only EVIDENCE_DIR")

    if args.list_sources:
        print("source           caches cleared")
        print("-" * 48)
        for name, caches in SOURCE_CACHES.items():
            print(f"{name:<16} {', '.join(caches) if caches else '(manual — none)'}")
        print(f"\nbloc states: {', '.join(BLOC_STATES)}")
        return 0

    # time.time() is the wall clock; staleness comparison only, fine for a driver.
    import time
    now_ts = time.time()

    states = resolve_states(args.states) if args.states else [args.state.zfill(2)]

    if args.sources:
        source_names = [s.strip() for s in args.sources.split(",") if s.strip()]
        caches = resolve_sources(source_names)
        scope = f"sources={','.join(source_names)}"
    else:
        source_names = None
        caches = list(MONTHLY_API_CACHES)
        if not args.keep_annual_cache:
            caches += ANNUAL_API_CACHES
        scope = "full refresh"

    print("=" * 60)
    print(f"  WSU Tech Strategic Workforce Partnership Dashboard refresh — {scope}")
    print(f"  States: {', '.join(states)}")
    print("=" * 60)

    if args.dry_run:
        print("\n[dry-run] tests/ would run first (skipped in dry-run)")
    elif args.skip_tests:
        print("\n!! --skip-tests: unit tests NOT run this refresh.")
    else:
        rc = run_test_suite()
        if rc != 0:
            return rc

    print("\n=== Clearing API caches (forces live re-fetch) ===")
    if caches:
        clear_caches(caches, args.dry_run)
    elif source_names:
        print("  (no API caches for these sources — manual downloads only)")

    if args.dry_run:
        print(f"\n[dry-run] would run, for each of {len(states)} state(s): "
              f"run_forecast.py --all and validate_outputs.py")
        report_manual_sources(now_ts)
        print("\n[dry-run] complete — no changes made.")
        return 0

    # ── Refresh each state ────────────────────────────────────────────────
    # Caches were cleared once above, so the first state re-fetches live data and
    # the rest reuse it. A failure on one state stops the run: a half-refreshed
    # bloc is easier to reason about than one where an unknown state silently
    # failed mid-loop.
    #
    # QCEW and IPEDS pull NATIONAL archives but cache only their per-state slice,
    # so without a shared archive cache each state re-downloads the same ~140 MB
    # QCEW ZIP per year — 7 GB of transfer across the bloc to produce 200 KB of
    # parquet. Open a session cache so the states share one download each. It is
    # session-scoped on purpose (see bulk_cache.py): persisting it would let a
    # stale archive survive the cache clear this driver just performed.
    bulk_dir = None
    if len(states) > 1:
        bulk_dir = Path(tempfile.mkdtemp(prefix="kswf-bulk-"))
        os.environ[bulk_cache.ENV_VAR] = str(bulk_dir)
        print(f"\n=== Sharing national bulk archives across {len(states)} states ===")
        print(f"    Cache: {bulk_dir} (removed when this run finishes)")
        print(f"    Expect ~1.4 GB transient disk use while QCEW years download.")

    # Copy the output tables before the pipeline touches them, so that after it
    # the run can be kept inside the tables its source feeds (refresh_scope.py).
    # The copy lives outside data/ and is removed when the run finishes.
    guard = OutputGuard.take(DATA_DIR / "outputs", Path(tempfile.mkdtemp(prefix="kswf-outputs-")),
                             source_names, hold_back=not args.allow_unrelated_changes)
    if source_names and args.allow_unrelated_changes:
        print("\n!! --allow-unrelated-changes: tables no named source feeds are NOT held back this run.")

    try:
        for state in states:
            rc = refresh_state(state, args.sims, guard)
            if rc != 0:
                print(f"\n!! State {state} FAILED (exit {rc}) — stopping. "
                      f"States already completed are refreshed and valid.")
                print("\n" + "\n".join(guard.report(scope)))
                return rc
    finally:
        guard.discard()
        if bulk_dir is not None:
            os.environ.pop(bulk_cache.ENV_VAR, None)
            shutil.rmtree(bulk_dir, ignore_errors=True)
            print(f"\n=== Removed shared bulk-archive cache ===")

    print("\n" + "\n".join(guard.report(scope)))
    if guard.restore_failed:
        print("\n!! Some tables could not be put back. Do NOT commit — check them against git first.")
        return 1

    # ── Manual-source staleness report ────────────────────────────────────
    stale = report_manual_sources(now_ts)

    print("\n" + "=" * 60)
    print(f"  REFRESH COMPLETE — {len(states)} state(s) regenerated and validated.")
    if guard.held_back:
        print(f"  {len(guard.held_back)} table(s) HELD BACK — see 'Output tables' above.")
    if stale:
        print("  Manual sources needing a download before next run:")
        for s in stale:
            print(f"    - {s}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
