from openpilot.selfdrive.ui.mici.layouts.settings.initial_cruise_speed import InitialCruiseSpeedButton
from openpilot.selfdrive.ui.mici.layouts.settings.toggles import TogglesLayoutMici
from openpilot.selfdrive.ui.ui_state import ui_state


class DrivingLayoutMici(TogglesLayoutMici):
  def __init__(self):
    super().__init__()
    self._initial_cruise_speed = InitialCruiseSpeedButton()
    self._initial_cruise_speed.set_visible(lambda: ui_state.CP is not None and ui_state.has_longitudinal_control and not ui_state.CP.pcmCruise)
    self._scroller.add_widget(self._initial_cruise_speed)

  def _update_toggles(self):
    super()._update_toggles()
    self._initial_cruise_speed.refresh()
