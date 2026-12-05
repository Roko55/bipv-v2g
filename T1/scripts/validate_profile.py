"""Check T1's generated hourly profiles against its configuration and PVGIS input."""

import argparse
import json
from pathlib import Path

from profiles import INPUT_FILES, WEATHER_FILE, rows, validate_profile


def read_profiles(directory):
    profile = None
    for field, filename in INPUT_FILES.items():
        series = rows(directory / filename)
        if any(row.keys() != {"hour_cet", field} for row in series):
            raise ValueError(f"Unexpected columns in {filename}.")
        if profile is None:
            profile = [{"hour_cet": row["hour_cet"]} for row in series]
        for target, row in zip(profile, series, strict=True):
            if target["hour_cet"] != row["hour_cet"]:
                raise ValueError(f"Unexpected timestamp in {filename}: {row['hour_cet']}")
            target[field] = row[field]
    return profile


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profiles_directory", type=Path)
    args = parser.parse_args()
    config = json.loads((root / "config.json").read_bytes())
    validate_profile(read_profiles(args.profiles_directory), config, weather_path=root / "data" / WEATHER_FILE)
    print("Validated 8,760 CET hours, column units, populated values and annual demand and BIPV totals.")
