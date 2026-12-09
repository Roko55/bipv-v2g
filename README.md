# BIPV and vehicle-to-grid research

This repository contains two linked research tasks. T1 is a Spine Toolbox model of building-integrated photovoltaic windows (BIPV) and workplace electric vehicle charging in a synthetic Zagreb office.

## T1 · Zagreb office

The model compares four scenarios: no vehicles, immediate charging, smart charging and bidirectional charging (V2G). It uses the T2 profile for south-facing vertical a-Si glazing in Zagreb on the 2025 calendar in fixed CET. The original 6% PVGIS-based demo is available through the T1 configuration. SpineOpt and HiGHS calculate hourly electricity flows and battery states, accounting for energy charges, monthly peak demand and battery wear.

All four scenarios solved to optimality. The workflow checked 35,040 hourly building energy balances and verified the minimum battery energy at all 3,915 vehicle departures.

| Output | File |
|---|---|
| Annual costs, energy and peak power by scenario | [Annual comparison](T1/results/annual_comparison.csv) |
| BIPV source comparison for all four scenarios | [Demo and T2](T1/results/bipv_source_comparison.csv) |
| Monthly demand peaks and charges | [Monthly peaks](T1/results/monthly_peaks.csv) |
| Hourly building, BIPV and grid power by scenario | [Hourly results](T1/results/hourly_results.csv) |
| Hourly battery energy and vehicle power | [Vehicle states](T1/results/vehicle_states.csv) |
| Workdays closest to the January and July median daily BIPV output | [Winter](T1/results/winter_workday.png) · [Summer](T1/results/summer_workday.png) |

[Workflow, data and reproduction](T1/WORKFLOW.md) · [File provenance](T1/metadata.csv)

## T2 · Hourly BIPV window profiles

The catalogue covers seven Croatian locations, four window orientations and two glazing scenarios. It includes a south-facing roof reference for each location. The hourly profiles use the same fixed CET calendar as T1.

[T2 workflow, sources and assumptions](T2/README.md) · [Annual and seasonal yield](T2/results/annual_and_seasonal_yield.csv) · [PVGIS validation](T2/results/pvgis_validation.csv) · [File provenance](T2/results/metadata.csv)

![South-facing BIPV windows by location](T2/results/south_facing_windows_by_location.png)

The validation workflow regenerates the T2 catalogue and tests both BIPV sources through the native T1 importer, SQLite input builder and optimizer. Both modes use the same monthly demand charges and model settings.
