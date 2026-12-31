"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

from openpilot.cereal import log, custom
from openpilot.selfdrive.selfdrived.events import ET
from openpilot.selfdrive.selfdrived.state import SOFT_DISABLE_TIME
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car.lateral_gear import Gear
from openpilot.nrdr.hooks import keep_lateral_active

State = custom.ModularAssistiveDrivingSystem.ModularAssistiveDrivingSystemState
EventName = log.OnroadEvent.EventName
EventNameSP = custom.OnroadEventSP.EventName

ACTIVE_STATES = (State.enabled, State.softDisabling, State.overriding)
ENABLED_STATES = (State.paused, *ACTIVE_STATES)

GEAR_STANDBY = [EventNameSP.silentWrongGear, EventNameSP.silentReverseGear]
GEARS_ALLOW_PAUSED_SILENT = [*GEAR_STANDBY, EventNameSP.silentBrakeHold,
                             EventNameSP.silentDoorOpen, EventNameSP.silentSeatbeltNotLatched, EventNameSP.silentParkBrake]
GEARS_ALLOW_PAUSED = [EventName.wrongGear, EventName.reverseGear, EventName.brakeHold,
                      EventName.doorOpen, EventName.seatbeltNotLatched, EventName.parkBrake]


class StateMachine:
  def __init__(self, mads):
    self.selfdrive = mads.selfdrive
    self.ss_state_machine = mads.selfdrive.state_machine
    self._events = mads.selfdrive.events
    self._events_sp = mads.selfdrive.events_sp

    self.state = State.disabled
    self.gear = None

  def lateral_only_event(self, name) -> bool:
    # Cruise consumes the base gear events. Lateral consumes the corresponding
    # standby event; a contradictory reverse indication still disables.
    if name == EventName.longitudinalGearUnavailable:
      return True  # never relaxes the cruise state machine's gear restrictions
    if name == EventName.wrongGear:
      return self._events_sp.contains_in_list(GEAR_STANDBY)
    if name == EventName.reverseGear and self._events_sp.has(EventNameSP.silentReverseGear):
      return True
    return keep_lateral_active(name)

  def add_current_alert_types(self, alert_type):
    if not self.selfdrive.enabled:
      self.ss_state_machine.current_alert_types.append(alert_type)

  def check_contains(self, event_type: str) -> bool:
    base_event = any(not self.lateral_only_event(event_name) and event_type in self._events.get_events_mapping().get(event_name, {})
                     for event_name in self._events.names)
    return bool(base_event or self._events_sp.contains(event_type))

  def check_contains_in_list(self) -> bool:
    base_event = any(event_name in GEARS_ALLOW_PAUSED and not self.lateral_only_event(event_name) for event_name in self._events.names)
    return bool(base_event or self._events_sp.contains_in_list(GEARS_ALLOW_PAUSED_SILENT))

  def update_main_cruise_startup(self, startup, eps_waiting: bool, can_resume: bool):
    # Only these startup checks may clear without a fresh driver request. Other
    # no-entry/disable events (e.g. DM lockout or invalid sensors) fail closed.
    startup_checks = (EventName.driverMonitoringFault, EventName.locationdTemporaryError, EventName.steerTempUnavailable)
    blockers = (ET.USER_DISABLE, ET.IMMEDIATE_DISABLE, ET.NO_ENTRY, ET.SOFT_DISABLE)
    for events, base in ((self._events, True), (self._events_sp, False)):
      for name in events.names:
        if base and (name in startup_checks or self.lateral_only_event(name)):
          continue
        if not base and name in GEAR_STANDBY:
          continue  # standby is not a cancellation of the driver's startup request
        if any(et in events.get_events_mapping().get(name, {}) for et in blockers):
          startup.requested = False

    if not (startup.requested and startup.permitted):
      if self.state == State.paused:
        if self.check_contains(ET.IMMEDIATE_DISABLE):
          self.add_current_alert_types(ET.IMMEDIATE_DISABLE)
        else:
          self._events_sp.add(EventNameSP.lkasDisable)
          self.add_current_alert_types(ET.USER_DISABLE)
      self.state = State.disabled
      return False, False

    if eps_waiting or not can_resume or self.check_contains(ET.NO_ENTRY) or self.check_contains(ET.SOFT_DISABLE):
      # The existing paused state acknowledges Panda's *existing* grant. It
      # publishes active=False, so controlsd does not request steering.
      self.state = State.paused
      if self.check_contains(ET.NO_ENTRY):
        self.add_current_alert_types(ET.NO_ENTRY)
      elif eps_waiting:
        self.add_current_alert_types(ET.WARNING)
      return True, False

    self._events_sp.add(EventNameSP.lkasEnable)
    return self.update()

  def update(self):
    # soft disable timer and current alert types are from the state machine of openpilot
    # decrement the soft disable timer at every step, as it's reset on
    # entrance in SOFT_DISABLING state

    # ENABLED, SOFT DISABLING, PAUSED, OVERRIDING
    if self.state != State.disabled:
      # user and immediate disable always have priority in a non-disabled state
      if self.check_contains(ET.IMMEDIATE_DISABLE):
        self.state = State.disabled
        self.add_current_alert_types(ET.IMMEDIATE_DISABLE)

      elif self.check_contains(ET.USER_DISABLE):
        if self._events_sp.has(EventNameSP.silentLkasDisable) and not self._events_sp.has(EventNameSP.lkasDisable):
          self.state = State.paused
        else:
          self.state = State.disabled
        self.ss_state_machine.current_alert_types.append(ET.USER_DISABLE)

      elif self._events_sp.contains_in_list(GEAR_STANDBY):
        if self.check_contains(ET.SOFT_DISABLE):
          self.state = State.disabled
          self.add_current_alert_types(ET.SOFT_DISABLE)
        else:
          self.state = State.paused

      else:
        # ENABLED
        if self.state == State.enabled:
          if self.check_contains(ET.SOFT_DISABLE):
            self.state = State.softDisabling
            if not self.selfdrive.enabled:
              self.ss_state_machine.soft_disable_timer = int(SOFT_DISABLE_TIME / DT_CTRL)
              self.ss_state_machine.current_alert_types.append(ET.SOFT_DISABLE)

          elif self.check_contains(ET.OVERRIDE_LATERAL):
            self.state = State.overriding
            self.add_current_alert_types(ET.OVERRIDE_LATERAL)

        # SOFT DISABLING
        elif self.state == State.softDisabling:
          if not self.check_contains(ET.SOFT_DISABLE):
            # no more soft disabling condition, so go back to ENABLED
            self.state = State.enabled

          elif self.ss_state_machine.soft_disable_timer > 0:
            self.add_current_alert_types(ET.SOFT_DISABLE)

          elif self.ss_state_machine.soft_disable_timer <= 0:
            self.state = State.disabled

        # PAUSED
        elif self.state == State.paused:
          if self.check_contains(ET.ENABLE):
            if self.check_contains(ET.NO_ENTRY):
              self.add_current_alert_types(ET.NO_ENTRY)

            else:
              if self.check_contains(ET.OVERRIDE_LATERAL):
                self.state = State.overriding
              else:
                self.state = State.enabled
              self.add_current_alert_types(ET.ENABLE)

        # OVERRIDING
        elif self.state == State.overriding:
          if self.check_contains(ET.SOFT_DISABLE):
            self.state = State.softDisabling
            if not self.selfdrive.enabled:
              self.ss_state_machine.soft_disable_timer = int(SOFT_DISABLE_TIME / DT_CTRL)
              self.ss_state_machine.current_alert_types.append(ET.SOFT_DISABLE)
          elif not self.check_contains(ET.OVERRIDE_LATERAL):
            self.state = State.enabled
          else:
            self.ss_state_machine.current_alert_types += [ET.OVERRIDE_LATERAL]

    # DISABLED
    elif self.state == State.disabled:
      if self.check_contains(ET.ENABLE):
        if self.check_contains(ET.NO_ENTRY):
          if self.check_contains_in_list():
            self.state = State.paused
          self.add_current_alert_types(ET.NO_ENTRY)

        else:
          if self.check_contains(ET.OVERRIDE_LATERAL):
            self.state = State.overriding
          else:
            self.state = State.enabled
          self.add_current_alert_types(ET.ENABLE)

    # check if MADS is engaged and actuators are enabled
    if self.gear == Gear.unknown and self.state in ACTIVE_STATES:
      self.state = State.paused
    enabled = self.state in ENABLED_STATES
    active = self.state in ACTIVE_STATES
    if active:
      self.add_current_alert_types(ET.WARNING)

    return enabled, active
