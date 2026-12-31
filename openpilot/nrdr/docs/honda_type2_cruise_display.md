# Honda Type 2 cruise-set display (imperial)

**Current behavior:** openpilot-owned cruise targets use whole mph or km/h. A 75.9 mph SET selects 75 mph (120.7008 km/h), subject to the configured preset and controller bounds. Percentage offsets apply before flooring: 55 mph + 15% selects 63 mph. The wire encoding below is for the cluster only. Other legacy whole-km/h clusters retain the existing 0.6233 / 0.0995 display calibration; direct-mph clusters need no conversion. Factory-owned speed readbacks, measured speed and continuous control calculations are not rounded down.

## Legacy imperial SET display

At 55 mph + 13%, the target is 62 mph, not 62.15. With a 62 mph target, a Clarity driver reported a 63 mph SET readout while the transmitted display byte was 100 km/h. Both 99 and 100 round back to 62 in the legacy display model. For openpilot-owned SET, use the nearest calibrated byte, `round((mph - 0.0995) / 0.6233)`, which gives 99. This is a display encoding, not a change to cruise speed. The physical result still needs confirmation. Type 2 uses **100** at the same target, as measured below.

## Original Pilot sweep

The Nidec Pilot's cluster and the C3X do not round the same input. The C3X displays mph from the fractional cruise setpoint; the dash receives an integer in `ACC_HUD.CRUISE_SPEED`. In a December 13, 2026 Pilot sweep, MVL advanced the setpoint in 1.6 km/h steps. Dividing the transmitted integer km/h by **1.61**, then rounding to the nearest mph, reproduced **all 51** reported cluster readings from 40 through 90 mph. This is an empirical display model, not a claim about Honda's firmware or the car's actual speed.

| C3X set (mph) | Setpoint (km/h) | Old wire (km/h) | Observed dash (mph) | Corrected wire (km/h) |
| ---: | ---: | ---: | ---: | ---: |
| 43 | 68.8 | 69 | 43 | 69 |
| 44 | 70.4 | 70 | 43 | 71 |
| 62 | 99.2 | 99 | 61 | 100 |
| 85 | 136.0 | 136 | 84 | 137 |
| 87 | 140.8 | 141 | 88 | 140 |

The stock set-speed display keeps its existing wire value if the dash model already shows the requested mph. Otherwise it encodes the requested whole mph back to whole km/h using 1.61. This is downstream of cruise control: it does not change the selected speed, planner, actuator requests, cruise buttons, actual-speed readout or Clarity conversion. Metric, disabled/blank/special codes and alternate GPS/lead/cluster readouts keep their existing behavior.

**Scope:** measured on `HONDA_PILOT` (also the fingerprint for the 2019–25 Passport). The same whole-km/h correction is enabled for `HONDA_RIDGELINE`, `HONDA_ODYSSEY`, the Bosch `HONDA_ACCORD` (including Hybrid), and the 2019–22 `HONDA_INSIGHT` identified in the [dashboard-family notes](ptm_settings_plan_2026-11-14.md). Carryover is based on the reported dashboard family and software wire units; those clusters have not been independently measured here. Newer Pilot, Odyssey and 11th-generation Bosch Accord variants that already send mph in imperial mode need no km/h conversion. The Taiwan Odyssey uses the metric path. Stock ACC still owns its display wherever openpilot does not transmit it.

**Verification:** `opendbc/sunnypilot/car/honda/tests/test_type2_cruise_display.py` carries the sweep and checks reserved codes, alternate displays and packed frame isolation. A follow-up comparison of ordinary selected speeds on each cluster is still needed for physical validation; no high-speed driving is required.
