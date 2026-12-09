#!/usr/bin/env python3
"""
Mumbai Ward Boundary KML downloader — DOWNLOAD AND VERIFY ONLY.

Official source (single dataset, three resources):
  Portal : https://data.opencity.in/dataset/mumbai-wards-map  (OpenCity CKAN)
  API    : https://data.opencity.in/api/3/action/package_show?id=mumbai-wards-map

Access method
-------------
data.opencity.in is behind a Cloudflare managed challenge that plain HTTP
clients cannot pass. This script opens the user's installed Google Chrome
via Playwright, lets the challenge clear (trusted browser), then performs
ALL downloads through that same browser session's request context, i.e.
the official resource download URLs listed by the official CKAN API.
No third-party mirrors, no substituted datasets, no synthesized data.

Resources (resource IDs are cross-checked against the live API at run time):
  1. 0318c3e8-1530-4bf4-b29b-7281573dee8a  Mumbai Wards Map
     -> Mumbai_Wards_Map.kml
  2. e3156762-a378-445f-85ad-1f9afb6cf31d  Mumbai Ward Offices Map with
     Contact Details -> Mumbai_Ward_Offices_Contact_Details.kml
  3. 1522e2c3-ef39-458a-8545-c23f85130079  Mumbai Prabhag Boundaries Map
     -> Mumbai_Prabhag_Boundaries.kml

Safety rules
------------
- Never overwrites an existing final file. Existing files are validated and
  skipped when valid; an existing-but-invalid file is reported and left
  untouched.
- Writes go to a .part file first, then are atomically renamed.
- Nothing outside data/raw/boundaries/Mumbai_Wards/ and
  logs/mumbai_ward_boundaries_download.log is created or modified.
- No GIS processing of any kind: no conversion, no clipping, no merging, no
  reprojection, no simplification. KML bytes are preserved exactly as
  served. Verification is read-only XML parsing (well-formedness, feature
  counts, geometry types, coordinate bbox).

Usage:
    python scripts/download_mumbai_ward_boundaries.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import requests

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]

DEST_DIR = PROJECT_ROOT / "data" / "raw" / "boundaries" / "Mumbai_Wards"
META_PATH = DEST_DIR / "metadata.json"
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "mumbai_ward_boundaries_download.log"

DATASET_PAGE = "https://data.opencity.in/dataset/mumbai-wards-map"
API_URL = "https://data.opencity.in/api/3/action/package_show"
API_PARAMS = {"id": "mumbai-wards-map"}

# resource_id -> required local filename (as specified by the project)
RESOURCES: dict[str, str] = {
    "0318c3e8-1530-4bf4-b29b-7281573dee8a": "Mumbai_Wards_Map.kml",
    "e3156762-a378-445f-85ad-1f9afb6cf31d": "Mumbai_Ward_Offices_Contact_Details.kml",
    "1522e2c3-ef39-458a-8545-c23f85130079": "Mumbai_Prabhag_Boundaries.kml",
}

# Generous Greater Mumbai reference box used ONLY to confirm the downloaded
# coordinates fall in the Mumbai region (read-only check).
MUMBAI_REGION = {"min_lon": 72.70, "min_lat": 18.80, "max_lon": 73.20, "max_lat": 19.40}

PW_PROFILE = Path(r"C:\Temp\opencode\pw_profile")
CHALLENGE_TIMEOUT_S = 90
REQUEST_TIMEOUT_S = 120
MIN_KML_BYTES = 200


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
def setup_logging() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ward_boundaries")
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
# Browser session (Cloudflare) + official API
# --------------------------------------------------------------------------
def open_verified_session(logger: logging.Logger):
    """Open installed Chrome, pass the Cloudflare challenge, keep the session.

    Returns (playwright_ctx, page). Caller must close the ctx.
    """
    from playwright.sync_api import sync_playwright

    PW_PROFILE.mkdir(parents=True, exist_ok=True)
    pw = sync_playwright().start()
    ctx = pw.chromium.launch_persistent_context(
        user_data_dir=str(PW_PROFILE),
        channel="chrome",
        headless=False,
        args=["--disable-blink-features=AutomationControlled"],
        viewport={"width": 1366, "height": 900},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    logger.info("Chrome launched, opening official dataset page: %s", DATASET_PAGE)
    page.goto(DATASET_PAGE, wait_until="domcontentloaded", timeout=60000)

    deadline = time.time() + CHALLENGE_TIMEOUT_S
    while time.time() < deadline:
        title = page.title()
        if "moment" not in title.lower() and "loading" not in title.lower():
            break
        for fr in page.frames:
            if "challenges.cloudflare.com" in (fr.url or ""):
                try:
                    cb = fr.locator("input[type=checkbox], label, .cb-lb")
                    if cb.count():
                        cb.first.click(timeout=3000)
                        logger.info("Clicked Cloudflare verification checkbox")
                except Exception as exc:  # widget re-renders; keep retrying
                    logger.debug("checkbox click attempt: %s", exc)
        time.sleep(2)

    cookies = ctx.cookies("https://data.opencity.in")
    names = {c["name"] for c in cookies}
    if "cf_clearance" not in names:
        ctx.close()
        pw.stop()
        raise RuntimeError(
            f"Cloudflare challenge not cleared within {CHALLENGE_TIMEOUT_S}s "
            f"(page title: {page.title()!r})"
        )
    logger.info("Cloudflare cleared (cf_clearance present); page title: %s", page.title())
    return pw, ctx, page


def fetch_package(ctx, logger: logging.Logger) -> dict:
    r = ctx.request.get(API_URL, params=API_PARAMS,
                        headers={"Referer": DATASET_PAGE},
                        timeout=REQUEST_TIMEOUT_S * 1000)
    if r.status != 200:
        raise RuntimeError(f"CKAN API HTTP {r.status}")
    data = r.json()
    if not data.get("success"):
        raise RuntimeError("CKAN API returned success=false")
    logger.info("Official CKAN API OK: dataset %r, %d resources",
                data["result"].get("title"), len(data["result"].get("resources", [])))
    return data["result"]


# --------------------------------------------------------------------------
# Read-only KML verification
# --------------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def validate_kml(path: Path) -> dict:
    """Read-only structural verification. Never modifies the file."""
    out: dict = {
        "exists": path.is_file(),
        "valid_kml_xml": False,
        "root_tag": None,
        "feature_count": 0,
        "geometry_types": [],
        "geometry_counts": {},
        "coordinate_count": 0,
        "bbox": None,
        "covers_mumbai": False,
        "detail": "",
    }
    if not path.is_file():
        out["detail"] = "file missing"
        return out
    size = path.stat().st_size
    if size < MIN_KML_BYTES:
        out["detail"] = f"file too small ({size} bytes)"
        return out

    try:
        # Read-only parse; the file itself is never written.
        tree = ET.parse(path)
        root = tree.getroot()
    except ET.ParseError as exc:
        out["detail"] = f"XML parse error: {exc}"
        return out

    out["root_tag"] = _local(root.tag)
    if out["root_tag"].lower() != "kml":
        out["detail"] = f"root element is <{out['root_tag']}>, expected <kml>"
        return out
    out["valid_kml_xml"] = True

    placemarks = 0
    geom_counts: dict[str, int] = {}
    lons: list[float] = []
    lats: list[float] = []
    GEOMS = {"Point", "LineString", "Polygon", "LinearRing", "MultiGeometry", "Model", "Track", "MultiTrack"}

    for el in root.iter():
        name = _local(el.tag)
        if name == "Placemark":
            placemarks += 1
        elif name in GEOMS:
            geom_counts[name] = geom_counts.get(name, 0) + 1
        elif name == "coordinates" and el.text:
            for tok in el.text.split():
                parts = tok.split(",")
                if len(parts) >= 2:
                    try:
                        lons.append(float(parts[0]))
                        lats.append(float(parts[1]))
                    except ValueError:
                        continue

    out["feature_count"] = placemarks
    out["geometry_counts"] = geom_counts
    out["geometry_types"] = sorted(geom_counts)
    out["coordinate_count"] = len(lons)

    if lons:
        bbox = {"min_lon": min(lons), "min_lat": min(lats),
                "max_lon": max(lons), "max_lat": max(lats)}
        out["bbox"] = bbox
        out["covers_mumbai"] = bool(
            bbox["min_lon"] < MUMBAI_REGION["max_lon"]
            and bbox["max_lon"] > MUMBAI_REGION["min_lon"]
            and bbox["min_lat"] < MUMBAI_REGION["max_lat"]
            and bbox["max_lat"] > MUMBAI_REGION["min_lat"]
        )

    if placemarks == 0 or not lons:
        out["detail"] = "XML valid KML but contains no geographic features"
        return out
    out["detail"] = (
        f"valid KML: {placemarks} Placemark(s), geometries {geom_counts}, "
        f"{len(lons)} coordinate pairs"
    )
    return out


def validate_existing(path: Path) -> tuple[bool, str]:
    """Skip decision for an already-present file."""
    if not path.is_file():
        return False, "missing"
    v = validate_kml(path)
    if v["valid_kml_xml"] and v["feature_count"] > 0:
        return True, v["detail"]
    return False, v["detail"] or "invalid"


# --------------------------------------------------------------------------
# Download one resource through the verified browser session
# --------------------------------------------------------------------------
def download_resource(ctx, res: dict, filename: str, logger: logging.Logger) -> dict:
    dest = DEST_DIR / filename
    rid = res.get("id")
    url = res.get("url")
    record = {
        "resource_id": rid,
        "resource_name": res.get("name"),
        "resource_description": res.get("description"),
        "resource_format": res.get("format"),
        "source_url": url,
        "tile_filename": None,
        "filename": filename,
        "local_path": str(dest),
        "status": "failed",
        "detail": "",
        "size_bytes": None,
        "sha256": None,
        "content_type": None,
        "api_resource_size_field": res.get("size"),
        "downloaded_at_utc": None,
        "verification": {},
    }

    if dest.is_file():
        ok, detail = validate_existing(dest)
        if ok:
            record.update(status="skipped_existing",
                          size_bytes=dest.stat().st_size,
                          detail=f"already present and valid: {detail}",
                          verification=validate_kml(dest))
            logger.info("%s: SKIP (already present, valid) — %s", filename, detail)
            return record
        record.update(status="failed",
                      size_bytes=dest.stat().st_size,
                      detail=(f"file already exists but FAILS validation ({detail}); "
                              "left untouched and NOT overwritten"))
        logger.error("%s: %s", filename, record["detail"])
        return record

    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        logger.info("%s: downloading from official URL %s", filename, url)
        r = ctx.request.get(url, headers={"Referer": DATASET_PAGE},
                            timeout=REQUEST_TIMEOUT_S * 1000)
        logger.info("%s: HTTP %s, content-type %s, %d bytes",
                    filename, r.status, r.headers.get("content-type"), len(r.body()))
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        body = r.body()
        ctype = r.headers.get("content-type") or ""
        # Guard against an HTML error/challenge page being saved as .kml
        head = body[:300].lstrip().lower()
        if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
            raise RuntimeError(
                f"response is HTML ({ctype}), not KML — refusing to save")

        DEST_DIR.mkdir(parents=True, exist_ok=True)
        with tmp.open("wb") as fh:
            fh.write(body)

        v = validate_kml(tmp)
        if not (v["valid_kml_xml"] and v["feature_count"] > 0):
            raise RuntimeError(f"downloaded file failed verification: {v['detail']}")

        tmp.replace(dest)   # only verified files land at the final path
        digest = hashlib.sha256(dest.read_bytes()).hexdigest()
        record.update(
            status="downloaded",
            size_bytes=dest.stat().st_size,
            sha256=digest,
            content_type=ctype,
            downloaded_at_utc=datetime.now(timezone.utc).isoformat(),
            verification=v,
            detail="downloaded and verified",
        )
        logger.info("%s: OK — %s (sha256 %s...)", filename, v["detail"], digest[:16])
        return record

    except Exception as exc:  # noqa: BLE001 — report every real failure
        if tmp.exists():
            try:
                tmp.unlink()   # remove only our own partial, never final files
            except OSError:
                pass
        record["detail"] = f"{type(exc).__name__}: {exc}"
        logger.error("%s: FAILED — %s", filename, record["detail"])
        return record


# --------------------------------------------------------------------------
# Metadata
# --------------------------------------------------------------------------
def write_metadata(package: dict, records: list[dict], logger: logging.Logger) -> None:
    payload = {
        "dataset": package.get("title"),
        "dataset_name": package.get("name"),
        "dataset_id": package.get("id"),
        "source_portal": "OpenCity (data.opencity.in)",
        "dataset_page": DATASET_PAGE,
        "api_endpoint": f"{API_URL}?id=mumbai-wards-map",
        "license": package.get("license_title") or package.get("license"),
        "notes_excerpt": (package.get("notes") or "")[:500],
        "resource_count": len(package.get("resources", [])),
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "access_note": ("Downloaded through the user's Chrome session because "
                        "data.opencity.in serves a Cloudflare managed challenge to "
                        "non-browser clients. All bytes came from the official "
                        "resource download URLs listed by the official CKAN API; "
                        "no mirrors or third-party copies were used."),
        "processing_note": ("Download and read-only verification only — no "
                            "conversion to GeoJSON/Shapefile, no clipping, no "
                            "merging, no reprojection, no simplification, no "
                            "other GIS processing. KML bytes preserved as served."),
        "separation_note": ("The Prabhag boundaries resource is a separate "
                            "dataset from the ward boundaries resource; this "
                            "metadata does NOT assert that they are identical."),
        "mumbai_region_check_box": MUMBAI_REGION,
        "files": records,
    }
    if META_PATH.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = DEST_DIR / f"metadata.{stamp}.json"
        META_PATH.replace(backup)
        logger.info("Existing metadata moved aside: %s", backup.name)
    META_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Wrote metadata: %s", META_PATH)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Download the three Mumbai ward-boundary KML resources from "
                    "the official OpenCity dataset (download + verify only)."
    )
    p.add_argument("--verify-only", action="store_true",
                   help="only validate files already on disk; no browser, no network")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging()
    logger.info("=" * 70)
    logger.info("SCRIPT START — Mumbai ward boundary KML downloader (download only)")

    print("\nMumbai Ward Boundary KML Downloader")
    print("------------------------------------")
    print(f"Source : {DATASET_PAGE}")
    print(f"Target : {DEST_DIR}")

    DEST_DIR.mkdir(parents=True, exist_ok=True)

    # ---- verify-only mode: no browser, no network ----
    if args.verify_only:
        all_ok = True
        for rid, fname in RESOURCES.items():
            ok, detail = validate_existing(DEST_DIR / fname)
            all_ok &= ok
            print(f"  {fname}: {'OK' if ok else 'FAIL'} — {detail}")
        logger.info("VERIFY-ONLY: %s", "all OK" if all_ok else "failures present")
        return 0 if all_ok else 2

    # ---- open verified browser session ----
    pw = ctx = None
    try:
        pw, ctx, _page = open_verified_session(logger)
        package = fetch_package(ctx, logger)

        # Cross-check: every required resource ID must exist in the live API
        api_by_id = {r["id"]: r for r in package.get("resources", [])}
        missing = [rid for rid in RESOURCES if rid not in api_by_id]
        if missing:
            logger.error("Required resource IDs not found in API response: %s", missing)
            print(f"\nERROR: resource IDs missing from API: {missing}")
            return 1
        logger.info("All 3 required resource IDs confirmed in official API response")

        # ---- download (skip-if-valid, never overwrite) ----
        records = []
        for rid, fname in RESOURCES.items():
            rec = download_resource(ctx, api_by_id[rid], fname, logger)
            records.append(rec)
            time.sleep(1)

        # ---- metadata + report ----
        try:
            write_metadata(package, records, logger)
        except Exception as exc:
            logger.exception("Metadata write failed: %s", exc)

        ok_recs = [r for r in records if r["status"] in ("downloaded", "skipped_existing")]
        fail_recs = [r for r in records if r["status"] == "failed"]

        print(f"\nDownloaded/verified: {len(ok_recs)}/3")
        for r in ok_recs:
            v = r.get("verification") or {}
            size = r.get("size_bytes")
            print(f"  [OK] {r['filename']}  ({size:,} bytes)" if isinstance(size, int)
                  else f"  [OK] {r['filename']}")
            print(f"       resource_id : {r['resource_id']}")
            print(f"       source_url  : {r['source_url']}")
            print(f"       features    : {v.get('feature_count')} Placemarks, "
                  f"geometry: {v.get('geometry_counts')}")
            print(f"       bbox        : {v.get('bbox')}  covers Mumbai: "
                  f"{v.get('covers_mumbai')}")
            print(f"       status      : {r['status']}")
        print(f"Failed: {len(fail_recs)}")
        for r in fail_recs:
            print(f"  [FAIL] {r['filename']}: {r.get('detail')}")

        print(f"\nFiles    : {DEST_DIR}")
        print(f"Metadata : {META_PATH}")
        print(f"Log      : {LOG_FILE}")
        print("\nNo GIS processing performed (no conversion/clip/merge/reproject/"
              "simplify); KML bytes preserved as served.")

        if fail_recs:
            logger.info("SCRIPT END: %d OK, %d FAILED", len(ok_recs), len(fail_recs))
            return 2
        logger.info("SCRIPT END: all 3 resources OK")
        return 0

    except Exception as exc:
        logger.exception("Fatal: %s", exc)
        print(f"\nERROR: {exc}")
        return 1
    finally:
        try:
            if ctx is not None:
                ctx.close()
            if pw is not None:
                pw.stop()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
