"""First-engagement regression: real MADS, event catalogs and Cap'n Proto messages; no CAN or hardware."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from openpilot.cereal import log
from opendbc.car import structs
from opendbc.car.honda.values import CAR
from opendbc.sunnypilot.car.honda.tests.meps_helpers import FLEET, make
from openpilot.nrdr.hooks import filter_car_events
from openpilot.selfdrive.car.car_events import CarEvents
from openpilot.selfdrive.selfdrived.events import ET, Events
from openpilot.selfdrive.selfdrived.state import StateMachine
from openpilot.sunnypilot.selfdrive.selfdrived.events import EventsSP
from openpilot.sunnypilot.mads.helpers import MadsSteeringModeOnBrake as Brake
from openpilot.sunnypilot.mads.mads import EventName, EventNameSP, ModularAssistiveDrivingSystem, State


class PandaInput(dict):
  healthy = True

  def all_checks(self, services):
    assert services == ['pandaStates']
    return self.healthy


class Startup:
  def __init__(self, *, cp=None, brand="honda", control="angle", toggle=True, brake=Brake.REMAIN_ACTIVE):
    self.car_events = CarEvents(cp) if cp is not None else None
    if cp is None:
      cp = structs.CarParams(brand=brand, steerControlType=control, alternativeExperience=1024,
                            safetyConfigs=[dict(safetyModel="hondaNidec", safetyParam=4)])
    config = cp.safetyConfigs[0]
    self.panda = log.PandaState.new_message(safetyModel=config.safetyModel, safetyParam=config.safetyParam,
                                            alternativeExperience=cp.alternativeExperience)
    self.inputs = PandaInput(pandaStates=[self.panda])
    params = Mock()
    params.get_bool.side_effect = lambda k: k == 'Mads' or (toggle and k == 'MadsMainCruiseAllowed')
    params.get.return_value = brake
    self.sd = SimpleNamespace(CP=cp, CP_SP=structs.CarParamsSP(), params=params, sm=self.inputs, enabled=False,
                              CS_prev=structs.CarState(), events=Events(), events_sp=EventsSP(), initialized=True,
                              state_machine=StateMachine())
    with patch('openpilot.sunnypilot.mads.mads.Params', return_value=params):
      self.mads = ModularAssistiveDrivingSystem(self.sd)

  def step(self, *, grant=True, eps=True, main=True, acc=False, keys=(), events=(), sp=(), stale=False, standstill=True, gear='drive', **fields):
    self.sd.events.clear()
    self.sd.events_sp.clear()
    self.sd.state_machine.current_alert_types.clear()
    for name in events:
      self.sd.events.add(name)
    for name in sp:
      self.sd.events_sp.add(name)
    self.panda.controlsAllowedLateral = grant
    cs = self.sd.CS_prev if stale else structs.CarState(
      canValid=True, gearShifter=gear, standstill=standstill, cruiseState=dict(available=main, enabled=acc), steerFaultTemporary=not eps,
      buttonEvents=[dict(type=k, pressed=True) for k in keys], **fields)
    if self.car_events is not None:
      self.sd.events.add_from_msg(filter_car_events(self.car_events.update(cs, self.sd.CS_prev, structs.CarControl()).to_msg()))
      self.sd.enabled, self.sd.active = self.sd.state_machine.update(self.sd.events)
    self.mads.update(cs)
    self.sd.CS_prev = cs
    return self.mads.enabled, self.mads.active


OFF, WAIT, ON = (False, False), (True, False), (True, True)


@pytest.mark.parametrize('gear', ['park', 'reverse', 'unknown'])
def test_blocked_gear_is_armed_not_active_before_and_after_first_engagement(gear):
  s = Startup()
  events = [EventName.longitudinalGearUnavailable if gear == 'unknown' else EventName.wrongGear]
  if gear == 'reverse':
    events.append(EventName.reverseGear)
  assert s.step(gear=gear, events=events) == WAIT
  assert s.step(gear='manumatic', events=[EventName.longitudinalGearUnavailable]) == ON
  assert s.step(gear=gear, events=events) == WAIT
  assert s.step(gear='neutral', events=[EventName.longitudinalGearUnavailable]) == ON
  assert s.step(gear=gear, events=events) == WAIT
  assert s.step(gear=gear, events=events, keys=['cancel']) == OFF
  assert s.step(gear='drive') == OFF


def test_recorded_startup_order_without_driver_cancel():
  s = Startup()
  assert s.step(grant=False, eps=False) == OFF
  assert s.step(eps=False, events=[EventName.driverMonitoringFault]) == WAIT
  assert s.mads.state_machine.state == State.paused
  assert ET.NO_ENTRY in s.sd.state_machine.current_alert_types
  assert s.step(eps=False, events=[EventName.locationdTemporaryError]) == WAIT
  assert s.step(eps=False, events=[EventName.steerTempUnavailableSilent]) == WAIT
  assert ET.WARNING in s.sd.state_machine.current_alert_types
  assert s.step() == ON
  assert s.sd.events_sp.names.count(EventNameSP.lkasEnable) == 1
  assert s.mads.main_cruise_startup is None
  assert s.step() == ON
  assert not s.sd.events_sp.has(EventNameSP.lkasEnable)
  assert s.step(keys=['lkas']) == OFF
  assert s.step() == OFF


@pytest.mark.parametrize('gear,standby', [('park', EventNameSP.silentWrongGear), ('reverse', EventNameSP.silentReverseGear)])
def test_engaged_to_standby_is_quiet_and_real_fault_wins(gear, standby):
  s = Startup()
  assert s.step() == ON
  events = [EventName.wrongGear] + ([EventName.reverseGear] if gear == 'reverse' else [])
  for _ in range(3):
    assert s.step(gear=gear, events=events) == WAIT
    assert s.sd.events_sp.has(standby)
    assert not s.sd.events_sp.has(EventNameSP.lkasDisable)
    assert not s.sd.events_sp.has(EventNameSP.lkasEnable)
    assert s.sd.events_sp.contains(ET.PERMANENT) and s.sd.events_sp.contains(ET.NO_ENTRY)
    assert not s.sd.events_sp.create_alerts([ET.PERMANENT, ET.NO_ENTRY])
  assert s.step(gear=gear, events=[*events, EventName.accFaulted]) == OFF
  assert ET.IMMEDIATE_DISABLE in s.sd.state_machine.current_alert_types
  fault_alerts = s.sd.events.create_alerts([ET.IMMEDIATE_DISABLE])
  assert any(a.alert_type == 'accFaulted/immediateDisable' and a.alert_size != log.SelfdriveState.AlertSize.none for a in fault_alerts)
  assert s.step() == OFF


def test_panda_ready_last():
  s = Startup()
  assert s.step(grant=False) == OFF
  assert s.step(grant=False) == OFF
  assert s.step() == ON


def test_main_already_on_after_process_restart_while_moving_is_not_a_driver_request():
  s = Startup()
  assert s.step(standstill=False) == OFF
  assert s.step(standstill=True) == OFF
  assert s.step(keys=['lkas']) == ON


def test_longitudinal_permission_alone_is_not_a_lateral_grant():
  s = Startup()
  s.panda.controlsAllowedLongitudinal = True
  assert s.step(grant=False) == OFF


def test_cancel_and_main_rise_same_frame():
  s = Startup()
  assert s.step(main=False) == OFF
  assert s.step(keys=['cancel']) == OFF
  assert s.step() == OFF


def test_missing_car_sample_while_waiting_for_first_grant_drops_intent():
  s = Startup()
  assert s.step(grant=False) == OFF
  assert s.step(grant=False, stale=True) == OFF
  assert s.step() == OFF


def test_steering_readiness_cannot_mask_a_driver_monitoring_block():
  s = Startup()
  assert s.step(events=[EventName.driverMonitoringFault]) == WAIT
  assert s.step(events=[EventName.driverMonitoringFault]) == WAIT
  assert s.step() == ON


@pytest.mark.parametrize('key', ['lkas', 'cancel'])
@pytest.mark.parametrize('stage', ['before_init', 'before_grant', 'eps_wait', 'same_frame'])
def test_cancel_wins_and_cannot_rearm_from_constant_main(key, stage):
  s = Startup()
  s.sd.initialized = stage != 'before_init'
  assert s.step(grant=False, eps=False) == OFF
  if stage in ('eps_wait', 'same_frame'):
    assert s.step(eps=False) == WAIT
  assert s.step(grant=stage != 'before_grant', eps=stage == 'same_frame', keys=[key]) == OFF
  s.sd.initialized = True
  for _ in range(3):
    assert s.step() == OFF
  assert s.step(keys=['lkas']) == ON


def test_main_off_cancels_and_new_rise_can_request():
  s = Startup()
  assert s.step(eps=False) == WAIT
  assert s.step(main=False) == OFF
  assert s.step(main=False) == OFF
  assert s.step() == ON


@pytest.mark.parametrize('loss', ['withdrawn', 'stale_panda', 'invalid_rx', 'heartbeat', 'stale_car', 'wrong_config',
                                  'wrong_model', 'wrong_experience', 'fault', 'extra_panda', 'missing'])
def test_permission_loss_cannot_be_retried_by_software(loss):
  s = Startup()
  assert s.step(eps=False) == WAIT
  if loss == 'stale_panda':
    s.inputs.healthy = False
  elif loss == 'extra_panda':
    s.inputs['pandaStates'].append(s.panda)
  elif loss == 'missing':
    s.inputs['pandaStates'].clear()
  else:
    fields = {'invalid_rx': ('safetyRxChecksInvalid', True), 'heartbeat': ('heartbeatLost', True),
              'wrong_config': ('safetyParam', 0), 'wrong_model': ('safetyModel', 'elm327'),
              'wrong_experience': ('alternativeExperience', 0), 'fault': ('faults', ['relayMalfunction'])}
    if loss in fields:
      key, value = fields[loss]
      setattr(s.panda, key, value)
  assert s.step(grant=loss != 'withdrawn', stale=loss == 'stale_car') == OFF
  s.inputs.healthy = True
  s.inputs['pandaStates'] = [s.panda]
  s.panda.safetyRxChecksInvalid = s.panda.heartbeatLost = False
  s.panda.safetyParam, s.panda.safetyModel, s.panda.alternativeExperience, s.panda.faults = 4, 'hondaNidec', 1024, []
  assert s.step() == OFF


@pytest.mark.parametrize('event', [EventName.tooDistracted, EventName.controlsMismatch, EventName.canBusMissing,
                                   EventName.sensorDataInvalid, EventName.reverseGear, EventName.relayMalfunction])
def test_other_interlocks_do_not_auto_rearm(event):
  s = Startup()
  assert s.step(eps=False) == WAIT
  assert s.step(events=[event]) == OFF
  assert s.step() == OFF


def test_permanent_eps_fault_blocks_even_with_other_enable_event():
  s = Startup()
  assert s.step(steerFaultPermanent=True, sp=[EventNameSP.lkasEnable]) == OFF
  assert s.step() == OFF


@pytest.mark.parametrize('brake,held,released', [(Brake.PAUSE, WAIT, ON), (Brake.DISENGAGE, OFF, OFF)])
def test_startup_respects_brake_setting(brake, held, released):
  s = Startup(brake=brake)
  assert s.step(eps=False) == WAIT
  assert s.step(brakePressed=True, events=[EventName.pedalPressed]) == held
  assert s.step(brakePressed=True) == held
  assert s.step() == released


def test_turning_setting_off_cancels_pending_and_leaves_manual_lkas():
  s = Startup()
  assert s.step(eps=False) == WAIT
  s.mads.main_enabled_toggle = False
  assert s.step() == OFF
  assert s.step() == OFF
  assert s.step(keys=['lkas']) == ON


@pytest.mark.parametrize('kwargs', [dict(control='torque'), dict(brand='toyota'), dict(toggle=False)])
def test_other_configurations_keep_existing_policy(kwargs):
  s = Startup(**kwargs)
  assert s.mads.main_cruise_startup is None


@pytest.mark.parametrize('platform', FLEET)
def test_honda_angle_startup_with_car_events(platform):
  s = Startup(cp=make(platform).CP)
  assert s.mads.main_cruise_startup is not None
  assert s.step(gear='park', grant=False, eps=False) == OFF
  assert s.step(gear='park') == WAIT
  assert s.step(gear='reverse') == WAIT
  assert s.step(eps=False) == WAIT
  assert s.step() == ON
  assert not s.sd.enabled
  assert s.step(main=False) == OFF


@pytest.mark.parametrize('platform', [CAR.HONDA_CLARITY, CAR.HONDA_CIVIC_BOSCH])
@pytest.mark.parametrize('reason', ['acc_drop', 'acc_fault', 'moving', 'creeping', 'wrong_panda'])
def test_honda_angle_startup_interruptions(platform, reason):
  s = Startup(cp=make(platform).CP)
  assert s.step(gear='park') == WAIT
  if reason == 'acc_drop':
    assert s.step(acc=True, eps=False) == WAIT
    assert s.sd.enabled
    assert s.step() == OFF
    assert s.sd.events.has(EventName.speedTooLow)
    assert ET.IMMEDIATE_DISABLE in s.sd.state_machine.current_alert_types
    assert not s.sd.enabled
  elif reason == 'acc_fault':
    assert s.step(accFaulted=True) == OFF
    assert s.sd.events.has(EventName.accFaulted)
  elif reason == 'moving':
    assert s.step(standstill=False, vEgo=12.) == OFF
    assert s.sd.events.has(EventName.cruiseDisabled)
  elif reason == 'creeping':
    assert s.step(standstill=False, vEgo=.088) == OFF
    assert s.sd.events.has(EventName.speedTooLow)
  elif reason == 'wrong_panda':
    expected = s.sd.CP.safetyConfigs[0].safetyModel
    s.panda.safetyModel = 'hondaBosch' if expected == 'hondaNidec' else 'hondaNidec'
    assert s.step() == OFF
    s.panda.safetyModel = expected
  assert s.step() == OFF


@pytest.mark.parametrize('key', ['cancel', 'lkas', 'main_off'])
def test_parked_cancel_with_idle_acc_is_not_an_acc_dropout(key):
  s = Startup(cp=make(CAR.HONDA_CIVIC_BOSCH).CP)
  assert s.step(gear='park') == WAIT
  main = key != 'main_off'
  assert s.step(gear='park', main=main, keys=[key] if main else []) == OFF
  assert ET.IMMEDIATE_DISABLE not in s.sd.state_machine.current_alert_types
  assert s.step(main=main) == OFF


def test_matching_non_honda_safety_does_not_grant_steering():
  s = Startup()
  s.sd.CP.safetyConfigs[0].safetyModel = s.panda.safetyModel = 'elm327'
  assert s.step() == OFF
