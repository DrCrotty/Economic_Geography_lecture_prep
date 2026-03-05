"""
05_connection_map.py
--------------------
Builds an interactive commute connection map for Texas showing:

  1. Lines (arcs) between home census tracts and work census tracts,
     color-coded to match NAICS industry colors from the dot-density map.
     - LODES OD SI columns map to industry super-sectors:
         SI01 = Goods-Producing (Agriculture, Mining, Construction, Manufacturing)
         SI02 = Trade, Transportation & Utilities
         SI03 = All Other Services
     - S000 = total workers (used for line weight)

  2. Hover tooltip on each arc showing:
     - Industry category (super-sector or dominant NAICS sector where possible)
     - Home tract → Work tract
     - Straight-line distance (km)
     - Number of workers

  3. Clickable census tract layer with pop-up showing:
     - Tract name / GEOID
     - Total employment (from LODES WAC, aggregated to tract)
     - Top 3 employing industries
     - ACS demographics: population, median age, median HH income,
       unemployment rate, and race/ethnicity breakdown

Output: ../output/tx_commute_connection_map.html
"""

import json
import math
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import geopandas as gpd
import folium
from folium.plugins import MarkerCluster
from pathlib import Path
from shapely.geometry import LineString

# ── Configuration ─────────────────────────────────────────────────────────────
LODES_YEAR = 2021
MIN_FLOW = 25              # minimum workers for a tract-pair arc to be shown
MAX_ARCS = 5000            # cap total arcs to keep HTML browser-friendly
LINE_WEIGHT_SCALE = 0.015  # multiply worker count to get line width
LINE_WEIGHT_MIN = 0.5
LINE_WEIGHT_MAX = 6.0
ARC_OPACITY = 0.55

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

TX_CENTER = [31.0, -100.0]
TX_ZOOM = 6

# Match NAICS colors from the dot-density map
# OD super-sector columns
SI_COLORS = {
    "SI01": ("#3d405b", "Goods-Producing\n(Agric., Mining, Constr., Mfg.)"),
    "SI02": ("#f4a261", "Trade, Transportation & Utilities"),
    "SI03": ("#2a9d8f", "All Other Services"),
    "S000": ("#888888", "All Industries (total)"),
}

# Full NAICS color map (from 03_process_data.py) — used for gradient legend
NAICS_COLORS = {
    "CNS01": ("#2d6a4f", "Agriculture, Forestry, Fishing & Hunting"),
    "CNS02": ("#b5838d", "Mining, Quarrying & Oil/Gas Extraction"),
    "CNS03": ("#e07a5f", "Utilities"),
    "CNS04": ("#f2cc8f", "Construction"),
    "CNS05": ("#3d405b", "Manufacturing"),
    "CNS06": ("#81b29a", "Wholesale Trade"),
    "CNS07": ("#f4a261", "Retail Trade"),
    "CNS08": ("#264653", "Transportation & Warehousing"),
    "CNS09": ("#2a9d8f", "Information"),
    "CNS10": ("#457b9d", "Finance & Insurance"),
    "CNS11": ("#a8dadc", "Real Estate, Rental & Leasing"),
    "CNS12": ("#6d6875", "Professional, Scientific & Technical Svcs"),
    "CNS13": ("#b4c5e4", "Management of Companies & Enterprises"),
    "CNS14": ("#c9ada7", "Admin, Support & Waste Management"),
    "CNS15": ("#e9c46a", "Educational Services"),
    "CNS16": ("#e76f51", "Health Care & Social Assistance"),
    "CNS17": ("#9b2226", "Arts, Entertainment & Recreation"),
    "CNS18": ("#ae2012", "Accommodation & Food Services"),
    "CNS19": ("#94d2bd", "Other Services (excl. Public Admin)"),
    "CNS20": ("#0a9396", "Public Administration"),
}


# ── Helpers ───────────────────────────────────────────────────────────────────
def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line distance between two lat/lon points in km."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


# ── Data loading ──────────────────────────────────────────────────────────────
def load_tract_shapes() -> gpd.GeoDataFrame:
    tract_dir = DATA_DIR / "tl_2021_48_tract"
    shp_file = next(tract_dir.glob("*.shp"))
    tracts = gpd.read_file(shp_file).to_crs(epsg=4326)
    # centroid in projected CRS for accuracy
    proj = tracts.to_crs(epsg=3083)
    tracts["centroid_lat"] = proj.geometry.centroid.to_crs(epsg=4326).y
    tracts["centroid_lon"] = proj.geometry.centroid.to_crs(epsg=4326).x
    return tracts[["GEOID", "NAME", "geometry", "centroid_lat", "centroid_lon"]]


def load_tract_employment() -> pd.DataFrame:
    path = DATA_DIR / "tx_tract_employment.csv"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, dtype={"GEOID": str})
    return df


def load_acs() -> pd.DataFrame:
    path = DATA_DIR / "tx_acs_tracts.csv"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, dtype={"GEOID": str})
    return df


def load_od_flows() -> pd.DataFrame:
    path = DATA_DIR / "tx_od_tracts.csv"
    if not path.exists():
        raise FileNotFoundError(
            f"OD tract file not found: {path}\n"
            "Run 03_process_data.py first."
        )
    df = pd.read_csv(path, dtype={"home_tract": str, "work_tract": str})
    return df


# ── Pop-up content ────────────────────────────────────────────────────────────
def build_tract_popup(row: pd.Series, emp_df: pd.DataFrame, acs_df: pd.DataFrame) -> str:
    """Generate HTML popup content for a census tract polygon click."""
    geoid = row["GEOID"]
    name = row.get("NAME", geoid)

    # Employment summary
    emp = emp_df[emp_df["GEOID"] == geoid] if not emp_df.empty else pd.DataFrame()
    emp_section = ""
    if not emp.empty:
        total_jobs = int(emp["total_jobs"].values[0]) if "total_jobs" in emp.columns else 0
        # Top 3 industries (columns that are NAICS label strings)
        industry_cols = [c for c in emp.columns if c not in ("GEOID", "total_jobs")]
        if industry_cols:
            top3 = (
                emp[industry_cols].iloc[0]
                .sort_values(ascending=False)
                .head(3)
            )
            top3_html = "".join(
                f"<tr><td style='padding:1px 6px;'>{ind[:35]}</td>"
                f"<td style='padding:1px 6px;text-align:right;'>{int(val):,}</td></tr>"
                for ind, val in top3.items() if val > 0
            )
        else:
            top3_html = ""

        emp_section = f"""
        <hr style="margin:6px 0;">
        <b>Employment (LODES 2021)</b><br>
        Total jobs: <b>{total_jobs:,}</b>
        {"<table style='width:100%;font-size:11px;margin-top:4px;'>" + top3_html + "</table>" if top3_html else ""}
        """

    # ACS demographics
    acs = acs_df[acs_df["GEOID"] == geoid] if not acs_df.empty else pd.DataFrame()
    acs_section = ""
    if not acs.empty:
        r = acs.iloc[0]

        def fmt_num(val, fmt=","):
            if pd.isna(val) or val < 0:
                return "N/A"
            return f"{int(val):{fmt}}"

        def fmt_pct(val):
            if pd.isna(val) or val < 0:
                return "N/A"
            return f"{val*100:.1f}%"

        income_str = (
            f"${int(r['median_hh_income']):,}"
            if not pd.isna(r.get("median_hh_income", float("nan"))) and r.get("median_hh_income", -1) > 0
            else "N/A"
        )

        acs_section = f"""
        <hr style="margin:6px 0;">
        <b>Demographics (ACS 2022 5-Year)</b>
        <table style="width:100%;font-size:11px;margin-top:4px;">
          <tr><td style="padding:1px 6px;">Population</td>
              <td style="padding:1px 6px;text-align:right;"><b>{fmt_num(r.get('total_pop'))}</b></td></tr>
          <tr><td style="padding:1px 6px;">Median Age</td>
              <td style="padding:1px 6px;text-align:right;">{r.get('median_age', 'N/A')}</td></tr>
          <tr><td style="padding:1px 6px;">Median HH Income</td>
              <td style="padding:1px 6px;text-align:right;">{income_str}</td></tr>
          <tr><td style="padding:1px 6px;">Unemployment Rate</td>
              <td style="padding:1px 6px;text-align:right;">{fmt_pct(r.get('unemployment_rate'))}</td></tr>
          <tr><td style="padding:1px 6px;">Labor Force Participation</td>
              <td style="padding:1px 6px;text-align:right;">{fmt_pct(r.get('labor_force_participation'))}</td></tr>
          <tr><td colspan="2" style="padding:3px 6px 1px;font-weight:bold;">Race / Ethnicity</td></tr>
          <tr><td style="padding:1px 6px 1px 16px;">White (non-Hispanic)</td>
              <td style="padding:1px 6px;text-align:right;">{fmt_pct(r.get('pct_white_nh'))}</td></tr>
          <tr><td style="padding:1px 6px 1px 16px;">Black / African American</td>
              <td style="padding:1px 6px;text-align:right;">{fmt_pct(r.get('pct_black'))}</td></tr>
          <tr><td style="padding:1px 6px 1px 16px;">Asian</td>
              <td style="padding:1px 6px;text-align:right;">{fmt_pct(r.get('pct_asian'))}</td></tr>
          <tr><td style="padding:1px 6px 1px 16px;">Hispanic / Latino</td>
              <td style="padding:1px 6px;text-align:right;">{fmt_pct(r.get('pct_hispanic'))}</td></tr>
          <tr><td style="padding:1px 6px;">College+ (25+)</td>
              <td style="padding:1px 6px;text-align:right;">{fmt_pct(r.get('pct_college_plus'))}</td></tr>
        </table>
        """

    popup_html = f"""
    <div style="font-family:Arial,sans-serif;font-size:12px;min-width:240px;max-width:340px;">
      <b style="font-size:13px;">Census Tract {geoid}</b><br>
      <span style="color:#555;">{name}</span>
      {emp_section}
      {acs_section}
    </div>
    """
    return popup_html


# ── Map building ──────────────────────────────────────────────────────────────
def build_connection_map(
    tracts: gpd.GeoDataFrame,
    od: pd.DataFrame,
    emp_df: pd.DataFrame,
    acs_df: pd.DataFrame,
) -> folium.Map:

    m = folium.Map(
        location=TX_CENTER,
        zoom_start=TX_ZOOM,
        tiles="CartoDB positron",
        prefer_canvas=True,
    )

    folium.TileLayer("CartoDB dark_matter", name="Dark Basemap",
                     overlay=False, control=True).add_to(m)
    folium.TileLayer("CartoDB positron",    name="Light Basemap",
                     overlay=False, control=True).add_to(m)

    # ── 1. Census tract polygons layer ────────────────────────────────────────
    tract_fg = folium.FeatureGroup(name="Census Tracts (click for details)", show=True)

    # Merge employment and ACS for the style function
    tract_data = tracts.copy()
    if not emp_df.empty:
        tract_data = tract_data.merge(
            emp_df[["GEOID", "total_jobs"]], on="GEOID", how="left"
        )
    else:
        tract_data["total_jobs"] = 0

    tract_data["total_jobs"] = tract_data["total_jobs"].fillna(0).astype(int)

    # choropleth fill: quintile-based job density
    q_vals = tract_data["total_jobs"].quantile([0.2, 0.4, 0.6, 0.8]).tolist()

    def job_color(n_jobs):
        if n_jobs <= 0:
            return "#f0f0f0"
        for threshold, color in zip(q_vals, ["#d4e6f1", "#85c1e9", "#3498db", "#1a5276"]):
            if n_jobs <= threshold:
                return color
        return "#0b2e52"

    for _, row in tract_data.iterrows():
        popup_html = build_tract_popup(row, emp_df, acs_df)
        geom = row["geometry"]
        if geom is None or geom.is_empty:
            continue

        fill = job_color(row["total_jobs"])

        folium.GeoJson(
            geom.__geo_interface__,
            style_function=lambda feat, fill=fill: {
                "fillColor": fill,
                "color": "#666666",
                "weight": 0.4,
                "fillOpacity": 0.45,
            },
            highlight_function=lambda feat: {
                "fillOpacity": 0.85,
                "weight": 1.5,
                "color": "#333",
            },
            popup=folium.Popup(popup_html, max_width=360),
            tooltip=folium.Tooltip(
                f"Tract {row['GEOID']} — {int(row['total_jobs']):,} jobs",
                sticky=False,
            ),
        ).add_to(tract_fg)

    tract_fg.add_to(m)

    # ── 2. Centroid lookup ────────────────────────────────────────────────────
    centroid_map = tracts.set_index("GEOID")[["centroid_lat", "centroid_lon"]].to_dict("index")

    # ── 3. OD arc layers – one FeatureGroup per SI super-sector ──────────────
    # Filter & sort
    od_filtered = od[od["S000"] >= MIN_FLOW].copy()
    if len(od_filtered) > MAX_ARCS:
        # keep the strongest flows
        od_filtered = od_filtered.nlargest(MAX_ARCS, "S000")
    print(f"  Rendering {len(od_filtered):,} OD arcs …")

    # Identify dominant sector per flow
    si_cols = [c for c in ("SI01", "SI02", "SI03") if c in od_filtered.columns]

    def dominant_si(row):
        if not si_cols:
            return "S000"
        vals = {c: row.get(c, 0) for c in si_cols if pd.notna(row.get(c, 0))}
        if not vals:
            return "S000"
        return max(vals, key=vals.get)

    od_filtered["dominant_si"] = od_filtered.apply(dominant_si, axis=1)

    for si_key, (color, label_raw) in SI_COLORS.items():
        if si_key == "S000":
            continue
        label = label_raw.replace("\n", " ")
        subset = od_filtered[od_filtered["dominant_si"] == si_key]
        if subset.empty:
            continue

        fg = folium.FeatureGroup(
            name=f'<span style="color:{color};">&#9135;</span> {label}',
            show=True,
        )

        for _, row in subset.iterrows():
            home = centroid_map.get(row["home_tract"])
            work = centroid_map.get(row["work_tract"])
            if home is None or work is None:
                continue

            dist_km = haversine_km(
                home["centroid_lat"], home["centroid_lon"],
                work["centroid_lat"], work["centroid_lon"],
            )

            workers = int(row["S000"])
            weight = clamp(workers * LINE_WEIGHT_SCALE, LINE_WEIGHT_MIN, LINE_WEIGHT_MAX)

            # Determine dominant industry name
            if si_cols:
                si_vals = {c: row.get(c, 0) for c in si_cols}
                dom_si = max(si_vals, key=si_vals.get)
                _, ind_label_raw = SI_COLORS.get(dom_si, ("#888", "Unknown"))
                ind_label = ind_label_raw.replace("\n", " ")
            else:
                ind_label = "All Industries"

            tooltip_html = (
                f"<b>{ind_label}</b><br>"
                f"Home tract: {row['home_tract']}<br>"
                f"Work tract: {row['work_tract']}<br>"
                f"Distance: <b>{dist_km:.1f} km</b><br>"
                f"Workers: <b>{workers:,}</b>"
            )

            folium.PolyLine(
                locations=[
                    [home["centroid_lat"], home["centroid_lon"]],
                    [work["centroid_lat"], work["centroid_lon"]],
                ],
                color=color,
                weight=weight,
                opacity=ARC_OPACITY,
                tooltip=folium.Tooltip(tooltip_html, sticky=True),
            ).add_to(fg)

        fg.add_to(m)

    # Add "All flows" toggle group
    all_fg = folium.FeatureGroup(name='<span style="color:#888;">&#9135;</span> All Flows (combined)', show=False)
    for _, row in od_filtered.iterrows():
        home = centroid_map.get(row["home_tract"])
        work = centroid_map.get(row["work_tract"])
        if home is None or work is None:
            continue
        workers = int(row["S000"])
        weight = clamp(workers * LINE_WEIGHT_SCALE, LINE_WEIGHT_MIN, LINE_WEIGHT_MAX)
        dist_km = haversine_km(
            home["centroid_lat"], home["centroid_lon"],
            work["centroid_lat"], work["centroid_lon"],
        )
        folium.PolyLine(
            locations=[
                [home["centroid_lat"], home["centroid_lon"]],
                [work["centroid_lat"], work["centroid_lon"]],
            ],
            color="#555555",
            weight=weight,
            opacity=0.4,
            tooltip=folium.Tooltip(
                f"Home: {row['home_tract']} → Work: {row['work_tract']}<br>"
                f"Distance: <b>{dist_km:.1f} km</b> | Workers: <b>{workers:,}</b>",
                sticky=True,
            ),
        ).add_to(all_fg)
    all_fg.add_to(m)

    # ── 4. Layer control ──────────────────────────────────────────────────────
    folium.LayerControl(collapsed=False, position="topright").add_to(m)

    # ── 5. Legend & info ──────────────────────────────────────────────────────
    legend_html = _build_connection_legend()
    m.get_root().html.add_child(folium.Element(legend_html))

    job_density_html = """
    <div style="position:fixed;bottom:30px;left:10px;z-index:1000;
        background:rgba(255,255,255,0.92);border-radius:6px;
        padding:10px 14px;font-family:Arial,sans-serif;font-size:12px;
        box-shadow:2px 2px 6px rgba(0,0,0,0.3);max-width:260px;">
      <b>Tract Employment Density</b>
      <div style="margin-top:6px;">
        <span style="background:#f0f0f0;padding:1px 8px;border-radius:3px;">&#9632;</span> No data<br>
        <span style="background:#d4e6f1;padding:1px 8px;border-radius:3px;">&#9632;</span> Q1 (lowest)<br>
        <span style="background:#85c1e9;padding:1px 8px;border-radius:3px;">&#9632;</span> Q2<br>
        <span style="background:#3498db;padding:1px 8px;border-radius:3px;">&#9632;</span> Q3<br>
        <span style="background:#1a5276;padding:1px 8px;border-radius:3px;">&#9632;</span> Q4<br>
        <span style="background:#0b2e52;padding:1px 8px;border-radius:3px;">&#9632;</span> Q5 (highest)<br>
      </div>
      <div style="margin-top:8px;color:#555;font-size:11px;">
        Click a tract polygon for full details.<br>
        Arc thickness = relative worker flow.
      </div>
    </div>"""
    m.get_root().html.add_child(folium.Element(job_density_html))

    return m


def _build_connection_legend() -> str:
    si_items = "".join(
        f'<div style="margin:3px 0;">'
        f'<span style="display:inline-block;width:22px;height:3px;'
        f'background:{color};margin-right:6px;vertical-align:middle;"></span>'
        f'<span style="font-size:11px;">{label.replace(chr(10), " ")}</span></div>'
        for si_key, (color, label) in SI_COLORS.items()
        if si_key != "S000"
    )

    naics_items = "".join(
        f'<div style="margin:2px 0;">'
        f'<span style="display:inline-block;width:10px;height:10px;'
        f'border-radius:50%;background:{color};margin-right:5px;'
        f'vertical-align:middle;"></span>'
        f'<span style="font-size:10px;">{label}</span></div>'
        for _, (color, label) in NAICS_COLORS.items()
    )

    return f"""
    <div id="conn-legend" style="
        position:fixed;top:10px;left:10px;z-index:1000;
        background:rgba(255,255,255,0.93);border-radius:6px;
        padding:12px 16px;font-family:Arial,sans-serif;
        box-shadow:2px 2px 6px rgba(0,0,0,0.3);
        max-height:92vh;overflow-y:auto;min-width:290px;">
      <b style="font-size:13px;">Texas Commute Connection Map</b>
      <div style="color:#555;font-size:11px;margin-bottom:8px;">
        LODES 2021 OD — Census Tract Level
      </div>
      <b style="font-size:12px;">Arc Colors — Industry Super-Sector</b>
      <div style="margin:6px 0;">{si_items}</div>
      <hr style="margin:8px 0;">
      <b style="font-size:12px;">NAICS Color Reference</b>
      <div style="margin-top:4px;">{naics_items}</div>
    </div>
    """


if __name__ == "__main__":
    print("=" * 60)
    print("Building Commute Connection Map — Texas")
    print("=" * 60)

    print("\n[1/4] Loading tract shapes …")
    tracts = load_tract_shapes()

    print("[2/4] Loading employment & ACS data …")
    emp_df = load_tract_employment()
    acs_df = load_acs()

    print("[3/4] Loading OD flows …")
    od = load_od_flows()

    print("[4/4] Building map …")
    m = build_connection_map(tracts, od, emp_df, acs_df)

    out_path = OUTPUT_DIR / "tx_commute_connection_map.html"
    m.save(str(out_path))
    print(f"\nSaved → {out_path}")
    print("Open in a browser to view the interactive connection map.")
