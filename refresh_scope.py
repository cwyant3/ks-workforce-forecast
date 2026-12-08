"""Keep a refresh inside the tables its source feeds.

The pipeline is one tested path: ``run_forecast.py --all`` rewrites every table
in ``data/outputs`` whatever the reason for the run. Two things follow, both
measured on the 2026-12-02 JOLTS run (28 tables rewritten, 1 intended):

* parquet bytes are not reproducible, so a table whose content did not change
  still shows as modified in git (19 of the 28);
* a table whose committed copy trails the code, or whose source moved since it
  was committed, comes out different although the named source never touched
  it (8 of the 28). Committing those publishes a change nobody reviewed.

``OutputGuard`` copies the tables before the run and settles them after it:

* same content, different bytes -> the earlier bytes are put back;
* changed, and fed by a source named for this run -> kept;
* changed, and not fed by a named source -> put back, and reported as held back.

A full refresh names no source, so nothing is held back; only identical
rewrites are undone. New tables are always kept and reported.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

import pandas as pd

EVERYTHING = "*"

# Source -> the tables in data/outputs it feeds, as filename patterns. Follow
# run_forecast.py: a table belongs to a source when that source's data reaches
# it, directly or through a later step.
#   acs, ksde   the base population every state table is computed from
#   laus, ssa   also feed the participation model (run_forecast.py step 15)
#   qcew        the sector model only
SOURCE_OUTPUTS: dict[str, tuple[str, ...]] = {
    "acs":           (EVERYTHING,),
    "ksde":          (EVERYTHING,),
    "qcew":          ("sector_projections_s*.parquet", "state_sector_projection_s*.parquet",
                      "state_total_projection_s*.parquet"),
    "laus":          ("laus_s*.parquet", "participation_s*.parquet", "projections_effective_s*.parquet"),
    "jolts":         ("jolts.parquet", "jolts_vacancy_rates.parquet"),
    "ipeds":         ("ipeds_s*.parquet", "ipeds_by_sector_s*.parquet"),
    "cbp":           ("cbp_s*.parquet", "cbp_estab_trends_s*.parquet"),
    "lodes":         ("lodes_s*.parquet", "commute_metrics_s*.parquet", "commute_snapshot_s*.parquet"),
    "oes":           ("oes_state_s*.parquet", "oes_by_sector.parquet", "oews_pay_percentiles_s*.parquet"),
    "onet":          ("occupation_skill_profile.parquet", "onet_*.parquet", "oews_pay_percentiles_s*.parquet"),
    "pc":            ("pc_occ_proj_s*.parquet", "pc_occ_by_sector_s*.parquet"),
    "ssa":           ("ssa_disability_s*.parquet", "participation_s*.parquet",
                      "projections_effective_s*.parquet"),
    "kdol-labforce": ("kdol_labforce_*_s*.parquet",),
    "bls-proj":      ("bls_proj_occupations.parquet", "bls_proj_sector_outlook.parquet"),
    "kdol-proj":     ("ks_proj_*.parquet", "ks_occ_*.parquet"),
}
# "--sources none" is how the manual-download routines run: no cache is
# cleared and the hand-placed files are parsed. It may change any table a
# manual source feeds, and nothing else.
MANUAL_SOURCES = ("ssa", "kdol-labforce", "bls-proj", "kdol-proj")
SOURCE_OUTPUTS["none"] = tuple(dict.fromkeys(p for s in MANUAL_SOURCES for p in SOURCE_OUTPUTS[s]))


def allowed_patterns(source_names: list[str] | None) -> tuple[str, ...]:
    """Patterns a run may change. ``None`` (a full refresh) may change everything."""
    if source_names is None:
        return (EVERYTHING,)
    unknown = [n for n in source_names if n not in SOURCE_OUTPUTS]
    if unknown:
        raise KeyError(f"No output scope is defined for source(s): {', '.join(unknown)}")
    return tuple(dict.fromkeys(p for n in source_names for p in SOURCE_OUTPUTS[n]))


def same_content(before: Path, after: Path) -> bool:
    """True when two files hold the same data, whatever their bytes."""
    if before.read_bytes() == after.read_bytes():
        return True
    if before.suffix != ".parquet" or after.suffix != ".parquet":
        return False
    try:
        old, new = pd.read_parquet(before), pd.read_parquet(after)
        return list(old.columns) == list(new.columns) and bool(old.equals(new))
    except Exception:
        # Unreadable or not comparable: treat as changed. For a table outside
        # the run's scope that restores the earlier copy, which is the safe side.
        return False


def _shape(path: Path) -> str:
    if path.suffix != ".parquet":
        return f"{path.stat().st_size:,} bytes"
    try:
        frame = pd.read_parquet(path)
        return f"{len(frame):,} x {len(frame.columns)}"
    except Exception:
        return "unreadable"


@dataclass
class OutputGuard:
    """Snapshot of ``outputs`` taken before a run, and the rules for settling it afterwards."""
    outputs: Path
    snapshot: Path
    allowed: tuple[str, ...]
    hold_back: bool = True
    changed: dict[str, str] = field(default_factory=dict)       # kept: name -> "before -> after"
    held_back: dict[str, str] = field(default_factory=dict)     # restored: name -> "before -> after"
    identical: set[str] = field(default_factory=set)            # restored: same content, new bytes
    created: set[str] = field(default_factory=set)              # kept: not there before the run
    restore_failed: dict[str, str] = field(default_factory=dict)

    @classmethod
    def take(cls, outputs: Path, snapshot: Path, source_names: list[str] | None,
             hold_back: bool = True) -> "OutputGuard":
        snapshot.mkdir(parents=True, exist_ok=True)
        if outputs.exists():
            for path in outputs.iterdir():
                if path.is_file():
                    shutil.copy2(path, snapshot / path.name)
        return cls(outputs, snapshot, allowed_patterns(source_names), hold_back)

    def in_scope(self, name: str) -> bool:
        return any(fnmatch(name, pattern) for pattern in self.allowed)

    def _restore(self, name: str) -> bool:
        try:
            shutil.copy2(self.snapshot / name, self.outputs / name)
            return True
        except OSError as exc:
            self.restore_failed[name] = str(exc.strerror or exc)
            return False

    def settle(self) -> None:
        """Compare every table with its snapshot and apply the rules. Safe to call after each state."""
        before = {p.name for p in self.snapshot.iterdir() if p.is_file()}
        now = {p.name for p in self.outputs.iterdir() if p.is_file()}
        self.created |= now - before
        for name in sorted(before):
            old, new = self.snapshot / name, self.outputs / name
            if not new.exists():
                # The pipeline never removes a table; put a vanished one back.
                if self._restore(name):
                    self.held_back[name] = f"{_shape(old)} -> removed by the run"
                continue
            if old.read_bytes() == new.read_bytes():
                continue
            if same_content(old, new):
                if self._restore(name):
                    self.identical.add(name)
            elif self.in_scope(name) or not self.hold_back:
                self.changed[name] = f"{_shape(old)} -> {_shape(new)}"
            else:
                detail = f"{_shape(old)} -> {_shape(new)}"
                if self._restore(name):
                    self.held_back[name] = detail

    def report(self, scope_label: str) -> list[str]:
        """Human-readable lines for the end of the run."""
        lines = [f"=== Output tables ({scope_label}) ==="]
        if self.changed:
            lines.append(f"  Changed and kept ({len(self.changed)}):")
            lines += [f"    {name}  ({detail})" for name, detail in sorted(self.changed.items())]
        else:
            lines.append("  Changed and kept: none")
        if self.created:
            lines.append(f"  New tables kept ({len(self.created)}): {', '.join(sorted(self.created))}")
        if self.identical:
            lines.append(f"  Rewritten with the same content and put back byte for byte: {len(self.identical)}")
        if self.held_back:
            lines.append(f"  HELD BACK ({len(self.held_back)}): changed in content, but not fed by {scope_label}. "
                         "The earlier copies were restored:")
            lines += [f"    {name}  ({detail})" for name, detail in sorted(self.held_back.items())]
            lines.append("    These differences come from code or other-source changes made since the tables "
                         "were last committed. They need a review of their own: run a full refresh (no "
                         "--sources), or repeat this run with --allow-unrelated-changes, to produce them.")
        if self.restore_failed:
            lines.append(f"  !! COULD NOT RESTORE ({len(self.restore_failed)}); these still hold the run's output:")
            lines += [f"    {name}  ({error})" for name, error in sorted(self.restore_failed.items())]
        return lines

    def discard(self) -> None:
        shutil.rmtree(self.snapshot, ignore_errors=True)
