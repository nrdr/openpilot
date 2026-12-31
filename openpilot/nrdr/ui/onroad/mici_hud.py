import raylib_nb as rl

from openpilot.selfdrive.ui.mici.onroad.hud_renderer import COLORS, FONT_SIZES, KM_TO_MILE
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached


__all__ = ("NrdrHudRenderer",)


class NrdrHudRenderer:
  def _set_speed_color(self, alpha: float) -> rl.Color:
    color = (0, 255, 70) if ui_state.sm['longitudinalPlanSP'].speedLimit.assist.active else (255, 255, 255)
    return rl.Color(*color, int(255 * 0.9 * alpha))

  def _draw_additional_speed(self, rect: rl.Rectangle) -> None:
    if not self._can_draw_top_icons:
      return
    if self.is_cruise_set and self.drawing_top_icons():
      return

    # The navigation layout shares the camera's left edge with driver monitoring and the lead indicator.
    navigation = ui_state.navigation_enabled and ui_state.nav_destination_set
    x = int(rect.x + 16)
    if navigation:
      # Import here because the road view selects this renderer during module initialization.
      from openpilot.selfdrive.ui.mici.onroad.augmented_road_view import LEFT_COLUMN_WIDTH
      x = int(rect.x + LEFT_COLUMN_WIDTH)
    y = int(rect.y + 12)
    speed_text = str(round(self.speed))
    size = 72 if navigation else 100
    speed_size = measure_text_cached(self._font_bold, speed_text, size)
    rl.draw_text_ex(self._font_bold, speed_text, rl.Vector2(x, y), size, 0, COLORS.WHITE)

    unit = tr("km/h") if ui_state.is_metric else tr("mph")
    rl.draw_text_ex(self._font_medium, unit, rl.Vector2(x + 6, y + speed_size.y - 26),
                    FONT_SIZES.speed_unit // 2, 0, COLORS.WHITE_TRANSLUCENT)

    if self.is_cruise_set and self._engaged:
      set_speed = self.set_speed if ui_state.is_metric else self.set_speed * KM_TO_MILE
      color = rl.Color(0, 255, 70, 255) if ui_state.sm['longitudinalPlanSP'].speedLimit.assist.active else rl.WHITE
      set_pos = rl.Vector2(x + 6, y + speed_size.y + 12) if navigation else rl.Vector2(x + speed_size.x + 14, y + 6)
      rl.draw_text_ex(self._font_display, str(round(set_speed)), set_pos, 54, 0, color)
