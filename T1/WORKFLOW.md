# T1 workflow and data

```mermaid
flowchart LR
    I["Inputs<br/>Configuration, PVGIS, T2 profile and SpineOpt schema"] --> P["Hourly profiles<br/>Seven CSV files"]
    P --> I2["Importer<br/>Import profiles"]
    I2 --> H["Data Store<br/>Hourly data"]
    H --> D["Build input database<br/>Validate imported inputs and write inputs.sqlite"]
    I -. Configuration and source data .-> D
    D --> S["SpineOpt and HiGHS<br/>Dispatch and battery states"]
    S --> V["Validate results<br/>Three CSVs and two charts"]
    V --> A["Data Store<br/>Annual indicators"]
    A --> E["Exporter<br/>Annual comparison CSV"]
```

## Hourly input

**Hourly profiles** generates one CSV per input variable using `<variable>_<location>_<archetype>_<orientation>_<glazing>.csv`. `ZG` identifies Zagreb, `POS1` the office archetype, `J` south and `selected` the configured BIPV source. `NA` marks a field that does not apply. Each UTF-8, comma-separated CSV has 8,760 rows and two columns, `hour_cet` and the value. Timestamps mark one-hour interval starts in fixed CET (UTC+01:00).

| File variable | Value column | Meaning and unit |
|---|---|---|
| `load` | `load_kwh_m2` | Office electricity in kWh per m² of floor area per interval |
| `bipv` | `bipv_kwh_m2` | Available BIPV electricity in kWh per m² of glazing per interval |
| `price` | `price_eur_per_kwh` | Grid energy price in EUR per kWh |
| `present` | `present` | Vehicle connected during the interval, as 0/1 |
| `departing` | `departing_end` | Vehicle departing at the end of the interval, as 0/1 |
| `travel` | `travel_kwh` | Travel energy in kWh per vehicle, applied in the first interval away |
| `uncontrolled` | `uncontrolled_kw_per_vehicle` | Fixed mean grid-side charging power in kW per vehicle |

The `bipv_source` setting in `T1/config.json` selects the BIPV input.

| Value | Source |
|---|---|
| `t2` (default) | [Zagreb south-facing vertical a-Si glazing](../T2/results/profiles/bipv_ZG_POS1_J_aSi.csv). T1 transfers the hourly electricity per m² of whole glazing unchanged. |
| `demo` | The original T1 model. It sums direct, diffuse and ground-reflected irradiance from the archived PVGIS south-facing vertical plane and applies the configured 6% glazing efficiency. |

Both sources use the archived Zagreb PVGIS TMY month selection. The native **Import profiles** item maps the seven CSVs to time-series parameters in **Hourly data**. **Build input database** validates the schema, calendar, schedule, annual office demand and every BIPV value against the selected source. It multiplies BIPV yield by the configured whole-glazing area. To check the generated CSVs independently, run `python T1/scripts/validate_profile.py PATH_TO_PROFILES_DIRECTORY` from the repository root.

[Source comparison across four scenarios](results/bipv_source_comparison.csv). The demo reference is the [original T1 release](https://github.com/Roko55/bipv-v2g/releases/tag/t1). Both sources use the same demand, fleet, tariff and solver settings.

## SQLite and scenarios

| Item | Model contents |
|---|---|
| `model`, `temporal_block` | Deterministic `zg_office` model with an hourly time step |
| `node` | `building` with aggregate hourly demand and one storage node per vehicle |
| `unit` and flow relationships | Grid import, BIPV supply, and one charge and discharge link per vehicle. Parameters define hourly capacities, conversion efficiencies and costs. |
| Alternatives and scenarios | Shared `Base` parameters plus `no_vehicles`, `uncontrolled`, `smart_charging` or `v2g` overrides |
| `report` | Hourly unit flows and battery states. SpineOpt writes results to `results.sqlite` and the solver step exposes dispatch and status to the final validator. |

In a one-hour interval, mean power in kW has the same numerical value as energy in kWh. **Validate results** checks balances, limits, departures and costs. It writes the detailed tables and charts, and saves the annual metrics to **Annual indicators**. The native **Export annual comparison** item writes the annual CSV from that Data Store. The two Data Stores are local working databases and are refreshed each run.

The reference run uses Spine Toolbox 0.10.11 from PyPI with Python 3.12 on Ubuntu 24.04 in WSL. The validation checks all 35,040 hourly building balances and 3,915 vehicle departures across the four scenarios.

## Model assumptions and reproduction

The [2025 network tariff](https://www.hep.hr/ods/UserDocsImages/dokumenti/NTS01012025/poduzetnistvo_NTS_01012025.pdf#page=2) charges for each month's maximum grid import during the day tariff period. The model estimates that peak from hourly data and uses the [Eurostat Croatian business benchmark](https://ec.europa.eu/eurostat/databrowser/view/nrg_pc_205/default/table?lang=en) for the energy price. The weather source is [JRC PVGIS](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en) using [CM SAF SARAH-3](https://doi.org/10.5676/EUM_SAF_CM/SARAH/V003).

The reference environment uses `spinetoolbox==0.10.11` and `matplotlib==3.11.2`. The Julia environment is provisioned on Ubuntu 24.04 (native or WSL) with `bash T1/julia/setup-wsl.sh PATH_TO_VERIFIED_JULIA_ARCHIVE ABSOLUTE_PATH_TO_T1_JULIA` as root, using the [Julia 1.10.10 Linux archive](https://julialang.org/downloads/oldreleases/). For a Windows Toolbox launch, `BIPV_WSL_DISTRO` selects the distribution if it differs from `Ubuntu-24.04`. [SpineOpt license notices](data/licenses).

- **Command line.** The command `python T1/publish_results.py`, run from the repository root with the Toolbox Python environment, executes T1 and collects the six outputs in `T1/results/`. Ubuntu sessions without a desktop use `QT_QPA_PLATFORM=offscreen`.
- **Spine Toolbox.** The command `python T1/publish_results.py --prepare` creates the local Data Stores for a fresh checkout. The **Project** action (Shift+F9) runs the workflow after opening `T1/`. Keep `T2/` beside `T1/` when running the default source. The annual CSV appears under **Export annual comparison** and the other five outputs under **Validate results**.

The optimizer can produce different hourly charging schedules with the same optimal costs and monthly peaks.

## File provenance

`metadata.csv` records each tracked file's origin, recording date and SHA-256. Paths are relative to T1. The script version is an aggregate SHA-256 of the workflow, scripts and Julia environment files. The manifest excludes itself.

<details>
<summary>Qt libraries for a minimal Ubuntu 24.04 installation</summary>

```sh
sudo apt-get update
sudo apt-get install libegl1 libgl1 libdbus-1-3 libxkbcommon0 libxcb-cursor0 libglib2.0-0t64 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libxtst6 libasound2t64 libfontconfig1 libfreetype6 libnspr4 libnss3 libxkbfile1 fonts-dejavu-core
```

</details>

## Reference demo

On 2026-12-04 the [IEA EBC Annex 83 summer-school demo](https://doi.org/10.5281/zenodo.8013054) was reproduced with its bundled command-line scripts, data and energy-system template. ArchetypeBuildingModel 2.4.1 processed six archetypes. SpineOpt 0.6.12 with HiGHS then reported an optimal solution in all five rolling windows and wrote a result database that passed SQLite integrity checks. The demo used Python 3.11, Julia 1.10.10 and SpineInterface 0.11.0.

```text
Archive MD5 8a1a5c8219e70357b770654e0a45e5f1
process_archetype_buildings.jl sqlite:///archetypes.sqlite -spineopt sqlite:///input.sqlite
SpineOpt_for_Toolbox.jl sqlite:///input.sqlite sqlite:///output.sqlite
Window status OPTIMAL, OPTIMAL, OPTIMAL, OPTIMAL, OPTIMAL
output.sqlite integrity_check ok
```
