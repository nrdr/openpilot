"""Angle mode: openpilot sends a steering-wheel angle target in 0xE4 to an angle-mode EPS build, protocol v3 only, build 0x15
(meps_protocol.py, rwd-xray lab/PROTOCOL_V3_20261125.md; the release set is lab/RELEASE_0x15_20261129). Every other build (v1
0x04-0x0A, v2 0x0B-0x0D, the prototypes 0x0E-0x14, a build this openpilot does not know yet) is unsupported: meps_cal_status
faults it ("unsupported_build" / "unknown_build") and nothing steers. The EPS owns the whole driver-override law, so openpilot
never sends YIELD.

Chosen at startup by the setting HondaMepsAngleMode (config.meps_angle_mode, default on): apply_angle_mode, which on a car with an
angle PTM image ('+' in both separator slots: 39990+TRW+A020, 39990+TJB+A220, ...) sets HondaFlagsSP.MEPS_ANGLE_MODE and
steerControlType = angle. Off: the angle image runs its stock torque mode with the stock tune (torque frames; the v3 front end
reads any non-angle frame as stock mode).

0xE4 in angle mode (every frame, 100 Hz; CarController, hondacan.create_steering_control_v3):
  steering: byte 2 = 0x4C DRIVE (bits 3:2 = 3 with the request bit 0 mark an angle frame; never the 0x0C YIELD frame),
           bytes 0-1 the target, byte 3 0. Only while the EPS reports in 0x6A4 that it runs MODE 1 (meps_cal_status.angle_ready) and
           lateral is active.
  otherwise: STANDBY, byte 2 = 0x0D with target 0, so the EPS selects its angle table set at LKAS idle.
Panda (sunnypilot safety bit HondaSafetyFlagsSP.MEPS_ANGLE, profile in bits 15:13, honda.h): the marker only as STANDBY while
  lateral is not allowed; the request bit never in angle mode. Steering: the standard angle rule of the other angle brands,
  |target| <= the 3.6 m/s^2 angle (std_angle_limit) and per-frame step <= the 3.6 m/s^3 jerk step (std_angle_step), at speed -
  1 m/s, with the last target reset to the measured angle after a blocked frame or while not steering, and the real-time rate
  window. No exemptions: the sender applies the same limits to every frame.
Units: bytes 0-1 = the EPS's rack-linear angle (0x6A2, 0.1 deg/bit, raw = -10 * CS.steeringAngleDeg; meps_linear_angle.py).

Limits (all inside the EPS's own, so its jump-reject fault and its clamps never act in normal driving):
  - per-frame step <= 0.6 x the EPS jump threshold (4 deg/10 ms below 5 m/s, 1 deg/10 ms from 15 m/s; the EPS
    allows 0.8 x at the worst frame spacing) and <= 0.9 x the EPS reference slew (5 m/s^3 lateral jerk, 170 deg/s cap)
  - the target moves as a rate- and acceleration-limited trajectory: rate <= TARGET_RATE(v), acceleration <=
    TARGET_ACCEL(v) (~1.5 x the wheel acceleration openpilot produced hands-off in torque mode, p99), braking ahead of
    the target so it never overshoots
  - the Steering Angle Rate Limit setting (deg/s, 0 = off; CarController passes it) lowers the rate cap further
  - engage: the trajectory starts at the measured angle and wheel rate, its limits ramp from ENGAGE_FLOOR to full and the
    effort fade eases the loop in over ENGAGE_FADE_S
  - |desired| <= panda's 3.6 m/s^2 angle; the sent angle never moves more than panda's 3.6 m/s^3 jerk step per frame
  - override: nothing changes, the target stays the plan and the EPS lets go of the wheel by itself
  - not active: the target is the measured angle (the Tesla pattern), so the first target the EPS sees equals its own angle.
"""
import numpy as np

from opendbc.car import DT_CTRL
from opendbc.car import structs
from opendbc.car.lateral import ISO_LATERAL_ACCEL
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.meps_angle_profiles import AngleProfile, angle_profile, own_geometry, safety_param_bits, vm_angle_limit
from opendbc.sunnypilot.car.honda.values_ext import HondaFlagsSP, HondaSafetyFlagsSP

ANGLE_MODE_PARAM = "HondaMepsAngleMode"   # BOOL, default on (params_keys.h); read once at startup
RAW_PER_DEG = -10.0           # 0x14A STEER_ANGLE factor is -0.1

# EPS limits (angle_ref.py v3: JUMP, SLEW), speed m/s
_V = [0., 5., 8., 10., 12., 15., 20., 25., 30.]
EPS_JUMP_DEG = [4.0, 4.0, 3.1, 2.5, 1.9, 1.0, 1.0, 1.0, 1.0]                     # per 10 ms
EPS_SLEW_DEG_S = [170.0, 170.0, 170.0, 143.9, 103.1, 69.7, 43.8, 31.8, 25.3]
ANGLE_STEP_DEG = [min(0.6 * j, 0.9 * s * DT_CTRL) for j, s in zip(EPS_JUMP_DEG, EPS_SLEW_DEG_S, strict=True)]
# panda's limits (honda.h), the standard angle rule of the other angle brands: 3.6 m/s^2 lateral accel and 3.6 m/s^3 lateral
# jerk (opendbc car/lateral.py MAX_LATERAL_ACCEL / MAX_LATERAL_JERK), at speed - 1 m/s; openpilot evaluates them at v_ego, so it
# stays inside. The Clarity's 3.6 m/s^2 angle is the published limit converted through the firmware VGR map into the EPS's
# rack-linear units, at the EPS clamp table's knots (generated with panda's copy, honda.h honda_angle_accel_limit_linear, by
# rwd-xray lab/clarity/CLARITY_ANGLE_MODE_0x0C_20261122/gen_linear_limit.py; the EPS clamp is never tighter). 1/v^2 above 80 m/s.
# understeer (cautious second car, owner's car), same method (rwd-xray shared notes CLARITY_ARAGON_UNDERSTEER.md)
LINEAR_SPREAD_KUS = (0.00049, 0.00062)
LINEAR_LIMIT_V = [1.0, 4.13, 4.25, 4.5, 4.75, 5., 8., 10., 12., 16., 20., 25., 30., 32.5, 35., 37.5, 40., 45., 50., 60., 80.]
LINEAR_LIMIT_DEG = [578.36, 578.30, 546.10, 486.34, 434.20, 390.11, 156.61, 102.65, 73.63, 44.91, 31.47, 22.85, 18.15,
                    15.45, 13.35, 11.64, 10.22, 8.05, 6.52, 4.53, 2.56]
STEER_ANGLE_MAX_LINEAR = 578.4   # deg (panda HONDA_ANGLE_MAX_LINEAR)
# target trajectory (v2): rate and acceleration limits by speed, engage fade
_VT = [0., 5., 10., 15., 20., 30.]
TARGET_RATE_DEG_S = [150., 150., 100., 60., 40., 25.]
TARGET_ACCEL_DEG_S2 = [450., 600., 450., 300., 225., 180.]    # 1.5 x torque-mode hands-off p99 (11-15 route)
ENGAGE_S, ENGAGE_FLOOR = 1.5, 0.15    # limits ramp 15% -> 100% after the request rises; ENGAGE_S = default engage time
ENGAGE_FADE_S = 1.25                  # the engage fade CarController uses (the EPS owns the override law: no override setting shapes it)
RAW_MAX = 32767


ANGLE_PTM_SEPARATOR = b"+"   # "39990+TRW+A020": the angle PTM software ID ("-" stock, "," torque PTM)


def is_angle_ptm_id(fw_version: bytes) -> bool:
  """An angle image: '+' in both separator slots (39990+TJB+A220). Its torque mode is the STOCK firmware, so it gets the stock
  tune whenever angle mode is off (HondaFlagsSP.EPS_MODIFIED is the torque PTM images' flag, never set for these)."""
  v = bytes(fw_version)
  return len(v) >= 10 and v[5:6] == ANGLE_PTM_SEPARATOR and v[9:10] == ANGLE_PTM_SEPARATOR


def angle_build(CP, CP_SP) -> bool:
  """An EPS image that can run angle mode: an angle PTM image (HondaFlagsSP.EPS_ANGLE_PTM) on the Clarity or on a car with an
  angle profile (meps_angle_profiles.py). A torque PTM image (',' on any car) keeps torque mode whatever the setting says."""
  if not CP_SP.flags & HondaFlagsSP.EPS_ANGLE_PTM:
    return False
  return CP.carFingerprint == CAR.HONDA_CLARITY or angle_profile(CP) is not None


def apply_angle_mode(CP, CP_SP, requested: bool):
  """Startup choice. Only a Clarity or a car with an angle profile, on its angle PTM image, can run the angle build; every
  other car is untouched. Angle mode off on an angle image: the stock torque mode, stock tune (interface.py)."""
  if requested and angle_build(CP, CP_SP):
    CP_SP.flags |= HondaFlagsSP.MEPS_ANGLE_MODE.value
    CP.steerControlType = structs.CarParams.SteerControlType.angle
    # panda's angle rule (honda.h HONDA_PARAM_SP_MEPS_ANGLE), the standard angle rule: request/payload/target only while lateral
    # is allowed, |target| within the 3.6 m/s^2 angle, per-frame steps within the 3.6 m/s^3 jerk step, the first target
    # within one step of the wheel
    CP_SP.safetyParam |= HondaSafetyFlagsSP.MEPS_ANGLE
    profile = angle_profile(CP)
    if profile is not None:
      # a profile car: panda's vehicle-model row, in param bits 15:13. The EPS publishes wheel degrees at the on-center
      # ratio, so the vehicle model starts paramsd at that ratio (the CarSpecs ratio of a VGR rack is not it: the RDX's
      # 11.95 against 16.2 learned).
      CP_SP.safetyParam |= safety_param_bits(profile)
      CP.steerRatio = own_geometry(CP).steer_ratio  # the platform's own ratio (rows may be shared)
    # as the other angle cars (torque_data/override.toml): maxLateralAccel is the angle-mode limit the UI torque bar's
    # lateral-acceleration estimate is scaled to; controls clip lateral accel at ISO_LATERAL_ACCEL (3.0, no roll).
    CP.maxLateralAccel = ISO_LATERAL_ACCEL
    # every angle build steers down to standstill (the proof gates' parking cases); an angle image keeps the stock tune
    # (interface.py), which may carry a stock minimum steer speed, so angle mode sets these itself
    CP.steerAtStandstill = True
    CP.minSteerSpeed = -1.0
  return CP


def angle_mode(CP_SP) -> bool:
  return bool(CP_SP.flags & HondaFlagsSP.MEPS_ANGLE_MODE)


def std_angle_limit(v_ego: float, profile: AngleProfile | None = None) -> float:
  """The 3.6 m/s^2 steering-wheel angle (deg, rack-linear), panda's absolute limit at this speed: panda's vehicle-model row
  for a profile car (meps_angle_profiles.vm_angle_limit), the Clarity's converted EPS table otherwise."""
  v = max(float(v_ego), 1.0)
  if profile is not None:
    return vm_angle_limit(v, profile)
  lim = float(np.interp(v, LINEAR_LIMIT_V, LINEAR_LIMIT_DEG)) if v <= LINEAR_LIMIT_V[-1] else \
        LINEAR_LIMIT_DEG[-1] * (LINEAR_LIMIT_V[-1] / v) ** 2
  # panda's car-to-car spread scaling (honda.h honda_angle_accel_limit_linear): a second Clarity understeers less
  lim *= (1.0 + LINEAR_SPREAD_KUS[0] * v * v) / (1.0 + LINEAR_SPREAD_KUS[1] * v * v)
  return min(lim, STEER_ANGLE_MAX_LINEAR)


def std_angle_step(v_ego: float, profile: AngleProfile | None = None) -> float:
  """Per-frame step (deg) from the 3.6 m/s^3 jerk limit: jerk = accel = 3.6, so the 3.6 m/s^2 angle per second."""
  return std_angle_limit(v_ego, profile) * DT_CTRL


def angle_limit(v_ego: float, profile: AngleProfile | None = None) -> float:
  """What the sender clamps its target to: panda's 3.6 m/s^2 angle (each EPS's own clamp is never tighter)."""
  return std_angle_limit(v_ego, profile)


def angle_to_raw(angle_deg: float) -> int:
  return int(max(-RAW_MAX, min(RAW_MAX, round(angle_deg * RAW_PER_DEG))))


class AngleModeSender:
  """Turns actuators.steeringAngleDeg into the 0xE4 angle target. update() returns (raw, steering).
  profile: a profile car's angle profile (meps_angle_profiles.py): limits from panda's row for it; None = the Clarity."""
  def __init__(self, profile: AngleProfile | None = None):
    self.profile = profile
    self.apply_angle = 0.0
    self.apply_rate = 0.0
    self.active_frames = 0
    self.sent_active = False
    self.out_angle = 0.0      # the angle actually sent (= apply_angle once the effort fade is done)

  def update(self, lat_active: bool, desired_deg: float, measured_deg: float, v_ego: float,
             angle_ready: bool, measured_rate_deg_s: float = 0.0, engage_s: float = ENGAGE_S,
             rate_limit_deg_s: float = 0.0, effort_fade: bool = True) -> tuple[int, bool]:
    active = bool(lat_active and angle_ready)
    if active and not self.sent_active and abs(float(measured_deg)) > std_angle_limit(v_ego, self.profile):
      # no engage while the wheel is beyond panda's 3.6 m/s^2 angle: the first target must be within one step of the
      # wheel and inside the limit, so panda would block every frame (the Hyundai EV9 path gates the request the same
      # way). CarController reports the dropped request to the loop-running interlock, so it does not count.
      active = False
    if not active:
      self.apply_angle, self.apply_rate = float(measured_deg), float(measured_rate_deg_s)
      self.out_angle = float(measured_deg)
      self.active_frames, self.sent_active = 0, False
      return 0, False
    lim = angle_limit(v_ego, self.profile)
    # clamp the target, not the output, so the output still moves along the limited trajectory (from a measured angle
    # above the clamp it walks down to it instead of jumping, which the EPS would reject)
    target = float(np.clip(float(desired_deg), -lim, lim))
    fade = 1.0 if engage_s <= 0.0 else min(1.0, ENGAGE_FLOOR + (1.0 - ENGAGE_FLOOR) * self.active_frames * DT_CTRL / engage_s)
    # step: 0.6 x the EPS jump threshold and panda's jerk step (the 3.6 m/s^3 standard)
    step = min(float(np.interp(v_ego, _V, ANGLE_STEP_DEG)), std_angle_step(v_ego, self.profile))
    rate_cap = min(float(np.interp(v_ego, _VT, TARGET_RATE_DEG_S)), step / DT_CTRL)
    if rate_limit_deg_s > 0.0:                # Steering Angle Rate Limit (Night Star / Galaxy), 0 = off
      rate_cap = min(rate_cap, rate_limit_deg_s)
    rate_max = fade * rate_cap
    accel_max = fade * float(np.interp(v_ego, _VT, TARGET_ACCEL_DEG_S2))
    err = target - self.apply_angle
    # exact discrete braking curve: the fastest rate from which the trajectory can still stop at the target with
    # accel_max per frame (the continuous sqrt(2*A*e) overshoots by a frame)
    ad = accel_max * DT_CTRL
    brake = ad * (((0.25 + 2.0 * abs(err) / (ad * DT_CTRL)) ** 0.5) - 0.5) if ad > 0 else 0.0
    rate_des = float(np.sign(err)) * min(rate_max, brake, abs(err) / DT_CTRL)
    self.apply_rate += float(np.clip(rate_des - self.apply_rate, -accel_max * DT_CTRL, accel_max * DT_CTRL))
    # rate_max shapes rate_des only, so a wheel already turning faster at engage eases down at accel_max instead of being
    # stopped in one frame; the EPS's own per-frame jump limit stays a hard bound
    step_rate = step / DT_CTRL
    self.apply_rate = float(np.clip(self.apply_rate, -step_rate, step_rate))
    self.apply_angle += self.apply_rate * DT_CTRL
    # effort fade: the EPS loop pushes in proportion to (target - wheel), so sending wheel + w * (trajectory - wheel)
    # scales its effort by w. w eases 0 -> 1 (smoothstep) over engage_s after the request rises, so the loop takes the
    # wheel over gently instead of pulling it onto the trajectory at full stiffness. The sent angle still moves at most
    # the EPS's per-frame jump limit.
    out = self.apply_angle
    if effort_fade and engage_s > 0.0:
      x = min(1.0, (self.active_frames + 1) * DT_CTRL / engage_s)
      w = x * x * (3.0 - 2.0 * x)
      out = float(measured_deg) + w * (self.apply_angle - float(measured_deg))
    if not self.sent_active:
      self.out_angle = float(measured_deg)   # panda: the first target within one step of the measured angle
    std_lim = std_angle_limit(v_ego, self.profile)
    self.out_angle = float(np.clip(self.out_angle + np.clip(out - self.out_angle, -step, step), -std_lim, std_lim))
    self.active_frames += 1
    self.sent_active = True
    return angle_to_raw(self.out_angle), True
