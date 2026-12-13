"""The Clarity's torque PTM path is unchanged by the angle work: a modified ',' image still requests mode 1 (CleanPTM) in 0xE4
byte 3, keeps its PTM tune, and steers through the mode-switch build's 0x6A4 interlock exactly as before."""
from dataclasses import replace

import pytest

from opendbc.can import CANPacker
from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.honda.interface import CarInterface
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.values_ext import HondaFlagsSP
from opendbc.sunnypilot.car.interfaces import setup_interfaces
from opendbc.sunnypilot.car.tests.runtime_config import make_test_car_config, with_honda_config

PTM = b"39990-TRW,A020\x00\x00"
PTM2 = b"39990+TRW+A020\x00\x00"
STOCK = b"39990-TRW-A020\x00\x00"
DBC = "honda_clarity_hybrid_2018_can_generated"


def clarity(fw=PTM, angle=False, **live):
  config = with_honda_config(make_test_car_config(), meps_angle_mode=angle)
  live = {"override_fade_up_s": 0.0, **live}
  config.honda.provider.live_tuning = replace(config.honda.provider.live_tuning, steer_delta_limiter_enabled=False,
                                            live_learning_gas=False, **live)
  car_fw = [structs.CarParams.CarFw(ecu="eps", fwVersion=fw, address=0x18DA30F1)]
  fp = gen_empty_fingerprint()
  cp = CarInterface.get_params(CAR.HONDA_CLARITY, fp, car_fw, False, False, False, interface_config=config)
  sp = CarInterface.get_params_sp(cp, CAR.HONDA_CLARITY, fp, car_fw, False, False, False)
  setup_interfaces(CarInterface, cp, sp, config)
  ci = CarInterface(cp, sp, config)
  ci.update([])
  return ci


class Feed:
  def __init__(self, ci):
    self.ci, self.t, self.n = ci, 1_000_000_000, 0
    self.packer = CANPacker(DBC)

  def status(self, active=3, requested=3, build=0x04, running=True, fault=0, why=0):
    vals = {"REQUESTED_MODE": requested, "ACTIVE_MODE": active, "ANGLE_LOOP_RUNNING": int(running), "BUILD_ID": build,
            "ANGLE_FAULT": fault, "ANGLE_FAULT_WHY": why, "ANGLE_TARGET_HELD": int(running), "ANGLE_LOOP_ACTIVE": int(running),
            "COUNTER": self.n % 4}
    self.n += 1
    return self.packer.make_can_msg("EPS_CAL_STATUS", 0, vals)

  def run(self, k, **kw):
    for _ in range(k):
      self.t += 10_000_000
      addr, dat, bus = self.status(**kw)
      self.ci.update([(self.t, [(addr, dat, bus)])])
      self.t += 10_000_000
      self.ci.update([(self.t, [])])


_CLOCK = [2_000_000_000]


def e4(ci, lat, angle_des=0.0, measured=0.0, v=10.0, pressed=False, torque=0.0, t=None):
  t = _CLOCK if t is None else t
  ci.CS.out.vEgo = v
  ci.CS.out.steeringAngleDeg = measured
  ci.CS.out.steeringRateDeg = 0.0
  ci.CS.out.steeringPressed = pressed
  ci.CS.steer_control_active = True
  cc = structs.CarControl(enabled=lat, latActive=lat)
  cc.actuators.steeringAngleDeg = angle_des
  cc.actuators.torque = torque
  t[0] += 10_000_000
  out, msgs = ci.apply(cc.as_reader(), structs.CarControlSP(), t[0])
  f = [bytes(d) for a, d, _ in msgs if a == 0xE4]
  assert len(f) == 1
  return out, f[0]


# --- torque mode: byte 3 request, firmware recognition ---


@pytest.mark.parametrize("fw,byte3", [(PTM, 0x02), (STOCK, 0x00)])
def test_torque_ptm_byte3_and_stock_tune_unchanged(fw, byte3):
  ci = clarity(fw)
  _, d = e4(ci, True, torque=0.1)
  assert d[3] == byte3 and not d[2] & 0x7F            # no angle marker, no payload bit: a plain torque frame
  assert bool(ci.CP_SP.flags & HondaFlagsSP.EPS_MODIFIED) == (fw == PTM)


def test_torque_ptm_tune_is_the_same_as_before():
  ci = clarity(PTM)
  # recorded from nrdr-development before the angle work (the full CarParams of every ',' image matches it)
  assert list(ci.CP.lateralParams.torqueBP) == [0, 3840] and list(ci.CP.lateralParams.torqueV) == [0, 3840]
  assert list(ci.CP.lateralTuning.pid.kpV) == pytest.approx([0.03]) and list(ci.CP.lateralTuning.pid.kiV) == pytest.approx([0.01])
  assert ci.CP.lateralTuning.pid.kf == pytest.approx(1.2e-5)


def test_torque_mode_without_status_frame_is_ok_and_wrong_mode_faults():
  ci = clarity(PTM)
  f = Feed(ci)
  for _ in range(20):
    f.t += 10_000_000
    ci.update([(f.t, [])])
  assert ci.CS.eps_cal_status.fault == ""                                  # stock/CleanPTM/P1 send no 0x6A4: fine
  f.run(8, active=0, requested=1, build=0x02, running=False)
  assert ci.CS.eps_cal_status.fault == "inactive_mode"                     # mode switch pending: steer fault
  f.run(8, active=1, requested=1, build=0x02, running=False)
  assert ci.CS.eps_cal_status.fault == ""


def test_torque_ptm_with_angle_setting_stays_a_torque_car():
  ci = clarity(PTM, angle=True)
  assert not ci.CP_SP.flags & HondaFlagsSP.MEPS_ANGLE_MODE
  assert ci.CP.steerControlType != structs.CarParams.SteerControlType.angle
  _, d = e4(ci, True, torque=0.1)
  assert d[3] == 0x02
