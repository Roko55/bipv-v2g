"""Run T1 and collect its validated results and source checksums."""

import argparse
import csv
from datetime import date
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
WORKFLOW = ROOT / ".spinetoolbox"
RESULTS = (
    "annual_comparison.csv",
    "monthly_peaks.csv",
    "hourly_results.csv",
    "vehicle_states.csv",
    "winter_workday.png",
    "summer_workday.png",
)
METADATA = (
    (
        "config.json",
        "Synthetic Zagreb office, PVGIS weather and 2025 Croatian network tariff assumptions",
        "https://www.hep.hr/ods/UserDocsImages/dokumenti/NTS01012025/poduzetnistvo_NTS_01012025.pdf",
    ),
    (
        "data/pvgis_zagreb_tmy.json.gz",
        "European Commission JRC PVGIS 5.3 typical meteorological year, SARAH3, Zagreb; source for month selection",
        "https://re.jrc.ec.europa.eu/api/v5_3/tmy?lat=45.8150&lon=15.9819&outputformat=json",
    ),
    (
        "data/pvgis_zagreb_south_tmy.json.gz",
        "JRC PVGIS 5.3 SARAH3 hourly irradiance on a south-facing vertical plane; months selected from the Zagreb TMY",
        "https://re.jrc.ec.europa.eu/api/v5_3/seriescalc?lat=45.8150&lon=15.9819&raddatabase=PVGIS-SARAH3&usehorizon=1&outputformat=json&components=1&pvcalculation=0&angle=90&aspect=0&startyear=2005&endyear=2019",
    ),
    (
        "data/spineopt_template.json",
        "Official SpineOpt 1.1.1 template",
        "https://github.com/spine-tools/SpineOpt.jl/blob/v1.1.1/templates/spineopt_template.json",
    ),
)


def publish(archive, annual_csv):
    artifacts = [annual_csv, *(archive / filename for filename in RESULTS[1:])]
    for path in artifacts:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Incomplete output archive: {path.name}")
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    for path in artifacts:
        shutil.copyfile(path, output / path.name)

    model_files = [WORKFLOW / "project.json", *sorted((WORKFLOW / "specifications").glob("*/*.json"))]
    model_files.extend(sorted((ROOT / "scripts").glob("*.py")))
    model_files.extend(sorted((ROOT / "scripts").glob("*.jl")))
    model_files.extend(ROOT / name for name in (
        "julia/Project.toml", "julia/Manifest.toml", "julia/setup-wsl.sh", "publish_results.py",
    ))
    entries = [*METADATA]
    if json.loads((ROOT / "config.json").read_bytes()).get("bipv_source", "demo") == "t2":
        entries.append(("../T2/results/profiles/bipv_ZG_POS1_J_aSi.csv", "Selected hourly T2 BIPV profile", ""))
    entries.extend((path.relative_to(ROOT).as_posix(), "T1 model source or runtime lock", "") for path in model_files)
    entries.append(("WORKFLOW.md", "T1 workflow and data documentation", ""))
    entries.extend(
        (f"../{name}", "Repository documentation or Git configuration", "")
        for name in ("README.md", ".gitignore", ".gitattributes")
    )
    entries.extend(
        (path.relative_to(ROOT).as_posix(), "SpineOpt 1.1.1 license notice", "https://github.com/spine-tools/SpineOpt.jl/tree/v1.1.1")
        for path in sorted((ROOT / "data/licenses").iterdir())
    )
    entries.append((f"results/{RESULTS[0]}", "T1 Spine Toolbox: Export annual comparison", ""))
    entries.extend((f"results/{name}", "T1 Spine Toolbox: Validate results", "") for name in RESULTS[1:])
    comparison = "results/bipv_source_comparison.csv"
    if (ROOT / comparison).is_file():
        entries.append((comparison, "Reference comparison of the original T1 demo and the T2 profile",
                        "https://github.com/Roko55/bipv-v2g/releases/tag/t1"))
    digests = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name, _, _ in entries}
    version = hashlib.sha256("".join(digests[path.relative_to(ROOT).as_posix()] for path in model_files).encode()).hexdigest()
    recorded_date = date.today().isoformat()
    with (ROOT / "metadata.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("file", "source", "url", "recorded_date", "script_version", "sha256"))
        for name, source, url in entries:
            writer.writerow((name, source, url, recorded_date, f"sha256:{version}", digests[name]))


def prepare_stores():
    local = WORKFLOW / "local"
    local.mkdir(exist_ok=True)
    for filename in ("hourly.sqlite", "annual.sqlite"):
        (local / filename).touch(exist_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Prepare the local Data Stores for the Toolbox GUI.")
    args = parser.parse_args()
    prepare_stores()
    if args.prepare:
        return
    details = WORKFLOW / "items/validate_results/output"
    annual = WORKFLOW / "items/export_annual_comparison/output"
    previous_details = set(details.glob("*/hourly_results.csv"))
    previous_annual = set(annual.rglob("annual_comparison.csv"))
    subprocess.run(
        [sys.executable, "-m", "spinetoolbox", "--execute-only", str(ROOT)],
        check=True,
        env=os.environ | {"PYTHONUTF8": "1"},
    )
    new_details = set(details.glob("*/hourly_results.csv")) - previous_details
    new_annual = set(annual.rglob("annual_comparison.csv")) - previous_annual
    if len(new_details) != 1 or len(new_annual) != 1:
        raise RuntimeError("Expected one new detail archive and one annual export.")
    publish(new_details.pop().parent, new_annual.pop())


if __name__ == "__main__":
    main()
