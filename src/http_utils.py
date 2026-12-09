"""
Shared HTTP helpers: retries with exponential backoff, timeouts, rate
limiting and safe (atomic) file downloads.

Every downloader in scripts/ uses these functions so that error handling
is consistent and no script silently pretends a download succeeded.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

import requests

from src import config

_logger = config.get_logger("http")

# Remember when we last talked to each host so we can rate-limit politely.
_last_request_at: dict[str, float] = {}


def _throttle(url: str) -> None:
    """Sleep if this host was contacted less than RATE_LIMIT_SECONDS ago."""
    host = urlparse(url).netloc
    last = _last_request_at.get(host)
    if last is None:
        return
    wait = config.RATE_LIMIT_SECONDS - (time.monotonic() - last)
    if wait > 0:
        time.sleep(wait)


def _mark(url: str) -> None:
    _last_request_at[urlparse(url).netloc] = time.monotonic()


def request_with_retries(
    url: str,
    params: Optional[dict] = None,
    timeout: Optional[int] = None,
    retries: Optional[int] = None,
    stream: bool = False,
) -> requests.Response:
    """
    GET `url` with retries.

    Raises the last HTTP error after all retries are exhausted, so callers
    can record a truthful failure in the manifest.
    """
    retries = config.HTTP_RETRIES if retries is None else retries
    timeout = config.HTTP_TIMEOUT if timeout is None else timeout
    headers = {"User-Agent": config.USER_AGENT}
    last_exc: Exception | None = None

    for attempt in range(1, retries + 1):
        _throttle(url)
        try:
            _mark(url)
            resp = requests.get(
                url, params=params, headers=headers, timeout=timeout, stream=stream
            )
            if resp.status_code >= 500:          # server error -> retry
                raise requests.HTTPError(f"HTTP {resp.status_code} server error", response=resp)
            resp.raise_for_status()              # 4xx -> raise immediately (no retry loop)
            return resp
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            last_exc = exc
            if attempt < retries:
                sleep_s = config.HTTP_BACKOFF ** attempt
                _logger.warning(
                    "request failed (%s) attempt %d/%d -> retrying in %.1fs: %s",
                    type(exc).__name__, attempt, retries, sleep_s, exc,
                )
                time.sleep(sleep_s)
    assert last_exc is not None
    raise last_exc


def get_json(url: str, params: Optional[dict] = None) -> dict:
    """GET a JSON document (retries + validation that it really is JSON)."""
    resp = request_with_retries(url, params=params)
    try:
        return resp.json()
    except ValueError as exc:
        raise ValueError(f"URL did not return JSON: {url} ({exc})") from exc


def _stream_to_file(resp: requests.Response, part: Path) -> int:
    """Stream a response body to `part`; returns bytes written."""
    total = int(resp.headers.get("Content-Length") or 0)
    written = 0
    with open(part, "wb") as fh:
        for chunk in resp.iter_content(chunk_size=1024 * 256):
            if not chunk:
                continue
            fh.write(chunk)
            written += len(chunk)
    if total and written != total:
        raise IOError(f"truncated download: got {written} of {total} bytes")
    return written


def download_file(
    url: str,
    dest: Path,
    validator: Optional[Callable[[Path], tuple[bool, str]]] = None,
    force: bool = False,
    params: Optional[dict] = None,
) -> tuple[str, str]:
    """
    Download `url` to `dest` safely.

    * writes to a temporary ".part" file first, then renames  -> no corrupt
      half-downloaded files are ever left in data/raw/
    * if `dest` already exists and passes `validator`, the download is
      SKIPPED (resume / no duplicate downloads)
    * `validator(path)` returns (ok, message)

    Returns (status, message) where status is one of:
        "downloaded" | "skipped_existing" | "failed"
    """
    dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.exists() and not force:
        ok, msg = (True, "already present") if validator is None else validator(dest)
        if ok:
            return "skipped_existing", msg
        _logger.warning("existing file invalid (%s) -> re-downloading: %s", msg, dest.name)

    part = dest.with_suffix(dest.suffix + ".part")
    try:
        resp = request_with_retries(url, params=params, stream=True)
        written = _stream_to_file(resp, part)

        if validator is not None:
            ok, msg = validator(part)
            if not ok:
                raise ValueError(f"validation failed: {msg}")
        else:
            msg = f"{written} bytes"

        part.replace(dest)                    # atomic on same drive
        return "downloaded", msg
    except Exception as exc:                   # noqa: BLE001 - record every failure truthfully
        if part.exists():
            part.unlink(missing_ok=True)
        _logger.error("download failed: %s -> %s", url, exc)
        return "failed", str(exc)


def post_file(
    url: str,
    data: dict,
    dest: Path,
    validator: Optional[Callable[[Path], tuple[bool, str]]] = None,
    force: bool = False,
    referer: Optional[str] = None,
) -> tuple[str, str]:
    """
    POST a form to `url` and save the response body to `dest`.

    Same safety rules as download_file (atomic .part, skip-if-valid resume,
    validation before acceptance). Used by endpoints that trigger a file
    attachment through a form POST (e.g. IMD Pune RF25.php).

    Returns (status, message): "downloaded" | "skipped_existing" | "failed"
    """
    dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.exists() and not force:
        ok, msg = (True, "already present") if validator is None else validator(dest)
        if ok:
            return "skipped_existing", msg
        _logger.warning("existing file invalid (%s) -> re-downloading: %s", msg, dest.name)

    part = dest.with_suffix(dest.suffix + ".part")
    headers = {"User-Agent": config.USER_AGENT}
    if referer:
        headers["Referer"] = referer

    retries = config.HTTP_RETRIES
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        _throttle(url)
        try:
            _mark(url)
            resp = requests.post(
                url, data=data, headers=headers, timeout=max(config.HTTP_TIMEOUT, 120),
                stream=True,
            )
            resp.raise_for_status()
            written = _stream_to_file(resp, part)

            if written == 0:
                # Server accepted the request but sent nothing -> the year/file
                # genuinely does not exist yet. Not an error; caller decides.
                part.unlink(missing_ok=True)
                return "empty", "server returned an empty file (not available yet)"

            if validator is not None:
                ok, msg = validator(part)
                if not ok:
                    raise ValueError(f"validation failed: {msg}")
            else:
                msg = f"{written} bytes"

            part.replace(dest)
            return "downloaded", msg
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            last_exc = exc
            if attempt < retries:
                sleep_s = config.HTTP_BACKOFF ** attempt
                _logger.warning(
                    "POST failed (%s) attempt %d/%d -> retrying in %.1fs: %s",
                    type(exc).__name__, attempt, retries, sleep_s, exc,
                )
                time.sleep(sleep_s)
        except Exception as exc:               # noqa: BLE001 - validation/IO errors
            if part.exists():
                part.unlink(missing_ok=True)
            _logger.error("POST download failed: %s -> %s", url, exc)
            return "failed", str(exc)

    if part.exists():
        part.unlink(missing_ok=True)
    return "failed", str(last_exc)
