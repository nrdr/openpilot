from collections.abc import Callable
import raylib_nb as rl

from openpilot.cereal import log
from openpilot.nrdr.features.lateral.steer_ratio_tuning import uses_atm_steer_ratio
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.network import NavButton
from openpilot.system.ui.widgets.scroller_tici import Scroller
from openpilot.system.ui.sunnypilot.widgets.list_view import toggle_item_sp, LineSeparatorSP, ListItemSP


class VehicleModelLearningLayout(Widget):
  def __init__(self, back_btn_callback: Callable, leading_items=()):
    super().__init__()
    self._back_button = NavButton(tr("Back"))
    self._back_button.set_click_callback(back_btn_callback)

    self._lp_text = {
      "steerRatio": tr("learning..."),
      "stiffnessFactor": tr("learning..."),
      "angleOffsetAverageDeg": tr("learning..."),
      "angleOffsetDeg": tr("learning..."),
    }

    items = [*leading_items, LineSeparatorSP(40), *self._initialize_items()]
    self._scroller = Scroller(items, line_separator=False, spacing=0)

  def _initialize_items(self):
    self._lp_steer_ratio = ListItemSP(
      title=lambda: (f"{tr('ATM (Firmware)')}: {ui_state.CP.steerRatio:.2f}:1" if uses_atm_steer_ratio(ui_state.CP) else
                     f"{tr('Learned Steer Ratio')}: {self._lp_text['steerRatio']}"),
    )
    self._lp_stiffness = ListItemSP(
      title=lambda: f"{tr('Learned Tire Stiffness Factor')}: {self._lp_text['stiffnessFactor']}",
    )
    self._learn_stiffness = toggle_item_sp(
      param="NrdrLearnStiffness",
      title=lambda: tr("Learn Tire Stiffness (Auto)"),
      description=lambda: tr("Uses learned tire stiffness to adapt the vehicle model. Off uses the fixed base value of 1.0."),
      initial_state=True,
    )
    self._lp_angle_avg = ListItemSP(
      title=lambda: f"{tr('Learned Angle Offset (Average)')}: {self._lp_text['angleOffsetAverageDeg']}",
    )
    self._lp_angle_inst = ListItemSP(
      title=lambda: f"{tr('Learned Angle Offset (Instant)')}: {self._lp_text['angleOffsetDeg']}",
    )
    self._learn_angle_offset = toggle_item_sp(
      param="NrdrLearnAngleOffset",
      title=lambda: tr("Learn Angle Offset (Auto)"),
      description=lambda: tr("Uses the learned steering-angle offset. Off uses zero offset without deleting the learned value."),
      initial_state=True,
    )

    return [
      self._lp_steer_ratio,
      self._lp_stiffness,
      self._learn_stiffness,
      self._lp_angle_avg,
      self._lp_angle_inst,
      self._learn_angle_offset,
    ]

  def _refresh_live_params(self):
    vals = None
    try:
      if ui_state.started:
        lp = ui_state.sm['vehicleParameters']
        vals = (lp.steerRatio, lp.stiffnessFactor, lp.angleOffsetAverageDeg, lp.angleOffsetDeg)
      else:
        raw = ui_state.params.get("LiveParametersV2")
        if raw is not None:
          with log.Event.from_bytes(raw) as msg:
            lp = msg.vehicleParameters
            vals = (lp.steerRatio, lp.stiffnessFactor, lp.angleOffsetAverageDeg, lp.angleOffsetDeg)
    except Exception:
      vals = None

    if vals is None:
      self._lp_text = {k: tr("learning...") for k in self._lp_text}
    else:
      sr, sf, aoa, ao = vals
      self._lp_text = {
        "steerRatio": f"{sr:.2f}",
        "stiffnessFactor": f"{sf:.2f}",
        "angleOffsetAverageDeg": f"{aoa:.2f}°",
        "angleOffsetDeg": f"{ao:.2f}°",
      }

  def _update_state(self):
    super()._update_state()
    self._refresh_live_params()

  def _render(self, rect):
    self._back_button.set_position(self._rect.x, self._rect.y + 20)
    self._back_button.render()
    content_rect = rl.Rectangle(rect.x, rect.y + self._back_button.rect.height + 40, rect.width, rect.height - self._back_button.rect.height - 40)
    self._scroller.render(content_rect)

  def show_event(self):
    self._scroller.show_event()
