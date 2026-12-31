# Civic Experimental PCM: pedal-like gas/brake transition

Applies to the Civic without interceptor on the Nidec Experimental PCM controller. Code: `opendbc/car/honda/civic_pcm.py` (`PedalLaw`, `road_load_fraction`), wired in `opendbc/car/honda/carcontroller.py`. Switch: `HondaCarConfig.civic_pcm_pedal_law`, default on; off restores the speed-target law. Analysis: `C:\Openpilot Workspace\analysis\civic-pcm-2026-11-28`.

## 2026-11-29 revision: corrections after routes 35 and 36

Road baseline for this revision: parent `34d53f96ee`, opendbc `8c2cdf591`, routes 35 and 36, ECON button off after the first 95 s. Analysis: `analysis/civic-pcm-2026-11-29/REPORT.md`.

- Free cruise was recognised 17% of the time. The producer required `sm.all_checks`, whose rate check on the polled `selfdriveState` is controlsd's own loop rate and fails below 80 Hz; the loop ran at a median 78 Hz. The flag matched that check on 99.7% of free-cruise loops. `selfdriveState` now has to be alive and valid; the other four inputs keep the full check.
- The grade-only allowance held the brake back but zeroed the PCM target, which released the throttle at once (23 s on these routes). The target is now left to the law, so the gas ceiling stays the planner request's. This replaces "withheld friction means coast, never replacement throttle" in the evening revision below.
- 63 of 74 brake episodes began below 8 counts and 34 never exceeded 7. A first command below 8 counts is now held back for any request above −0.30 m/s², with or without a lead, at 10 m/s and above. This replaces "withheld only within that transition" in the evening revision below.
- Lift-off ramped from the +10 km/h drive lead, where the PCM ignores the target: a median 2.8 s before it reached the PCM's acceleration-mode line. The ramp now starts 2 km/h above the estimated PCM speed. The return to drive is no longer ramped.
- The near-set band was ±1.5 km/h around an estimate that reads high; holding its set the PCM read +0.5 to +3.0 km/h. The band is now −1.5 to +3.0 km/h.

Command-level replay on routes 35 and 36: brake episodes 74 to 30, brake command above zero 15.7% to 6.0% of the time, zero PCM target 266 s to 95 s. Not established: the car's response, and anything with the ECON button off beyond these two routes. With ECON off the PCM answered a falling target with about a tenth of the throttle change measured with ECON on (0.27 against 2.6 counts per 0.1 s at 0.2 km/h per 0.1 s), so lift-off sheds little there. No firmware-in-the-loop run.

## Evening revision: fewer lift-off switches and a downhill coast window

The sections below this revision describe the **first** pedal-like law. Its road baseline is parent `bd24c4fe45`, opendbc `b81bc997f`, routes 33/34, physical ECON on. The evening report counted 218 switches into lift-off in 25 minutes and 23 grade-only brake episodes. These are observations on the *previous* law, not results for this revision.

- Gas follows the planner's acceleration, without the added speed-error gain or acceleration integral. The table only scales the bounded gas allowance: it no longer decides that the car overshot a request beyond the table. No new low-speed acceleration map is inferred from two drives.
- Lift-off uses uncapped demand: below −0.10 m/s², or measured filtered acceleration more than 0.15 above request. Small oscillations do not retrigger it; in confirmed free cruise near the factory set speed, leave a positive-request approach to the PCM. The comfort lead changes by at most 0.2 km/h per 100 ms relative to wheel speed. Its lower target is 1 km/h below a conservative estimate of PCM speed (transmission speed × 1.041), not 1 km/h below wheel speed. The ECU's actual learned factor and internal mode are not broadcast. A material slowdown does not wait for the comfort ramp. With no lead and fresh free-cruise data only, a small gas allowance already on the wire can taper briefly through zero; it cannot start propulsion for a negative request.
- Only grade-dependent braking in confirmed, fresh, unobstructed cruise at or above 10 m/s gets the 2 mph allowance above the **planner's** cruise speed. Ordinary friction authority returns progressively through +2.5 mph. A new command under eight counts is withheld only within that transition, not indefinitely. Withheld friction means **coast**, never replacement throttle. The brake-light bit continues to follow the actual brake command. Lead, stopping, AEB/FCW, stale data, override, and planner slowdown at or below −0.30 m/s² bypass the allowance. The previous road-load offset and low-speed branch remain; this does not claim a change to a different car or controller.

Verification: synthetic controller tests examine outgoing brake and PCM messages, including a lead arriving during the allowance. They are not a prediction of stopping distance or smoothness. No morning drives replayed. ECON, cruise mismatch calibration, and saved preferences are not changed. Firmware-in-the-loop and vehicle response remain unverified. To restore the previous experimental behavior, restore the parent and submodule pair above; switching this law off selects the older speed-target controller, **not** the evening baseline.

## Problem (first revision)

Measured on route `00000031--0fa3f0ec26`, 2026-11-28 (686 s in control above 18 mph):

| | Speed-target law | Clarity with pedal, 2026-11-14 |
|---|---|---|
| Brake command on | 27.9% of the time, 5.1 episodes per minute | 3.9%, 0.4 per minute |
| Planner request at brake onset | zero or positive in 26 of 58 | below −0.3 m/s² in 5 of 5 |
| Propulsion when the brake comes on | part throttle, cut in the same tick | at zero for 2.1 s already |
| `PCM_GAS` with a positive request | 190 or more 83% of the time | not applicable |

The brake decision used `request + g·sin(pitch)` with no road load, every brake command forced `PCM_SPEED = 0`, and `PCM_GAS` did not carry the amount of acceleration wanted.

## What the law does

1. Brake: the command is reduced by road load, the interceptor path's wind-brake curve at factor 1 (`nidec_brake_command`), with or without a lead. The eligibility flag and coast credit are not used. The learned wind factor is not used. The brake-gain fit is frozen while the offset applies.
2. Lift-off: for a negative request, or acceleration above the request by 0.05 m/s², `PCM_SPEED` is set a small lead from speed, `10 km/h per m/s²` of acceleration error, limited to −6 to +1.4 km/h. That keeps the PCM in its hold mode, where the lead acts as a throttle rate, instead of its release mode.
3. Drive: `PCM_SPEED` is 10 km/h above speed, which keeps the PCM in its acceleration mode, and `PCM_GAS` is the requested acceleration as a share of the PCM's ceiling at that speed.
4. Cap: the request is limited to that ceiling (0.76 m/s² at 30 km/h falling to 0.49 at 122 km/h) before it is commanded or integrated.
5. Integral: 0.25 1/s on acceleration error, clamped to ±0.15 m/s², frozen while braking, lifting off or saturated.
6. Speed error: 0.25 m/s² per m/s of (planner's present speed − speed), limited to ±0.3 m/s², added to the propulsion command only. Same error signal as the interceptor's Personal Pedal controller and its Econ highway gain, without that controller's integral. Before this change the non-interceptor path had no speed-error term: long control was feedforward only (`kiV` 0, request equal to the plan), and Personal Pedal requires the interceptor.

A request at or below −0.5 m/s² releases the throttle at once, as before. Any brake command above zero still sends `PCM_SPEED = 0` and `PCM_GAS = 0`. Below 6 m/s the speed-target law is unchanged; the two are blended up to 10 m/s. Launch, stopping, override, AEB and reference-freshness handling are unchanged.

## Where the numbers come from

Lead thresholds, the ceiling and the lift-off gain are from emulator probes of the 37805-5AJ-A520 firmware (`PCM_FIRMWARE_LAW_20261109.md`, section "accel-command law"): acceleration steps tracked within about 0.02 to 0.06 m/s², 1.3 to 3.4 s up and 0.3 to 1.7 s down, at 60 to 122 km/h. The integral gain is between the two probed settings (0 and 0.5). The road-load curve is the one the interceptor path uses; measured Civic lift-off retardation was 0.3 to 0.6 m/s² at highway speed on few samples.

## Command-level replay on the recorded drives

Same request, speed and measured acceleration as recorded under the speed-target law. Not a prediction of the car's motion.

| | Route 31, before | Route 31, replayed | Route 30, before | Route 30, replayed |
|---|---|---|---|---|
| Brake command on | 27.9% | 6.8% | 11.5% | 0.6% |
| Brake episodes | 58 | 16 | 15 | 2 |
| Planner request zero or positive at onset | 26 | 2 | 10 | 0 |
| `PCM_GAS` at 190 or more, positive request | 68% | 66% | 83% | 67% |
| Correlation of `PCM_GAS` with the request | +0.23 | +0.57 | +0.31 | +0.57 |

On these recordings the car ran a mean 0.4 to 0.6 m/s under the planner's speed, so the speed-error term is positive most of the time (mean +0.11 and +0.14 m/s²) and keeps `PCM_GAS` high. Without that term the replay gives 51% and 38% at 190 or more and a correlation of +0.73.

## Not established

- Closed-loop behaviour on the car or on the firmware-in-the-loop bench. Nothing here has driven.
- Behaviour with ECON on. The probes did not exercise the ECON throttle stages; on 2026-11-28 the PCM delivered a third to a half of the requested acceleration at full allowance with ECON on.
- Behaviour within a few km/h of the PCM's own set speed, where the PCM limits the target itself.
- Mode chatter from accelerometer noise around zero error (the probes were noise-free).
- With a lead the first brake count now waits for road load, as on the interceptor path. PCM lift-off takes longer than a pedal's, so requests between lift-off and −0.5 m/s² arrive later than before.
- Controller-level tests. The pure law has 12 tests (`tests/test_civic_pcm_pedal_law.py`); the existing Civic PCM regressions run with the switch off and still describe the speed-target law. The wiring in `carcontroller.py` compiles but has not been executed.
- The speed-error gain with the PCM's lag. A proportional gain of 0.25 1/s against a 1.5 to 2 s lag leaves a comfortable margin on paper; it has not been run.

## Test order

1. `pytest opendbc/car/honda/tests`.
2. Firmware-in-the-loop bench with the real carcontroller on the two recorded windows (route 31, 536 to 556 s and 589 to 611 s) and the standard scenarios, ECON on and off.
3. Supervised drive on a clear road, ECON off first.

## Rollback

Set `civic_pcm_pedal_law` to false in `HondaCarConfig`, or revert the opendbc commit.
