"""
Download every dataset the project uses  —  one command:

    python scripts/download_all_data.py

For each dataset it prints a numbered step:

    [1/6] Rainfall
    [2/6] Tide
    [3/6] DEM
    [4/6] Satellite
    [5/6] Land use
    [6/6] Waterlogging

Implemented phases run their downloader. Phases that are not built yet are
reported as "pending" — they are NEVER reported as successful, so the
manifest stays truthful.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config, registry  # noqa: E402

SCRIPTS_DIR = Path(__file__).resolve().parent

# (label, script file or None if the phase is not implemented yet, phase no.)
STEPS: list[tuple[str, str | None, int]] = [
    ("Rainfall", "download_rainfall.py", 4),
    ("Tide", None, 5),
    ("DEM / Terrain", None, 6),
    ("Satellite (search-only)", "../download_mumbai_sentinel.py", 8),
    ("Land use", None, 8),
    ("Waterlogging records", None, 9),
]


def run_step(label: str, script: str | None, phase: int, index: int, total: int) -> str:
    print("\n" + "=" * 78)
    print(f"[{index}/{total}] {label}")
    print("=" * 78)
    if script is None:
        print(f"  PENDING — implemented in Phase {phase} of the development plan.")
        return "pending"
    # NOTE: the Sentinel step runs SEARCH-ONLY (no --download): catalogue CSVs
    # are written, but no image is fetched until the user reviews them.
    result = subprocess.run([sys.executable, str((SCRIPTS_DIR / script).resolve())],
                            check=False)
    return "ok" if result.returncode == 0 else f"exit code {result.returncode}"


def main() -> int:
    config.ensure_directories()
    registry.write_data_sources()
    registry.Manifest()

    print(f"{config.PROJECT_NAME}")
    print(f"Downloading data for Mumbai only | years {config.START_YEAR}..{config.clamp_end_year()}")

    outcomes = []
    for i, (label, script, phase) in enumerate(STEPS, start=1):
        outcomes.append((label, run_step(label, script, phase, i, len(STEPS))))

    print("\n" + "#" * 78)
    print("DOWNLOAD SUMMARY")
    print("#" * 78)
    for label, outcome in outcomes:
        print(f"  {label:<24} {outcome}")
    print("\nManifest:   ", config.MANIFEST_CSV)
    print("Sources:    ", config.DATA_SOURCES_JSON)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
