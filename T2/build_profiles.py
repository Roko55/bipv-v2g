"""Reproduce the T2 production catalogue completely offline."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pvlib

from fetch_pvgis import DATABASE, ROOT, sites


ORIENTATIONS = {"J": 180, "I": 90, "Z": 270, "S": 0}
CALENDAR = pd.date_range("2025-01-01", periods=8760, freq="h")
HOUR_CET = CALENDAR.strftime("%Y-%m-%dT%H:%M:%S")
ALBEDO = 0.20
EDITION_DATE = "2026-12-09"


def technologies():
    with (ROOT / "glazing.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        for key in ("eta_stc", "temp_coefficient_per_c", "noct_c", "system_loss_fraction"):
            row[key] = float(row[key])
    return {row.pop("technology"): row for row in rows}


def read_snapshot(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def verify_snapshots():
    for group in ("tmy", "benchmarks", "matched"):
        if group == "matched" and not (ROOT / "data" / "manifest_matched.json").exists():
            continue
        manifest = json.loads((ROOT / "data" / f"manifest_{group}.json").read_bytes())
        expected = 7 if group == "tmy" else 35
        if len(manifest) != expected or len({row["snapshot"] for row in manifest}) != expected:
            raise ValueError(f"Unexpected {group} manifest")
        for row in manifest:
            content = (ROOT / row["snapshot"]).read_bytes()
            if hashlib.sha256(content).hexdigest() != row["sha256"]:
                raise ValueError(f"Source snapshot changed: {row['snapshot']}")


def weather_utc(site):
    identifier = site["site"]
    snapshot = read_snapshot(ROOT / "data" / "tmy" / f"{identifier}.json.gz")
    location = snapshot["inputs"]["location"]
    metadata = snapshot["inputs"]["meteo_data"]
    if (location["latitude"], location["longitude"]) != (float(site["lat"]), float(site["lon"])):
        raise ValueError(f"{identifier}: PVGIS coordinates mismatch")
    if (metadata["radiation_db"], metadata["year_min"], metadata["year_max"], metadata["use_horizon"]) != (
            DATABASE, 2005, 2023, True):
        raise ValueError(f"{identifier}: PVGIS source mismatches common contract")
    raw = pd.DataFrame(snapshot["outputs"]["tmy_hourly"])
    if len(raw) != 8760 or not np.array_equal(raw["time(UTC)"].str[4:], CALENDAR.strftime("%m%d:%H%M")):
        raise ValueError(f"{identifier}: expected 8,760 consecutive no-leap UTC labels")
    weather = raw[["G(h)", "Gb(n)", "Gd(h)", "T2m"]].copy()
    weather.columns = ("ghi", "dni", "dhi", "temp_air")
    data = weather.to_numpy(dtype=float)
    if not np.isfinite(data).all() or (data[:, :3] < 0).any():
        raise ValueError(f"{identifier}: invalid weather values")
    weather.index = CALENDAR.tz_localize("UTC")
    # Compute solar geometry at the archived observation times, before assigning the delivery calendar.
    source_times = pd.DatetimeIndex(pd.to_datetime(raw["time(UTC)"], format="%Y%m%d:%H%M", utc=True))
    observation_times = source_times + pd.to_timedelta(location["irradiance_time_offset"], unit="h")
    sun = pvlib.solarposition.get_solarposition(observation_times, location["latitude"], location["longitude"],
                                               altitude=location["elevation"], temperature=weather["temp_air"].to_numpy())
    weather["zenith"] = sun["zenith"].to_numpy()
    weather["azimuth"] = sun["azimuth"].to_numpy()
    weather["dni_extra"] = np.asarray(pvlib.irradiance.get_extra_radiation(observation_times))
    return weather


def irradiance(weather, tilt, azimuth):
    sun_up = weather["zenith"] < 90
    incidence = pvlib.irradiance.aoi_projection(tilt, azimuth, weather["zenith"], weather["azimuth"])
    plane = pvlib.irradiance.get_total_irradiance(
        tilt, azimuth, weather["zenith"], weather["azimuth"], weather["dni"].where(sun_up, 0),
        weather["ghi"], weather["dhi"], dni_extra=weather["dni_extra"], albedo=0, model="haydavies")
    # Approximate ground seen from the plane as shaded if the sun is behind it.
    # It then reflects sky diffuse light, while direct sun can reach it when facing the sun.
    visible_ground_irradiance = weather["ghi"].where(sun_up & (incidence > 0), weather["dhi"])
    ground = pvlib.irradiance.get_ground_diffuse(tilt, visible_ground_irradiance, albedo=ALBEDO)
    values = (plane["poa_global"] + ground).to_numpy()
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Invalid plane-of-array irradiance")
    return values


def production(poa, ambient, technology):
    temperature = ambient + (technology["noct_c"] - 20) * poa / 800
    eta = technology["eta_stc"] * (1 + technology["temp_coefficient_per_c"] * (temperature - 25))
    if not ((eta >= 0) & (eta < 1)).all():
        raise ValueError("Temperature-adjusted electrical efficiency outside [0,1)")
    # W/m² × 1 h / 1,000 = kWh/m² for this interval.
    return poa * eta * (1 - technology["system_loss_fraction"]) / 1000


def hours_cet(poa, production_utc):
    # 01:00 CET corresponds to 00:00 UTC. December 31 at 23:00 UTC closes this cyclic TMY.
    return pd.DataFrame({"hour_cet": HOUR_CET, "bipv_kwh_m2": np.roll(production_utc, 1),
                         "poa_w_m2": np.roll(poa, 1)})


def reference(site, orientation):
    return read_snapshot(ROOT / "data" / "pvgis_reference" / f"{site}_{orientation}.json.gz")


def process_site(site, technology, output):
    name = site["site"]
    weather = weather_utc(site)
    profiles = output / "profiles"
    profiles.mkdir(parents=True, exist_ok=True)
    months = CALENDAR.month.to_numpy()
    winter = np.isin(months, [12, 1, 2])
    summer = np.isin(months, [6, 7, 8])
    rows = []
    for orientation in [*ORIENTATIONS, "roof"]:
        measured = reference(name, orientation)
        tilt = 90 if orientation != "roof" else measured["inputs"]["mounting_system"]["fixed"]["slope"]["value"]
        azimuth = ORIENTATIONS.get(orientation, 180)
        poa = irradiance(weather, tilt, azimuth)
        if orientation == "roof":
            varieties = ["cSiRoof"]
        else:
            varieties = ["aSi", "OPV"]
        annual_ref = measured["outputs"]["totals"]["fixed"]["H(i)_y"]
        for variety in varieties:
            profile = hours_cet(poa, production(poa, weather["temp_air"].to_numpy(), technology[variety]))
            energy = profile["bipv_kwh_m2"].to_numpy()
            annual_poa = float(poa.sum() / 1000)
            path = profiles / f"bipv_{name}_POS1_{orientation}_{variety}.csv"
            profile.to_csv(path, index=False, float_format="%.9f", lineterminator="\n")
            rows.append({"site": name, "location": site["name"], "orientation": orientation,
                         "technology": variety, "tilt_deg": tilt, "azimuth_deg_north": azimuth,
                         "annual_kwh_m2": energy.sum(), "winter_djf_kwh_m2": energy[winter].sum(),
                         "summer_jja_kwh_m2": energy[summer].sum(),
                         "winter_summer_ratio": energy[winter].sum() / energy[summer].sum(),
                         "annual_poa_tmy_kwh_m2": annual_poa, "pvgis_longterm_poa_kwh_m2": annual_ref,
                         "poa_difference_pct": 100 * (annual_poa / annual_ref - 1),
                         "profile": path.relative_to(output).as_posix()})
    return rows


def benchmark_table(summary, output, technology):
    rows = []
    matched_yield = {}
    air_temperatures = {item["site"]: np.array([row["T2m"] for row in read_snapshot(
        ROOT / "data" / "tmy" / f"{item['site']}.json.gz")["outputs"]["tmy_hourly"]]) for item in sites()}
    for _, study in summary.drop_duplicates(["site", "orientation"]).iterrows():
        site, orientation = study["site"], study["orientation"]
        payload = read_snapshot(ROOT / "data" / "pvgis_matched" / f"{site}_{orientation}.json.gz")
        observed = pd.DataFrame(payload["outputs"]["hourly"])
        hourly = observed[["Gb(i)", "Gd(i)", "Gr(i)"]]
        components = hourly.sum() / 1000
        total_hourly = hourly.sum(axis=1).to_numpy()
        varieties = ["cSiRoof"] if orientation == "roof" else ["aSi", "OPV"]
        for variety in varieties:
            matched_yield[(site, orientation, variety)] = production(
                total_hourly, air_temperatures[site], technology[variety]).sum()
        matched_total = components.sum()
        modelled = study["annual_poa_tmy_kwh_m2"]
        rows.append({"site": site, "orientation": orientation, "t2_tmy_poa_kwh_m2": modelled,
                     "pvgis_matched_poa_kwh_m2": matched_total, "pvgis_matched_beam_kwh_m2": components["Gb(i)"],
                     "pvgis_matched_sky_kwh_m2": components["Gd(i)"], "pvgis_matched_ground_kwh_m2": components["Gr(i)"],
                     "matched_difference_pct": 100 * (modelled / matched_total - 1),
                     "pvgis_longterm_poa_kwh_m2": study["pvgis_longterm_poa_kwh_m2"],
                     "longterm_difference_pct": study["poa_difference_pct"]})
    pd.DataFrame(rows).to_csv(output / "pvgis_validation.csv", index=False, float_format="%.8f", lineterminator="\n")
    summary["pvgis_matched_derived_kwh_m2"] = [
        matched_yield[(row.site, row.orientation, row.technology)] for row in summary.itertuples()]
    summary["pvgis_matched_derived_difference_pct"] = (
        100 * (summary["annual_kwh_m2"] / summary["pvgis_matched_derived_kwh_m2"] - 1))


def write_metadata(summary, output):
    rows = []
    scripts = ("fetch_pvgis.py", "fetch_matched.py", "build_profiles.py", "verify_profiles.py", "run_spine_workflow.py",
               "requirements.txt", ".spinetoolbox/project.json",
               ".spinetoolbox/specifications/Tool/calculate_and_verify.json")
    version = hashlib.sha256(b"".join(hashlib.sha256((ROOT / path).read_bytes()).digest()
                                     for path in scripts)).hexdigest()

    def add(path, source, recorded=EDITION_DATE, digest=None):
        if digest is None:
            file = output / path.removeprefix("results/") if path.startswith("results/") else ROOT / path
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
        rows.append({"file": path, "source": source, "date": recorded,
                     "script_version": f"sha256:{version}", "sha256": digest})

    for group in ("tmy", "benchmarks", "matched"):
        manifest_path = ROOT / "data" / f"manifest_{group}.json"
        records = json.loads(manifest_path.read_bytes())
        add(manifest_path.relative_to(ROOT).as_posix(), "PVGIS requests and archived input checksums")
        for record in records:
            add(record["snapshot"], record["source_url"], record["date"], record["sha256"])
    add("locations.csv", "Representative city coordinates selected for the T2 climate cases", "2026-12-01")
    add("glazing.csv", "Onyx GL.01, ASCA Grey and the documented T2 scenario assumptions")
    for path in scripts:
        add(path, "T2 workflow, data retrieval, verification or runtime requirements")
    for path in ("README.md", ".gitignore", ".gitattributes"):
        add(path, "T2 documentation or repository configuration")
    for row in summary.itertuples():
        source = f"build_profiles.py, locations.csv, data/tmy/{row.site}.json.gz, glazing.csv"
        if row.orientation == "roof":
            source += f", data/pvgis_reference/{row.site}_roof.json.gz"
        add(f"results/{row.profile}", source)
    for name in ("annual_and_seasonal_yield.csv", "south_facing_windows_by_location.png", "winter_to_summer_yield.png"):
        add(f"results/{name}", "build_profiles.py, results/profiles")
    add("results/pvgis_validation.csv", "build_profiles.py, data/pvgis_matched, data/pvgis_reference")
    add("results/metadata.csv", "build_profiles.py and the T2 file inventory", digest="")
    pd.DataFrame(rows).to_csv(output / "metadata.csv", index=False, lineterminator="\n")


def plot(summary, output):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    fig, axis = plt.subplots(figsize=(11, 5), layout="constrained")
    subset = summary[summary["orientation"] == "J"]
    p = subset.pivot(index="location", columns="technology", values="annual_kwh_m2").reindex(
        [site["name"] for site in sites()])
    p[["aSi", "OPV"]].plot.bar(ax=axis, color=["#284a69", "#ba661b"], rot=0)
    axis.set(title="South-facing BIPV windows by location", xlabel="", ylabel="Annual yield (kWh/m² of glazing)")
    axis.grid(axis="y", alpha=0.25)
    axis.legend(["a-Si (product-based scenario)", "OPV (illustrative scenario)"], frameon=False, loc="upper left")
    fig.savefig(output / "south_facing_windows_by_location.png", dpi=170)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(11, 5), layout="constrained")
    subset = summary[((summary["orientation"] == "J") & (summary["technology"] == "aSi"))
                     | (summary["orientation"] == "roof")]
    p = subset.pivot(index="location", columns="technology", values="winter_summer_ratio").reindex(
        [site["name"] for site in sites()])
    p[["aSi", "cSiRoof"]].plot.bar(ax=axis, color=["#284a69", "#547146"], rot=0)
    axis.set(title="Winter-to-summer electricity yield", xlabel="", ylabel="DJF / JJA")
    axis.grid(axis="y", alpha=0.25)
    axis.legend(["South-facing a-Si window", "c-Si roof at PVGIS optimum tilt"], frameon=False)
    fig.savefig(output / "winter_to_summer_yield.png", dpi=170)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=[site["site"] for site in sites()],
                        help="Calculate a single location first; reserve the complete catalogue for the default run.")
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    verify_snapshots()
    selected = [site for site in sites() if not args.site or args.site == site["site"]]
    if not args.site and not (ROOT / "data" / "manifest_matched.json").exists():
        raise FileNotFoundError("Full catalogue requires data/manifest_matched.json. Run fetch_matched.py.")
    technology = technologies()
    summary = pd.DataFrame([row for site in selected for row in process_site(site, technology, args.output)])
    if not args.site:
        benchmark_table(summary, args.output, technology)
        summary.to_csv(args.output / "annual_and_seasonal_yield.csv", index=False, float_format="%.8f",
                       lineterminator="\n")
        plot(summary, args.output)
        write_metadata(summary, args.output)
    print(summary[["site", "orientation", "technology", "annual_kwh_m2", "poa_difference_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
