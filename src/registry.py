"""
Data-source registry and download manifest  (Phase 3).

Two files are maintained here:

1) data/data_sources.json
   Structured, human-readable metadata for EVERY source the project knows
   about — organisation, URL, coverage, format, licence, authentication and
   an honest status (verified / blocked / requires credentials / not yet
   verified).  The file is created from the SOURCES table below; edit the
   table (or the JSON) as you verify more sources.

2) data/download_manifest.csv
   One row per download attempt, so the pipeline can resume without
   re-downloading valid files and can prove what was actually fetched:
       dataset, source, url, file, start_date, end_date,
       download_date, status, size, notes

ANTI-HALLUCINATION RULE: status values must reflect what really happened.
"failed", "blocked" and "requires_api_key" are normal, expected outcomes —
they are recorded honestly, never hidden.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from src import config

_logger = config.get_logger("registry")

MANIFEST_COLUMNS = [
    "dataset",
    "source",
    "url",
    "file",
    "start_date",
    "end_date",
    "download_date",
    "status",
    "size",
    "notes",
]

# Status vocabulary used in BOTH files -------------------------------------
STATUS_VERIFIED = "verified_automated"       # tested end-to-end without credentials
STATUS_BLOCKED = "blocked_automation"        # source exists but blocks scripts
STATUS_CREDENTIALS = "requires_credentials"  # needs an API key / registration
STATUS_MANUAL = "manual_download"            # user downloads by hand
STATUS_REQUEST = "available_on_request"      # data released on email request
STATUS_UNVERIFIED = "not_yet_verified"       # planned for a later phase
STATUS_OK = "ok"                             # manifest: file downloaded & validated
STATUS_OK_MANUAL = "ok_manual"               # manifest: user placed a valid file
STATUS_NO_DATA = "no_data"                   # manifest: source answered, no rows for Mumbai


# ---------------------------------------------------------------------------
# Source registry — every entry was checked manually (see "verified_on").
# Add new sources here; run `python main.py --refresh-sources` to rewrite
# data/data_sources.json with an updated "last_checked" date.
# ---------------------------------------------------------------------------
SOURCES: list[dict] = [
    # ---------------- Rainfall -------------------------------------------
    {
        "key": "open_meteo_archive",
        "dataset": "rainfall",
        "organization": "Open-Meteo (data: Copernicus ECMWF ERA5 / ERA5-Land + station blend)",
        "name": "Open-Meteo Historical Weather API (archive)",
        "url": config.OPEN_METEO_URL,
        "coverage": "Hourly + daily precipitation for a chosen lat/lon point",
        "temporal_range": "1940 to ~5 days before present (API returns what exists)",
        "spatial_range": "Global grid; nearest cell to requested Mumbai points",
        "format": "JSON",
        "license": "CC BY 4.0 (Open-Meteo); underlying data Copernicus/ECMWF terms",
        "authentication": "none",
        "status": STATUS_VERIFIED,
        "status_note": "Tested 2026-11-30: HTTP 200 for 1940 and 2026 dates, hourly "
                       "precipitation returned for Mumbai coordinates. It is a "
                       "reanalysis/gridded product, NOT IMD Santacruz station readings.",
        "verified_on": "2026-11-30",
        "script": "scripts/download_rainfall.py",
    },
    {
        "key": "nwdp_imd_district_daily",
        "dataset": "rainfall",
        "organization": "NWIC, Ministry of Jal Shakti (data: India Meteorological Department)",
        "name": "Rainfall Daily IMD — district-wise daily rainfall (National Water Data Portal)",
        "url": config.NWDP_IMD_URL,
        "coverage": "All Indian districts: State, District, Date, Daily Actual (mm), normals",
        "temporal_range": "ROLLING WINDOW only — at test time (2026-11-30) rows covered "
                          "2026-08-19 to 2026-11-30. Historical depth NOT guaranteed; "
                          "the downloader records the actual range it received.",
        "spatial_range": "India, district level (includes MUMBAI CITY and SUBURBAN MUMBAI)",
        "format": "CSV (12 MB)",
        "license": "No license stated on portal; Government of India open data — "
                   "cite as source, use for academic purposes",
        "authentication": "none (tested: HTTP 200, no key)",
        "status": STATUS_VERIFIED,
        "status_note": "Tested 2026-11-30: downloads without credentials. Because the "
                       "window is rolling, re-run the downloader periodically to update. "
                       "For deep history use IMD Data Service Portal (registration).",
        "verified_on": "2026-11-30",
        "script": "scripts/download_rainfall.py",
    },
    {
        "key": "opencity_imd_monthly",
        "dataset": "rainfall",
        "organization": "OpenCity (data credit: IMD grid point 72.75E, 19.00N)",
        "name": "Mumbai Monthly Rainfall Data 1901-2021",
        "url": config.OPENCITY_MONTHLY_URL,
        "coverage": "Monthly rainfall (mm) per year, Jan-Dec + annual total",
        "temporal_range": "1901-2021 (dataset is not updated after 2021)",
        "spatial_range": "Single IMD grid point 72.75E / 19.00N (Mumbai)",
        "format": "CSV (13.5 KB), public domain",
        "license": "Public Domain (PDDL) per portal metadata",
        "authentication": "none, BUT the site is behind Cloudflare bot protection",
        "status": STATUS_BLOCKED,
        "status_note": "Tested 2026-11-30: direct CSV and CKAN API both return HTTP 403 "
                       "(Cloudflare challenge) to scripted clients. Download the CSV in a "
                       "normal browser from the dataset page and drop it into "
                       "data/raw/rainfall/opencity/ — the downloader will detect and "
                       "validate the manual file.",
        "verified_on": "2026-11-30",
        "script": "scripts/download_rainfall.py",
    },
    {
        "key": "imd_grid25_netcdf",
        "dataset": "rainfall",
        "organization": "India Meteorological Department, Climate Prediction Group, Pune",
        "name": "IMD 0.25° x 0.25° daily gridded rainfall over India (yearly NetCDF)",
        "url": config.IMD_GRID_PAGE,
        "coverage": "Daily rainfall (mm) on a 135x129 grid, 6.5N-38.5N / 66.5E-100E; "
                   "365/366 records per yearly file; includes Mumbai",
        "temporal_range": "1901 to 2025 released (page text says 1901-2024, but the "
                          "year selector also serves 2025; 2026 returned a 0-byte "
                          "file on 2026-11-30 -> latest available: 2025)",
        "spatial_range": "India (whole country file ~25 MB/year; clip to Mumbai in "
                         "the processing phase — do not pre-clip the raw archive)",
        "format": "NetCDF classic (indYYYY_rfp25.nc, ~25.4 MB/year)",
        "license": "IMD research data — free for academic use with citation; "
                   "IMD disclaimer applies (see the source page)",
        "authentication": "none (tested: HTTP 200 form POST to RF25.php)",
        "status": STATUS_VERIFIED,
        "status_note": "Tested 2026-11-30: POST RF25.php with RF25=<year> returns a "
                       "valid NetCDF (CDF magic) for 2024 and 2025. Cite Pai et al. "
                       "(2014), MAUSAM 65(1), 1-18. ~3.1 GB for 1901-2025.",
        "verified_on": "2026-11-30",
        "script": "scripts/download_rainfall.py --source imd_grid",
    },
    {
        "key": "imd_official_api",
        "dataset": "rainfall",
        "organization": "India Meteorological Department (IMD), Ministry of Earth Sciences",
        "name": "IMD official API portal (district/state rainfall, current weather)",
        "url": "https://api.imd.gov.in/public/api_reference.html",
        "coverage": "District-wise and state-wise rainfall, station observations, forecasts",
        "temporal_range": "varies per endpoint (documented on the reference page)",
        "spatial_range": "India, district/state level",
        "format": "JSON",
        "license": "Government of India data; usage per IMD terms",
        "authentication": "API key required — register/apply at api.imd.gov.in",
        "status": STATUS_CREDENTIALS,
        "status_note": "Tested 2026-11-30: endpoints return HTTP 401 without a key. "
                       "Request a key from IMD, put it in .env as IMD_API_KEY, then "
                       "re-run the rainfall downloader (the exact key parameter name "
                       "must be confirmed from IMD's documentation when the key is issued).",
        "verified_on": "2026-11-30",
        "script": "scripts/download_rainfall.py",
    },
    {
        "key": "imd_data_service_portal",
        "dataset": "rainfall",
        "organization": "IMD Data Service Portal (dsp.imdpune.gov.in)",
        "name": "Historical meteorological data (gridded + station, long records)",
        "url": "https://dsp.imdpune.gov.in/",
        "coverage": "Long-period IMD gridded rainfall (0.25 deg) and station data",
        "temporal_range": "decades of history (per portal)",
        "spatial_range": "India",
        "format": "varies (netCDF/CSV)",
        "license": "IMD terms apply",
        "authentication": "portal registration required",
        "status": STATUS_CREDENTIALS,
        "status_note": "NOT tested programmatically. Register on the portal, download "
                       "the Mumbai/gridded file manually and place it under "
                       "data/raw/rainfall/imd_dsp/ — the loader will pick it up.",
        "verified_on": "2026-11-30",
        "script": "scripts/download_rainfall.py",
    },
    {
        "key": "iitm_mumbai_mesonet",
        "dataset": "rainfall",
        "organization": "IITM Pune / IMD / BMC (Mumbai Rainfall mesonet)",
        "name": "Mumbai mesonet high-resolution rain-gauge network (~139 stations)",
        "url": "https://mumbairain.tropmet.res.in/",
        "coverage": "Live rainfall at 15-min/hourly steps across Mumbai + Navi Mumbai",
        "temporal_range": "live only on the public site; historical data on request",
        "spatial_range": "Mumbai metropolitan area",
        "format": "web portal (historical release by arrangement)",
        "license": "Free for research and academic use (stated on the site)",
        "authentication": "none for live view; historical data: email the data curator",
        "status": STATUS_REQUEST,
        "status_note": "Site states: 'MESONET high-resolution rain gauge data is freely "
                       "accessible for research and academic purpose' — contact "
                       "sunil.khadgarai@tropmet.res.in for historical extracts. "
                       "The public site shows live values only (tested 2026-11-30).",
        "verified_on": "2026-11-30",
        "script": "scripts/download_rainfall.py",
    },
    # ---------------- Tide (Phase 5) --------------------------------------
    {
        "key": "incois_tide",
        "dataset": "tide",
        "organization": "INCOIS, Ministry of Earth Sciences",
        "name": "INCOIS tide tables / ocean data for the Indian coast",
        "url": "https://incois.gov.in/",
        "coverage": "Tide predictions and observations for Indian ports incl. Mumbai",
        "temporal_range": "to be determined in Phase 5",
        "spatial_range": "Indian coast",
        "format": "PDF / web / possible API",
        "license": "Government of India",
        "authentication": "unknown until Phase 5 verification",
        "status": STATUS_UNVERIFIED,
        "status_note": "Planned source for Phase 5 (tide downloader). Not yet tested — "
                       "no claim is made about its availability.",
        "verified_on": "",
        "script": "scripts/download_tide.py (Phase 5)",
    },
    {
        "key": "indian_navy_tide_tables",
        "dataset": "tide",
        "organization": "Indian Naval Hydrographic Department",
        "name": "Official Indian Tide Tables (annual)",
        "url": "https://hydrobharat.gov.in/",
        "coverage": "Published tide tables for Indian ports incl. Mumbai",
        "temporal_range": "annual publications",
        "spatial_range": "Indian ports",
        "format": "PDF",
        "license": "Government of India",
        "authentication": "none expected",
        "status": STATUS_UNVERIFIED,
        "status_note": "Planned source for Phase 5. Not yet tested.",
        "verified_on": "",
        "script": "scripts/download_tide.py (Phase 5)",
    },
    # ---------------- Terrain / DEM (Phase 6) ------------------------------
    {
        "key": "srtm_nasadem",
        "dataset": "terrain",
        "organization": "NASA / USGS (SRTM, NASADEM)",
        "name": "SRTM 30 m / NASADEM elevation covering the Mumbai tiles",
        "url": "https://earthexplorer.usgs.gov/",
        "coverage": "Only the DEM tile(s) intersecting MUMBAI_BBOX",
        "temporal_range": "acquired 2000 (SRTM) / 2016 (NASADEM)",
        "spatial_range": "Mumbai study area only",
        "format": "GeoTIFF",
        "license": "Public domain (US/NASA)",
        "authentication": "EarthExplorer needs a free USGS account; mirror options to be "
                          "verified in Phase 6",
        "status": STATUS_UNVERIFIED,
        "status_note": "Planned source for Phase 6 (DEM downloader computes which tiles "
                       "MUMBAI_BBOX needs). Not yet tested.",
        "verified_on": "",
        "script": "scripts/download_dem.py (Phase 6)",
    },
    # ---------------- HAND (Phase 7) --------------------------------------
    {
        "key": "hand_dataset",
        "dataset": "hand",
        "organization": "various (to be evaluated)",
        "name": "Height Above Nearest Drainage (HAND) product covering Mumbai",
        "url": "",
        "coverage": "Mumbai study area",
        "temporal_range": "n/a",
        "spatial_range": "Mumbai study area",
        "format": "GeoTIFF",
        "license": "to be evaluated",
        "authentication": "unknown",
        "status": STATUS_UNVERIFIED,
        "status_note": "Phase 7 will search for an authoritative ready-made HAND product. "
                       "If none covers Mumbai, HAND will NOT be fabricated — a documented "
                       "derivation pipeline will be provided instead and marked "
                       "'not yet generated'.",
        "verified_on": "",
        "script": "src/hand_pipeline.py (Phase 7)",
    },
    # ---------------- Satellite (Phase 8) ---------------------------------
    {
        "key": "copernicus_cdse",
        "dataset": "satellite",
        "organization": "European Space Agency / Copernicus Data Space Ecosystem",
        "name": "Sentinel-1 GRD and Sentinel-2 L2A products over Mumbai",
        "url": "https://catalogue.dataspace.copernicus.eu/odata/v1/Products",
        "coverage": "Mumbai polygon from mumbai_boundary.geojson (SRID=4326 "
                    "spatial intersection), configurable date range + S2 cloud filter",
        "temporal_range": "searched 2015-01-01 to today; catalogue returned "
                          "Sentinel-1 from 2015-03 and Sentinel-2 from 2015-11 "
                          "over the test area (mission start dates)",
        "spatial_range": "Mumbai study area only (actual polygon, not a bbox)",
        "format": "SAFE (zip) via Products(<id>)/$value",
        "license": "Copernicus free and open data policy",
        "authentication": "search: none; download: free account "
                          "(CDSE_USERNAME / CDSE_PASSWORD in .env)",
        "status": STATUS_CREDENTIALS,
        "status_note": "Catalogue search VERIFIED 2026-11-30 against the live "
                       "API: Collection/Name eq 'SENTINEL-1'/'SENTINEL-2', "
                       "OData.CSC.Intersects area=geography'SRID=4326;...' "
                       "polygon filter, cloudCover DoubleAttribute (camelCase), "
                       "$expand=Attributes, @odata.nextLink pagination, token "
                       "endpoint (client_id=cdse-public) and download endpoint "
                       "all tested. Search-only run returned 330 S1 + 1635 S2 "
                       "products for a Mumbai-area test polygon (2015-2026, "
                       "S2 cloud<=30%). The ZIP download itself has NOT been "
                       "executed: it requires a free CDSE account "
                       "(CDSE_USERNAME/CDSE_PASSWORD) which is not available "
                       "here — no download claims are made until it runs.",
        "verified_on": "2026-11-30",
        "script": "download_mumbai_sentinel.py (search-only default; "
                  "--download to fetch the selected products)",
    },
    # ---------------- Land use (Phase 8) ----------------------------------
    {
        "key": "landuse_mumbai",
        "dataset": "landuse",
        "organization": "to be evaluated (OSM / municipal / satellite-derived)",
        "name": "Mumbai land-use / land-cover",
        "url": "",
        "coverage": "Mumbai study area",
        "temporal_range": "to be determined",
        "spatial_range": "Mumbai study area",
        "format": "vector / raster",
        "license": "to be evaluated",
        "authentication": "unknown",
        "status": STATUS_UNVERIFIED,
        "status_note": "Phase 8 will verify what genuinely exists for Mumbai. Features "
                       "(built-up %, vegetation %, ...) are only produced if real data "
                       "is present.",
        "verified_on": "",
        "script": "scripts/download_landuse.py (Phase 8)",
    },
    # ---------------- Drainage (Phase 9) ----------------------------------
    {
        "key": "drainage_mumbai",
        "dataset": "drainage",
        "organization": "BMC / MCGM or other authoritative publisher (to be evaluated)",
        "name": "Mumbai storm-water drainage / river network",
        "url": "",
        "coverage": "Mumbai study area",
        "temporal_range": "to be determined",
        "spatial_range": "Mumbai study area",
        "format": "CSV / GeoJSON / Shapefile / GeoPackage",
        "license": "to be evaluated",
        "authentication": "unknown",
        "status": STATUS_UNVERIFIED,
        "status_note": "Phase 9 will search for official BMC/MCGM or OSM drainage data. "
                       "No drainage locations will be invented; if official data stays "
                       "inaccessible, an import pipeline is provided instead.",
        "verified_on": "",
        "script": "scripts/download_drainage.py (Phase 9)",
    },
    # ---------------- Waterlogging / flood labels (Phase 9) ---------------
    {
        "key": "waterlogging_records",
        "dataset": "waterlogging",
        "organization": "BMC reports / published studies / verified crowdsourced data "
                        "(to be evaluated)",
        "name": "Mumbai waterlogging and flood event records (labels + validation)",
        "url": "",
        "coverage": "Mumbai study area",
        "temporal_range": "to be determined",
        "spatial_range": "Mumbai study area",
        "format": "CSV / GeoJSON",
        "license": "to be evaluated per source",
        "authentication": "unknown",
        "status": STATUS_UNVERIFIED,
        "status_note": "Phase 9 will verify real record sources. Labels (Safe / Low "
                       "Inundation / Severe Alert) are only created if the records "
                       "support them; water depth stays NULL when unknown.",
        "verified_on": "",
        "script": "scripts/download_waterlogging.py (Phase 9)",
    },
    # ---------------- Mumbai boundary -------------------------------------
    {
        "key": "mumbai_boundary",
        "dataset": "boundary",
        "organization": "to be evaluated (ward boundaries: BMC / OSM / data portals)",
        "name": "Mumbai City + Suburban ward boundary",
        "url": "",
        "coverage": "Greater Mumbai administrative area",
        "temporal_range": "to be determined",
        "spatial_range": "Mumbai study area",
        "format": "GeoJSON / Shapefile",
        "license": "to be evaluated",
        "authentication": "unknown",
        "status": STATUS_UNVERIFIED,
        "status_note": "Until a verified boundary file exists in data/raw/boundary/, all "
                       "clipping uses MUMBAI_BBOX from src/config.py.",
        "verified_on": "",
        "script": "scripts/download_boundary.py (later phase)",
    },
]


# ---------------------------------------------------------------------------
# data/data_sources.json
# ---------------------------------------------------------------------------
def write_data_sources(refresh: bool = False) -> Path:
    """
    Create data/data_sources.json from SOURCES.

    If the file already exists it is kept as-is unless refresh=True
    (so your own edits/notes are not lost on every run).
    """
    config.ensure_directories()
    path = config.DATA_SOURCES_JSON

    if path.exists() and not refresh:
        return path

    payload = {
        "project": config.PROJECT_NAME,
        "seminar": config.SEMINAR_TITLE,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "note": "Status values are honest: sources may be blocked, require "
                "credentials, or be not yet verified. See README for details.",
        "sources": SOURCES,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    _logger.info("wrote %s (%d sources)", path.name, len(SOURCES))
    return path


def load_data_sources() -> dict:
    """Read data/data_sources.json (creates it first if missing)."""
    path = write_data_sources()
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# data/download_manifest.csv
# ---------------------------------------------------------------------------
class Manifest:
    """Append-only-with-upsert CSV log of every download attempt."""

    def __init__(self, path: Path | None = None):
        self.path = path or config.MANIFEST_CSV
        config.ensure_directories()
        if not self.path.exists():
            with open(self.path, "w", newline="", encoding="utf-8") as fh:
                csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS).writeheader()

    # -- reading -----------------------------------------------------------
    def read(self) -> pd.DataFrame:
        return pd.read_csv(self.path, dtype=str).fillna("")

    def rows(self, dataset: str | None = None) -> pd.DataFrame:
        df = self.read()
        if dataset:
            df = df[df["dataset"] == dataset]
        return df

    def is_done(self, dataset: str, file: str) -> bool:
        """True when this exact file already downloaded & validated OK."""
        df = self.rows(dataset)
        if df.empty or not file:
            return False
        row = df[df["file"] == file]
        return bool(not row.empty and row.iloc[0]["status"] in (STATUS_OK, STATUS_OK_MANUAL))

    # -- writing -----------------------------------------------------------
    def record(
        self,
        dataset: str,
        source: str,
        url: str,
        file: str | Path,
        status: str,
        notes: str = "",
        start_date: str = "",
        end_date: str = "",
        size: int | None = None,
    ) -> None:
        """Insert or update the row for (dataset, url, file)."""
        file_str = str(file)
        if size is None:
            p = Path(file_str)
            size = p.stat().st_size if p.exists() and p.is_file() else 0

        new_row = {
            "dataset": dataset,
            "source": source,
            "url": url,
            "file": file_str,
            "start_date": start_date,
            "end_date": end_date,
            "download_date": datetime.now().isoformat(timespec="seconds"),
            "status": status,
            "size": str(size),
            "notes": notes,
        }

        df = self.read()
        mask = (df["dataset"] == dataset) & (df["url"] == url) & (df["file"] == file_str)
        if mask.any():
            df.loc[mask, list(new_row.keys())] = list(new_row.values())
        else:
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)

        df.to_csv(self.path, index=False, encoding="utf-8")
        _logger.debug("manifest: %s / %s -> %s", dataset, file_str, status)

    # -- reporting ---------------------------------------------------------
    def summary(self) -> pd.DataFrame:
        """Compact per-source status table (with overall date coverage)."""
        df = self.read()
        if df.empty:
            return df
        agg = (
            df.groupby(["dataset", "source", "status"], as_index=False)
            .agg(
                files=("file", "count"),
                first_date=("start_date", lambda s: min([d for d in s if d], default="")),
                last_date=("end_date", lambda s: max([d for d in s if d], default="")),
                total_bytes=("size", lambda s: s.astype(int).sum()),
            )
            .sort_values(["dataset", "status"])
        )
        return agg


def print_manifest_summary(dataset: str | None = None) -> None:
    """Pretty-print today's manifest rows for a dataset (or everything)."""
    m = Manifest()
    df = m.rows(dataset)
    if df.empty:
        print("  (manifest is empty — no downloads recorded yet)")
        return
    show = [
        c for c in ["dataset", "source", "file", "start_date", "end_date", "status", "notes"]
        if c in df.columns
    ]
    with pd.option_context("display.max_colwidth", 70, "display.width", 200):
        print(df[show].to_string(index=False))


if __name__ == "__main__":
    # Self-check:  python -m src.registry
    write_data_sources(refresh=True)
    Manifest()
    print(f"sources  : {len(SOURCES)} -> {config.DATA_SOURCES_JSON}")
    print(f"manifest : {config.MANIFEST_CSV}")
