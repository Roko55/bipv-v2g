"""Publish selected artifacts from the same complete Spine Toolbox run."""

import argparse
import csv
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ITEMS = ROOT / "T1/.spinetoolbox/items"
PUBLIC_RESULTS = ("annual_comparison.csv", "winter_workday.png", "summer_workday.png")
METADATA = (
    (
        "T1/config.json",
        "Synthetic Zagreb office, PVGIS weather and 2025 Croatian network tariff assumptions",
        "https://www.hep.hr/ods/UserDocsImages/dokumenti/NTS01012025/poduzetnistvo_NTS_01012025.pdf",
    ),
    (
        "T1/data/pvgis_zagreb_tmy.json.gz",
        "European Commission JRC PVGIS 5.3 typical meteorological year, SARAH3, Zagreb",
        "https://re.jrc.ec.europa.eu/api/v5_3/tmy?lat=45.8150&lon=15.9819&outputformat=json",
    ),
    (
        "T1/data/spineopt_template.json",
        "Official SpineOpt 1.1.1 template",
        "https://github.com/spine-tools/SpineOpt.jl/blob/v1.1.1/templates/spineopt_template.json",
    ),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Run the full T1 project before publishing the artifacts.")
    args = parser.parse_args()
    archives = ITEMS / "validate_and_export/output"
    previous = set(archives.glob("*/annual_comparison.csv"))
    if args.run:
        subprocess.run(
            [sys.executable, "-m", "spinetoolbox", "--execute-only", str(ROOT / "T1")],
            check=True,
            env=os.environ | {"PYTHONUTF8": "1"},
        )
    candidates = set(archives.glob("*/annual_comparison.csv"))
    if args.run:
        candidates -= previous
    latest = max((path.parent for path in candidates), default=None)
    if latest is None:
        raise FileNotFoundError("Run the T1 project to generate the output archive.")
    artifacts = [latest / filename for filename in PUBLIC_RESULTS]
    for path in artifacts:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Incomplete output archive: {path.name}")
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    for path in artifacts:
        shutil.copyfile(path, output / path.name)

    workflow = ROOT / "T1/.spinetoolbox"
    model_files = [workflow / "project.json", *sorted((workflow / "specifications/Tool").glob("*.json"))]
    model_files.extend(sorted((ROOT / "T1/scripts").glob("*.py")))
    model_files.extend(sorted((ROOT / "T1/scripts").glob("*.jl")))
    model_files.append(ROOT / "T1/julia/Manifest.toml")
    entries = [*METADATA]
    entries.extend((path.relative_to(ROOT).as_posix(), "T1 model source or runtime lock", "") for path in model_files)
    entries.extend((f"results/{name}", "T1 Spine Toolbox: Validate and export", "") for name in PUBLIC_RESULTS)
    with (ROOT / "metadata.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("file", "source", "url", "sha256"))
        for name, source, url in entries:
            writer.writerow((name, source, url, hashlib.sha256((ROOT / name).read_bytes()).hexdigest()))


if __name__ == "__main__":
    main()
