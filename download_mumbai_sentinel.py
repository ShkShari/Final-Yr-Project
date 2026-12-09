import os
import re
import json
import time
import argparse
import logging
from pathlib import Path
from datetime import datetime, timezone

import requests
import pandas as pd
from tqdm import tqdm

# ==========================================
# CONFIGURATION
# ==========================================

CATALOGUE_URL = (
    "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
)

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
    "protocol/openid-connect/token"
)

DOWNLOAD_URL = (
    "https://download.dataspace.copernicus.eu/odata/v1/Products"
)

BOUNDARY_FILE = Path(__file__).resolve().parent / "mumbai_boundary.geojson"

START_DATE = "2015-01-01"
END_DATE = "2026-12-31"

IMAGES_PER_SATELLITE = 100
S2_CLOUD_MAX = 30

OUTPUT = Path(__file__).resolve().parent / "Mumbai_Sentinel_Data"

S1_FOLDER = OUTPUT / "Sentinel_1"
S2_FOLDER = OUTPUT / "Sentinel_2"

CATALOGUE_FOLDER = OUTPUT / "catalogues"

LOGS_DIR = Path(__file__).resolve().parent / "logs"
ERROR_LOG = LOGS_DIR / "sentinel_download_errors.log"

# Setup logging
LOGS_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=str(ERROR_LOG),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

session = requests.Session()
session.headers.update({
    "User-Agent": "mumbai-waterlogging-diploma-project/1.0"
})

MAX_RETRIES = 3
REQUEST_PAUSE = 0.05
DOWNLOAD_CHUNK = 1024 * 1024  # 1 MB
DOWNLOAD_RETRIES = 3          # retries per individual download

# ==========================================
# LOAD MUMBAI BOUNDARY
# ==========================================

def load_boundary():
    if not BOUNDARY_FILE.exists():
        raise FileNotFoundError(
            f"Boundary file not found: {BOUNDARY_FILE}\n"
            "Place mumbai_boundary.geojson beside this script."
        )

    with open(BOUNDARY_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    if data["type"] == "Feature":
        geometry = data["geometry"]

    elif data["type"] == "FeatureCollection":
        features = [
            feature["geometry"]
            for feature in data["features"]
            if feature.get("geometry")
        ]
        if len(features) != 1:
            raise ValueError(
                "Please dissolve the boundary into one Polygon "
                "or MultiPolygon feature first."
            )
        geometry = features[0]

    elif data["type"] in ("Polygon", "MultiPolygon"):
        geometry = data

    else:
        raise ValueError("Unsupported GeoJSON geometry.")

    def ring_wkt(ring):
        points = [
            f"{float(p[0])} {float(p[1])}"
            for p in ring
        ]
        if points[0] != points[-1]:
            points.append(points[0])
        return "(" + ",".join(points) + ")"

    def polygon_wkt(rings):
        return "(" + ",".join(
            ring_wkt(ring) for ring in rings
        ) + ")"

    if geometry["type"] == "Polygon":
        return "POLYGON" + polygon_wkt(geometry["coordinates"])

    if geometry["type"] == "MultiPolygon":
        polygons = [
            polygon_wkt(poly)
            for poly in geometry["coordinates"]
        ]
        return "MULTIPOLYGON(" + ",".join(polygons) + ")"

    raise ValueError("Cannot build WKT from geometry.")


# ==========================================
# API REQUEST
# ==========================================

def get_json(url, params=None, token=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(MAX_RETRIES):
        try:
            response = session.get(
                url,
                params=params,
                headers=headers,
                timeout=(60, 180)
            )
            if response.status_code == 429:
                wait = 2 * (attempt + 1)
                logging.warning(f"HTTP 429 rate limited, waiting {wait}s")
                time.sleep(wait)
                continue
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            if attempt == MAX_RETRIES - 1:
                raise
            wait = 2 * (attempt + 1)
            logging.warning(f"Request failed (attempt {attempt+1}): {exc}, retrying in {wait}s")
            time.sleep(wait)


# ==========================================
# BUILD SEARCH FILTER
# ==========================================

def build_filter(collection, mission, year, boundary):
    start = f"{year}-01-01"
    end = f"{year + 1}-01-01"

    filters = [
        f"Collection/Name eq '{collection}'",
        (
            "OData.CSC.Intersects(area=geography"
            f"'SRID=4326;{boundary}')"
        ),
        f"ContentDate/Start ge {start}T00:00:00.000Z",
        f"ContentDate/Start lt {end}T00:00:00.000Z"
    ]

    if mission == "S1":
        filters.extend([
            "contains(Name,'IW_GRDH')",
            "contains(Name,'1SDV')"
        ])
    else:
        filters.extend([
            "contains(Name,'MSIL2A')",
            (
                "Attributes/OData.CSC.DoubleAttribute/any("
                "att:att/Name eq 'cloudCover' and "
                "att/OData.CSC.DoubleAttribute/Value le "
                f"{S2_CLOUD_MAX})"
            )
        ])

    return " and ".join(filters)


# ==========================================
# SEARCH SATELLITE PRODUCTS
# ==========================================

def search_products(collection, mission, year, boundary, token=None):
    params = {
        "$filter": build_filter(collection, mission, year, boundary),
        "$orderby": "ContentDate/Start asc",
        "$top": 100,
        "$select": "Id,Name,ContentDate,ContentLength,Online"
    }

    if mission == "S2":
        params["$expand"] = "Attributes"

    url = CATALOGUE_URL
    products = []

    while url:
        data = get_json(url, params, token=token)
        products.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
        params = None
        if url:
            time.sleep(REQUEST_PAUSE)

    results = []
    for product in products:
        results.append({
            "mission": mission,
            "id": product["Id"],
            "name": product["Name"],
            "date": product.get("ContentDate", {}).get("Start"),
            "size_bytes": product.get("ContentLength"),
            "online": product.get("Online"),
            "cloud_cover": None,
            "selected": False
        })
        if mission == "S2":
            for attr in product.get("Attributes") or []:
                if attr.get("Name") == "cloudCover":
                    try:
                        results[-1]["cloud_cover"] = float(attr.get("Value"))
                    except (TypeError, ValueError):
                        results[-1]["cloud_cover"] = None
                    break

    return results


# ==========================================
# SELECT EVENLY SPACED IMAGES
# ==========================================

def select_images(products, limit):
    products = sorted(products, key=lambda x: x["date"] or "")
    if len(products) <= limit:
        return products

    dates = pd.to_datetime(
        [p["date"] for p in products if p["date"]],
        utc=True
    )
    if len(dates) == 0:
        return products[:limit]

    first = dates[0]
    last = dates[-1]
    targets = pd.date_range(first, last, periods=limit)

    selected = []
    used = set()
    valid_products = [p for p in products if p["date"]]

    for target in targets:
        best = None
        best_delta = None
        for i in range(len(valid_products)):
            if i in used:
                continue
            delta = abs(pd.to_datetime(valid_products[i]["date"], utc=True) - target)
            if best_delta is None or delta < best_delta:
                best = i
                best_delta = delta
        if best is None:
            break
        used.add(best)
        selected.append(valid_products[best])

    return selected


# ==========================================
# AUTHENTICATION
# ==========================================

def get_token():
    username = os.getenv("CDSE_USERNAME")
    password = os.getenv("CDSE_PASSWORD")

    if not username or not password:
        raise ValueError(
            "Set CDSE_USERNAME and CDSE_PASSWORD in .env first.\n"
            "  1. Create free account at https://dataspace.copernicus.eu/\n"
            "  2. Edit .env beside this script with your credentials.\n"
            "  3. Re-run: python download_mumbai_sentinel.py --download"
        )

    response = session.post(
        TOKEN_URL,
        data={
            "client_id": "cdse-public",
            "username": username,
            "password": password,
            "grant_type": "password"
        },
        timeout=60
    )
    response.raise_for_status()
    return response.json()["access_token"]


# ==========================================
# ZIP VALIDATION
# ==========================================

def is_valid_zip(path):
    """Check if a file exists and is a valid (non-corrupt) ZIP."""
    path = Path(path)
    if not path.exists():
        return False
    if path.stat().st_size == 0:
        return False
    try:
        import zipfile
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                return False
        return True
    except Exception:
        return False


# ==========================================
# DOWNLOAD PRODUCT (robust, retry + resume + progress)
# ==========================================

def download_product(product, folder, token, logger=None):
    """
    Download a single Sentinel product ZIP with retries, resume, progress,
    and ZIP validation. Returns one of: "downloaded", "skipped",
    "skipped_offline", "failed".
    """
    import zipfile

    folder.mkdir(parents=True, exist_ok=True)

    filename = re.sub(r"[^A-Za-z0-9._-]", "_", product["name"]) + ".zip"
    destination = folder / filename
    temporary = folder / (filename + ".part")

    product_name = product["name"]
    product_id = product["id"]

    # --- 1. Check if valid ZIP already exists ---
    if destination.exists() and destination.stat().st_size > 0:
        if is_valid_zip(destination):
            if logger:
                logger.info(f"SKIP valid: {product_name} ({product_id})")
            return "skipped"
        else:
            # Corrupt existing ZIP — remove and re-download
            logging.warning(f"Corrupt ZIP found, re-downloading: {filename}")
            destination.unlink()

    # --- 2. Check if product is offline ---
    if product.get("online") is False:
        msg = f"OFFLINE: {product_name} ({product_id})"
        print(f"      {msg}")
        if logger:
            logger.warning(msg)
        return "skipped_offline"

    # --- 3. Download with retries ---
    url = f"{DOWNLOAD_URL}({product_id})/$value"

    for attempt in range(DOWNLOAD_RETRIES):
        try:
            # Resume support: if .part exists, ask server to continue from there
            resume_header = {}
            start_byte = 0
            if temporary.exists():
                start_byte = temporary.stat().st_size
                if start_byte > 0:
                    resume_header["Range"] = f"bytes={start_byte}-"

            headers = {
                "Authorization": f"Bearer {token}",
                **resume_header
            }

            with session.get(
                url,
                headers=headers,
                stream=True,
                timeout=(60, 600)
            ) as response:

                # Token expired — refresh once and retry this product
                if response.status_code == 401:
                    logging.warning("Token expired (401), refreshing...")
                    new_token = get_token()
                    session.headers.pop("Authorization", None)
                    session.headers.update({"Authorization": f"Bearer {new_token}"})
                    token = new_token
                    continue  # retry with new token

                if response.status_code == 416:
                    # Range not satisfiable — file may be complete already
                    if temporary.exists() and temporary.stat().st_size > 0:
                        try:
                            temporary.replace(destination)
                            if is_valid_zip(destination):
                                if logger:
                                    logger.info(f"RESUME-complete: {product_name}")
                                return "downloaded"
                        except Exception:
                            pass
                    if temporary.exists():
                        temporary.unlink()
                    start_byte = 0
                    resume_header = {}
                    headers = {"Authorization": f"Bearer {token}"}
                    response = session.get(
                        url,
                        headers=headers,
                        stream=True,
                        timeout=(60, 600)
                    )

                response.raise_for_status()

                if response.status_code not in (200, 206):
                    raise IOError(f"Unexpected HTTP {response.status_code}")

                total = int(response.headers.get("Content-Length", 0))
                already = start_byte
                total_size = total + already if response.status_code == 206 else total

                mode = "ab" if resume_header else "wb"

                with open(temporary, mode) as file:
                    with tqdm(
                        total=total_size or None,
                        initial=already if response.status_code == 206 else 0,
                        unit="B",
                        unit_scale=True,
                        unit_divisor=1024,
                        desc=filename[:45],
                        leave=False
                    ) as bar:
                        for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK):
                            if chunk:
                                file.write(chunk)
                                bar.update(len(chunk))

                if temporary.stat().st_size == 0:
                    raise IOError("Server returned empty file")

                if not is_valid_zip(temporary):
                    raise IOError("Downloaded file is not a valid ZIP")

                temporary.replace(destination)

                if logger:
                    logger.info(f"DOWNLOADED: {product_name} ({product_id}) -> {destination}")
                return "downloaded"

        except requests.RequestException as exc:
            wait = min(15, 3 * (attempt + 1))
            msg = f"Download attempt {attempt+1}/{DOWNLOAD_RETRIES} failed for {product_name}: {exc}"
            logging.warning(msg)
            if attempt < DOWNLOAD_RETRIES - 1:
                time.sleep(wait)
                continue
            else:
                logging.error(f"DOWNLOAD FAILED after retries: {product_name} ({product_id}) — {exc}")
                if temporary.exists():
                    temporary.unlink()
                return "failed"

        except Exception as exc:
            msg = f"Unexpected error downloading {product_name}: {exc}"
            logging.error(msg)
            if temporary.exists():
                temporary.unlink()
            return "failed"

    return "failed"


# ==========================================
# MAIN
# ==========================================

def main():
    parser = argparse.ArgumentParser(
        description="Search/download Sentinel-1 + Sentinel-2 over Mumbai"
    )
    parser.add_argument("--per-satellite", type=int, default=IMAGES_PER_SATELLITE)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--mission", choices=["S1", "S2", "S1,S2"], default="S1,S2",
                        help="Which satellite to download (default: S1,S2)")
    args = parser.parse_args()

    if args.per_satellite < 1:
        parser.error("--per-satellite must be positive.")

    print("Loading Mumbai municipal boundary...")
    try:
        boundary = load_boundary()
        print("Boundary loaded successfully.")
    except FileNotFoundError as exc:
        print(f"\nERROR: {exc}\n")
        return 1

    CATALOGUE_FOLDER.mkdir(parents=True, exist_ok=True)

    all_missions = [
        ("SENTINEL-1", "S1", S1_FOLDER),
        ("SENTINEL-2", "S2", S2_FOLDER)
    ]

    wanted = set(args.mission.split(","))
    missions = [m for m in all_missions if m[1] in wanted]

    selected_products = {}
    all_products = []

    today = datetime.now(timezone.utc).date().isoformat()

    for collection, mission, folder in missions:
        print(f"\nSearching {mission}...")
        products = []

        start_year = int(START_DATE[:4])
        end_year = int(END_DATE[:4])

        for year in range(start_year, end_year + 1):
            if f"{year}-01-01" >= today:
                break
            yearly = None
            for attempt in range(3):
                try:
                    yearly = search_products(collection, mission, year, boundary)
                    break
                except Exception as error:
                    if attempt == 2:
                        print(f"Error in {year}: {error}")
                    else:
                        time.sleep(3)
            if yearly:
                products.extend(yearly)
                print(f"{year}: {len(yearly)} images found")

        # Remove duplicate product IDs
        unique = {p["id"]: p for p in products}
        products = list(unique.values())

        selected = select_images(products, args.per_satellite)
        selected_ids = {p["id"] for p in selected}

        for product in products:
            product["selected"] = product["id"] in selected_ids

        all_products.extend(products)
        selected_products[mission] = (selected, folder)

        print(
            f"{mission}: {len(products)} found, {len(selected)} selected."
        )

    selected_csv = CATALOGUE_FOLDER / "mumbai_sentinel_selected.csv"

    if args.download and selected_csv.exists():
        # Skip searching — use existing selected catalogue
        print(f"\nUsing existing selected catalogue: {selected_csv}")
        df = pd.read_csv(selected_csv)
        missions_map = {
            "S1": ("SENTINEL-1", "S1", S1_FOLDER),
            "S2": ("SENTINEL-2", "S2", S2_FOLDER),
        }
        wanted = set(args.mission.split(","))
        selected_products = {}
        all_products = []

        for key, (collection, mission, folder) in missions_map.items():
            if key not in wanted:
                continue
            mission_products = df[df["mission"] == mission].to_dict("records")
            # Normalize column names from CSV
            normalized = []
            for p in mission_products:
                normalized.append({
                    "mission": collection,
                    "id": p.get("id") or p.get("Id"),
                    "name": p.get("name") or p.get("Name"),
                    "date": p.get("date") or p.get("ContentDate/Start") or p.get("ContentDate"),
                    "size_bytes": p.get("size_bytes") or p.get("ContentLength"),
                    "online": p.get("online") or p.get("Online"),
                    "cloud_cover": p.get("cloud_cover"),
                    "selected": True,
                })
            selected_products[mission] = (normalized, folder)
            all_products.extend(normalized)
            print(f"{mission}: {len(normalized)} products from existing catalogue")

        if not all_products:
            print("No products in existing catalogue.")
            return 1
    else:
        # ---- Normal search flow ----
        if not all_products:
            print("No products found.")
            return 1

        df = pd.DataFrame(all_products)
        df.to_csv(CATALOGUE_FOLDER / "mumbai_sentinel_full_catalogue.csv", index=False)

        selected_df = df[df["selected"] == True]
        selected_df.to_csv(CATALOGUE_FOLDER / "mumbai_sentinel_selected.csv", index=False)

        print("\nCatalogue saved successfully.")
        print(f"Full catalogue: {CATALOGUE_FOLDER / 'mumbai_sentinel_full_catalogue.csv'}")
        print(f"Selected:       {CATALOGUE_FOLDER / 'mumbai_sentinel_selected.csv'}")

        if not args.download:
            print("\nSearch-only mode. NOTHING downloaded.")
            print("Run with --download to fetch selected images.")
            return 0

    # ---- Download mode ----
    print("\nAuthenticating to Copernicus...")
    try:
        token = get_token()
        print("Authentication OK.")
        # Attach token to session for all subsequent requests
        session.headers.pop("Authorization", None)
        session.headers.update({"Authorization": f"Bearer {token}"})
    except Exception as exc:
        print(f"\nERROR: {exc}\n")
        return 1

    stats = {
        "S1": {"found": 0, "selected": 0, "downloaded": 0, "skipped": 0, "failed": 0},
        "S2": {"found": 0, "selected": 0, "downloaded": 0, "skipped": 0, "failed": 0},
    }

    for mission, (products, folder) in selected_products.items():
        key = "S1" if mission == "S1" else "S2"
        stats[key]["found"] = len([p for p in all_products if p["mission"].startswith("SENTINEL-1")]) if key == "S1" else len([p for p in all_products if p["mission"].startswith("SENTINEL-2")])
        stats[key]["selected"] = len(products)

        print(f"\nDownloading {len(products)} {mission} products -> {folder}")
        for i, product in enumerate(products, start=1):
            year = product["date"][:4] if product["date"] else "unknown"
            print(f"  [{i}/{len(products)}] {product['name'][:50]}")
            status = download_product(product, folder / year, token)
            if status == "downloaded":
                stats[key]["downloaded"] += 1
                print("      OK")
            elif status == "skipped":
                stats[key]["skipped"] += 1
                print("      Already on disk — skipped")
            elif status == "skipped_offline":
                stats[key]["skipped"] += 1
                print("      Skipped: offline")
            else:
                stats[key]["failed"] += 1
                print("      FAILED")

    print("\n" + "-" * 60)
    for key, label in (("S1", "Sentinel-1"), ("S2", "Sentinel-2")):
        s = stats[key]
        print(f"{label}:")
        print(f"    products found:     {s['found']}")
        print(f"    products selected:  {s['selected']}")
        print(f"    products downloaded:{s['downloaded']}")
        print(f"    products skipped:   {s['skipped']}")
        print(f"    products failed:    {s['failed']}")
    total_available = stats["S1"]["downloaded"] + stats["S1"]["skipped"] + stats["S2"]["downloaded"] + stats["S2"]["skipped"]
    print(f"\nTotal valid ZIP files available: {total_available}/100")
    print("-" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
