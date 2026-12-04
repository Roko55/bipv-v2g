import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
from statistics import median
import sys

from spinedb_api import DatabaseMapping, import_data

from profiles import configuration, rows, validate_profile, write_rows


CASES = ("no_vehicles", "uncontrolled", "smart_charging", "v2g")
LABELS = ("No vehicles", "Uncontrolled", "Smart charging", "V2G")
TOL = 1e-5


def eq(observed, expected, context, tolerance=TOL):
    if not math.isclose(observed, expected, abs_tol=tolerance, rel_tol=0.0):
        raise ValueError(f"{context}: {observed:g} != {expected:g}")


def bounds(value, low, high, context):
    if not low - TOL <= value <= high + TOL:
        raise ValueError(f"{context}: {value:g} outside [{low:g}, {high:g}]")


def read_dispatch():
    cases = {case: {} for case in CASES}
    with open("flows_and_states.csv", newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            key = row["hour_cet"], row["quantity"], row["unit"], row["node"]
            values = cases[row["case"]]
            if key in values:
                raise ValueError(f"Duplicate SpineOpt index {key}")
            values[key] = float(row["value"])
    return cases


def calculate():
    cfg = configuration()
    ev = cfg["vehicles"]
    profile = rows("profiles.csv")
    validate_profile(profile, cfg)
    solutions = read_dispatch()
    status = json.loads(Path("solver_status.json").read_bytes())
    site_rows, vehicle_rows, summary = [], [], []
    start = datetime(cfg["year"], 1, 1)
    red = cfg.get("red_tariff")
    monthly = []
    for case in CASES:
        solution = solutions[case]
        active = case != "no_vehicles"
        previous = dict.fromkeys(range(1, ev["count"] + 1), ev["arrival_reference_kwh"])
        annual = dict(grid_kwh=0.0, bipv_used_kwh=0.0, bipv_curtailed_kwh=0.0, charged_kwh=0.0,
                      returned_to_building_kwh=0.0, grid_cost_eur=0.0, degradation_cost_eur=0.0,
                      peak_grid_kw=0.0, departure_checks=0)
        vt_peak = [0.0] * 12
        if status[case]["status"] != "OPTIMAL":
            raise ValueError(f"{case} has no optimal solution")
        for i, row in enumerate(profile):
            hour = row["hour_cet"]
            time = start + timedelta(hours=i)
            if datetime.fromisoformat(hour) != time:
                raise ValueError(f"Clock mismatch {hour}")
            context = f"{case} {hour}"
            present = active and int(row["present"])
            departing = active and int(row["departing_end"])
            load = float(row["load_kwh_m2"]) * cfg["floor_area_m2"]
            price = float(row["price_eur_per_kwh"])
            trip = float(row["travel_kwh"]) if active else 0.0
            available_pv = float(row["bipv_kwh_m2"]) * cfg["glazing_m2"]
            grid = solution[hour, "flow_kw", "grid", "building"]
            used_pv = solution[hour, "flow_kw", "bipv", "building"]
            bounds(grid, 0, cfg["import_limit_kw"], context + " grid import")
            bounds(used_pv, 0, available_pv, context + " BIPV use")
            charge_total = discharge_total = battery_withdrawal = 0.0
            for number in previous:
                node, charge, discharge = f"ev{number}", f"charge{number}", f"discharge{number}"
                charge_kw = solution[hour, "flow_kw", charge, "building"]
                dis_kw = solution[hour, "flow_kw", discharge, "building"]
                into_battery = solution[hour, "flow_kw", charge, node]
                from_battery = solution[hour, "flow_kw", discharge, node]
                end_soc = solution[hour, "state_kwh", "-", node]
                key = f"{context} {node}"
                bounds(charge_kw, 0, ev["charge_limit_kw"] if present else 0, key + " charge")
                bounds(dis_kw, 0, ev["discharge_limit_kw"] if present and case == "v2g" else 0, key + " discharge")
                eq(into_battery, ev["charge_efficiency"] * charge_kw, key + " charge conversion")
                eq(dis_kw, ev["discharge_efficiency"] * from_battery, key + " discharge conversion")
                eq(end_soc, previous[number] + into_battery - from_battery - trip, key + " battery balance")
                bounds(end_soc, ev["departure_minimum_kwh"] if departing else ev["minimum_kwh"],
                       ev["capacity_kwh"], key + " state")
                if charge_kw > TOL and dis_kw > TOL:
                    raise ValueError(f"{key}: simultaneous charge and discharge")
                if case == "uncontrolled":
                    eq(charge_kw, float(row["uncontrolled_kw_per_vehicle"]), key + " fixed schedule")
                if departing:
                    annual["departure_checks"] += 1
                vehicle_rows.append(dict(case=case, hour_cet=hour, vehicle=node,
                                         present=int(present), departure_at_interval_end=int(departing),
                                         charge_ac_kw=charge_kw, discharge_ac_kw=dis_kw,
                                         soc_start_kwh=previous[number], soc_end_kwh=end_soc, travel_kwh=trip))
                previous[number] = end_soc
                charge_total += charge_kw
                discharge_total += dis_kw
                battery_withdrawal += from_battery
            eq(grid + used_pv + discharge_total, load + charge_total, context + " building balance")
            curtailed = max(0, available_pv - used_pv)
            cost = grid * price
            degradation = battery_withdrawal * ev["degradation_eur_per_kwh_discharged"]
            site_rows.append(dict(case=case, hour_cet=hour, load_kw=load, available_bipv_kw=available_pv,
                                  used_bipv_kw=used_pv, curtailed_bipv_kw=curtailed, grid_kw=grid,
                                  charge_ac_kw=charge_total, discharge_ac_kw=discharge_total,
                                  price_eur_per_kwh=price, grid_cost_eur=cost, degradation_cost_eur=degradation))
            annual["grid_kwh"] += grid
            annual["bipv_used_kwh"] += used_pv
            annual["bipv_curtailed_kwh"] += curtailed
            annual["charged_kwh"] += charge_total
            annual["returned_to_building_kwh"] += discharge_total
            annual["grid_cost_eur"] += cost
            annual["degradation_cost_eur"] += degradation
            annual["peak_grid_kw"] = max(annual["peak_grid_kw"], grid)
            if red and red["high_start_cet"] <= time.hour < red["high_end_cet"]:
                month_index = time.month - 1
                vt_peak[month_index] = max(vt_peak[month_index], grid)
        for value in previous.values():
            eq(value, ev["arrival_reference_kwh"], f"{case} final state")
        expected_departures = ev["count"] * sum(int(row["departing_end"]) for row in profile) if active else 0
        eq(annual["departure_checks"], expected_departures, case + " departure count", 0)
        annual["total_cost_eur"] = annual["grid_cost_eur"] + annual["degradation_cost_eur"]
        if red:
            rate = red["peak_eur_per_kw_month"]
            annual["peak_cost_eur"] = rate * sum(vt_peak)
            annual["total_cost_eur"] += annual["peak_cost_eur"]
            monthly.extend(
                dict(case=case, month=month, vt_peak_kw=peak, peak_cost_eur=rate * peak)
                for month, peak in enumerate(vt_peak, 1)
            )
        eq(annual["total_cost_eur"], status[case]["objective_eur"], case + " objective", 0.02)
        summary.append({"case": case, **annual})
    for lower, upper in ((2, 1), (3, 2)):
        if summary[lower]["total_cost_eur"] > summary[upper]["total_cost_eur"] + 0.02:
            raise ValueError("A more flexible case unexpectedly increased the optimized objective")
    if red:
        baseline = {row["month"]: row for row in monthly if row["case"] == "uncontrolled"}
        for row in monthly:
            reference = baseline[row["month"]]
            row["peak_reduction_kw"] = reference["vt_peak_kw"] - row["vt_peak_kw"]
            row["peak_saving_eur"] = reference["peak_cost_eur"] - row["peak_cost_eur"]
        write_rows("monthly_peaks.csv", monthly)
    return profile, site_rows, vehicle_rows, summary


def representative_workday(site_rows, month):
    hourly_production = {}
    for row in site_rows:
        if row["case"] != "no_vehicles":
            continue
        hour = datetime.fromisoformat(row["hour_cet"])
        if hour.month == month and hour.weekday() < 5:
            hourly_production.setdefault(hour.date(), []).append(float(row["available_bipv_kw"]))
    if not hourly_production or any(len(values) != 24 for values in hourly_production.values()):
        raise ValueError(f"No complete series of working days for month {month}.")

    # Each input interval is one hour, so the sum of its mean kW gives daily kWh.
    daily = {day: math.fsum(values) for day, values in hourly_production.items()}
    typical = median(daily.values())
    selected = min(daily, key=lambda day: (abs(daily[day] - typical), day))
    return selected, daily[selected], typical


def plot(profile, site_rows):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.ticker import MultipleLocator

    lookup = {(row["case"], row["hour_cet"]): row for row in site_rows}
    availability = {row["hour_cet"]: int(row["present"]) for row in profile}
    limits = max(max(row["grid_kw"], row["load_kw"], row["available_bipv_kw"],
                     row["charge_ac_kw"], row["discharge_ac_kw"]) for row in site_rows)
    colors = ("#64748b", "#9a3412", "#2563eb", "#047857")
    for month, filename, season in ((1, "winter_workday.png", "Winter workday"),
                                    (7, "summer_workday.png", "Summer workday")):
        date, production, typical = representative_workday(site_rows, month)
        start = datetime.combine(date, datetime.min.time())
        timestamps = [(start + timedelta(hours=i)).isoformat() for i in range(24)]
        connected = [i for i, t in enumerate(timestamps) if availability[t]]
        fig, (a, b) = plt.subplots(2, 1, sharex=True, figsize=(10, 7), layout="constrained")
        energy, monthly_median = f"{production:.2f}", f"{typical:.2f}"
        a.set_title(
            f"{season} · {date:%d.%m.} · Zagreb\n"
            f"BIPV {energy} kWh · closest to the monthly workday median ({monthly_median} kWh)",
            loc="left",
        )
        for case, label, color in zip(CASES, LABELS, colors):
            a.stairs([lookup[case, t]["grid_kw"] for t in timestamps], range(25), label=label, color=color)
        a.set(ylabel="Grid import (kW)", ylim=(0, 1.1 * limits))
        a.legend(ncol=2, loc="upper right")
        for quantity, label, color in (("load_kw", "Building demand", "#334155"),
                                       ("available_bipv_kw", "Available BIPV", "#a16207"),
                                       ("charge_ac_kw", "EV charging", "#2563eb"),
                                       ("discharge_ac_kw", "EV discharge to building", "#047857")):
            b.stairs([lookup["v2g", t][quantity] for t in timestamps], range(25), label=label, color=color)
        b.set(xlabel="Hour beginning (CET, UTC+01:00)", ylabel="Power in the V2G case (kW)", xlim=(0, 24),
              ylim=(0, 1.1 * limits))
        b.legend(ncol=2, loc="upper right")
        for panel in (a, b):
            if connected:
                panel.axvspan(connected[0], connected[-1] + 1, color="#e2e8f0", alpha=0.5, zorder=-1)
            panel.grid(axis="y", alpha=0.25)
            panel.xaxis.set_major_locator(MultipleLocator(2))
        fig.savefig(filename, dpi=160)
        plt.close(fig)


def save_annual(url, summary):
    entity_class = "charging_case"
    parameters = [name for name in summary[0] if name != "case"]
    with DatabaseMapping(url) as db:
        _, errors = import_data(
            db, alternatives=["Base"], entity_classes=[(entity_class, ())],
            entities=[(entity_class, row["case"]) for row in summary],
            parameter_definitions=[(entity_class, name) for name in parameters],
            parameter_values=[
                (entity_class, row["case"], name, row[name], "Base")
                for row in summary for name in parameters
            ],
        )
        if errors:
            raise ValueError(errors)
        db.commit_session("Save annual indicators")


def export(url):
    profile, site_rows, vehicle_rows, summary = calculate()
    write_rows("hourly_results.csv", site_rows)
    write_rows("vehicle_states.csv", vehicle_rows)
    save_annual(url, summary)
    plot(profile, site_rows)
    print("Verified 8,760 hourly balances in each case and exported figures and CSVs.")


if __name__ == "__main__":
    export(*sys.argv[1:])
