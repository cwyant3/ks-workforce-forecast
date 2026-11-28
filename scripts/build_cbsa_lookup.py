"""Normalize the Census Bureau CBSA delineation workbook into the tracked county lookup.

Source: U.S. Census Bureau, "List 1. Core Based Statistical Areas (CBSAs),
Metropolitan Divisions, and Combined Statistical Areas (CSAs), July 2023",
prepared from OMB Bulletin No. 23-01 (July 21, 2023).

    python scripts/build_cbsa_lookup.py            # rewrite the CSV and provenance
    python scripts/build_cbsa_lookup.py --check    # fail if the tracked CSV differs

Every county row of the workbook is kept, for all states and Puerto Rico, with
the published titles unchanged. Nothing is inferred or added.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CROSSWALKS = ROOT / "crosswalks"
WORKBOOK = CROSSWALKS / "list1_2023.xlsx"
LOOKUP = CROSSWALKS / "cbsa_delineation_202307.csv"
PROVENANCE = CROSSWALKS / "cbsa_delineation_202307-provenance.json"
SOURCE_URL = ("https://www2.census.gov/programs-surveys/metro-micro/geographies/"
              "reference-files/2023/delineation-files/list1_2023.xlsx")
COLUMNS = {
    "CBSA Code": "cbsa_code",
    "Metropolitan Division Code": "metro_division_code",
    "CSA Code": "csa_code",
    "CBSA Title": "cbsa_title",
    "Metropolitan/Micropolitan Statistical Area": "area_type",
    "Metropolitan Division Title": "metro_division_title",
    "CSA Title": "csa_title",
    "County/County Equivalent": "county_name",
    "State Name": "state_name",
    "FIPS State Code": "state_fips",
    "FIPS County Code": "county_fips",
    "Central/Outlying County": "central_outlying",
}
TITLE = "List 1. CORE BASED STATISTICAL AREAS (CBSAs), METROPOLITAN DIVISIONS, AND COMBINED STATISTICAL AREAS (CSAs), JULY 2023"


def normalize(workbook: Path = WORKBOOK) -> pd.DataFrame:
    raw = pd.read_excel(workbook, header=None, dtype=str, engine="openpyxl")
    if raw.iat[1, 0] != TITLE:
        raise ValueError("Unexpected workbook title; review the layout before rebuilding")
    header = raw.iloc[2].tolist()
    if header != list(COLUMNS):
        raise ValueError(f"Unexpected column headings: {header}")
    table = raw.iloc[3:].copy()
    table.columns = list(COLUMNS.values())
    # Rows after the last county are a blank line and two source notes.
    table = table[table.cbsa_code.str.fullmatch(r"\d{5}", na=False)].copy()
    table["county_fips5"] = table.state_fips + table.county_fips
    if not table.county_fips5.str.fullmatch(r"\d{5}").all():
        raise ValueError("A county row lacks a five-digit FIPS code")
    if table.county_fips5.duplicated().any():
        raise ValueError("A county appears in more than one CBSA")
    if not table.area_type.isin(["Metropolitan Statistical Area", "Micropolitan Statistical Area"]).all():
        raise ValueError("Unexpected area type")
    if not table.central_outlying.isin(["Central", "Outlying"]).all():
        raise ValueError("Unexpected central/outlying value")
    if table.groupby("cbsa_code").cbsa_title.nunique().ne(1).any():
        raise ValueError("A CBSA code carries more than one title")
    return table.fillna("").reset_index(drop=True)


def csv_text(table: pd.DataFrame) -> str:
    return table.to_csv(index=False, lineterminator="\n")


def text_sha256(text: str) -> str:
    """Hash of LF-normalized text, so a CRLF checkout verifies the same."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def provenance(table: pd.DataFrame, text: str, retrieved: str) -> dict:
    metro = table[table.area_type.eq("Metropolitan Statistical Area")]
    return {
        "source_url": SOURCE_URL,
        "source_title": TITLE,
        "authority": "OMB Bulletin No. 23-01, July 21, 2023 (2020 Standards for Delineating Core Based Statistical Areas)",
        "prepared_by": "U.S. Census Bureau, Population Division",
        "source_last_modified": "2023-08-04",
        "retrieved": retrieved,
        "original_sha256": hashlib.sha256(WORKBOOK.read_bytes()).hexdigest(),
        "normalized_sha256_lf": text_sha256(text),
        "county_rows": int(len(table)),
        "cbsa_areas": int(table.cbsa_code.nunique()),
        "metropolitan_areas": int(metro.cbsa_code.nunique()),
        "micropolitan_areas": int(table.cbsa_code.nunique() - metro.cbsa_code.nunique()),
        "method": ("Read sheet 1 with the title in row 2 and headings in row 3; keep every row with a "
                   "five-digit CBSA code; rename columns; add county_fips5 = state + county code; "
                   "no rows added, removed or re-titled"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the tracked CSV; write nothing")
    parser.add_argument("--retrieved", default=None, help="retrieval date to record (YYYY-MM-DD)")
    args = parser.parse_args()
    table = normalize()
    text = csv_text(table)
    if args.check:
        tracked = LOOKUP.read_text(encoding="utf-8")
        same = text_sha256(tracked) == text_sha256(text)
        print("tracked lookup matches the workbook" if same else "tracked lookup DIFFERS from the workbook")
        return 0 if same else 1
    retrieved = args.retrieved or json.loads(PROVENANCE.read_text(encoding="utf-8"))["retrieved"]
    LOOKUP.write_text(text, encoding="utf-8", newline="")
    PROVENANCE.write_text(json.dumps(provenance(table, text, retrieved), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(table)} county rows for {table.cbsa_code.nunique()} areas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
