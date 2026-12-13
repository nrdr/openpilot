from types import SimpleNamespace

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.nrdr.features.torque_warning import quiet_torque_alerts


def test_quiet_saturation_keeps_message_and_timing_without_mutating_definition():
  alert = SimpleNamespace(alert_type="steerSaturated/warning", alert_status=log.SelfdriveState.AlertStatus.userPrompt,
                          visual_alert=car.CarControl.HUDControl.VisualAlert.steerRequired,
                          audible_alert=log.SelfdriveState.AudibleAlert.promptRepeat,
                          alert_text_1="Take Control", alert_text_2="Turn Exceeds Steering Limit",
                          duration=200, priority=2, creation_delay=0)
  quiet, = quiet_torque_alerts([alert])
  assert quiet is not alert
  assert quiet.alert_status == log.SelfdriveState.AlertStatus.normal
  assert quiet.visual_alert == car.CarControl.HUDControl.VisualAlert.none
  assert quiet.audible_alert == log.SelfdriveState.AudibleAlert.none
  for key in ("alert_text_1", "alert_text_2", "duration", "priority", "creation_delay", "alert_type"):
    assert getattr(quiet, key) == getattr(alert, key)
  assert alert.alert_status == log.SelfdriveState.AlertStatus.userPrompt
  assert alert.visual_alert == car.CarControl.HUDControl.VisualAlert.steerRequired
  assert alert.audible_alert == log.SelfdriveState.AudibleAlert.promptRepeat


def test_fault_attention_disengagement_and_unknown_alerts_are_untouched():
  for name in ("steerUnavailable/immediateDisable", "steerTempUnavailable/softDisable", "promptDriverDistracted/warning",
               "promptDriverUnresponsive/warning", "steerSaturated/noEntry", "ldw/warning"):
    alert = SimpleNamespace(alert_type=name)
    assert quiet_torque_alerts([alert]) == [alert]
