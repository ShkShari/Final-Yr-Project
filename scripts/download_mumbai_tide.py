#!/usr/bin/env python3
"""
INCOIS Mumbai / JNPT Tide Gauge Downloader
==========================================

Source (verified, official, no third-party data):

  INCOIS Ocean Observation Network / Tsunami Early Warning Centre
  Station XML : https://tsunami.incois.gov.in/itews/homexmls/TideStations.xml
  Chart page  : https://tsunami.incois.gov.in/TEWS/Link.do?function=tgChartNat&stationName=Mumbai&sensorName=RAD&timePeriod=1&flag=0
  JSON data   : https://tsunami.incois.gov.in/itews/JSONS/MUMBAI_{1|7|30}.json
                https://tsunami.incois.gov.in/itews/JSONS/JNPT_{1|7|30}.json

CRITICAL LIMITATION
-------------------
The verified public endpoints expose only a ROLLING 1 / 7 / 30-day window.
There is NO verified public unauthenticated endpoint for the historical period
2025-01-01 .. 2026-12-03. This script therefore downloads only the real
observations INCOIS currently publishes and NEVER fabricates, interpolates,
smooths, or substitutes data from any other source.

Usage:
    python scripts/download_mumbai_tide.py --period 30
    python scripts/download_mumbai_tide.py --period 7
    python scripts/download_mumbai_tide.py --period 1
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd
import requests

# --------------------------------------------------------------------------
# Constants (verified against official INCOIS pages)
# --------------------------------------------------------------------------
STATION_XML_URL = "https://tsunami.incois.gov.in/itews/homexmls/TideStations.xml"
CHART_PAGE_URL = (
    "https://tsunami.incois.gov.in/TEWS/Link.do?function=tgChartNat"
    "&stationName={station}&sensorName=RAD&timePeriod=1&flag=0"
)
JSON_URL_TEMPLATE = "https://tsunami.incois.gov.in/itews/JSONS/{file_stem}_{period}.json"

# display-name -> JSON file stem (verified: the JSON filename uses the
# UPPERCASED display name, e.g. "Mumbai" -> MUMBAI_30.json)
TARGET_STATIONS = {
    "mumba": {"display_name": "Mumbai", "file_stem": "MUMBAI"},
    "jnpt": {"display_name": "Jnpt", "file_stem": "JNPT"},
}

SUPPORTED_PERIODS = (1, 7, 30)          # verified endpoints only
OBSERVED_SERIES_NAME = "RAD"            # observed tide-gauge series only
DEFAULT_PERIOD = 30

REQUESTED_START = "2025-01-01"          # user-requested historical period
REQUESTED_END = "2026-12-03"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 "
    "INCOIS-TideDownloader/1.0 (research use)"
)

REQUEST_TIMEOUT = (15, 120)             # (connect, read) seconds
MAX_RETRIES = 3
BACKOFF_BASE = 2.0                      # seconds; exponential

IST = timezone(timedelta(hours=5, minutes=30))

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "tide"
LOG_DIR = PROJECT_ROOT / "logs"
OUTPUT_CSV = DATA_DIR / "mumbai_tide_latest.csv"
STATIONS_CSV = DATA_DIR / "mumbai_tide_stations.csv"
LOG_FILE = LOG_DIR / "mumbai_tide_download.log"

CSV_COLUMNS = [
    "station_code",
    "station_name",
    "latitude",
    "longitude",
    "timestamp_utc",
    "timestamp_ist",
    "observed_level_m",
]

STATION_CSV_COLUMNS = [
    "station_code",
    "station_name",
    "latitude",
    "longitude",
    "owner",
    "status",
    "source_url",
]


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
def setup_logging() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("incois_tide")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )

    fh = logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    return logger


# --------------------------------------------------------------------------
# HTTP with retries + exponential backoff
# --------------------------------------------------------------------------
def build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    return session


def _is_tls_chain_error(exc: BaseException) -> bool:
    """True when the failure is certificate-chain verification, not a bad URL."""
    if isinstance(exc, requests.exceptions.SSLError):
        return True
    msg = str(exc).lower()
    return "certificate verify failed" in msg or "unable to get local issuer" in msg


def fetch(session: requests.Session, url: str, logger: logging.Logger) -> requests.Response:
    """GET with retries and exponential backoff. Raises on final failure.

    Known environment issue (verified): tsunami.incois.gov.in serves an
    INCOMPLETE certificate chain (GlobalSign intermediate not sent), so no
    local CA bundle can verify it. If that specific error persists across all
    retries, we retry ONCE with TLS verification disabled and log a prominent
    warning. Other failures are never downgraded.
    """
    last_exc: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info("GET %s (attempt %d/%d)", url, attempt, MAX_RETRIES)
            resp = session.get(url, timeout=REQUEST_TIMEOUT, verify=True)
            logger.info("HTTP status %s for %s", resp.status_code, url)
            resp.raise_for_status()
            if not resp.content:
                raise ValueError(f"Empty response body from {url}")
            return resp
        except (requests.RequestException, ValueError) as exc:
            last_exc = exc
            logger.warning("Attempt %d failed for %s: %s", attempt, url, exc)
            if attempt < MAX_RETRIES:
                delay = BACKOFF_BASE ** attempt
                logger.info("Backing off %.1f s before retry", delay)
                time.sleep(delay)

    if _is_tls_chain_error(last_exc):
        logger.warning(
            "TLS certificate chain verification failed for %s "
            "(server sends incomplete chain: GlobalSign intermediate missing). "
            "Retrying ONCE with verification disabled. "
            "Data still comes directly from the official INCOIS host.",
            url,
        )
        try:
            resp = session.get(url, timeout=REQUEST_TIMEOUT, verify=False)
            logger.warning("UNVERIFIED TLS fetch: HTTP %s for %s", resp.status_code, url)
            resp.raise_for_status()
            if not resp.content:
                raise ValueError(f"Empty response body from {url}")
            return resp
        except (requests.RequestException, ValueError) as exc:
            raise RuntimeError(
                f"Download failed (even unverified) for {url}: {exc}"
            ) from exc

    raise RuntimeError(f"Download failed after {MAX_RETRIES} attempts: {url} ({last_exc})")


# --------------------------------------------------------------------------
# Station XML parsing
# --------------------------------------------------------------------------
def parse_stations(xml_text: str, logger: logging.Logger) -> dict[str, dict]:
    """Parse the official station XML and verify our two target stations."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"Station XML is malformed: {exc}") from exc

    stations: dict[str, dict] = {}
    for st in root.findall("station"):
        code = (st.findtext("statname") or "").strip().lower()
        if not code:
            continue
        stations[code] = {
            "station_code": code,
            "station_name": (st.findtext("statrealName") or "").strip(),
            "latitude": (st.findtext("latitude") or "").strip(),
            "longitude": (st.findtext("longitude") or "").strip(),
            "owner": (st.findtext("owner") or "").strip(),
            "status": (st.get("status") or "").strip(),
            "last_reported": (st.findtext("date") or "").strip(),
        }

    logger.info("Station XML parsed: %d stations listed", len(stations))

    verified: dict[str, dict] = {}
    for code, expected in TARGET_STATIONS.items():
        info = stations.get(code)
        if info is None:
            logger.error("Station '%s' NOT found in official XML", code)
            continue
        # Cross-check XML values against the previously verified reference.
        if info["station_name"].lower() != expected["display_name"].lower():
            logger.warning(
                "Station '%s' display name differs: XML='%s' expected='%s'",
                code, info["station_name"], expected["display_name"],
            )
        if info["latitude"] in ("", None) or info["longitude"] in ("", None):
            logger.error("Station '%s' has no coordinates in official XML", code)
            continue
        verified[code] = info
        logger.info(
            "Verified station: %s (%s) lat=%s lon=%s owner=%s status=%s last=%s",
            info["station_name"], info["station_code"], info["latitude"],
            info["longitude"], info["owner"], info["status"], info["last_reported"],
        )

    missing = set(TARGET_STATIONS) - set(verified)
    if missing:
        logger.error("Missing verified stations: %s", ", ".join(sorted(missing)))
    if not verified:
        raise ValueError("No target stations could be verified from the official XML")
    return verified


# --------------------------------------------------------------------------
# JSON parsing -> RAD observations
# --------------------------------------------------------------------------
# INCOIS server bug (verified live, 2026-12-03): raw "epoch ms" values are
# shifted by 1900 years (they decode to year 0126 instead of 2026).
# Verified exact offset across MUMBAI_30.json and JNPT_30.json:
#   693961 days = 59,958,230,400,000 ms  (0126-11-03 <-> 2026-11-03)
INCOIS_TS_OFFSET_MS = 693961 * 86_400_000
INCOIS_TS_META_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M")


def _normalize_timestamps(
    raw_min: int,
    raw_max: int,
    series_meta: dict,
    station_code: str,
    logger: logging.Logger,
) -> int:
    """Return the correction (ms) to add so INCOIS timestamps become real UTC.

    Primary calibration: the series' own minAxisDate metadata string, which is
    authoritative INCOIS text. Fallback: the verified fixed 1900-year offset.
    The result is sanity-checked against the wall clock; on mismatch we raise
    instead of producing wrong dates.
    """
    if raw_min > 0:
        return 0  # timestamps already plausible epoch-ms

    offset = None
    meta_str = series_meta.get("minAxisDate")
    if isinstance(meta_str, str) and meta_str.strip():
        for fmt in INCOIS_TS_META_FORMATS:
            try:
                meta_dt = datetime.strptime(meta_str.strip(), fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            offset = int(meta_dt.timestamp() * 1000) - raw_min
            logger.info(
                "%s: timestamp offset calibrated from INCOIS minAxisDate='%s' -> %+d ms",
                station_code, meta_str, offset,
            )
            break
        else:
            logger.warning(
                "%s: could not parse minAxisDate='%s'; using verified fixed offset",
                station_code, meta_str,
            )

    if offset is None:
        offset = INCOIS_TS_OFFSET_MS
        logger.warning(
            "%s: raw timestamps decode to pre-1970 dates; applying verified "
            "INCOIS 1900-year server offset (%+d ms)",
            station_code, offset,
        )

    # Sanity check: corrected window must sit near "now" (data is rolling 30d).
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    corrected_max = raw_max + offset
    if not (now_ms - 400 * 86_400_000 <= corrected_max <= now_ms + 2 * 86_400_000):
        raise ValueError(
            f"Corrected timestamp window for {station_code} is implausible "
            f"(ends {datetime.fromtimestamp(corrected_max / 1000, tz=timezone.utc)}); "
            "refusing to write possibly-wrong dates"
        )
    return offset


def extract_rad_observations(
    payload: object,
    station_code: str,
    station_name: str,
    latitude: str,
    longitude: str,
    logger: logging.Logger,
) -> pd.DataFrame:
    """Extract ONLY the 'RAD' (observed) series into a clean DataFrame."""
    if not isinstance(payload, list):
        raise ValueError(
            f"Unexpected JSON root type for {station_code}: "
            f"{type(payload).__name__} (expected list)"
        )

    rad_series = None
    names = []
    for entry in payload:
        if isinstance(entry, dict):
            name = entry.get("name")
            names.append(str(name))
            if name == OBSERVED_SERIES_NAME and rad_series is None:
                rad_series = entry
    logger.info("Series present for %s: %s", station_code, ", ".join(names) or "(none)")

    if rad_series is None:
        raise ValueError(
            f"Observed series '{OBSERVED_SERIES_NAME}' missing for {station_code} "
            f"(found: {', '.join(names) or 'none'}) — download marked as FAILED"
        )

    data = rad_series.get("data")
    if not isinstance(data, list) or not data:
        raise ValueError(
            f"'{OBSERVED_SERIES_NAME}' series for {station_code} has no data points"
        )

    rows = []
    skipped = 0
    for point in data:
        # Expected shape: [epoch_milliseconds, level_meters]
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            skipped += 1
            continue
        ts_ms, level = point[0], point[1]
        try:
            ts_ms_i = int(ts_ms)
        except (TypeError, ValueError):
            skipped += 1
            continue
        if level is None:
            skipped += 1
            continue
        try:
            level_f = float(level)
        except (TypeError, ValueError):
            skipped += 1
            continue
        rows.append((ts_ms_i, level_f))

    if skipped:
        logger.warning(
            "%s: skipped %d malformed/empty RAD points (kept as gaps, not filled)",
            station_code, skipped,
        )
    if not rows:
        raise ValueError(f"No usable RAD observations for {station_code}")

    df = pd.DataFrame(rows, columns=["_ts_ms", "observed_level_m"])

    # Correct INCOIS's verified 1900-year timestamp bug (calibrated via the
    # series' own minAxisDate metadata; sanity-checked against wall clock).
    offset = _normalize_timestamps(
        int(df["_ts_ms"].min()),
        int(df["_ts_ms"].max()),
        rad_series,
        station_code,
        logger,
    )
    if offset:
        df["_ts_ms"] = df["_ts_ms"] + offset

    # Exact duplicate timestamps: keep FIRST occurrence only (no averaging).
    dup_mask = df.duplicated(subset=["_ts_ms"], keep="first")
    n_dups = int(dup_mask.sum())
    if n_dups:
        logger.info("%s: removing %d exact duplicate timestamps", station_code, n_dups)
        df = df[~dup_mask]

    # Epoch ms -> timezone-aware UTC datetime, then IST column.
    df["timestamp_utc"] = pd.to_datetime(df["_ts_ms"], unit="ms", utc=True)
    df["timestamp_ist"] = df["timestamp_utc"].dt.tz_convert(IST)
    df = df.drop(columns=["_ts_ms"])

    df["station_code"] = station_code
    df["station_name"] = station_name
    df["latitude"] = latitude
    df["longitude"] = longitude

    df = df.sort_values(["station_code", "timestamp_utc"], kind="mergesort")
    df = df.reset_index(drop=True)
    logger.info(
        "%s: %d RAD observations parsed (duplicates removed: %d)",
        station_code, len(df), n_dups,
    )
    return df, n_dups


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Download verified public INCOIS tide-gauge observations (RAD series)."
    )
    p.add_argument(
        "--period",
        type=int,
        default=DEFAULT_PERIOD,
        choices=SUPPORTED_PERIODS,
        help="Rolling window in days: 1, 7 or 30 (default: 30). "
             "Other values are rejected — they are not verified endpoints.",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging()

    logger.info("=" * 70)
    logger.info("SCRIPT START")
    logger.info("Requested historical period: %s to %s", REQUESTED_START, REQUESTED_END)
    logger.info("Public rolling period selected: %d days", args.period)

    print("\nINCOIS Mumbai Tide Downloader")
    print("--------------------------------")
    print("Source: Official INCOIS (Ocean Observation Network / TEWS)")
    print(f"Public period requested: {args.period} days")

    session = build_session()
    station_rows: list[dict] = []
    frames: list[pd.DataFrame] = {}
    failures: dict[str, str] = {}
    dup_counts: dict[str, int] = {}

    # ---- 1. Station XML ------------------------------------------------
    try:
        resp = fetch(session, STATION_XML_URL, logger)
        verified = parse_stations(resp.text, logger)
    except Exception as exc:
        logger.exception("Station XML download/verification FAILED: %s", exc)
        print(f"\nERROR: station XML failed: {exc}")
        return 1

    # ---- 2. Per-station JSON downloads ---------------------------------
    for code, expected in TARGET_STATIONS.items():
        info = verified.get(code)
        if info is None:
            failures[code] = "not present/verified in official station XML"
            continue

        url = JSON_URL_TEMPLATE.format(file_stem=expected["file_stem"], period=args.period)
        logger.info("Downloading %s observations from %s", info["station_name"], url)
        try:
            resp = fetch(session, url, logger)
            try:
                payload = resp.json()
            except ValueError as jexc:
                raise ValueError(f"Malformed JSON from {url}: {jexc}") from jexc

            df, n_dups = extract_rad_observations(
                payload,
                station_code=code,
                station_name=info["station_name"],
                latitude=info["latitude"],
                longitude=info["longitude"],
                logger=logger,
            )
            frames[code] = df
            dup_counts[code] = n_dups

            tmin = df["timestamp_utc"].min()
            tmax = df["timestamp_utc"].max()
            logger.info(
                "%s: %d records | min=%s | max=%s",
                code, len(df),
                tmin.strftime("%Y-%m-%d %H:%M:%S UTC"),
                tmax.strftime("%Y-%m-%d %H:%M:%S UTC"),
            )
        except Exception as exc:
            failures[code] = str(exc)
            logger.error("%s download FAILED: %s", code, exc)

        station_rows.append(
            {
                "station_code": code,
                "station_name": info["station_name"],
                "latitude": info["latitude"],
                "longitude": info["longitude"],
                "owner": info["owner"],
                "status": info["status"],
                "source_url": CHART_PAGE_URL.format(station=info["station_name"]),
            }
        )

    if not frames:
        logger.error("No station data retrieved — nothing to write.")
        print("\nERROR: no data retrieved from INCOIS. See log:", LOG_FILE)
        print("Failures:", failures)
        return 1

    # ---- 3. Combined observations CSV ----------------------------------
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    combined = pd.concat(frames.values(), ignore_index=True)
    combined = combined.sort_values(["station_code", "timestamp_utc"], kind="mergesort")
    combined = combined.reset_index(drop=True)
    combined = combined[CSV_COLUMNS]
    combined.to_csv(OUTPUT_CSV, index=False, encoding="utf-8")
    logger.info("Wrote observations CSV: %s (%d rows)", OUTPUT_CSV, len(combined))

    # ---- 4. Station metadata CSV ---------------------------------------
    pd.DataFrame(station_rows, columns=STATION_CSV_COLUMNS).to_csv(
        STATIONS_CSV, index=False, encoding="utf-8"
    )
    logger.info("Wrote station metadata CSV: %s (%d rows)", STATIONS_CSV, len(station_rows))

    # ---- 5. Terminal summary -------------------------------------------
    print()
    for code, df in frames.items():
        tmin = df["timestamp_utc"].min().strftime("%Y-%m-%d %H:%M:%S UTC")
        tmax = df["timestamp_utc"].max().strftime("%Y-%m-%d %H:%M:%S UTC")
        print(f"{df['station_name'].iloc[0]} ({code}):")
        print(f"  Records: {len(df)}")
        print(f"  From: {tmin}")
        print(f"  To:   {tmax}")
    for code, err in failures.items():
        print(f"{code}: FAILED — {err}")

    print()
    print("Output:")
    print(f"  {OUTPUT_CSV}")
    print(f"  {STATIONS_CSV}")
    print(f"  Log: {LOG_FILE}")
    print()
    print("Historical limitation:")
    print(
        f"  {REQUESTED_START} to {REQUESTED_END} is NOT fully available through "
        "the verified public endpoint."
    )
    print(
        f"  Public INCOIS data retrieved: rolling {args.period}-day window only. "
        "Historical period before the available window is not publicly "
        "downloadable through the verified endpoint."
    )
    print("  Historical data must be formally requested from INCOIS if required.")
    print("No synthetic/interpolated/third-party data used.")

    if failures:
        logger.warning("Completed with failures: %s", failures)
        logger.info("SCRIPT END (partial success)")
        return 2

    logger.info("SCRIPT END (success)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
