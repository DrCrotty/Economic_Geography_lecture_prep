"""
run_all.py
----------
Master script to run the full Texas employment clustering analysis pipeline.

Usage:
    python run_all.py --api-key YOUR_CENSUS_API_KEY [--skip-download] [--skip-acs]

Steps:
    1. Download LODES WAC + OD data for Texas (census.gov)
    2. Download Census TIGER block + tract shapefiles
    3. Download ACS 5-Year demographic data (requires Census API key)
    4. Process and join all data, generate dot-density sample points
    5. Build dot-density employment map  → output/tx_dot_density_employment.html
    6. Build commute connection map      → output/tx_commute_connection_map.html
"""

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent / "scripts"


def run_script(script: str, extra_args: list[str] = None) -> None:
    """Run a Python script in a subprocess, propagating errors."""
    cmd = [sys.executable, str(SCRIPTS_DIR / script)] + (extra_args or [])
    print(f"\n{'='*60}")
    print(f"Running: {script}")
    print("=" * 60)
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        print(f"\n[ERROR] {script} exited with code {result.returncode}.")
        sys.exit(result.returncode)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the full Texas employment clustering analysis pipeline."
    )
    parser.add_argument(
        "--api-key",
        required=True,
        help="Census Bureau API key. Sign up at: https://api.census.gov/data/key_signup.html",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Skip LODES + TIGER downloads (use existing files in data/).",
    )
    parser.add_argument(
        "--skip-acs",
        action="store_true",
        help="Skip ACS download (use existing tx_acs_tracts.csv in data/).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    if not args.skip_download:
        run_script("01_download_lodes.py")
    else:
        print("[skip] LODES + TIGER download (--skip-download)")

    if not args.skip_acs:
        run_script("02_download_acs.py", ["--api-key", args.api_key])
    else:
        print("[skip] ACS download (--skip-acs)")

    run_script("03_process_data.py")
    run_script("04_dot_density_map.py")
    run_script("05_connection_map.py")

    print("\n" + "=" * 60)
    print("Pipeline complete!  Output files:")
    output_dir = Path(__file__).resolve().parent / "output"
    for f in sorted(output_dir.glob("*.html")):
        print(f"  {f.name}")
    print("=" * 60)
