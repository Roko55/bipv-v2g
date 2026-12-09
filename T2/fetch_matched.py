"""Pin independent PVGIS hourly plane irradiation on the selected TMY year-months."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
import gzip
import hashlib
import json

from fetch_pvgis import AZIMUTH_PVGIS, ROOT, request_bytes, request_url, sites


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return json.load(file)


def capture(task):
    site, plane = task
    identifier = site["site"]
    tmy = load(ROOT / "data" / "tmy" / f"{identifier}.json.gz")
    months = {entry["month"]: entry["year"] for entry in tmy["outputs"]["months_selected"]}
    reference = load(ROOT / "data" / "pvgis_reference" / f"{identifier}_{plane}.json.gz")
    mounting = reference["inputs"]["mounting_system"]["fixed"]
    url = request_url("seriescalc", site, components=1, pvcalculation=0,
                      angle=mounting["slope"]["value"], aspect=mounting["azimuth"]["value"],
                      startyear=min(months.values()), endyear=max(months.values()))
    path = ROOT / "data" / "pvgis_matched" / f"{identifier}_{plane}.json.gz"
    if not path.exists():
        payload = json.loads(request_bytes(url))
        hourly = [row for row in payload["outputs"]["hourly"]
                  if (months[int(row["time"][4:6])] == int(row["time"][:4])
                      and row["time"][4:8] != "0229")]
        hourly.sort(key=lambda row: row["time"][4:11])
        retained = {"inputs": payload["inputs"], "meta": payload["meta"],
                    "outputs": {"hourly": hourly, "months_selected": tmy["outputs"]["months_selected"]}}
        path.write_bytes(gzip.compress(json.dumps(retained, separators=(",", ":")).encode(), mtime=0))
    payload = load(path)
    if len(payload["outputs"]["hourly"]) != 8760:
        raise ValueError(f"{identifier} {plane}: expected 8,760 matched reference hours")
    print(f"Captured {identifier} {plane}", flush=True)
    return {"site": identifier, "plane": plane, "source_url": url,
            "snapshot": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "date": date.fromtimestamp(path.stat().st_mtime).isoformat()}


def main():
    (ROOT / "data" / "pvgis_matched").mkdir(parents=True, exist_ok=True)
    tasks = [(site, plane) for site in sites() for plane in [*AZIMUTH_PVGIS, "roof"]]
    with ThreadPoolExecutor(max_workers=5) as executor:
        records = list(executor.map(capture, tasks))
    (ROOT / "data" / "manifest_matched.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
