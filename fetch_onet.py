"""
fetch_onet.py
Download the O*NET database release and cache the files the skills views use.

The O*NET Resource Center publishes the database as one CSV ZIP per release
(about 16 MB). This collector fetches it once, checks that the ZIP's Read Me
names the expected release, and writes long parquet tables to
``data/onet_cache/``. Every cached file carries the release in its name, so a
new release can never hide behind an old file.

Release 30.3 (May 2026) changed the file set: Skills became Essential Skills
plus Transferable Skills, Technology Skills became Software Skills, and Tools
Used stopped being published. The 30.2 Tools Used file (the last release with
tools) is kept as a pinned manual source in ``data/onet_manual/``.

Attribution (CC BY 4.0) is in ``ONET_ATTRIBUTION``; every view that shows
O*NET data must print it. "O*NET" is a trademark and is used only as an
adjective ("O*NET data", "the O*NET database").

Usage:
    python fetch_onet.py              # fetch release, crosswalk and tools archive
    python fetch_onet.py --check      # only report the current production release
"""
from __future__ import annotations

import argparse
import io
import re
import zipfile
from pathlib import Path

import pandas as pd
import requests

from bulk_cache import cached_download

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "data" / "onet_cache"
MANUAL_DIR = BASE_DIR / "data" / "onet_manual"
CROSSWALK_PATH = BASE_DIR / "crosswalks" / "onet_soc2019_soc2018.csv"

ONET_RELEASE = "31.0"   # raise only after the O*NET Center publishes a release
TOOLS_RELEASE = "30.2"  # last release that published Tools Used
_R = ONET_RELEASE.replace(".", "_")
ZIP_URL = f"https://www.onetcenter.org/dl_files/database/db_{_R}_csv.zip"
CROSSWALK_URL = "https://www.onetcenter.org/taxonomy/2019/soc/2019_to_SOC_Crosswalk.csv?fmt=csv"
TOOLS_URL = "https://www.onetcenter.org/dl_files/database/db_30_2_text/Tools%20Used.txt"
RELEASES_URL = "https://www.onetcenter.org/db_releases.html"
_HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; workforce-forecast/1.0)"}

ONET_ATTRIBUTION = (
    f"This page includes information from the O*NET® {ONET_RELEASE} Database by the U.S. Department of "
    "Labor, Employment and Training Administration (USDOL/ETA). Used under the CC BY 4.0 license. "
    "O*NET® is a trademark of USDOL/ETA. WSU Tech has modified all or some of this information. "
    "USDOL/ETA has not approved, endorsed, or tested these modifications. Occupation codes are mapped to "
    "SOC 2018 with the O*NET-SOC 2019 to 2018 SOC crosswalk from the O*NET Resource Center by USDOL/ETA, "
    f"used under the CC BY 4.0 license. Tool examples come from the O*NET® {TOOLS_RELEASE} Database "
    "(February 2026), the last release that published Tools Used."
)
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"

# Rated domains: file name in the release ZIP -> skill_type
RATED_FILES = {
    "essential_skills.csv": "essential_skill",
    "transferable_skills.csv": "transferable_skill",
    "knowledge.csv": "knowledge",
    "abilities.csv": "ability",
    "work_activities.csv": "work_activity",
}
OTHER_FILES = ("occupation_data.csv", "job_zones.csv", "software_skills.csv",
               "related_occupations.csv", "job_titles.csv", "sample_of_reported_titles.csv")


def cache_path(name: str, release: str = ONET_RELEASE) -> Path:
    return CACHE_DIR / f"onet_{release.replace('.', '_')}_{name}.parquet"


def _get(url: str, timeout: int = 300) -> bytes:
    resp = requests.get(url, headers=_HTTP_HEADERS, timeout=timeout)
    resp.raise_for_status()
    return resp.content


def _read_csv(data: bytes, sep: str = ",") -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, sep=sep, encoding="utf-8")


def release_members(zip_bytes: bytes, release: str = ONET_RELEASE) -> dict[str, pd.DataFrame]:
    """Read the needed CSVs from a release ZIP, refusing a ZIP for another release."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        by_base = {Path(n).name.lower(): n for n in zf.namelist()}
        readme = next((n for b, n in by_base.items() if b.startswith("read me")), None)
        if readme is None:
            raise ValueError("O*NET ZIP has no Read Me file; refusing an unverified archive")
        text = zf.read(readme).decode("utf-8", errors="replace")
        if f"O*NET {release} Database" not in text:
            raise ValueError(f"O*NET ZIP Read Me does not name release {release}")
        out = {}
        for name in list(RATED_FILES) + list(OTHER_FILES):
            if name not in by_base:
                raise ValueError(f"O*NET {release} ZIP is missing {name}")
            out[name] = _read_csv(zf.read(by_base[name]))
    return out


def tidy_ratings(members: dict[str, pd.DataFrame], release: str = ONET_RELEASE) -> pd.DataFrame:
    """One long table of every rated domain, keeping every flag and provenance column."""
    frames = []
    for name, skill_type in RATED_FILES.items():
        df = members[name].rename(columns={
            "O*NET-SOC Code": "onet_code", "Title": "onet_title", "Element ID": "element_id",
            "Element Name": "element_name", "Scale ID": "scale_id", "Data Value": "value",
            "N": "n", "Standard Error": "standard_error", "Recommend Suppress": "recommend_suppress",
            "Not Relevant": "not_relevant", "Date": "rating_date", "Domain Source": "domain_source"})
        df = df[df.scale_id.isin(["IM", "LV"])].copy()
        df["skill_type"] = skill_type
        frames.append(df[["onet_code", "onet_title", "skill_type", "element_id", "element_name", "scale_id",
                          "value", "n", "standard_error", "recommend_suppress", "not_relevant",
                          "rating_date", "domain_source"]])
    out = pd.concat(frames, ignore_index=True)
    for col in ("value", "n", "standard_error"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out["release_id"] = release
    return out


def tidy_occupations(members: dict[str, pd.DataFrame], release: str = ONET_RELEASE) -> pd.DataFrame:
    occ = members["occupation_data.csv"].rename(columns={
        "O*NET-SOC Code": "onet_code", "Title": "onet_title", "Description": "description"})
    jz = members["job_zones.csv"].rename(columns={"O*NET-SOC Code": "onet_code", "Job Zone": "job_zone"})
    out = occ[["onet_code", "onet_title", "description"]].merge(
        jz[["onet_code", "job_zone"]], on="onet_code", how="left")
    out["job_zone"] = out.job_zone.fillna("")
    out["release_id"] = release
    return out


def tidy_software(members: dict[str, pd.DataFrame], release: str = ONET_RELEASE) -> pd.DataFrame:
    sw = members["software_skills.csv"].rename(columns={
        "O*NET-SOC Code": "onet_code", "Workplace Example": "example", "Element ID": "class_id",
        "Element Name": "class_name", "Hot Technology": "hot_technology", "In Demand": "in_demand"})
    sw = sw[["onet_code", "example", "class_id", "class_name", "hot_technology", "in_demand"]].copy()
    sw["skill_type"] = "software"
    sw["release_id"] = release
    return sw


def tidy_tools(raw: pd.DataFrame) -> pd.DataFrame:
    tools = raw.rename(columns={"O*NET-SOC Code": "onet_code", "Example": "example",
                                "Commodity Code": "class_id", "Commodity Title": "class_name"})
    tools = tools[["onet_code", "example", "class_id", "class_name"]].copy()
    tools["hot_technology"] = "N"
    tools["in_demand"] = "N"
    tools["skill_type"] = "tool"
    tools["release_id"] = TOOLS_RELEASE
    return tools


def tidy_related(members: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rel = members["related_occupations.csv"].rename(columns={
        "O*NET-SOC Code": "onet_code", "Related O*NET-SOC Code": "related_code",
        "Relatedness Tier": "tier", "Index": "rank"})
    rel = rel[["onet_code", "related_code", "tier", "rank"]].copy()
    rel["rank"] = pd.to_numeric(rel["rank"], errors="coerce").astype("Int64")
    return rel


def tidy_titles(members: dict[str, pd.DataFrame]) -> pd.DataFrame:
    jt = members["job_titles.csv"]
    a = jt.rename(columns={"O*NET-SOC Code": "onet_code", "Job Title": "job_title"})[["onet_code", "job_title"]]
    a["title_source"] = "job_titles"
    rt = members["sample_of_reported_titles.csv"].rename(columns={
        "O*NET-SOC Code": "onet_code", "Reported Job Title": "job_title"})[["onet_code", "job_title"]]
    rt["title_source"] = "reported_titles"
    out = pd.concat([a, rt], ignore_index=True)
    out["job_title"] = out.job_title.str.strip()
    return out[out.job_title.ne("")].drop_duplicates(["onet_code", "job_title"]).reset_index(drop=True)


def normalize_crosswalk(raw: pd.DataFrame) -> pd.DataFrame:
    out = raw.rename(columns={"O*NET-SOC 2019 Code": "onet_code", "O*NET-SOC 2019 Title": "onet_title",
                              "2018 SOC Code": "soc_code", "2018 SOC Title": "soc_title"})
    out = out[["onet_code", "onet_title", "soc_code", "soc_title"]].apply(lambda s: s.str.strip())
    if out.onet_code.duplicated().any():
        raise ValueError("O*NET-SOC crosswalk maps an O*NET code to more than one SOC code")
    if not out.soc_code.str.fullmatch(r"\d{2}-\d{4}").all():
        raise ValueError("O*NET-SOC crosswalk has a malformed SOC 2018 code")
    return out.sort_values("onet_code").reset_index(drop=True)


def load_crosswalk() -> pd.DataFrame:
    return pd.read_csv(CROSSWALK_PATH, dtype=str, keep_default_na=False)


def latest_release() -> str | None:
    """The production release named on the releases page. Warn-only: never auto-adopt."""
    try:
        html = _get(RELEASES_URL, timeout=60).decode("utf-8", errors="replace")
    except requests.RequestException:
        return None
    match = re.search(r"current production release of the O\*NET database is\s+(\d+\.\d+)", html)
    return match.group(1) if match else None


def fetch_all(force: bool = False) -> dict[str, Path]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    written = {}
    targets = {n: cache_path(n) for n in ("ratings", "occupations", "software", "related", "titles")}
    if force or not all(p.exists() for p in targets.values()):
        zip_bytes = cached_download(f"onet_db_{_R}_csv.zip", lambda: _get(ZIP_URL, timeout=600))
        members = release_members(zip_bytes)
        tables = {"ratings": tidy_ratings(members), "occupations": tidy_occupations(members),
                  "software": tidy_software(members), "related": tidy_related(members),
                  "titles": tidy_titles(members)}
        for name, frame in tables.items():
            frame.to_parquet(targets[name], index=False)
            written[name] = targets[name]
    tools_path = MANUAL_DIR / "tools_used_30_2.txt"
    if force or not tools_path.exists():
        data = _get(TOOLS_URL)
        if not data.startswith(b"O*NET-SOC Code"):
            raise ValueError("Tools Used archive did not return the expected tab-separated file")
        tools_path.write_bytes(data)
        written["tools"] = tools_path
    if force or not CROSSWALK_PATH.exists():
        normalize_crosswalk(_read_csv(_get(CROSSWALK_URL))).to_csv(CROSSWALK_PATH, index=False)
        written["crosswalk"] = CROSSWALK_PATH
    return written


def load_tools() -> pd.DataFrame:
    path = MANUAL_DIR / "tools_used_30_2.txt"
    if not path.exists():
        return pd.DataFrame(columns=["onet_code", "example", "class_id", "class_name",
                                     "hot_technology", "in_demand", "skill_type", "release_id"])
    return tidy_tools(pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False, encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="only report the current production release")
    ap.add_argument("--force", action="store_true", help="re-download even when cached")
    args = ap.parse_args()
    latest = latest_release()
    if latest and latest != ONET_RELEASE:
        print(f"[onet] WARNING: the O*NET Center lists release {latest}; the pipeline is pinned to "
              f"{ONET_RELEASE}. Review the release notes before raising ONET_RELEASE.")
    else:
        print(f"[onet] pinned release {ONET_RELEASE}; site reports {latest or 'unknown'}")
    if args.check:
        return 0
    for name, path in fetch_all(force=args.force).items():
        print(f"[onet] wrote {name}: {path.relative_to(BASE_DIR)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
