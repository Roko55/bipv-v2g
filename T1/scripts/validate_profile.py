"""Check T1's generated hourly CSV against its configuration and PVGIS input."""

import argparse
import json
from pathlib import Path

from profiles import rows, validate_profile


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    args = parser.parse_args()
    config = json.loads((root / "config.json").read_bytes())
    validate_profile(rows(args.profile), config, weather_path=root / "data/pvgis_zagreb_tmy.json.gz")
    print("Validated 8,760 CET hours, column units, populated values and annual demand and BIPV totals.")
