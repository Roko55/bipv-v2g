# BIPV and vehicle-to-grid research

This repository contains T1, a Spine Toolbox model of building-integrated photovoltaic windows (BIPV) and workplace electric vehicle charging in a synthetic Zagreb office.

## T1 · Zagreb office

The model compares four scenarios: no vehicles, immediate charging, smart charging and bidirectional charging (V2G). It uses direct PVGIS irradiance for a south-facing vertical plane and the 2025 calendar in fixed CET. SpineOpt and HiGHS calculate hourly electricity flows and battery states, accounting for energy charges, monthly peak demand and battery wear.

All four scenarios solved to optimality. The workflow checked 35,040 hourly building energy balances and verified the minimum battery energy at all 3,915 vehicle departures.

| Output | File |
|---|---|
| Annual costs, energy and peak power by scenario | [Annual comparison](T1/results/annual_comparison.csv) |
| Monthly demand peaks and charges | [Monthly peaks](T1/results/monthly_peaks.csv) |
| Hourly building, BIPV and grid power by scenario | [Hourly results](T1/results/hourly_results.csv) |
| Hourly battery energy and vehicle power | [Vehicle states](T1/results/vehicle_states.csv) |
| Workdays closest to the January and July median daily BIPV output | [Winter](T1/results/winter_workday.png) · [Summer](T1/results/summer_workday.png) |

[Workflow, data and reproduction](T1/WORKFLOW.md) · [File provenance](T1/metadata.csv)
