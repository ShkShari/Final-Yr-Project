#!/usr/bin/env python3
"""
Mumbai ESA WorldCover 2021 (v200) Map-layer downloader — DOWNLOAD ONLY.

Official source (verified live at development time):
  Dataset   : ESA WorldCover 2021 — Land cover classification at 10 m
  Version   : v200 (2021 map layer, product release 2.0)
  Provider  : European Space Agency (ESA) / UniversitĂ© catholique de Louvain
  Portal    : https://esa-worldcover.org/en/data-access
  AWS Open  : https://registry.opendata.aws/esa-worldcover/
  S3 bucket : https://esa-worldcover.s3.eu-central-1.amazonaws.com/
  Key layout: v200/2021/map/ESA_WorldCover_10m_2021_v200_<TILE>_Map.tif
  Format    : Cloud Optimized GeoTIFF (COG), EPSG:4326, ~10 m, single Map layer
  Tile grid : 3 x 3 degrees, named by the LOWER-LEFT corner
              (per WorldCover PUM V2.0). e.g. N18E072 = lon 72-75, lat 18-21.

How tiles are chosen
--------------------
1. The bounding box of mumbai_boundary.geojson is computed (file is read only,
   never modified).
2. The intersecting 3 x 3 degree tiles are derived from that bbox using the
   official lower-left-corner naming rule.
3. Cross-check: the official ESA WorldCover tile grid published in the same
   bucket (esa_worldcover_grid.geojson) is fetched and the intersecting tiles
   are recomputed independently; the two sets must agree. A failure of this
   cross-check is reported honestly (non-fatal network-wise, fatal if it
   disagrees).
4. ONLY those tiles are downloaded. The rest of the dataset is untouched.

Authentication
--------------
None required — the bucket is public (AWS Open Data). No credentials are read.

Safety rules enforced by this script
------------------------------------
- Never overwrites an existing final file. A tile that already exists and
  passes verification is SKIPPED. A tile that exists but FAILS verification is
  reported as failed and left untouched (never overwritten/deleted).
- Only *.part temporary files are written, then atomically renamed into place.
- Nothing outside data/raw/landcover/WorldCover2021/ and
  logs/worldcover_2021_download.log is created or modified.
- No processing of any kind: no clip, no crop, no merge, no reproject, no
  resample, no format conversion, no statistics, no maps, no previews.

Verification (structural only — no raster pixels are read)
----------------------------------------------------------
- HTTP Content-Length from S3 must equal the bytes written.
- TIFF magic must be a valid classic/BIGTIFF header.
- The first IFD offset and entry count must lie inside the file (truncation
  detection).

Usage:
    python scripts/download_mumbai_worldcover.py [--bbox]
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BOUNDARY_GEOJSON = PROJECT_ROOT / "mumbai_boundary.geojson"

OUT_ROOT = PROJECT_ROOT / "data" / "raw" / "landcover" / "WorldCover2021"
TILES_DIR = OUT_ROOT / "original_tiles"
META_DIR = OUT_ROOT / "metadata"
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "worldcover_2021_download.log"

S3_BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com"
GRID_OBJECT = "esa_worldcover_grid.geojson"
KEY_TEMPLATE = "v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"

DATASET_NAME = "ESA WorldCover 2021"
VERSION = "v200"
YEAR = 2021
LAYER = "Map (land-cover classification)"
RESOLUTION = "approx. 10 metres"
CRS = "EPSG:4326"
SOURCE_PORTAL = "https://esa-worldcover.org/en/data-access"
SOURCE_BUCKET = S3_BASE + "/"
TILE_DEG = 3          # 3 x 3 degree tiles
FILE_TEMPLATE = "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
    "MumbaiWorldCoverDownloader/1.0 (research use)"
)

REQUEST_TIMEOUT = (15, 600)      # (connect, read) seconds
MAX_RETRIES = 3
BACKOFF_BASE = 2.0
MIN_TIF_BYTES = 1_000_000        # real 3x3 deg WorldCover tiles are ~120 MB


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
def setup_logging() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("worldcover")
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
# Boundary -> bounding box -> WorldCover tiles
# --------------------------------------------------------------------------
def read_boundary_bbox(path: Path) -> tuple[float, float, float, float]:
    """Return (min_lon, min_lat, max_lon, max_lat). Read-only."""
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
    """3 x 3 degree WorldCover tiles (lower-left naming) intersecting bbox.

    A tile spans [n, n+3). Tiles touched run from floor(min) up to and
    including floor(max); an integer max only grazes the outer tile, which is
    excluded (bbox edges on a tile boundary do not add a tile that is only
    touched at zero width).
    """
    min_lon, min_lat, max_lon, max_lat = bbox
    lon_start = math.floor(min_lon / TILE_DEG) * TILE_DEG
    lon_end = math.floor(max_lon / TILE_DEG) * TILE_DEG
    if math.isclose(max_lon, float(lon_end)):
        lon_end -= TILE_DEG
    lat_start = math.floor(min_lat / TILE_DEG) * TILE_DEG
    lat_end = math.floor(max_lat / TILE_DEG) * TILE_DEG
    if math.isclose(max_lat, float(lat_end)):
        lat_end -= TILE_DEG

    names: list[str] = []
    for lat in range(lat_start, lat_end + TILE_DEG, TILE_DEG):
        for lon in range(lon_start, lon_end + TILE_DEG, TILE_DEG):
            if not (lat_start <= lat <= lat_end and lon_start <= lon <= lon_end):
                continue
            ns = "N" if lat >= 0 else "S"
            ew = "E" if lon >= 0 else "W"
            names.append(f"{ns}{abs(lat):02d}{ew}{abs(lon):03d}")
    return names


def tile_bbox(tile: str) -> tuple[float, float, float, float]:
    """(min_lon, min_lat, max_lon, max_lat) of a lower-left-named tile."""
    m = None
    import re
    m = re.fullmatch(r"([NS])(\d{2})([EW])(\d{3})", tile)
    if not m:
        raise ValueError(f"Bad tile name: {tile}")
    lat = int(m.group(2)) * (1 if m.group(1) == "N" else -1)
    lon = int(m.group(4)) * (1 if m.group(3) == "E" else -1)
    return (lon, lat, lon + TILE_DEG, lat + TILE_DEG)


# --------------------------------------------------------------------------
# Official ESA tile-grid cross-check (same S3 bucket, non-fatal on network)
# --------------------------------------------------------------------------
def cross_check_official_grid(bbox: tuple[float, float, float, float],
                              computed: list[str],
                              logger: logging.Logger) -> dict:
    """Recompute intersecting tiles from ESA's published tile grid."""
    result: dict = {"grid_url": f"{S3_BASE}/{GRID_OBJECT}",
                    "tiles_from_grid": None, "match": None}
    try:
        r = requests.get(f"{S3_BASE}/{GRID_OBJECT}",
                         headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        grid = r.json()
        feats = grid.get("features", [])
        hit: list[str] = []
        for f in feats:
            tile = (f.get("properties") or {}).get("ll_tile")
            if not tile:
                continue
            try:
                tminx, tminy, tmaxx, tmaxy = tile_bbox(tile)
            except ValueError:
                continue
            # strict 2-D overlap (edges touching do not count)
            if (tminx < bbox[2] and tmaxx > bbox[0]
                    and tminy < bbox[3] and tmaxy > bbox[1]):
                hit.append(tile)
        hit.sort()
        match = hit == sorted(computed)
        result.update(tiles_from_grid=hit, match=match)
        logger.info("Official ESA grid cross-check: grid tiles=%s computed=%s "
                    "match=%s", hit, sorted(computed), match)
        if not match:
            logger.error("GRID MISMATCH: official grid says %s, local rule says %s",
                         hit, sorted(computed))
    except Exception as exc:  # network failure must not block the download
        logger.warning("Official grid cross-check skipped (non-fatal): %s", exc)
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


# --------------------------------------------------------------------------
# HEAD metadata for a tile
# --------------------------------------------------------------------------
def head_tile(session: requests.Session, tile: str,
              logger: logging.Logger) -> dict:
    key = KEY_TEMPLATE.format(tile=tile)
    url = f"{S3_BASE}/{quote(key)}"
    last = ""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = session.head(url, timeout=REQUEST_TIMEOUT, allow_redirects=True)
            if r.status_code == 200:
                size = r.headers.get("Content-Length")
                return {"url": url, "key": key,
                        "size_bytes": int(size) if size and size.isdigit() else None,
                        "etag": (r.headers.get("ETag") or "").strip('"'),
                        "last_modified": r.headers.get("Last-Modified")}
            last = f"HTTP {r.status_code}"
        except requests.RequestException as exc:
            last = f"{type(exc).__name__}: {exc}"
        logger.warning("%s: HEAD attempt %d/%d failed — %s",
                       tile, attempt, MAX_RETRIES, last)
        if attempt < MAX_RETRIES:
            time.sleep(BACKOFF_BASE ** attempt)
    raise RuntimeError(f"HEAD failed for {tile}: {last}")


# --------------------------------------------------------------------------
# Structural verification (no pixel access, nothing written)
# --------------------------------------------------------------------------
def validate_geotiff(path: Path, expected_size: int | None) -> tuple[bool, str]:
    if not path.is_file():
        return False, "file missing"
    size = path.stat().st_size
    if size < MIN_TIF_BYTES:
        return False, f"file too small ({size} bytes)"
    if expected_size is not None and size != expected_size:
        return False, (f"size mismatch: file {size} bytes vs "
                       f"expected {expected_size} bytes (incomplete download)")

    with path.open("rb") as fh:
        head = fh.read(8)
        if len(head) < 8:
            return False, "truncated header"
        if head[:4] == b"II*\x00":
            endian, bigtiff = "<", False
        elif head[:4] == b"MM\x00*":
            endian, bigtiff = ">", False
        elif head[:4] == b"II+\x00":
            endian, bigtiff = "<", True
        elif head[:4] == b"MM\x00+":
            endian, bigtiff = ">", True
        else:
            return False, f"not a TIFF (magic bytes: {head[:4]!r})"

        if bigtiff:
            # 8-byte offset, then 8-byte entry count (offset 8..16 valid)
            raw = fh.read(8)
            if len(raw) < 8:
                return False, "truncated BIGTIFF header"
            ifd_off = struct.unpack(endian + "Q", raw)[0]
            if not (0 < ifd_off < size):
                return False, f"IFD offset {ifd_off} outside file ({size} bytes)"
            fh.seek(ifd_off)
            cnt_raw = fh.read(8)
            if len(cnt_raw) < 8:
                return False, "truncated BIGTIFF IFD"
            n = struct.unpack(endian + "Q", cnt_raw)[0]
        else:
            ifd_off = struct.unpack(endian + "I", head[4:8])[0]
            if not (0 < ifd_off < size):
                return False, f"IFD offset {ifd_off} outside file ({size} bytes)"
            fh.seek(ifd_off)
            cnt_raw = fh.read(2)
            if len(cnt_raw) < 2:
                return False, "truncated IFD"
            n = struct.unpack(endian + "H", cnt_raw)[0]

        if not (0 < n < 10000):
            return False, f"implausible IFD entry count: {n}"

    kind = "BIGTIFF" if bigtiff else "GeoTIFF"
    return True, (f"{kind} OK ({size} bytes, {n} IFD entries, "
                  f"header+directory inside file)")


# --------------------------------------------------------------------------
# Download one tile (never overwrites an existing final file)
# --------------------------------------------------------------------------
def download_tile(session: requests.Session, tile: str, dest_dir: Path,
                  logger: logging.Logger) -> dict:
    fname = FILE_TEMPLATE.format(tile=tile)
    dest = dest_dir / fname
    record: dict = {
        "tile": tile,
        "tile_filename": fname,
        "tile_bbox": None,
        "source_url": None,
        "local_path": str(dest),
        "status": "failed",
        "detail": "",
        "size_bytes": None,
        "expected_size_bytes": None,
        "etag": None,
        "last_modified": None,
        "downloaded_at_utc": None,
        "verification": "",
    }

    # HEAD first: gives the authoritative size for verification
    try:
        meta = head_tile(session, tile, logger)
    except Exception as exc:
        record["detail"] = f"could not reach official S3 object: {exc}"
        logger.error("%s: %s", tile, record["detail"])
        return record
    record["source_url"] = meta["url"]
    record["expected_size_bytes"] = meta["size_bytes"]
    record["etag"] = meta["etag"]
    record["last_modified"] = meta["last_modified"]

    # Skip if already present and valid — and NEVER overwrite it otherwise
    if dest.is_file():
        ok, detail = validate_geotiff(dest, meta["size_bytes"])
        if ok:
            record.update(status="skipped_existing",
                          detail=f"already present and verified: {detail}",
                          size_bytes=dest.stat().st_size,
                          verification=detail)
            logger.info("%s: SKIP (already present and verified) — %s", tile, detail)
            return record
        record.update(
            status="failed",
            detail=(f"file already exists but FAILS verification ({detail}); "
                    "left untouched and NOT overwritten per project safety rules"),
            size_bytes=dest.stat().st_size,
            verification=detail,
        )
        logger.error("%s: %s", tile, record["detail"])
        return record

    tmp = dest.with_suffix(dest.suffix + ".part")
    last_error = ""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info("%s: downloading (attempt %d/%d) from %s",
                        tile, attempt, MAX_RETRIES, meta["url"])
            with session.get(meta["url"], timeout=REQUEST_TIMEOUT,
                             stream=True) as resp:
                logger.info("%s: HTTP status %s", tile, resp.status_code)
                resp.raise_for_status()
                written = 0
                dest_dir.mkdir(parents=True, exist_ok=True)
                with tmp.open("wb") as out:
                    for chunk in resp.iter_content(chunk_size=1 << 20):
                        if chunk:
                            out.write(chunk)
                            written += len(chunk)
            logger.info("%s: wrote %d bytes", tile, written)

            ok, detail = validate_geotiff(tmp, meta["size_bytes"])
            if not ok:
                raise IOError(f"integrity check failed: {detail}")

            tmp.replace(dest)      # atomic: only verified files land at final path
            record.update(status="downloaded",
                          size_bytes=dest.stat().st_size,
                          integrity=detail,
                          verification=detail,
                          detail="downloaded and verified",
                          downloaded_at_utc=datetime.now(timezone.utc).isoformat())
            logger.info("%s: OK — %s", tile, detail)
            return record

        except Exception as exc:   # noqa: BLE001 — report every real failure
            last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("%s: attempt %d failed — %s", tile, attempt, last_error)
            if tmp.exists():
                try:
                    tmp.unlink()   # remove only our own partial, never final files
                except OSError:
                    pass
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_BASE ** attempt)

    record["detail"] = f"failed after {MAX_RETRIES} attempts: {last_error}"
    logger.error("%s: FAILED — %s", tile, record["detail"])
    return record


# --------------------------------------------------------------------------
# Metadata output
# --------------------------------------------------------------------------
def write_metadata(bbox, tiles: list[str], records: list[dict],
                   grid_info: dict, logger: logging.Logger) -> None:
    META_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "dataset": DATASET_NAME,
        "version": VERSION,
        "year": YEAR,
        "layer": LAYER,
        "resolution": RESOLUTION,
        "crs": CRS,
        "format": "Cloud Optimized GeoTIFF (COG)",
        "source": {
            "portal": SOURCE_PORTAL,
            "s3_bucket": SOURCE_BUCKET,
            "aws_open_data": "https://registry.opendata.aws/esa-worldcover/",
            "key_template": KEY_TEMPLATE,
            "tile_grid": "3 x 3 degrees, named by lower-left corner "
                         "(WorldCover PUM V2.0)",
        },
        "boundary_file": str(BOUNDARY_GEOJSON),
        "bounding_box": {"min_lon": bbox[0], "min_lat": bbox[1],
                         "max_lon": bbox[2], "max_lat": bbox[3]},
        "required_tiles": tiles,
        "tile_count": len(tiles),
        "official_grid_cross_check": grid_info,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "processing_note": "Download only — no clip/crop/merge/reproject/"
                           "resample/convert/statistics/maps/previews.",
        "records": records,
    }
    out = META_DIR / "worldcover_2021_tiles_metadata.json"
    if out.exists():
        # never silently clobber metadata from a previous run
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = META_DIR / f"worldcover_2021_tiles_metadata.{stamp}.json"
        out.replace(backup)
        logger.info("Existing metadata moved aside: %s", backup.name)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    logger.info("Wrote metadata: %s", out)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Download the ESA WorldCover 2021 v200 Map tiles covering "
                    "Mumbai (download only, official AWS S3 source)."
    )
    p.add_argument("--bbox", action="store_true",
                   help="print boundary bbox and required tiles, then exit")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging()
    logger.info("=" * 70)
    logger.info("SCRIPT START — ESA WorldCover 2021 v200 downloader (download only)")

    print("\nMumbai ESA WorldCover 2021 Downloader")
    print("--------------------------------------")
    print(f"Dataset : {DATASET_NAME}  ({VERSION})")
    print(f"Layer   : {LAYER}")
    print(f"Res/CRS : {RESOLUTION}, {CRS}, COG")
    print(f"Source  : {SOURCE_BUCKET} (official ESA WorldCover AWS Open Data)")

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
    logger.info("Required WorldCover tiles (%d): %s",
                len(tiles), ", ".join(tiles))
    for t in tiles:
        tb = tile_bbox(t)
        logger.info("  %s covers lon %.1f..%.1f, lat %.1f..%.1f",
                    t, tb[0], tb[2], tb[1], tb[3])
    print(f"\nBoundary bbox: lon {bbox[0]}..{bbox[2]}, lat {bbox[1]}..{bbox[3]}")
    print(f"Required tiles ({len(tiles)}): {', '.join(tiles)}")
    for t in tiles:
        tb = tile_bbox(t)
        print(f"  {t}: lon {tb[0]}..{tb[2]}, lat {tb[1]}..{tb[3]}")

    if args.bbox:
        return 0

    # 2. Cross-check against the official ESA tile grid
    grid_info = cross_check_official_grid(bbox, tiles, logger)
    if grid_info.get("match") is False:
        msg = ("Official ESA tile grid disagrees with the computed tile list "
               f"(grid={grid_info.get('tiles_from_grid')}, "
               f"computed={tiles}) — aborting to avoid downloading wrong tiles")
        logger.error(msg)
        print(f"\nERROR: {msg}")
        return 1

    # 3. Download
    TILES_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    records: list[dict] = []
    for tile in tiles:
        rec = download_tile(session, tile, TILES_DIR, logger)
        rec["tile_bbox"] = dict(zip(("min_lon", "min_lat", "max_lon", "max_lat"),
                                    tile_bbox(tile)))
        records.append(rec)
        time.sleep(1)   # be polite to the service between tiles

    # 4. Metadata
    try:
        write_metadata(bbox, tiles, records, grid_info, logger)
    except Exception as exc:
        logger.exception("Metadata write failed: %s", exc)

    # 5. Report
    ok_recs = [r for r in records if r["status"] in ("downloaded", "skipped_existing")]
    fail_recs = [r for r in records if r["status"] == "failed"]

    print(f"\nRequired tiles: {len(tiles)}")
    print(f"Tile filenames: {', '.join(r['tile_filename'] for r in records)}")
    print(f"Successfully downloaded/verified: {len(ok_recs)}")
    for r in ok_recs:
        size = r.get("size_bytes")
        size_s = f"{size:,} bytes" if isinstance(size, int) else "unknown"
        print(f"  {r['tile']}: {size_s}  [{r['status']}]  {r.get('verification', '')}")
        print(f"    file: {r.get('local_path')}")
        print(f"    url : {r.get('source_url')}")
    print(f"Failed: {len(fail_recs)}")
    for r in fail_recs:
        print(f"  {r['tile']}: {r.get('detail', 'unknown error')}")

    print(f"\nSave location: {TILES_DIR}")
    print(f"Metadata    : {META_DIR / 'worldcover_2021_tiles_metadata.json'}")
    print(f"Log         : {LOG_FILE}")
    print("\nNo processing was performed (no clip/crop/merge/reproject/"
          "resample/convert/statistics/maps).")

    if fail_recs:
        logger.info("SCRIPT END: %d OK, %d FAILED", len(ok_recs), len(fail_recs))
        return 2
    logger.info("SCRIPT END: all %d tiles OK", len(ok_recs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
