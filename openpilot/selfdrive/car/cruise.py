import math

from opendbc.car.structs import car
from openpilot.common.constants import CV
from openpilot.nrdr.features.driver_policy.cruise import NrdrCruise
from openpilot.nrdr.features.driver_policy.speed_limit import quantize_set_speed, whole_speed
from openpilot.sunnypilot.selfdrive.car.cruise_ext import VCruiseHelperSP


# WARNING: this value was determined based on the model's training distribution,
#          model predictions above this speed can be unpredictable
# V_CRUISE's are in kph
V_CRUISE_MIN = 0
V_CRUISE_MAX = 169
V_CRUISE_UNSET = 255
V_CRUISE_INITIAL = 0
MVL_V_CRUISE_MAX = 145  # Pinned 376c44b; do not change non-MVL/global limits.
MVL_V_CRUISE_INITIAL = 40
IMPERIAL_INCREMENT = CV.MPH_TO_KPH

ButtonEvent = car.CarState.ButtonEvent
ButtonType = car.CarState.ButtonEvent.Type
CRUISE_LONG_PRESS = 50
CRUISE_NEAREST_FUNC = {
  ButtonType.accelCruise: math.ceil,
  ButtonType.decelCruise: math.floor,
}
CRUISE_INTERVAL_SIGN = {
  ButtonType.accelCruise: +1,
  ButtonType.decelCruise: -1,
}


class VCruiseHelper(VCruiseHelperSP):
  def __init__(self, CP, CP_SP):
    VCruiseHelperSP.__init__(self, CP, CP_SP)
    self.CP = CP
    self.v_cruise_kph = V_CRUISE_UNSET
    self.v_cruise_cluster_kph = V_CRUISE_UNSET
    self.v_cruise_kph_last = 0
    self.button_timers = {ButtonType.decelCruise: 0, ButtonType.accelCruise: 0}
    self.button_change_states = {btn: {"standstill": False, "enabled": False} for btn in self.button_timers}
    self.nrdr = None if self.mvl_enabled else NrdrCruise(CP)
    self.v_cruise_max = MVL_V_CRUISE_MAX if self.mvl_enabled else V_CRUISE_MAX

  @property
  def v_cruise_initialized(self):
    return self.v_cruise_kph != V_CRUISE_UNSET

  def update_v_cruise(self, CS, enabled, is_metric):
    units_changed = self.is_metric != is_metric
    self.is_metric = is_metric
    self.v_cruise_kph_last = self.v_cruise_kph

    self.get_minimum_set_speed(is_metric)

    _enabled = self.update_enabled_state(CS, enabled)

    if CS.cruiseState.available:
      if not self.CP.pcmCruise or (not self.CP_SP.pcmCruiseSpeed and _enabled):
        # A change of units or a handoff from the PCM can leave a fractional target.
        if (units_changed or self.CP.pcmCruise) and 0 < self.v_cruise_kph < V_CRUISE_UNSET:
          self.v_cruise_kph = quantize_set_speed(self.v_cruise_kph, is_metric, self.CP, maximum=self.v_cruise_max)
        self._update_v_cruise_non_pcm(CS, _enabled, is_metric)
        self.update_speed_limit_assist_v_cruise_non_pcm()
        self.v_cruise_cluster_kph = self.v_cruise_kph
      else:
        self.v_cruise_kph = CS.cruiseState.speed * CV.MS_TO_KPH
        self.v_cruise_cluster_kph = CS.cruiseState.speedCluster * CV.MS_TO_KPH
        if CS.cruiseState.speed == 0:
          self.v_cruise_kph = V_CRUISE_UNSET
          self.v_cruise_cluster_kph = V_CRUISE_UNSET
        elif CS.cruiseState.speed == -1:
          self.v_cruise_kph = -1
          self.v_cruise_cluster_kph = -1
    else:
      self.v_cruise_kph = V_CRUISE_UNSET
      self.v_cruise_cluster_kph = V_CRUISE_UNSET

    if not self.CP.pcmCruise or not self.CP_SP.pcmCruiseSpeed:
      self.update_button_timers(CS, enabled)

  def _update_v_cruise_non_pcm(self, CS, enabled, is_metric):
    # handle button presses. TODO: this should be in state_control, but a decelCruise press
    # would have the effect of both enabling and changing speed is checked after the state transition
    if not enabled:
      return

    long_press = False
    button_type = None

    for b in CS.buttonEvents:
      if b.type.raw in self.button_timers and not b.pressed:
        if self.button_timers[b.type.raw] > CRUISE_LONG_PRESS:
          return  # end long press
        button_type = b.type.raw
        break
    else:
      for k, timer in self.button_timers.items():
        if timer and timer % CRUISE_LONG_PRESS == 0:
          button_type = k
          long_press = True
          break

    if button_type is None:
      return

    # Don't adjust speed when pressing resume to exit standstill
    cruise_standstill = self.button_change_states[button_type]["standstill"] or CS.cruiseState.standstill
    if button_type == ButtonType.accelCruise and cruise_standstill:
      return

    # Don't adjust speed if we've enabled since the button was depressed (some ports enable on rising edge)
    if not self.button_change_states[button_type]["enabled"]:
      return

    # DISTANCE confirms SLA; +/- stays manual unless consumed by the HUD submode.
    if self.nrdr is not None and not self.nrdr.allow_speed_change():
      return

    step = 1. if is_metric else IMPERIAL_INCREMENT
    current = whole_speed(self.v_cruise_kph / step)
    snap, increment = self.update_v_cruise_delta(long_press, 1.)
    delta = int(increment)
    if snap and current % delta:
      current = CRUISE_NEAREST_FUNC[button_type](current / delta) * delta
    else:
      current += delta * CRUISE_INTERVAL_SIGN[button_type]

    target = current * step
    if CS.gasPressed and button_type in (ButtonType.decelCruise, ButtonType.setCruise):
      target = max(target, CS.vEgo * CV.MS_TO_KPH)

    self.v_cruise_kph = quantize_set_speed(target, is_metric, self.CP, self.v_cruise_min, self.v_cruise_max)

  def update_button_timers(self, CS, enabled):
    # increment timer for buttons still pressed
    for k in self.button_timers:
      if self.button_timers[k] > 0:
        self.button_timers[k] += 1

    for b in CS.buttonEvents:
      if b.type.raw in self.button_timers:
        # Start/end timer and store current state on change of button pressed
        self.button_timers[b.type.raw] = 1 if b.pressed else 0
        self.button_change_states[b.type.raw] = {"standstill": CS.cruiseState.standstill, "enabled": enabled}

  def initialize_v_cruise(self, CS, initial_speed: int) -> None:
    # initializing is handled by the PCM
    if self.CP.pcmCruise:
      return

    resume = any(b.type in (ButtonType.accelCruise, ButtonType.resumeCruise) for b in CS.buttonEvents)
    if resume and self.v_cruise_initialized and 0 <= self.v_cruise_kph_last < V_CRUISE_UNSET:
      speed = self.v_cruise_kph_last
      minimum = V_CRUISE_MIN
    else:
      # Zero leaves SET at current speed, subject to MVL's own floor. Legacy
      # callers passed an Experimental Mode boolean, never a speed in km/h.
      requested = initial_speed if type(initial_speed) is int else V_CRUISE_INITIAL
      if not self.is_metric:
        # The settings slider stores the user's whole mph preset as rounded integer kph.
        requested = round(requested * CV.KPH_TO_MPH) * CV.MPH_TO_KPH
      minimum = MVL_V_CRUISE_INITIAL if self.mvl_enabled else V_CRUISE_INITIAL
      speed = max(CS.vEgo * CV.MS_TO_KPH, requested)

    self.v_cruise_kph = quantize_set_speed(speed, self.is_metric, self.CP, minimum, self.v_cruise_max)
    self.v_cruise_cluster_kph = self.v_cruise_kph
