#!/usr/bin/env python3
"""
Mumbai SRTM 1 Arc-Second Global (SRTMGL1.003) downloader — DOWNLOAD ONLY.

Official sources (all verified at development time against live services):
  Dataset   : SRTM 1 Arc-Second Global (NASA Shuttle Radar Topography Mission
              Global 1 arc second V003)
  Product ID: SRTMGL1.003
  DOI       : https://doi.org/10.5066/F7PR7TFT
  Archive   : LP DAAC (NASA) / USGS EROS
  Catalogue : NASA CMR  https://cmr.earthdata.nasa.gov/search/granules.json
              (anonymous cross-check of the tile list)
  Download  : USGS EarthExplorer  https://earthexplorer.usgs.gov
              via EROS Registration System (ers.cr.usgs.gov) single sign-on

Why EarthExplorer
-----------------
The NASA LP DAAC object store (lp-prod-protected) requires a NASA Earthdata
Login account, which is not available in this project. Per user direction the
tiles are downloaded from the official USGS EarthExplorer service using the
user's ERS credentials. EarthExplorer serves the SAME SRTMGL1.003 dataset
(discovers it as collection alias srtm_v3, entity IDs SRTM1<tile>V3, files
named <tile>_1arc_v3.tif).

Authentication
--------------
ERS credentials are read from environment variables or the project .env:
    USGS_ERS_USERNAME=...      (legacy alias: EARTHDATA_USERNAME)
    USGS_ERS_PASSWORD=...      (legacy alias: EARTHDATA_PASSWORD)
Without credentials the script reports the actual error and stops — it never
fabricates data.

Flow (reverse-engineered from EarthExplorer's own JS and verified end-to-end):
  1. GET  ers.cr.usgs.gov/login              -> CSRF token
  2. POST ers.cr.usgs.gov/login              -> SSO session (ERS_production_2)
  3. GET  earthexplorer.usgs.gov/            -> establishes .usgs.gov SSO cookie
  4. POST tabs/save                          -> spatial AOI (bbox polygon)
  5. POST dataset/select                     -> SRTM 1 Arc-Second Global
  6. POST scene/search                       -> entity IDs for the 4 tiles
  7. POST scene/downloadoptions/{ds}/{entity} -> product IDs (pick GeoTIFF)
  8. GET  download/{productId}/{entity}/     -> signed dds.cr.usgs.gov URL
  9. GET  signed URL                         -> the GeoTIFF bytes

Dataset facts
-------------
Resolution           : ~30 metres (1 arc-second)
Elevation unit       : metres
Horizontal datum     : WGS84
Vertical datum       : EGM96
Original acquisition : 11-22 February 2000 (single historical dataset, not yearly)

This script performs NO processing: no extraction, no merging, no clipping,
no reprojection, no resampling, no statistics, no previews. It only downloads
and integrity-checks (header/CRC verification without extracting anything).

Usage:
    python scripts/download_mumbai_srtm.py [--bbox]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import re
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

import requests

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BOUNDARY_GEOJSON = PROJECT_ROOT / "mumbai_boundary.geojson"

OUT_ROOT = PROJECT_ROOT / "data" / "raw" / "elevation" / "SRTM1"
TILES_DIR = OUT_ROOT / "original_tiles"
META_DIR = OUT_ROOT / "metadata"
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "mumbai_srtm_download.log"

EE_BASE = "https://earthexplorer.usgs.gov"
ERS_LOGIN_PAGE = "https://ers.cr.usgs.gov/login"

CMR_GRANULES_URL = "https://cmr.earthdata.nasa.gov/search/granules.json"
SHORT_NAME = "SRTMGL1"
VERSION = "003"

PRODUCT_NAME = "SRTM 1 Arc-Second Global"
PRODUCT_ID = "SRTMGL1.003"
ACQUISITION_PERIOD = "11-22 February 2000"
DOI = "https://doi.org/10.5066/F7PR7TFT"
DATASET_ALIAS = "srtm_v3"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
    "MumbaiSRTMDownloader/1.0 (research use)"
)

REQUEST_TIMEOUT = (15, 300)      # (connect, read) seconds
MAX_RETRIES = 3
BACKOFF_BASE = 2.0
LOGIN_COOLDOWN_S = 90            # ERS throttles rapid repeated logins (verified)
MIN_TIF_BYTES = 1_000_000        # a real 1-arc-sec GeoTIFF is ~25 MB


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
def setup_logging() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("srtm")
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
# Credentials (never logged)
# --------------------------------------------------------------------------
def load_dotenv_values(path: Path) -> dict[str, str]:
    """Minimal .env reader (no extra dependency)."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            values[key.strip()] = val.strip().strip('"').strip("'")
    except OSError as exc:
        print(f"Warning: could not read {path}: {exc}")
    return values


def get_ers_credentials() -> tuple[str | None, str | None]:
    """ERS (EarthExplorer) credentials from env or project .env.

    Accepts USGS_ERS_USERNAME/PASSWORD, falling back to the legacy
    EARTHDATA_USERNAME/PASSWORD keys.
    """
    file_vals = load_dotenv_values(PROJECT_ROOT / ".env")

    def pick(*keys: str) -> str | None:
        for k in keys:
            v = os.getenv(k) or file_vals.get(k)
            if v:
                return v
        return None

    user = pick("USGS_ERS_USERNAME", "EARTHDATA_USERNAME")
    pw = pick("USGS_ERS_PASSWORD", "EARTHDATA_PASSWORD")
    return user, pw


# --------------------------------------------------------------------------
# Boundary -> bounding box -> SRTM tile names
# --------------------------------------------------------------------------
def read_boundary_bbox(path: Path) -> tuple[float, float, float, float]:
    """Return (min_lon, min_lat, max_lon, max_lat) from the boundary GeoJSON."""
    if not path.is_file():
        raise FileNotFoundError(f"Boundary file not found: {path}")
    gj = json.loads(path.read_text(encoding="utf-8"))
    pts: list[list[float]] = []

    def walk(coords):
        if isinstance(coords[0], (int, float)):
            pts.append(coords[:2])
        else:
            for c in coords:
                walk(c)

    features = gj.get("features", [gj]) if gj.get("type") == "FeatureCollection" else [gj]
    for feat in features:
        geom = feat.get("geometry") or feat
        walk(geom["coordinates"])

    if not pts:
        raise ValueError("No coordinates found in boundary file")

    lons = [p[0] for p in pts]
    lats = [p[1] for p in pts]
    bbox = (min(lons), min(lats), max(lons), max(lats))
    if not (-180 <= bbox[0] <= 180 and -90 <= bbox[1] <= 90):
        raise ValueError(f"Boundary coordinates look invalid: {bbox}")
    return bbox


def tiles_for_bbox(bbox: tuple[float, float, float, float]) -> list[str]:
    """1-degree SRTM tile names (e.g. N19E072) intersecting the bbox."""
    min_lon, min_lat, max_lon, max_lat = bbox
    # A 1-degree tile spans [n, n+1). Tiles touched run from floor(min) up to
    # and including floor(max); an integer max only grazes the outer tile and
    # excludes it (verified: bbox lon 72.75..73.05 -> E072,E073; matches NASA
    # CMR granule hits exactly).
    lon_start = math.floor(min_lon)
    lon_end = math.floor(max_lon)
    if math.isclose(max_lon, float(lon_end)):
        lon_end -= 1
    lat_start = math.floor(min_lat)
    lat_end = math.floor(max_lat)
    if math.isclose(max_lat, float(lat_end)):
        lat_end -= 1

    names: list[str] = []
    for lat in range(lat_start, lat_end + 1):
        for lon in range(lon_start, lon_end + 1):
            ns = "N" if lat >= 0 else "S"
            ew = "E" if lon >= 0 else "W"
            names.append(f"{ns}{abs(lat):02d}{ew}{abs(lon):03d}")
    return names


# --------------------------------------------------------------------------
# NASA CMR cross-check (anonymous, official, non-fatal)
# --------------------------------------------------------------------------
def cross_check_cmr(bbox: tuple[float, float, float, float],
                    tiles: list[str],
                    logger: logging.Logger) -> dict:
    """Verify our tile list against NASA's official CMR granule catalogue."""
    bbox_str = f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}"
    try:
        resp = requests.get(
            CMR_GRANULES_URL,
            params={"short_name": SHORT_NAME, "version": VERSION,
                    "bounding_box": bbox_str, "page_size": 100},
            headers={"User-Agent": USER_AGENT},
            timeout=(15, 60),
        )
        resp.raise_for_status()
        entries = resp.json().get("feed", {}).get("entry", [])
        cmr_tiles = sorted({
            (e.get("producer_granule_id") or "").split(".")[0]
            for e in entries
        } - {""})
        match = cmr_tiles == sorted(tiles)
        logger.info(
            "CMR cross-check: CMR-Hits=%s tiles=%s match_expected=%s",
            resp.headers.get("CMR-Hits"), ", ".join(cmr_tiles), match,
        )
        if not match:
            logger.warning(
                "CMR tile list %s differs from locally computed %s",
                cmr_tiles, sorted(tiles),
            )
        return {"cmr_tiles": cmr_tiles, "match": match, "bbox": bbox_str}
    except Exception as exc:  # cross-check must never block the download
        logger.warning("CMR cross-check skipped (non-fatal): %s", exc)
        return {"cmr_tiles": None, "match": None, "bbox": bbox_str,
                "error": f"{type(exc).__name__}: {exc}"}


# --------------------------------------------------------------------------
# EarthExplorer / ERS session
# --------------------------------------------------------------------------
def ers_login(session: requests.Session, user: str, pw: str,
              logger: logging.Logger) -> None:
    """Log in to the EROS Registration System (handles transient throttling)."""
    last_detail = ""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = session.get(ERS_LOGIN_PAGE, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            m = re.search(
                r'<input[^>]*type="hidden"[^>]*name="csrf"[^>]*value="([^"]+)"',
                r.text, re.I,
            )
            if not m:
                raise RuntimeError("CSRF token not found on ERS login page")
            csrf = m.group(1)
            logger.info("ERS login attempt %d/%d for user '%s'",
                        attempt, MAX_RETRIES, user)
            r2 = session.post(
                ERS_LOGIN_PAGE,
                data={"username": user, "password": pw, "csrf": csrf},
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            )
            if "Logout" in r2.text:
                logger.info("ERS login OK (final URL: %s)", r2.url)
                return
            last_detail = f"HTTP {r2.status_code} at {r2.url} — no session established"
            logger.warning("ERS login rejected: %s", last_detail)
        except requests.RequestException as exc:
            last_detail = f"{type(exc).__name__}: {exc}"
            logger.warning("ERS login attempt %d failed: %s", attempt, last_detail)

        if attempt < MAX_RETRIES:
            cooldown = LOGIN_COOLDOWN_S * attempt
            logger.info("ERS throttling cooldown: waiting %d s before retry", cooldown)
            time.sleep(cooldown)

    raise RuntimeError(
        f"ERS login failed after {MAX_RETRIES} attempts ({last_detail}). "
        "Check USGS_ERS_USERNAME / USGS_ERS_PASSWORD in .env."
    )


def ee_open(session: requests.Session, logger: logging.Logger) -> None:
    """Open EarthExplorer so the .usgs.gov SSO cookie is established."""
    r = session.get(EE_BASE + "/", timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    if "Logout" not in r.text:
        raise RuntimeError("EarthExplorer did not recognize the ERS session (SSO)")
    logger.info("EarthExplorer session established")


def discover_dataset_id(session: requests.Session,
                        logger: logging.Logger) -> str:
    """Find the EarthExplorer collection ID for 'SRTM 1 Arc-Second Global'."""
    r = session.get(EE_BASE + "/dataset/categories", timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    html = r.text

    # Preferred: alias attribute on the dataset element
    m = re.search(
        r'data-datasetId="([0-9a-f]+)"[^>]*data-datasetAlias="' + DATASET_ALIAS + '"',
        html,
    )
    if not m:
        m = re.search(
            r'data-datasetAlias="' + DATASET_ALIAS + r'"[^>]*data-datasetId="([0-9a-f]+)"',
            html,
        )
    # Fallback: label text -> for="coll_<id>"
    if not m:
        m2 = re.search(
            r'for="coll_([0-9a-f]+)"[^>]*>\s*SRTM 1 Arc-Second Global\s*<', html
        ) or re.search(
            r'>\s*SRTM 1 Arc-Second Global\s*</label>', html
        )
        if m2 and m2.lastindex:
            m = m2
    if not m:
        raise RuntimeError(
            "Could not locate 'SRTM 1 Arc-Second Global' in the EarthExplorer "
            "dataset catalogue (dataset/categories)"
        )
    ds = m.group(1) if m.lastindex else None
    if not ds:
        # last-resort: label preceded by id anywhere nearby
        i = html.find("SRTM 1 Arc-Second Global")
        seg = html[max(0, i - 600):i]
        ids = re.findall(r'data-datasetId="([0-9a-f]+)"', seg) or \
            re.findall(r'coll_([0-9a-f]+)', seg)
        if not ids:
            raise RuntimeError("SRTM 1 Arc-Second Global dataset ID not resolvable")
        ds = ids[-1]
    logger.info("EarthExplorer dataset ID for '%s': %s", PRODUCT_NAME, ds)
    return ds


def save_spatial(session: requests.Session, bbox: tuple[float, float, float, float],
                 logger: logging.Logger) -> None:
    """Store the AOI polygon in the EE session (POST tabs/save)."""
    min_lon, min_lat, max_lon, max_lat = bbox
    corners = [(min_lat, min_lon), (min_lat, max_lon),
               (max_lat, max_lon), (max_lat, min_lon), (min_lat, min_lon)]
    coords = [{"c": i, "a": round(lat, 4), "o": round(lon, 4)}
              for i, (lat, lon) in enumerate(corners)]
    payload = {
        "tab": 1,
        "destination": 1,
        "coordinates": coords,
        "format": "dd",
        "dStart": "",
        "dEnd": "",
        "searchType": "polygon",
        "includeUnknownCC": "1",
        "maxCC": 100,
        "minCC": 0,
        "months": [],
        "pType": "polygon",
    }
    r = session.post(EE_BASE + "/tabs/save",
                     data={"data": json.dumps(payload)},
                     timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    logger.info("AOI saved to session (tabs/save -> %r)", r.text[:40])


def select_dataset(session: requests.Session, dataset_id: str,
                   logger: logging.Logger) -> None:
    r = session.post(EE_BASE + "/dataset/select",
                     data={"datasetId": dataset_id},
                     timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    try:
        body = r.json()
        if not body.get("success"):
            raise RuntimeError(f"dataset/select rejected: {body}")
    except ValueError:
        logger.warning("dataset/select returned non-JSON: %r", r.text[:120])
    logger.info("Dataset selected (%s)", dataset_id)


def search_entities(session: requests.Session, dataset_id: str,
                    logger: logging.Logger) -> list[str]:
    """Run the spatial search and return the scene entity IDs found."""
    r = session.post(EE_BASE + "/scene/search",
                     data={"datasetId": dataset_id, "resultsPerPage": "50"},
                     timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    html = r.text
    ents = set(re.findall(r'data-entityId=["\']([^"\']+)["\']', html, re.I))
    ents |= set(re.findall(r'\bSRTM1[NS]\d{2}[EW]\d{3}V3\b', html))
    entities = sorted(ents)
    logger.info("scene/search returned %d entity ID(s): %s",
                len(entities), ", ".join(entities) or "NONE")
    if not entities:
        logger.warning("scene/search snippet: %s",
                       re.sub(r"\s+", " ", html)[:400])
    return entities


def entity_to_tile(entity: str) -> str | None:
    m = re.fullmatch(r"SRTM1([NS]\d{2}[EW]\d{3})V3", entity, re.I)
    if not m:
        return None
    t = m.group(1).upper()
    # normalize: N18E072 style (lat always 2 digits, lon always 3)
    return t


# --------------------------------------------------------------------------
# Download options / signed URL
# --------------------------------------------------------------------------
def get_geotiff_product(session: requests.Session, dataset_id: str,
                        entity: str, logger: logging.Logger) -> str:
    """Return the productId of the 'GeoTIFF 1 Arc-second' option."""
    r = session.post(f"{EE_BASE}/scene/downloadoptions/{dataset_id}/{entity}/",
                     data={}, timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    html = r.text
    idxs = [(m.start(), m.group(1))
            for m in re.finditer(r'data-productid=["\']([^"\']+)["\']', html, re.I)]
    if not idxs:
        raise RuntimeError(f"No download options returned for {entity}")
    for i, (pos, pid) in enumerate(idxs):
        end = idxs[i + 1][0] if i + 1 < len(idxs) else len(html)
        seg = html[pos:end]
        label = re.search(r"(BIL|DTED|GeoTIFF)\s+1\s+Arc-second", seg, re.I)
        if label and label.group(1).lower() == "geotiff":
            logger.info("%s: GeoTIFF productId=%s", entity, pid)
            return pid
    labels = [re.search(r"(BIL|DTED|GeoTIFF)[^<]{0,40}", html[pos:]).group(0)
              for pos, _ in idxs
              if re.search(r"(BIL|DTED|GeoTIFF)", html[pos:pos + 400])]
    raise RuntimeError(
        f"No 'GeoTIFF 1 Arc-second' option for {entity} (found: {labels})"
    )


def get_signed_url(session: requests.Session, product_id: str, entity: str,
                   logger: logging.Logger) -> str:
    """Exchange productId/entityId for a short-lived signed download URL."""
    last = ""
    for attempt in range(1, MAX_RETRIES + 1):
        r = session.get(
            f"{EE_BASE}/download/{product_id}/{entity}/",
            headers={"X-Requested-With": "XMLHttpRequest"},
            timeout=REQUEST_TIMEOUT,
        )
        if r.status_code != 200:
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            logger.warning("%s: download endpoint attempt %d -> %s",
                           entity, attempt, last)
            time.sleep(BACKOFF_BASE ** attempt)
            continue
        try:
            body = r.json()
        except ValueError:
            last = f"non-JSON response: {r.text[:200]}"
            logger.warning("%s: %s", entity, last)
            time.sleep(BACKOFF_BASE ** attempt)
            continue
        url = body.get("url")
        if url:
            logger.info("%s: signed URL obtained (isPending=%s)",
                        entity, body.get("isPending"))
            return url
        last = f"no URL in response: {json.dumps(body)[:250]}"
        logger.warning("%s: attempt %d — %s", entity, attempt, last)
        time.sleep(5 * attempt)
    raise RuntimeError(f"Could not obtain download URL for {entity}: {last}")


# --------------------------------------------------------------------------
# Integrity checks (verification only — nothing is extracted to disk)
# --------------------------------------------------------------------------
def validate_download(path: Path) -> tuple[bool, str]:
    """Verify the downloaded file is a structurally sound TIFF or ZIP.

    Reads only headers/directory entries and CRCs — no extraction, no writes.
    """
    if not path.is_file():
        return False, "file missing"
    size = path.stat().st_size
    if size < MIN_TIF_BYTES:
        return False, f"file too small ({size} bytes)"
    with path.open("rb") as fh:
        magic = fh.read(4)

    if magic[:2] == b"PK":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                bad = zf.testzip()
                if bad is not None:
                    return False, f"CRC failure in member: {bad}"
                names = zf.namelist()
        except zipfile.BadZipFile as exc:
            return False, f"corrupt ZIP: {exc}"
        return True, f"ZIP OK ({size} bytes, {len(names)} member(s))"

    if magic in (b"II*\x00", b"MM\x00*"):
        order = "little-endian" if magic[:2] == b"II" else "big-endian"
        return True, f"GeoTIFF OK ({size} bytes, {order} TIFF header)"

    return False, f"unrecognized file header {magic!r}"


# --------------------------------------------------------------------------
# Download one tile
# --------------------------------------------------------------------------
def predicted_filename(tile: str) -> str:
    """EarthExplorer serves n19_e073_1arc_v3.tif for tile N19E073."""
    return f"{tile[0].lower()}{tile[1:3]}_{tile[3].lower()}{tile[4:]}_1arc_v3.tif"


def download_tile(session: requests.Session, tile: str, dataset_id: str,
                  entity: str, dest_dir: Path,
                  logger: logging.Logger) -> dict:
    record: dict = {
        "tile": tile,
        "entity_id": entity,
        "product_id": None,
        "source_url": None,
        "local_path": None,
        "status": "failed",
        "detail": "",
        "size_bytes": None,
        "sha256": None,
        "downloaded_at_utc": None,
        "integrity": "",
    }

    # Skip already-valid files (server filename is deterministic per tile)
    existing = dest_dir / predicted_filename(tile)
    if existing.is_file():
        ok, detail = validate_download(existing)
        if ok:
            record.update(status="skipped_existing",
                          detail=f"already present and validated: {detail}",
                          local_path=str(existing),
                          size_bytes=existing.stat().st_size,
                          integrity=detail)
            logger.info("%s: SKIP (already valid) — %s", tile, detail)
            return record
        logger.warning("%s: existing file failed validation (%s) — re-downloading",
                       tile, detail)

    last_error = ""
    for attempt in range(1, MAX_RETRIES + 1):
        tmp: Path | None = None
        try:
            product_id = get_geotiff_product(session, dataset_id, entity, logger)
            record["product_id"] = product_id
            signed = get_signed_url(session, product_id, entity, logger)
            record["source_url"] = signed.split("?")[0]

            logger.info("%s: downloading (attempt %d/%d)", tile, attempt, MAX_RETRIES)
            with session.get(signed, timeout=REQUEST_TIMEOUT, stream=True) as resp:
                logger.info("%s: HTTP status %s", tile, resp.status_code)
                if resp.status_code in (401, 403):
                    raise PermissionError(
                        f"HTTP {resp.status_code} from signed URL — session/URL "
                        "rejected (signed URLs expire quickly; will retry)"
                    )
                resp.raise_for_status()

                expected = resp.headers.get("Content-Length")
                expected_i = int(expected) if expected and expected.isdigit() else None

                # authoritative filename from Content-Disposition
                disp = resp.headers.get("Content-Disposition", "")
                fm = re.search(r'filename="?([^";]+)"?', disp)
                fname = unquote(fm.group(1)) if fm else predicted_filename(tile)
                dest = dest_dir / fname
                if dest.name != predicted_filename(tile):
                    logger.info("%s: server filename %s differs from predicted %s",
                                tile, dest.name, predicted_filename(tile))
                tmp = dest.with_suffix(dest.suffix + ".part")

                dest_dir.mkdir(parents=True, exist_ok=True)
                written = 0
                sha = hashlib.sha256()
                with tmp.open("wb") as out:
                    for chunk in resp.iter_content(chunk_size=1 << 20):
                        if chunk:
                            out.write(chunk)
                            sha.update(chunk)
                            written += len(chunk)

            if expected_i is not None and written != expected_i:
                raise IOError(
                    f"size mismatch: got {written} bytes, Content-Length says {expected_i}"
                )

            ok, detail = validate_download(tmp)
            if not ok:
                raise IOError(f"integrity check failed: {detail}")

            tmp.replace(dest)      # atomic: only valid files land at final path
            record.update(
                status="downloaded",
                local_path=str(dest),
                size_bytes=dest.stat().st_size,
                sha256=sha.hexdigest(),
                integrity=detail,
                detail="downloaded and verified",
                downloaded_at_utc=datetime.now(timezone.utc).isoformat(),
            )
            logger.info("%s: OK — %s sha256=%s", tile, detail,
                        record["sha256"][:16] + "...")
            return record

        except PermissionError as exc:
            last_error = str(exc)
            logger.error("%s: %s", tile, exc)
            if tmp is not None and tmp.exists():
                tmp.unlink()
            # signed URLs expire — do not retry blindly on auth, fall through
            time.sleep(BACKOFF_BASE ** attempt)
        except Exception as exc:   # noqa: BLE001 — report every real failure
            last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("%s: attempt %d failed — %s", tile, attempt, last_error)
            if tmp is not None and tmp.exists():
                tmp.unlink()       # never keep unverified partials
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_BASE ** attempt)

    record["detail"] = f"failed after {MAX_RETRIES} attempts: {last_error}"
    logger.error("%s: FAILED — %s", tile, record["detail"])
    return record


# --------------------------------------------------------------------------
# Metadata output
# --------------------------------------------------------------------------
def write_metadata(bbox, tiles: list[str], records: list[dict],
                   dataset_id: str, cmr_info: dict,
                   logger: logging.Logger) -> None:
    META_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "dataset": PRODUCT_NAME,
        "product_identifier": PRODUCT_ID,
        "short_name": SHORT_NAME,
        "version": VERSION,
        "doi": DOI,
        "acquisition_period": ACQUISITION_PERIOD,
        "resolution": "approx. 30 metres (1 arc-second)",
        "elevation_unit": "metres",
        "horizontal_datum": "WGS84",
        "vertical_datum": "EGM96",
        "download_service": "USGS EarthExplorer (earthexplorer.usgs.gov)",
        "earthexplorer_dataset_id": dataset_id,
        "catalogue_cross_check": cmr_info,
        "boundary_file": str(BOUNDARY_GEOJSON),
        "bounding_box": {"min_lon": bbox[0], "min_lat": bbox[1],
                         "max_lon": bbox[2], "max_lat": bbox[3]},
        "required_tiles": tiles,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "processing_note": "Download only — no extraction/merge/clip/reproject.",
        "records": records,
    }
    out = META_DIR / "srtm_tiles_metadata.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    logger.info("Wrote metadata: %s", out)

    csv_path = META_DIR / "srtm_tiles_metadata.csv"
    cols = ["tile", "status", "size_bytes", "sha256", "integrity",
            "entity_id", "product_id", "source_url", "local_path",
            "downloaded_at_utc", "detail"]
    lines = [",".join(cols)]
    for r in records:
        row = []
        for c in cols:
            v = "" if r.get(c) is None else str(r.get(c))
            row.append('"' + v.replace('"', '""') + '"')
        lines.append(",".join(row))
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info("Wrote metadata CSV: %s", csv_path)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Download official SRTMGL1.003 tiles covering Mumbai "
                    "(download only, via USGS EarthExplorer)."
    )
    p.add_argument("--bbox", action="store_true",
                   help="print boundary bbox and required tiles, then exit")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging()
    logger.info("=" * 70)
    logger.info("SCRIPT START — SRTMGL1.003 downloader (download only)")

    print("\nMumbai SRTM 1 Arc-Second Global Downloader")
    print("------------------------------------------")
    print(f"Dataset : {PRODUCT_NAME}")
    print(f"Product : {PRODUCT_ID}")
    print(f"Acquisition period: {ACQUISITION_PERIOD} (single historical dataset)")
    print(f"DOI     : {DOI}")
    print("Source  : USGS EarthExplorer (official)")

    # 1. Boundary -> bbox -> tiles
    try:
        bbox = read_boundary_bbox(BOUNDARY_GEOJSON)
    except Exception as exc:
        logger.exception("Failed to read boundary: %s", exc)
        print(f"\nERROR: {exc}")
        return 1
    tiles = tiles_for_bbox(bbox)
    logger.info("Boundary bbox: lon %.4f..%.4f, lat %.4f..%.4f",
                bbox[0], bbox[2], bbox[1], bbox[3])
    logger.info("Required SRTM tiles (%d): %s", len(tiles), ", ".join(tiles))
    print(f"\nBoundary bbox: lon {bbox[0]}..{bbox[2]}, lat {bbox[1]}..{bbox[3]}")
    print(f"Required tiles ({len(tiles)}): {', '.join(tiles)}")

    if args.bbox:
        return 0

    # 2. Credentials
    user, pw = get_ers_credentials()
    if not user or not pw:
        msg = (
            "USGS EROS (EarthExplorer) credentials not found. Set "
            "USGS_ERS_USERNAME and USGS_ERS_PASSWORD (environment variables or "
            "project .env). Register at https://ers.cr.usgs.gov"
        )
        logger.error(msg)
        print(f"\nERROR: {msg}")
        print("\nNo tiles were downloaded. Nothing was fabricated.")
        return 1
    logger.info("ERS credentials loaded for user '%s' (password not logged)", user)

    # 3. Login + EarthExplorer session
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT,
                            "Referer": EE_BASE + "/"})
    try:
        ers_login(session, user, pw, logger)
        ee_open(session, logger)
    except Exception as exc:
        logger.exception("Authentication failed: %s", exc)
        print(f"\nERROR: {exc}")
        print("\nNo tiles were downloaded. Nothing was fabricated.")
        return 1

    # 4. Discover dataset, set AOI, search
    try:
        dataset_id = discover_dataset_id(session, logger)
        save_spatial(session, bbox, logger)
        select_dataset(session, dataset_id, logger)
        entities = search_entities(session, dataset_id, logger)
    except Exception as exc:
        logger.exception("EarthExplorer search failed: %s", exc)
        print(f"\nERROR: EarthExplorer search failed: {exc}")
        return 1

    ent_by_tile: dict[str, str] = {}
    for e in entities:
        t = entity_to_tile(e)
        if t:
            ent_by_tile[t] = e
        else:
            logger.info("Ignoring non-tile entity: %s", e)

    # 5. NASA CMR cross-check (anonymous, official, non-fatal)
    cmr_info = cross_check_cmr(bbox, tiles, logger)

    # 6. Download required tiles
    TILES_DIR.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    for tile in tiles:
        entity = ent_by_tile.get(tile)
        if entity is None:
            records.append({
                "tile": tile, "status": "failed",
                "detail": "tile not present in EarthExplorer search results "
                          "for this AOI",
                "entity_id": None, "product_id": None, "source_url": "",
                "local_path": "", "size_bytes": None, "sha256": None,
                "downloaded_at_utc": None, "integrity": "",
            })
            logger.error("%s: not found in EarthExplorer search results", tile)
            continue
        rec = download_tile(session, tile, dataset_id, entity, TILES_DIR, logger)
        records.append(rec)
        time.sleep(2)   # be polite to the service between tiles

    # 7. Metadata
    try:
        write_metadata(bbox, tiles, records, dataset_id, cmr_info, logger)
    except Exception as exc:
        logger.exception("Metadata write failed: %s", exc)

    # 8. Report
    ok_recs = [r for r in records if r["status"] in ("downloaded", "skipped_existing")]
    fail_recs = [r for r in records if r["status"] == "failed"]

    print(f"\nRequired tiles: {len(tiles)}")
    print(f"Tile names: {', '.join(tiles)}")
    print(f"Successfully downloaded/verified: {len(ok_recs)}")
    for r in ok_recs:
        size = r.get("size_bytes")
        size_s = f"{size:,} bytes" if isinstance(size, int) else "unknown"
        print(f"  {r['tile']}: {size_s}  [{r['status']}]  {r.get('integrity', '')}")
        print(f"    file: {r.get('local_path')}")
    print(f"Failed: {len(fail_recs)}")
    for r in fail_recs:
        print(f"  {r['tile']}: {r.get('detail', 'unknown error')}")

    print(f"\nDownload location: {TILES_DIR}")
    print(f"Metadata: {META_DIR}")
    print(f"Log: {LOG_FILE}")
    print("\nNo extraction/merging/processing was performed.")

    if fail_recs:
        logger.info("SCRIPT END: %d OK, %d FAILED", len(ok_recs), len(fail_recs))
        return 2
    logger.info("SCRIPT END: all %d tiles OK", len(ok_recs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
