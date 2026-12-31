"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

from opendbc.car.structs import CarParams
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.values_ext import RDX_TJB_A220_PTM

Ecu = CarParams.Ecu

FW_VERSIONS_EXT = {
  # 3G already fingerprints its EPS. MMR fingerprints its camera/radar, not its EPS.
  CAR.ACURA_RDX_3G: {
    (Ecu.eps, 0x18da30f1, None): [RDX_TJB_A220_PTM],
  },
  CAR.HONDA_ACCORD: {
    (Ecu.eps, 0x18da30f1, None): [
      b'39990-TVA,A150\x00\x00',
    ],
  },
  CAR.HONDA_CIVIC: {
    (Ecu.eps, 0x18da30f1, None): [
      b'39990-TBA,A030\x00\x00',
    ],
  },
  CAR.HONDA_CIVIC_BOSCH: {
    (Ecu.eps, 0x18da30f1, None): [
      b'39990-TGG,A020\x00\x00',
      b'39990-TGG,A120\x00\x00',
    ],
  },
  CAR.HONDA_CRV_5G: {
    (Ecu.eps, 0x18da30f1, None): [
      b'39990-TLA,A040\x00\x00',
    ],
  },
  CAR.HONDA_CLARITY: {
    (Ecu.shiftByWire, 0x18da0bf1, None): [
      b'54008-TRW-A910\x00\x00',
    ],
    (Ecu.vsa, 0x18da28f1, None): [
      b'57114-TRW-A010\x00\x00',
      b'57114-TRW-A020\x00\x00',
    ],
    (Ecu.eps, 0x18da30f1, None): [
      b'39990-TRW-A020\x00\x00',
      # Modified firmware reports either delimiter form.
      b'39990-TRW,A020\x00\x00',
      b'39990,TRW,A020\x00\x00',
      b'39990+TRW+A020\x00\x00',  # PTM 2.0 / angle PTM (EPS build 0x05 on)
    ],
    (Ecu.srs, 0x18da53f1, None): [
      b'77959-TRW-A210\x00\x00',
      b'77959-TRW-A220\x00\x00',
    ],
    (Ecu.gateway, 0x18daeff1, None): [
      b'38897-TRW-A010\x00\x00',
    ],
    (Ecu.fwdRadar, 0x18dab0f1, None): [
      b'36161-TRW-A110\x00\x00',
    ],
  },
  CAR.HONDA_ACCORD_9G: {
    (Ecu.gateway, 0x18DAEFF1, None): [
      b'38897-T3W-0130\x00\x00',
    ],
    (Ecu.vsa, 0x18DA28F1, None): [
      b'57114-T2F-X840\x00\x00',
    ],
    (Ecu.fwdRadar, 0x18DAB0F1, None): [
      b'36161-T2F-A140\x00\x00',
      b'36161-T3Z-A830\x00\x00'
    ],
    (Ecu.srs, 0x18DA53F1, None): [
      b'77959-T2F-A030\x00\x00',
      b'77959-T3Z-A020\x00\x00',
    ],
  },
  CAR.ACURA_MDX_3G: {
    (Ecu.vsa, 0x18da28f1, None): [
      b'57114-TRX-H130\x00\x00',
      b'57114-TYS-A910\x00\x00',
      b'57114-TZ6-A810\x00\x00',
      b'57114-TZ6-A910\x00\x00',
    ],
    (Ecu.fwdRadar, 0x18dab0f1, None): [
      b'36161-TYS-A020\x00\x00', # unknown
      b'36161-TYT-A220\x00\x00',
      b'36161-TZ6-A340\x00\x00', # unknown
      b'36161-TZ6-A640\x00\x00', # unknown
      b'36161-TZ6-A730\x00\x00',
      b'36161-TRX-A820\x00\x00',
    ],
    (Ecu.shiftByWire, 0x18da0bf1, None): [
      b'54008-TRX-A710\x00\x00',
      b'54008-TZ5-A710\x00\x00',
      b'54008-TZ5-A911\x00\x00',
      b'54008-TZ5-A910\x00\x00',
      b'77959-TZ5-A110\x00\x00',
    ],
    (Ecu.srs, 0x18da53f1, None): [
      b'77959-TRX-A011\x00\x00',
      b'77959-TZ5-A110\x00\x00',
      b'77959-TZ5-A220\x00\x00',
    ],
    (Ecu.gateway, 0x18daeff1, None): [
      b'38897-TYR-A010\x00\x00',
      b'38897-TYR-A011\x00\x00', # unknown
      b'38897-TZ5-A110\x00\x00', # unknown
      b'38897-TRX-A220\x00\x00',
    ],
    (Ecu.transmission, 0x18da1ef1, None): [
      b'28101-5DH-A400\x00\x00',
      b'28101-5DH-A401\x00\x00',
      b'28101-5NC-A310\x00\x00',
      b'28101-5NC-A770\x00\x00',
      b'28101-5NC-A740\x00\x00',
      b'28103-5NC-B210\x00\x00',
    ],
  },
  CAR.ACURA_TLX_1G: {
    (Ecu.gateway, 0x18DAEFF1, None): [
      b'38897-TZ4-A010\x00\x00',
    ],
    (Ecu.fwdRadar, 0x18DAB0F1, None): [
      b'36161-TZ4-A120\x00\x00',
      b'36161-TZ4-A210\x00\x00',
      b'36161-TZ7-A520\x00\x00',
      b'36161-TZ7-A710\x00\x00',
    ],
    (Ecu.vsa, 0x18DA28F1, None): [
      b'57114-TZ4-A510\x00\x00',
      b'57114-TZ4-A530\x00\x00',
      b'57114-TZ7-A730\x00\x00',
    ],
    (Ecu.transmission, 0x18DA1EF1, None): [
      b'28101-5L9-A410\x00\x00',
      b'28101-5L9-A690\x00\x00',
    ],
    (Ecu.shiftByWire, 0x18DA0BF1, None): [
      b'54008-TZ3-A820\x00\x00',
      b'54008-TZ3-A830\x00\x00',
    ],
    (Ecu.srs, 0x18DA53F1, None): [
      b'77959-TZ3-A510\x00\x00',
      b'77959-TZ4-A510\x00\x00',
      b'77959-TZ7-A020\x00\x00',
    ],
  },
  CAR.HONDA_CITY_7G: {
    (Ecu.eps, 0x18da30f1, None): [
      b'39990-T14-B510\x00\x00',
    ],
    (Ecu.gateway, 0x18daeff1, None): [
      b'38897-T14-M210\x00\x00',
    ],
    (Ecu.srs, 0x18da53f1, None): [
      b'77959-T14-B810\x00\x00',
    ],
    (Ecu.fwdRadar, 0x18dab0f1, None): [
      b'8S102-T14-P020\x00\x00',
    ],
    (Ecu.vsa, 0x18da28f1, None): [
      b'57114-T14-M510\x00\x00',
    ],
    (Ecu.transmission, 0x18da1ef1, None): [
      b'28101-63B-M510\x00\x00',
    ],
  },
}


# Angle PTM images (EPS build 0x15, protocol v3, sunnypilot/car/honda/meps_protocol.py): '+' in both separator slots. They run
# angle mode, or with Angle Mode off the stock torque mode with the stock tune. rwd-xray lab/RELEASE_0x15_20261129 records each
# image's bin/rwd sha256.
ANGLE_EPS_FW = {
  CAR.HONDA_CLARITY: (b'39990+TRW+A020\x00\x00',),
  # the SH-2A family
  CAR.HONDA_CIVIC: (b'39990+TBA+A030\x00\x00', b'39990+TEG+A010\x00\x00'),
  CAR.HONDA_CIVIC_BOSCH: (b'39990+TGG+A120\x00\x00', b'39990+TBA+C020\x00\x00', b'39990+TBA+C120\x00\x00'),
  CAR.HONDA_CRV_5G: (b'39990+TLA+A040\x00\x00', b'39990+TLA+A220\x00\x00'),
  CAR.HONDA_INSIGHT: (b'39990+TXM+A040\x00\x00',),
  CAR.ACURA_RDX_3G: (b'39990+TJB+A220\x00\x00',),
  # ACURA_RDX_3G_MMR identifies from its camera/radar, not its EPS (a new required EPS record would break stock cars); its
  # 39990+TJB+A220 image is recognized by flag (meps_angle_mode.is_angle_ptm_id) and has an angle row (meps_angle_profiles.py)
  # the THR / T5R family
  CAR.HONDA_ODYSSEY: (b'39990+THR+A020\x00\x00',),
  CAR.HONDA_FIT: (b'39990+T5R+C030\x00\x00',),
  # the V850 family (+TG7+A060 is the same build on the stock A060 app)
  CAR.HONDA_RIDGELINE: (b'39990+T6Z+A110\x00\x00',),
  CAR.HONDA_PILOT: (b'39990+TG7+A070\x00\x00', b'39990+TG7+A060\x00\x00'),
}


def angle_eps_images(car) -> tuple[bytes, ...]:
  """The angle PTM images a car runs. The RDX MMR runs the RDX's (it identifies from its camera/radar, so it has no FW record)."""
  return ANGLE_EPS_FW.get(CAR.ACURA_RDX_3G if car == CAR.ACURA_RDX_3G_MMR else car, ())


for _car, _fws in ANGLE_EPS_FW.items():
  _eps = FW_VERSIONS_EXT.setdefault(_car, {}).setdefault((Ecu.eps, 0x18da30f1, None), [])
  _eps.extend(fw for fw in _fws if fw not in _eps)
