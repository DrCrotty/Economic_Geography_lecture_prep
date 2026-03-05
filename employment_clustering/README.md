# Texas Employment Clustering — Interactive Maps

Interactive mapping project for the Economic Geography lecture on employment clustering.
Produces two browser-based HTML maps from publicly available LODES and ACS data.

---

## Maps produced

| File | Description |
|---|---|
| `output/tx_dot_density_employment.html` | Dot-density map — one dot ≈ 50 jobs. Each NAICS industry sector is a separate layer toggled on/off via the legend. |
| `output/tx_commute_connection_map.html` | Commute connection (flow) map — arcs between home census tracts and work tracts. Clickable tract polygons display employment + ACS demographic summaries. |

---

## Data sources

| Source | Detail |
|---|---|
| **LODES WAC** (Workplace Area Characteristics) | LODES 8, Texas, 2021. Jobs by block by NAICS sector (CNS01–CNS20). URL: `https://lehd.ces.census.gov/data/lodes/LODES8/tx/` |
| **LODES OD** (Origin-Destination) | Home→work block flows, 2021. Aggregated to census tract pairs. |
| **Census TIGER/Line 2021** | Block and tract shapefiles for Texas. |
| **ACS 5-Year 2022** | Census tract demographics via Census API (requires API key). Variables: population, race/ethnicity, median income, employment status, education. |

---

## Setup

### 1. Install Python dependencies

```powershell
pip install -r requirements.txt
```

Or with conda:
```powershell
conda install geopandas folium pandas numpy requests
```

### 2. Get a Census API key (free)

Register at: https://api.census.gov/data/key_signup.html

---

## Running the pipeline

```powershell
cd employment_clustering
python run_all.py --api-key YOUR_CENSUS_API_KEY
```

### Options

| Flag | Effect |
|---|---|
| `--api-key KEY` | **(required)** Your Census API key |
| `--skip-download` | Skip LODES + TIGER downloads if files already exist in `data/` |
| `--skip-acs` | Skip ACS download if `data/tx_acs_tracts.csv` already exists |

Example — re-run only the maps after data is already downloaded:
```powershell
python run_all.py --api-key YOUR_KEY --skip-download --skip-acs
```

### Running individual scripts

```powershell
python scripts/01_download_lodes.py          # Download LODES WAC, OD, TIGER shapefiles
python scripts/02_download_acs.py --api-key YOUR_KEY  # Download ACS demographics
python scripts/03_process_data.py            # Join, process, and sample dot-density points
python scripts/04_dot_density_map.py         # Build dot-density HTML map
python scripts/05_connection_map.py          # Build connection/flow HTML map
```

---

## Project structure

```
employment_clustering/
├── run_all.py                   ← master pipeline script
├── requirements.txt
├── README.md
├── data/                        ← downloaded + processed data (auto-populated)
│   ├── tx_wac_2021.csv
│   ├── tx_od_main_2021.csv
│   ├── tx_od_aux_2021.csv
│   ├── tl_2021_48_tabblock20/   ← Census block shapefile
│   ├── tl_2021_48_tract/        ← Census tract shapefile
│   ├── tx_wac_blocks_geo.gpkg   ← Blocks + job counts (GeoPackage)
│   ├── tx_wac_dots.gpkg         ← Dot-density sample points
│   ├── tx_tract_employment.csv  ← Tract aggregate employment
│   ├── tx_od_tracts.csv         ← OD flows at tract level
│   └── tx_acs_tracts.csv        ← ACS 2022 demographics
├── output/                      ← HTML maps (auto-populated)
│   ├── tx_dot_density_employment.html
│   └── tx_commute_connection_map.html
└── scripts/
    ├── 01_download_lodes.py
    ├── 02_download_acs.py
    ├── 03_process_data.py
    ├── 04_dot_density_map.py
    └── 05_connection_map.py
```

---

## Map features

### Dot-Density Map (`04_dot_density_map.py`)
- Each dot represents approximately **50 jobs** in a NAICS industry sector
- Dots are randomly jittered ~200m around the census block centroid
- **20 industry layers** — toggle on/off via the layer control (top-right)
- Hover a dot to see the industry name
- Light and dark basemap options

### Commute Connection Map (`05_connection_map.py`)
- Lines (arcs) connect **home census tracts** to **work census tracts**
- Arc color = dominant industry super-sector (Goods-Producing / Trade+Transport / Services)
- **Arc thickness** scales with number of commuting workers
- **Hover tooltip** on each arc shows:
  - Industry category
  - Home tract → Work tract GEOIDs
  - Straight-line commute distance (km)
  - Number of workers
- **Click a census tract polygon** for a popup with:
  - Total jobs in that tract (LODES 2021)
  - Top 3 employing industries
  - ACS 2022 demographics (population, age, income, unemployment, race/ethnicity, education)
- Layer control to toggle industry groups and tract fill on/off

---

## NAICS sector reference

| Code | Industry |
|---|---|
| CNS01 | Agriculture, Forestry, Fishing & Hunting |
| CNS02 | Mining, Quarrying & Oil/Gas Extraction |
| CNS03 | Utilities |
| CNS04 | Construction |
| CNS05 | Manufacturing |
| CNS06 | Wholesale Trade |
| CNS07 | Retail Trade |
| CNS08 | Transportation & Warehousing |
| CNS09 | Information |
| CNS10 | Finance & Insurance |
| CNS11 | Real Estate, Rental & Leasing |
| CNS12 | Professional, Scientific & Technical Services |
| CNS13 | Management of Companies & Enterprises |
| CNS14 | Administrative, Support & Waste Management |
| CNS15 | Educational Services |
| CNS16 | Health Care & Social Assistance |
| CNS17 | Arts, Entertainment & Recreation |
| CNS18 | Accommodation & Food Services |
| CNS19 | Other Services (excl. Public Admin) |
| CNS20 | Public Administration |
