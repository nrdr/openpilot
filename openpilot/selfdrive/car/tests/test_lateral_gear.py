from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from opendbc.car import structs
from opendbc.car.honda.hondacan import create_lkas_hud
from opendbc.can.packer import CANPacker
from openpilot.cereal import custom
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.lateral_gear import steering_gear_allowed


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
