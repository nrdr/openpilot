"""Build 0x15 on every family of the fleet: the real CarInterface on the car's angle image, the EPS's 0x6A4 / 0x6A2 frames on the
car's powertrain bus, the real CarController and packer, and every 0xE4 it builds through panda's own safety code (libsafety,
hondaNidec or hondaBosch with the angle bit and the car's profile row in the sunnypilot safety param)."""
import numpy as np
import pytest

from opendbc.car import Bus, structs
from opendbc.car.honda.values import CAR, DBC
from opendbc.can import CANPacker
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
from opendbc.sunnypilot.car.honda.meps_linear_angle import SEND_FRAMES
from opendbc.sunnypilot.car.honda.tests.meps_helpers import DRIVE, FLEET, LIN, STANDBY, STATUS, YIELD, lin_frame, make, v4
from opendbc.car.honda.hondacan import CanBus

SAFETY = libsafety_py.libsafety
# (platform, family) of every angle family the fleet runs
FAMILIES = {
  "clarity": CAR.HONDA_CLARITY, "civic-nidec": CAR.HONDA_CIVIC, "civic-bosch": CAR.HONDA_CIVIC_BOSCH, "crv": CAR.HONDA_CRV_5G,
  "insight": CAR.HONDA_INSIGHT, "rdx": CAR.ACURA_RDX_3G, "rdx-mmr": CAR.ACURA_RDX_3G_MMR, "odyssey": CAR.HONDA_ODYSSEY,
  "fit": CAR.HONDA_FIT, "ridgeline": CAR.HONDA_RIDGELINE, "pilot": CAR.HONDA_PILOT,
}


class Car:
  """The EPS side of the bus at 100 Hz (0x6A2 every frame, 0x6A4 every other), openpilot's CarInterface, and panda."""
  def __init__(self, ci, v=15.0, wheel=0.0, send_lin=True, build=0x15):
    self.ci, self.v, self.wheel, self.send_lin, self.build = ci, float(v), float(wheel), send_lin, build
    self.bus = CanBus(ci.CP)
    self.k, self.t = 0, 1_000_000_000
    self.packer = CANPacker(DBC[ci.CP.carFingerprint][Bus.pt])
    sc = ci.CP.safetyConfigs[-1]
    SAFETY.set_current_safety_param_sp(int(ci.CP_SP.safetyParam))
    SAFETY.set_safety_hooks(sc.safetyModel.raw, int(sc.safetyParam))
    SAFETY.set_controls_allowed(True)
    for _ in range(6):   # panda: vehicle_speed.min over the last 6 samples
      msg = self.packer.make_can_msg("ENGINE_DATA", self.bus.pt, {"XMISSION_SPEED": self.v * 3.6})
      SAFETY.safety_rx_hook(libsafety_py.make_CANPacket(msg[0], msg[2], msg[1]))

  def frames(self):
    out = []
    if self.k % 2 == 0:
      out.append((STATUS, v4(build=self.build, counter=(self.k // 2) % 4), self.bus.pt))
    if self.send_lin:
      out.append((LIN, lin_frame(self.wheel, 0.97 * self.wheel, self.k % 4), self.bus.pt))
    return out

  def step(self, lat, desired, pressed=False):
    self.k += 1
    self.t += 10_000_000
    SAFETY.set_timer((self.t // 1000) & 0xFFFFFFFF)
    frames = self.frames()
    for addr, dat, bus in frames:
      SAFETY.safety_rx_hook(libsafety_py.make_CANPacket(addr, bus, dat))
    cs, _ = self.ci.update([(self.t, frames)])
    self.ci.CS.out = structs.CarState(vEgo=self.v, steeringAngleDeg=cs.steeringAngleDeg, steeringRateDeg=0.0,
                                      steeringPressed=bool(pressed)).as_reader()
    self.ci.CS.steer_control_active = True
    cc = structs.CarControl(enabled=lat, latActive=lat)
    cc.actuators.steeringAngleDeg = float(desired)
    _, sends = self.ci.apply(cc.as_reader(), structs.CarControlSP(), self.t)
    e4 = [(bytes(d), b) for a, d, b in sends if a == 0xE4]
    assert len(e4) == 1
    dat, bus = e4[0]
    assert bus == self.bus.lkas
    ok = SAFETY.safety_tx_hook(libsafety_py.make_CANPacket(0xE4, bus, dat))
    return cs, dat, ok


def target_deg(dat):
  return int.from_bytes(dat[0:2], "big", signed=True) / -10.


@pytest.fixture(params=[*sorted(FAMILIES), "clarity-0x16"], ids=str)
def car(request):
  if request.param == "clarity-0x16":
    return Car(make(CAR.HONDA_CLARITY), build=0x16)
  return Car(make(FAMILIES[request.param]))


def settle(car, n=30):
  for _ in range(n):
    car.step(False, 0.0)


def test_standby_until_lateral_and_the_interlock_is_ready(car):
  frames = [car.step(False, 5.0)[1:] for _ in range(20)]
  assert all(d[2] == STANDBY and d[0:2] == bytes(2) and d[3] == 0 and ok for d, ok in frames)   # panda passes STANDBY
  assert car.ci.CS.eps_cal_status.angle_ready and car.ci.CS.linear_angle.steer_ok


def test_drive_goes_out_only_with_a_ready_interlock_and_panda_passes_every_frame(car):
  settle(car)
  lim = cam.std_angle_limit(car.v, car.ci.CC.angle_sender.profile)
  plan = min(10.0, 0.3 * lim)
  seen = []
  for i in range(400):
    cs, dat, ok = car.step(True, plan * np.sin(i / 60.0) + 0.2 * plan)
    assert ok, (i, dat.hex())
    assert dat[2] == DRIVE and dat[3] == 0 and not dat[2] & 0x80
    car.wheel = target_deg(dat)                                              # the wheel follows the target
    seen.append(car.wheel)
  assert max(seen) - min(seen) > plan                                        # it moved along the plan
  assert not cs.steerFaultTemporary


def test_a_driver_press_never_yields_and_panda_passes(car):
  settle(car)
  for i in range(300):
    pressed = 100 <= i < 220
    if pressed:
      car.wheel = min(car.wheel + 0.2, 25.0)                                 # the driver turns the wheel away
    _, dat, ok = car.step(True, 3.0, pressed=pressed)
    assert ok and dat[2] == DRIVE and dat[2] != YIELD and dat[3] == 0, (i, dat.hex())


@pytest.mark.parametrize("build", [0x0B, 0x0E, 0x14, 0x17])
def test_other_builds_get_only_standby(car, build):
  car.build = build
  for lat in (False, True, True, True):
    for _ in range(20):
      _, dat, ok = car.step(lat, 5.0)
      assert ok and dat[2] == STANDBY and dat[0:2] == bytes(2)
  assert car.ci.CS.eps_cal_status.fault == "unknown_build"


@pytest.mark.parametrize("platform", [platform for platform in FLEET if platform != CAR.HONDA_CLARITY])
def test_build_16_stays_unsupported_outside_clarity(platform):
  car = Car(make(platform), build=0x16)
  settle(car)
  _, dat, ok = car.step(True, 5.0)
  assert ok and dat[:4] == bytes((0, 0, STANDBY, 0))
  assert car.ci.CS.eps_cal_status.fault == "unknown_build"
  assert car.ci.CS.eps_cal_status.protocol is None


def test_no_0x6A2_means_no_drive(car):
  car.send_lin = False
  for lat in (False, True, True):
    for _ in range(40):
      cs, dat, ok = car.step(lat, 5.0)
      assert ok and dat[2] == STANDBY and dat[0:2] == bytes(2)
  assert cs.steerFaultTemporary and car.ci.CS.linear_angle.fault_reason == "no_linear_angle"


def test_a_lost_0x6A2_drops_the_request_before_panda_blocks(car):
  settle(car)
  for _ in range(50):
    _, dat, ok = car.step(True, 2.0)
    car.wheel = target_deg(dat)
    assert dat[2] == DRIVE and ok
  car.send_lin = False
  drive_frames = 0
  for _ in range(20):
    _, dat, ok = car.step(True, 2.0)
    assert ok                                                                # panda never has to block openpilot's frame
    drive_frames += dat[2] == DRIVE
  assert drive_frames <= SEND_FRAMES + 1 and dat[2] == STANDBY


def test_wheel_beyond_the_limit_does_not_engage(car):
  settle(car)
  car.wheel = cam.std_angle_limit(car.v, car.ci.CC.angle_sender.profile) + 30.0
  for _ in range(20):
    _, dat, ok = car.step(True, 2.0)
    assert ok and dat[2] == STANDBY                                          # panda would block every frame; openpilot waits


def test_panda_blocks_a_yield_frame_and_the_torque_marker(car):
  settle(car)
  from opendbc.car.honda import hondacan
  can = type("C", (), {"lkas": car.bus.lkas})()
  for b2 in (YIELD, 0x8C, 0x0E):
    car.t += 10_000_000
    SAFETY.set_timer((car.t // 1000) & 0xFFFFFFFF)
    _, dat, _ = hondacan.create_steering_control(car.packer, can, 0, True, False, v3_byte2=b2)
    assert not SAFETY.safety_tx_hook(libsafety_py.make_CANPacket(0xE4, car.bus.lkas, dat))


def test_every_family_is_covered():
  assert set(FAMILIES.values()) == set(FLEET)
