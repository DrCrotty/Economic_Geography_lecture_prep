"""
02_download_acs.py
------------------
Downloads American Community Survey (ACS) 5-Year estimates for Texas
census tracts using the Census Bureau API.

Variables pulled (ACS 2022 5-Year, Table B01001 + B03002 + B19013 + B23025):
  Population & Age:
    B01001_001E  – Total population
    B01002_001E  – Median age

  Race/Ethnicity (B03002):
    B03002_003E  – White alone, not Hispanic
    B03002_004E  – Black or African American alone
    B03002_006E  – Asian alone
    B03002_012E  – Hispanic or Latino

  Income:
    B19013_001E  – Median household income

  Labor Force / Employment (B23025):
    B23025_002E  – In labor force
    B23025_004E  – Civilian employed
    B23025_005E  – Civilian unemployed
    B23025_007E  – Not in labor force

Output: ../data/tx_acs_tracts.csv

Usage:
    python 02_download_acs.py --api-key YOUR_CENSUS_API_KEY
"""

import argparse
import sys
import time
import requests
import pandas as pd
from pathlib import Path

# ── Configuration ─────────────────────────────────────────────────────────────
ACS_YEAR = 2022             # most recent ACS 5-year release
ACS_DATASET = "acs/acs5"
TX_FIPS = "48"

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)
OUTPUT_CSV = DATA_DIR / "tx_acs_tracts.csv"

CENSUS_API_BASE = "https://api.census.gov/data"

# ACS variables to fetch
ACS_VARS = [
    "NAME",
    # Population
    "B01001_001E",   # Total population
    "B01002_001E",   # Median age
    # Race / ethnicity
    "B03002_003E",   # White alone, not Hispanic
    "B03002_004E",   # Black or African American alone
    "B03002_006E",   # Asian alone
    "B03002_012E",   # Hispanic or Latino (any race)
    # Income
    "B19013_001E",   # Median household income
    # Labor force
    "B23025_002E",   # In labor force (16+)
    "B23025_004E",   # Civilian employed
    "B23025_005E",   # Civilian unemployed
    "B23025_007E",   # Not in labor force
    # Educational attainment (B15003)
    "B15003_001E",   # Population 25+
    "B15003_022E",   # Bachelor's degree
    "B15003_023E",   # Master's degree
    "B15003_024E",   # Professional degree
    "B15003_025E",   # Doctoral degree
]

# Human-readable column names after download
RENAME = {
    "B01001_001E": "total_pop",
    "B01002_001E": "median_age",
    "B03002_003E": "pop_white_nh",
    "B03002_004E": "pop_black",
    "B03002_006E": "pop_asian",
    "B03002_012E": "pop_hispanic",
    "B19013_001E": "median_hh_income",
    "B23025_002E": "labor_force",
    "B23025_004E": "employed",
    "B23025_005E": "unemployed",
    "B23025_007E": "not_in_labor_force",
    "B15003_001E": "pop_25plus",
    "B15003_022E": "bachelors",
    "B15003_023E": "masters",
    "B15003_024E": "professional_deg",
    "B15003_025E": "doctoral",
}


def fetch_acs(api_key: str) -> pd.DataFrame:
    """Pull ACS 5-year tract-level data for all Texas tracts."""
    vars_param = ",".join(ACS_VARS)
    url = (
        f"{CENSUS_API_BASE}/{ACS_YEAR}/{ACS_DATASET}"
        f"?get={vars_param}"
        f"&for=tract:*"
        f"&in=state:{TX_FIPS}"
        f"&key={api_key}"
    )

    print(f"  Requesting ACS {ACS_YEAR} 5-Year for Texas tracts …")
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()

    data = resp.json()
    headers = data[0]
    rows = data[1:]
    df = pd.DataFrame(rows, columns=headers)

    # Build a GEOID matching the TIGER/LODES format: state+county+tract (11 digits)
    df["GEOID"] = df["state"] + df["county"] + df["tract"]

    # Convert numeric columns
    numeric_cols = [c for c in ACS_VARS if c != "NAME"]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Rename to friendly names
    df = df.rename(columns=RENAME)

    # Derived metrics
    df["unemployment_rate"] = (
        df["unemployed"] / df["labor_force"].replace(0, float("nan"))
    ).round(4)
    df["pct_white_nh"] = (
        df["pop_white_nh"] / df["total_pop"].replace(0, float("nan"))
    ).round(4)
    df["pct_black"] = (
        df["pop_black"] / df["total_pop"].replace(0, float("nan"))
    ).round(4)
    df["pct_asian"] = (
        df["pop_asian"] / df["total_pop"].replace(0, float("nan"))
    ).round(4)
    df["pct_hispanic"] = (
        df["pop_hispanic"] / df["total_pop"].replace(0, float("nan"))
    ).round(4)
    df["pct_college_plus"] = (
        (df["bachelors"] + df["masters"] + df["professional_deg"] + df["doctoral"])
        / df["pop_25plus"].replace(0, float("nan"))
    ).round(4)
    df["labor_force_participation"] = (
        df["labor_force"] / df["total_pop"].replace(0, float("nan"))
    ).round(4)

    print(f"  Retrieved {len(df):,} census tracts.")
    return df


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download ACS 5-Year tract data for Texas."
    )
    parser.add_argument(
        "--api-key",
        required=True,
        help="Census Bureau API key (https://api.census.gov/data/key_signup.html)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    print("=" * 60)
    print(f"ACS Download  |  Texas tracts  |  Year: {ACS_YEAR}")
    print("=" * 60)

    df = fetch_acs(args.api_key)

    # Keep only needed columns for the maps
    keep = (
        ["GEOID", "NAME", "state", "county", "tract"]
        + list(RENAME.values())
        + [
            "unemployment_rate",
            "pct_white_nh",
            "pct_black",
            "pct_asian",
            "pct_hispanic",
            "pct_college_plus",
            "labor_force_participation",
        ]
    )
    # Only keep columns that actually exist
    keep = [c for c in keep if c in df.columns]
    df = df[keep]

    df.to_csv(OUTPUT_CSV, index=False)
    print(f"\nSaved → {OUTPUT_CSV.name}  ({len(df):,} rows)")
