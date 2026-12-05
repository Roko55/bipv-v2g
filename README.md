# BIPV and vehicle-to-grid research

Spine Toolbox workflows for building-integrated photovoltaics (BIPV) and bidirectional EV charging (V2G).

## T1 · Zagreb office

T1 compares a synthetic office with no EVs, immediate charging, smart charging and bidirectional EV charging. It uses direct PVGIS irradiance for a south-facing vertical plane, the 2025 weekday calendar in fixed CET, and hourly estimates of energy, monthly peak demand and battery wear costs.

| Output | File |
|---|---|
| Annual costs, energy and peak power by scenario | [Annual comparison](T1/results/annual_comparison.csv) |
| Monthly demand peaks and charges | [Monthly peaks](T1/results/monthly_peaks.csv) |
| Hourly building, BIPV and grid power by scenario | [Hourly results](T1/results/hourly_results.csv) |
| Hourly battery energy and vehicle power | [Vehicle states](T1/results/vehicle_states.csv) |
| Workdays closest to the January and July median daily BIPV output | [Winter](T1/results/winter_workday.png) · [Summer](T1/results/summer_workday.png) |

Use **Download raw file** on GitHub for large CSVs.

[Workflow and data](T1/WORKFLOW.md) · [File provenance](T1/metadata.csv) · [T1 releases](https://github.com/Roko55/bipv-v2g/releases)

### Run T1

1. In a Python 3.12 environment, install `spinetoolbox==0.10.11` and `matplotlib==3.11.2` from PyPI.
2. In Ubuntu 24.04 (native or WSL), run `T1/julia/setup-wsl.sh` as root with the verified [Julia 1.10.10 Linux archive](https://julialang.org/downloads/oldreleases/) and the absolute Linux path to `T1/julia`. When launching Toolbox from Windows, set `BIPV_WSL_DISTRO` if the distribution name differs from `Ubuntu-24.04`.

- **Command line.** From the repository root, run `python T1/publish_results.py` with the Toolbox Python. On Ubuntu without a desktop session, set `QT_QPA_PLATFORM=offscreen`. The command runs T1 and collects all six outputs in `T1/results/` with checksums in `T1/metadata.csv`.
- **Spine Toolbox.** For a new checkout, run `python T1/publish_results.py --prepare` once to create the local Data Stores. Open `T1/` and select **Project** (Shift+F9). The newest run provides the annual CSV in **Export annual comparison** and the other five files in **Validate results**.

The checksums identify the published run. The optimizer can return different hourly charging schedules with the same optimal costs and monthly peaks.

The [2025 network tariff](https://www.hep.hr/ods/UserDocsImages/dokumenti/NTS01012025/poduzetnistvo_NTS_01012025.pdf#page=2) charges for each month's maximum grid import during the day tariff period. The model approximates the applicable metering interval with hourly data and uses the [Eurostat Croatian business benchmark](https://ec.europa.eu/eurostat/databrowser/view/nrg_pc_205/default/table?lang=en) for the energy price. Weather comes from [JRC PVGIS](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en) using [CM SAF SARAH-3](https://doi.org/10.5676/EUM_SAF_CM/SARAH/V003). [SpineOpt license notices](T1/data/licenses).

## Project layout

Each task has its own Spine Toolbox folder, metadata and results. Add T2–T5 alongside T1 as they are published, and record any upstream task inputs by release tag and checksum. Use release assets for large datasets.
