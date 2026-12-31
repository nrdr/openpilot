from openpilot.cereal import log, custom
from openpilot.common.params import Params
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.nrdr.features.lateral.turn_desire_refresh import SINGLE_PULSE_MODELS

from openpilot.selfdrive.controls.lib.desire_helper import DesireHelper, LaneChangeState, LaneChangeDirection
from openpilot.sunnypilot.selfdrive.controls.lib.lane_turn_desire import LaneTurnController, LANE_CHANGE_SPEED_MIN
from openpilot.sunnypilot.selfdrive.controls.lib.auto_lane_change import AutoLaneChangeMode


TurnDirection = custom.ModelDataV2SP.TurnDirection


class TestLaneTurnDesire(OpenpilotTestCase):
  @parameterized.expand([
    (True, False, 5, False, False, TurnDirection.turnLeft),
    (False, True, 6, False, False, TurnDirection.turnRight),
    (True, False, 9, False, False, TurnDirection.none),
    (True, False, 7, True, False, TurnDirection.none),
    (False, True, 6, False, True, TurnDirection.none),
    (False, False, 5, False, False, TurnDirection.none),
    (True, True, 5, False, False, TurnDirection.none),
  ])
  def test_lane_turn_desire_conditions(self, left_blinker, right_blinker, v_ego, blindspot_left, blindspot_right, expected):
    dh = DesireHelper()
    controller = LaneTurnController(dh)
    controller.enabled = True
    controller.lane_turn_value = LANE_CHANGE_SPEED_MIN
    controller.turn_direction = TurnDirection.none
    controller.update_lane_turn(blindspot_left, blindspot_right, left_blinker, right_blinker, v_ego)
    assert controller.get_turn_direction() == expected

  def test_lane_turn_desire_disabled(self):
    dh = DesireHelper()
    controller = LaneTurnController(dh)
    controller.enabled = False
    controller.lane_turn_value = LANE_CHANGE_SPEED_MIN
    controller.turn_direction = TurnDirection.none
    controller.update_lane_turn(False, False, True, False, 7)
    assert controller.get_turn_direction() == TurnDirection.none

  @parameterized.expand([(name, enabled) for name in ("TSFDOM", "SCARAB", "Aragonos v2") for enabled in (False, True)])
  def test_model_queue_repulse_requires_live_refresh(self, name, enabled):
    dh = DesireHelper()
    dh.turn_repulse = 12
    controller = dh.lane_turn_controller
    controller.enabled = True
    controller.single_pulse = name in SINGLE_PULSE_MODELS
    controller.refresh_enabled = enabled
    controller.lane_turn_value = LANE_CHANGE_SPEED_MIN
    for frame in range(dh.turn_repulse + 1):
      controller.update_lane_turn(False, False, True, False, 5)
      assert controller.held
      blank = enabled and frame == dh.turn_repulse - 1
      assert controller.get_turn_direction() == (TurnDirection.none if blank else TurnDirection.turnLeft)

  @parameterized.expand([("CHRONOS",), ("C1.1",), ("ALKV1.2",)])
  def test_single_pulse_across_stop_and_param_reload(self, name):
    dh = DesireHelper()
    controller = dh.lane_turn_controller
    controller.single_pulse = name in SINGLE_PULSE_MODELS
    controller.params.put("LaneTurnDesire", True)
    controller.params.put("LaneTurnValue", 20.0)
    controller.params.put("NrdrTurnDesireRefresh", True)
    car = DummyCarState(leftBlinker=True)
    for speed in [5.] * 150 + [0.] * 90 + [5.] * 200:
      car.vEgo = speed
      dh.update(car, True, 1.0)
      assert dh.lane_turn_held and dh.lane_turn_direction == TurnDirection.turnLeft
      assert dh.desire == log.Desire.turnLeft
    assert controller.refresh_enabled and controller.refresh.refreshes == 0
    car.leftBlinker = False
    dh.update(car, True, 1.0)
    assert not dh.lane_turn_held and dh.desire == log.Desire.none
    car.rightBlinker = True
    dh.update(car, True, 1.0)
    assert dh.desire == log.Desire.turnRight
    car.rightBlindspot = True
    dh.update(car, True, 1.0)
    assert not dh.lane_turn_held and dh.desire == log.Desire.none

  def test_lane_turn_overrides_lane_change(self):
    dh = DesireHelper()
    controller = LaneTurnController(dh)
    controller.enabled = True
    controller.lane_turn_value = LANE_CHANGE_SPEED_MIN
    controller.turn_direction = TurnDirection.none
    # left turn desire
    controller.update_lane_turn(False, False, True, False, 5)
    assert controller.get_turn_direction() == TurnDirection.turnLeft
    # right turn desire
    controller.update_lane_turn(False, False, False, True, 6)
    assert controller.get_turn_direction() == TurnDirection.turnRight
    # no turn
    controller.update_lane_turn(False, False, False, False, 7)
    assert controller.get_turn_direction() == TurnDirection.none

  @parameterized.expand([
    (8.93, TurnDirection.turnLeft),  # just below threshold
    (8.96, TurnDirection.none),  # above threshold
    (8.95, TurnDirection.none),  # just above threshold
  ])
  def test_lane_turn_desire_speed_boundary(self, v_ego, expected):
    dh = DesireHelper()
    controller = LaneTurnController(dh)
    controller.enabled = True
    controller.lane_turn_value = LANE_CHANGE_SPEED_MIN
    controller.turn_direction = TurnDirection.none
    controller.update_lane_turn(False, True, True, False, v_ego)
    assert controller.get_turn_direction() == expected


class DummyCarState:
  def __init__(self, vEgo=0, leftBlinker=False, rightBlinker=False, leftBlindspot=False, rightBlindspot=False,
               steeringPressed=False, steeringTorque=0, brakePressed=False):
    self.vEgo = vEgo
    self.leftBlinker = leftBlinker
    self.rightBlinker = rightBlinker
    self.leftBlindspot = leftBlindspot
    self.rightBlindspot = rightBlindspot
    self.steeringPressed = steeringPressed
    self.steeringAngleDeg = 0.0
    self.steeringTorque = steeringTorque
    self.brakePressed = brakePressed


def set_lane_turn_params():
  params = Params()
  params.put("LaneTurnDesire", True)
  params.put("LaneTurnValue", 20.0)


class TestDesireHelperIntegration(OpenpilotTestCase):
  @parameterized.expand([
    # Lane turn desire overrides lane change desire
    (DummyCarState(vEgo=5, leftBlinker=True, rightBlinker=False, leftBlindspot=False, rightBlindspot=False), True, 1.0,
     log.Desire.turnLeft),
    (DummyCarState(vEgo=7, leftBlinker=False, rightBlinker=True, leftBlindspot=False, rightBlindspot=False), True, 1.0,
     log.Desire.turnRight),
    # Lane change desire only (no turn desires)
    (DummyCarState(vEgo=9, leftBlinker=True, rightBlinker=False, leftBlindspot=False, rightBlindspot=False,
                   steeringPressed=True, steeringTorque=1), True, 1.0, log.Desire.laneChangeLeft),
    (DummyCarState(vEgo=9, leftBlinker=False, rightBlinker=True, leftBlindspot=False, rightBlindspot=False,
                   steeringPressed=True, steeringTorque=-1), True, 1.0, log.Desire.laneChangeRight),
    (DummyCarState(vEgo=9, leftBlinker=True, rightBlinker=False, leftBlindspot=False, rightBlindspot=False,
                   steeringPressed=False, steeringTorque=1300), True, 1.0, log.Desire.laneChangeLeft),
    # No desire (inactive)
    (DummyCarState(vEgo=9, leftBlinker=False, rightBlinker=False), False, 1.0, log.Desire.none),
    (DummyCarState(vEgo=4, leftBlinker=False, rightBlinker=False), True, 1.0, log.Desire.none),  # No blinkers? no desire!
  ], names=["carstate", "lateral_active", "lane_change_prob", "expected_desire"])
  def test_desire_helper_integration(self, carstate, lateral_active, lane_change_prob, expected_desire, set_lane_turn_params):
    dh = DesireHelper()
    dh.alc.lane_change_set_timer = AutoLaneChangeMode.NUDGE
    for _ in range(10):
      dh.update(carstate, lateral_active, lane_change_prob,
                left_edge_detected=False, right_edge_detected=False)
    assert dh.desire == expected_desire

  def test_nudge_respects_road_edge_block(self, set_lane_turn_params):
    """The selected road-edge block must not be bypassed by a steering nudge."""
    dh = DesireHelper()
    dh.alc.lane_change_set_timer = AutoLaneChangeMode.NUDGE
    carstate = DummyCarState(vEgo=15, leftBlinker=True, steeringPressed=True, steeringTorque=1)
    for _ in range(10):
      dh.update(carstate, True, 1.0, left_edge_detected=True, right_edge_detected=False)
    assert dh.lane_change_state == LaneChangeState.preLaneChange
    assert dh.desire == log.Desire.none
    dh.update(carstate, True, 1.0)
    assert dh.lane_change_state == LaneChangeState.laneChangeStarting
    assert dh.lane_change_direction == LaneChangeDirection.left
    assert dh.desire == log.Desire.laneChangeLeft

  @parameterized.expand([(True, 1), (False, 1300)], names=["steering_pressed", "torque"])
  def test_pre_engagement_nudge_requires_release(self, steering_pressed, torque, set_lane_turn_params):
    dh = DesireHelper()
    dh.alc.lane_change_set_timer = AutoLaneChangeMode.NUDGE
    dh.alc.param_read_counter = 1
    cs = DummyCarState(vEgo=15, leftBlinker=True, steeringPressed=steering_pressed, steeringTorque=torque)
    dh.update(cs, False, 1.0)
    dh.update(cs, True, 1.0)
    dh.update(cs, True, 1.0)
    assert dh.lane_change_state == LaneChangeState.preLaneChange
    dh.update(DummyCarState(vEgo=15, leftBlinker=True), True, 1.0)
    dh.update(cs, True, 1.0)
    assert dh.desire == log.Desire.laneChangeLeft

  def test_nudge_does_not_override_bsm(self, set_lane_turn_params):
    """Manual steering nudge must NOT override BSM blindspot detection."""
    dh = DesireHelper()
    dh.alc.lane_change_set_timer = AutoLaneChangeMode.NUDGE
    carstate = DummyCarState(vEgo=15, leftBlinker=True, leftBlindspot=True, steeringPressed=True, steeringTorque=1)
    for _ in range(10):
      dh.update(carstate, True, 1.0, left_edge_detected=False, right_edge_detected=False)
    assert dh.lane_change_state == LaneChangeState.preLaneChange
    assert dh.desire == log.Desire.none

  def test_edge_blocks_auto_lane_change(self, set_lane_turn_params):
    """Road edge detection should still block auto (nudgeless) lane changes."""
    dh = DesireHelper()
    dh.alc.lane_change_set_timer = AutoLaneChangeMode.NUDGELESS
    dh.alc.param_read_counter = 1
    carstate = DummyCarState(vEgo=15, leftBlinker=True)
    for _ in range(10):
      dh.update(carstate, True, 1.0, left_edge_detected=True, right_edge_detected=False)
    assert dh.lane_change_state == LaneChangeState.preLaneChange
    assert dh.desire == log.Desire.none

  def test_auto_lane_change_allowed_without_edge(self, set_lane_turn_params):
    """Auto lane change should proceed when no edge and no BSM detected."""
    dh = DesireHelper()
    dh.alc.lane_change_set_timer = AutoLaneChangeMode.NUDGELESS
    dh.alc.param_read_counter = 1
    carstate = DummyCarState(vEgo=15, leftBlinker=True)
    for _ in range(10):
      dh.update(carstate, True, 1.0, left_edge_detected=False, right_edge_detected=False)
    assert dh.lane_change_state == LaneChangeState.laneChangeStarting
    assert dh.desire == log.Desire.laneChangeLeft

  def test_right_edge_does_not_block_left_lane_change(self, set_lane_turn_params):
    """Edge on opposite side should not affect lane change direction."""
    dh = DesireHelper()
    dh.alc.lane_change_set_timer = AutoLaneChangeMode.NUDGELESS
    dh.alc.param_read_counter = 1
    carstate = DummyCarState(vEgo=15, leftBlinker=True)
    for _ in range(10):
      dh.update(carstate, True, 1.0, left_edge_detected=False, right_edge_detected=True)
    assert dh.lane_change_state == LaneChangeState.laneChangeStarting
    assert dh.desire == log.Desire.laneChangeLeft
