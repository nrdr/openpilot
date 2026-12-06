"""Presentation-only option for saturation; never filters fault or attention alerts."""

from copy import copy

from opendbc.car.structs import car
from openpilot.cereal import log


def quiet_torque_alerts(alerts):
  result = []
  for alert in alerts:
    if alert.alert_type == "steerSaturated/warning":
      # Event definitions are shared: do not mutate the warning for future calls.
      alert = copy(alert)
      alert.alert_status = log.SelfdriveState.AlertStatus.normal
      alert.visual_alert = car.CarControl.HUDControl.VisualAlert.none
      alert.audible_alert = log.SelfdriveState.AudibleAlert.none
    result.append(alert)
  return result
