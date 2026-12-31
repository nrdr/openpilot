import raylib_nb as rl
from openpilot.nrdr.ui.onroad.lateral_state import lateral_control_kind

from openpilot.selfdrive.ui.mici.onroad import SIDE_PANEL_WIDTH
from openpilot.selfdrive.ui.mici.onroad.alert_renderer import SPEED_LIMIT_ALERT_EVENTS
from openpilot.selfdrive.ui.mici.onroad.augmented_road_view import AugmentedRoadView
from openpilot.selfdrive.ui.mici.onroad.confidence_ball import ConfidenceBall, draw_circle_gradient
from openpilot.selfdrive.ui.mici.onroad.driver_state import DriverStateRenderer
from openpilot.selfdrive.ui.ui_state import UIStatus, ui_state
from openpilot.selfdrive.ui.sunnypilot.onroad.developer_ui import DeveloperUiState
from openpilot.selfdrive.ui.sunnypilot.onroad.developer_ui.elements import (
  DesiredLateralAccelElement,
  DesiredSteeringAngleElement,
  DesiredSteeringPIDElement,
  LaneCenteringStatusElement,
  LeadSpeedElement,
  RelDistElement,
  SteeringAngleElement,
  UiElement,
)
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget


__all__ = ("NrdrAugmentedRoadView", "NrdrConfidenceBall", "NrdrDriverStateRenderer", "StripDevUiRenderer")


def _confidence_ball_visible(alert_type: str) -> bool:
  event_name = alert_type.split('/', maxsplit=1)[0] if alert_type else ''
  return event_name not in SPEED_LIMIT_ALERT_EVENTS


class NrdrConfidenceBall(ConfidenceBall):
  def _update_state(self):
    # Widget updates even when hidden. Stop the animation/filter entirely when disabled.
    if ui_state.nrdr_confidence_ball:
      super()._update_state()

  def _render(self, rect):
    if not ui_state.nrdr_developer_sidebar:
      return super()._render(rect)
    if self._hidden:
      return

    radius = 24
    x = self._rect.x + self._rect.width - SIDE_PANEL_WIDTH - radius - 16
    y = self._rect.y + radius + 36

    if ui_state.status == UIStatus.ENGAGED:
      if self._confidence_filter.x > 0.5:
        top = rl.Color(0, 255, 204, 255)
        bottom = rl.Color(0, 255, 38, 255)
      elif self._confidence_filter.x > 0.2:
        top = rl.Color(255, 200, 0, 255)
        bottom = rl.Color(255, 115, 0, 255)
      else:
        top = rl.Color(255, 0, 21, 255)
        bottom = rl.Color(255, 0, 89, 255)
    elif ui_state.status in (UIStatus.LAT_ONLY, UIStatus.LONG_ONLY):
      top = bottom = self.MADS_DOT_COLORS[ui_state.status]
    elif ui_state.status == UIStatus.OVERRIDE:
      top = rl.Color(255, 255, 255, 255)
      bottom = rl.Color(82, 82, 82, 255)
    else:
      top = rl.Color(50, 50, 50, 255)
      bottom = rl.Color(13, 13, 13, 255)
    draw_circle_gradient(x, y, radius, top, bottom)


class StripDevUiRenderer(Widget):
  TOP_OFFSET = 28
  ROW_SPACING = 44
  LABEL_SIZE = 17
  VALUE_SIZE = 18
  LABEL_COLOR = rl.Color(255, 255, 255, 180)

  def __init__(self):
    super().__init__()
    self._font_bold = gui_app.font(FontWeight.BOLD)
    self._font_semi_bold = gui_app.font(FontWeight.SEMI_BOLD)
    self.steering_angle_elem = SteeringAngleElement()
    self.desired_pid_steer_elem = DesiredSteeringPIDElement()
    self.desired_steer_elem = DesiredSteeringAngleElement()
    self.desired_lat_accel_elem = DesiredLateralAccelElement()
    self.rel_dist_elem = RelDistElement()
    self.lead_speed_elem = LeadSpeedElement()
    self.lane_centering_elem = LaneCenteringStatusElement()

  def _desired(self, sm):
    which = lateral_control_kind(sm, ui_state.started_frame)
    if which == 'angleState':
      return self.desired_steer_elem.update(sm, ui_state.is_metric)
    if which == 'torqueState':
      return self.desired_lat_accel_elem.update(sm, ui_state.is_metric)
    if which == 'pidState':
      return self.desired_pid_steer_elem.update(sm, ui_state.is_metric)
    return UiElement("--", "DESIRED STEER", "", rl.WHITE)

  def _render(self, _):
    if not ui_state.nrdr_developer_sidebar or ui_state.developer_ui not in (DeveloperUiState.RIGHT, DeveloperUiState.BOTH):
      return
    sm = ui_state.sm
    if sm.recv_frame["carState"] < ui_state.started_frame:
      return

    real = self.steering_angle_elem.update(sm, ui_state.is_metric)
    desired = self._desired(sm)
    distance = self.rel_dist_elem.update(sm, ui_state.is_metric)
    lead_speed = self.lead_speed_elem.update(sm, ui_state.is_metric)
    lane_centering = self.lane_centering_elem.update(sm, ui_state.is_metric)
    distance_value = distance.value + distance.unit if distance.value != "-" else distance.value
    rows = (
      ("REAL", real.value, real.color),
      ("DESIRE", desired.value, desired.color),
      ("DIST", distance_value, distance.color),
      ("LSPD", lead_speed.value, lead_speed.color),
      ("LCTR", lane_centering.value, lane_centering.color),
    )

    x = int(self._rect.x + self._rect.width - SIDE_PANEL_WIDTH / 2)
    y = int(self._rect.y + self.TOP_OFFSET)
    for label, value, color in rows:
      label_width = measure_text_cached(self._font_semi_bold, label, self.LABEL_SIZE, 0).x
      rl.draw_text_ex(self._font_semi_bold, label, rl.Vector2(x - label_width / 2, y), self.LABEL_SIZE, 0, self.LABEL_COLOR)
      value_width = measure_text_cached(self._font_bold, value, self.VALUE_SIZE, 0).x
      rl.draw_text_ex(self._font_bold, value, rl.Vector2(x - value_width / 2, y + self.LABEL_SIZE + 3), self.VALUE_SIZE, 0, color)
      y += self.ROW_SPACING


class NrdrDriverStateRenderer(DriverStateRenderer):
  def __init__(self, view):
    super().__init__()
    self.view = view

  def set_should_draw(self, should_draw):
    super().set_should_draw(should_draw and (ui_state.status != UIStatus.DISENGAGED or ui_state.always_on_dm))

  def set_position(self, x, y):
    if not self.view.draw_camera_overlays:
      return super().set_position(x, y)
    size = self.BASE_SIZE
    camera = self.view._content_rect
    super().set_position(
      camera.x + camera.width - SIDE_PANEL_WIDTH - size - 16,
      camera.y + camera.height - size - 16,
    )


class NrdrAugmentedRoadView(AugmentedRoadView):
  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    self._confidence_ball = NrdrConfidenceBall()
    self.draw_camera_overlays = False
    self._driver_state_renderer = NrdrDriverStateRenderer(self)
    self._strip_dev_ui = StripDevUiRenderer()

  def _render(self, rect):
    alert_to_render, _ = self._alert_renderer.will_render() if ui_state.started else (None, True)
    alert_type = alert_to_render.alert_type if alert_to_render is not None else ''
    self._confidence_ball.set_visible(ui_state.nrdr_confidence_ball and _confidence_ball_visible(alert_type))
    super()._render(rect)

  def _render_left_panel(self, show_navigation: bool):
    # Navigation owns the right edge. During alerts keep driver monitoring in the dedicated left column.
    self.draw_camera_overlays = ui_state.started and not show_navigation and self._hud_renderer._can_draw_top_icons
    super()._render_left_panel(show_navigation)
    if self.draw_camera_overlays:
      self._strip_dev_ui.render(self._content_rect)
