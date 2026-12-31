"""Final 0x1fa/0x30c packets from the Experimental Civic controller, synthetic inputs only."""
import math

import pytest

from opendbc.car import structs
from opendbc.car.honda import civic_pcm
from opendbc.car.honda.tests.test_civic_pcm import control, interface
from opendbc.car.honda.tests.test_civic_pcm_speed_control import START, reference


def packets(reason=None, eligible=True, overspeed=0., speed=28.):
  ci, _ = interface(mvl=True, pedal_law=True, learning=True)
  cs = ci.CS.out
  cs.vEgo, cs.canValid = speed, True
  ci.CS.lowspeed_source = speed * 3.6 * .981
  cs.cruiseState.speed = speed
  brakes, propulsion = {}, {}
  for tick in range(90):
    now = START + 10_000_000 * tick
    cc, sp = control(.08), reference(speed, now)
    sp.civicPcmCoastEligible, sp.civicPcmCruiseSpeed = eligible, speed - overspeed
    cc.orientationNED = [0., math.asin(-1.05 / 9.81), 0.]
    if tick >= 40:
      if reason == 'lead':
        sp.leadOne.status = True
      elif reason == 'hud_lead':
        cc.hudControl.leadVisible = True
      elif reason == 'producer_veto':
        sp.civicPcmCoastEligible = False
      elif reason == 'stale':
        sp.civicPcmReferenceMonoTime = now - 500_000_000
      elif reason == 'invalid':
        cs.canValid = False
      elif reason == 'brake':
        cs.brakePressed = True
      elif reason == 'aeb':
        cs.stockAeb = True
      elif reason == 'stop':
        cc.actuators.longControlState = structs.CarControl.Actuators.LongControlState.stopping
      elif reason == 'fade':
        cc.actuators.accel = sum(civic_pcm.GRADE_FADE) / 2
      elif reason == 'release':
        cc.actuators.accel = -.50
    _, outgoing = ci.apply(cc.as_reader(), sp, now)
    for addr, data, _ in outgoing:
      if addr == 0x1fa:
        brakes[tick] = (data[0] << 2) | (data[1] >> 6)
      elif addr == 0x30c:
        propulsion[tick] = (int.from_bytes(data[:2], 'big'), data[2])
  assert len(brakes) == 45 and len(propulsion) == 9
  return brakes, propulsion


def test_grade_only_brake_window_leaves_the_pcm_target_to_the_pedal_law():
  baseline, zeroed = packets(eligible=False)
  assert baseline[30] > 0
  assert all(pair == (0, 0) for tick, pair in zeroed.items() if baseline[tick])
  ceiling = int(198 * .08 / civic_pcm.accel_ceiling(28.))
  for excess in (-.6, 0., .85, .894):
    brakes, prop = packets(overspeed=excess)
    assert not any(brakes.values())
    # Holding the brake back does not release the throttle, and adds no gas beyond the request's.
    assert all(speed > 0 for speed, _ in prop.values())
    assert max(gas for _, gas in prop.values()) == ceiling == prop[80][1]
  middle, _ = packets(overspeed=1.02)
  assert 0 < middle[80] < baseline[80]
  assert packets(overspeed=1.2)[0] == baseline
  assert packets(speed=7.)[0] == packets(eligible=False, speed=7.)[0]


def test_wire_target_lifts_progressively_without_cutting_requested_mid_speed_acceleration():
  ci, _ = interface(mvl=True, pedal_law=True)
  cs = ci.CS.out
  cs.canValid, cs.vEgo, cs.aEgo, cs.cruiseState.speed = True, 15., 1.2, 30.
  ci.CS.lowspeed_source = cs.vEgo * .981 * 3.6
  wire = []
  for tick in range(500):
    req = 1.4 if tick < 200 else (.1 if tick < 490 else -.5)
    now = START + tick * 10_000_000
    cc = control(req)
    cc.orientationNED = [0., 0., 0.]
    _, frames = ci.apply(cc.as_reader(), reference(cs.vEgo, now), now)
    wire.extend((int.from_bytes(data[:2], 'big') * .01, data[2]) for addr, data, _ in frames if addr == 0x30c)
  assert len(wire) == 50
  assert all(abs(v - 64.) < .02 for v, _ in wire[:20])  # uncapped request; no mid-speed chops
  assert wire[19][1] == ci.CC.params.NIDEC_GAS_MAX
  assert 0 < wire[30][1] < wire[19][1]
  # Lift-off starts just over the PCM's acceleration-mode line (its own speed + 2 km/h), then ramps.
  frame = 15. * 3.6 * .981 * 1.041
  assert abs(wire[20][0] - (frame + 2.)) < .03
  assert all(0 <= prev[0] - cur[0] <= .22 for prev, cur in zip(wire[20:48], wire[21:49], strict=True))
  assert abs(wire[48][0] - (frame - 1.)) < .02
  assert wire[-1] == (0., 0)


def test_brake_onset_waits_for_eight_counts_on_a_soft_request_with_a_lead():
  # 7 counts would only zero the PCM target; the same request with a larger demand brakes at once.
  def first(grade, request=-.05):
    ci, _ = interface(mvl=True, pedal_law=True, learning=True)
    cs = ci.CS.out
    cs.vEgo, cs.canValid, cs.cruiseState.speed = 28., True, 28.
    ci.CS.lowspeed_source = 28. * 3.6 * .981
    out = {}
    for tick in range(90):
      now = START + 10_000_000 * tick
      cc, sp = control(request), reference(28., now)
      sp.leadOne.status = True
      cc.orientationNED = [0., math.asin(grade / 9.81), 0.]
      _, outgoing = ci.apply(cc.as_reader(), sp, now)
      for addr, data, _ in outgoing:
        if addr == 0x1fa:
          out[tick] = (data[0] << 2) | (data[1] >> 6)
        elif addr == 0x30c and tick == 80:
          out['target'] = int.from_bytes(data[:2], 'big')
    return out
  # Road load at 28 m/s is 0.118 of 4.8 m/s2: -0.70 m/s2 of grade leaves 7 counts, -1.05 over twenty.
  small, large = first(-.70), first(-1.05)
  assert not any(v for k, v in small.items() if k != 'target') and small['target'] > 0
  counts = [v for k, v in sorted((k, v) for k, v in large.items() if k != 'target') if v]
  assert counts and counts[0] >= civic_pcm.BRAKE_ONSET_COUNTS and large['target'] == 0
  # With a lead a request below SOFT_REQUEST is never held back: 7 counts at -0.40 m/s2 go out as before.
  below = first(-.35, request=-.40)
  assert max(v for k, v in below.items() if k != 'target') == 7 and below['target'] == 0


@pytest.mark.parametrize('reason', ['lead', 'hud_lead', 'producer_veto', 'stale', 'invalid', 'brake', 'aeb', 'stop', 'release'])
def test_grade_allowance_drops_at_first_brake_packet_on_veto(reason):
  before, _ = packets(reason, eligible=False)
  after, prop = packets(reason)
  assert after[38] == 0 < before[38]
  assert after[40] == before[40] > 0
  assert prop[40] == (0, 0)


def test_grade_allowance_fades_out_between_a_soft_request_and_the_planner_floor():
  # Half way down the fade about half of the grade's part is back, and the brake does not step
  # between frames: as a switch this was zero on one side of -0.30 m/s2 and everything on the other.
  # 'release' above is the other end: at the cruise planner's lowest request nothing is held back.
  full, _ = packets('fade', eligible=False)
  faded, prop = packets('fade')
  assert 0 < faded[80] < full[80] and abs(faded[80] - full[80] / 2) <= 2
  assert prop[80] == (0, 0)
  on = [faded[tick] for tick in sorted(faded) if tick >= 40]
  assert all(abs(b - a) <= 16 for a, b in zip(on, on[1:], strict=False))
