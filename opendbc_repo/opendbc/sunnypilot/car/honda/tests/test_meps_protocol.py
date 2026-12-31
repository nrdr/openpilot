"""Protocol v3 on the openpilot side (meps_protocol.py, meps_cal_status.py, meps_fault_text.py; spec rwd-xray
lab/PROTOCOL_V3_20261125.md): build 0x15 across the fleet, plus 0x16 on Clarity. The EPS owns the override law."""
from types import SimpleNamespace

import pytest

from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda import meps_fault_text as ft
from opendbc.sunnypilot.car.honda import meps_protocol as P
from opendbc.sunnypilot.car.honda.meps_cal_status import STATUS_TIMEOUT_FRAMES, EpsCalStatus
from opendbc.sunnypilot.car.honda.tests.meps_helpers import CLARITY_ANGLE, CLARITY_PTM, CLARITY_STOCK, Feed, e4, make, ready, v1, v4


def test_codec():
  assert P.V3_DRIVE == 0x4C and P.V3_STANDBY == 0x0D
  assert P.is_v3_angle(0x4C)
  assert not any(P.is_v3_angle(b) for b in (0x0C, 0x0D, 0x4D, 0x8C, 0xCC, 0x1C, 0x2C, 0x0E, 0x08, 0x48, 0xC8, 0x00))   # YIELD 0x0C is not a frame
  assert P.protocol_of(0x15) == 3
  assert P.protocol_of(0x15, clarity=True) == P.protocol_of(0x16, clarity=True) == 3
  assert P.protocol_of(0x17, clarity=True) is None
  assert all(P.protocol_of(b) is None for b in (0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x14, 0x16, 0x20, -1))
  assert P.V3_BUILDS == {0x15} and P.CLARITY_V3_BUILDS == {0x15, 0x16}
  assert not any(hasattr(P, n) for n in ("byte3_v2", "V2_BUILDS", "v3_byte2", "V3_ANGLE", "never_yields", "yield_tracks_wheel"))


def test_layout4_decode():
  from opendbc.can import CANPacker
  from opendbc.car import Bus
  from opendbc.car.honda.values import DBC
  frame = v4(mode=1, steering=True, fault=True, clamp=True, lkas=2, build=0x15, reason=7, gain=9)
  assert frame[0] & 0x80 and frame[1] == 0x15
  vals = {"REQUESTED_MODE": 0x8 | 0x4 | 0x2 | 0x1, "ACTIVE_MODE": 1, "ANGLE_LOOP_RUNNING": 0, "BUILD_ID": 0x15,
          "ANGLE_FAULT": 1, "ANGLE_FAULT_WHY": 3, "ANGLE_TARGET_HELD": 0, "COUNTER": 0}
  assert CANPacker(DBC[CAR.HONDA_CLARITY][Bus.pt]).make_can_msg("EPS_CAL_STATUS", 0, vals)[1][1] == 0x15
  assert P.is_layout4(vals)
  s = P.decode_layout4(vals)
  assert s["fault"] and s["steering"] and s["clamp"] and s["mode"] == 1 and s["build"] == 0x15
  assert s["reason"] == 7 and s["reason_name"] == "AUTHORITY_ZERO"
  assert not P.is_layout4({"REQUESTED_MODE": 0x7})
  assert P.decode_layout4({**vals, "ANGLE_TARGET_HELD": 1, "ANGLE_FAULT_WHY": 3})["reason_name"] == "REASON_15"


def clarity_status(fw=CLARITY_ANGLE, angle=True):
  ci = make(CAR.HONDA_CLARITY, fw, angle=angle)
  return ci, Feed(ci)


def test_interlock_is_enabled_in_angle_mode_and_on_the_clarity_torque_ptm_only():
  # the Clarity's torque PTM (',') image keeps its mode-switch interlock (unchanged); an angle image with the setting off has none
  for fw, angle, enabled, ptm in ((CLARITY_ANGLE, True, True, False), (CLARITY_ANGLE, False, False, False),
                                  (CLARITY_PTM, True, True, True), (CLARITY_STOCK, True, False, False)):
    ci = make(CAR.HONDA_CLARITY, fw, angle=angle)
    assert ci.CS.eps_cal_status.enabled is enabled and EpsCalStatus(ci.CP_SP, ci.CP).enabled is enabled
    assert ci.CS.eps_cal_status.torque_ptm is ptm


def test_no_status_frame_faults_in_angle_mode_and_is_silent_otherwise():
  ci, f = clarity_status()
  states = [f.step() for _ in range(200)]
  assert all(s.steerFaultTemporary for s in states) and ci.CS.eps_cal_status.fault == "no_status"
  assert not ci.CS.eps_cal_status.angle_ready
  ci, f = clarity_status(CLARITY_PTM)
  assert not any(f.step().steerFaultTemporary for _ in range(200))
  assert not ci.CS.eps_cal_status.announced


@pytest.mark.parametrize("active,requested,build,running", [(1, 1, 0x02, 0), (0, 0, 0x02, 0), (3, 3, 0x0A, 8), (4, 4, 0x05, 8)],
                         ids=["MM02_mode1", "MM02_stock", "0x0A_angle", "0x05_mode4"])
def test_v1_builds_are_unsupported(active, requested, build, running):
  ci, f = clarity_status()
  for k in range(10):
    f.step(v1(active, requested, build, counter=k % 4, b0_extra=running))
    f.step()
  assert ci.CS.eps_cal_status.fault == "unsupported_build" and ci.CS.eps_cal_status.build_id == build
  assert not ci.CS.eps_cal_status.angle_ready


@pytest.mark.parametrize("build", [0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, 0x14, 0x17, 0x20])
def test_other_layout4_builds_are_unknown_and_never_steer(build):
  ci, f = clarity_status()
  cs = f.run(10, build=build)
  assert cs.steerFaultTemporary and ci.CS.eps_cal_status.fault == "unknown_build"
  assert ci.CS.eps_cal_status.protocol is None and not ci.CS.eps_cal_status.angle_ready
  for lat in (False, True, True):
    _, fr = e4(ci, f, lat, 5.0, 0.0, v=20.0)
    assert fr[0:2] == bytes(2) and fr[2] == P.V3_STANDBY and fr[3] == 0     # only STANDBY: any other firmware ignores it


@pytest.mark.parametrize("build", [0x15, 0x16])
def test_clarity_v3_is_ready_and_drives(build):
  ci, f = clarity_status()
  cs = f.run(10, build=build, lin_deg=0.0)
  assert not cs.steerFaultTemporary and ci.CS.eps_cal_status.fault == "" and ci.CS.eps_cal_status.protocol == 3
  assert ci.CS.eps_cal_status.angle_ready and ci.CS.eps_cal_status.loop_running
  assert e4(ci, f, False)[1][:4] == bytes((0, 0, P.V3_STANDBY, 0))
  assert e4(ci, f, True, 5.0)[1][2:4] == bytes((P.V3_DRIVE, 0))
  f.run(4, build=build, lin_deg=0.0, fault=True, reason=6)
  assert ci.CS.eps_cal_status.fault == "angle_fault (ANGLE_INVALID)"
  assert e4(ci, f, True, 5.0)[1][:4] == bytes((0, 0, P.V3_STANDBY, 0))


def test_inactive_mode_and_angle_fault_and_loop_not_running():
  ci, f = clarity_status()
  f.run(10, lin_deg=0.0, mode=0, steering=False, reason=1)
  assert ci.CS.eps_cal_status.fault == "inactive_mode" and not ci.CS.eps_cal_status.angle_ready
  f.run(10, lin_deg=0.0, fault=True, reason=4)
  assert ci.CS.eps_cal_status.fault == "angle_fault (JUMP)"
  f.run(10, lin_deg=0.0)
  assert ci.CS.eps_cal_status.fault == ""
  # an angle request held for more than LOOP_START_FRAMES with STEERING clear faults; a request that was never sent does not
  for _ in range(5):
    f.run(2, lin_deg=0.0, steering=False, reason=1)
  assert ci.CS.eps_cal_status.fault == ""
  for _ in range(20):
    ci.CS.eps_cal_status.note_angle_request(True)
    f.run(1, lin_deg=0.0, steering=False, reason=8)
  assert ci.CS.eps_cal_status.fault == "loop_not_running (STOCK_LKAS_NOT_ENGAGED)"
  ci.CS.eps_cal_status.note_angle_request(False)
  f.run(2, lin_deg=0.0, steering=True)
  assert ci.CS.eps_cal_status.fault == ""


def test_status_lost_after_timeout_then_recovers():
  ci, f = clarity_status()
  f.run(10, lin_deg=0.0)
  states = [f.step(lin=None) for _ in range(STATUS_TIMEOUT_FRAMES + 2)]
  assert states[-1].steerFaultTemporary and ci.CS.eps_cal_status.fault in ("lost",)
  f.run(10, lin_deg=0.0)
  assert ci.CS.eps_cal_status.fault == "" and ci.CS.eps_cal_status.angle_ready


def test_bad_checksum_frames_are_ignored():
  ci, f = clarity_status()
  for k in range(40):
    good = v4(counter=k % 4)
    f.step(good[:7] + bytes([good[7] ^ 0x01]))
  assert not ci.CS.eps_cal_status.announced


def test_driver_press_never_sends_yield():
  ci, f = clarity_status()
  f.run(10, lin_deg=0.0)
  for _ in range(100):
    e4(ci, f, True, 5.0, 0.0, v=20.0)
  seen = set()
  for pressed in (True,) * 60 + (False,) * 60:
    f.run(1, lin_deg=0.0)
    _, fr = e4(ci, f, True, 5.0, -8.0, v=20.0, pressed=pressed)
    seen.add(fr[2])
    assert fr[3] == 0 and not fr[2] & 0x80
  assert seen == {P.V3_DRIVE}


# --- driver-facing fault text ---

@pytest.mark.parametrize("fault,build,text", [
  ("", 0x15, ""),
  ("unknown_build", 0x0B, "EPS firmware build 0x0b is not supported: flash build 0x15 or newer"),
  ("unsupported_build", 0x0A, "EPS firmware build 0x0a is not supported: flash build 0x15 or newer"),
  ("unknown_build", 0x17, "EPS firmware build 0x17 is newer than this openpilot: update openpilot"),
  ("no_status", -1, "EPS firmware is not reporting (no 0x6A4)"),
  ("lost", 0x15, "EPS firmware status lost"),
  ("inactive_mode", 0x15, "EPS is not in angle mode yet: re-engage"),
  ("angle_fault (JUMP)", 0x15, "EPS angle fault: jump"),
  ("angle_fault", 0x15, "EPS angle fault: unknown"),
  ("loop_not_running (STALE)", 0x15, "EPS angle loop did not start: stale"),
  ("loop_not_running", 0x15, "EPS angle loop did not start: unknown"),
  ("something_else", 0x15, "EPS interlock: something_else"),
])
def test_fault_text(fault, build, text):
  assert ft.describe(fault, build) == text


def test_fault_text_file_roundtrip(tmp_path):
  path = str(tmp_path / "fault")
  clock = [100.0]
  pub = ft.FaultTextPublisher(path, clock=lambda: clock[0])
  status = SimpleNamespace(enabled=True, fault="lost", build_id=0x15)
  pub.update(status)
  assert ft.read_fault_text(path) == "EPS firmware status lost"
  import os
  mtime = os.stat(path).st_mtime
  assert ft.read_fault_text(path, now=mtime + ft.MAX_AGE_S + 1) == ""                # a dead card: the generic text stays
  assert ft.read_fault_text(str(tmp_path / "missing")) == ""
  clock[0] += 0.1
  pub.update(status)                                                                  # unchanged and fresh: no rewrite
  assert pub.written == 100.0
  clock[0] += ft.REFRESH_S
  pub.update(status)
  assert pub.written == clock[0]
  status.fault = ""
  pub.update(status)
  assert ft.read_fault_text(path) == ""                                               # cleared with the fault
  status.enabled, status.fault = False, "lost"
  pub.update(status)
  assert pub.text == ""                                                               # a disabled interlock publishes nothing


def test_fault_text_publisher_survives_an_unwritable_path(tmp_path):
  pub = ft.FaultTextPublisher(str(tmp_path / "no" / "such" / "dir" / "file"))
  pub.update(SimpleNamespace(enabled=True, fault="lost", build_id=0x15))
  assert pub.written is None and pub.text == "EPS firmware status lost"


def test_interlock_object_after_start():
  ci = make(CAR.HONDA_CLARITY)
  ready(ci)
  assert ci.CS.eps_cal_status.protocol == 3
