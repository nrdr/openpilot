from types import SimpleNamespace as NS

from openpilot.nrdr.params.tuning_policy import tuning_write_allowed
from openpilot.nrdr.features.lateral.steer_ratio_tuning import resolve_steer_ratio_selection, SteerRatioMode
from openpilot.nrdr.tests.test_custom_audio_visuals_ui import _load_class, _Params, ROOT


def test_angle_source_is_editable_and_learner_has_no_blend_or_table():
  p = {"NrdrLateralController": 3, "IsOffroad": True, "NrdrSteerRatioMode": 1, "NrdrSteerRatioModelBlend": True}
  assert tuning_write_allowed(p, "NrdrSteerRatioMode")
  assert not tuning_write_allowed(p, "NrdrSteerRatioModelBlend")
  cp = NS(brand="honda", carFingerprint="HONDA_CLARITY", steerRatio=18.5, steerControlType="angle",
          carFw=[NS(ecu="eps", fwVersion=b"39990+TRW+A020")])
  selected = resolve_steer_ratio_selection(cp, p)
  assert selected.effective_mode == SteerRatioMode.COMMA
  assert selected.model_blend is None and not selected.firmware_vgr_selected
  assert selected.linearize_measured_angle(150) == 150
  assert selected.physicalize_desired_angle(150) == 150
  assert selected.ratio_at(150, 17.2) == 17.2


def test_native_source_selection_clears_blend():
  p = _Params()
  p.values.update({"NrdrLateralController": 3, "IsOffroad": True, "NrdrSteerRatioModelBlend": True})
  cls = _load_class(ROOT / "openpilot/nrdr/ui/settings/steer_ratio_tuning.py", "SteerRatioTuningLayout", p, methods={"_select_source"})
  ns = cls._select_source.__globals__
  ns["ui_state"].CP = None
  ns["ui_state"].CP_SP = None
  ns["ui_state"].is_offroad = lambda: True
  ns["tuning_write_allowed"] = tuning_write_allowed
  cls._select_source(1)
  assert p.values["NrdrSteerRatioMode"] == 1
  assert p.values["NrdrSteerRatioModelBlend"] is False


def test_remote_source_selection_clears_blend():
  from openpilot.nrdr.tests.test_handcrafted_request_routing import TestHandcraftedRequestRouting as _RoutingHarness
  harness = _RoutingHarness()
  harness.setUp()
  harness.namespace["_vehicle_tuning_capabilities"].return_value = {
    "nrdr_honda_tuning_available": True, "nrdr_angle_controller_available": True,
  }
  values = {"IsOffroad": True, "NrdrLateralController": 3, "NrdrSteerRatioModelBlend": True}
  harness.params.get.side_effect = lambda k, **_: values.get(k)
  harness.save_params({"NrdrSteerRatioMode": harness._encode(b"1")})
  harness.params.put_bool.assert_any_call("NrdrSteerRatioModelBlend", False, block=True)
  harness.params.put.assert_any_call("NrdrSteerRatioMode", 1, block=True)
