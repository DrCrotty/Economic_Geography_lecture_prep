"""
03_process_data.py
------------------
Joins LODES WAC workplace data to Census block centroids, then aggregates
to census tracts for summary statistics.  Also samples blocks for the
dot-density rendering (one dot per N jobs per industry).

Outputs (written to ../data/):
  tx_wac_blocks_geo.gpkg    – GeoPackage: blocks with job counts + geometry
  tx_wac_dots.gpkg          – Dot-density sample points (one per N jobs)
  tx_tract_employment.csv   – Tract-level employment totals by industry
  tx_od_tracts.csv          – OD flows aggregated to tract-pair level
"""

import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import geopandas as gpd
from pathlib import Path
from shapely.geometry import Point

# ── Configuration ─────────────────────────────────────────────────────────────
LODES_YEAR = 2021
DOTS_PER_JOBS = 50        # one dot represents this many jobs
RANDOM_SEED = 42
MIN_FLOW = 10             # minimum OD flow (tract pairs) to include in map

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# LODES NAICS sector columns in WAC file (CNS01–CNS20)
# Each column = count of jobs in that NAICS sector 2-digit aggregate
NAICS_SECTORS = {
    "CNS01": ("Agriculture, Forestry, Fishing & Hunting", "#2d6a4f"),
    "CNS02": ("Mining, Quarrying & Oil/Gas Extraction",   "#b5838d"),
    "CNS03": ("Utilities",                                 "#e07a5f"),
    "CNS04": ("Construction",                              "#f2cc8f"),
    "CNS05": ("Manufacturing",                             "#3d405b"),
    "CNS06": ("Wholesale Trade",                           "#81b29a"),
    "CNS07": ("Retail Trade",                              "#f4a261"),
    "CNS08": ("Transportation & Warehousing",              "#264653"),
    "CNS09": ("Information",                               "#2a9d8f"),
    "CNS10": ("Finance & Insurance",                       "#457b9d"),
    "CNS11": ("Real Estate, Rental & Leasing",             "#a8dadc"),
    "CNS12": ("Professional, Scientific & Technical Svcs", "#6d6875"),
    "CNS13": ("Management of Companies & Enterprises",     "#b4c5e4"),
    "CNS14": ("Admin, Support & Waste Management",         "#c9ada7"),
    "CNS15": ("Educational Services",                      "#e9c46a"),
    "CNS16": ("Health Care & Social Assistance",           "#e76f51"),
    "CNS17": ("Arts, Entertainment & Recreation",          "#9b2226"),
    "CNS18": ("Accommodation & Food Services",             "#ae2012"),
    "CNS19": ("Other Services (excl. Public Admin)",       "#94d2bd"),
    "CNS20": ("Public Administration",                     "#0a9396"),
}


def load_block_centroids() -> gpd.GeoDataFrame:
    """Load Texas census block shapefile and compute centroids."""
    block_dir = DATA_DIR / "tl_2021_48_tabblock20"
    shp_file = next(block_dir.glob("*.shp"))
    print(f"  Reading block shapefile: {shp_file.name}")
    blocks = gpd.read_file(shp_file, columns=["GEOID20", "geometry"])
    # Project to Texas Centric Albers Equal Area (EPSG:3083) for area calcs
    blocks = blocks.to_crs(epsg=3083)
    # Centroid in projected CRS, then back to WGS84 for web mapping
    blocks["geometry"] = blocks.geometry.centroid
    blocks = blocks.to_crs(epsg=4326)
    blocks = blocks.rename(columns={"GEOID20": "w_geocode"})
    print(f"  Block centroids: {len(blocks):,}")
    return blocks


def load_wac() -> pd.DataFrame:
    """Load WAC workplace characteristics CSV."""
    wac_path = DATA_DIR / f"tx_wac_{LODES_YEAR}.csv"
    print(f"  Reading WAC: {wac_path.name}")
    df = pd.read_csv(wac_path, dtype={"w_geocode": str})
    # Keep only the 15-char geocode (block), total jobs (C000), and CNS cols
    keep_cols = ["w_geocode", "C000"] + list(NAICS_SECTORS.keys())
    df = df[[c for c in keep_cols if c in df.columns]]
    # Derive tract GEOID (first 11 chars of block geocode)
    df["tract_geoid"] = df["w_geocode"].str[:11]
    print(f"  WAC records: {len(df):,}")
    return df


def join_wac_to_blocks(wac: pd.DataFrame, blocks: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Spatial join WAC job counts to block centroids."""
    merged = blocks.merge(wac, on="w_geocode", how="inner")
    print(f"  Blocks with job data: {len(merged):,}")
    return merged


def build_dot_density(wac_blocks: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Generate dot-density sample points.
    Each industry sector gets one dot per DOTS_PER_JOBS jobs.
    Dots are randomly jittered within a small radius around the block centroid.
    """
    rng = np.random.default_rng(RANDOM_SEED)
    dot_rows = []

    for cns_col, (label, color) in NAICS_SECTORS.items():
        if cns_col not in wac_blocks.columns:
            continue
        subset = wac_blocks[wac_blocks[cns_col] > 0].copy()
        # Number of dots per block = ceil(jobs / DOTS_PER_JOBS)
        subset["n_dots"] = np.maximum(
            1, np.ceil(subset[cns_col] / DOTS_PER_JOBS).astype(int)
        )
        # Expand rows by n_dots
        expanded = subset.loc[subset.index.repeat(subset["n_dots"])].copy()
        expanded = expanded.reset_index(drop=True)

        # Jitter: uniform random offset within ~200 m (≈ 0.0018 deg lat)
        jitter_scale = 0.001
        n = len(expanded)
        lons = expanded.geometry.x.values + rng.uniform(-jitter_scale, jitter_scale, n)
        lats = expanded.geometry.y.values + rng.uniform(-jitter_scale, jitter_scale, n)

        expanded["geometry"] = [Point(x, y) for x, y in zip(lons, lats)]
        expanded["industry_code"] = cns_col
        expanded["industry_label"] = label
        expanded["color"] = color
        dot_rows.append(
            expanded[["w_geocode", "tract_geoid", "industry_code",
                       "industry_label", "color", "geometry"]]
        )

    dots_gdf = gpd.GeoDataFrame(
        pd.concat(dot_rows, ignore_index=True),
        geometry="geometry",
        crs="EPSG:4326",
    )
    print(f"  Dot-density points: {len(dots_gdf):,}")
    return dots_gdf


def aggregate_to_tracts(wac_blocks: gpd.GeoDataFrame) -> pd.DataFrame:
    """Aggregate block-level job counts to census tracts."""
    agg_dict = {"C000": "sum"}
    for cns in NAICS_SECTORS.keys():
        if cns in wac_blocks.columns:
            agg_dict[cns] = "sum"
    tract_emp = (
        wac_blocks.groupby("tract_geoid")
        .agg(agg_dict)
        .reset_index()
        .rename(columns={"tract_geoid": "GEOID", "C000": "total_jobs"})
    )
    # Rename CNS cols to human labels
    tract_emp = tract_emp.rename(
        columns={k: v[0][:40] for k, v in NAICS_SECTORS.items() if k in tract_emp.columns}
    )
    print(f"  Tract employment records: {len(tract_emp):,}")
    return tract_emp


def process_od_flows() -> pd.DataFrame:
    """
    Load OD main file, join block geocodes to tract GEOIDs,
    aggregate to tract-pair level, compute flows per industry.
    """
    od_path = DATA_DIR / f"tx_od_main_{LODES_YEAR}.csv"
    if not od_path.exists():
        print("  OD main file not found – skipping commute flows.")
        return pd.DataFrame()

    print(f"  Reading OD: {od_path.name}")
    od = pd.read_csv(od_path, dtype={"h_geocode": str, "w_geocode": str})

    # Map blocks to tracts
    od["home_tract"] = od["h_geocode"].str[:11]
    od["work_tract"] = od["w_geocode"].str[:11]

    # Aggregate: sum S000 (total workers) and SA01/SA02/SA03 (age groups)
    # and SE01/SE02/SE03 (earnings) and SI01/SI02/SI03 (industry super-sectors)
    agg_cols = {c: "sum" for c in od.columns
                if c.startswith(("S0", "SA", "SE", "SI", "SR", "SS"))
                   and c in od.columns}
    agg_cols = {**{"S000": "sum"}, **agg_cols}

    tract_pairs = (
        od.groupby(["home_tract", "work_tract"])
        .agg({k: v for k, v in agg_cols.items() if k in od.columns})
        .reset_index()
    )

    # Filter to flows meeting minimum threshold
    tract_pairs = tract_pairs[tract_pairs["S000"] >= MIN_FLOW]
    print(f"  Tract-pair OD flows (≥{MIN_FLOW} workers): {len(tract_pairs):,}")
    return tract_pairs


def load_tract_centroids() -> gpd.GeoDataFrame:
    """Load Texas tract centroids for OD arc drawing."""
    tract_dir = DATA_DIR / "tl_2021_48_tract"
    shp_file = next(tract_dir.glob("*.shp"))
    print(f"  Reading tract shapefile: {shp_file.name}")
    tracts = gpd.read_file(shp_file)
    tracts = tracts.to_crs(epsg=4326)
    tracts_cent = tracts.copy()
    tracts_cent["centroid"] = tracts.geometry.to_crs(epsg=3083).centroid.to_crs(epsg=4326)
    tracts_cent["centroid_lon"] = tracts_cent["centroid"].x
    tracts_cent["centroid_lat"] = tracts_cent["centroid"].y
    return tracts_cent[["GEOID", "geometry", "centroid_lon", "centroid_lat"]]


if __name__ == "__main__":
    print("=" * 60)
    print("Processing LODES + TIGER data for Texas")
    print("=" * 60)

    print("\n[1/5] Block centroids")
    blocks = load_block_centroids()

    print("\n[2/5] WAC workplace characteristics")
    wac = load_wac()

    print("\n[3/5] Join WAC → blocks")
    wac_blocks = join_wac_to_blocks(wac, blocks)
    wac_blocks.to_file(DATA_DIR / "tx_wac_blocks_geo.gpkg", driver="GPKG")
    print("  Saved tx_wac_blocks_geo.gpkg")

    print("\n[4/5] Generate dot-density points")
    dots = build_dot_density(wac_blocks)
    dots.to_file(DATA_DIR / "tx_wac_dots.gpkg", driver="GPKG")
    print("  Saved tx_wac_dots.gpkg")

    print("\n[5/5] Aggregate to tracts + OD flows")
    tract_emp = aggregate_to_tracts(wac_blocks)
    tract_emp.to_csv(DATA_DIR / "tx_tract_employment.csv", index=False)
    print("  Saved tx_tract_employment.csv")

    od_tracts = process_od_flows()
    if not od_tracts.empty:
        od_tracts.to_csv(DATA_DIR / "tx_od_tracts.csv", index=False)
        print("  Saved tx_od_tracts.csv")

    print("\nProcessing complete.")
