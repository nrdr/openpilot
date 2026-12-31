from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.nrdr.features.driver_policy.hud_submode import consume_button_press


ButtonType = car.CarState.ButtonEvent.Type


class NrdrCruise:
  def __init__(self, CP):
    self.params = Params()

  def allow_speed_change(self) -> bool:
    return consume_button_press(self.params)
