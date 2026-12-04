# BIPV and workplace EV charging

## T1 · Zagreb office

T1 is an hourly model of a synthetic Zagreb office with building-integrated photovoltaic (BIPV) glazing and five electric vehicles. It compares no vehicles, immediate charging, smart charging and vehicle-to-building operation (V2G). The objective includes imported electricity, monthly network demand charges and battery wear. It uses a PVGIS typical meteorological year with a 2025 weekday calendar in fixed CET.

## Run

1. Install Spine Toolbox 0.10.11 and ensure that Matplotlib is available in its Python environment.
2. On Windows, prepare Ubuntu 24.04 in WSL with `T1/julia/setup-wsl.sh`. Pass the Linux Julia 1.10.10 archive and the absolute path to `T1/julia` as arguments. Set `BIPV_WSL_DISTRO` before starting Toolbox if the distribution name differs from `Ubuntu-24.04`.
3. Open the `T1/` folder as a project in Spine Toolbox and click **Project** (Shift+F9).
4. Select **Validate and export → Properties → Results...**. The latest timestamped folder contains the annual comparison, monthly peaks, hourly building results, vehicle states and two workday charts. Inputs and solver logs are archived under their respective blocks.

## Results

- [Annual comparison](results/annual_comparison.csv)
- [Winter workday](results/winter_workday.png) and [summer workday](results/summer_workday.png)
- [Sources and SHA-256 checksums](metadata.csv)

The published files come from the tagged model's **Validate and export** block. From the repository root, run `python tools/publish_results.py --run` with the Toolbox Python to execute T1 and copy the verified public files. After a successful GUI run, omit `--run` to copy its latest artifacts and record their hashes. The detailed output tables remain in the local Toolbox archives. Chart dates are selected by daily available BIPV generation closest to the workday median for January and July.

The [2025 network tariff](https://www.hep.hr/ods/UserDocsImages/dokumenti/NTS01012025/poduzetnistvo_NTS_01012025.pdf#page=2) applies a demand charge to each month's maximum hourly grid import during the day tariff period. The hourly model approximates the applicable metering interval. The office demand shape is synthetic, and the energy price is anchored to the [Eurostat Croatian business benchmark](https://ec.europa.eu/eurostat/databrowser/view/nrg_pc_205/default/table?lang=en) for customers consuming 20–499 MWh per year.

### Third-party material

The weather snapshot comes from the European Commission Joint Research Centre's [Photovoltaic Geographical Information System](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en), using [CM SAF SARAH-3](https://doi.org/10.5676/EUM_SAF_CM/SARAH/V003) surface radiation data. Sources and the versioned SpineOpt template are identified in `metadata.csv`. The SpineOpt license notices are in [T1/data/licenses](T1/data/licenses).
