"""Verify the complete T2 exports and the matched PVGIS radiation benchmark."""

import argparse
import csv
from datetime import date, datetime, timedelta
import gzip
import hashlib
import json
import math
from pathlib import Path

from fetch_pvgis import AZIMUTH_PVGIS, ROOT, sites


ORIGIN = datetime(2025, 1, 1)
CALENDAR = [ORIGIN + timedelta(hours=hour) for hour in range(8760)]
COLUMNS = ["hour_cet", "bipv_kwh_m2", "poa_w_m2"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def modeled_energy(poa, ambient, parameters):
    noct, eta, coefficient, loss = parameters
    relative_efficiency = 1 + coefficient * (ambient + (noct - 20) * poa / 800 - 25)
    return poa * eta * relative_efficiency * (1 - loss) / 1000


def verify_profile(path, metrics, night, weather, parameters):
    with path.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        require(reader.fieldnames == COLUMNS, f"{path.name}: wrong columns or order")
        rows = list(reader)
    require(len(rows) == len(CALENDAR), f"{path.name}: expected 8,760 hours")
    energy, poa = [], []
    for row, hour, dark, meteo in zip(rows, CALENDAR, night, weather):
        require(row["hour_cet"] == hour.isoformat(), f"{path.name}: clock mismatch at {hour}")
        generation, sun = float(row["bipv_kwh_m2"]), float(row["poa_w_m2"])
        require(all(math.isfinite(value) and value >= 0 for value in (generation, sun)),
                f"{path.name}: negative or nonfinite entry")
        require(not dark or (generation == 0 and sun == 0), f"{path.name}: nonzero output in a dark hour")
        require(abs(generation - modeled_energy(sun, meteo["T2m"], parameters)) <= 1e-9,
                f"{path.name}: energy conversion differs at {hour}")
        energy.append(generation)
        poa.append(sun)
    annual = math.fsum(energy)
    winter = math.fsum(value for value, date in zip(energy, CALENDAR) if date.month in (12, 1, 2))
    summer = math.fsum(value for value, date in zip(energy, CALENDAR) if date.month in (6, 7, 8))
    values = {"annual_kwh_m2": annual, "winter_djf_kwh_m2": winter, "summer_jja_kwh_m2": summer,
              "winter_summer_ratio": winter / summer, "annual_poa_tmy_kwh_m2": math.fsum(poa) / 1000}
    for field, value in values.items():
        require(math.isclose(float(metrics[field]), value, rel_tol=0, abs_tol=0.000005),
                f"{path.name}: published {field} differs from profile")
    return energy, poa


def json_gzip(path):
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return json.load(file)


def verify_benchmark(document, study, source):
    path = ROOT / document["snapshot"]
    require(hashlib.sha256(path.read_bytes()).hexdigest() == document["sha256"], f"{path.name}: SHA mismatch")
    payload = json_gzip(path)
    rows = payload["outputs"]["hourly"]
    weather = source["outputs"]["tmy_hourly"]
    require(len(rows) == len(CALENDAR), f"{path.name}: expected 8,760 PVGIS rows")
    require([row["time"][:11] for row in rows] == [row["time(UTC)"][:11] for row in weather],
            f"{path.name}: PVGIS selected years, months, or UTC hours differ")
    require(payload["outputs"]["months_selected"] == source["outputs"]["months_selected"],
            f"{path.name}: PVGIS selected month metadata differ")
    inputs = payload["inputs"]
    for key in ("latitude", "longitude"):
        require(inputs["location"][key] == source["inputs"]["location"][key], f"{path.name}: different {key}")
    for key in ("radiation_db", "use_horizon"):
        require(inputs["meteo_data"][key] == source["inputs"]["meteo_data"][key], f"{path.name}: different {key}")
    mounting = inputs["mounting_system"]["fixed"]
    require(float(study["tilt_deg"]) == mounting["slope"]["value"], f"{path.name}: PVGIS tilt differs")
    difference = (mounting["azimuth"]["value"] + 180 - float(study["azimuth_deg_north"]) + 180) % 360 - 180
    require(abs(difference) <= 1, f"{path.name}: PVGIS azimuth differs")
    reference_hours = [sum(row[key] for key in ["Gb(i)", "Gd(i)", "Gr(i)"]) for row in rows]
    reference = math.fsum(reference_hours) / 1000
    require(reference > 0, f"{path.name}: missing PVGIS reference irradiation")
    error = 100 * (float(study["annual_poa_tmy_kwh_m2"]) / reference - 1)
    require(abs(error) < 10, f"{path.name}: matched PVGIS difference {error:.2f}% exceeds threshold")
    return error, reference_hours


def verify_longterm(document, studies, published, source):
    path = ROOT / document["snapshot"]
    require(hashlib.sha256(path.read_bytes()).hexdigest() == document["sha256"], f"{path.name}: SHA mismatch")
    payload = json_gzip(path)
    inputs = payload["inputs"]
    for key in ("latitude", "longitude"):
        require(inputs["location"][key] == source["inputs"]["location"][key], f"{path.name}: different {key}")
    for key in ("radiation_db", "use_horizon", "year_min", "year_max"):
        require(inputs["meteo_data"][key] == source["inputs"]["meteo_data"][key], f"{path.name}: different {key}")
    mounting = inputs["mounting_system"]["fixed"]
    study = studies[0]
    require(float(study["tilt_deg"]) == mounting["slope"]["value"], f"{path.name}: PVGIS tilt differs")
    pvlib_azimuth = float(study["azimuth_deg_north"])
    difference = (mounting["azimuth"]["value"] - pvlib_azimuth) % 360 - 180
    require(abs(difference) <= 1, f"{path.name}: PVGIS azimuth differs")
    reference = payload["outputs"]["totals"]["fixed"]["H(i)_y"]
    require(math.isfinite(reference) and reference > 0, f"{path.name}: invalid PVGIS annual irradiation")
    modelled = float(study["annual_poa_tmy_kwh_m2"])
    error = 100 * (modelled / reference - 1)
    reported = [(row, "poa_difference_pct") for row in studies] + [(published, "longterm_difference_pct")]
    for record, difference_field in reported:
        require(math.isclose(float(record["pvgis_longterm_poa_kwh_m2"]), reference, rel_tol=0, abs_tol=1e-6)
                and math.isclose(float(record[difference_field]), error, rel_tol=0, abs_tol=1e-6),
                f"{path.name}: published long-term PVGIS comparison does not reproduce")
    return error


def verify_metadata(output):
    with (output / "metadata.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    paths = {row["file"] for row in rows}
    require(len(paths) == len(rows), "Duplicate paths in metadata")
    catalogue = {f"results/{file.relative_to(output).as_posix()}"
                 for file in output.rglob("*") if file.is_file()}
    require({path for path in paths if path.startswith("results/")} == catalogue,
            "The metadata inventory differs from the catalogue")
    input_files = {file.relative_to(ROOT).as_posix() for file in (ROOT / "data").rglob("*") if file.is_file()}
    require(input_files <= paths, "Missing input files in metadata")
    versions = {row["script_version"] for row in rows}
    require(len(versions) == 1 and next(iter(versions)).startswith("sha256:"), "Missing script version")
    for row in rows:
        name, digest = row["file"], row["sha256"]
        date.fromisoformat(row["date"])
        if name == "results/metadata.csv":
            require(digest == "", "The metadata entry must omit its own checksum")
            continue
        is_output = name.startswith("results/")
        base = output.resolve() if is_output else ROOT
        file = (base / (name.removeprefix("results/") if is_output else name)).resolve()
        require(file.is_relative_to(base) and file.is_file(), f"Invalid metadata path: {name}")
        require(hashlib.sha256(file.read_bytes()).hexdigest() == digest, f"Metadata SHA mismatch: {name}")
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    with (args.output / "annual_and_seasonal_yield.csv").open(newline="", encoding="utf-8") as file:
        results = list(csv.DictReader(file))
    with (args.output / "pvgis_validation.csv").open(newline="", encoding="utf-8") as file:
        published_errors = {(row["site"], row["orientation"]): row for row in csv.DictReader(file)}
    with (ROOT / "glazing.csv").open(newline="", encoding="utf-8") as file:
        order = ["noct_c", "eta_stc", "temp_coefficient_per_c", "system_loss_fraction"]
        technologies = {row["technology"]: [float(row[key]) for key in order] for row in csv.DictReader(file)}
    manifest = json.loads((ROOT / "data" / "manifest_matched.json").read_bytes())
    matched = {(row["site"], row["plane"]): row for row in manifest}
    longterm_manifest = json.loads((ROOT / "data" / "manifest_benchmarks.json").read_bytes())
    longterm = {(row["site"], row["plane"]): row for row in longterm_manifest}
    tmy_manifest = json.loads((ROOT / "data" / "manifest_tmy.json").read_bytes())
    weather = {row["site"]: row for row in tmy_manifest}
    configured = {(site["site"], plane) for site in sites() for plane in [*AZIMUTH_PVGIS, "roof"]}
    require(set(matched) == configured == set(published_errors), "Missing or unexpected matched PVGIS case")
    require(len(longterm_manifest) == len(configured) and set(longterm) == configured,
            "Missing, duplicate or unexpected long-term PVGIS case")
    actual_profiles = {file.name for file in (args.output / "profiles").glob("bipv_*.csv")}
    require(len(results) == 63 and len(actual_profiles) == 63, "Expected 56 glazing and seven roof profiles")
    summaries = {(row["site"], row["orientation"], row["technology"]): row for row in results}
    require(len(summaries) == len(results), "Duplicate scenario")
    errors = []
    energy_errors = []
    longterm_errors = []
    expected_profiles = set()
    for site in sites():
        code = site["site"]
        path = ROOT / weather[code]["snapshot"]
        require(hashlib.sha256(path.read_bytes()).hexdigest() == weather[code]["sha256"], f"{code}: TMY SHA mismatch")
        source = json_gzip(path)
        raw = source["outputs"]["tmy_hourly"]
        shifted = [raw[-1], *raw[:-1]]
        night = [row["G(h)"] == 0 and row["Gb(n)"] == 0 and row["Gd(h)"] == 0 for row in shifted]
        for plane in [*AZIMUTH_PVGIS, "roof"]:
            variants = ("cSiRoof",) if plane == "roof" else ("aSi", "OPV")
            key = (code, plane)
            error, reference_hours = verify_benchmark(matched[key], summaries[(*key, variants[0])], source)
            require(math.isclose(error, float(published_errors[key]["matched_difference_pct"]), abs_tol=1e-6),
                    f"{code} {plane}: published PVGIS difference does not reproduce")
            errors.append(abs(error))
            longterm_errors.append(abs(verify_longterm(longterm[key], [summaries[(*key, v)] for v in variants],
                                                       published_errors[key], source)))
            local = []
            for technology in variants:
                row = summaries[(code, plane, technology)]
                parameters = technologies[technology]
                filename = f"bipv_{code}_POS1_{plane}_{technology}.csv"
                expected_profiles.add(filename)
                require(row["profile"] == f"profiles/{filename}", f"{filename}: wrong path in summary")
                local.append(verify_profile(args.output / "profiles" / filename, row, night, shifted, parameters))
                reference_energy = math.fsum(modeled_energy(power, hour["T2m"], parameters)
                                             for power, hour in zip(reference_hours, raw))
                energy_error = 100 * (float(row["annual_kwh_m2"]) / reference_energy - 1)
                require(abs(energy_error) < 10, f"{filename}: matched electrical yield difference exceeds 10%")
                require(abs(reference_energy - float(row["pvgis_matched_derived_kwh_m2"])) < 1e-6,
                        f"{filename}: published matched PVGIS energy does not reproduce")
                require(abs(energy_error - float(row["pvgis_matched_derived_difference_pct"])) < 1e-6,
                        f"{filename}: published matched PVGIS energy difference does not reproduce")
                energy_errors.append(abs(energy_error))
            if len(local) == 2:
                require(local[0][1] == local[1][1], f"{code} {plane}: geometry differs between glazing variants")
    require(actual_profiles == expected_profiles, "Unexpected profile names")
    files = verify_metadata(args.output)
    print(f"PASS: 63 profiles, 8,760 hours each, 35 matched PVGIS cases. "
          f"Max |difference| {max(errors):.2f}% irradiation / {max(energy_errors):.2f}% modelled generation. "
          f"Long-term PVGIS irradiation: {max(longterm_errors):.2f}%. Verified {files} metadata entries.")


if __name__ == "__main__":
    main()
