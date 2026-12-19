from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from opendbc.car import structs
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.tests.meps_helpers import DRIVE, FLEET, STANDBY, make, ready
from opendbc.car.honda.hondacan import create_lkas_hud
from opendbc.can.packer import CANPacker
from openpilot.cereal import custom, log
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.car_events import CarEvents, EventName
from openpilot.selfdrive.car.lateral_gear import steering_gear_allowed
from openpilot.selfdrive.selfdrived.events import ET, Events
from openpilot.selfdrive.selfdrived.state import StateMachine


@pytest.mark.parametrize('gear', structs.CarState.GearShifter.schema.enumerants)
def test_selector_at_car_interface_with_stale_active_command(gear):
  cs = structs.CarState(gearShifter=gear, steeringAngleDeg=24.)
  cc = structs.CarControl(enabled=True, latActive=True, actuators=dict(torque=.75, curvature=.01, steeringAngleDeg=-65.))
  sp = custom.CarControlSP.new_message()
  sm = Mock()
  sm.valid = {'modelV2': False}
  car = SimpleNamespace(initialized_prev=True, CI=Mock(), pm=Mock(), sm=sm, can_log_mono_time=1)
  car.CI.apply.return_value = structs.CarControl.Actuators(), []
  Car.controls_update(car, cs, cc.as_reader(), sp.as_reader())
  sent = car.CI.apply.call_args.args[0]
  allowed = gear not in ('park', 'reverse', 'unknown')
  assert steering_gear_allowed(cs.gearShifter) == allowed
  assert sent.latActive == allowed
  assert not sent.longActive
  if not allowed:
    assert sent.actuators.torque == sent.actuators.curvature == 0.
    assert sent.actuators.steeringAngleDeg == cs.steeringAngleDeg
  assert cc.latActive  # do not mutate the received message

  # Nidec's cluster is actually sent the armed/dashed bit, not merely a UI label.
  packer = CANPacker('acura_ilx_2016_can_generated')
  cp = structs.CarParams()
  msg, = create_lkas_hud(packer, 0, cp, cc.hudControl, sent.latActive, True, False, False, {}, True, False, None)
  assert bool(msg[1][1] & 0x04) == allowed
  assert msg[1][1] & 0x40


@pytest.mark.parametrize('platform,version', [(platform, None) for platform in FLEET] + [(CAR.HONDA_PILOT, b'39990+TG7+A060\x00\x00')])
@pytest.mark.parametrize('gear,speed', [('park', 0.), ('reverse', 0.), ('reverse', 0.088)])
def test_active_honda_keeps_sending_standby_in_gear(platform, version, gear, speed):
  ci = make(platform, version=version)
  ready(ci)
  cc = structs.CarControl(enabled=True, latActive=True, actuators=dict(steeringAngleDeg=10.)).as_reader()
  sp = custom.CarControlSP.new_message().as_reader()
  car = SimpleNamespace(initialized_prev=True, CI=ci, pm=Mock(), sm=Mock(), can_log_mono_time=1)
  car.sm.valid = {'modelV2': False}
  for selected, expected in [('drive', DRIVE), (gear, STANDBY), (gear, STANDBY), ('unknown', STANDBY)]:
    # The selector can change before the next control packet, including while creeping.
    cs = structs.CarState(gearShifter=selected, vEgo=speed, standstill=speed == 0.).as_reader()
    ci.CS.out = cs
    Car.controls_update(car, cs, cc, sp)
    assert car.CC_prev.latActive == (expected == DRIVE)
    assert car.pm.send.call_args.args[0] == 'sendcan'
    with log.Event.from_bytes(car.pm.send.call_args.args[1]) as batch:
      frame, = [bytes(msg.dat) for msg in batch.sendcan if msg.address == 0xe4]
    assert frame[2] == expected
    if expected == STANDBY:
      assert frame[:2] == bytes(2)
  assert cc.latActive


@pytest.mark.parametrize('gear', structs.CarState.GearShifter.schema.enumerants)
def test_gear_events_without_standby_banner(gear):
  cp = structs.CarParams(brand='honda', carFingerprint=CAR.HONDA_PILOT)
  cs = structs.CarState(gearShifter=gear)
  events = CarEvents(cp).create_common_events(cs, cs)
  assert events.has(EventName.wrongGear) == (gear in ('park', 'reverse'))
  assert events.has(EventName.reverseGear) == (gear == 'reverse')
  if gear in ('neutral', 'unknown'):
    assert events.has(EventName.longitudinalGearUnavailable)
  if gear in ('park', 'reverse'):
    cruise = StateMachine()
    cruise.state = log.SelfdriveState.OpenpilotState.enabled
    assert cruise.update(events) == (False, False)
    alerts = [a for a in events.create_alerts([ET.PERMANENT, ET.USER_DISABLE, ET.NO_ENTRY], [cp, cs, None, False, 0, None])
              if a.alert_type.split('/')[0] in ('wrongGear', 'reverseGear')]
    assert not alerts
    assert events.contains(ET.NO_ENTRY) and events.contains(ET.USER_DISABLE)


def test_reverse_event_with_unknown_selector_keeps_gear_warning():
  events = Events()
  events.add(EventName.reverseGear)
  alerts = events.create_alerts([ET.PERMANENT], [None, structs.CarState(gearShifter='unknown'), None, False, 0, None])
  assert [a.alert_text_1 for a in alerts] == ["Gear unavailable - assistance on standby"]
