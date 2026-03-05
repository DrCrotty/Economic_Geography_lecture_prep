"""
01_download_lodes.py
--------------------
Downloads LEHD Origin-Destination Employment Statistics (LODES) data for Texas.

LODES data files used:
  - WAC (Workplace Area Characteristics): jobs located in each census block,
    broken down by NAICS industry sector codes (CNS01–CNS20).
  - OD (Origin-Destination): worker home block → work block flows,
    used for the commute connection map.

Census TIGER/Line tract and block shapefiles are also downloaded for spatial joins.

Outputs (written to ../data/):
  tx_wac_<year>.csv         – WAC workplace characteristics
  tx_od_main_<year>.csv     – OD flows (home/work within Texas)
  tx_od_aux_<year>.csv      – OD flows (home in TX, work outside, or vice-versa)
  tx_blocks.zip / tx_blocks.shp   – Census block shapefile (TIGER)
  tx_tracts.zip / tx_tracts.shp   – Census tract shapefile (TIGER)
"""

import os
import io
import zipfile
import requests
import pandas as pd
from pathlib import Path

# ── Configuration ─────────────────────────────────────────────────────────────
LODES_YEAR = 2021          # Most recent stable LODES release
STATE = "tx"               # Texas FIPS abbreviation
LODES_VERSION = "LODES8"   # LODES version 8 (uses 2020 census blocks)

BASE_URL = f"https://lehd.ces.census.gov/data/lodes/{LODES_VERSION}/{STATE}"
TIGER_BASE = "https://www2.census.gov/geo/tiger/TIGER2021"

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)

# Texas FIPS state code
TX_FIPS = "48"


def download_file(url: str, dest: Path, overwrite: bool = False) -> Path:
    """Download a file from *url* to *dest*, skipping if already present."""
    if dest.exists() and not overwrite:
        print(f"  [skip] {dest.name} already exists.")
        return dest
    print(f"  Downloading → {dest.name} …")
    resp = requests.get(url, stream=True, timeout=120)
    resp.raise_for_status()
    with open(dest, "wb") as fh:
        for chunk in resp.iter_content(chunk_size=1 << 20):
            fh.write(chunk)
    print(f"  Saved {dest.stat().st_size / 1e6:.1f} MB")
    return dest


def download_lodes_wac() -> Path:
    """Download WAC (workplace area characteristics) – all jobs by industry."""
    # WAC file: {state}_wac_S000_JT00_{year}.csv.gz
    #   S000 = all workers; JT00 = all job types
    filename = f"{STATE}_wac_S000_JT00_{LODES_YEAR}.csv.gz"
    url = f"{BASE_URL}/wac/{filename}"
    dest = DATA_DIR / f"tx_wac_{LODES_YEAR}.csv.gz"
    download_file(url, dest)

    # Decompress to CSV
    csv_dest = DATA_DIR / f"tx_wac_{LODES_YEAR}.csv"
    if not csv_dest.exists():
        print("  Decompressing WAC …")
        df = pd.read_csv(dest, compression="gzip", dtype={"w_geocode": str})
        df.to_csv(csv_dest, index=False)
        print(f"  WAC rows: {len(df):,}")
    return csv_dest


def download_lodes_od() -> tuple[Path, Path]:
    """Download OD (origin-destination) – home→work block flows."""
    # main = both home and work in state; aux = one end out-of-state
    results = []
    for part in ("main", "aux"):
        filename = f"{STATE}_od_{part}_JT00_{LODES_YEAR}.csv.gz"
        url = f"{BASE_URL}/od/{filename}"
        dest = DATA_DIR / f"tx_od_{part}_{LODES_YEAR}.csv.gz"
        download_file(url, dest)

        csv_dest = DATA_DIR / f"tx_od_{part}_{LODES_YEAR}.csv"
        if not csv_dest.exists():
            print(f"  Decompressing OD {part} …")
            df = pd.read_csv(dest, compression="gzip",
                             dtype={"h_geocode": str, "w_geocode": str})
            df.to_csv(csv_dest, index=False)
            print(f"  OD {part} rows: {len(df):,}")
        results.append(csv_dest)
    return tuple(results)


def download_block_shapefile() -> Path:
    """Download Texas Census block shapefile from TIGER/Line 2021."""
    # TIGER block file: tl_2021_48_tabblock20.zip
    filename = f"tl_2021_{TX_FIPS}_tabblock20.zip"
    url = f"{TIGER_BASE}/TABBLOCK20/{filename}"
    dest = DATA_DIR / filename
    download_file(url, dest)
    return dest


def download_tract_shapefile() -> Path:
    """Download Texas Census tract shapefile from TIGER/Line 2021."""
    filename = f"tl_2021_{TX_FIPS}_tract.zip"
    url = f"{TIGER_BASE}/TRACT/{filename}"
    dest = DATA_DIR / filename
    download_file(url, dest)
    return dest


def extract_zip(zip_path: Path) -> Path:
    """Extract a zip archive into a sub-directory inside DATA_DIR."""
    extract_dir = DATA_DIR / zip_path.stem
    if extract_dir.exists():
        print(f"  [skip] {extract_dir.name}/ already extracted.")
        return extract_dir
    print(f"  Extracting {zip_path.name} …")
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(extract_dir)
    return extract_dir


if __name__ == "__main__":
    print("=" * 60)
    print(f"LODES Data Download  |  Texas  |  Year: {LODES_YEAR}")
    print("=" * 60)

    print("\n[1/4] WAC – Workplace Area Characteristics")
    wac_csv = download_lodes_wac()

    print("\n[2/4] OD – Origin-Destination flows")
    od_main, od_aux = download_lodes_od()

    print("\n[3/4] TIGER – Census Blocks")
    block_zip = download_block_shapefile()
    block_dir = extract_zip(block_zip)

    print("\n[4/4] TIGER – Census Tracts")
    tract_zip = download_tract_shapefile()
    tract_dir = extract_zip(tract_zip)

    print("\nDownload complete.  Files in:", DATA_DIR)
    print("  WAC  :", wac_csv.name)
    print("  OD   :", od_main.name, "|", od_aux.name)
    print("  Blocks:", block_dir.name + "/")
    print("  Tracts:", tract_dir.name + "/")
