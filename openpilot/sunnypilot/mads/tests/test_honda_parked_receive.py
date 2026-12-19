"""Honda angle startup receive boundary, with the real MADS transition and a timed FIFO."""
from unittest.mock import patch

import pytest

from opendbc.car import structs
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.tests.meps_helpers import make
from openpilot.cereal import messaging
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD
from openpilot.sunnypilot.mads.tests.test_honda_main_cruise import Startup, OFF, WAIT, ON


def parked_sample(main=True, key=None):
  msg = messaging.new_message('carState')
  msg.carState = structs.CarState(canValid=True, gearShifter='park', standstill=True, cruiseState=dict(available=main),
                                  buttonEvents=[] if key is None else [dict(type=key, pressed=True)])
  return msg.as_reader()


def read_at(s, packet, arrival_ms):
  # Each blocking read returns the oldest packet immediately when available,
  # or None after the existing socket's 20 ms timeout.
  times = []

  def recv(sock):
    assert sock is s.sd.car_state_sock
    end = min((times[-1] if times else 0.) + 20., arrival_ms)
    times.append(end)
    return packet if end == arrival_ms else None

  s.sd.mads, s.sd.car_state_sock = s.mads, object()
  with patch.object(messaging, 'recv_one', side_effect=recv):
    cs = SelfdriveD.read_car_state(s.sd)
  return cs, times


@pytest.mark.parametrize('main,key,expected', [(True, None, WAIT), (False, None, OFF),
                                               (True, 'lkas', OFF), (True, 'cancel', OFF)])
@pytest.mark.parametrize('arrival', [8., 34.4])
@pytest.mark.parametrize('platform', [CAR.HONDA_PILOT, CAR.HONDA_CLARITY, CAR.HONDA_CIVIC_BOSCH])
def test_parked_gap_and_first_real_input(main, key, expected, arrival, platform):
  s = Startup(cp=make(platform).CP)
  assert s.step(gear='park') == WAIT
  cs, times = read_at(s, parked_sample(main, key), arrival)
  assert times == ([arrival] if arrival < 20. else [20., arrival])
  assert cs is not s.sd.CS_prev
  s.sd.events.clear()
  s.sd.events_sp.clear()
  s.mads.update(cs)
  s.sd.CS_prev = cs
  assert (s.mads.enabled, s.mads.active) == expected
  assert s.step(gear='park', main=main) == expected
  assert s.step(main=main) == (ON if expected == WAIT else OFF)


def test_second_timeout_keeps_existing_fail_closed_behavior():
  s = Startup()
  assert s.step(gear='park') == WAIT
  cs, times = read_at(s, parked_sample(), 80.)
  assert cs is s.sd.CS_prev and times == [20., 40.]
  assert s.step(stale=True) == OFF
  assert s.step() == OFF


@pytest.mark.parametrize('condition', ['active', 'not_park', 'moving', 'acc_on', 'toggle_off', 'other_brand', 'torque', 'not_armed'])
def test_no_extended_receive_outside_parked_honda_angle_startup(condition):
  s = Startup(toggle=condition != 'toggle_off', brand='toyota' if condition == 'other_brand' else 'honda',
              control='torque' if condition == 'torque' else 'angle')
  s.step(gear='drive' if condition in ('active', 'not_park') else 'park', eps=condition != 'not_park',
         grant=condition != 'not_armed', standstill=condition != 'moving')
  s.sd.enabled = condition == 'acc_on'
  cs, times = read_at(s, parked_sample(), 34.4)
  assert cs is s.sd.CS_prev and times == [20.]
