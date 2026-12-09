# Waterlogging Detection and Prediction in Mumbai City

**Seminar title:** *Machine Learning Approaches for Urban Flood and Waterlogging Prediction in Mumbai*

A **software-only**, **Mumbai-only** Python project that collects real Mumbai-related
datasets, cleans them, engineers features, trains baseline machine-learning models,
validates them against independent records, and (later phases) produces ward-level
risk maps and a dashboard.

> **Honesty rule for this project:** every dataset status in this README was verified
> by actually running the download scripts on **2026-11-30**. If a source is blocked,
> needs credentials, or does not exist yet, it is *recorded as such* — never faked.
> No accuracy figures are claimed anywhere in this document, because the ML phases
> are not built yet.

---

## 1. Project objective

Build a reproducible pipeline that detects and predicts urban waterlogging in Mumbai
by combining (when genuinely available):

1. Rainfall · 2. Terrain / elevation · 3. HAND · 4. Tide · 5. Land use / drainage ·
6. Satellite imagery · 7. Waterlogging / flood records (labels + validation)

Constraints from the SPI report:

* Mumbai only — **no** training on other cities, no state-wide Maharashtra scope.
* **Software only** — no IoT sensors, Arduino, Raspberry Pi or hardware.
* Chronological train/validation/test splits (no mixing future into training).
* Compare a **rainfall-only baseline** against a **multi-feature model**.

---

## 2. Architecture

```
download scripts ──► data/raw/* ──► cleaning ──► data/processed/*
      │                 │                              │
      │            manifest.csv                 feature engineering
      │            data_sources.json                   │
      │                                                ▼
      └────────── honest status ◄──────────── data/final (model table)
                                                          │
                                            chronological split
                                                          │
                                        baseline vs multi-feature models
                                                          │
                                   metrics / figures / maps (outputs/*)
```

Everything configurable (dates, bbox, credentials, URLs) lives in **`src/config.py`**
and **`.env`** — never inside business logic.

---

## 3. Folder structure

```
project_root/
├── data/
│   ├── raw/            # original downloads, never edited
│   │   ├── rainfall/   tide/  terrain/  hand/  satellite/
│   │   ├── landuse/    drainage/  waterlogging/  boundary/
│   ├── processed/      # cleaned, standardised tables/rasters
│   ├── final/          # model-ready merged table
│   ├── download_manifest.csv   # every download attempt (auto-generated)
│   └── data_sources.json       # source registry with honest statuses
├── scripts/            # one downloader per dataset + download_all_data.py
├── src/                # config, registry, http helpers, (later: cleaning,
│                       #   features, labels, train, evaluate, prediction)
├── notebooks/          # exploratory analysis
├── models/             # saved trained models
├── outputs/            # figures/ maps/ reports/ metrics/
├── logs/               # project.log (every run)
├── main.py             # entry point
├── requirements.txt    # core packages
├── requirements-geo.txt# geospatial packages (install when reaching spatial phases)
├── .env.example        # copy to .env
└── README.md
```

---

## 4. Datasets and data sources (verified 2026-11-30)

Status legend:

* 🟢 **AVAILABLE** — downloaded automatically by the scripts
* 🟡 **PARTIALLY AVAILABLE** — works, but with a documented limit (window, depth, resolution)
* 🟠 **REQUIRES MANUAL DOWNLOAD / REGISTRATION** — real data exists; a human step or an API key is needed
* ⚪ **NOT CURRENTLY AVAILABLE / NOT YET VERIFIED** — planned for a later phase; no claim of availability is made

### 4.1 Rainfall (Phase 4 — implemented)

| Source | Organization | Coverage / format | Temporal range (actual) | Status |
|---|---|---|---|---|
| **Open-Meteo Historical Weather API** (`archive-api.open-meteo.com`) | Open-Meteo; data from Copernicus ECMWF **ERA5 / ERA5-Land** + station blend | Hourly `precipitation` + daily `precipitation_sum` for 3 configured Mumbai reference points; JSON | **2015-01-01 → 2026-11-30** downloaded and validated; API itself serves 1940 → ~5 days before today (verified: 1940 request returned data) | 🟢 |
| **IMD 0.25° daily gridded rainfall (yearly NetCDF)** `imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html` | IMD Climate Prediction Group, Pune | Daily rainfall (mm) on a 135×129 grid covering all India (includes Mumbai); one `indYYYY_rfp25.nc` ≈ 25.4 MB per year | **1901 → 2025** (126 yearly files, ~3.1 GB); the server returns a **0-byte file for 2026** → recorded as `no_data`, *latest available: 2025*. Re-run picks up 2026 when IMD releases it | 🟢 |
| **Rainfall Daily IMD (district-wise)** — National Water Data Portal `nwdp.nwic.gov.in` | NWIC, Ministry of Jal Shakti; data from **IMD** | All-India district daily rainfall CSV (State, District, Date, Daily Actual mm, normals); 12 MB | **ROLLING WINDOW**: 2026-08-19 → 2026-11-30 at download time (Mumbai City + Suburban rows = 206). *Not* a deep historical archive — re-run to refresh | 🟡 |
| **Mumbai Monthly Rainfall 1901–2021** — `data.opencity.in` (IMD grid point 72.75°E/19.00°N) | OpenCity (credit IMD) | Monthly mm per year, public domain CSV | 1901–2021 only (not updated after 2021) | 🟠 site returns **HTTP 403 (Cloudflare)** to scripts — download in a browser and save to `data/raw/rainfall/opencity/mumbai_monthly_rainfall_1901_2021.csv`; the downloader then detects and validates it |
| **IMD official API** `api.imd.gov.in` | IMD, MoES | District/state rainfall JSON, station observations | per endpoint | 🟠 needs **API key** (401 without it) → `IMD_API_KEY` in `.env` |
| **IMD Data Service Portal** `dsp.imdpune.gov.in` | IMD | Long-period gridded + station data | decades | 🟠 portal **registration**; download manually into `data/raw/rainfall/imd_dsp/` |
| **Mumbai Mesonet** `mumbairain.tropmet.res.in` | IITM Pune / IMD / BMC | Live rain at ~139 gauges (15-min/hourly); historical data released for research **on request** | live only on the public site | 🟠 email the data curator (address recorded in `data/data_sources.json`) |

**Important limitation:** Open-Meteo gives *gridded reanalysis* values for the grid cell
nearest each requested point — it is **not** the IMD Santacruz station record. Each
manifest row says so. For official station data, use the IMD API/portal paths above.
If only monthly values exist (OpenCity file), they are kept as **monthly** data —
never expanded into fake daily values.

### 4.2 Tide (Phase 5 — not yet implemented)

| Source | Notes | Status |
|---|---|---|
| INCOIS (`incois.gov.in`) | tide predictions/observations for Indian coast incl. Mumbai | ⚪ planned, not yet tested |
| Indian Naval Hydrographic Dept (`hydrobharat.gov.in`) | official annual Indian Tide Tables | ⚪ planned, not yet tested |

No synthetic tide data will ever be created. If credentials are needed, the downloader
will read them from `.env` (`INCOIS_API_TOKEN` placeholder already exists).

### 4.3 Terrain / DEM (Phase 6 — not yet implemented)

| Source | Notes | Status |
|---|---|---|
| SRTM 30 m / NASADEM (NASA/USGS) | only the tile(s) intersecting `MUMBAI_BBOX` will be fetched; clip to Mumbai; derive slope/elevation stats | ⚪ planned — EarthExplorer needs a free USGS account; mirror options to be verified in Phase 6 |

### 4.4 HAND (Phase 7 — not yet implemented)

⚪ No ready-made authoritative HAND product covering Mumbai has been verified yet.
**HAND values will not be fabricated.** Phase 7 will either (a) download a suitable
product and clip it, or (b) provide a documented derivation pipeline
(elevation → flow direction → drainage network → HAND) marked *not yet generated*
if the hydrological inputs are missing.

### 4.5 Satellite — Sentinel-1 / Sentinel-2 (Phase 8)

| Source | Notes | Status |
|---|---|---|
| Copernicus Data Space Ecosystem — Sentinel-1 **GRD (IW, VV/VH)**, Sentinel-2 **L2A** | downloader: `download_mumbai_sentinel.py` (project root). **Search-only by default** — writes catalogue CSVs and downloads nothing until you pass `--download`. Spatial filter = the real Mumbai polygon from `mumbai_boundary.geojson` (SRID=4326), never a bbox when the file exists. S2 cloud ≤ 30 % (configurable), evenly-spaced selection (`IMAGES_PER_SATELLITE = 100`), no duplicate IDs, `.part` downloads with tqdm, resume/skip, HTTP 429 + `@odata.nextLink` handling | 🟢 **catalogue search verified 2026-11-30** against the live API (collections, spatial filter, `cloudCover` attribute, pagination, token + download endpoints all tested); ⚠️ the actual ZIP download still needs your free CDSE account — it has **not** been run here (no credentials) |

**API facts verified on 2026-11-30** (so you know the filters are real, not guessed):
`Collection/Name eq 'SENTINEL-1' | 'SENTINEL-2'` ·
`OData.CSC.Intersects(area=geography'SRID=4326;POLYGON((...)))` ·
`Attributes/OData.CSC.DoubleAttribute/any(... Name eq 'cloudCover' ... Value le 30)` ·
`$select=...,Attributes` + `$expand=Attributes` · `@odata.nextLink` pagination ·
token endpoint (`client_id=cdse-public`) and `Products(<id>)/$value` download endpoint both respond correctly.

#### How to run the Sentinel downloader (7 steps)

1. **Create a free Copernicus Data Space account**
   Go to <https://dataspace.copernicus.eu/> → **Sign Up** (free, no credit card),
   fill in the form and confirm the verification e-mail. Log in once in the browser
   to make sure the account is active.

2. **Set `CDSE_USERNAME` and `CDSE_PASSWORD` (never hard-code them)**
   Copy `.env.example` to `.env` (already in `.gitignore`) and fill in:

   ```dotenv
   CDSE_USERNAME=your_registered_email
   CDSE_PASSWORD=your_password
   ```

   (Alternatively set them as environment variables with `setx CDSE_USERNAME "..."` /
   `setx CDSE_PASSWORD "..."` and open a **new** terminal.) The script only reads
   them from the environment and never prints the password.

3. **Put `mumbai_boundary.geojson` beside the Python script**
   i.e. directly in the project root, next to `download_mumbai_sentinel.py`:
   `C:\Final Yr Project\mumbai_boundary.geojson`.
   `Feature`, `FeatureCollection` (several polygons are dissolved into one),
   `Polygon` and `MultiPolygon` are all accepted; coordinates must be lon/lat
   (EPSG:4326). Without this file the script stops with a clear message —
   it will **not** silently fall back to a bounding box.

4. **Install the required Python packages**

   ```powershell
   pip install -r requirements.txt      # requests, pandas, numpy, tqdm, python-dotenv, ...
   ```

5. **Run the search-only command** (downloads nothing):

   ```powershell
   python download_mumbai_sentinel.py
   ```

   Optional: `--start 2015-01-01 --end 2026-12-31 --per-satellite 100 --cloud-max 30 --missions S1,S2`

6. **Review the generated CSVs**

   ```
   Mumbai_Sentinel_Data/catalogues/mumbai_sentinel_full_catalogue.csv   # every product found
   Mumbai_Sentinel_Data/catalogues/mumbai_sentinel_selected.csv         # the evenly-spaced selection
   ```

   Columns: `mission, id, name, date, size_bytes, online, cloud_cover, selected`.
   Re-run step 5 with a different `--per-satellite` / `--cloud-max` until you are
   happy with the selection (it costs only catalogue queries, no downloads).

7. **Run the actual download command:**

   ```powershell
   python download_mumbai_sentinel.py --download
   ```

   Products land in `Mumbai_Sentinel_Data/Sentinel_1/<year>/` and
   `Mumbai_Sentinel_Data/Sentinel_2/<year>/` as `.zip` (SAFE) files, with tqdm
   progress bars. Finished files are skipped on re-run, incomplete `.part` files
   are deleted on failure, and each product is recorded in
   `data/download_manifest.csv`. A summary (found / selected / downloaded / skipped
   / failed per satellite) is printed at the end.

### 4.6 Land use (Phase 8) · Drainage (Phase 9) · Waterlogging records (Phase 9) · Boundary

⚪ **Not yet verified** — each is a planned phase with an honest status in
`data/data_sources.json`. Requirements when implemented:

* **Drainage:** only real BMC/MCGM or authoritative/OSM data; an import pipeline
  (CSV/GeoJSON/Shapefile/GeoPackage/GeoTIFF) will exist even if official data stays inaccessible.
* **Waterlogging labels:** standard schema
  `event_id, date, time, latitude, longitude, location, water_depth, severity, source, confidence, notes`
  — `water_depth` stays **NULL** when unknown; labels (Safe / Low Inundation / Severe
  Alert) are only created if the records actually support those categories.
* **Boundary:** until a verified ward-boundary file exists in `data/raw/boundary/`,
  all clipping uses `MUMBAI_BBOX = [72.75, 18.85, 73.05, 19.35]` (W,S,E,N) from `src/config.py`.

---

## 5. Installation (VS Code, Windows)

```powershell
# 1. open the project folder in VS Code, then a terminal (Ctrl + `)
python -m venv .venv
.venv\Scripts\Activate.ps1        # macOS/Linux:  source .venv/bin/activate

# 2. install core packages
pip install -r requirements.txt

# 3. (only when you reach the GIS phases)
pip install -r requirements-geo.txt

# 4. configuration
copy .env.example .env            # then edit values as needed
```

Python **3.10+** (developed and tested on 3.10.11, Windows 11).

Quick self-checks:

```powershell
python -m src.config       # prints paths, year range, bbox, sources
python -m src.registry     # creates data/data_sources.json + manifest
```

---

## 6. Configuration

All values are environment variables with sensible defaults in `src/config.py`;
override them in `.env` (never commit `.env`):

| Variable | Default | Meaning |
|---|---|---|
| `START_YEAR` | `2015` | first year every historical downloader requests |
| `END_YEAR` | current year (auto) | last year requested — automatically rolls forward each year |
| `RAINFALL_START_DATE` / `RAINFALL_END_DATE` | `2015-01-01` / today | exact rainfall window |
| `IMD_GRID_START_YEAR` / `IMD_GRID_END_YEAR` | `1901` / current year | IMD 0.25° NetCDF range (stops early with "latest available" if IMD has not released a year) |
| `RAINFALL_POINTS` | 3 Mumbai reference points | lat/lon list — edit freely |
| `RAINFALL_HOURLY` | `true` | also fetch hourly precipitation |
| `RAINFALL_SOURCES` | all four | enable/disable rainfall sources |
| `MUMBAI_BBOX` | `[72.75, 18.85, 73.05, 19.35]` | study area (W,S,E,N) |
| `HTTP_TIMEOUT` / `HTTP_RETRIES` / `RATE_LIMIT_SECONDS` | 60 / 3 / 0.5 | download behaviour |
| `IMD_API_KEY` | *(empty)* | IMD official API key |
| `CDSE_USERNAME` / `CDSE_PASSWORD` | *(empty)* | Copernicus Data Space credentials — read from `.env` by `download_mumbai_sentinel.py`; never printed, never hard-coded |
| satellite search window / cloud / count | `START_DATE=2015-01-01`, `END_DATE=2026-12-31`, `S2_CLOUD_MAX=30`, `IMAGES_PER_SATELLITE=100` | constants at the top of `download_mumbai_sentinel.py` (also overridable per run with `--start/--end/--cloud-max/--per-satellite`) |

If a dataset's latest year is older than the current year, the downloader records
**"latest available: YYYY"** instead of pretending the current year exists.

---

## 7. Downloading data

```powershell
python scripts/download_all_data.py       # all datasets, numbered steps [1/6] ...

python scripts/download_rainfall.py       # rainfall only (all sources)
python scripts/download_rainfall.py --source open_meteo
python scripts/download_rainfall.py --source imd_grid          # IMD 0.25° NetCDF 1901→latest
python scripts/download_rainfall.py --source nwdp --force      # refresh rolling window
python scripts/download_rainfall.py --start 2015-06-01 --end 2026-09-30

python download_mumbai_sentinel.py          # Sentinel-1/2 SEARCH ONLY (writes CSVs, no images)
python download_mumbai_sentinel.py --download   # after reviewing the CSVs: download selection
python download_mumbai_sentinel.py --per-satellite 50 --cloud-max 20   # tighter selection

python main.py                            # download + print full status
python main.py --status-only              # status only
python main.py --refresh-sources          # regenerate data/data_sources.json
```

Behaviour guarantees (implemented and tested):

* **Resume / no duplicates** — valid existing files are skipped (`skip (exists: ...)`)
* **Validation** — JSON/CSV structure, required columns, plausible values checked
  *before* a file is accepted; partial downloads go to `*.part` and are deleted on failure
* **Retries + backoff + rate limiting** for every HTTP request
* **Progress** in the terminal and a full log in `logs/project.log`
* **Manifest** — `data/download_manifest.csv` columns:
  `dataset, source, url, file, start_date, end_date, download_date, status, size, notes`
* Failures are recorded as `failed` / `blocked_automation` / `requires_credentials`
  — a source that does not work is never reported as downloaded

---

## 8. Data cleaning → features → labels → ML (Phases 10–16, planned)

These modules are intentionally **not created yet** — they will be written only after
the data pipeline is complete, and only with the data that really exists:

| Phase | Module (planned) | What it does |
|---|---|---|
| 10 | `src/data_cleaning.py` | missing values, duplicates, invalid timestamps/coords/rainfall, unit checks, station-name normalisation, CRS conversion, temporal alignment — **logged**, never silent deletes → `outputs/reports/data_quality_report.html` |
| 11 | `src/feature_engineering.py` | rainfall now/1h/3h/6h/12h/24h cumulative + intensity, elevation/slope/HAND, tide level/anomaly/high-tide flag, land-use %, distance/density to drainage, SAR/optical indices — **only for datasets that exist** |
| 12 | `src/labels.py` | labels built from real Mumbai waterlogging/flood records with source, time, location, confidence; depth NULL when unknown; report which classes the real data supports |
| 13 | `src/train.py` | rainfall-only baseline vs multi-feature model: Logistic Regression, Decision Tree, Random Forest, Gradient Boosting; advanced spatiotemporal models (CNN-LSTM, ConvLSTM2D) only if the data has the required structure |
| 14 | `src/evaluate.py` | Accuracy, Precision, Recall, F1, ROC-AUC, confusion matrix, hit rate / false-alarm rate where labels support them; **chronological** train/val/test split, documented |
| 15 | maps & figures | rainfall time series, tide vs rainfall, elevation/HAND/drainage/waterlogging maps, feature importance, ROC, model comparison, prediction map → `outputs/` |
| 16 | `src/prediction.py` | end-to-end prediction pipeline feeding the Streamlit dashboard (per the SPI report) |

---

## 9. Known limitations

1. **Open-Meteo is reanalysis, not station data** — good spatial/temporal coverage,
   but it is a model+station blend. Official IMD station series require the IMD
   API key or Data Service Portal registration.
2. **NWIC IMD extract is a rolling ~3-month window** — excellent for *latest* data,
   useless for history; keep re-running it, and get history from IMD/ERA5.
3. **OpenCity 1901–2021 monthly file is automation-blocked** (Cloudflare) — one
   manual browser download solves it.
4. **No waterlogging labels yet** — model training cannot start until Phase 9
   delivers verified Mumbai records. No labels will be invented.
5. **30 m DEM will miss small road dips/culverts** (stated in the SPI report) —
   accepted limitation of open DEMs.
6. **MUMBAI_BBOX is an approximate box** until a verified ward-boundary file is added.
7. **Coordinates of reference rainfall points are approximate** — edit them in `.env`
   if your source gives exact station positions.

---

## 10. Authentication summary

| Credential | Needed for | How to get it | Where it goes |
|---|---|---|---|
| `IMD_API_KEY` | IMD official rainfall API | apply at <https://api.imd.gov.in/public/api_reference.html> | `.env` |
| IMD Data Service Portal account | long-period IMD data | register at `dsp.imdpune.gov.in` | manual download |
| `CDSE_USERNAME` / `CDSE_PASSWORD` | Sentinel-1/2 (Phase 8) | free account at <https://dataspace.copernicus.eu/> | `.env` |
| IITM mesonet data request | high-res Mumbai gauge history | email the curator (see `data/data_sources.json`) | n/a |

**No credential is ever hard-coded.** `.env` is git-ignored.

---

## 11. Licences & citation

* **Open-Meteo** — CC BY 4.0; underlying data © Copernicus/ECMWF (ERA5).
  Cite: *Hersbach et al., ERA5, QJRMS 2020* + Open-Meteo.
* **IMD 0.25° gridded rainfall** — cite **Pai D.S., Latha Sridhar, Rajeevan M.,
  Sreejith O.P., Satbhai N.S. and Mukhopadhyay B., 2014: *Development of a new high
  spatial resolution (0.25° × 0.25°) long period (1901-2010) daily gridded rainfall
  data set over India…*, MAUSAM, 65, 1(January 2014), pp 1-18. IMD disclaimer applies.
* **NWIC / IMD district rainfall** — Government of India open data; no licence file
  stated on the portal — cite: *National Water Data Portal (NWIC, Ministry of Jal
  Shakti), Rainfall Daily IMD dataset* and *India Meteorological Department*.
* **OpenCity monthly Mumbai rainfall** — Public Domain (PDDL); source credited as IMD.
* **Sentinel-1/2 (Phase 8)** — Copernicus free & open data policy; contains modified
  Copernicus Sentinel data © [year].
* **SRTM/NASADEM (Phase 6)** — public domain (NASA/USGS).

When publishing results, cite every dataset actually used, with the download date
recorded in `data/download_manifest.csv`.

---

## 12. Development order (progress)

| Phase | Task | Status |
|---|---|---|
| 1 | Project structure | ✅ done |
| 2 | Configuration + requirements | ✅ done |
| 3 | Data-source registry + download manifest | ✅ done |
| 4 | Rainfall downloader (4 sources, tested) | ✅ done |
| 5 | Tide downloader | ⬜ next |
| 6 | DEM downloader (Mumbai tiles only) | ⬜ |
| 7 | Satellite catalogue/search/download (S-1/S-2) | ⬜ |
| 8 | Land-use + drainage import/download | ⬜ |
| 9 | Waterlogging record import/download | ⬜ |
| 10 | Data validation & cleaning | ⬜ |
| 11 | Feature engineering | ⬜ |
| 12 | Labeling | ⬜ |
| 13 | Baseline ML models | ⬜ |
| 14 | Evaluation (rainfall-only vs multi-feature) | ⬜ |
| 15 | Maps & visualisations | ⬜ |
| 16 | Final prediction pipeline (+ dashboard) | ⬜ |

---

## 13. Troubleshooting

* **`pip install` fails on a geo package** → install QGIS and do the clipping there,
  or use `requirements-geo.txt` wheels for your exact Python version.
* **403 on a URL** → the site is blocking scripts; download manually into the matching
  `data/raw/<dataset>/` folder and re-run — the validator will pick it up.
* **A download failed halfway** → just re-run the same command; only missing/invalid
  files are fetched again.
* **New year has appeared** → re-run `python scripts/download_all_data.py`; `END_YEAR`
  follows the calendar automatically.
#   F i n a l - Y r - P r o j e c t  
 #   F i n a l - Y r - P r o j e c t  
 