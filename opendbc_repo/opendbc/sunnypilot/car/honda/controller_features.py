import math
import time
from dataclasses import replace

import numpy as np

from opendbc.car import DT_CTRL, rate_limit, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.honda.values import HONDA_BOSCH, HondaFlags
from opendbc.sunnypilot.car.honda.values_ext import HondaFlagsSP
from opendbc.sunnypilot.car.honda.longitudinal import LongGasLearner
from opendbc.sunnypilot.car.runtime_config import HondaCarConfig, HondaLiveTuning


class HondaControllerFeatures:
  replaces_longitudinal = True

  def __init__(self, CP, CP_SP, config: HondaCarConfig):
    self.CP = CP
    self.CP_SP = CP_SP
    self.config = config
    self.config.provider.initialize_live_learning_gas(CP_SP.enableGasInterceptor)

    self.mvl_longitudinal = bool(CP.flags & HondaFlags.MVL_LONGITUDINAL and CP.openpilotLongitudinalControl and
                                 not CP_SP.flags & HondaFlagsSP.STOCK_LONGITUDINAL)
    self.learner = None
    self.personal_pedal = bool(CP.flags & HondaFlags.PERSONAL_PEDAL and CP.flags & HondaFlags.NIDEC
                               and CP_SP.enableGasInterceptor and CP.openpilotLongitudinalControl)
    if not self.mvl_longitudinal:
      if self.personal_pedal:
        gas_factor, wind_factor, gas_alpha = 1.0, 1.0, 0.0
      else:
        gas_factor, wind_factor = self.config.provider.load_longitudinal_factors(CP.carFingerprint)
        gas_alpha = self.config.provider.load_gas_alpha(CP.carFingerprint)
      self.learner = LongGasLearner(gas_factor, wind_factor, CP.carFingerprint, gas_alpha)

    self.system_flash_until = 0.0
    self.previous_set_speed = None
    self.last_cruise_button_time = -1e9
    self.override_ramp = 1.0
    self.lat_active_previous = False
    self.steering_pressed_filter = 0.0
    self.steering_pressed_previous = False

  @property
  def longitudinal_factors(self):
    return self.learner.gasfactor, self.learner.windfactor

  @property
  def gas_alpha(self) -> float:
    return self.learner.gasalpha

  def live_tuning(self) -> HondaLiveTuning:
    live = self.config.provider.get_live_tuning()
    if self.personal_pedal:
      return replace(live, live_learning_gas=False, roen_acceleration_limits=False,
                     pedal_wind_brake=False, full_brake_authority=True)
    # Saved UI changes apply next startup, never halfway through a drive.
    if self.mvl_longitudinal or self.config.bosch_a_radar or self.CP.flags & HondaFlags.NIDEC_PCM_EXPERIMENTAL:
      return replace(live, live_learning_gas=self.mvl_longitudinal, full_brake_authority=True, roen_acceleration_limits=False)
    return replace(live, roen_acceleration_limits=False)

  def update_system_speed_flash(self, CC, CS, hud_control):
    now = time.monotonic()
    cruise_buttons = (structs.CarState.ButtonEvent.Type.accelCruise, structs.CarState.ButtonEvent.Type.decelCruise)
    if any(event.pressed and event.type in cruise_buttons for event in CS.out.buttonEvents):
      self.last_cruise_button_time = now

    set_speed = hud_control.setSpeed if hud_control.speedVisible else None
    externally_changed = (
      set_speed is not None
      and self.previous_set_speed is not None
      and set_speed != self.previous_set_speed
      and CC.enabled
      and now - self.last_cruise_button_time > 0.7
    )
    if externally_changed:
      self.system_flash_until = now + 5.0
    self.previous_set_speed = set_speed

  def hud_sub_mode_state(self, live):
    now = time.monotonic()
    sub_mode_active = live.sub_mode_enabled and live.sub_mode_until > now
    system_flash_active = self.system_flash_until > now
    if not sub_mode_active and not system_flash_active:
      return False, False, True

    remaining = min(
      live.sub_mode_until - now if sub_mode_active else math.inf,
      self.system_flash_until - now if system_flash_active else math.inf,
    )
    phase_ms = 500.0 if remaining <= 5.0 else 1000.0
    blink_on = now * 1000.0 % (2.0 * phase_ms) < phase_ms
    return sub_mode_active, system_flash_active, blink_on

  def _filtered_steering_pressed(self, CS, torque_command: float) -> bool:
    if not CS.out.steeringPressed:
      self.steering_pressed_filter = 0.0
      self.steering_pressed_previous = False
      return False

    steering_torque = float(getattr(CS.out, "steeringTorque", 0.0))
    immediate = self.steering_pressed_previous or abs(torque_command) < 0.10 or steering_torque * torque_command < 0.0
    if immediate:
      self.steering_pressed_filter = 1.0
      self.steering_pressed_previous = True
      return True

    self.steering_pressed_filter = min(1.0, self.steering_pressed_filter + DT_CTRL)
    self.steering_pressed_previous = self.steering_pressed_filter >= 0.28
    return self.steering_pressed_previous

  def update_steering_torque(self, CC, CS, live, previous_torque: float):
    torque_command = float(CC.actuators.torque) if CC.latActive else 0.0
    steering_pressed = False
    if CC.latActive:
      steering_pressed = (
        self._filtered_steering_pressed(CS, torque_command)
        if live.increase_override_tolerance
        else bool(CS.out.steeringPressed)
      )
      if not self.lat_active_previous:
        self.override_ramp = 0.0

      if steering_pressed:
        fade_seconds = live.override_fade_down_s
        minimum = live.override_torque_scale
        self.override_ramp = minimum if fade_seconds <= 0.0 else max(minimum, self.override_ramp - DT_CTRL / fade_seconds)
      else:
        fade_seconds = live.override_fade_up_s
        self.override_ramp = 1.0 if fade_seconds <= 0.0 else min(1.0, self.override_ramp + DT_CTRL / fade_seconds)

      torque_command *= self.override_ramp
      # The host filters before publishing CC.actuators.torque. Filtering here
      # would create a request/output mismatch and spuriously freeze lateral I.
    else:
      self.override_ramp = 0.0
      self.steering_pressed_filter = 0.0
      self.steering_pressed_previous = False

    if live.steer_delta_limiter_enabled:
      torque_command = rate_limit(
        torque_command,
        previous_torque,
        -live.steer_delta_down * DT_CTRL,
        live.steer_delta_up * DT_CTRL,
      )

    self.lat_active_previous = CC.latActive
    lkas_active = (
      CC.latActive
      and (not live.driver_assist_during_override or not steering_pressed)
    )
    return torque_command, lkas_active

  def nidec_brake_authority(self, accel: float, brake: float, v_ego: float, enabled: bool) -> float:
    if not enabled or self.CP.carFingerprint in HONDA_BOSCH:
      return brake
    creep_brake = np.interp(v_ego, [0.0, 2.3], [0.15, 0.0]) if v_ego < 2.3 else 0.0
    return float(np.clip(-accel / 4.0 + creep_brake, 0.0, 1.0))

  @staticmethod
  def nidec_brake_command(brake: float, wind_brake: float, full_authority: bool) -> float:
    wind_compensation = wind_brake if not full_authority or brake <= 0.95 else 0.0
    return float(np.clip(brake - wind_compensation, 0.0, 1.0))

  def update_bosch_learner(self, CC, CS, actuators, accel: float, gas_pedal_force: float,
                           wind_brake: float, pitch: float, car_params, learning_enabled: bool):
    if learning_enabled:
      self.learner.update(
        accel_cmd=accel,
        a_ego=CS.out.aEgo,
        gas_pedal_force=gas_pedal_force,
        wind_brake_ms2=wind_brake,
        long_active=CC.longActive,
        long_pid=actuators.longControlState == structs.CarControl.Actuators.LongControlState.pid,
        gas_pressed=CS.out.gasPressed,
        brake_pressed=CS.out.brakePressed,
        v_ego=CS.out.vEgo,
        at_standstill=CS.out.vEgo <= 0.0,
        pitch=pitch,
        brake_addon=0.0,
        at_accel_max=gas_pedal_force >= car_params.BOSCH_ACCEL_MAX,
      )
    return self.longitudinal_factors

  def update_nidec_learner(self, CC, CS, actuators, gas: float, brake: float, wind_brake: float,
                           pitch: float, enabled: bool):
    if enabled:
      self.learner.update(
        accel_cmd=actuators.accel,
        a_ego=CS.out.aEgo,
        gas_pedal_force=gas,
        wind_brake_ms2=wind_brake * 4.8,
        long_active=CC.longActive,
        long_pid=actuators.longControlState == structs.CarControl.Actuators.LongControlState.pid,
        gas_pressed=CS.out.gasPressed,
        brake_pressed=CS.out.brakePressed,
        v_ego=CS.out.vEgo,
        at_standstill=CS.out.vEgo <= 0.0,
        pitch=pitch,
        brake_addon=0.0,
        at_accel_max=gas >= 1.0,
      )
    return gas * self.learner.gasfactor

  def nidec_hud_options(self, CC, CS, hud_control, live):
    speed_factor = CS.v_cruise_factor or 1.0
    sub_mode_active, system_flash_active, blink_on = self.hud_sub_mode_state(live)
    return {
      "speed_design": live.alt_dashboard_speed,
      "openpilot_kph_hud": not self.CP.pcmCruise and speed_factor == CV.KPH_TO_MS,
      "distance_design": live.alt_dashboard_distance,
      "sub_mode_active": sub_mode_active,
      "blink_on": blink_on,
      "max_flash_active": system_flash_active,
      "lead_speed_display": hud_control.leadVLead / speed_factor,
      "gps_speed_display": CS.out.vEgo / speed_factor,
      "cluster_speed_display": (CS.out.vEgoCluster or CS.out.vEgo) / speed_factor,
      "vehicle_accel": CS.out.aEgo,
      "clear_dash_faults": live.clear_dash_faults,
    }

  def persist(self):
    self.config.provider.persist_longitudinal_state(
      self.learner.gasalpha,
      self.learner.raw_gasfactor,
      self.learner.raw_windfactor,
      self.CP.carFingerprint,
    )
