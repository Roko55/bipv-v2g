from datetime import datetime, timedelta
import json
from pathlib import Path
import sys

from spinedb_api import DatabaseMapping, export_data, import_data
from spinedb_api.parameter_value import DateTime, Duration, TimeSeriesFixedResolution, TimeSeriesVariableResolution

from profiles import configuration, validate_profile, write_rows


CASES = ("no_vehicles", "uncontrolled", "smart_charging", "v2g")


def imported_profile(url):
    with DatabaseMapping(url) as db:
        parameters = {name: value for _, _, name, value, _ in export_data(db)["parameter_values"]}
    times = tuple(parameters["load_kwh_m2"].indexes)
    profile = [{"hour_cet": str(time)} for time in times]
    for name, series in parameters.items():
        if tuple(series.indexes) != times:
            raise ValueError(f"Imported timestamps differ for {name}.")
        for row, value in zip(profile, series.values, strict=True):
            row[name] = float(value)
    return profile


def build(url):
    cfg = configuration()
    ev = cfg["vehicles"]
    profile = imported_profile(url)
    start = datetime(cfg["year"], 1, 1)
    validate_profile(profile, cfg, weather_path="pvgis_zagreb_tmy.json.gz")
    for row in profile:
        row["present"] = int(row["present"])
        row["departing_end"] = int(row["departing_end"])
    write_rows("profiles.csv", profile)
    stop = start + timedelta(hours=len(profile))
    available = [int(row["present"]) for row in profile]
    departures = [int(row["departing_end"]) for row in profile]

    def series(values):
        return TimeSeriesFixedResolution(start, "1h", list(values), False, False)

    def column(name, scale=1):
        return series(float(row[name]) * scale for row in profile)

    entities, values = [], []

    def entity(cls, name):
        entities.append((cls, name, None))

    def param(cls, name, key, value, alternative="Base"):
        values.append((cls, name, key, value, alternative))

    def unit(name, inputs, outputs, ratio=None):
        entity("unit", name)
        param("unit", name, "online_variable_type", "none")
        for node in inputs:
            entity("node__to_unit", [node, name])
        for node in outputs:
            entity("unit__to_node", [name, node])
        if ratio is not None:
            pair = [name, outputs[0], inputs[0], name]
            entity("unit_flow__unit_flow", pair)
            param("unit_flow__unit_flow", pair, "flow_ratio_equality_coefficient", ratio)

    for cls, name in (("model", "zg_office"), ("node", "building"), ("temporal_block", "hourly"),
                      ("stochastic_structure", "deterministic"), ("stochastic_scenario", "base_weather"),
                      ("report", "dispatch")):
        entity(cls, name)
    for cls, name in (("model__default_stochastic_structure", ["zg_office", "deterministic"]),
                      ("model__default_temporal_block", ["zg_office", "hourly"]),
                      ("stochastic_structure__stochastic_scenario", ["deterministic", "base_weather"]),
                      ("model__report", ["zg_office", "dispatch"]),
                      ("report__output", ["dispatch", "unit_flow"]),
                      ("report__output", ["dispatch", "node_state"])):
        entity(cls, name)
    param("model", "zg_office", "model_start", DateTime(start))
    param("model", "zg_office", "model_end", DateTime(stop))
    param("temporal_block", "hourly", "resolution", Duration("1h"))
    param("node", "building", "demand", column("load_kwh_m2", cfg["floor_area_m2"]))

    unit("grid", [], ["building"])
    param("unit__to_node", ["grid", "building"], "capacity_per_unit", cfg["import_limit_kw"])
    param("unit__to_node", ["grid", "building"], "vom_cost", column("price_eur_per_kwh"))
    unit("bipv", [], ["building"])
    param("unit__to_node", ["bipv", "building"], "capacity_per_unit", column("bipv_kwh_m2", cfg["glazing_m2"]))

    charge_cap = series(flag * ev["charge_limit_kw"] for flag in available)
    discharge_cap = series(flag * ev["discharge_limit_kw"] for flag in available)
    floor = series(ev["departure_minimum_kwh"] if flag else ev["minimum_kwh"] for flag in departures)
    ref = ev["arrival_reference_kwh"]
    state_fix = TimeSeriesVariableResolution(
        [start - timedelta(hours=1), start, stop - timedelta(hours=1)],
        [ref, float("nan"), ref], False, False,
    )
    for number in range(1, ev["count"] + 1):
        node, charge, discharge = f"ev{number}", f"charge{number}", f"discharge{number}"
        entity("node", node)
        for key, v in (("storage_active", True), ("existing_storages", 1),
                       ("storage_state_max", ev["capacity_kwh"]), ("storage_state_fix", state_fix),
                       ("storage_state_min", ev["minimum_kwh"])):
            param("node", node, key, v)
        unit(charge, ["building"], [node], ev["charge_efficiency"])
        unit(discharge, [node], ["building"], ev["discharge_efficiency"])
        param("node__to_unit", [node, discharge], "vom_cost", ev["degradation_eur_per_kwh_discharged"])
        # All EVs share the same synthetic schedule and service obligation across active cases.
        for case in CASES:
            active = case != "no_vehicles"
            param("node", node, "demand", column("travel_kwh") if active else 0, case)
            param("node", node, "storage_state_min", floor if active else ev["minimum_kwh"], case)
            param("node__to_unit", ["building", charge], "capacity_per_unit", charge_cap if active else 0, case)
            param("unit__to_node", [discharge, "building"], "capacity_per_unit",
                  discharge_cap if case == "v2g" else 0, case)
        param("node__to_unit", ["building", charge], "flow_limits_fix", column("uncontrolled_kw_per_vehicle"),
              "uncontrolled")

    path = Path("inputs.sqlite").resolve()
    if path.exists():
        raise FileExistsError(path)
    with DatabaseMapping("sqlite:///" + path.as_posix(), create=True) as db:
        template = json.loads(Path("spineopt_template.json").read_bytes())
        # SpineOpt 1.1.1 ships a parameter value for this output without its entity.
        template["entities"].append(["output", "node_state_longterm", None])
        _, errors = import_data(db, **template)
        if errors:
            raise ValueError(errors)
        _, errors = import_data(db, entities=entities, parameter_values=values, alternatives=list(CASES),
                                scenarios=list(CASES), scenario_alternatives=[
                                    item for case in CASES for item in ((case, "Base", case), (case, case))
                                ])
        if errors:
            raise ValueError(errors)
        db.commit_session("Import Zagreb office profiles and four charging scenarios")
    print(f"Imported {len(profile)} hours and four scenarios into {path.name}.")


if __name__ == "__main__":
    build(*sys.argv[1:])
