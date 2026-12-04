"""Run T1 and collect its validated results and source checksums."""

import csv
from datetime import date
import hashlib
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
        "European Commission JRC PVGIS 5.3 typical meteorological year, SARAH3, Zagreb",
        "https://re.jrc.ec.europa.eu/api/v5_3/tmy?lat=45.8150&lon=15.9819&outputformat=json",
    ),
    (
        "data/spineopt_template.json",
        "Official SpineOpt 1.1.1 template",
        "https://github.com/spine-tools/SpineOpt.jl/blob/v1.1.1/templates/spineopt_template.json",
    ),
)


def publish(archive):
    artifacts = [archive / filename for filename in RESULTS]
    for path in artifacts:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Incomplete output archive: {path.name}")
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    for path in artifacts:
        shutil.copyfile(path, output / path.name)

    model_files = [WORKFLOW / "project.json", *sorted((WORKFLOW / "specifications/Tool").glob("*.json"))]
    model_files.extend(sorted((ROOT / "scripts").glob("*.py")))
    model_files.extend(sorted((ROOT / "scripts").glob("*.jl")))
    model_files.extend(ROOT / name for name in (
        "julia/Project.toml", "julia/Manifest.toml", "julia/setup-wsl.sh", "publish_results.py",
    ))
    entries = [*METADATA]
    entries.extend((path.relative_to(ROOT).as_posix(), "T1 model source or runtime lock", "") for path in model_files)
    entries.append(("WORKFLOW.md", "T1 workflow and data documentation", ""))
    entries.extend(
        (path.relative_to(ROOT).as_posix(), "SpineOpt 1.1.1 license notice", "https://github.com/spine-tools/SpineOpt.jl/tree/v1.1.1")
        for path in sorted((ROOT / "data/licenses").iterdir())
    )
    entries.extend((f"results/{name}", "T1 Spine Toolbox: Validate and export", "") for name in RESULTS)
    digests = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name, _, _ in entries}
    version = hashlib.sha256("".join(digests[path.relative_to(ROOT).as_posix()] for path in model_files).encode()).hexdigest()
    recorded_date = date.today().isoformat()
    with (ROOT / "metadata.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("file", "source", "url", "recorded_date", "script_version", "sha256"))
        for name, source, url in entries:
            writer.writerow((name, source, url, recorded_date, f"sha256:{version}", digests[name]))


def main():
    archives = WORKFLOW / "items/validate_and_export/output"
    previous = set(archives.glob("*/annual_comparison.csv"))
    subprocess.run(
        [sys.executable, "-m", "spinetoolbox", "--execute-only", str(ROOT)],
        check=True,
        env=os.environ | {"PYTHONUTF8": "1"},
    )
    new_archives = set(archives.glob("*/annual_comparison.csv")) - previous
    if len(new_archives) != 1:
        raise RuntimeError("Expected one new T1 output archive.")
    publish(new_archives.pop().parent)


if __name__ == "__main__":
    main()
