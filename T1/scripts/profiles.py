import csv
from datetime import datetime, timedelta
import gzip
import json
import math
from math import fsum, isfinite
from pathlib import Path

WEATHER_FILE = "pvgis_zagreb_south_tmy.json.gz"
T2_PROFILE = Path("results/profiles/bipv_ZG_POS1_J_aSi.csv")
INPUT_FILES = {
    "load_kwh_m2": "load_ZG_POS1_NA_NA.csv",
    "bipv_kwh_m2": "bipv_ZG_POS1_J_selected.csv",
    "price_eur_per_kwh": "price_ZG_POS1_NA_NA.csv",
    "present": "present_ZG_POS1_NA_NA.csv",
    "departing_end": "departing_ZG_POS1_NA_NA.csv",
    "travel_kwh": "travel_ZG_POS1_NA_NA.csv",
    "uncontrolled_kw_per_vehicle": "uncontrolled_ZG_POS1_NA_NA.csv",
}
PROFILE_FIELDS = {"hour_cet", *INPUT_FILES}


def rows(path, fields=None):
    with open(path, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if fields is not None and reader.fieldnames != list(fields):
            raise ValueError(f"Unexpected columns in {Path(path).name}.")
        return list(reader)


def write_rows(path, data):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)


def configuration():
    return json.loads(Path("config.json").read_bytes())


def bipv_source(cfg):
    source = cfg.get("bipv_source", "demo")
    if source not in ("demo", "t2"):
        raise ValueError("bipv_source must be 'demo' or 't2'.")
    return source


def selected_bipv(hours, cfg, weather_path, t2_path):
    if bipv_source(cfg) == "demo":
        return bipv_generation(hours, cfg, weather_path)
    return t2_generation(hours, t2_path)


def t2_generation(hours, path):
    profile = rows(path, ("hour_cet", "bipv_kwh_m2", "poa_w_m2"))
    if len(profile) != len(hours):
        raise ValueError("The T2 BIPV CSV must contain exactly 8,760 hours.")
    for time, row in zip(hours, profile, strict=True):
        if row["hour_cet"] != time.isoformat() or None in row:
            raise ValueError(f"Invalid T2 BIPV CSV row for {time.isoformat()}.")
        for field in ("bipv_kwh_m2", "poa_w_m2"):
            try:
                value = float(row[field])
            except (TypeError, ValueError):
                raise ValueError(f"Invalid T2 {field} at {time.isoformat()}.") from None
            if not isfinite(value) or value < 0:
                raise ValueError(f"Invalid T2 {field} at {time.isoformat()}.")
        yield float(row["bipv_kwh_m2"])


def validate_profile(profile, cfg, *, weather_path=None, t2_path=None):
    if len(profile) != 8760:
        raise ValueError(f"Unexpected number of hours: {len(profile)}")
    start = datetime(cfg["year"], 1, 1)
    if datetime(cfg["year"] + 1, 1, 1) - start != timedelta(days=365):
        raise ValueError("The fixed CET calendar requires a non-leap year")
    if not math.isfinite(cfg["floor_area_m2"]) or cfg["floor_area_m2"] <= 0:
        raise ValueError("Building floor area must be positive")
    for i, row in enumerate(profile):
        time = start + timedelta(hours=i)
        if row.keys() != PROFILE_FIELDS or any(value is None or value == "" for value in row.values()):
            raise ValueError(f"Unexpected columns or missing values at {time}")
        if row["hour_cet"] != time.isoformat():
            raise ValueError(f"Bad hourly clock at row {i}")
        workday = time.weekday() < 5
        present = workday and cfg["arrival_hour"] <= time.hour < cfg["departure_hour"]
        departing = workday and time.hour == cfg["departure_hour"] - 1
        trip = cfg["vehicles"]["daily_travel_kwh"] if workday and time.hour == cfg["departure_hour"] else 0
        if (float(row["present"]) != int(present) or float(row["departing_end"]) != int(departing)
                or float(row["travel_kwh"]) != trip):
            raise ValueError(f"Availability, departure or travel differs from the schedule at {time}")
        for field in ("load_kwh_m2", "bipv_kwh_m2", "uncontrolled_kw_per_vehicle", "price_eur_per_kwh"):
            value = float(row[field])
            if not math.isfinite(value) or value < 0 or (field == "price_eur_per_kwh" and value == 0):
                raise ValueError(f"Invalid {field} at {time}")

    annual_load = fsum(float(row["load_kwh_m2"]) for row in profile)
    if not math.isclose(annual_load, cfg["office_profile"]["annual_kwh_per_m2"], rel_tol=0, abs_tol=1e-8):
        raise ValueError(f"Annual office demand differs from the configured target: {annual_load:g} kWh/m^2")
    if weather_path is not None or t2_path is not None:
        hours = [start + timedelta(hours=index) for index in range(len(profile))]
        source = bipv_source(cfg)
        expected = selected_bipv(hours, cfg, weather_path, t2_path)
        for row, value in zip(profile, expected, strict=True):
            if not math.isclose(float(row["bipv_kwh_m2"]), value, rel_tol=0, abs_tol=1e-10):
                raise ValueError(f"Imported {source} BIPV differs from its source at {row['hour_cet']}.")


def bipv_generation(hours, config, weather_path):
    with gzip.open(weather_path, "rt", encoding="utf-8") as source:
        tmy = json.load(source)
    weather = tmy["outputs"]["hourly"]
    if len(weather) != len(hours):
        raise ValueError("Expected 8,760 UTC samples from PVGIS.")
    for index in range(len(hours)):
        # Fixed CET is UTC+1, so the first modeled hour wraps to the final UTC hour of the TMY.
        utc_index = (index - 1) % len(hours)
        utc = hours[utc_index]
        source = weather[utc_index]
        if source["time"][4:11] != utc.strftime("%m%d:%H"):
            raise ValueError(f"PVGIS records out of order at UTC index {utc_index}.")
        components = ("Gb(i)", "Gd(i)", "Gr(i)")
        for field in components:
            if not isfinite(source[field]) or source[field] < 0:
                raise ValueError(f"Invalid PVGIS irradiance {field} at UTC {utc}.")
        irradiance = fsum(source[field] for field in components)
        yield round(irradiance * config["bipv_efficiency"] / 1000, 9)


def validate_inputs(config):
    """Validate the physical bounds of the scalar inputs before generating a profile."""
    for field in ("floor_area_m2", "price_eur_per_kwh"):
        if not isfinite(config[field]) or config[field] <= 0:
            raise ValueError(f"{field} must be finite and positive.")
    for field in ("glazing_m2", "import_limit_kw"):
        if not isfinite(config[field]) or config[field] < 0:
            raise ValueError(f"{field} must be finite and nonnegative.")
    if bipv_source(config) == "demo" and not 0 <= config["bipv_efficiency"] <= 1:
        raise ValueError("bipv_efficiency must be a fraction from zero to one.")
    if not 0 <= config["arrival_hour"] < config["departure_hour"] < 24:
        raise ValueError("The departure must follow arrival within the same day.")

    vehicle = config["vehicles"]
    if type(vehicle["count"]) is not int or vehicle["count"] <= 0:
        raise ValueError("The fleet must contain a positive integer number of vehicles.")
    for field in ("capacity_kwh", "charge_limit_kw"):
        if not isfinite(vehicle[field]) or vehicle[field] <= 0:
            raise ValueError(f"{field} must be finite and positive.")
    for field in ("daily_travel_kwh", "discharge_limit_kw", "degradation_eur_per_kwh_discharged"):
        if not isfinite(vehicle[field]) or vehicle[field] < 0:
            raise ValueError(f"{field} must be finite and nonnegative.")
    for field in ("charge_efficiency", "discharge_efficiency"):
        if not 0 < vehicle[field] <= 1:
            raise ValueError(f"{field} must be greater than zero and at most one.")
    if not (
        0 <= vehicle["minimum_kwh"] <= vehicle["arrival_reference_kwh"] <= vehicle["capacity_kwh"]
        and vehicle["minimum_kwh"] <= vehicle["departure_minimum_kwh"] <= vehicle["capacity_kwh"]
    ):
        raise ValueError("Battery reference energy and departure minimum must lie within its limits.")


def generate():
    config = configuration()
    validate_inputs(config)
    office = config["office_profile"]
    weights = office["weekday_hourly_weights"]
    if len(weights) != 24 or any(not isfinite(weight) or weight < 0 for weight in weights):
        raise ValueError("The office schedule must have 24 finite nonnegative weights.")

    start = datetime(config["year"], 1, 1)
    if datetime(config["year"] + 1, 1, 1) - start != timedelta(days=365):
        raise ValueError("The fixed CET calendar requires a non-leap year.")
    hours = [start + timedelta(hours=index) for index in range(8760)]
    hourly_weights = [weights[hour.hour] * (hour.weekday() < 5) for hour in hours]
    base = office["base_w_per_m2"] / 1000
    annual = office["annual_kwh_per_m2"]
    active_energy = annual - base * len(hours)
    weight_sum = fsum(hourly_weights)
    if not (isfinite(base) and base >= 0 and isfinite(active_energy) and active_energy > 0 and weight_sum > 0):
        raise ValueError("Annual demand must exceed nonnegative base demand and the office must have active hours.")
    scale = active_energy / weight_sum

    ev = config["vehicles"]
    arrival = config["arrival_hour"]
    departure = config["departure_hour"]
    need_ac = ev["daily_travel_kwh"] / ev["charge_efficiency"]
    if not ev["departure_minimum_kwh"] <= ev["arrival_reference_kwh"] + ev["daily_travel_kwh"] <= ev["capacity_kwh"]:
        raise ValueError("The fixed charging case does not meet the battery state bounds.")
    if not need_ac <= (departure - arrival) * ev["charge_limit_kw"]:
        raise ValueError("There is insufficient time to recharge the travel energy.")

    tariff = config["red_tariff"]
    vt_start, vt_end = tariff["high_start_cet"], tariff["high_end_cet"]
    high = config["price_eur_per_kwh"]
    low = high - (tariff["high_network_eur_per_kwh"] - tariff["low_network_eur_per_kwh"])
    if not (0 <= vt_start < vt_end <= 24 and 0 < low <= high):
        raise ValueError("Invalid time-of-use tariff or nonpositive price.")
    if not isfinite(tariff["peak_eur_per_kw_month"]) or tariff["peak_eur_per_kw_month"] <= 0:
        raise ValueError("The monthly peak rate must be finite and positive.")

    profile = []
    bipv = selected_bipv(hours, config, WEATHER_FILE, T2_PROFILE.name)
    for local, weight, generation in zip(hours, hourly_weights, bipv, strict=True):
        h = local.hour
        workday = local.weekday() < 5
        present = workday and arrival <= h < departure
        fixed_kw = (
            max(0, min(ev["charge_limit_kw"], need_ac - ev["charge_limit_kw"] * (h - arrival)))
            if present else 0.0
        )
        profile.append({
            "hour_cet": local.isoformat(),
            "load_kwh_m2": base + scale * weight,
            "bipv_kwh_m2": generation,
            "price_eur_per_kwh": high if vt_start <= h < vt_end else low,
            "present": int(present),
            "departing_end": int(workday and h == departure - 1),
            "travel_kwh": ev["daily_travel_kwh"] if workday and h == departure else 0,
            "uncontrolled_kw_per_vehicle": round(fixed_kw, 9),
        })
    validate_profile(profile, config)
    for field, filename in INPUT_FILES.items():
        write_rows(filename, [{"hour_cet": row["hour_cet"], field: row[field]} for row in profile])
    print(f"Generated {len(profile)} hourly profiles in fixed CET.")


if __name__ == "__main__":
    generate()
