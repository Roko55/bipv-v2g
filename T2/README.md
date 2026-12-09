# T2 · Hourly BIPV window profiles

T2 provides 56 hourly electricity profiles for building-integrated photovoltaic (BIPV) windows and seven crystalline-silicon roof references. Zagreb (ZG), Osijek, Varaždin, Gospić, Rijeka, Split and Dubrovnik cover inland lowlands, mountainous Croatia and the northern, central and southern Adriatic. Each site has four vertical window orientations and two glazing scenarios.

## Reproduction

From the T2 project directory, with Python 3.12:

```sh
python -m pip install -r requirements.txt
python -m spinetoolbox --execute-only .
```

For the graphical workflow, start `python -m spinetoolbox .` in the same environment. Select **Execute → Project**, then select **Calculate and verify T2** and open **Results...** in **Properties**. The project reads the archived inputs, calculates the catalogue, verifies it and archives the outputs. A successful run reports `PASS`. Calculation and verification are offline once the dependencies are installed. The supplied catalogue is in `results/`. The plot reference environment uses Python 3.12 on Ubuntu and the pinned packages. On a headless Linux session, use `QT_QPA_PLATFORM=offscreen`. To check the supplied catalogue separately, run `python verify_profiles.py`.

## Data and method

- The weather archive uses [PVGIS 5.3](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/api-non-interactive-service_en), SARAH3 irradiation, ERA5 meteorology and the terrain horizon. The [typical meteorological year (TMY)](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/pvgis-5-tools/pvgis-typical-meteorological-year-tmy-generator_en) selects one source year for each month from 2005–2023. The Zagreb TMY is shared with the [T1 release](https://github.com/Roko55/bipv-v2g/releases/tag/t1) at commit `2a1bc28`.
- Solar position uses each archived UTC date and the PVGIS satellite observation offset. [pvlib](https://pvlib-python.readthedocs.io/en/v0.13.1/reference/generated/pvlib.irradiance.haydavies.html) projects the beam onto the surface and uses Hay–Davies for diffuse sky irradiance. Ground reflectance uses albedo 0.20. When the sun is behind the plane, the ground-reflection term uses diffuse horizontal irradiance as an approximation for shaded ground.
- Facades have a 90° tilt. Azimuths clockwise from north are J (south) 180°, I (east) 90°, Z (west) 270° and S (north) 0°. Each roof faces south at its PVGIS optimum tilt. The PVGIS north reference is 1° east of the modelled north plane.
- Cell temperature is `T_air + (NOCT − 20) × G_POA / 800` in °C, where `G_POA` is plane-of-array irradiance in W/m². Efficiency is `eta_STC × [1 + beta × (T_cell − 25)]`. Multiplying irradiance by this efficiency, 0.90 and one hour, then dividing by 1,000, gives net electrical energy in kWh/m². The fixed 10% loss factor represents combined inverter, wiring and soiling losses.

| Scenario | STC efficiency | Relative power coefficient per °C | NOCT | Source and assumptions |
|---|---:|---:|---:|---|
| a-Si window | 2.8% | −0.19% | 48 °C | [Onyx GL.01](https://onyxsolar.com/images/5.projects/142.sierra-E-facility/sierra-E-facility-curtain-wall-onyx-solar-pv-glass-photovoltaics-bipv-data.pdf) reports 28 Wp/m² of glazing and the coefficient. NOCT is assumed. |
| OPV window | 3.2% | +0.04% | 48 °C | [ASCA Grey film](https://solarmuseum.org/wp-content/uploads/2024/03/ASCA_Product_Information.pdf) supplies the coefficient, NOCT and active-film power range. Whole-glazing efficiency assumes 80% active coverage. |
| c-Si roof | 20.0% | −0.40% | 45 °C | Illustrative crystalline-silicon module. |

STC means standard test conditions and NOCT means nominal operating cell temperature. ASCA Grey reports 35–45 Wp/m² of active film. The model uses the midpoint of 40 Wp/m² and assumes 80% active coverage, giving 32 Wp/m² of whole glazing, or 3.2% at 1,000 W/m². The finished window's yield depends on its design.

## Output and validation

The UTF-8, comma-separated profiles follow `bipv_<site>_POS1_<orientation>_<technology>.csv`. Each has 8,760 one-hour intervals starting at `2025-01-01T00:00:00` and ending at `2025-12-31T23:00:00`. `hour_cet` marks the beginning of each interval in fixed CET (UTC+01:00). The final UTC sample wraps to the first CET interval. The 2025 labels align the profiles with T1 while solar geometry uses the original observation dates. `bipv_kwh_m2` is hourly electrical energy per m² of whole glazing, or per m² of module for the roof reference. `poa_w_m2` records the irradiance on that plane.

| File in `results/` | Contents |
|---|---|
| `profiles/` | 56 window profiles and seven roof references |
| `annual_and_seasonal_yield.csv` | Annual and seasonal electricity, December–February / June–August ratio, and reference yields |
| `pvgis_validation.csv` | Irradiation comparison for every site and plane |
| `south_facing_windows_by_location.png`, `winter_to_summer_yield.png` | Location and seasonal comparisons |
| `metadata.csv` | File origins, dates, workflow version and SHA-256 checksums |

The verifier checks every hourly profile and recalculates its energy conversion and annual and seasonal totals. The largest annual difference against PVGIS `seriescalc` for the same 12 source months is **4.88% for irradiation**. Applying the same T2 temperature and efficiency model to PVGIS irradiance gives a maximum difference of **4.90% for electrical yield**. Both meet the strict 10% criterion. The separate comparison against the 2005–2023 `PVcalc` irradiation average reaches **8.10%**. These comparisons evaluate irradiance and modelled electricity. Product-specific yield depends on measured module properties, local shading and effects such as angle-dependent transmission.

The [linked T1 workflow](../T1/WORKFLOW.md) uses the Zagreb south-facing a-Si profile by default. It transfers `hour_cet` and `bipv_kwh_m2` to its hourly import and scales the yield by whole-glazing area. The archived T1 release uses the PVGIS-based 6% demo source, which can also be selected in the linked workflow.

The input manifests in `data/` record the original PVGIS URLs and archive checksums. Metadata uses paths relative to the T2 project and the supplied catalogue paths also identify equivalent archived outputs. Source dates for PVGIS are the recorded capture dates. The metadata file's own checksum is omitted to avoid a self-reference.
