"""Angle profiles (meps_angle_profiles.py) against panda's rows (honda.h HONDA_ANGLE_VM_PARAMS), and the sender's limits
(meps_angle_mode.AngleModeSender) against the limits panda enforces."""
import re
from pathlib import Path

import numpy as np
import pytest

from opendbc.car import DT_CTRL
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
from opendbc.sunnypilot.car.honda.meps_angle_profiles import (ANGLE_PROFILES, CAR_ROWS, MAX_ANGLE_LINEAR, OWN_GEOMETRY, PANDA_ROWS,
                                                              angle_profile, own_angle_limit, own_geometry, safety_param_bits,
                                                              vm_angle_limit)

HONDA_H = Path(__file__).parents[4] / "safety" / "modes" / "honda.h"
SPEEDS = np.linspace(5., 40., 71)


def test_rows_match_panda():
  rows = re.findall(r"\{\.slip_factor = (-?[\d.]+), \.steer_ratio = ([\d.]+), \.wheelbase = ([\d.]+)\}", HONDA_H.read_text())
  assert 1 <= len(rows) <= 7
  assert sorted(PANDA_ROWS) == list(range(1, len(rows) + 1))
  for index, (slip, sr, wb) in enumerate(rows, start=1):
    row = PANDA_ROWS[index]
    assert row.index == index
    assert (row.slip_factor, row.steer_ratio, row.wheelbase) == (float(slip), float(sr), float(wb))


def test_panda_linear_cap_and_param_bits_match():
  text = HONDA_H.read_text()
  assert f"#define HONDA_ANGLE_MAX_LINEAR {round(MAX_ANGLE_LINEAR * 10)}" in text
  assert "#define HONDA_PARAM_SP_ANGLE_PROFILE_SHIFT 13U" in text and "#define HONDA_PARAM_SP_ANGLE_PROFILE_MASK 0xE000U" in text
  assert "#define HONDA_PARAM_SP_MEPS_ANGLE 32U" in text
  assert safety_param_bits(PANDA_ROWS[7]) == 7 << 13 <= 0xE000


def test_every_platform_has_its_own_model_and_a_row():
  assert set(CAR_ROWS) == set(OWN_GEOMETRY) == set(ANGLE_PROFILES)
  assert set(CAR_ROWS.values()) == set(PANDA_ROWS)   # no unused rows
  for car, row in CAR_ROWS.items():
    assert ANGLE_PROFILES[car] is PANDA_ROWS[row]


def test_the_clarity_has_no_profile():
  cp = type("CP", (), {"carFingerprint": CAR.HONDA_CLARITY})()
  assert angle_profile(cp) is None and own_geometry(cp) is None


def test_shared_rows_never_looser_and_at_most_10_percent_tighter():
  for car, geometry in OWN_GEOMETRY.items():
    row = ANGLE_PROFILES[car]
    ratio = np.array([vm_angle_limit(v, row, accel=3.6) / own_angle_limit(v, geometry, accel=3.6) for v in SPEEDS])
    assert ratio.max() <= 1.0 + 1e-9, (car, ratio.max())
    assert ratio.min() >= 0.90, (car, ratio.min())


def test_eps_clamp_at_least_1_1_x_panda():
  # each EPS clamp is its own model at 4.0 m/s^2; panda is the row at 3.6
  for car, geometry in OWN_GEOMETRY.items():
    row = ANGLE_PROFILES[car]
    ratio = np.array([own_angle_limit(v, geometry) / vm_angle_limit(v, row) for v in SPEEDS])
    assert ratio.min() >= 1.1, (car, ratio.min())


def test_vm_limit_is_capped_at_the_published_cap():
  for row in PANDA_ROWS.values():
    assert vm_angle_limit(0.0, row) == MAX_ANGLE_LINEAR      # v clamped to 1 m/s: capped
    assert vm_angle_limit(30.0, row) < vm_angle_limit(10.0, row)


# --- the sender's limits ---

# 0x15 EPS reference supplied by the firmware author: m/s and rack-linear deg/s
# at 5 m/s³ lateral jerk. This is not an absolute-angle or a jump-reject table.
@pytest.mark.parametrize("speed,slew", [(5, 170), (8, 170), (10, 143.9), (12, 103.1), (14, 78.5),
                                       (16, 62.6), (18, 51.6), (20, 43.8), (25, 31.8), (30, 25.3)])
@pytest.mark.parametrize("profile", [None, *PANDA_ROWS.values()], ids=lambda p: "clarity" if p is None else f"row{p.index}")
def test_wire_target_stays_within_firmware_slew(profile, speed, slew):
  sender = cam.AngleModeSender(profile)
  raw_targets = [0]
  for demand in (500., -500.):
    for _ in range(100):
      raw, steering = sender.update(True, demand, raw_targets[-1] / -10., speed, True, engage_s=0.)
      assert steering
      raw_targets.append(raw)
  assert raw_targets[100] < raw_targets[0] and raw_targets[-1] > raw_targets[100]  # reversal, not standby
  for frames in (1, 10):
    # Count wire units rather than rounding deg/s. Endpoint rounding can contribute
    # at most one 0.1° count to the entire interval, not one count on every frame.
    bound = slew * DT_CTRL * frames * 10 + 1
    assert max(abs(b - a) for a, b in zip(raw_targets[:-frames], raw_targets[frames:], strict=True)) <= bound + 1e-9


def test_step_is_the_jerk_step_and_inside_the_eps_jump():
  for profile in (None, *PANDA_ROWS.values()):
    for v in (0., 3., 6., 10., 15., 21., 31., 40.):
      step = cam.std_angle_step(v, profile)
      assert step == pytest.approx(cam.std_angle_limit(v, profile) * DT_CTRL)
      sender_step = min(float(np.interp(v, cam._V, cam.ANGLE_STEP_DEG)), step)
      assert sender_step <= step and sender_step <= 0.6 * float(np.interp(v, cam._V, cam.EPS_JUMP_DEG)) + 1e-9


def test_clarity_limit_numbers():
  # the published 3.6 m/s^2 angle through the firmware VGR map: 31.5 deg at 20 m/s in linear units
  assert cam.std_angle_limit(20.0) == pytest.approx(31.47 * (1 + 0.00049 * 400) / (1 + 0.00062 * 400), abs=0.01)
  assert cam.std_angle_limit(0.5) == cam.std_angle_limit(1.0) == pytest.approx(578.3, abs=0.2)   # below 1 m/s: the 1 m/s limit
  assert cam.std_angle_limit(0.5) <= cam.STEER_ANGLE_MAX_LINEAR
  assert cam.std_angle_limit(100.0) == pytest.approx(2.56 * (80 / 100) ** 2 * (1 + 0.00049 * 1e4) / (1 + 0.00062 * 1e4), abs=0.01)
  assert cam.angle_limit(15.0) == cam.std_angle_limit(15.0)


@pytest.mark.parametrize("profile", [None, *PANDA_ROWS.values()], ids=lambda p: "clarity" if p is None else f"row{p.index}")
@pytest.mark.parametrize("v", [3., 10., 20., 30.])
def test_sender_never_exceeds_the_limit_and_the_step(profile, v):
  sender = cam.AngleModeSender(profile)
  lim = cam.std_angle_limit(v, profile)
  last = 0.0
  for i in range(600):
    raw, sent = sender.update(True, 1.5 * lim, 0.0 if i == 0 else last, v, True, 0.0, cam.ENGAGE_S)
    assert sent
    deg = raw / -10.0
    assert abs(deg) <= lim + 0.1
    assert abs(deg - last) <= cam.std_angle_step(v, profile) + 0.1
    last = deg
  assert abs(last) > 0.95 * cam.angle_limit(v, profile) - 0.1                 # it reaches the clamp


def test_sender_standby_and_wheel_beyond_the_limit():
  s = cam.AngleModeSender(None)
  assert s.update(False, 5.0, 3.0, 20.0, True) == (0, False)                  # not lateral: no request
  assert s.update(True, 5.0, 3.0, 20.0, False) == (0, False)                  # interlock not ready: no request
  assert s.update(True, 5.0, 3.0, 20.0, True)[1]
  s = cam.AngleModeSender(None)
  assert s.update(True, 5.0, cam.std_angle_limit(20.0) + 5.0, 20.0, True) == (0, False)   # panda would block every frame
  s.sent_active = False
  assert s.update(True, 5.0, 0.0, 20.0, True, rate_limit_deg_s=10.0)[1]       # the rate-limit setting only slows it


def test_rate_limit_setting_lowers_the_rate():
  def final(rate_limit):
    s = cam.AngleModeSender(None)
    last = 0.0
    for _ in range(60):
      raw, _ = s.update(True, 20.0, last, 10.0, True, 0.0, 0.0, rate_limit_deg_s=rate_limit)
      last = raw / -10.0
    return abs(last)
  assert final(30.0) < final(0.0)
