"""
04_dot_density_map.py
---------------------
Builds an interactive dot-density map of Texas employment by NAICS industry.

Features:
  - One dot = DOTS_PER_JOBS jobs for a given industry (see 03_process_data.py)
  - Each NAICS industry is a separate Folium FeatureGroup layer
  - Layer control in the legend lets viewers toggle industries on/off
  - Basemap: CartoDB Positron (dark/light options available)
  - Tooltip on hover: industry name, estimated job count at that dot

Output: ../output/tx_dot_density_employment.html
"""

import json
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import geopandas as gpd
import folium
from folium.plugins import GroupedLayerControl
from pathlib import Path

# ── Configuration ─────────────────────────────────────────────────────────────
DOTS_PER_JOBS = 50
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

# Texas approximate center
TX_CENTER = [31.0, -100.0]
TX_ZOOM = 6

# NAICS color palette — must match 03_process_data.py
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


def hex_to_rgba(hex_color: str, alpha: float = 0.75) -> str:
    """Convert a hex color to an rgba() CSS string."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def load_dots() -> gpd.GeoDataFrame:
    dots_path = DATA_DIR / "tx_wac_dots.gpkg"
    if not dots_path.exists():
        raise FileNotFoundError(
            f"Dot-density GeoPackage not found: {dots_path}\n"
            "Run 03_process_data.py first."
        )
    print(f"  Loading dot-density data from {dots_path.name} …")
    dots = gpd.read_file(dots_path)
    print(f"  Total dots: {len(dots):,}")
    return dots


def build_map(dots: gpd.GeoDataFrame) -> folium.Map:
    """Construct the Folium dot-density map."""
    m = folium.Map(
        location=TX_CENTER,
        zoom_start=TX_ZOOM,
        tiles="CartoDB positron",
        prefer_canvas=True,
    )

    # Add a dark basemap option as an overlay
    folium.TileLayer(
        tiles="CartoDB dark_matter",
        name="Dark Basemap",
        overlay=False,
        control=True,
    ).add_to(m)

    folium.TileLayer(
        tiles="CartoDB positron",
        name="Light Basemap",
        overlay=False,
        control=True,
    ).add_to(m)

    # Build one FeatureGroup per industry
    groups = {}
    for cns_col, (label, color) in NAICS_SECTORS.items():
        sector_dots = dots[dots["industry_code"] == cns_col]
        if sector_dots.empty:
            continue

        fg = folium.FeatureGroup(name=f'<span style="color:{color};">&#9679;</span> {label}',
                                  show=True)

        # Use CircleMarker with radius per dot — much faster than Marker
        lats = sector_dots.geometry.y.values
        lons = sector_dots.geometry.x.values

        for lat, lon in zip(lats, lons):
            folium.CircleMarker(
                location=[lat, lon],
                radius=2,
                color=color,
                fill=True,
                fill_color=color,
                fill_opacity=0.6,
                weight=0,
                tooltip=folium.Tooltip(
                    f"<b>{label}</b><br>~{DOTS_PER_JOBS} jobs",
                    sticky=False,
                ),
            ).add_to(fg)

        fg.add_to(m)
        groups[label] = fg

    # Layer control — grouped by industry so legend is navigable
    folium.LayerControl(collapsed=False, position="topright").add_to(m)

    # Title + legend box
    legend_html = _build_legend_html()
    m.get_root().html.add_child(folium.Element(legend_html))

    # Info box (bottom-left)
    info_html = """
    <div style="
        position: fixed; bottom: 30px; left: 10px; z-index: 1000;
        background: rgba(255,255,255,0.90); border-radius: 6px;
        padding: 10px 14px; font-family: Arial, sans-serif;
        font-size: 12px; box-shadow: 2px 2px 6px rgba(0,0,0,0.3);
        max-width: 260px;">
      <b>Texas Employment Dot-Density Map</b><br>
      <span style="color:#555;">LODES 2021 &mdash; Workplace locations</span><br><br>
      Each dot &asymp; <b>{dots_per}</b> jobs<br>
      Use the layer control (<b>&#x2261;</b>) to toggle industries.<br>
      Hover a dot to see industry.
    </div>
    """.format(dots_per=DOTS_PER_JOBS)
    m.get_root().html.add_child(folium.Element(info_html))

    return m


def _build_legend_html() -> str:
    """Build an HTML legend showing industry–color mapping."""
    items = "".join(
        f'<div style="margin:3px 0;">'
        f'<span style="display:inline-block;width:12px;height:12px;'
        f'border-radius:50%;background:{color};margin-right:6px;'
        f'vertical-align:middle;"></span>'
        f'<span style="font-size:11px;">{label}</span></div>'
        for _, (label, color) in NAICS_SECTORS.items()
    )

    return f"""
    <div id="legend" style="
        position: fixed; top: 10px; left: 10px; z-index: 1000;
        background: rgba(255,255,255,0.92); border-radius: 6px;
        padding: 12px 16px; font-family: Arial, sans-serif;
        box-shadow: 2px 2px 6px rgba(0,0,0,0.3);
        max-height: 90vh; overflow-y: auto; min-width: 280px;">
      <b style="font-size:13px;">NAICS Industry Sectors</b>
      <div style="margin-top: 8px;">{items}</div>
    </div>
    """


def build_fast_map(dots: gpd.GeoDataFrame) -> folium.Map:
    """
    Performance-optimized version using FastMarkerCluster / CircleMarker batching
    via JavaScript injection.  Each industry is rendered as a single GeoJSON layer
    (much faster than per-point CircleMarkers for >100k dots).
    """
    m = folium.Map(
        location=TX_CENTER,
        zoom_start=TX_ZOOM,
        tiles="CartoDB positron",
        prefer_canvas=True,
    )

    folium.TileLayer("CartoDB dark_matter", name="Dark Basemap",
                     overlay=False, control=True).add_to(m)
    folium.TileLayer("CartoDB positron", name="Light Basemap",
                     overlay=False, control=True).add_to(m)

    for cns_col, (label, color) in NAICS_SECTORS.items():
        sector_dots = dots[dots["industry_code"] == cns_col].copy()
        if sector_dots.empty:
            continue

        # Build a minimal GeoJSON — only geometry, no extra properties
        geojson_data = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point",
                                 "coordinates": [row.geometry.x, row.geometry.y]},
                    "properties": {"label": label, "jobs": DOTS_PER_JOBS},
                }
                for row in sector_dots.itertuples()
            ],
        }

        fg = folium.FeatureGroup(
            name=f'<span style="color:{color};">&#9679;</span> {label}',
            show=True,
        )

        folium.GeoJson(
            geojson_data,
            name=label,
            tooltip=folium.GeoJsonTooltip(
                fields=["label", "jobs"],
                aliases=["Industry:", f"~Jobs (×{DOTS_PER_JOBS}):"],
                localize=True,
            ),
            marker=folium.CircleMarker(
                radius=2,
                color=color,
                fill=True,
                fill_color=color,
                fill_opacity=0.65,
                weight=0,
            ),
        ).add_to(fg)

        fg.add_to(m)

    folium.LayerControl(collapsed=True, position="topright").add_to(m)

    legend_html = _build_legend_html()
    m.get_root().html.add_child(folium.Element(legend_html))

    info_html = f"""
    <div style="position:fixed;bottom:30px;left:10px;z-index:1000;
        background:rgba(255,255,255,0.90);border-radius:6px;
        padding:10px 14px;font-family:Arial,sans-serif;font-size:12px;
        box-shadow:2px 2px 6px rgba(0,0,0,0.3);max-width:260px;">
      <b>Texas Employment Dot-Density Map</b><br>
      <span style="color:#555;">LODES 2021 — Workplace locations</span><br><br>
      Each dot ≈ <b>{DOTS_PER_JOBS}</b> jobs<br>
      Toggle industries via the layer control ≡ (top right).<br>
      Hover a dot for industry info.
    </div>"""
    m.get_root().html.add_child(folium.Element(info_html))

    return m


if __name__ == "__main__":
    print("=" * 60)
    print("Building Dot-Density Employment Map — Texas")
    print("=" * 60)

    dots = load_dots()

    print("\nBuilding GeoJSON-based map (optimized for performance) …")
    m = build_fast_map(dots)

    out_path = OUTPUT_DIR / "tx_dot_density_employment.html"
    m.save(str(out_path))
    print(f"\nSaved → {out_path}")
    print("Open in a browser to view the interactive dot-density map.")
