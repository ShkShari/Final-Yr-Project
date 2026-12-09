"""
Waterlogging Detection and Prediction in Mumbai City — main entry point.

    python main.py                    # download data (current pipeline) + show status
    python main.py --status-only      # just show what data exists right now
    python main.py --refresh-sources  # re-write data/data_sources.json

Later phases add preprocessing / training / evaluation / maps to this file;
each stage is only listed here once its code really exists.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[0]))

from src import config, registry  # noqa: E402


def print_status() -> None:
    """Show an honest picture of what data has been collected so far."""
    config.ensure_directories()
    manifest = registry.Manifest()

    print("=" * 78)
    print("DATA STATUS")
    print("=" * 78)
    df = manifest.read()
    if df.empty:
        print("  No downloads recorded yet. Run:  python scripts/download_all_data.py")
    else:
        print(f"  manifest rows: {len(df)}  ->  {config.MANIFEST_CSV}")
        registry.print_manifest_summary()

    print("\n" + "-" * 78)
    print("SOURCE REGISTRY (honest statuses)")
    print("-" * 78)
    sources = registry.load_data_sources()["sources"]
    width = max(len(s["key"]) for s in sources)
    for s in sources:
        print(f"  {s['key']:<{width}}  {s['status']:<22}  {s['dataset']}")
    print("\nFull metadata:", config.DATA_SOURCES_JSON)


def run_downloads() -> int:
    script = config.PROJECT_ROOT / "scripts" / "download_all_data.py"
    return subprocess.run([sys.executable, str(script)], check=False).returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=config.PROJECT_NAME)
    ap.add_argument("--status-only", action="store_true", help="only print data status")
    ap.add_argument("--refresh-sources", action="store_true",
                    help="rewrite data/data_sources.json from src/registry.py")
    args = ap.parse_args(argv)

    config.ensure_directories()

    if args.refresh_sources:
        registry.write_data_sources(refresh=True)
        print(f"refreshed {config.DATA_SOURCES_JSON}")

    if args.status_only:
        print_status()
        return 0

    code = run_downloads()
    print_status()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
