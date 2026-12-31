"""Angle-mode startup (meps_angle_mode.apply_angle_mode), the angle images' fingerprints, and the 0xE4 v3 frames
(hondacan.create_steering_control), for the whole 0x15 fleet."""
import pytest

from opendbc.car import structs
from opendbc.car.fw_versions import match_fw_to_car_exact
from opendbc.car.honda import hondacan
from opendbc.car.honda.fingerprints import FW_VERSIONS
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
from opendbc.sunnypilot.car.honda.fingerprints_ext import ANGLE_EPS_FW
from opendbc.sunnypilot.car.honda.meps_angle_profiles import ANGLE_PROFILES, OWN_GEOMETRY, safety_param_bits
from opendbc.sunnypilot.car.honda.values_ext import HondaFlagsSP, HondaSafetyFlagsSP
from opendbc.sunnypilot.car.honda.tests.meps_helpers import DRIVE, FLEET, STANDBY, make, packer

Ecu = structs.CarParams.Ecu
ANGLE_CASES = [(car, fw) for car, fws in ANGLE_EPS_FW.items() for fw in fws] + [(CAR.ACURA_RDX_3G_MMR, FLEET[CAR.ACURA_RDX_3G_MMR][0])]
IDS = [f"{car}-{fw[:14].decode()}" for car, fw in ANGLE_CASES]
TORQUE = structs.CarParams.SteerControlType.torque
ANGLE = structs.CarParams.SteerControlType.angle


@pytest.mark.parametrize("car,fw", ANGLE_CASES, ids=IDS)
def test_angle_image_selects_angle_mode(car, fw):
  ci = make(car, fw)
  assert ci.CP_SP.flags & HondaFlagsSP.MEPS_ANGLE_MODE and ci.CP_SP.flags & HondaFlagsSP.EPS_ANGLE_PTM
  assert not ci.CP_SP.flags & HondaFlagsSP.EPS_MODIFIED                      # that is the torque PTM images' flag
  assert ci.CP.steerControlType == ANGLE and not ci.CP.dashcamOnly
  assert ci.CP_SP.safetyParam & HondaSafetyFlagsSP.MEPS_ANGLE
  profile = ANGLE_PROFILES.get(car)
  assert (ci.CP_SP.safetyParam & 0xE000) == (safety_param_bits(profile) if profile else 0)
  if profile:
    assert ci.CP.steerRatio == pytest.approx(OWN_GEOMETRY[car].steer_ratio)    # paramsd starts at the on-center ratio
    assert ci.CC.angle_sender.profile is profile
  else:
    assert car == CAR.HONDA_CLARITY and ci.CC.angle_sender.profile is None
  assert ci.CP.maxLateralAccel == 3.0 and ci.CP.steerAtStandstill and ci.CP.minSteerSpeed == -1.0
  assert cam.angle_mode(ci.CP_SP) and ci.CS.eps_cal_status.enabled and ci.CS.linear_angle.enabled


@pytest.mark.parametrize("car", sorted(FLEET), ids=str)
def test_torque_and_stock_images_and_the_setting_off_keep_torque_mode(car):
  angle, torque, stock = FLEET[car]
  for fw, setting in ((torque, True), (stock, True), (angle, False)):
    ci = make(car, fw, angle=setting)
    assert not ci.CP_SP.flags & HondaFlagsSP.MEPS_ANGLE_MODE and ci.CP.steerControlType == TORQUE
    assert not ci.CP_SP.safetyParam & (HondaSafetyFlagsSP.MEPS_ANGLE | 0xE000)
    assert ci.CC.angle_sender is None and not ci.CS.eps_cal_status.angle and not ci.CS.linear_angle.enabled


@pytest.mark.parametrize("car", sorted(FLEET), ids=str)
def test_angle_image_with_the_setting_off_is_a_stock_eps(car):
  # the angle image's torque mode is the STOCK firmware: stock tune, no torque PTM flag, whatever the car
  angle, _, stock = FLEET[car]
  off, ref = make(car, angle, angle=False), make(car, stock, angle=False)
  assert not off.CP_SP.flags & HondaFlagsSP.EPS_MODIFIED
  assert off.CP_SP.flags == ref.CP_SP.flags | HondaFlagsSP.EPS_ANGLE_PTM
  assert off.CP.lateralTuning.to_dict() == ref.CP.lateralTuning.to_dict()
  assert off.CP.lateralParams.to_dict() == ref.CP.lateralParams.to_dict()
  assert off.CP.steerActuatorDelay == ref.CP.steerActuatorDelay and off.CP.minSteerSpeed == ref.CP.minSteerSpeed


@pytest.mark.parametrize("car", sorted(FLEET), ids=str)
def test_torque_ptm_image_keeps_its_torque_tune_flag(car):
  _, torque, _ = FLEET[car]
  ci = make(car, torque, angle=True)
  assert ci.CP_SP.flags & HondaFlagsSP.EPS_MODIFIED and not ci.CP_SP.flags & HondaFlagsSP.EPS_ANGLE_PTM


@pytest.mark.parametrize("fw,ok", [(b"39990+TRW+A020\x00\x00", True), (b"39990-TRW,A020\x00\x00", False), (b"39990-TRW-A020\x00\x00", False),
                                   (b"39990+TRW,A020\x00\x00", False), (b"39990,TRW+A020\x00\x00", False), (b"", False), (b"39990+TRW", False)])
def test_angle_image_id_needs_plus_in_both_slots(fw, ok):
  assert cam.is_angle_ptm_id(fw) is ok


def test_unrelated_cars_are_untouched():
  # a car without an angle profile that is not the Clarity never runs angle mode, even on a '+' image
  ci = make(CAR.HONDA_ACCORD, b"39990+TVA+A150\x00\x00")
  assert not ci.CP_SP.flags & HondaFlagsSP.MEPS_ANGLE_MODE and ci.CP.steerControlType == TORQUE
  assert ci.CP_SP.flags & HondaFlagsSP.EPS_ANGLE_PTM and not cam.angle_build(ci.CP, ci.CP_SP)


def test_no_eps_flag_no_angle_mode():
  ci = make(CAR.HONDA_CLARITY, b"unknown")
  assert not cam.angle_mode(ci.CP_SP)


# --- fingerprints ---

def test_every_angle_image_fingerprints_its_car():
  for car, fws in ANGLE_EPS_FW.items():
    known = FW_VERSIONS[car][(Ecu.eps, 0x18da30f1, None)]
    for fw in fws:
      assert fw in known and cam.is_angle_ptm_id(fw)
      assert len(fw) == 16 and fw.endswith(b"\x00\x00")


def test_mmr_is_deliberately_absent():
  # MMR identifies from its camera/radar; a new required EPS record would break stock cars (test_rdx_e4.py)
  assert CAR.ACURA_RDX_3G_MMR not in ANGLE_EPS_FW and (Ecu.eps, 0x18da30f1, None) not in FW_VERSIONS[CAR.ACURA_RDX_3G_MMR]
  assert ANGLE_PROFILES[CAR.ACURA_RDX_3G_MMR] is ANGLE_PROFILES[CAR.ACURA_RDX_3G]


@pytest.mark.parametrize("car", [CAR.ACURA_RDX_3G, CAR.HONDA_CLARITY])
def test_angle_image_matches_exactly_its_car(car):
  live = {key[1:]: {versions[0]} for key, versions in FW_VERSIONS[car].items()}
  assert match_fw_to_car_exact(live, "honda") == {car}
  live[(0x18DA30F1, None)] = {ANGLE_EPS_FW[car][0]}
  assert match_fw_to_car_exact(live, "honda") == {car}
  assert not match_fw_to_car_exact({(0x18DA30F1, None): {ANGLE_EPS_FW[car][0]}}, "honda")   # an EPS alone identifies nothing


def test_the_eps_version_regex_accepts_plus_images():
  from opendbc.car.honda.values import FW_QUERY_CONFIG
  import re
  for fws in ANGLE_EPS_FW.values():
    assert all(re.search(FW_QUERY_CONFIG.fw_version_regex, fw) for fw in fws)


# --- the 0xE4 v3 frames ---

@pytest.mark.parametrize("car", [CAR.HONDA_CLARITY, CAR.HONDA_CIVIC, CAR.HONDA_ODYSSEY, CAR.HONDA_FIT, CAR.HONDA_RIDGELINE, CAR.HONDA_PILOT,
                                 CAR.ACURA_RDX_3G, CAR.HONDA_CIVIC_BOSCH, CAR.HONDA_CRV_5G, CAR.HONDA_INSIGHT], ids=str)
def test_v3_packer_byte2_on_bosch_and_nidec(car):
  can = type("C", (), {"lkas": 0})()
  pk = packer(car)
  for b2, tg in ((DRIVE, -1234), (DRIVE, 32767), (STANDBY, 0)):
    _, dat, _ = hondacan.create_steering_control(pk, can, tg, True, False, v3_byte2=b2)
    assert dat[2] == b2 and dat[3] == 0 and int.from_bytes(dat[0:2], "big", signed=True) == tg
    assert not dat[2] & 0x80 and dat[2] & 0x0C == 0x0C                      # request bit 0, marker set


def test_torque_frames_never_carry_the_marker_and_use_the_stock_fields():
  can = type("C", (), {"lkas": 0})()
  for car in (CAR.HONDA_CLARITY, CAR.ACURA_RDX_3G):
    _, dat, _ = hondacan.create_steering_control(packer(car), can, 1000, True, False)
    assert dat[2] & 0x0C != 0x0C and dat[3] == 0 and dat[2] & 0x80
    _, dat, _ = hondacan.create_steering_control(packer(car), can, 1000, False, False)
    assert dat[0:2] == bytes(2) and not dat[2] & 0x80


def test_apply_angle_mode_returns_the_params_and_is_idempotent_on_other_cars():
  ci = make(CAR.HONDA_CIVIC, FLEET[CAR.HONDA_CIVIC][1])
  cp, sp = ci.CP, ci.CP_SP
  before = (cp.to_dict(), sp.flags, sp.safetyParam)
  assert cam.apply_angle_mode(cp, sp, True) is cp
  assert (cp.to_dict(), sp.flags, sp.safetyParam) == before
