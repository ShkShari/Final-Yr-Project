"""
Rainfall downloader  (Phase 4 of the project).

    python scripts/download_rainfall.py                 # all sources
    python scripts/download_rainfall.py --source open_meteo
    python scripts/download_rainfall.py --source nwdp --force
    python scripts/download_rainfall.py --start 2015-06-01 --end 2026-09-30

Sources handled (status of each one is recorded in data/download_manifest.csv):

  1. open_meteo       hourly + daily rainfall for configured Mumbai points
                      (verified working, no API key, 1940 -> present)
  2. nwdp_imd         IMD district-wise daily rainfall CSV from the National
                      Water Data Portal (verified working, ROLLING window only)
  3. opencity_monthly IMD monthly Mumbai rainfall 1901-2021 (site blocks
                      scripts with Cloudflare -> manual download supported)
  4. imd_api          official IMD API (needs API key from IMD; recorded as
                      "requires_api_key" until a key exists in .env)

Rules honoured by this script:
  * never fabricates data — failures are recorded as failures
  * resume/re-run safe: valid existing files are skipped
  * downloads land in data/raw/rainfall/<source>/
  * progress + retries + rate limiting via src/http_utils.py
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

# Allow running as:  python scripts/download_rainfall.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config, http_utils, registry  # noqa: E402

log = config.get_logger("rainfall")

RAINFALL_DIR = config.RAW_DIR / "rainfall"
MANIFEST_DATASET = "rainfall"

# Columns every standardised rainfall file must contain (processed stage)
REQUIRED_NWDP_COLUMNS = ["State", "District", "Date", "Daily Actual"]


# ---------------------------------------------------------------------------
# validators — return (ok, message)
# ---------------------------------------------------------------------------
def validate_open_meteo_json(path: Path) -> tuple[bool, str]:
    """Check the downloaded file is real Open-Meteo daily JSON, not an error page."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"invalid JSON: {exc}"
    if "error" in doc:
        return False, f"API error payload: {doc.get('reason', doc['error'])}"
    daily = doc.get("daily") or {}
    times = daily.get("time") or []
    values = daily.get("precipitation_sum")
    if not times or values is None or len(times) != len(values):
        return False, "daily.time / precipitation_sum missing or mismatched"
    if len(values) < 1:
        return False, "no daily values returned"
    for v in values:
        if v is not None and (not isinstance(v, (int, float)) or v < 0 or v > 2000):
            return False, f"implausible precipitation value: {v!r}"
    return True, f"{len(times)} days"


def validate_csv(path: Path, required: list[str]) -> tuple[bool, str]:
    try:
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                return False, "empty CSV"
            missing = [c for c in required if c not in reader.fieldnames]
            if missing:
                return False, f"missing columns: {missing}"
            first = next(reader, None)
            if first is None:
                return False, "CSV has a header but no rows"
    except (OSError, csv.Error) as exc:
        return False, f"unreadable CSV: {exc}"
    return True, "header + rows OK"


# ---------------------------------------------------------------------------
# date helpers
# ---------------------------------------------------------------------------
def _parse(d: str) -> date:
    return datetime.strptime(d, "%Y-%m-%d").date()


def _chunks(start: date, end: date, years: int) -> list[tuple[date, date]]:
    """Split [start, end] into chunks of at most `years` years (API-friendly)."""
    years = max(1, years)                      # guard against config mistakes
    out: list[tuple[date, date]] = []
    cur = start
    while cur <= end:
        try:
            boundary = cur.replace(year=cur.year + years)
        except ValueError:                     # 29 February
            boundary = cur.replace(year=cur.year + years, day=28)
        chunk_end = min(boundary - timedelta(days=1), end)
        out.append((cur, chunk_end))
        cur = chunk_end + timedelta(days=1)    # always advances past `end`
    return out


# ---------------------------------------------------------------------------
# 1) Open-Meteo  (hourly + daily precipitation for each configured point)
# ---------------------------------------------------------------------------
def download_open_meteo(start: str, end: str, force: bool) -> list[dict]:
    points = config.RAINFALL_POINTS
    print(f"  points: {', '.join(p['name'] for p in points)}")
    print(f"  range : {start} .. {end}  (hourly={config.RAINFALL_HOURLY})")

    chunks = _chunks(_parse(start), _parse(end), config.OPEN_METEO_YEARS_PER_REQUEST)
    results: list[dict] = []
    latest_seen = ""
    total = len(points) * len(chunks)
    step = 0

    for point in points:
        dest_dir = RAINFALL_DIR / "open_meteo"
        for c_start, c_end in chunks:
            step += 1
            fname = f"open_meteo_{point['name']}_{c_start}_{c_end}.json"
            dest = dest_dir / fname

            params = {
                "latitude": point["lat"],
                "longitude": point["lon"],
                "start_date": c_start.isoformat(),
                "end_date": c_end.isoformat(),
                "timezone": config.OPEN_METEO_TIMEZONE,
                "daily": "precipitation_sum",
            }
            if config.RAINFALL_HOURLY:
                params["hourly"] = "precipitation"

            print(f"  [{step}/{total}] {point['name']} {c_start} -> {c_end}", end="  ")
            if dest.exists() and not force:
                ok, msg = validate_open_meteo_json(dest)
                if ok:
                    print(f"skip (exists: {msg})")
                    _record_ok_open_meteo(dest, point, results)
                    continue

            status, msg = http_utils.download_file(
                config.OPEN_METEO_URL, dest, validator=validate_open_meteo_json, params=params
            )
            if status == "failed":
                print(f"FAILED: {msg}")
                registry.Manifest().record(
                    MANIFEST_DATASET, "open_meteo", config.OPEN_METEO_URL, dest,
                    status="failed", notes=msg,
                    start_date=c_start.isoformat(), end_date=c_end.isoformat(),
                )
                results.append({"status": "failed", "file": dest.name})
                continue

            print(f"ok ({msg})")
            _record_ok_open_meteo(dest, point, results)
            latest_seen = max(latest_seen, _actual_date_range(dest)[1] or "")

    if latest_seen:
        print(f"  -> latest available data from Open-Meteo: {latest_seen}")
    return results


def _actual_date_range(dest: Path) -> tuple[str, str]:
    """First/last date that actually carries a non-null rainfall value."""
    try:
        doc = json.loads(dest.read_text(encoding="utf-8"))
        times = doc["daily"]["time"]
        values = doc["daily"]["precipitation_sum"]
    except Exception:  # noqa: BLE001
        return "", ""
    dated = [t for t, v in zip(times, values) if v is not None]
    if not dated:
        return (times[0], times[-1]) if times else ("", "")
    return dated[0], dated[-1]


def _record_ok_open_meteo(dest: Path, point: dict, results: list[dict]) -> None:
    start_d, end_d = _actual_date_range(dest)
    any_value = False
    try:
        doc = json.loads(dest.read_text(encoding="utf-8"))
        any_value = any(v is not None for v in doc["daily"]["precipitation_sum"])
    except Exception:  # noqa: BLE001
        pass
    status = registry.STATUS_OK if any_value else registry.STATUS_NO_DATA
    registry.Manifest().record(
        MANIFEST_DATASET, "open_meteo", config.OPEN_METEO_URL, dest,
        status=status,
        notes=f"gridded reanalysis near {point['name']} ({point['lat']},{point['lon']}); "
              f"NOT an IMD station record",
        start_date=start_d, end_date=end_d,
    )
    results.append({"status": status, "file": dest.name})


# ---------------------------------------------------------------------------
# 2) NWIC / IMD district-wise daily rainfall (rolling window!)
# ---------------------------------------------------------------------------
def download_nwdp(force: bool) -> list[dict]:
    dest_dir = RAINFALL_DIR / "nwdp_imd"
    dest = dest_dir / "rainfall_districtwise_daily_imd.csv"
    print(f"  url: {config.NWDP_IMD_URL}")

    def validator(p: Path) -> tuple[bool, str]:
        return validate_csv(p, REQUIRED_NWDP_COLUMNS)

    status, msg = http_utils.download_file(
        config.NWDP_IMD_URL, dest, validator=validator, force=force
    )
    if status == "failed":
        print(f"  FAILED: {msg}")
        registry.Manifest().record(
            MANIFEST_DATASET, "nwdp_imd", config.NWDP_IMD_URL, dest,
            status="failed", notes=msg,
        )
        return [{"status": "failed"}]

    print(f"  {status}: {msg}")

    # Find the date range that actually exists for Mumbai districts.
    start_d = end_d = ""
    rows_mumbai = 0
    try:
        with open(dest, newline="", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                if row.get("District", "").strip().upper() in [
                    d.upper() for d in config.NWDP_MUMBAI_DISTRICTS
                ] and row.get("State", "").strip().upper() == "MAHARASHTRA":
                    d = row.get("Date", "").strip()
                    if d:
                        rows_mumbai += 1
                        start_d = min(start_d, d) if start_d else d
                        end_d = max(end_d, d) if end_d else d
    except OSError as exc:
        print(f"  could not read back file: {exc}")

    if rows_mumbai == 0:
        print("  WARNING: no MUMBAI rows found in this extract.")
        note_status = registry.STATUS_NO_DATA
        notes = "file downloaded but contains no Mumbai district rows"
    else:
        note_status = registry.STATUS_OK
        notes = (f"IMD district daily rainfall; {rows_mumbai} Mumbai rows; "
                 f"ROLLING WINDOW — latest available: {end_d}; "
                 f"re-run periodically to update")

    print(f"  Mumbai rows: {rows_mumbai}  range: {start_d} .. {end_d}")
    registry.Manifest().record(
        MANIFEST_DATASET, "nwdp_imd", config.NWDP_IMD_URL, dest,
        status=note_status, notes=notes, start_date=start_d, end_date=end_d,
    )
    return [{"status": note_status}]


# ---------------------------------------------------------------------------
# 3) OpenCity monthly IMD rainfall 1901-2021 (Cloudflare-blocked for scripts)
# ---------------------------------------------------------------------------
def download_opencity() -> list[dict]:
    dest_dir = RAINFALL_DIR / "opencity"
    dest = dest_dir / "mumbai_monthly_rainfall_1901_2021.csv"
    url = config.OPENCITY_MONTHLY_URL

    def validator(p: Path) -> tuple[bool, str]:
        ok, msg = validate_csv(p, ["Year", "Jan", "Dec", "Total"])
        if not ok:
            return ok, msg
        with open(p, newline="", encoding="utf-8-sig", errors="replace") as fh:
            rows = list(csv.DictReader(fh))
        years = [r["Year"] for r in rows if r.get("Year", "").strip().isdigit()]
        if not years:
            return False, "no year rows found"
        return True, f"{len(years)} years ({min(years)}-{max(years)})"

    # Manual file placed by the user? -> accept it.
    if dest.exists():
        ok, msg = validator(dest)
        if ok:
            print(f"  manual file found and valid: {msg}")
            registry.Manifest().record(
                MANIFEST_DATASET, "opencity_monthly", url, dest,
                status=registry.STATUS_OK_MANUAL,
                notes="IMD grid (72.75E,19.00N) monthly rainfall, downloaded manually "
                      "because the site blocks scripts",
                start_date="1901-01-01", end_date="2021-12-31",
            )
            return [{"status": registry.STATUS_OK_MANUAL}]
        print(f"  manual file present but INVALID: {msg}")

    # Try the automated download (expected to hit the Cloudflare challenge).
    status, msg = http_utils.download_file(url, dest, validator=validator, force=True)
    if status == "failed":
        print(f"  automated download blocked/failed: {msg}")
        registry.Manifest().record(
            MANIFEST_DATASET, "opencity_monthly", url, dest,
            status=registry.STATUS_BLOCKED,
            notes="Cloudflare 403 for scripted clients. MANUAL STEP: open the dataset "
                  "page in a browser, download the CSV, save it as "
                  f"{dest.as_posix()}",
            start_date="1901-01-01", end_date="2021-12-31",
        )
        return [{"status": registry.STATUS_BLOCKED}]

    print(f"  {status}: {msg}")
    registry.Manifest().record(
        MANIFEST_DATASET, "opencity_monthly", url, dest,
        status=registry.STATUS_OK, notes=msg,
        start_date="1901-01-01", end_date="2021-12-31",
    )
    return [{"status": registry.STATUS_OK}]


# ---------------------------------------------------------------------------
# 4) IMD Pune 0.25° daily gridded rainfall, yearly NetCDF, 1901 -> latest
#    (form POST to RF25.php; verified working without credentials)
# ---------------------------------------------------------------------------
def validate_imd_grid_nc(path: Path) -> tuple[bool, str]:
    """Accept only a real NetCDF file of plausible size (~25 MB/year)."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            magic = fh.read(4)
    except OSError as exc:
        return False, f"unreadable: {exc}"
    if magic[:3] != b"CDF" and magic[:4] != b"\x89HDF":   # classic/netCDF4 magic
        return False, f"not a NetCDF file (magic={magic!r})"
    if not (10 * 1024 * 1024 <= size <= 40 * 1024 * 1024):
        return False, f"implausible size {size} bytes (expect ~25 MB)"
    return True, f"{size / 1e6:.1f} MB NetCDF"


def download_imd_grid(force: bool) -> list[dict]:
    """Download every yearly NetCDF from IMD_GRID_START_YEAR to IMD_GRID_END_YEAR.

    Stops at the first year the server answers with an empty file and records
    'latest available: YYYY' — so 2026 (still empty on 2026-11-30) is reported
    honestly instead of being faked.
    """
    dest_dir = RAINFALL_DIR / "imd_grid25"
    url = config.IMD_GRID_ENDPOINT
    first, last = config.IMD_GRID_START_YEAR, config.IMD_GRID_END_YEAR
    total = last - first + 1
    results: list[dict] = []
    latest_ok = ""

    print(f"  {url}  ({first}..{last})")
    for i, year in enumerate(range(first, last + 1), start=1):
        dest = dest_dir / f"ind{year}_rfp25.nc"
        print(f"  [{i}/{total}] {year}", end="  ", flush=True)

        status, msg = http_utils.post_file(
            url, {"RF25": str(year)}, dest,
            validator=validate_imd_grid_nc, force=force, referer=config.IMD_GRID_PAGE,
        )

        if status == "empty":
            print(f"not available ({msg})")
            registry.Manifest().record(
                MANIFEST_DATASET, "imd_grid25", url, dest,
                status=registry.STATUS_NO_DATA,
                notes=f"year {year} not released by IMD yet; latest available: "
                      f"{latest_ok or 'none in requested range'}",
                start_date=f"{year}-01-01", end_date=f"{year}-12-31",
            )
            results.append({"status": registry.STATUS_NO_DATA})
            print(f"  -> latest available year: {latest_ok or 'none'}")
            break                              # later years will not exist either

        if status == "failed":
            print(f"FAILED: {msg}")
            registry.Manifest().record(
                MANIFEST_DATASET, "imd_grid25", url, dest,
                status="failed", notes=f"year {year}: {msg}",
                start_date=f"{year}-01-01", end_date=f"{year}-12-31",
            )
            results.append({"status": "failed"})
            continue                           # transient error -> try next year

        print(f"ok ({msg})")
        latest_ok = str(year)
        registry.Manifest().record(
            MANIFEST_DATASET, "imd_grid25", url, dest,
            status=registry.STATUS_OK,
            notes="IMD 0.25° daily gridded rainfall (whole India grid); "
                  "cite Pai et al. (2014); clip to Mumbai in the processing phase",
            start_date=f"{year}-01-01", end_date=f"{year}-12-31",
        )
        results.append({"status": registry.STATUS_OK})
    else:
        # loop finished without break -> every requested year exists
        if latest_ok:
            print(f"  -> latest available year: {latest_ok} (all requested years present)")

    if not latest_ok:
        print("  WARNING: no IMD grid files could be retrieved.")
    return results


# ---------------------------------------------------------------------------
# 5) IMD official API (needs a key; never hard-coded)
# ---------------------------------------------------------------------------
def download_imd_api() -> list[dict]:
    url = f"{config.IMD_API_BASE}/districtrainfall"
    if not config.IMD_API_KEY:
        print("  IMD_API_KEY not set -> recording status 'requires_api_key'")
        registry.Manifest().record(
            MANIFEST_DATASET, "imd_api", url, "",
            status=registry.STATUS_CREDENTIALS,
            notes="Official IMD API returns HTTP 401 without a key. Register at "
                  "https://api.imd.gov.in/public/api_reference.html, put the key in "
                  ".env as IMD_API_KEY, then re-run this script.",
        )
        return [{"status": registry.STATUS_CREDENTIALS}]

    # Key present: probe the endpoint and record whatever really happens.
    try:
        resp = http_utils.request_with_retries(
            url,
            params={"api-key": config.IMD_API_KEY},
            retries=1,
        )
        body = resp.text[:2000]
        dest_dir = RAINFALL_DIR / "imd_api"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / "district_rainfall_probe.json"
        dest.write_text(body, encoding="utf-8")
        ok = resp.status_code == 200
        print(f"  HTTP {resp.status_code} -> saved probe to {dest.name}")
        registry.Manifest().record(
            MANIFEST_DATASET, "imd_api", url, dest,
            status=registry.STATUS_OK if ok else "failed",
            notes=f"HTTP {resp.status_code} with IMD_API_KEY. If this failed, confirm "
                  "the key parameter name from IMD's API documentation.",
        )
        return [{"status": registry.STATUS_OK if ok else "failed"}]
    except Exception as exc:  # noqa: BLE001 - record honestly
        print(f"  probe failed: {exc}")
        registry.Manifest().record(
            MANIFEST_DATASET, "imd_api", url, "",
            status="failed", notes=str(exc),
        )
        return [{"status": "failed"}]


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
SOURCES = {
    "open_meteo": download_open_meteo,
    "nwdp": download_nwdp,
    "opencity": download_opencity,
    "imd_grid": download_imd_grid,
    "imd_api": download_imd_api,
}


def main(argv: list[str] | None = None) -> int:
    config.ensure_directories()
    registry.write_data_sources()

    ap = argparse.ArgumentParser(description="Download Mumbai rainfall datasets")
    ap.add_argument("--source", choices=["all", *SOURCES], default="all")
    ap.add_argument("--start", default=config.RAINFALL_START_DATE, help="YYYY-MM-DD")
    ap.add_argument("--end", default=config.RAINFALL_END_DATE, help="YYYY-MM-DD")
    ap.add_argument("--force", action="store_true", help="re-download valid files")
    args = ap.parse_args(argv)

    print("=" * 78)
    print(f"RAINFALL DOWNLOAD  |  {config.PROJECT_NAME}")
    print(f"range: {args.start} .. {args.end}   sources: {args.source}")
    print("=" * 78)

    order = [args.source] if args.source != "all" else list(SOURCES)
    all_results: list[dict] = []
    for i, name in enumerate(order, start=1):
        print(f"\n[{i}/{len(order)}] {name}")
        fn = SOURCES[name]
        try:
            if name == "open_meteo":
                all_results += fn(args.start, args.end, args.force)
            elif name in ("nwdp", "imd_grid"):
                all_results += fn(args.force)
            else:
                all_results += fn()
        except Exception as exc:  # noqa: BLE001 - one source must not kill the rest
            log.exception("source %s crashed", name)
            registry.Manifest().record(
                MANIFEST_DATASET, name, "", "", status="failed", notes=str(exc)
            )
            all_results.append({"status": "failed", "source": name})

    # ---- summary -------------------------------------------------------
    ok = sum(1 for r in all_results if r.get("status") in (registry.STATUS_OK, registry.STATUS_OK_MANUAL))
    print("\n" + "-" * 78)
    print(f"DONE — {ok}/{len(all_results)} units OK. Manifest: {config.MANIFEST_CSV}")
    summary = registry.Manifest().summary()
    with pd.option_context("display.width", 200):
        print(summary.to_string(index=False) if not summary.empty else "(empty manifest)")
    print("(per-file rows: data/download_manifest.csv)")
    print("-" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
