import base64
import gzip
import json
from types import SimpleNamespace as NS

import pytest
from opendbc.car.honda.values import CAR
from opendbc.car.structs import car
from opendbc.sunnypilot.car.honda.fingerprints_ext import angle_eps_images
from opendbc.sunnypilot.car.honda.meps_angle_mode import apply_angle_mode
from opendbc.sunnypilot.car.honda.meps_angle_profiles import OWN_GEOMETRY
from opendbc.sunnypilot.car.honda.values_ext import HondaFlagsSP

from openpilot.nrdr.params.tuning_policy import tuning_write_allowed
from openpilot.nrdr.features.lateral.steer_ratio_tuning import resolve_steer_ratio_selection, stock_steer_ratio_selection, SteerRatioMode
from openpilot.nrdr.tests.test_custom_audio_visuals_ui import _load_class, _Params, ROOT
from openpilot.nrdr.tests.test_sunnylink_model_catalog import load_function, MemoryParams, ParamType


RPC = "openpilot/sunnypilot/sunnylink/athena/sunnylinkd.py"
MODE, BLEND = "NrdrSteerRatioMode", "NrdrSteerRatioModelBlend"
PLATFORMS = (CAR.HONDA_CLARITY, *OWN_GEOMETRY)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_atm_uses_platform_startup_geometry_for_every_image(platform):
  expected = 16.50 if platform == CAR.HONDA_CLARITY else OWN_GEOMETRY[platform].steer_ratio
  assert angle_eps_images(platform)
  for image in angle_eps_images(platform):
    cp = car.CarParams.new_message(brand="honda", carFingerprint=str(platform), steerRatio=platform.config.specs.steerRatio,
                                   carFw=[{"ecu": "eps", "fwVersion": image}])
    sp = NS(flags=int(HondaFlagsSP.EPS_ANGLE_PTM), safetyParam=0)
    apply_angle_mode(cp, sp, True)
    assert cp.steerRatio == pytest.approx(expected)
    assert stock_steer_ratio_selection(cp).effective_mode == SteerRatioMode.ATM
    for saved in (None, 0, 1, 2, 3, 4, b"invalid"):
      prefs = {MODE: saved, BLEND: True, "NrdrSteerRatioHybrid": True, "NrdrSteerRatioManualCenter": 11.2}
      selected = resolve_steer_ratio_selection(cp, prefs, 21.0, ptm_baseline=True, ptm_testing=True)
      assert selected.effective_label == "ATM (Firmware)"
      assert selected.model_blend is selected.firmware_profile is selected.raw_profile is selected.hybrid is None
      for angle in (-300, -1, 0, 20, 180):
        assert selected.linearize_measured_angle(angle) == selected.physicalize_desired_angle(angle) == angle
        assert selected.ratio_at(angle, 19.8) == cp.steerRatio
      assert prefs[MODE] == saved and prefs[BLEND]


@pytest.mark.parametrize("brand,control", [("honda", "torque"), ("toyota", "angle")])
def test_no_atm_on_torque_or_other_angle_controllers(brand, control):
  cp = NS(brand=brand, carFingerprint="HONDA_CLARITY", steerRatio=16.5, steerControlType=control,
          carFw=[NS(ecu="eps", fwVersion=b"39990+TRW+A020")])
  assert resolve_steer_ratio_selection(cp, {MODE: 1}).ratio_at(150, 17.2) == 17.2
  assert resolve_steer_ratio_selection(cp, {MODE: 4}).effective_mode != SteerRatioMode.ATM


def test_native_source_selection_locked_only_in_atm():
  p = _Params()
  p.values.update({"NrdrLateralController": 1, "IsOffroad": True, MODE: 3, BLEND: True})
  cls = _load_class(ROOT / "openpilot/nrdr/ui/settings/steer_ratio_tuning.py", "SteerRatioTuningLayout", p, methods={"_select_source"})
  ns = cls._select_source.__globals__
  ns["ui_state"].CP = NS(brand="honda", steerControlType="angle")
  ns["ui_state"].CP_SP = None
  ns["ui_state"].is_offroad = lambda: True
  ns["tuning_write_allowed"] = tuning_write_allowed
  cls._select_source(1)
  assert not p.writes
  assert not tuning_write_allowed(p, BLEND, CP=ns["ui_state"].CP)
  ns["ui_state"].CP.steerControlType = "torque"
  cls._select_source(1)
  assert p.values["NrdrSteerRatioMode"] == 1
  assert p.values["NrdrSteerRatioModelBlend"] is False


def test_remote_source_selection_locked_only_in_atm():
  from openpilot.nrdr.tests.test_handcrafted_request_routing import TestHandcraftedRequestRouting as _RoutingHarness
  harness = _RoutingHarness()
  harness.setUp()
  harness.namespace["_vehicle_tuning_capabilities"].return_value = {
    "nrdr_honda_tuning_available": True, "nrdr_angle_controller_available": True,
  }
  values = {"IsOffroad": True, "NrdrLateralController": 1, MODE: 3, BLEND: True}
  harness.params.get.side_effect = lambda k, **_: values.get(k)
  for key, value in ((MODE, b"1"), (MODE, b"3"), (MODE, b"4"), (BLEND, b"1")):
    with pytest.raises(ValueError, match="ATM"):
      harness.save_params({key: harness._encode(value)})
  harness.params.put.assert_not_called()
  harness.params.put_bool.assert_not_called()
  harness.generic_write.assert_not_called()
  harness.namespace["_vehicle_tuning_capabilities"].return_value["nrdr_angle_controller_available"] = False
  harness.save_params({"NrdrSteerRatioMode": harness._encode(b"1")})
  harness.params.put_bool.assert_any_call("NrdrSteerRatioModelBlend", False, block=True)
  harness.params.put.assert_any_call("NrdrSteerRatioMode", 1, block=True)


@pytest.mark.parametrize("caps,atm", [
  ({"nrdr_angle_controller_available": True}, True),
  ({"nrdr_honda_tuning_available": True, "steer_control_type": "angle"}, True),
  ({"nrdr_honda_tuning_available": True, "steer_control_type": "torque"}, False),
  ({"nrdr_honda_tuning_available": False, "steer_control_type": "angle"}, False),
])
def test_sunnylink_ratio_menu_and_reads_match_without_changing_preferences(caps, atm):
  p = MemoryParams({MODE: 1, BLEND: 1})
  deps = {"generate_schema": lambda: json.loads((ROOT / "openpilot/sunnypilot/sunnylink/settings_ui.json").read_text()),
          "generate_capabilities": lambda: caps, "CAPABILITY_LABELS": {}, "CAR_CAPABILITY_FIELDS": [],
          "params": NS(get_bool=lambda _: False), "DEFAULT_MODEL": "", "DEFAULT_BIG_MODEL": "",
          "Params": lambda: p, "ParamKeyType": ParamType, "json": json, "gzip": gzip, "base64": base64,
          "_vehicle_tuning_capabilities": lambda: caps, "get_param_as_byte": lambda k: str(p.get(k)).encode()}
  metadata = load_function(RPC, "getParamsMetadata", deps)()
  schema = json.loads(gzip.decompress(base64.b64decode(metadata)))
  menu, = [m for panel in schema["panels"] for group in [panel, *panel.get("sections", [])]
           for m in group.get("sub_panels", []) if m["id"] == "nrdr_steer_ratio_tuning"]
  assert menu["trigger_key"] == ""
  assert [i["key"] for i in menu["items"]] == ([MODE] if atm else [MODE, BLEND])
  item = menu["items"][0]
  if atm:
    assert item["options"] == [{"value": 4, "label": "ATM (Firmware)"}]
    assert {"type": "not", "condition": {"type": "param", "key": "NrdrLateralController", "equals": 3}} in item["enablement"]
    assert {"type": "not", "condition": {"type": "capability", "field": "steer_control_type", "equals": "angle"}} in item["enablement"]
    assert "PTM" not in str(item)
  else:
    assert [o["value"] for o in item["options"]] == [3, 1]
  read = load_function(RPC, "getParams", deps)
  for compressed in (False, True):
    for key in (MODE, BLEND):
      raw = base64.b64decode(read([key], compressed)[key])
      expected = {MODE: b"4", BLEND: b"0"}[key] if atm else b"1"
      assert (gzip.decompress(raw) if compressed else raw) == expected
  assert p.values == {MODE: 1, BLEND: 1}
