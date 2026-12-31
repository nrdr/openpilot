"""Modified EPS: the 0x6A4 EPS_CAL_STATUS interlock, protocol v3, build 0x15 and Clarity 0x16 (meps_protocol.py, spec
rwd-xray lab/PROTOCOL_V3_20261125.md). The v1 builds (MM 0x02, angle 0x04-0x0A, 0x6A4 layouts 2/3) fault
"unsupported_build"; every layout-4 build outside the platform's allowlist (v2 0x0B-0x0D, the prototypes 0x0E-0x14, or a build newer
than this openpilot) faults "unknown_build" (eps_fault_text tells which: "flash build 0x15 or newer", or "update openpilot").

The interlock is enabled in angle mode only:
  - no 0x6A4 ever seen: angle mode faults "no_status"
  - 0x6A4 seen, then silent for more than STATUS_TIMEOUT_FRAMES: fault "lost" (as for missing EPS frames)
  - a frame that is not layout 4 (byte 0 bit 7 clear, a v1 build): "unsupported_build"
  - a layout-4 build not supported on this platform: "unknown_build"
  - active MODE != 1 (angle): "inactive_mode" (the EPS switches at the next LKAS idle, which the fault brings about)
  - FAULT (byte 0 bit 6): "angle_fault (<reason>)"; it drops the request and so clears it
  - an angle request for more than LOOP_START_FRAMES with STEERING (byte 0 bit 5: loop running, no fault, stock LKAS
    engaged) clear: "loop_not_running (<reason>)". The EPS keeps STEERING set through a driver override (it owns the
    override law and openpilot keeps sending DRIVE), so an override does not trip it. Without this a request that never reaches the loop is a silent
    no-steer (audit 11-21 S-4); the fault drops the request, so it retries at the next engage.
A fault sets carState.steerFaultTemporary. Only checksum- and counter-valid frames count (CANParser drops the others).
angle_ready is True only when nothing faults; CarController sends angle payloads only then.
"""
from opendbc.car.carlog import carlog
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.meps_angle_mode import angle_mode
from opendbc.sunnypilot.car.honda.meps_protocol import MODE_ANGLE, decode_layout4, is_layout4, protocol_of
from opendbc.sunnypilot.car.honda.values_ext import HondaFlagsSP

STATUS_TIMEOUT_FRAMES = 50   # carState updates (100 Hz): 0.5 s, 25 periods of the 50 Hz frame
# carState updates (100 Hz) an angle request may go without the EPS reporting its loop running: 100 ms. Owner's 0x09 drives
# (56 engages): first 0x6A4 with the loop running 14 ms after the request rose (median), 34 ms at most.
LOOP_START_FRAMES = 10
MSG = "EPS_CAL_STATUS"
# The Clarity's torque PTM path (a modified ',' image, HondaFlagsSP.EPS_MODIFIED) is unchanged by the angle work: it still asks the
# mode-switch build (0x02, 0xE4 byte 3 = TORQUE_PTM_BYTE3) for mode 1 (CleanPTM) and faults when that build is not in it
TORQUE_PTM_BYTE3 = 0x02
TORQUE_PTM_MODE = 1
MODE_SWITCH_BUILDS = {0x02}


def torque_ptm_clarity(CP, CP_SP) -> bool:
  return bool(CP is not None and not angle_mode(CP_SP) and CP_SP.flags & HondaFlagsSP.EPS_MODIFIED and CP.carFingerprint == CAR.HONDA_CLARITY)


class EpsCalStatus:
  def __init__(self, CP_SP, CP=None):
    self.clarity = CP is not None and CP.carFingerprint == CAR.HONDA_CLARITY
    self.angle = angle_mode(CP_SP)   # angle mode chosen at startup (meps_angle_mode.apply_angle_mode)
    self.torque_ptm = torque_ptm_clarity(CP, CP_SP)
    self.enabled = self.angle or self.torque_ptm
    self.announced = False      # a valid 0x6A4 seen since start
    self.frames_since = 0
    self.last_ts = 0
    self.active_mode = -1
    self.build_id = -1
    self.fault = ""             # "" = OK, else the reason
    self.loop_running = False   # STEERING (byte 0 bit 5)
    self.angle_ref_deg = 0.0
    self.angle_out = 0
    self.request_sent = False   # the angle request bit CarController sent last frame (note_angle_request)
    self.not_running_frames = 0
    self.reason = ""            # the EPS's REASON for not steering (layout 4 byte 2)
    self.clamp = False          # the EPS lateral-accel clamp is acting

  def update(self, cp) -> str:
    if not self.enabled:
      return ""
    ts = cp.ts_nanos[MSG]["COUNTER"]
    if ts and ts != self.last_ts:
      self.last_ts, self.frames_since, self.announced = ts, 0, True
    else:
      self.frames_since += 1
    if self.announced:
      fault = self._check(cp.vl[MSG])
    else:
      fault = "no_status" if self.angle else ""
    if fault != self.fault:
      carlog.warning(f"EPS_CAL_STATUS: {fault or 'ok'} (active mode {self.active_mode}, angle {self.angle}, build {self.build_id:#04x})")
      self.fault = fault
    return fault

  def _check(self, vl) -> str:
    if self.frames_since > STATUS_TIMEOUT_FRAMES:
      return "lost"
    if not self.angle:
      return self._check_torque_ptm(vl)
    if not is_layout4(vl):
      self.build_id = int(vl["BUILD_ID"])
      return "unsupported_build"
    return self._check_layout4(vl)

  def _check_torque_ptm(self, vl) -> str:
    """The Clarity's torque PTM path: the mode-switch build 0x02 must run mode 1; an angle build has no torque PTM mode."""
    if is_layout4(vl):
      self.build_id = int(vl["BUILD_ID"])
      return "mode_not_built"
    self.active_mode, self.build_id = int(vl["ACTIVE_MODE"]), int(vl["BUILD_ID"])
    if self.build_id not in MODE_SWITCH_BUILDS:
      return "unknown_build"
    return "" if self.active_mode == TORQUE_PTM_MODE else "inactive_mode"

  def _check_layout4(self, vl) -> str:
    s = decode_layout4(vl)
    self.build_id, self.active_mode = s["build"], s["mode"]
    self.reason, self.clamp = s["reason_name"], s["clamp"]
    if self.protocol is None:
      return "unknown_build"
    if self.active_mode != MODE_ANGLE:
      return "inactive_mode"
    self.loop_running = s["steering"]
    self.angle_ref_deg, self.angle_out = float(vl["ANGLE_REF"]), int(vl["ANGLE_OUT"])
    self.not_running_frames = self.not_running_frames + 1 if (self.request_sent and not self.loop_running) else 0
    if s["fault"]:
      return f"angle_fault ({self.reason})"
    if self.not_running_frames > LOOP_START_FRAMES:
      return f"loop_not_running ({self.reason})"
    return ""

  def note_angle_request(self, sent: bool) -> None:
    """CarController, every frame in angle mode: whether the 0xE4 it just built carries the angle request."""
    self.request_sent = bool(sent)
    if not self.request_sent:
      self.not_running_frames = 0

  @property
  def protocol(self) -> int | None:
    """3 (byte-2 angle marker); None before a platform-supported build reports."""
    return protocol_of(self.build_id, clarity=self.clarity) if self.announced else None

  @property
  def angle_ready(self) -> bool:
    """Angle mode only: a v3 EPS runs MODE 1, reports no fault, and is not lost."""
    return self.angle and self.announced and self.fault == ""
