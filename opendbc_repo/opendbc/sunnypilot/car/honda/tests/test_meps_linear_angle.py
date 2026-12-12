"""Linear-angle EPS (build 0x15, protocol v3, meps_linear_angle.py): 0x6A2 EPS_LINEAR_ANGLE latches linear mode (as panda does),
carState.steeringAngleDeg becomes the rack-linear angle, a stale 0x6A2 is a temporary fault, and a 0x15 that never sends
0x6A2 never steers. Torque mode never reads 0x6A2."""
import pytest

from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.meps_linear_angle import SEND_FRAMES, STALE_FRAMES, LinearAngle
from opendbc.sunnypilot.car.honda.tests.meps_helpers import CLARITY_PTM, Feed, e4, lin_frame, make, ready, v4


def test_0x15_steers_in_the_linear_angle():
  ci = make(CAR.HONDA_CLARITY)
  cs = Feed(ci).run(20, lin_deg=120.0)
  assert ci.CS.linear_angle.latched and not cs.steerFaultTemporary
  assert cs.steeringAngleDeg == pytest.approx(120.0, abs=0.05)          # the rack-linear angle, not 0x14A
  assert ci.CS.linear_angle.published_deg == pytest.approx(116.4, abs=0.05)
  assert ci.CS.linear_angle.steer_ok


def test_0x15_without_0x6A2_never_steers():
  ci = make(CAR.HONDA_CLARITY)
  f = Feed(ci)
  cs = f.run(20, lin_deg=None)
  assert cs.steerFaultTemporary and not ci.CS.linear_angle.latched
  assert ci.CS.linear_angle.fault_reason == "no_linear_angle" and not ci.CS.linear_angle.steer_ok
  assert ci.CS.eps_cal_status.angle_ready                                 # 0x6A4 alone is not enough
  _, fr = e4(ci, f, True, 5.0, 0.0, v=20.0)
  assert fr[2] == 0x0D and fr[0:2] == bytes(2)                            # STANDBY: no target without 0x6A2


def test_stale_linear_angle_is_a_fault_not_a_switch():
  ci = make(CAR.HONDA_CLARITY)
  f = Feed(ci)
  f.run(20, lin_deg=50.0)
  for _ in range(SEND_FRAMES):
    f.run(1, lin_deg=None)
  assert ci.CS.linear_angle.steer_ok
  f.run(1, lin_deg=None)
  assert not ci.CS.linear_angle.steer_ok                                  # openpilot stops sending before panda blocks
  for _ in range(STALE_FRAMES - SEND_FRAMES - 1):
    cs = f.run(1, lin_deg=None)
  assert not cs.steerFaultTemporary and ci.CS.linear_angle.latched        # 50 ms: still fresh enough to be no fault
  cs = f.run(2, lin_deg=None)
  assert cs.steerFaultTemporary and ci.CS.linear_angle.latched and ci.CS.linear_angle.fault_reason == "linear_angle_lost"
  assert cs.steeringAngleDeg == pytest.approx(50.0, abs=0.05)             # still linear: no silent switch back
  f.run(5, lin_deg=50.0)
  assert ci.CS.linear_angle.steer_ok and ci.CS.linear_angle.fault_reason == ""


def test_unaligned_reference_is_not_ready():
  ci = make(CAR.HONDA_CLARITY)
  f = Feed(ci)
  for k in range(20):
    f.step(v4(counter=(f.k // 2) % 4) if k % 2 == 0 else None, lin_frame(30.0, 30.0, k % 4, ref_latched=0))
  assert ci.CS.linear_angle.fault_reason == "linear_angle_not_aligned" and not ci.CS.linear_angle.steer_ok
  f.run(5, lin_deg=30.0)
  assert ci.CS.linear_angle.steer_ok and ci.CS.linear_angle.fault_reason == ""


def test_torque_mode_ignores_0x6A2():
  ci = make(CAR.HONDA_CLARITY, CLARITY_PTM, angle=True)
  cs = Feed(ci).run(20, lin_deg=80.0)
  assert not ci.CS.linear_angle.enabled and not ci.CS.linear_angle.latched
  assert cs.steeringAngleDeg != pytest.approx(80.0, abs=1.0)
  la = LinearAngle(False)
  assert la.steer_ok and la.update(None, 0x15) == ""


def test_the_sender_limits_follow_the_profile():
  ci = make(CAR.HONDA_CLARITY)
  ready(ci)
  assert ci.CC.angle_sender.profile is None                                # the Clarity rule: its converted EPS table
  ci = make(CAR.ACURA_RDX_3G)
  ready(ci)
  assert ci.CC.angle_sender.profile is not None
