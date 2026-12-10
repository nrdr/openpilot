from __future__ import annotations

import math
from collections import deque
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import capnp

from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.common.simple_kalman import KF1D
from openpilot.nrdr.features.radar import radar_point_status
from openpilot.nrdr.features.radar.radar_camera_slow_bound import CameraSlowBound
from openpilot.nrdr.features.radar.radar_camera_witness import (CAMERA_PROB_MIN, RADAR_TO_CAMERA, TREND_SAMPLES,
                                                               CameraWitness, camera_contradiction, camera_passed_ratio,
                                                               closing_ttc, range_slope, urgent)

if TYPE_CHECKING:
  from openpilot.selfdrive.controls.radard import KalmanParams

_LEAD_ACCEL_TAU = 0.6
# Bosch-A lead-accel extrapolation bounds (2026-10-22). This Track is only built by BoschALeadPolicy, so both are
# Bosch-A only; the generic radard Track is untouched. The MPC extrapolates a radar lead as
# aLeadK * exp(-aLeadTau * t^2 / 2). A hard-braking lead decays aLeadTau toward 0 (update(0.0) below) while the KF
# accel can run past -3 m/s^2 on a rail/rejoin vLead step, so the MPC held a large phantom decel over the whole
# horizon. Evidence (replay only, no road validation): window (a) 206-208.2 s of the investigated route, MPC obstacle
# distance replays with each bound applied in isolation (patch_tau, patch_akc). Neither changes dRel/vRel/vLead, the
# KF state or which track is selected (D-048 arbitration reads dRel/vRel, not aLeadK).
#   BOSCH_A_LEAD_ACCEL_TAU_MIN: the published aLeadTau never decays below this (s^-2 in the MPC exponent).
#   BOSCH_A_LEAD_ACCEL_MIN: the published aLeadK is clamped below at this; the KF itself is not. Cost: a lead that
#     really brakes harder than -3 m/s^2 is extrapolated at -3; its real slowdown still arrives through vLead/dRel.
BOSCH_A_LEAD_ACCEL_TAU_MIN = 0.3
BOSCH_A_LEAD_ACCEL_MIN = -3.0
V_EGO_STATIONARY = 4.0
HONDA_BOSCH_A_LOW_SPEED_MIN_COUNT = 3
HONDA_BOSCH_A_CHALLENGER_STALE_CYCLES = 2
HONDA_BOSCH_A_GROSS_DISTANCE_STALE_CYCLES = 3
HONDA_BOSCH_A_GROSS_DISTANCE_M = 25.0
# In-path radar keep (route 11c8fa231c0499ed/0000009e--9704dd1da2 seg 24, replay of radard at fd3b0ec99d by Job,
# 2026-11-06; level: replay / limited road evidence). Track 39 (dRel 28.1, yRel -0.86, vRel -7.9, cnt 342) was a real
# in-path closing lead; the model lead's x jumped 33 -> 50.6 m and the relaxed match in match_vision_to_track failed
# on the gap alone, so the preferred track was dropped and aLeadK flipped -3.0 -> +0.33. Deleting a real radar lead
# is worse than publishing a degraded one (repo rule), so when the relaxed vision match fails, a preferred track
# that is still in lane, still closer than the vision lead, and still closing is kept rather than dropped. Release
# is normal: when the track leaves lane, stops closing, or disappears, the old path runs.
#   KEEP_Y_MAX: in-lane bound in the radar frame (ego-centred). First set to 1.5; Job's camera stills of the census
#   events at |yRel| 1.44-1.5 (2026-11-06) showed two next-lane cars kept (7b i5143 box truck right lane, 71 i16009
#   left lane) and three real in-lane leads, so |yRel| cannot separate them near 1.5. 1.2 drops all five back to the
#   old behavior and still holds the route-9e track for ~1 s (its yRel reached -1.06 at -5.36 s, -1.45 at -5.0 s).
#   KEEP_VREL_MAX: closing bound; 0.0 m/s means the track must be closing, not holding or separating.
#   KEEP_VLEAD_MIN: the kept track must not itself be moving toward us. Job's census of all 46 keep events over
#   pool14 + r99 + r9b (2026-11-06, replay + camera stills): the only two with vEgo+vRel < -1 were cross traffic seen
#   while stopped at an intersection (route 72 i2493 at -6.6 m/s, route 7e i5814 at -9.0 m/s); every other event was
#   >= -0.24. n=46, so this separates the sample, it is not proof it generalizes.
KEEP_Y_MAX = 1.2
KEEP_VREL_MAX = 0.0
KEEP_VLEAD_MIN = -1.0
# Bosch-A urgency on a point with no direct speed reading (b1 seg14 47.7 s, 11c8fa231c0499ed/000000b1--c417f37f1c;
# parser replay on logged CAN, and logged radarState/carControl). Track 4 at 69-59 m was measured closing at 11.7 m/s,
# then for 0.75 s the parser had no direct reading and published its floor estimate, vRel -31 -> -8.4. On that floor
# the reversal/weak-lead bounds took it as urgent (TTC 2.2 s) and dropped their weight at once; leadOne read vRel -21,
# vLead 0, and the plan ramped to -3.5 for about 1 s until Peter pressed the gas. Its own last reading and its range
# slope (-9 to -15) both put TTC above 4 s. So while the parser marks a point unmeasured, the urgency TTC uses the
# last direct reading if it is no older than URGENT_LAST_DIRECT_S, else the published vRel as before. The range slope
# is not used: on b1 its 82 -> 69 m reflector hop read -17 to -22 and kept the lead urgent 47.80-48.45 s (probe), while
# the last reading alone keeps TTC 5.1-5.9 s. Cost (Peter chose it, 2026-11-08): a lead that starts closing faster while
# unmeasured is judged on a reading up to 1 s old. Only the urgency test moves: the published point, its vRel and dRel
# are untouched, and dRel < 30 m stays urgent. One event, one road (limited road evidence).
URGENT_LAST_DIRECT_S = 1.0
# Held-vRel range-slope bound (scratch candidate, 2026-11-11; level: replay only, not road tested). Scorecard episode 26,
# route 00000071--37216af48f seg 9 (t0_ns 763779770390, labeled PHANTOM by the owner): track 58 at 81.6 -> 84.7 m. The
# parser marked the point NOT measured (track.direct False) for ~1.8 s and held vRel at exactly -9.51 while the track's own
# range slope was +1.6..+2.5 m/s (the gap opening); the planner braked to -1.11. Counter-example that must not change:
# REAL episode 292 (000000a4--34c412c0ef seg 16): direct True throughout, range slope -1.5..-5.8 agreeing with vRel.
# So while the parser is holding (not measuring) a far point's vRel and the point's own range is flat or opening while the
# held vRel says it closes fast, the published vRel/vLead/vLeadK are raised to the range slope (capped at 0) less a margin,
# never lowered; dRel, aLeadK and the point are untouched. The radar's own measurement wins the cycle `direct` returns.
# The existing urgency test (urgency_v_rel + witness urgent(): range < 30 m or TTC < 4 s) vetoes it.
#   HELD_VREL_MIN_D: far leads only (m); ep26 was 81-85 m.
#   HELD_VREL_CLOSING: the published vRel must be at or below this (m/s); ep26 -9.51.
#   HELD_VREL_SLOPE_MIN: range slope at or above this = flat or opening (m/s); ep26 +1.6..+2.5, ep292 <= -1.5.
#   HELD_VREL_DISAGREE: slope - vRel must be at least this (m/s); ep26 11-12.
#   HELD_VREL_MIN_S: the condition must hold continuously this long before the bound acts (s).
#   HELD_VREL_MARGIN: the bound is min(slope, 0) - margin (m/s); ep26 gives about -1.0.
# One event, one road; the numbers are shaped on ep26 and ep292 only.
HELD_VREL_SLOPE_BOUND_ENABLED = True
HELD_VREL_MIN_D = 50.0
HELD_VREL_CLOSING = -4.0
HELD_VREL_SLOPE_MIN = -1.0
HELD_VREL_DISAGREE = 8.0
HELD_VREL_MIN_S = 0.3
HELD_VREL_MARGIN = 1.0
# Near-range newborn disagreement bound (C-016; scratch candidate, level: replay only, not road tested; default OFF).
# Route 11c8fa231c0499ed|0000014c--908c27a58d, segments 15-17: the car braked about -2.1 m/s^2 for about 1 s three times (t = 950.0,
# 968.3 and 1041.0 s from route start). Each time radard switched lead0 from the vision lead to a young camera-object-list
# track (Bosch-A 0x280-0x2FF, whose U11 field reports vRel ~ -vEgo, so its published vLead sits near zero):
#   track 13: dRel 15.4 m, published vLead ~ +0.2 m/s;  track 47: 22.2 m, ~ -0.5 m/s;  track 41: 11.0 m, ~ +0.2 m/s.
# The car was moving in all three: the track's own dRel slope plus vEgo gives 2.9-6 m/s, vision gives 5-7 m/s. Nothing stopped it:
# track_matches_vision accepts a 10 m/s speed gap, the C-013 held-vRel bound needs dRel >= 50 m and an unmeasured point, and the
# C-010 camera cap needs dRel >= 50 m. So below 50 m, while the track is newborn and the camera lead stands at the same range, the
# published vRel/vLead/vLeadK may be raised (never lowered) toward min(range-slope speed, vision speed) - NEWBORN_MARGIN, slewed
# in and out (D-042: no step). dRel, aLeadK, yRel and the point are untouched (D-041: publish a bound, never delete). It runs last,
# on the published lead, so it can only remove braking that the earlier stages left, never past the vision lead's read.
#   NEAR_NEWBORN_BOUND: master switch, default True (False gives output byte-identical to before C-016; no Params key, so no artifact rebuild).
#   NEWBORN_T: the track must be at most this old (s), counted in radard cycles since its first point; the three events were
#     young tracks that had just taken over lead0. Older tracks are left to the existing stages.
#   NEWBORN_MAX_D: dRel below this (m); at and above it C-010 / C-013 own the case (their far bound is 50 m).
#   vision lead confidence: the filtered model lead prob must be at least starpilot_toggles.lead_detection_probability, the
#     threshold get_lead already uses for vision leads (0.35).
#   NEWBORN_RANGE_FRAC: |dRel_track - dRel_vision| must be within this fraction of the vision range (same 0.3 as CAP_RANGE_FRAC).
#   NEWBORN_SLOPE_WINDOW_S / NEWBORN_SLOPE_MIN_SAMPLES: the least-squares range slope is over the last 0.6 s, at least 5 samples.
#   NEWBORN_SLOPE_V_MIN: slope + vEgo must be at least this (m/s); a real stopping lead (slope speed ~ 0) is not raised.
#   NEWBORN_GAP_MIN: slope speed minus published vLead must be at least this (m/s); the three events were 2.7-6.5 m/s.
#   NEWBORN_GAP_S: that gap must hold continuously this long (s) before the bound acts.
#   NEWBORN_MARGIN: the target is min(slope speed, vision speed) - this (m/s), so the bound stays under both witnesses.
#   NEWBORN_DV_RATE: slew rate of the correction, in and out (m/s per second); the C-010 CAP_DV_RATE is 8, this is the 10 the
#     spec fixed. The correction only ever moves at this rate, including when the target falls while engaged (D-042), so
#     while it decays it can exceed the current target for at most the decay time. A track switch still resets it to 0.
#   NEWBORN_DECEL_WINDOW_S / NEWBORN_DECEL_MAX: the range-slope speed may not fall faster than NEWBORN_DECEL_MAX (m/s^2) over
#     the last NEWBORN_DECEL_WINDOW_S (s); a slowing lead is never raised. Replay 2026-12-09 on routes 14c/14e found three raises
#     on decelerating leads (one a car stopping at 9.7 m) with the guard absent. Without that much slope history the bound waits.
#   NEWBORN_T was 2.0 s; the Chronos 0000014c track 47 event (~970 s) was 2.2 s old when it braked, so it is 2.5 s.
NEAR_NEWBORN_BOUND: bool = True
NEWBORN_T = 2.5
NEWBORN_MAX_D = 50.0
NEWBORN_RANGE_FRAC = 0.30
NEWBORN_SLOPE_WINDOW_S = 0.6
NEWBORN_SLOPE_MIN_SAMPLES = 5
NEWBORN_SLOPE_V_MIN = 2.0
NEWBORN_GAP_MIN = 2.5
NEWBORN_GAP_S = 0.3
NEWBORN_MARGIN = 0.5
NEWBORN_DV_RATE = 10.0
NEWBORN_DECEL_WINDOW_S = 0.3
NEWBORN_DECEL_MAX = 1.0
POST_STANDSTILL_RADAR_LEAD_PERSISTENCE_FRAMES = 3
POST_STANDSTILL_RADAR_LEAD_URGENT_TTC = 1.5
POST_STANDSTILL_RADAR_LEAD_URGENT_DISTANCE = 1.5
SPEED, ACCEL = (0, 1)


class Track:
  def __init__(self, identifier: int, v_lead: float, kalman_params: KalmanParams):
    self.identifier = identifier
    self.cnt = 0
    self.objectStatus = 0  # Bosch-A F0 STATUS of the latest point, from card (radar_point_status); 0 = not known
    self.range_history: deque[float] = deque(maxlen=TREND_SAMPLES)  # dRel per radard cycle, for the CameraWitness weak tell
    self.direct = True                 # the parser's measured flag on the latest point (radarTracks, not this cycle's freshness)
    self.last_direct_vrel = math.nan   # vRel of the latest point the parser marked measured
    self.direct_age = 0                # radard cycles since then
    self.held_vrel_cycles = 0          # radard cycles the held-vRel range-slope condition has held continuously
    self.age_cycles = 0                # radard cycles since this track's first point (C-016 newborn test)
    self.aLeadTau = FirstOrderFilter(_LEAD_ACCEL_TAU, 0.45, DT_MDL)
    self.K_A = kalman_params.A
    self.K_C = kalman_params.C
    self.K_K = kalman_params.K
    self.kf = KF1D([[v_lead], [0.0]], self.K_A, self.K_C, self.K_K)

  def update(self, d_rel: float, y_rel: float, v_rel: float, v_lead: float, measured: bool, measurement_update: bool | None = None):
    self.dRel = d_rel
    self.range_history.append(float(d_rel))
    self.yRel = y_rel
    self.vRel = v_rel
    self.vLead = v_lead
    self.measured = measured
    if measurement_update is None:
      measurement_update = True
    if measurement_update and self.cnt > 0:
      self.kf.update(self.vLead)
    self.vLeadK = float(self.kf.x[SPEED][0])
    self.aLeadK = float(self.kf.x[ACCEL][0])
    if measurement_update:
      if abs(self.aLeadK) < 0.5:
        self.aLeadTau.x = min(max(self.aLeadTau.x, 0.01) * 1.1, _LEAD_ACCEL_TAU)
      else:
        self.aLeadTau.update(0.0)
      self.aLeadTau.x = max(self.aLeadTau.x, BOSCH_A_LEAD_ACCEL_TAU_MIN)
      self.cnt += 1
    # Published value only; the KF accel state (and the tau decision above) keep the unclamped estimate.
    self.aLeadK = max(self.aLeadK, BOSCH_A_LEAD_ACCEL_MIN)

  def get_RadarState(self, model_prob: float = 0.0):
    return {
      'dRel': float(self.dRel),
      'yRel': float(self.yRel),
      'vRel': float(self.vRel),
      'vLead': float(self.vLead),
      'vLeadK': float(self.vLeadK),
      'aLeadK': float(self.aLeadK),
      'aLeadTau': float(self.aLeadTau.x),
      'present': True,
      'deprecated': {'fcw': self.is_potential_fcw(model_prob)},
      'modelProb': model_prob,
      'radar': True,
      'radarTrackId': self.identifier,
    }

  def potential_low_speed_lead(self, v_ego: float):
    return abs(self.yRel) < 1.0 and v_ego < V_EGO_STATIONARY and (0.75 < self.dRel < 25)

  def is_potential_fcw(self, model_prob: float):
    return model_prob > 0.9

  def __str__(self):
    ret = f'x: {self.dRel:4.1f}  y: {self.yRel:4.1f}  v: {self.vRel:4.1f}  a: {self.aLeadK:4.1f}'
    return ret


def laplacian_pdf(x: float, mu: float, b: float):
  b = max(b, 0.0001)
  return math.exp(-abs(x - mu) / b)


def vision_track_probability(track: Track, lead: capnp._DynamicStructReader, v_ego: float) -> float:
  offset_vision_dist = lead.x[0] - RADAR_TO_CAMERA
  prob_d = laplacian_pdf(track.dRel, offset_vision_dist, lead.xStd[0])
  prob_y = laplacian_pdf(track.yRel, -lead.y[0], lead.yStd[0])
  prob_v = laplacian_pdf(track.vRel + v_ego, lead.v[0], lead.vStd[0])
  return prob_d * prob_y * prob_v


def honda_bosch_a_low_speed_radar_lead_sane(track: Track, v_ego: float) -> bool:
  return track.cnt >= HONDA_BOSCH_A_LOW_SPEED_MIN_COUNT and track.potential_low_speed_lead(v_ego)


def post_standstill_radar_lead_is_urgent(lead: dict[str, Any]) -> bool:
  d_rel = float(lead.get('dRel', math.inf))
  v_rel = float(lead.get('vRel', 0.0))
  closing_speed = max(-v_rel, 0.0)
  ttc = closing_ttc(d_rel, closing_speed, 0.1)
  return d_rel <= POST_STANDSTILL_RADAR_LEAD_URGENT_DISTANCE or ttc <= POST_STANDSTILL_RADAR_LEAD_URGENT_TTC


def track_matches_vision(
  track: Track, lead: capnp._DynamicStructReader, v_ego: float, *, dist_scale: float, dist_floor: float, vel_limit: float, y_std_scale: float, y_floor: float
) -> bool:
  offset_vision_dist = lead.x[0] - RADAR_TO_CAMERA
  dist_sane = abs(track.dRel - offset_vision_dist) < max(abs(offset_vision_dist) * dist_scale, dist_floor)
  vel_sane = abs(track.vRel + v_ego - lead.v[0]) < vel_limit or v_ego + track.vRel > 3
  lat_sane = abs(track.yRel + lead.y[0]) < max(y_floor, y_std_scale * max(float(lead.yStd[0]), 0.2))
  return dist_sane and vel_sane and lat_sane


def urgency_v_rel(track: Track | None) -> float | None:
  """The vRel the bounds' urgency test uses for this track; None keeps the published vRel (see URGENT_LAST_DIRECT_S)."""
  if track is None or track.direct:
    return None
  if track.direct_age * DT_MDL > URGENT_LAST_DIRECT_S or math.isnan(track.last_direct_vrel):
    return None
  return track.last_direct_vrel


def held_vrel_condition(track: Track) -> bool:
  """The held-vRel range-slope condition on one track this cycle (see HELD_VREL_*). Reads the raw track, not a lead."""
  if track.direct or track.dRel < HELD_VREL_MIN_D or track.vRel > HELD_VREL_CLOSING:
    return False
  slope = range_slope(track.range_history)
  if math.isnan(slope) or slope < HELD_VREL_SLOPE_MIN or slope - track.vRel < HELD_VREL_DISAGREE:
    return False
  return not urgent({'dRel': track.dRel, 'vRel': track.vRel}, urgency_v_rel(track))


def held_vrel_active(track: Track | None) -> bool:
  return track is not None and track.held_vrel_cycles * DT_MDL >= HELD_VREL_MIN_S - 1e-9


def held_vrel_bound(lead: dict[str, Any], track: Track) -> dict[str, Any]:
  """Raise the published vRel/vLead/vLeadK to min(range slope, 0) - HELD_VREL_MARGIN; never lowers, nothing else moves."""
  v_bound = min(range_slope(track.range_history), 0.0) - HELD_VREL_MARGIN
  delta = v_bound - float(lead['vRel'])
  if not delta > 0.0:
    return lead
  out = dict(lead)
  for key in ('vRel', 'vLead', 'vLeadK'):
    out[key] = float(lead[key]) + delta
  return out


def newborn_slope_speed(track: Track, v_ego: float) -> float:
  """Range-slope lead speed (m/s): least-squares slope of the track's dRel over the last NEWBORN_SLOPE_WINDOW_S plus v_ego.
  NaN with fewer than NEWBORN_SLOPE_MIN_SAMPLES samples."""
  n = round(NEWBORN_SLOPE_WINDOW_S / DT_MDL) + 1
  samples = [float(x) for x in list(track.range_history)[-n:] if not math.isnan(x)]
  if len(samples) < NEWBORN_SLOPE_MIN_SAMPLES:
    return math.nan
  mean_t = (len(samples) - 1) / 2.0 * DT_MDL
  mean_x = sum(samples) / len(samples)
  den = sum((i * DT_MDL - mean_t) ** 2 for i in range(len(samples)))
  return sum((i * DT_MDL - mean_t) * (x - mean_x) for i, x in enumerate(samples)) / den + v_ego


class NearNewbornBound:
  """C-016, see NEWBORN_*. Per lead index; call `apply` once per radard cycle on the final published leads."""
  def __init__(self, dt: float = DT_MDL):
    self.dt = dt
    self.track_ids = [-1, -1]
    self.gap_cycles = [0, 0]
    self.dv = [0.0, 0.0]   # the correction applied last cycle
    self.active = [False, False]  # for replay/debug: the bound moved the lead this cycle
    self.slope_hist: list[list[float]] = [[], []]  # recent range-slope speeds of the current track, per lead index

  def _target(self, index: int, lead: dict[str, Any], track: Track | None, model_lead, lead_prob: float, prob_min: float,
              v_ego: float, model_v_ego: float) -> tuple[bool, float]:
    """(conditions hold this cycle, target correction dv >= 0)."""
    hist = self.slope_hist[index]
    slope_v = newborn_slope_speed(track, v_ego) if track is not None else math.nan
    hist.append(slope_v)
    k = round(NEWBORN_DECEL_WINDOW_S / self.dt)
    del hist[:-(k + 1)]
    if track is None or float(lead_prob) < prob_min or track.age_cycles * self.dt > NEWBORN_T + 1e-9:
      return False, 0.0
    d_rel = float(lead['dRel'])
    if d_rel >= NEWBORN_MAX_D:
      return False, 0.0
    vision_d = float(model_lead.x[0]) - RADAR_TO_CAMERA
    if abs(d_rel - vision_d) > NEWBORN_RANGE_FRAC * max(vision_d, 0.0):
      return False, 0.0
    if len(hist) < k + 1 or math.isnan(hist[0]) or (slope_v - hist[0]) / (k * self.dt) < -NEWBORN_DECEL_MAX:
      return False, 0.0  # slowing lead, or not enough slope history to tell
    if math.isnan(slope_v) or slope_v < NEWBORN_SLOPE_V_MIN or slope_v - float(lead['vLead']) < NEWBORN_GAP_MIN:
      return False, 0.0
    vision_v = v_ego + (float(model_lead.v[0]) - model_v_ego)
    target_v = min(slope_v, vision_v) - NEWBORN_MARGIN
    return True, max(target_v - float(lead['vLead']), 0.0)

  def apply(self, output: list[dict[str, Any]], model_leads, tracks, lead_probs, prob_min: float, v_ego: float,
            model_v_ego: float) -> list[dict[str, Any]]:
    step = NEWBORN_DV_RATE * self.dt
    published = []
    for index, lead in enumerate(output):
      radar_lead = lead.get('present', False) and lead.get('radar', False)
      track_id = int(lead.get('radarTrackId', -1)) if radar_lead else -1
      if track_id != self.track_ids[index]:
        self.gap_cycles[index] = 0
        self.dv[index] = 0.0
        self.slope_hist[index] = []
      self.track_ids[index] = track_id
      track = tracks.get(track_id) if track_id >= 0 else None
      cond, target = self._target(index, lead, track, model_leads[index], float(lead_probs[index]), prob_min, v_ego, model_v_ego) \
        if track is not None else (False, 0.0)
      self.gap_cycles[index] = self.gap_cycles[index] + 1 if cond else 0
      held = cond and self.gap_cycles[index] * self.dt >= NEWBORN_GAP_S - 1e-9
      goal = target if held else 0.0
      dv = min(max(goal, self.dv[index] - step), self.dv[index] + step)  # rate-limited both ways, engaged or not (D-042)
      self.dv[index] = dv
      self.active[index] = dv > 0.0
      if dv > 0.0:
        lead = dict(lead)
        for key in ('vLead', 'vLeadK', 'vRel'):
          lead[key] = float(lead[key]) + dv
      published.append(lead)
    return published


def weak_lead_distance_ratio(track: Track, lead: capnp._DynamicStructReader, model_v_ego: float) -> float:
  # the CameraWitness weak-tell distance tell: how far the model lead is past this track, while it calls for no braking
  return camera_passed_ratio(track.dRel, lead.x[0] - RADAR_TO_CAMERA, model_v_ego - lead.v[0], lead.a[0])


def weak_lead_contradiction(track: Track, camera_ranges, lead: capnp._DynamicStructReader, model_v_ego: float) -> float:
  # the CameraWitness weak-tell contradiction tell: how much faster this track closes than the model lead's range does
  return camera_contradiction(track.vRel, range_slope(track.range_history), range_slope(camera_ranges),
                              model_v_ego - lead.v[0], lead.a[0])


def in_path_radar_keep(preferred_track: Track | None, lead: capnp._DynamicStructReader) -> bool:
  # See the KEEP_Y_MAX/KEEP_VREL_MAX evidence block above. Only reached once the relaxed vision match has already
  # failed; keeps a preferred track that is still in lane, still closer than the vision lead, and still closing.
  if preferred_track is None or preferred_track.cnt < 3:
    return False
  if abs(preferred_track.yRel) >= KEEP_Y_MAX:
    return False
  if preferred_track.dRel >= lead.x[0] - RADAR_TO_CAMERA:
    return False
  if preferred_track.vLead <= KEEP_VLEAD_MIN:
    return False
  return preferred_track.vRel < KEEP_VREL_MAX


def match_vision_to_track(
  v_ego: float,
  lead: capnp._DynamicStructReader,
  tracks: dict[int, Track],
  preferred_track_id: int = -1,
):
  if not tracks:
    return None
  track = max(tracks.values(), key=lambda candidate: vision_track_probability(candidate, lead, v_ego))
  if track_matches_vision(track, lead, v_ego, dist_scale=0.25, dist_floor=5.0, vel_limit=10.0, y_std_scale=1.0, y_floor=1.0):
    return track
  preferred_track = tracks.get(preferred_track_id)
  if preferred_track is not None and preferred_track.cnt >= 3:
    if track_matches_vision(preferred_track, lead, v_ego, dist_scale=0.4, dist_floor=8.0, vel_limit=13.0, y_std_scale=2.0, y_floor=1.5):
      return preferred_track
  if in_path_radar_keep(preferred_track, lead):
    return preferred_track
  return None


def get_RadarState_from_vision(lead_msg: capnp._DynamicStructReader, v_ego: float, model_v_ego: float, model_prob: float, vision_state):
  prev_aLeadK = getattr(vision_state, 'prev_aLeadK', 0.0)
  blended_aLeadK = 0.8 * float(lead_msg.a[0]) + 0.2 * prev_aLeadK
  vision_state.prev_aLeadK = blended_aLeadK
  return {
    'dRel': float(lead_msg.x[0] - RADAR_TO_CAMERA),
    'yRel': float(-lead_msg.y[0]),
    'vRel': float(lead_msg.v[0] - model_v_ego),
    'vLead': float(v_ego + (lead_msg.v[0] - model_v_ego)),
    'vLeadK': float(v_ego + (lead_msg.v[0] - model_v_ego)),
    'aLeadK': blended_aLeadK,
    'aLeadTau': 0.3,
    'deprecated': {'fcw': False},
    'modelProb': float(model_prob),
    'present': True,
    'radar': False,
    'radarTrackId': -1,
  }


def get_lead(
  v_ego: float,
  ready: bool,
  tracks: dict[int, Track],
  lead_msg: capnp._DynamicStructReader,
  model_v_ego: float,
  lead_toggles: SimpleNamespace,
  low_speed_override: bool = True,
  lead_prob: float | None = None,
  preferred_track_id: int = -1,
  *,
  vision_state,
) -> dict[str, Any]:
  lead_detection_probability = float(getattr(lead_toggles, 'lead_detection_probability', 0.35))
  filtered_lead_prob = float(lead_msg.prob if lead_prob is None else lead_prob)
  if len(tracks) > 0 and ready and (filtered_lead_prob > lead_detection_probability):
    track = match_vision_to_track(v_ego, lead_msg, tracks, preferred_track_id=preferred_track_id)
  else:
    track = None
  lead_dict = {'present': False}
  if track is not None:
    lead_dict = track.get_RadarState(filtered_lead_prob)
  elif track is None and ready and (filtered_lead_prob > lead_detection_probability):
    lead_dict = get_RadarState_from_vision(lead_msg, v_ego, model_v_ego, filtered_lead_prob, vision_state)
  if low_speed_override:
    low_speed_tracks = [c for c in tracks.values() if honda_bosch_a_low_speed_radar_lead_sane(c, v_ego)]
    model_lead_available = ready and filtered_lead_prob > lead_detection_probability
    preferred_track = tracks.get(preferred_track_id)
    if preferred_track is not None and honda_bosch_a_low_speed_radar_lead_sane(preferred_track, v_ego):
      preferred_matches_model = not model_lead_available or track_matches_vision(
        preferred_track, lead_msg, v_ego, dist_scale=0.25, dist_floor=5.0, vel_limit=10.0, y_std_scale=1.0, y_floor=1.0
      )
      preferred_is_current = (
        not lead_dict.get('present', False)
        or lead_dict.get('radarTrackId', -1) == preferred_track_id
        or (lead_dict.get('present', False) and (not lead_dict.get('radar', False)))
      )
      if preferred_is_current and preferred_matches_model:
        lead_dict = preferred_track.get_RadarState(filtered_lead_prob)

    def candidate_is_established(candidate: Track) -> bool:
      if candidate.cnt < HONDA_BOSCH_A_LOW_SPEED_MIN_COUNT:
        return False
      if not lead_dict.get('present', False):
        return True
      if lead_dict.get('radarTrackId', -1) == candidate.identifier:
        return True
      return model_lead_available and track_matches_vision(
        candidate, lead_msg, v_ego, dist_scale=0.25, dist_floor=5.0, vel_limit=10.0, y_std_scale=1.0, y_floor=1.0
      )

    low_speed_tracks = [c for c in low_speed_tracks if candidate_is_established(c)]
    if len(low_speed_tracks) > 0:
      closest_track = min(low_speed_tracks, key=lambda c: c.dRel)
      if not lead_dict['present'] or closest_track.dRel < lead_dict['dRel']:
        lead_dict = closest_track.get_RadarState()
  return lead_dict


class BoschALeadPolicy:
  def _reset_preferred_stale_evidence(self, lead_index: int, track_id: int = -1) -> None:
    self.preferred_stale_track_ids[lead_index] = track_id
    self.preferred_challenger_stale_counts[lead_index] = 0
    self.preferred_gross_distance_stale_counts[lead_index] = 0

  def _update_honda_bosch_a_preferred_staleness(self, lead_index: int, lead: capnp._DynamicStructReader, lead_prob: float) -> None:
    preferred_id = self.prev_lead_track_ids[lead_index]
    if self.preferred_stale_track_ids[lead_index] != preferred_id:
      self._reset_preferred_stale_evidence(lead_index, preferred_id)
    lead_detection_probability = float(getattr(self.lead_toggles, 'lead_detection_probability', 0.35))
    preferred_track = self.tracks.get(preferred_id)
    if preferred_id < 0 or preferred_track is None or (not self.ready) or (lead_prob <= lead_detection_probability):
      self._reset_preferred_stale_evidence(lead_index, preferred_id)
      return
    strict_match = track_matches_vision(preferred_track, lead, self.v_ego, dist_scale=0.25, dist_floor=5.0, vel_limit=10.0, y_std_scale=1.0, y_floor=1.0)
    relaxed_match = track_matches_vision(preferred_track, lead, self.v_ego, dist_scale=0.4, dist_floor=8.0, vel_limit=13.0, y_std_scale=2.0, y_floor=1.5)
    if relaxed_match:
      self.preferred_challenger_stale_counts[lead_index] = 0
    else:
      best_track = max(self.tracks.values(), key=lambda candidate: vision_track_probability(candidate, lead, self.v_ego))
      preferred_score = vision_track_probability(preferred_track, lead, self.v_ego)
      best_score = vision_track_probability(best_track, lead, self.v_ego)
      # A challenger that only scores better (no strict match) must not retire a track the in-path keep holds; a
      # challenger that matches strictly already wins in match_vision_to_track.
      if best_track.identifier != preferred_id and best_score > preferred_score and not in_path_radar_keep(preferred_track, lead):
        self.preferred_challenger_stale_counts[lead_index] += 1
      else:
        self.preferred_challenger_stale_counts[lead_index] = 0
    distance_mismatch = abs(preferred_track.dRel - (lead.x[0] - RADAR_TO_CAMERA))
    if strict_match:
      self.preferred_gross_distance_stale_counts[lead_index] = 0
    elif distance_mismatch > HONDA_BOSCH_A_GROSS_DISTANCE_M and not in_path_radar_keep(preferred_track, lead):
      # Gross-distance staleness is exactly "vision disagrees with the track by a lot"; that is the case the
      # in-path keep exists for, so it must not count against the track while the keep conditions hold.
      self.preferred_gross_distance_stale_counts[lead_index] += 1
    else:
      self.preferred_gross_distance_stale_counts[lead_index] = 0
    challenger_stale = self.preferred_challenger_stale_counts[lead_index] >= HONDA_BOSCH_A_CHALLENGER_STALE_CYCLES
    distance_stale = self.preferred_gross_distance_stale_counts[lead_index] >= HONDA_BOSCH_A_GROSS_DISTANCE_STALE_CYCLES
    if challenger_stale or distance_stale:
      self.prev_lead_track_ids[lead_index] = -1
      self._reset_preferred_stale_evidence(lead_index)

  def _prepare_post_standstill_gate(self, standstill: bool) -> None:
    if standstill:
      self._post_standstill_gate_active = False
      self._post_standstill_candidate_id = -1
      self._post_standstill_candidate_frames = 0
    elif self._was_standstill and (not self._standstill_had_lead):
      self._post_standstill_gate_active = True
      self._post_standstill_candidate_id = -1
      self._post_standstill_candidate_frames = 0

  def _filter_post_standstill_lead(self, lead: dict[str, Any]) -> dict[str, Any]:
    if not self._post_standstill_gate_active:
      return lead
    model_lead = float(lead.get('modelProb', 0.0)) > float(getattr(self.lead_toggles, 'lead_detection_probability', 0.35))
    radar_only = bool(lead.get('present', False) and lead.get('radar', False) and (not model_lead))
    if not radar_only:
      if lead.get('present', False):
        self._post_standstill_gate_active = False
      self._post_standstill_candidate_id = -1
      self._post_standstill_candidate_frames = 0
      return lead
    track_id = int(lead.get('radarTrackId', -1))
    if track_id == self._post_standstill_candidate_id:
      self._post_standstill_candidate_frames += 1
    else:
      self._post_standstill_candidate_id = track_id
      self._post_standstill_candidate_frames = 1
    persistent = self._post_standstill_candidate_frames >= POST_STANDSTILL_RADAR_LEAD_PERSISTENCE_FRAMES
    if persistent or post_standstill_radar_lead_is_urgent(lead):
      self._post_standstill_gate_active = False
      return lead
    return {'present': False}

  def _remember_post_standstill_state(self, standstill: bool, lead_status: bool) -> None:
    if standstill:
      self._was_standstill = True
      self._standstill_had_lead |= lead_status
    else:
      self._was_standstill = False
      self._standstill_had_lead = False

  def __init__(self):
    self.lead_toggles = SimpleNamespace(lead_detection_probability=0.35)
    self.vision_state = SimpleNamespace(prev_aLeadK=0.0)
    self.prev_lead_track_ids = [-1, -1]
    self.preferred_stale_track_ids = [-1, -1]
    self.preferred_challenger_stale_counts = [0, 0]
    self.preferred_gross_distance_stale_counts = [0, 0]
    self._was_standstill = False
    self._standstill_had_lead = False
    self._post_standstill_gate_active = False
    self._post_standstill_candidate_id = -1
    self._post_standstill_candidate_frames = 0
    self._last_tracks_frame = -1
    self.camera_witness = CameraWitness()  # C-012: the 1 s tapered cap hold is always on
    self.camera_slow_bound = CameraSlowBound()
    self.near_newborn_bound = NearNewbornBound()
    self.camera_ranges: list[deque[float]] = [deque(maxlen=TREND_SAMPLES) for _ in range(2)]  # model lead x per cycle

  def update_tracks(self, sm, rr, radar):
    self.ready = radar.ready
    self.v_ego = radar.v_ego
    self.tracks = radar.tracks
    self._prepare_post_standstill_gate(bool(sm['carState'].standstill))
    fresh = sm.recv_frame['radarTracks'] != self._last_tracks_frame
    self._last_tracks_frame = sm.recv_frame['radarTracks']
    points = {point.trackId: point for point in rr.points}
    statuses = radar_point_status.read(sm)
    for identifier in list(self.tracks):
      if identifier not in points:
        del self.tracks[identifier]
    if len(sm['modelV2'].leadsV3) < 2:
      self._remember_post_standstill_state(bool(sm['carState'].standstill), False)
    for identifier, point in points.items():
      v_lead = point.vRel + radar.v_ego_hist[0]
      if identifier not in self.tracks:
        self.tracks[identifier] = Track(identifier, v_lead, radar.kalman_params)
      measured = bool(point.deprecated.measured and fresh)
      track = self.tracks[identifier]
      track.update(point.dRel, point.yRel, point.vRel, v_lead, measured, measured)
      track.direct = bool(point.deprecated.measured)
      if track.direct:
        track.last_direct_vrel = float(point.vRel)
        track.direct_age = 0
      else:
        track.direct_age += 1
      track.held_vrel_cycles = track.held_vrel_cycles + 1 if held_vrel_condition(track) else 0
      track.age_cycles += 1
      self.tracks[identifier].objectStatus = statuses.get(identifier, 0)

  def leads(self, sm, radar, model_v_ego):
    leads = sm['modelV2'].leadsV3
    for index in range(2):
      self._update_honda_bosch_a_preferred_staleness(index, leads[index], radar.lead_prob_filters[index].x)
      self.camera_ranges[index].append(float(leads[index].x[0]) if leads[index].prob >= CAMERA_PROB_MIN else math.nan)
    output = [
      get_lead(
        self.v_ego,
        self.ready,
        self.tracks,
        leads[index],
        model_v_ego,
        self.lead_toggles,
        low_speed_override=index == 0,
        lead_prob=radar.lead_prob_filters[index].x,
        preferred_track_id=self.prev_lead_track_ids[index],
        vision_state=self.vision_state,
      )
      for index in range(2)
    ]
    output[0] = self._filter_post_standstill_lead(output[0])
    lead_probs = [radar.lead_prob_filters[index].x for index in range(2)]
    lead_tracks = [self.tracks.get(int(lead.get('radarTrackId', -1))) if lead.get('present', False) and lead.get('radar', False)
                   else None for lead in output]
    if HELD_VREL_SLOPE_BOUND_ENABLED:
      # Before the witness stages see the lead; track.vRel stays raw (the witness's camera_contradiction reads it).
      output = [held_vrel_bound(lead, track) if held_vrel_active(track) else lead for lead, track in zip(output, lead_tracks, strict=False)]  # ty: ignore[invalid-argument-type]
    urgent_v_rels = [urgency_v_rel(track) for track in lead_tracks]
    output = self.camera_witness.apply(
      output,
      leads,
      self.v_ego,
      model_v_ego,
      lead_probs,
      self.tracks,
      [track.objectStatus if track is not None else 0 for track in lead_tracks],
      [weak_lead_distance_ratio(track, leads[index], model_v_ego) if track is not None else 0.0
       for index, track in enumerate(lead_tracks)],
      [weak_lead_contradiction(track, self.camera_ranges[index], leads[index], model_v_ego) if track is not None else 0.0
       for index, track in enumerate(lead_tracks)],
      self.camera_ranges,
      urgent_v_rels,
    )
    output = self.camera_slow_bound.apply(output, leads, self.v_ego, model_v_ego, lead_probs)
    if NEAR_NEWBORN_BOUND:
      output = self.near_newborn_bound.apply(output, leads, self.tracks, lead_probs,
                                             float(getattr(self.lead_toggles, 'lead_detection_probability', 0.35)), self.v_ego, model_v_ego)
    for index, lead in enumerate(output):
      if lead.get('present', False) and lead.get('radar', False):
        identifier = int(lead.get('radarTrackId', -1))
        if identifier != self.prev_lead_track_ids[index]:
          self._reset_preferred_stale_evidence(index, identifier)
        self.prev_lead_track_ids[index] = identifier
      elif not lead.get('present', False) or self.prev_lead_track_ids[index] not in self.tracks:
        self.prev_lead_track_ids[index] = -1
        self._reset_preferred_stale_evidence(index)
    self._remember_post_standstill_state(bool(sm['carState'].standstill), bool(output[0].get('present', False)))
    return output
