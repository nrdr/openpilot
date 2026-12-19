from openpilot.common.params import Params
from openpilot.system.ui.widgets.scroller import NavScroller
from openpilot.selfdrive.ui.mici.widgets.button import BigButton
from openpilot.selfdrive.ui.mici.layouts.settings.driving import DrivingLayoutMici
from openpilot.selfdrive.ui.mici.layouts.settings.network.network_layout import NetworkLayoutMici
from openpilot.selfdrive.ui.mici.layouts.settings.device.device_layout import DeviceLayoutMici, PairBigButton
from openpilot.selfdrive.ui.mici.layouts.settings.developer import DeveloperLayoutMici
from openpilot.selfdrive.ui.mici.layouts.settings.software import SoftwareLayoutMici
from openpilot.selfdrive.ui.mici.layouts.settings.firehose import FirehoseLayout
from openpilot.system.ui.lib.application import gui_app, FontWeight


class SettingsBigButton(BigButton):
  def _get_label_font_size(self):
    return 64


class SettingsLayout(NavScroller):
  def __init__(self, *, setup_device: bool = True):
    super().__init__()
    self._params = Params()

    self._toggles_panel = DrivingLayoutMici()
    self._toggles_btn = SettingsBigButton("driving", "", gui_app.texture("icons_mici/wheel.png", 64, 64))
    self._toggles_btn.set_click_callback(lambda: gui_app.push_widget(self._toggles_panel))

    self._network_panel = NetworkLayoutMici()
    self._network_btn = SettingsBigButton("network", "", gui_app.texture("icons_mici/settings/network/wifi_strength_full.png", 76, 56))
    self._network_btn.set_click_callback(lambda: gui_app.push_widget(self._network_panel))

    self._device_btn = SettingsBigButton("device", "", gui_app.texture("icons_mici/settings/device_icon.png", 72, 58))
    if setup_device:
      self._device_panel = DeviceLayoutMici()
      self._device_btn.set_click_callback(lambda: gui_app.push_widget(self._device_panel))

    self._software_panel = SoftwareLayoutMici()
    self._software_btn = SettingsBigButton("software", "", gui_app.texture("icons_mici/settings/software.png", 64, 75))
    self._software_btn.set_click_callback(lambda: gui_app.push_widget(self._software_panel))

    self._developer_panel = DeveloperLayoutMici()
    self._developer_btn = SettingsBigButton("developer", "", gui_app.texture("icons_mici/settings/developer_icon.png", 64, 60))
    self._developer_btn.set_click_callback(lambda: gui_app.push_widget(self._developer_panel))

    self._firehose_panel = FirehoseLayout()
    self._firehose_btn = SettingsBigButton("firehose", "", gui_app.texture("icons_mici/settings/firehose.png", 52, 62))
    self._firehose_btn.set_click_callback(lambda: gui_app.push_widget(self._firehose_panel))

    self._pair_btn = PairBigButton()

    self._scroller.add_widgets([
      self._toggles_btn,
      self._network_btn,
      self._device_btn,
      self._software_btn,
      self._pair_btn,
      self._firehose_btn,
      self._developer_btn,
    ])

    self._font_medium = gui_app.font(FontWeight.MEDIUM)

  def show_pairing(self):
    gui_app.push_widget(self)
    # add settings in the back stack without showing its entrance animation.
    self._y_pos_filter.x = 0.0
    self.set_visible(lambda: self.enabled or self._device_panel.is_dismissing)
    self.set_shown_callback(self._scroll_to_device)
    gui_app.push_widget(self._device_panel)
    self._device_panel.set_shown_callback(self._on_pairing_shown)

  def _scroll_to_device(self):
    self._scroller._layout()
    offset = (self._device_btn.rect.x + self._device_btn.rect.width / 2) - (self._rect.x + self._rect.width / 2)
    self._scroller.scroll_to(offset, smooth=False)

  def _on_pairing_shown(self):
    self.set_visible(True)
    self._device_panel.scroll_to_pairing()
