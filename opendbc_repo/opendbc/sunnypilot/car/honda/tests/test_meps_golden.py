"""Golden 0xE4 frames of protocol v3 (build 0x15) for one Nidec and one Bosch car, from the real CarInterface fed the EPS's
0x6A4 / 0x6A2 frames: any change to the wire encoding (byte 2 marker, byte 3, the target trajectory) shows up here.
Regenerate after a deliberate change with `MEPS_GOLDEN_UPDATE=1 python -m pytest <this file>` and review the diff."""
import json
import os
from pathlib import Path

import pytest

from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.tests.meps_helpers import Feed, e4, make

GOLDEN = Path(__file__).parent / "meps_golden_frames.json"
CASES = {"clarity": CAR.HONDA_CLARITY, "odyssey": CAR.HONDA_ODYSSEY, "crv": CAR.HONDA_CRV_5G}


def run(car):
  ci = make(car)
  f = Feed(ci)
  f.run(10, lin_deg=0.0)
  out = [e4(ci, f, False, 4.0, 0.0, v=20.0)[1].hex() for _ in range(3)]            # STANDBY
  wheel = 0.0
  for i in range(60):                                                                # engage on a 4 deg plan, the wheel follows
    f.run(1, lin_deg=wheel)
    _, fr = e4(ci, f, True, 4.0, wheel, v=20.0, pressed=i >= 40)
    wheel = int.from_bytes(fr[0:2], "big", signed=True) / -10.
    out.append(fr.hex())
  return out


def test_golden_frames():
  now = {name: run(car) for name, car in CASES.items()}
  if os.environ.get("MEPS_GOLDEN_UPDATE"):
    GOLDEN.write_text(json.dumps(now, indent=0) + "\n")
  assert json.loads(GOLDEN.read_text()) == now


@pytest.mark.parametrize("name", sorted(CASES))
def test_golden_shape(name):
  frames = [bytes.fromhex(h) for h in json.loads(GOLDEN.read_text())[name]]
  assert all(len(f) == 5 and f[3] == 0 and not f[2] & 0x80 and f[2] in (0x0D, 0x4C) for f in frames)
  assert [f[2] for f in frames[:3]] == [0x0D] * 3 and all(f[0:2] == bytes(2) for f in frames[:3])
  assert all(f[2] == 0x4C for f in frames[3:])
  assert abs(int.from_bytes(frames[-1][0:2], "big", signed=True) + 40) <= 1          # reached the 4 deg plan (raw = -10 x deg)
