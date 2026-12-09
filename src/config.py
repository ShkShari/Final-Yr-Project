"""
Central configuration for the whole project.

ALL dates, URLs, coordinates and credentials live here (or in .env).
No other module should hard-code them.

Key ideas:
  * END_YEAR is the current year by default, so the project never goes stale.
  * Every value can be overridden through environment variables / .env.
  * Mumbai study area is a bounding box (west, south, east, north) that
    every downloader and clipping step uses.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths  (project root = folder that contains src/ and scripts/)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
FINAL_DIR = DATA_DIR / "final"

RAW_SUBDIRS = [
    "rainfall",
    "tide",
    "terrain",
    "hand",
    "satellite",
    "landuse",
    "drainage",
    "waterlogging",
    "boundary",
]

MODELS_DIR = PROJECT_ROOT / "models"
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"
LOGS_DIR = PROJECT_ROOT / "logs"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
OUTPUT_SUBDIRS = ["figures", "maps", "reports", "metrics"]

MANIFEST_CSV = DATA_DIR / "download_manifest.csv"
DATA_SOURCES_JSON = DATA_DIR / "data_sources.json"


def ensure_directories() -> None:
    """Create every project folder that the pipeline writes to."""
    for d in [RAW_DIR, PROCESSED_DIR, FINAL_DIR, MODELS_DIR, NOTEBOOKS_DIR, LOGS_DIR, OUTPUTS_DIR]:
        d.mkdir(parents=True, exist_ok=True)
    for name in RAW_SUBDIRS:
        (RAW_DIR / name).mkdir(parents=True, exist_ok=True)
    for name in OUTPUT_SUBDIRS:
        (OUTPUTS_DIR / name).mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Minimal .env loader  (works without python-dotenv; uses it if installed)
# ---------------------------------------------------------------------------
def load_env(path: Path | None = None) -> None:
    """Load KEY=VALUE pairs from .env into os.environ (existing keys win)."""
    env_path = path or PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    try:  # prefer python-dotenv if the user has it installed
        from dotenv import load_dotenv as _load

        _load(env_path, override=False)
        return
    except ImportError:
        pass
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def env_int(key: str, default: int) -> int:
    raw = os.environ.get(key, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def env_float(key: str, default: float) -> float:
    raw = os.environ.get(key, "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


def env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "y", "on")


load_env()

# ---------------------------------------------------------------------------
# Project identity
# ---------------------------------------------------------------------------
PROJECT_NAME = env("PROJECT_NAME", "Waterlogging Detection and Prediction in Mumbai City")
SEMINAR_TITLE = env(
    "SEMINAR_TITLE",
    "Machine Learning Approaches for Urban Flood and Waterlogging Prediction in Mumbai",
)
PROJECT_ROOT_NAME = env("PROJECT_NAME_SLUG", "mumbai_waterlogging")

# ---------------------------------------------------------------------------
# Study area: Mumbai only (NOT the whole state of Maharashtra)
# Bounding box = [west, south, east, north] in decimal degrees, EPSG:4326.
# Approximate box covering Greater Mumbai (City + Suburban) plus a small
# margin so coastal/waterfront pixels are included. Replace with the exact
# ward-boundary file in data/raw/boundary/ once downloaded (later phase).
# ---------------------------------------------------------------------------
MUMBAI_BBOX = json.loads(env("MUMBAI_BBOX", "[72.75, 18.85, 73.05, 19.35]"))
MUMBAI_BBOX_W, MUMBAI_BBOX_S, MUMBAI_BBOX_E, MUMBAI_BBOX_N = MUMBAI_BBOX
MUMBAI_CENTER_LAT = (MUMBAI_BBOX_S + MUMBAI_BBOX_N) / 2
MUMBAI_CENTER_LON = (MUMBAI_BBOX_W + MUMBAI_BBOX_E) / 2

# ---------------------------------------------------------------------------
# Time range
#   START_YEAR / END_YEAR control every historical downloader.
#   END_YEAR defaults to the current calendar year (2026 today), so re-running
#   the scripts next year automatically asks for the new year as well.
#   If a source has no data for a year, the downloader records
#   "latest available: YYYY" instead of pretending the data exists.
# ---------------------------------------------------------------------------
CURRENT_YEAR = date.today().year
START_YEAR = env_int("START_YEAR", 2015)
END_YEAR = env_int("END_YEAR", CURRENT_YEAR)

TODAY = date.today().isoformat()


def clamp_end_year() -> int:
    return min(END_YEAR, CURRENT_YEAR)


# ---------------------------------------------------------------------------
# Rainfall configuration
# ---------------------------------------------------------------------------
RAINFALL_START_DATE = env("RAINFALL_START_DATE", f"{START_YEAR}-01-01")
RAINFALL_END_DATE = env("RAINFALL_END_DATE", TODAY)          # latest available by default
RAINFALL_HOURLY = env_bool("RAINFALL_HOURLY", True)          # hourly series from Open-Meteo
RAINFALL_SOURCES = [
    s.strip()
    for s in env(
        "RAINFALL_SOURCES",
        "open_meteo,nwdp_imd,imd_grid,opencity_monthly,imd_api",
    ).split(",")
    if s.strip()
]

# Reference points used to pull Open-Meteo grid rainfall for Mumbai.
# NOTE: coordinates are APPROXIMATE reference locations (not surveyed
# station positions). Edit them freely in .env — the API returns the grid
# cell nearest to the requested point, and reports the cell centre back.
RAINFALL_POINTS = json.loads(
    env(
        "RAINFALL_POINTS",
        json.dumps(
            [
                {"name": "mumbai_city_centre", "lat": 19.0760, "lon": 72.8777,
                 "note": "approx. Mumbai city centre reference point"},
                {"name": "santacruz", "lat": 19.0887, "lon": 72.8679,
                 "note": "approx. location of IMD Santacruz observatory area"},
                {"name": "colaba", "lat": 18.9067, "lon": 72.8147,
                 "note": "approx. location of IMD Colaba observatory area"},
            ]
        ),
    )
)

# Open-Meteo (open historical weather API, no key needed)
OPEN_METEO_URL = env("OPEN_METEO_URL", "https://archive-api.open-meteo.com/v1/archive")
OPEN_METEO_TIMEZONE = env("OPEN_METEO_TIMEZONE", "Asia/Kolkata")
OPEN_METEO_YEARS_PER_REQUEST = env_int("OPEN_METEO_YEARS_PER_REQUEST", 1)

# NWIC National Water Data Portal — IMD district-wise daily rainfall (Govt. of India)
NWDP_IMD_URL = env(
    "NWDP_IMD_URL",
    "https://nwdp.nwic.gov.in/dataset/9380580f-9bf0-4708-9773-0cea3cbc595a/"
    "resource/8752174f-1d17-4aaf-8058-2eb396f50157/download/rainfall_districtwise_daily_imd.csv",
)
NWDP_MUMBAI_DISTRICTS = ["MUMBAI CITY", "SUBURBAN MUMBAI"]

# OpenCity CKAN mirror of IMD monthly Mumbai rainfall 1901-2021
OPENCITY_MONTHLY_URL = env(
    "OPENCITY_MONTHLY_URL",
    "https://data.opencity.in/dataset/c0e2f1ba-848a-4716-982b-d42636c44bf5/"
    "resource/3b1fcae7-b24f-431f-a259-64b56077acd5/download/6b7b0aed-e31d-433b-ba6d-b17b08a000df.csv",
)

# IMD official API (requires an API key issued by IMD)
IMD_API_BASE = env("IMD_API_BASE", "https://api.imd.gov.in/api/v1")
IMD_API_KEY = env("IMD_API_KEY", "")   # NEVER hard-code; put it in .env

# IMD Pune 0.25° x 0.25° daily gridded rainfall, NetCDF, 1901 -> latest released.
# The page offers a year <select> that POSTs to RF25.php; the downloader probes
# each year and stops honestly when the server returns an empty file
# (2026 was still empty on 2026-11-30 -> "latest available: 2025").
IMD_GRID_PAGE = env(
    "IMD_GRID_PAGE", "https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html"
)
IMD_GRID_ENDPOINT = env(
    "IMD_GRID_ENDPOINT", "https://imdpune.gov.in/cmpg/Griddata/RF25.php"
)
IMD_GRID_START_YEAR = env_int("IMD_GRID_START_YEAR", 1901)
IMD_GRID_END_YEAR = env_int("IMD_GRID_END_YEAR", CURRENT_YEAR)  # stop early if data ends

# ---------------------------------------------------------------------------
# HTTP behaviour (retries / timeouts / rate limiting)
# ---------------------------------------------------------------------------
HTTP_TIMEOUT = env_int("HTTP_TIMEOUT", 60)             # seconds per attempt
HTTP_RETRIES = env_int("HTTP_RETRIES", 3)
HTTP_BACKOFF = env_float("HTTP_BACKOFF", 2.0)          # exponential backoff base (seconds)
RATE_LIMIT_SECONDS = env_float("RATE_LIMIT_SECONDS", 0.5)  # pause between requests
USER_AGENT = env(
    "USER_AGENT",
    "mumbai-waterlogging-diploma-project/1.0 (student research; contact via project repo)",
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOG_FILE = LOGS_DIR / "project.log"
LOG_LEVEL = env("LOG_LEVEL", "INFO").upper()


def get_logger(name: str) -> logging.Logger:
    """Return a logger that prints to terminal AND appends to logs/project.log."""
    ensure_directories()
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    logger.addHandler(stream)

    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)
    return logger


# ---------------------------------------------------------------------------
# Small helpers used by several modules
# ---------------------------------------------------------------------------
def year_range() -> range:
    """Range of years every historical downloader should attempt."""
    return range(START_YEAR, clamp_end_year() + 1)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


if __name__ == "__main__":
    # Quick self-check:  python -m src.config
    ensure_directories()
    print(f"PROJECT_NAME      : {PROJECT_NAME}")
    print(f"PROJECT_ROOT      : {PROJECT_ROOT}")
    print(f"CURRENT_YEAR      : {CURRENT_YEAR}")
    print(f"year range        : {START_YEAR} .. {clamp_end_year()}")
    print(f"rainfall dates    : {RAINFALL_START_DATE} .. {RAINFALL_END_DATE}")
    print(f"MUMBAI_BBOX       : {MUMBAI_BBOX}  (W,S,E,N)")
    print(f"rainfall sources  : {RAINFALL_SOURCES}")
    print(f"rainfall points   : {[p['name'] for p in RAINFALL_POINTS]}")
    print(f"IMD_API_KEY set?  : {'yes' if IMD_API_KEY else 'no'}")
