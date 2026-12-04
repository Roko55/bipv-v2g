import csv
from datetime import datetime, timedelta
import gzip
import json
import math
from math import fsum, isfinite
from pathlib import Path

PROFILE_FIELDS = {
    "hour_cet", "load_kwh_m2", "bipv_kwh_m2", "price_eur_per_kwh",
    "present", "departing_end", "travel_kwh", "uncontrolled_kw_per_vehicle",
}

def rows(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def write_rows(path, data):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)


def configuration():
    return json.loads(Path("config.json").read_bytes())


def validate_profile(profile, cfg, *, weather_path=None):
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
    if weather_path is not None:
        hours = [start + timedelta(hours=index) for index in range(len(profile))]
        expected = fsum(bipv_generation(hours, cfg, weather_path))
        annual_bipv = fsum(float(row["bipv_kwh_m2"]) for row in profile)
        if not math.isclose(annual_bipv, expected, rel_tol=0, abs_tol=1e-8):
            raise ValueError(f"Annual BIPV generation differs from PVGIS: {annual_bipv:g} vs {expected:g} kWh/m^2")


def vertical_south(row, ts, location, offset, albedo):
    # Fractional-year approximation for solar declination and equation of time.
    # Geometry is evaluated at the irradiance's native UTC sampling offset.
    lat = math.radians(location["latitude"])
    h = ts.hour + offset
    phase = 2 * math.pi / 365 * (ts.timetuple().tm_yday - 1 + (h - 12) / 24)
    c, s = math.cos, math.sin
    eot = 229.18 * (0.000075 + 0.001868*c(phase) - 0.032077*s(phase)
                    - 0.014615*c(2*phase) - 0.040849*s(2*phase))
    decl = (0.006918 - 0.399912*c(phase) + 0.070257*s(phase)
            - 0.006758*c(2*phase) + 0.000907*s(2*phase)
            - 0.002697*c(3*phase) + 0.00148*s(3*phase))
    hour_angle = math.radians((h * 60 + eot + 4 * location["longitude"]) / 4 - 180)
    above_horizon = s(lat)*s(decl) + c(lat)*c(decl)*c(hour_angle) > 0
    direct_cos = max(0.0, s(lat)*c(decl)*c(hour_angle) - c(lat)*s(decl))
    beam = row["Gb(n)"] * direct_cos if above_horizon else 0.0
    return beam + row["Gd(h)"] / 2 + albedo * row["G(h)"] / 2


def bipv_generation(hours, config, weather_path):
    with gzip.open(weather_path, "rt", encoding="utf-8") as source:
        tmy = json.load(source)
    location = tmy["inputs"]["location"]
    weather = tmy["outputs"]["tmy_hourly"]
    if len(weather) != len(hours):
        raise ValueError("Expected 8,760 UTC samples from PVGIS.")
    for index in range(len(hours)):
        # Fixed CET is UTC+1, so the first modeled hour wraps to the final UTC hour of the TMY.
        utc_index = (index - 1) % len(hours)
        utc = hours[utc_index]
        source = weather[utc_index]
        if source["time(UTC)"][4:] != utc.strftime("%m%d:%H%M"):
            raise ValueError(f"PVGIS records out of order at UTC index {utc_index}.")
        for field in ("Gb(n)", "Gd(h)", "G(h)"):
            if not isfinite(source[field]) or source[field] < 0:
                raise ValueError(f"Invalid PVGIS irradiance {field} at UTC {utc}.")
        irradiance = vertical_south(source, utc, location, location["irradiance_time_offset"], config["ground_albedo"])
        yield round(irradiance * config["bipv_efficiency"] / 1000, 9)


def validate_inputs(config):
    """Validate the physical bounds of the scalar inputs before generating a profile."""
    for field in ("floor_area_m2", "price_eur_per_kwh"):
        if not isfinite(config[field]) or config[field] <= 0:
            raise ValueError(f"{field} must be finite and positive.")
    for field in ("glazing_m2", "import_limit_kw"):
        if not isfinite(config[field]) or config[field] < 0:
            raise ValueError(f"{field} must be finite and nonnegative.")
    for field in ("ground_albedo", "bipv_efficiency"):
        if not 0 <= config[field] <= 1:
            raise ValueError(f"{field} must be a fraction from zero to one.")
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
    bipv = bipv_generation(hours, config, "pvgis_zagreb_tmy.json.gz")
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
    write_rows("profiles.csv", profile)
    print(f"Generated {len(profile)} hourly profiles in fixed CET.")


if __name__ == "__main__":
    generate()
