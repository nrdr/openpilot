"""Shared harness for the modified-EPS angle tests (build 0x15, protocol v3, sunnypilot/car/honda/meps_*.py): the real
CarInterface on an angle PTM image ('+' in both separator slots), EPS frames (0x6A4 layout 4, 0x6A2 linear angle) built
with the platform's own DBC checksum rules, and the 0xE4 CarController builds through panda's own safety code."""
from dataclasses import replace

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.honda.hondacan import CanBus
from opendbc.car.honda.interface import CarInterface
from opendbc.car.honda.values import CAR, DBC
from opendbc.sunnypilot.car.honda import meps_protocol
from opendbc.sunnypilot.car.interfaces import setup_interfaces
from opendbc.sunnypilot.car.tests.runtime_config import make_test_car_config, with_honda_config

STATUS, LIN = 0x6A4, 0x6A2
DRIVE, STANDBY, YIELD = meps_protocol.V3_DRIVE, meps_protocol.V3_STANDBY, 0x0C   # YIELD: the prototype builds' frame, never sent

CLARITY_ANGLE = b"39990+TRW+A020\x00\x00"
CLARITY_PTM = b"39990-TRW,A020\x00\x00"
CLARITY_STOCK = b"39990-TRW-A020\x00\x00"

# platform -> (angle image, torque image, stock image) of one build of its family
FLEET = {
  CAR.HONDA_CLARITY: (CLARITY_ANGLE, CLARITY_PTM, CLARITY_STOCK),
  CAR.HONDA_CIVIC: (b"39990+TEG+A010\x00\x00", b"39990-TEG,A010\x00\x00", b"39990-TEG-A010\x00\x00"),
  CAR.HONDA_CIVIC_BOSCH: (b"39990+TGG+A120\x00\x00", b"39990-TGG,A120\x00\x00", b"39990-TGG-A120\x00\x00"),
  CAR.HONDA_CRV_5G: (b"39990+TLA+A220\x00\x00", b"39990-TLA,A220\x00\x00", b"39990-TLA-A220\x00\x00"),
  CAR.HONDA_INSIGHT: (b"39990+TXM+A040\x00\x00", b"39990-TXM,A040\x00\x00", b"39990-TXM-A040\x00\x00"),
  CAR.ACURA_RDX_3G: (b"39990+TJB+A220\x00\x00", b"39990-TJB,A220\x00\x00", b"39990-TJB-A220\x00\x00"),
  CAR.ACURA_RDX_3G_MMR: (b"39990+TJB+A220\x00\x00", b"39990-TJB,A220\x00\x00", b"39990-TJB-A220\x00\x00"),
  CAR.HONDA_ODYSSEY: (b"39990+THR+A020\x00\x00", b"39990-THR,A020\x00\x00", b"39990-THR-A020\x00\x00"),
  CAR.HONDA_FIT: (b"39990+T5R+C030\x00\x00", b"39990-T5R,C030\x00\x00", b"39990-T5R-C030\x00\x00"),
  CAR.HONDA_RIDGELINE: (b"39990+T6Z+A110\x00\x00", b"39990-T6Z,A110\x00\x00", b"39990-T6Z-A110\x00\x00"),
  CAR.HONDA_PILOT: (b"39990+TG7+A070\x00\x00", b"39990-TG7,A070\x00\x00", b"39990-TG7-A070\x00\x00"),
}


def eps(version):
  return structs.CarParams.CarFw(ecu="eps", address=0x18DA30F1, fwVersion=version)


def make(car, version=None, angle=True, config=None):
  """The CarInterface the host builds: get_params, get_params_sp, then setup_interfaces applies the startup setting."""
  version = FLEET[car][0] if version is None else version
  cfg = with_honda_config(config or make_test_car_config(), meps_angle_mode=angle)
  cfg.honda.provider.live_tuning = replace(cfg.honda.provider.live_tuning, override_fade_up_s=0.0)
  fw = [eps(version)]
  fp = gen_empty_fingerprint()
  cp = CarInterface.get_params(car, fp, fw, False, False, False, interface_config=cfg)
  cp.carFw = fw
  sp = CarInterface.get_params_sp(cp, car, fp, fw, False, False, False)
  setup_interfaces(CarInterface, cp, sp, cfg)
  ci = CarInterface(cp, sp, cfg)
  ci.update([])
  return ci


def honda_checksum(b, addr):
  s = sum((x >> 4) + (x & 0xF) for x in b[:-1]) + (b[-1] >> 4) + sum((addr >> (4 * k)) & 0xF for k in range(3))
  return (8 - s) & 0xF


def v4(mode=1, steering=True, fault=False, clamp=False, lkas=2, build=0x15, reason=0, gain=15, ref=0, out=0, counter=0):
  """A 0x6A4 layout-4 status frame (meps_protocol.py)."""
  b = bytearray(8)
  b[0] = 0x80 | (0x40 if fault else 0) | (0x20 if steering else 0) | (0x10 if clamp else 0) | ((lkas & 3) << 2) | (mode & 3)
  b[1] = build
  b[2] = ((gain & 0xF) << 4) | (reason & 0xF)
  b[3:5] = (ref & 0xFFFF).to_bytes(2, "big")
  b[5:7] = (out & 0xFFFF).to_bytes(2, "big")
  b[7] = (counter & 3) << 4
  b[7] |= honda_checksum(bytes(b), STATUS)
  return bytes(b)


def v1(active=1, requested=1, build=0x02, counter=0, b0_extra=0):
  """A v1 status frame (layout 2/3: requested mode in byte 0 bits 7:4, never bit 7)."""
  b = bytearray([(requested << 4) | active | b0_extra, build, 0, 0, 0, 0, 0, counter << 4])
  b[7] |= honda_checksum(bytes(b), STATUS)
  return bytes(b)


def lin_frame(lin_deg, pub_deg, counter, loop=1, ref_latched=1):
  b = bytearray(8)
  b[0:2] = (int(round(-10 * lin_deg)) & 0xFFFF).to_bytes(2, "big")   # STEER_ANGLE sign (raw = -10 x deg)
  b[2:4] = (int(round(-10 * pub_deg)) & 0xFFFF).to_bytes(2, "big")
  b[6] = loop | (ref_latched << 1)
  b[7] = (counter & 3) << 4
  b[7] |= honda_checksum(bytes(b), LIN)
  return bytes(b)


class Feed:
  """carState at 100 Hz with 0x6A4 at 50 Hz (every other update), like the car; no 0x6A2 unless lin is given."""
  def __init__(self, ci):
    self.ci, self.t, self.k = ci, 1_000_000_000, 0
    self.bus = CanBus(ci.CP).pt

  def step(self, status=None, lin=None):
    self.t += 10_000_000
    frames = []
    if status is not None:
      frames.append((STATUS, status, self.bus))
    if lin is not None:
      frames.append((LIN, lin, self.bus))
    self.k += 1
    return self.ci.update([(self.t, frames)])[0]

  def run(self, n, build=0x15, lin_deg=None, **status):
    """n carState updates: 0x6A4 every other one, 0x6A2 every one when lin_deg is not None."""
    cs = None
    for _ in range(n):
      st = v4(build=build, counter=(self.k // 2) % 4, **status) if self.k % 2 == 0 else None
      ln = lin_frame(lin_deg, 0.97 * lin_deg, self.k % 4) if lin_deg is not None else None
      cs = self.step(st, ln)
    return cs


def target(dat):
  return int.from_bytes(dat[0:2], "big", signed=True)


def e4(ci, feed, lat, desired=0.0, measured=0.0, v=10.0, pressed=False):
  """One CarController.apply; the 0xE4 payload (carState.out is set by hand: no wheel-speed frames here)."""
  ci.CS.out = structs.CarState(vEgo=float(v), steeringAngleDeg=float(measured), steeringRateDeg=0.0,
                               steeringPressed=bool(pressed)).as_reader()
  ci.CS.steer_control_active = True
  cc = structs.CarControl(enabled=lat, latActive=lat)
  cc.actuators.steeringAngleDeg = float(desired)
  feed.t += 10_000_000
  out, sends = ci.apply(cc.as_reader(), structs.CarControlSP(), feed.t)
  frames = [bytes(d) for a, d, _ in sends if a == 0xE4]
  assert len(frames) == 1
  return out, frames[0]


def ready(ci, lin_deg=0.0):
  """A started angle car: 0x6A4 reports build 0x15 in MODE 1 and 0x6A2 is fresh."""
  feed = Feed(ci)
  feed.run(8, lin_deg=lin_deg)
  assert ci.CS.eps_cal_status.angle_ready and ci.CS.linear_angle.steer_ok
  return feed


def packer(car):
  return CANPacker(DBC[car][Bus.pt])
