"""Verify the catalogue and both supported T1 BIPV input modes."""
import argparse
import csv
import gzip
import hashlib
import json
from math import fsum, isclose
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from spinedb_api import DatabaseMapping, export_data


ROOT = Path(__file__).resolve().parents[1]
T2 = ROOT / "T2"
PROFILE = T2 / "results/profiles/bipv_ZG_POS1_J_aSi.csv"
BASELINE = "2a1bc28be3ef0a8c041257ba19c7c05920689cb8"
CASES = {"no_vehicles", "uncontrolled", "smart_charging", "v2g"}
BIPV_INPUT = "bipv_ZG_POS1_J_selected.csv"


def run(*args, cwd=ROOT, capture=False, check=True):
    return subprocess.run(args, cwd=cwd, check=check, text=True, encoding="utf-8",
                          capture_output=capture, env=os.environ | {
                              "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1",
                          })


def rows(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def check_catalogue():
    run(sys.executable, "verify_profiles.py", cwd=T2)
    run(sys.executable, "-m", "spinetoolbox", "--execute-only", ".", cwd=T2)
    output = T2 / "spine_results"
    run(sys.executable, "verify_profiles.py", "--output", str(output), cwd=T2)
    source = T2 / "results"
    relative = lambda root: {path.relative_to(root) for path in root.rglob("*") if path.is_file()}
    if relative(source) != relative(output):
        raise ValueError("The workflow produced a different output inventory")
    max_delta = 0.0
    rounded_fields = 0
    # Math libraries on a different CPU can round the final exported decimal differently.
    for path in sorted(relative(source)):
        if path.suffix != ".csv" or path.name == "metadata.csv":
            continue
        for expected, observed in zip(rows(source / path), rows(output / path), strict=True):
            if tuple(expected) != tuple(observed):
                raise ValueError(f"CSV fields differ: {path}")
            for field, a in expected.items():
                b = observed[field]
                if a == b:
                    continue
                try:
                    delta = abs(float(a) - float(b))
                except (TypeError, ValueError):
                    raise ValueError(f"CSV field {field} differs in {path}: {a!r} vs {b!r}") from None
                if not delta <= 5e-8:
                    raise ValueError(f"CSV field {field} differs in {path}: {a!r} vs {b!r}")
                max_delta = max(max_delta, delta)
                rounded_fields += 1
    print(f"Regenerated CSVs: {rounded_fields} rounding differences; maximum absolute delta {max_delta:.3g}.")
    print("T2 catalogue verified.", flush=True)


def check_sources():
    for entry in rows(ROOT / "T1/metadata.csv"):
        path = ROOT / "T1" / entry["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"T1 file checksum differs: {entry['file']}")
    if (ROOT / "T1/data/pvgis_zagreb_tmy.json.gz").read_bytes() != (T2 / "data/tmy/ZG.json.gz").read_bytes():
        raise ValueError("T1 and T2 use different Zagreb TMY archives")
    with gzip.open(ROOT / "T1/data/pvgis_zagreb_south_tmy.json.gz", "rt") as original:
        with gzip.open(T2 / "data/pvgis_matched/ZG_J.json.gz", "rt") as matched:
            if json.load(original)["outputs"]["hourly"] != json.load(matched)["outputs"]["hourly"]:
                raise ValueError("The hourly south-facing PVGIS reference differs")

    base_cfg = json.loads(run("git", "show", f"{BASELINE}:T1/config.json", capture=True).stdout)
    cfg = json.loads((ROOT / "T1/config.json").read_bytes())
    if cfg.pop("bipv_source") != "t2" or cfg != base_cfg:
        raise ValueError("The configuration must differ from the original T1 only by the BIPV source")
    run("git", "diff", "--exit-code", BASELINE, "--", "T1/scripts/solve_model.jl",
        "T1/scripts/run_solver.py", "T1/scripts/export_results.py", "T1/julia")


def check_guards(t1, generated, source):
    file = generated / BIPV_INPUT
    original = file.read_bytes()
    lines = original.splitlines(keepends=True)
    command = (sys.executable, "scripts/validate_profile.py", str(generated))
    for label, replacement, expected in (
        ("duplicate header", lines[0].strip() + b",bipv_kwh_m2\n" + b"".join(lines[1:]), "Unexpected columns"),
        ("missing hour", b"".join(lines[:-1]), "zip() argument"),
        ("changed energy", lines[0] + lines[1].split(b",")[0] + b",1.0\n" + b"".join(lines[2:]),
         f"Imported {source} BIPV differs from its source"),
    ):
        try:
            file.write_bytes(replacement)
            failed = run(*command, cwd=t1, capture=True, check=False)
            if failed.returncode == 0 or expected not in (failed.stdout + failed.stderr):
                raise ValueError(f"T1 did not reject {label}: {failed.stderr}")
        finally:
            file.write_bytes(original)


def check_dispatch(t1, source, expected_total):
    status_file, = (t1 / ".spinetoolbox/items/spineopt_and_highs/output").glob("*/solver_status.json")
    status = json.loads(status_file.read_bytes())
    if set(status) != CASES or any(value["status"] != "OPTIMAL" for value in status.values()):
        raise ValueError(f"{source} did not reach four optimal results")
    scenarios = rows(t1 / "results/annual_comparison.csv")
    if len(scenarios) != 4 or {row["case"] for row in scenarios} != CASES:
        raise ValueError(f"{source} is missing results for a scenario")
    if sum(float(row["departure_checks"]) for row in scenarios) != 3915:
        raise ValueError(f"{source} has an unexpected number of departure checks")
    for row in scenarios:
        annual_bipv = float(row["bipv_used_kwh"]) + float(row["bipv_curtailed_kwh"])
        if not isclose(annual_bipv, expected_total, rel_tol=0, abs_tol=1e-5):
            raise ValueError(f"{source} annual generation differs in {row['case']}")
        if not isclose(float(row["total_cost_eur"]), status[row["case"]]["objective_eur"],
                       rel_tol=0, abs_tol=1e-4):
            raise ValueError(f"{source} cost differs from the solver objective in {row['case']}")
    if source == "demo":
        baseline = run("git", "show", f"{BASELINE}:T1/results/annual_comparison.csv", capture=True).stdout
        reference = list(csv.DictReader(baseline.splitlines()))
    else:
        reference = rows(ROOT / "T1/results/annual_comparison.csv")
    expected = {row["case"]: row for row in reference}
    for row in scenarios:
        for field in ("total_cost_eur", "bipv_used_kwh", "grid_kwh"):
            if not isclose(float(row[field]), float(expected[row["case"]][field]), rel_tol=0, abs_tol=1e-4):
                raise ValueError(f"{source} {field} differs from the reference in {row['case']}")
    print(f"{source}: four optimal scenarios, 35,040 hourly balances and 3,915 departures.", flush=True)


def check_integration(source, solve):
    check_sources()
    with TemporaryDirectory(prefix="t1-t2-") as directory:
        root = Path(directory)
        t1 = root / "T1"
        shutil.copytree(ROOT / "T1", t1, ignore=shutil.ignore_patterns("items", "local", "__pycache__"))
        for name in ("README.md", ".gitignore", ".gitattributes"):
            shutil.copyfile(ROOT / name, root / name)
        config = t1 / "config.json"
        cfg = json.loads(config.read_bytes())
        cfg["bipv_source"] = source
        if source != "t2":
            config.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        else:
            profile = root / "T2" / PROFILE.relative_to(T2)
            profile.parent.mkdir(parents=True)
            shutil.copyfile(PROFILE, profile)

        if solve:
            run(sys.executable, "publish_results.py", cwd=t1)
        else:
            run(sys.executable, "publish_results.py", "--prepare", cwd=t1)
            run(sys.executable, "-m", "spinetoolbox", "--execute-only", str(t1), "--select",
                "Inputs", "Hourly profiles", "Import profiles", "Hourly data", "Build input database", cwd=t1)
        selected, = (t1 / ".spinetoolbox/items/hourly_profiles/output").glob(f"*/{BIPV_INPUT}")
        run(sys.executable, "scripts/validate_profile.py", str(selected.parent), cwd=t1)
        check_guards(t1, selected.parent, source)
        selected_rows = rows(selected)
        if source == "t2":
            reference = rows(PROFILE)
            if any(row["hour_cet"] != ref["hour_cet"] or float(row["bipv_kwh_m2"]) != float(ref["bipv_kwh_m2"])
                   for row, ref in zip(selected_rows, reference, strict=True)):
                raise ValueError("The generated T1 input differs from the T2 profile")
        generated, = (t1 / ".spinetoolbox/items/build_input_database/output").glob("*/inputs.sqlite")
        with sqlite3.connect(generated) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("The T1 input database failed its integrity check")
        with DatabaseMapping("sqlite:///" + generated.as_posix()) as db:
            series, = [value for cls, names, name, value, alternative in export_data(db)["parameter_values"]
                       if cls == "unit__to_node" and list(names) == ["bipv", "building"]
                       and name == "capacity_per_unit" and alternative == "Base"]
        expected = [float(row["bipv_kwh_m2"]) * cfg["glazing_m2"] for row in selected_rows]
        if [str(i) for i in series.indexes] != [row["hour_cet"] for row in selected_rows]:
            raise ValueError("The SQLite calendar differs from the selected profile")
        if not all(isclose(float(a), b, rel_tol=0, abs_tol=1e-10)
                   for a, b in zip(series.values, expected, strict=True)):
            raise ValueError("The SQLite BIPV capacity differs from the selected profile")
        print(f"{source}: all 8,760 BIPV hours imported; {fsum(expected):.2f} kWh of annual availability.")
        if solve:
            check_dispatch(t1, source, fsum(expected))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("demo", "t2"), default="t2")
    parser.add_argument("--catalogue", action="store_true", help="Also reproduce the T2 catalogue.")
    parser.add_argument("--solve", action="store_true", help="Solve and verify all four T1 scenarios.")
    args = parser.parse_args()
    if args.catalogue:
        check_catalogue()
    check_integration(args.source, args.solve)
