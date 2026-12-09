"""Capture missing PVGIS input snapshots and write their provenance manifests."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date
import gzip
import hashlib
from http.client import IncompleteRead, RemoteDisconnected
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
API = "https://re.jrc.ec.europa.eu/api/v5_3"
AZIMUTH_PVGIS = {"J": 0, "I": -90, "Z": 90, "S": 180}
DATABASE = "PVGIS-SARAH3"
PERIOD = {"startyear": 2005, "endyear": 2023}


def sites():
    with (ROOT / "locations.csv").open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def request_url(endpoint, site, **kwargs):
    params = {"lat": site["lat"], "lon": site["lon"], "raddatabase": DATABASE, "usehorizon": 1,
              "outputformat": "json", **kwargs}
    return f"{API}/{endpoint}?{urlencode(params)}"


def request_bytes(url):
    for attempt in range(4):
        try:
            request = Request(url, headers={"User-Agent": "BIPV-T2-research/1.0"})
            with urlopen(request, timeout=70) as response:
                body = response.read()
                json.loads(body)
                return body
        except (HTTPError, URLError, TimeoutError, IncompleteRead, RemoteDisconnected) as error:
            if attempt == 3 or (isinstance(error, HTTPError) and error.code not in (429, 500, 502, 503, 504, 529)):
                raise RuntimeError(f"PVGIS request failed: {url}") from error
            time.sleep(2**attempt)


def capture(task):
    kind, site, plane, url, path = task
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(gzip.compress(request_bytes(url), mtime=0))
    payload = json.loads(gzip.decompress(path.read_bytes()))
    record = {
        "kind": kind, "site": site, "plane": plane, "source_url": url,
        "snapshot": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "date": date.fromtimestamp(path.stat().st_mtime).isoformat(),
    }
    if kind == "tmy":
        if len(payload["outputs"]["tmy_hourly"]) != 8760:
            raise ValueError(f"{site}: expected 8,760 TMY timestamps")
    elif "H(i)_y" not in payload["outputs"]["totals"]["fixed"]:
        raise ValueError(f"{site}/{plane}: annual plane irradiation missing")
    print(f"Captured {kind} {site} {plane}", flush=True)
    return record


def tmy_tasks():
    # Zagreb uses the original T1 request with PVGIS defaults.
    return [
        ("tmy", site["site"], "horizontal",
         f"{API}/tmy?lat={site['lat']}&lon={site['lon']}&outputformat=json"
         if site["site"] == "ZG" else request_url("tmy", site, **PERIOD),
         ROOT / "data" / "tmy" / f"{site['site']}.json.gz")
        for site in sites()
    ]


def benchmark_tasks():
    tasks = []
    for site in sites():
        for plane, aspect in AZIMUTH_PVGIS.items():
            path = ROOT / "data" / "pvgis_reference" / f"{site['site']}_{plane}.json.gz"
            url = request_url("PVcalc", site, peakpower=1, loss=0, angle=90, aspect=aspect)
            tasks.append(("vertical_pvgis", site["site"], plane, url, path))
        path = ROOT / "data" / "pvgis_reference" / f"{site['site']}_roof.json.gz"
        url = request_url("PVcalc", site, peakpower=1, loss=0, optimalinclination=1, aspect=0)
        tasks.append(("roof_pvgis", site["site"], "roof", url, path))
    return tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("tmy", "benchmarks"))
    args = parser.parse_args()
    tasks = tmy_tasks() if args.group == "tmy" else benchmark_tasks()
    with ThreadPoolExecutor(max_workers=5) as executor:
        records = list(executor.map(capture, tasks))
    payload = json.dumps(records, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "data" / f"manifest_{args.group}.json").write_text(payload, encoding="utf-8")


if __name__ == "__main__":
    main()
