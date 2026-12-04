# BIPV and vehicle-to-grid research

Spine Toolbox workflows for building-integrated photovoltaics (BIPV) and bidirectional EV charging (V2G).

## T1 · Zagreb office

T1 compares a synthetic office with no EVs, immediate charging, smart charging and bidirectional EV charging. It uses PVGIS typical-year weather, the 2025 weekday calendar in fixed CET, and hourly estimates of energy, monthly peak demand and battery wear costs.

| Output | File |
|---|---|
| Annual costs, energy and peak power by scenario | [Annual comparison](T1/results/annual_comparison.csv) |
| Monthly demand peaks and charges | [Monthly peaks](T1/results/monthly_peaks.csv) |
| Hourly building, BIPV and grid power by scenario | [Hourly results](T1/results/hourly_results.csv) |
| Hourly battery energy and vehicle power | [Vehicle states](T1/results/vehicle_states.csv) |
| Workdays closest to the January and July median daily BIPV output | [Winter](T1/results/winter_workday.png) · [Summer](T1/results/summer_workday.png) |

Use **Download raw file** on GitHub for large CSVs.

[Sources and SHA-256 checksums](T1/metadata.csv) · [T1 v1.0 release](https://github.com/Roko55/bipv-v2g/releases/tag/t1-v1.0)

### Run T1

1. Install Spine Toolbox 0.10.11 and Matplotlib 3.11.2 in the same Python environment.
2. On Windows, run `T1/julia/setup-wsl.sh` as root in Ubuntu 24.04 on WSL with the verified [Julia 1.10.10 Linux archive](https://julialang.org/downloads/oldreleases/) and the absolute path to `T1/julia` as seen from WSL. Set `BIPV_WSL_DISTRO` before launch if the distribution name differs from `Ubuntu-24.04`.

- **Spine Toolbox.** Open `T1/` and select **Project** (Shift+F9). Find the six outputs under **Validate and export → Properties → Results...**, in the newest run.
- **Command line.** From the repository root, run `python T1/publish_results.py` with the Toolbox Python. It runs T1, copies the six files from the new output archive to `T1/results/` and records their checksums in `T1/metadata.csv`.

The checksums identify the published run. The optimizer can return different hourly charging schedules with the same optimal costs and monthly peaks.

The [2025 network tariff](https://www.hep.hr/ods/UserDocsImages/dokumenti/NTS01012025/poduzetnistvo_NTS_01012025.pdf#page=2) charges for each month's maximum grid import during the day tariff period. The model approximates the applicable metering interval with hourly data and uses the [Eurostat Croatian business benchmark](https://ec.europa.eu/eurostat/databrowser/view/nrg_pc_205/default/table?lang=en) for the energy price. Weather comes from [JRC PVGIS](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en) using [CM SAF SARAH-3](https://doi.org/10.5676/EUM_SAF_CM/SARAH/V003). [SpineOpt license notices](T1/data/licenses).

## Project layout

Each task has its own Spine Toolbox folder, metadata and results. Add T2–T5 alongside T1 as they are published, and record any upstream task inputs by release tag and checksum. Use release assets for large datasets.
