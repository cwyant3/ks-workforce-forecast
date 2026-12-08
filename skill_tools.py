"""
skill_tools.py
Skills-to-occupation matcher, career-ladder gaps and a crosswalk-implied program
gap check, all on the committed O*NET tables.

Ported from the 2026-12-08 planning prototype. Decisions recorded with Chris on
2026-12-08 and built in here:
- 49-2094.00 is the automation technician rung for now.
- Robotics Technicians (17-3024.01) is an offshoot path from the same
  background, not a main-line rung.
- The top rung is a skill bundle drawn from the controls family 17-3024.00,
  17-3023.00 and 49-9012.00, earned in any order; completing it marks a worker
  "top-rung pay eligible". The pay headline is the family's Kansas 75th
  percentile, with the 90th shown as headroom.

Thresholds (Importance >= 3, Level gap >= 0.5, 2-of-3 family support, module
sizing) are analyst choices for subject-matter-expert review, not O*NET rules.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations

import numpy as np
import pandas as pd

IMPORTANT = 3.0
LEVEL_MAX = 7.0
GAP_MIN = 0.5
RATING_WEIGHT, TECH_WEIGHT = 0.75, 0.25
HYBRID_MARGIN = 0.02
MATCH_TYPES = ("essential_skill", "transferable_skill", "knowledge")
# Feeder careers (Chris, 2026-12-08): critical skills are the target's important and distinctive skills,
# 12 to 20 of them; O*NET related occupations are the starting point; a feeder is in a lower (or the same)
# Job Zone, pays less in Kansas and leaves a minimum skill gap; other occupations fill in on skill overlap.
CRITICAL_MIN, CRITICAL_MAX = 12, 20   # a cap: 44% of occupations have fewer than 12 such skills
CRITICAL_FLOOR = 5            # below this many, a feeder comparison is not meaningful (analyst choice)
COMMON_SHARE = 2 / 3          # rated important by this share of occupations = common to most jobs
FEEDER_GAP_MIN = 0.3          # mean level shortfall across the critical skills, O*NET level points
FILL_IN_MIN_COVERAGE = 0.75
PAY_UNCHECKED = "Feeder, pay not checked"
FEEDER_ROLES = ("Feeder", PAY_UNCHECKED)
# Related occupations list by O*NET tier first, then coverage (Chris, 2026-12-08).
TIER_ORDER = {"Primary-Short": 0, "Primary-Long": 1, "Supplemental": 2}
# Generic technology terms that match nearly every occupation.
TECH_STOPLIST = {"controllers", "email software", "microsoft office software", "web browser software",
                 "microsoft excel", "microsoft word", "microsoft outlook", "spreadsheet software",
                 "word processing software", "personal computers", "desktop computers", "laptop computers"}

# Analyst-defined grouping of gap elements into module themes. Not O*NET data.
THEMES = {
    "Controls and programming": ["Programming", "Computers and Electronics", "Technology Design",
                                 "Operations Analysis"],
    "Systems troubleshooting": ["Troubleshooting", "Systems Analysis", "Systems Evaluation", "Monitoring",
                                "Complex Problem Solving", "Operations Monitoring",
                                "Judgment and Decision Making", "Critical Thinking"],
    "Electro-mechanical systems": ["Mechanical", "Engineering and Technology", "Design", "Equipment Maintenance",
                                   "Repairing", "Installation", "Equipment Selection", "Operation and Control"],
    "Quality and production": ["Quality Control Analysis", "Production and Processing"],
    "Technical math and science": ["Mathematics", "Mathematics (knowledge)", "Science", "Physics"],
    "Workplace communication (fold into every module)": [
        "Education and Training", "Customer and Personal Service", "English Language", "Reading Comprehension",
        "Active Listening", "Writing", "Speaking", "Instructing", "Coordination", "Active Learning",
        "Learning Strategies"],
}

# The electrician-to-automation ladder (Chris, 2026-12-08).
LADDER = {
    "entry": ["47-2111.00", "49-9041.00", "49-9071.00"],
    "main": [("Industrial electrician", "47-2111.00"), ("Automation technician", "49-2094.00")],
    "top_rung_label": "Automation control specialist (skill bundle)",
    "top_rung_family": ["17-3024.00", "17-3023.00", "49-9012.00"],
    "offshoot": ("Robotics technician", "17-3024.01"),
}


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9+#]+", " ", str(text).lower()).strip() + " "


@dataclass
class SkillSpace:
    """O*NET occupations as vectors over skills and knowledge."""
    long: pd.DataFrame
    occupations: pd.DataFrame
    technology: pd.DataFrame
    titles: pd.DataFrame
    related: pd.DataFrame
    X: pd.DataFrame = field(init=False)
    IM: pd.DataFrame = field(init=False)
    LV: pd.DataFrame = field(init=False)
    w: pd.Series = field(init=False)

    def __post_init__(self):
        d = self.long
        self.IM = d.pivot(index="onet_code", columns="skill_name", values="importance")
        self.LV = d.pivot(index="onet_code", columns="skill_name", values="level").fillna(0.0)
        self.X = (((self.IM - 1) / 4).clip(0, 1) * (self.LV / LEVEL_MAX).clip(0, 1)).fillna(0.0)
        sd = self.X.std()
        self.w = (sd / sd.mean()).clip(lower=0.25)
        self.skill_type = d.drop_duplicates("skill_name").set_index("skill_name").skill_type
        occ = self.occupations.set_index("onet_code")
        self.title = occ.onet_title
        self.soc = occ.soc_code
        self.job_zone = occ.job_zone

    @classmethod
    def from_tables(cls, profile: pd.DataFrame, occupations: pd.DataFrame, technology: pd.DataFrame,
                    titles: pd.DataFrame, related: pd.DataFrame) -> "SkillSpace":
        p = profile[profile.occupation_system.eq("onet_soc_2019") & profile.skill_type.isin(MATCH_TYPES)]
        wide = p.pivot_table(index=["occupation_code", "skill_name", "skill_type"], columns="measure_id",
                             values="value", aggfunc="first").reset_index()
        wide = wide.rename(columns={"occupation_code": "onet_code"}).dropna(subset=["importance"])
        return cls(wide, occupations, technology, titles, related)

    @property
    def skills(self) -> list[str]:
        return list(self.X.columns)

    # ---- matcher -------------------------------------------------------
    def tech_terms(self) -> list[str]:
        ex = self.technology.example.drop_duplicates()
        return sorted(t for t in ex if t.lower() not in TECH_STOPLIST)

    def _tech_score(self, terms: list[str]) -> tuple[pd.Series, dict]:
        codes = self.X.index
        scores = pd.Series(0.0, index=codes)
        hits: dict[str, list[str]] = {c: [] for c in codes}
        if not terms:
            return scores, hits
        tech = self.technology[self.technology.onet_code.isin(codes)]
        ex, kl = tech.example.str.lower(), tech.class_name.str.lower()
        for term in terms:
            t = re.escape(term.lower())
            exact = set(tech.loc[ex.str.contains(t, regex=True), "onet_code"])
            klass = set(tech.loc[kl.str.contains(t, regex=True), "onet_code"]) - exact
            for c in exact:
                scores[c] += 1.0
                hits[c].append(term)
            for c in klass:
                scores[c] += 0.5
                hits[c].append(term + " (class)")
        return scores / len(terms), hits

    def match(self, skills: dict[str, float], tech_terms: list[str] | None = None,
              top: int = 5) -> tuple[pd.DataFrame, dict | None]:
        """Top occupations for a weighted skill set, one per SOC 2018 code."""
        skills = {s: float(v) for s, v in skills.items() if s in self.X.columns and v > 0}
        if not skills:
            return pd.DataFrame(), None
        q = pd.Series(0.0, index=self.X.columns)
        for name, weight in skills.items():
            q[name] = weight
        Xw, qw = self.X * self.w, q * self.w
        cos = (Xw @ qw) / (np.linalg.norm(Xw, axis=1) * np.linalg.norm(qw) + 1e-12)
        terms = [t for t in (tech_terms or []) if t.lower() not in TECH_STOPLIST]
        tech, hits = self._tech_score(terms)
        tw = TECH_WEIGHT if terms else 0.0
        out = pd.DataFrame({"onet_code": self.X.index, "rating_similarity": cos.values,
                            "technology_overlap": tech.reindex(self.X.index).values})
        out["score"] = 100 * ((1 - tw) * out.rating_similarity + tw * out.technology_overlap)
        out["soc_code"] = out.onet_code.map(self.soc)
        best = out.sort_values("score", ascending=False).drop_duplicates("soc_code").head(top).copy()
        rows = []
        for r in best.itertuples():
            im = self.IM.loc[r.onet_code]
            matched = [s for s in skills if im.get(s, 0) >= IMPORTANT]
            need = (self.X.loc[r.onet_code] * (im >= IMPORTANT)).sort_values(ascending=False)
            rows.append({"onet_code": r.onet_code, "title": self.title.get(r.onet_code, ""),
                         "soc_code": r.soc_code, "score": round(r.score, 1),
                         "job_zone": self.job_zone.get(r.onet_code, ""),
                         "matched": matched, "below_important": [s for s in skills if s not in matched],
                         "also_needs": [e for e in need.index if e not in skills and need[e] > 0][:6],
                         "technology_hits": hits.get(r.onet_code, [])})
        return pd.DataFrame(rows), self._hybrid(q, out)

    def _hybrid(self, q: pd.Series, scored: pd.DataFrame, pool: int = 12) -> dict | None:
        top = scored.sort_values("score", ascending=False).drop_duplicates("soc_code").head(pool)
        qw = q * self.w
        best_single = float(top.rating_similarity.max())
        best = None
        for a, b in combinations(top.onet_code, 2):
            if self.soc.get(a) == self.soc.get(b):
                continue
            v = np.maximum(self.X.loc[a], self.X.loc[b]) * self.w
            c = float(v @ qw / (np.linalg.norm(v) * np.linalg.norm(qw) + 1e-12))
            if best is None or c > best[0]:
                best = (c, a, b)
        if best and best[0] - best_single >= HYBRID_MARGIN:
            return {"codes": [best[1], best[2]], "titles": [self.title[best[1]], self.title[best[2]]],
                    "pair_similarity": round(best[0], 3), "best_single_similarity": round(best_single, 3)}
        return None

    def from_text(self, text: str) -> tuple[dict[str, float], list[str], pd.DataFrame]:
        """Rough phrase matching of pasted text (local; nothing leaves the app)."""
        low = _norm(text)
        skills = {e: 1.0 for e in self.X.columns
                  if "(knowledge)" not in e and _norm(e) in low}
        terms = [t for t in self.tech_terms() if len(t) >= 5 and _norm(t) in low]
        jt = self.titles[self.titles.job_title.str.len() >= 12]
        mask = [_norm(t) in low for t in jt.job_title]
        found = jt.loc[mask, ["onet_code", "job_title"]].drop_duplicates()
        return skills, terms, found

    # ---- ladder --------------------------------------------------------
    def base_skills(self, entry: list[str]) -> pd.DataFrame:
        entry = [c for c in entry if c in self.IM.index]
        im = self.IM.loc[entry]
        shared = im.columns[(im >= IMPORTANT).all()]
        lv = self.LV.loc[entry, shared].min()
        out = pd.DataFrame({"element": lv.index, "lowest_level": lv.values})
        out["skill_type"] = out.element.map(self.skill_type)
        return out.sort_values("lowest_level", ascending=False).reset_index(drop=True)

    def gap(self, src: str, dst: str) -> pd.DataFrame:
        g = pd.DataFrame({"importance_next": self.IM.loc[dst], "level_now": self.LV.loc[src],
                          "level_next": self.LV.loc[dst]})
        g["gap"] = g.level_next - g.level_now
        g = g[(g.importance_next >= IMPORTANT) & (g.gap >= GAP_MIN)].copy()
        g["weight"] = g.gap * (g.importance_next - 1) / 4
        g["theme"] = [theme_of(e) for e in g.index]
        return g.sort_values("weight", ascending=False).rename_axis("element").reset_index()

    def new_technology(self, have: list[str], target: list[str], min_support: int = 1) -> pd.DataFrame:
        tech = self.technology
        owned = set(tech.loc[tech.onet_code.isin(have), "example"])
        cand = tech[tech.onet_code.isin(target) & ~tech.example.isin(owned)]
        counts = cand.groupby(["example", "class_name", "skill_type"], as_index=False).agg(
            n=("onet_code", "nunique"), in_demand=("in_demand", "max"), hot=("hot_technology", "max"))
        counts = counts[counts.n >= min_support]
        return counts.sort_values(["skill_type", "in_demand", "hot", "n", "example"],
                                  ascending=[True, False, False, False, True]).reset_index(drop=True)

    def related_tier(self, src: str, dst: str) -> str:
        r = self.related[self.related.onet_code.eq(src) & self.related.related_code.eq(dst)]
        return f"{r.tier.iloc[0]} (rank {r['rank'].iloc[0]})" if len(r) else "not listed as related"

    # ---- feeder careers ------------------------------------------------
    def common_skills(self) -> list[str]:
        """Skills so many occupations rate important that they do not set any one job apart."""
        share = (self.IM >= IMPORTANT).mean()
        return sorted(share[share >= COMMON_SHARE].index)

    def critical_skills(self, target: str, n: int = CRITICAL_MIN) -> pd.DataFrame:
        """The target's important skills, common ones left out, ranked by rating times distinctiveness."""
        im = self.IM.loc[target]
        common = set(self.common_skills())
        keep = [s for s in im.index if im[s] >= IMPORTANT and s not in common]
        score = (self.X.loc[target, keep] * self.w[keep]).sort_values(ascending=False).head(n)
        out = pd.DataFrame({"element": score.index, "importance": im[score.index].values,
                            "level": self.LV.loc[target, score.index].values,
                            "distinctiveness": self.w[score.index].values, "score": score.values})
        out["skill_type"] = out.element.map(self.skill_type)
        return out.reset_index(drop=True)

    def coverage(self, target: str, critical: pd.DataFrame, codes: list[str]) -> pd.DataFrame:
        """How much of the target's critical-skill profile each occupation already has."""
        cs = list(critical.element)
        w = self.w[cs].values
        lv_t = self.LV.loc[target, cs].values.clip(min=1e-9)
        codes = [c for c in codes if c in self.IM.index]
        has = (self.IM.loc[codes, cs].fillna(0).values >= IMPORTANT)
        lv = self.LV.loc[codes, cs].values
        depth = np.where(has, np.minimum(lv / lv_t, 1.0), 0.0)
        short = np.where(has, np.clip(lv_t - lv, 0, None), lv_t)
        return pd.DataFrame({"onet_code": codes, "coverage": depth @ w / w.sum(),
                             "mean_gap": short @ w / w.sum(),
                             "n_ready": (has & (lv_t - lv < GAP_MIN)).sum(axis=1),
                             "n_critical": len(cs)})

    def _related_to(self, target: str) -> pd.DataFrame:
        r = self.related
        out = r[r.onet_code.eq(target)].rename(columns={"related_code": "code"})[["code", "tier", "rank"]]
        back = r[r.related_code.eq(target)].rename(columns={"onet_code": "code"})[["code", "tier", "rank"]]
        out = out.assign(listed="target lists it")
        back = back.assign(listed="it lists the target")
        both = pd.concat([out, back], ignore_index=True)
        n = both.groupby("code").code.transform("size")
        both.loc[n > 1, "listed"] = "both"
        return both.drop_duplicates("code").rename(columns={"code": "onet_code"})

    def feeders(self, target: str, n: int = CRITICAL_MIN, pay: pd.Series | None = None,
                strict_zone: bool = False, fill_ins: int = 10) -> dict:
        """Occupations that build into the target: O*NET related ones first, then skill-overlap fill-ins.

        pay maps SOC code to Kansas median annual pay. A rule whose pay figure is missing is not applied.
        """
        critical = self.critical_skills(target, n)
        pay = pay if pay is not None else pd.Series(dtype=float)
        jz_t, pay_t = pd.to_numeric(self.job_zone.get(target), errors="coerce"), pay.get(self.soc.get(target))
        soc_t = self.soc.get(target)
        if len(critical) < CRITICAL_FLOOR:
            return {"critical": critical, "related": pd.DataFrame(), "fill_ins": pd.DataFrame(),
                    "job_zone": jz_t, "pay": pay_t, "too_few": True}

        def classify(frame: pd.DataFrame) -> pd.DataFrame:
            f = frame.copy()
            f["title"] = f.onet_code.map(self.title)
            f["soc_code"] = f.onet_code.map(self.soc)
            f["job_zone"] = pd.to_numeric(f.onet_code.map(self.job_zone), errors="coerce")
            f["pay"] = f.soc_code.map(pay)
            zone_lower = f.job_zone < jz_t
            zone_ok = zone_lower if strict_zone else f.job_zone <= jz_t
            f["pay_checked"] = f.pay.notna() & pd.notna(pay_t)
            pays_less = (f.pay < pay_t) | ~f.pay_checked
            gap_ok = f.mean_gap >= FEEDER_GAP_MIN
            beyond = (f.job_zone > jz_t) | (f.pay_checked & (f.pay > pay_t))
            passes = zone_ok & pays_less & gap_ok
            f["role"] = np.select([passes & f.pay_checked, passes, beyond],
                                  ["Feeder", PAY_UNCHECKED, "Step beyond"], "Peer")
            reasons = []
            for r, z, p, g in zip(f.itertuples(), zone_ok, pays_less, gap_ok):
                why = []
                if not z:
                    why.append("higher Job Zone" if r.job_zone > jz_t else "same Job Zone")
                if not p:
                    why.append("pays as much or more in Kansas")
                if not g:
                    why.append("about the same skill levels")
                reasons.append("; ".join(why))
            f["reasons"] = reasons
            return f

        rel = self._related_to(target)
        rel = rel[rel.onet_code.isin(self.IM.index) & rel.onet_code.ne(target)]
        related = classify(rel.merge(self.coverage(target, critical, list(rel.onet_code)), on="onet_code"))
        related = related[related.soc_code.ne(soc_t)]
        related["order"] = related.role.map({"Feeder": 0, PAY_UNCHECKED: 0, "Peer": 1, "Step beyond": 2})
        related["tier_order"] = related.tier.map(TIER_ORDER).fillna(len(TIER_ORDER))
        related = related.sort_values(["order", "tier_order", "coverage"], ascending=[True, True, False]).drop(
            columns=["order", "tier_order"])

        others = [c for c in self.IM.index if c != target and c not in set(rel.onet_code)]
        fill = classify(self.coverage(target, critical, others))
        fill = fill[fill.role.isin(FEEDER_ROLES) & (fill.coverage >= FILL_IN_MIN_COVERAGE) & fill.soc_code.ne(soc_t)
                    & ~fill.soc_code.isin(related.soc_code)]
        fill = fill.sort_values("coverage", ascending=False).drop_duplicates("soc_code").head(fill_ins)
        return {"critical": critical, "related": related.reset_index(drop=True),
                "fill_ins": fill.reset_index(drop=True), "job_zone": jz_t, "pay": pay_t, "too_few": False}

    def bundle(self, base: str, family: list[str], min_support: int = 2) -> pd.DataFrame:
        """Elements that together define a top rung, earned in any order."""
        family = [c for c in family if c in self.IM.index]
        im, lv = self.IM.loc[family], self.LV.loc[family]
        support = (im >= IMPORTANT).sum()
        target = lv.where(im >= IMPORTANT).max()
        rows = []
        for e in self.X.columns:
            if support[e] < min_support or pd.isna(target[e]):
                continue
            gap = target[e] - self.LV.loc[base, e]
            if gap >= GAP_MIN:
                rows.append({"element": e, "level_now": self.LV.loc[base, e], "level_target": target[e],
                             "gap": gap, "support": int(support[e]),
                             "raised_by": [c for c in family if im.loc[c, e] >= IMPORTANT
                                           and lv.loc[c, e] - self.LV.loc[base, e] >= GAP_MIN],
                             "weight": gap * (im[e].max() - 1) / 4})
        g = pd.DataFrame(rows, columns=["element", "level_now", "level_target", "gap", "support",
                                        "raised_by", "weight"])
        g["theme"] = [theme_of(e) for e in g.element]
        return g.sort_values("weight", ascending=False).reset_index(drop=True)


def theme_of(element: str) -> str:
    return next((t for t, els in THEMES.items() if element in els), "Other")


def modules(gaps: pd.DataFrame, two_week_threshold: float = 1.5) -> pd.DataFrame:
    """Group gap elements into themed modules. Sizing is a placeholder for SME review."""
    if gaps.empty:
        return pd.DataFrame(columns=["theme", "elements", "gap_load", "proposed_length"])
    out = gaps.groupby("theme").agg(elements=("element", list), gap_load=("weight", "sum")).reset_index()
    out["gap_load"] = out.gap_load.round(2)
    out["proposed_length"] = np.where(out.theme.str.startswith("Workplace communication"),
                                      "folded into other modules",
                                      np.where(out.gap_load > two_week_threshold, "2 weeks", "1 week"))
    return out.sort_values("gap_load", ascending=False).reset_index(drop=True)


def pay_band(pay: pd.DataFrame, socs: list[str]) -> pd.DataFrame:
    """Kansas OEWS annual percentiles for the given SOCs; unpublished values stay blank."""
    if pay is None or pay.empty:
        return pd.DataFrame()
    rows = pd.DataFrame({"soc_code": socs}).merge(pay, on="soc_code", how="left")
    return rows


def program_skill_coverage(ratings: pd.DataFrame, crosswalk: pd.DataFrame, program_code: str) -> pd.DataFrame:
    """Tier A: skills the program's related occupations (CIP-SOC membership) rate important."""
    socs = set(crosswalk.loc[crosswalk.program_code.eq(program_code), "occupation_code"])
    r = ratings[ratings.soc_code.isin(socs)]
    if r.empty:
        return pd.DataFrame(columns=["skill_id", "skill_name", "related_occupations",
                                     "important_in", "max_level"])
    out = r.groupby(["skill_id", "skill_name", "skill_type", "skill_category"], as_index=False).agg(
        important_in=("important", "sum"), max_level=("level", "max"))
    out["related_occupations"] = r.soc_code.nunique()
    return out


def program_gap(coverage: pd.DataFrame, region_skills: pd.DataFrame, top: int = 20) -> pd.DataFrame:
    """Rank the region's skills and mark whether any related occupation rates each important."""
    reg = region_skills.head(top).copy()
    cov = coverage.set_index("skill_id") if not coverage.empty else pd.DataFrame()
    reg["important_in_related"] = reg.skill_id.map(cov.important_in if not cov.empty else {}).fillna(0).astype(int)
    reg["related_occupations"] = int(coverage.related_occupations.max()) if not coverage.empty else 0
    reg["status"] = np.where(reg.important_in_related > 0, "Implied by related occupations",
                             "Not implied: possible gap")
    return reg
