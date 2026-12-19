"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

Per-bug regression tests for the Raylib-vs-schema parity audit. Each test
isolates one of the gating bugs that the design-overhaul branch fixes so a
future regression is loud and obvious. These tests are intentionally narrow
and additive — they do not replace the broader test_settings_schema.py.
"""
from __future__ import annotations

import ast
import importlib
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

from openpilot.common.parameterized import parameterized


# Schema generation only needs capability field declarations. Avoid loading the
# Linux-only hardware/IPC extensions when these source regressions run on Windows.
if sys.platform == "win32":
  hardware_module = ModuleType("openpilot.common.hardware")
  hardware_module.PC = True
  hardware_module.HARDWARE = SimpleNamespace(get_device_type=lambda: "pc")
  sys.modules.setdefault("openpilot.common.hardware", hardware_module)
  hardware_hw_module = ModuleType("openpilot.common.hardware.hw")
  hardware_hw_module.Paths = SimpleNamespace(persist_root=lambda: "")
  sys.modules.setdefault("openpilot.common.hardware.hw", hardware_hw_module)

  params_module = ModuleType("openpilot.common.params")
  params_module.Params = type("Params", (), {
    "get": lambda _self, _key, **_kwargs: None,
    "get_bool": lambda _self, _key: False,
  })
  params_module.UnknownKeyName = type("UnknownKeyName", (Exception,), {})
  sys.modules.setdefault("openpilot.common.params", params_module)

  swaglog_module = ModuleType("openpilot.common.swaglog")
  swaglog_module.cloudlog = SimpleNamespace(
    exception=lambda *_args, **_kwargs: None,
    warning=lambda *_args, **_kwargs: None,
  )
  sys.modules.setdefault("openpilot.common.swaglog", swaglog_module)

  messaging_module = ModuleType("openpilot.cereal.messaging")
  messaging_module.SubMaster = object
  sys.modules.setdefault("openpilot.cereal.messaging", messaging_module)

from openpilot.sunnypilot.sunnylink.tools.generate_settings_schema import (
  DEFINITION_PATH,
  TORQUE_VERSIONS_PATH,
  _build_torque_options,
  _load_torque_versions,
  generate_schema,
)
from openpilot.common.test import OpenpilotTestCase


SCHEMA_VALIDATOR_PATH = os.path.join(os.path.dirname(DEFINITION_PATH), "settings_ui.schema.json")


def _fold_static_string(node: ast.AST) -> str:
  if isinstance(node, ast.Constant) and isinstance(node.value, str):
    return node.value
  if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
    return _fold_static_string(node.left) + _fold_static_string(node.right)
  raise AssertionError(f"expected a static string expression, got {ast.dump(node)}")


def _walk_items(schema: dict[str, Any]):
  """Yield every item dict from the schema."""
  def _yield(item: dict[str, Any]):
    yield item
    for sub in item.get("sub_items", []):
      yield from _yield(sub)

  for panel in schema.get("panels", []):
    for section in panel.get("sections", []):
      for item in section.get("items", []):
        yield from _yield(item)
      for sp in section.get("sub_panels", []):
        for item in sp.get("items", []):
          yield from _yield(item)
    for item in panel.get("items", []):
      yield from _yield(item)
    for sp in panel.get("sub_panels", []):
      for item in sp.get("items", []):
        yield from _yield(item)
  for brand in schema.get("vehicle_settings", {}).values():
    items = brand.get("items", []) if isinstance(brand, dict) else brand
    for item in items:
      yield from _yield(item)


def _find_item(schema: dict[str, Any], key: str) -> dict[str, Any] | None:
  for item in _walk_items(schema):
    if item.get("key") == key:
      return item
  return None


def _find_section(schema: dict[str, Any], panel_id: str, section_id: str) -> dict[str, Any] | None:
  for panel in schema.get("panels", []):
    if panel.get("id") != panel_id:
      continue
    for section in panel.get("sections", []):
      if section.get("id") == section_id:
        return section
  return None


def _flatten_rule_types(rules: list[dict[str, Any]] | None) -> set[str]:
  out: set[str] = set()

  def _walk(rule: dict[str, Any]) -> None:
    out.add(rule.get("type", ""))
    if rule.get("type") == "not" and "condition" in rule:
      _walk(rule["condition"])
    elif rule.get("type") in ("any", "all"):
      for c in rule.get("conditions", []):
        _walk(c)

  for rule in rules or []:
    _walk(rule)
  return out


def _references_capability_field(rules: list[dict[str, Any]] | None, field: str) -> bool:
  found = False

  def _walk(rule: dict[str, Any]) -> None:
    nonlocal found
    if rule.get("type") == "capability" and rule.get("field") == field:
      found = True
    elif rule.get("type") == "not" and "condition" in rule:
      _walk(rule["condition"])
    elif rule.get("type") in ("any", "all"):
      for c in rule.get("conditions", []):
        _walk(c)

  for rule in rules or []:
    _walk(rule)
  return found


def schema():
  return generate_schema()


class TestMadsBrandGates(OpenpilotTestCase):
  def test_mads_main_cruise_has_brand_gate(self, schema):
    """MadsMainCruiseAllowed must gate on brand and tesla_has_vehicle_bus."""
    item = _find_item(schema, "MadsMainCruiseAllowed")
    assert item is not None
    assert _references_capability_field(item.get("enablement"), "brand")
    assert _references_capability_field(item.get("enablement"), "tesla_has_vehicle_bus")

  def test_mads_unified_engagement_has_brand_gate(self, schema):
    """MadsUnifiedEngagementMode must mirror MadsMainCruiseAllowed brand-gate."""
    item = _find_item(schema, "MadsUnifiedEngagementMode")
    assert item is not None
    assert _references_capability_field(item.get("enablement"), "brand")
    assert _references_capability_field(item.get("enablement"), "tesla_has_vehicle_bus")


class TestTestManeuversSection(OpenpilotTestCase):
  def test_lateral_maneuver_mode_in_test_maneuvers(self, schema):
    section = _find_section(schema, "developer", "test_maneuvers")
    assert section is not None, "developer.test_maneuvers section missing"
    keys = {item["key"] for item in section.get("items", [])}
    assert "LateralManeuverMode" in keys
    assert "LongitudinalManeuverMode" in keys
    lateral = _find_item(schema, "LateralManeuverMode")
    assert {"type": "capability", "field": "torque_allowed", "equals": True} in lateral["enablement"]

  def test_test_maneuvers_section_requires_attestation(self, schema):
    section = _find_section(schema, "developer", "test_maneuvers")
    assert section is not None
    assert section.get("attestation_required") is True

  def test_test_maneuvers_section_visibility_gate(self, schema):
    section = _find_section(schema, "developer", "test_maneuvers")
    assert section is not None
    visibility = section.get("visibility")
    assert visibility, "test_maneuvers must have visibility gate"
    vis_refs = json.dumps(visibility)
    assert "is_development" in vis_refs
    assert "is_sp_release" in vis_refs
    enablement = section.get("enablement") or []
    enable_refs = json.dumps(enablement)
    assert "ShowAdvancedControls" in enable_refs, \
      "test_maneuvers must gate ShowAdvancedControls via enablement"


class TestValidator(OpenpilotTestCase):
  def test_validator_accepts_real_json(self):
    """settings_ui.json validates against settings_ui.schema.json."""
    try:
      jsonschema = importlib.import_module("jsonschema")
    except ImportError:
      self.skipTest("jsonschema not installed")
    with open(DEFINITION_PATH) as f:
      data = json.load(f)
    with open(SCHEMA_VALIDATOR_PATH) as f:
      validator = json.load(f)
    jsonschema.validate(instance=data, schema=validator)


class TestTorqueOptionGeneration(OpenpilotTestCase):
  def test_torque_versions_match_generated_options(self, schema):
    versions = _load_torque_versions()
    assert versions, "latcontrol_torque_versions.json must have at least one version"
    expected = _build_torque_options(versions)
    item = _find_item(schema, "TorqueControlTune")
    if item is None:
      # Global controller knobs stay hidden; NNLC is retired and the
      # Clarity selector exposes only the supported PIF/Yaw paths.
      assert _find_item(schema, "EnforceTorqueControl") is None
      assert _find_item(schema, "NrdrNnlcEnabled") is None
      assert _find_item(schema, "NrdrLateralController") is not None
      return
    assert item.get("options") == expected

  def test_torque_versions_path_resolves(self):
    assert os.path.exists(TORQUE_VERSIONS_PATH), (
      f"latcontrol_torque_versions.json not found at {TORQUE_VERSIONS_PATH}"
    )


class TestReleaseBranchGates(OpenpilotTestCase):
  @parameterized.expand([
    "EnableGithubRunner",
    "QuickBootToggle",
  ], names=["key"])
  def test_sp_dev_items_gate_on_is_sp_release(self, schema, key):
    """sunnypilot dev items must hide on sunnypilot release branches (is_sp_release gate)."""
    item = _find_item(schema, key)
    assert item is not None, f"{key} not found in schema"
    rules = (item.get("visibility") or []) + (item.get("enablement") or [])
    assert _references_capability_field(rules, "is_sp_release"), f"{key} missing is_sp_release gate"


class TestSpuriousOffroadGatesDropped(OpenpilotTestCase):
  def test_disengage_on_accelerator_has_no_offroad_only(self, schema):
    item = _find_item(schema, "DisengageOnAccelerator")
    assert item is not None
    assert "offroad_only" not in _flatten_rule_types(item.get("enablement"))

  def test_dynamic_experimental_is_retired(self, schema):
    item = _find_item(schema, "DynamicExperimentalControl")
    assert item is None


class TestDevicePowerPolicy(OpenpilotTestCase):
  def test_prevent_shutdown_is_offroad_only_in_steering_nrdr(self, schema):
    section = _find_section(schema, "steering", "nrdr")
    assert section is not None
    keys = [item["key"] for item in section["items"]]
    prevent_index = keys.index("DisablePowerDown")
    assert "MaxTimeOffroad" not in keys
    device = _find_section(schema, "device", "general")
    assert "MaxTimeOffroad" in [item["key"] for item in device["items"]]
    assert "DisablePowerDown" not in [item["key"] for item in device["items"]]

    prevent = section["items"][prevent_index]
    assert prevent["widget"] == "toggle"
    assert prevent["title"] == "Prevent Automatic Shutdown"
    assert "offroad_only" in _flatten_rule_types(prevent.get("enablement"))

  def test_power_policy_copy_matches_native_ui(self, schema):
    prevent = _find_item(schema, "DisablePowerDown")
    assert prevent is not None
    sunnylink_copy = f"{prevent.get('title', '')} {prevent.get('description', '')} {prevent.get('details', '')}".lower()
    repo_root = Path(__file__).parents[4]
    canonical_copy = (repo_root / "openpilot" / "nrdr" / "ui" / "settings" /
                      "device_power.py").read_text(encoding="utf-8").lower()

    for phrase in (
      "prevent automatic shutdown",
      "automatic offroad shutdowns",
      "max time offroad timer",
      "low-voltage and estimated-battery safeguards",
      "drain the vehicle battery",
      "60-second grace period",
      "manual power off still works",
    ):
      assert phrase in sunnylink_copy
      assert phrase in canonical_copy

    assert "return ui_state.is_offroad() and not ui_state.params.get_bool(nrdrparamkey.disable_power_down)" in canonical_copy
    assert "enabled=ui_state.is_offroad" in canonical_copy
    assert "nrdrparamkey.disable_power_down" in canonical_copy
    assert "prevent automatic\\nshutdown" in canonical_copy
    assert "battery drain" in canonical_copy
    assert "ui_state.is_offroad" in canonical_copy

  def test_offroad_timer_is_subordinate_and_not_mislabeled(self, schema):
    timer = _find_item(schema, "MaxTimeOffroad")
    assert timer is not None
    assert timer["options"][0] == {"value": 0, "label": "No Time Limit"}
    assert "Always On" not in json.dumps(timer)
    assert "offroad_only" in _flatten_rule_types(timer.get("enablement"))
    assert {"type": "param", "key": "DisablePowerDown", "equals": False} in timer["enablement"]

    timer_copy = f"{timer.get('description', '')} {timer.get('details', '')}".lower()
    assert "applies only when prevent automatic shutdown is disabled" in timer_copy
    assert "battery safeguards may shut the device down sooner" in timer_copy


class TestNrdrLongitudinalOptions(OpenpilotTestCase):
  PERSONALITY_SCALE_KEYS = (
    "LongPidTuneScaleAggressive",
    "LongPidTuneScaleStandard",
    "LongPidTuneScaleRelaxed",
    "LongPidTuneScaleEcon",
  )

  @parameterized.expand([
    ("NrdrHondaFullBrakeAuthority", "toggle"),
    ("NrdrRoenAccelerationLimits", "toggle"),
  ], names=["key", "widget"])
  def test_options_are_locked_by_saved_or_active_mvl(self, schema, key, widget):
    item = _find_item(schema, key)
    assert item is not None
    assert item.get("widget") == widget
    rules = json.dumps((item.get("visibility") or []) + (item.get("enablement") or []))
    assert "HondaLiveLearningGas" in rules
    assert "nrdr_mvl_longitudinal_active" in rules

  def test_retired_settings_are_not_exposed(self, schema):
    assert _find_item(schema, "NrdrCruiseOverspeedAllowance") is None
    assert _find_item(schema, "NrdrExperimentalEngineBraking") is None

  def test_longitudinal_default_descriptions(self, schema):
    roen = _find_item(schema, "NrdrRoenAccelerationLimits")
    live_gas = _find_item(schema, "HondaLiveLearningGas")
    assert "Disabled by default" in roen.get("details", "")
    assert _find_item(schema, "NrdrPersonalityAccelProfiles") is None
    assert "new Honda setups default ON" in live_gas.get("details", "")
    assert "Existing OFF choices are preserved" in live_gas.get("details", "")
    assert "Only Econ" in live_gas["description"]
    assert "needs_onroad_cycle" not in live_gas

  def test_honda_bosch_a_radar_scope_is_explicit(self, schema):
    radar = _find_item(schema, "HondaBoschARadar")
    assert radar is not None
    copy = f"{radar.get('description', '')} {radar.get('details', '')}".lower()
    assert "stock cruise or alpha long" in copy
    assert "feed openpilot's lead tracking" in copy
    assert "factory honda aeb/cmbs remains unavailable" in copy

  @parameterized.expand(PERSONALITY_SCALE_KEYS, names=["key"])
  def test_personality_pid_scale_range(self, schema, key):
    item = _find_item(schema, key)
    assert item is not None
    assert item.get("widget") == "option"
    assert (item.get("min"), item.get("max"), item.get("step"), item.get("unit")) == (0, 500, 5, "%")

  def test_longitudinal_panel_follows_toggle_then_option_order(self, schema):
    section = _find_section(schema, "steering", "nrdr")
    assert section is not None
    panel = next(sub_panel for sub_panel in section.get("sub_panels", []) if sub_panel.get("id") == "nrdr_longitudinal")
    items = panel.get("items", [])
    keys = [item["key"] for item in items]
    widgets = [item["widget"] for item in items]
    toggle_indices = [i for i, widget in enumerate(widgets) if widget == "toggle"]
    option_indices = [i for i, widget in enumerate(widgets) if widget == "option"]
    scale_indices = [keys.index(key) for key in self.PERSONALITY_SCALE_KEYS]

    assert keys[0] == "HondaLiveLearningGas"
    assert set(widgets) == {"toggle", "option", "info", "multiple_button"}
    assert max(toggle_indices) < min(option_indices)
    assert scale_indices == list(range(scale_indices[0], scale_indices[0] + len(self.PERSONALITY_SCALE_KEYS)))
    assert [keys[index] for index in scale_indices] == list(self.PERSONALITY_SCALE_KEYS)

  @parameterized.expand(
    tuple(zip(PERSONALITY_SCALE_KEYS, (100, 100, 100, 100), strict=True)),
    names=["key", "default"],
  )
  def test_personality_pid_scale_describes_default(self, schema, key, default):
    item = _find_item(schema, key)
    assert item is not None
    assert f"Defaults to {default}%" in item.get("details", "")


class TestControllerCleanup(OpenpilotTestCase):
  @parameterized.expand([
    "NrdrInterpolatedTorquePifBlend", "NrdrInterpolatedTorqueShare",
    "NrdrInterpolatedTorqueLatAccelFactor", "NrdrInterpolatedTorqueFriction",
    "NrdrInterpolatedTorqueFrictionStandard", "NrdrInterpolatedTorqueFrictionHighway",
    "NrdrStarPilotPid", "NrdrNnlcEnabled", "NrdrNnlcActivationSpeed",
    "NrdrNnlcKpGain", "NrdrNnlcKfGain", "NrdrNnlcKiGain",
    "NeuralNetworkLateralControl", "NrdrLatRateDamping", "NrdrLatRateDampingFadeSpeed",
    "NrdrIncreaseOverrideTolerance", "NrdrPtmTimingRestoration",
  ], names=["key"])
  def test_retired_controls_are_not_exposed(self, schema, key):
    assert _find_item(schema, key) is None

  def test_controller_stiction_and_optimized_lane_changes_lead_dungeon(self, schema):
    section = _find_section(schema, "steering", "nrdr")
    panel = next(p for p in section["sub_panels"] if p["id"] == "nrdr_pidf_ground")
    assert [item["key"] for item in panel["items"][:5]] == [
      "NrdrLateralController", "HondaEpsAngleRateLimit", "NrdrOptimizedLaneChanges", "NrdrLatStiction", "NrdrDeviceYawCorrection",
    ]
    controller = panel["items"][0]
    assert [(o["value"], o["label"]) for o in controller["options"]] == [
      (0, "PIF Control"), (1, "PTM Controller"), (2, "PTM Testing"), (3, "Angle Controller"),
    ]
    assert "experimental and starts with the same PTM Timing Off behavior; no new tuning is deployed" in controller["description"]
    assert "exact modified steering firmware build" in controller["details"]
    assert "Older builds with the same version name are incompatible" in controller["details"]
    assert "Change while parked. Applies next drive." in controller["details"]
    assert "offroad_only" in _flatten_rule_types(controller["enablement"])
    assert _references_capability_field(controller["options"][1]["enablement"], "nrdr_yaw_controller_available")
    assert controller["options"][2]["enablement"] == controller["options"][1]["enablement"]
    correction = panel["items"][5]
    assert correction["title"] == "Use Device Yaw Correction" and correction["widget"] == "toggle"
    assert _references_capability_field(correction["enablement"], "nrdr_interpolated_torque_pif_blend_available")
    optimized = panel["items"][3]
    assert optimized["widget"] == "toggle"
    assert "Off keeps the normal steering tune" in optimized["description"]

  @parameterized.expand(["LowSpeed", "Standard", "Highway"], names=["band"])
  def test_each_speed_band_is_ordered_pidf(self, schema, band):
    section = _find_section(schema, "steering", "nrdr")
    panel = next(p for p in section["sub_panels"] if p["id"] == "nrdr_pidf_ground")
    keys = [item["key"] for item in panel["items"]]
    start = keys.index("LatPScale" + band)
    assert keys[start:start + 4] == ["LatPScale" + band, "LatIScale" + band, "NrdrLatRateDamping" + band, "LatFScale" + band]
    damping = _find_item(schema, "NrdrLatRateDamping" + band)
    assert (damping["min"], damping["max"], damping["step"], damping["unit"]) == (0, 300, 5, "%")


class TestNrdrSteerRatioMode(OpenpilotTestCase):
  SUGGESTED_LOCKED_KEYS = (
    "LatPScaleLowSpeed", "LatIScaleLowSpeed", "LatFScaleLowSpeed",
    "LatPScaleStandard", "LatIScaleStandard", "LatFScaleStandard",
    "LatPScaleHighway", "LatIScaleHighway", "LatFScaleHighway",
    "NrdrLatRateDampingLowSpeed", "NrdrLatRateDampingStandard", "NrdrLatRateDampingHighway",
    "HondaCenterScale", "HondaCenterBoostThreshold", "HondaCenterBoostMinSpeed",
    "NrdrLatStiction", "NrdrOptimizedLaneChanges", "NrdrDeviceYawCorrection",
    "NrdrDriverOverrideThreshold", "NrdrOverrideThresholdCenterBoost",
    "HondaDriverAssistDuringOverride", "HondaOverrideFadeDownSecs", "HondaOverrideFadeUpSecs", "HondaOverrideTorqueScale",
    "HondaTorqueLowPassFilter", "HondaLpfTauLowSpeed", "HondaLpfTauStandard", "HondaLpfTauHighway",
    "HondaSteerDeltaLimiter", "HondaSteerDeltaUp", "HondaSteerDeltaDown",
    "LagdToggle", "LagdToggleDelay",
    "NrdrSteerRatioHybrid", "NrdrSteerRatioMode", "NrdrSteerRatioBlendStart",
    "NrdrSteerRatioSourceB", "NrdrSteerRatioManualCenter", "NrdrSteerRatioManualFinal",
    "LaneGuidanceMode", "LaneCenteringMinSpeed", "LaneCenteringPauseOnSignal",
    "LaneCenterOffset", "LaneCenteringStrength", "LaneCenteringE2EAuthority",
  )

  def test_suggested_settings_is_first_and_documents_preserve_on_unlock(self, schema):
    section = _find_section(schema, "steering", "nrdr")
    assert section is not None
    item = section["items"][0]
    assert item["key"] == "NrdrSuggestedSettings"
    assert item["widget"] == "toggle"
    assert item["title"] == "Apply Suggested Settings"
    assert "offroad_only" in _flatten_rule_types(item.get("enablement"))
    assert _references_capability_field(item.get("visibility"), "has_handcrafted_lateral_profile")
    assert item["description"] == (
      "Last Road Tested: October 1, 2026, with PopV2 Model. Your mileage may vary. "
      + "Turning back to OFF will preserve these settings and unlock tuning menus."
    )
    assert "details" not in item

  @parameterized.expand(SUGGESTED_LOCKED_KEYS, names=["key"])
  def test_suggested_and_pending_application_lock_owned_controls(self, schema, key):
    item = _find_item(schema, key)
    assert item is not None
    rules = json.dumps(item.get("enablement") or [])
    assert "NrdrSuggestedSettings" in rules
    assert "NrdrHandcraftedLateralTune" in rules

  @parameterized.expand([
    "NrdrLearnSteerRatio", "NrdrLegacyDualBpSteerRatio", "NrdrLaneChangeEndpointSteerRatio",
    "NrdrSteerRatioCenterClarity", "NrdrSteerRatioOuterClarity",
    "NrdrSteerRatioCenterCivic", "NrdrSteerRatioOuterCivic",
    "NrdrSteerRatioCenterAccord", "NrdrSteerRatioOuterAccord",
    "NrdrSteerRatioCenterCrv5g", "NrdrSteerRatioOuterCrv5g",
    "NrdrSteerRatioCenterInsight", "NrdrSteerRatioOuterInsight",
  ], names=["key"])
  def test_legacy_steer_ratio_controls_are_not_exposed(self, schema, key):
    assert _find_item(schema, key) is None

  def test_atomic_mode_and_manual_pair_are_grouped(self, schema):
    section = _find_section(schema, "steering", "nrdr")
    panel = next(sub_panel for sub_panel in section["sub_panels"] if sub_panel["id"] == "nrdr_steer_ratio_tuning")
    assert panel["label"] == "Steer Ratio Tuning"
    assert [item["key"] for item in panel["items"]] == [
      "NrdrSteerRatioHybrid", "NrdrSteerRatioMode", "NrdrSteerRatioBlendStart", "NrdrSteerRatioSourceB",
      "NrdrSteerRatioManualCenter", "NrdrSteerRatioManualFinal",
    ]

  def test_mode_selector_has_all_four_sources_and_availability_guards(self, schema):
    item = _find_item(schema, "NrdrSteerRatioMode")
    assert item["widget"] == "multiple_button"
    assert [(option["value"], option["label"]) for option in item["options"]] == [
      (0, "Manual"), (1, "Comma Learner"), (2, "nrdr Measured Curve"), (3, "Firmware"),
    ]
    assert "offroad_only" not in json.dumps(item.get("enablement") or [])
    assert "one live snapshot" in item["details"]
    assert "0.5-second cycle" in item["details"]
    assert "does not prove Sunnylink delivery or active-controller consumption" in item["details"]
    assert "does not learn while you drive" in item["details"]
    assert "provisional v0" in item["details"]
    assert "unmeasured estimate" in item["details"]
    assert "nrdr_raw_steer_ratio_available" in json.dumps(item["options"][2]["enablement"])
    assert "nrdr_firmware_steer_ratio_available" in json.dumps(item["options"][3]["enablement"])

  @parameterized.expand([
    ("NrdrSteerRatioManualCenter", "Manual Override On-Center Ratio", 15.38),
    ("NrdrSteerRatioManualFinal", "Manual Override Final Ratio", 10.93),
  ], names=["key", "title", "default"])
  def test_manual_controls_are_onroad_editable_in_manual_mode(self, schema, key, title, default):
    item = _find_item(schema, key)
    assert item["title"] == title
    assert (item["min"], item["max"], item["step"]) == (8.0, 25.0, 0.01)
    assert f"Default {default:.2f}" in item["description"]
    rules = json.dumps(item["enablement"])
    assert "offroad_only" not in rules
    assert "NrdrSteerRatioMode" in rules and '"equals": 0' in rules
    assert "nrdr_manual_steer_ratio_available" in rules
    assert "NrdrSuggestedSettings" in rules
    assert "NrdrHandcraftedLateralTune" in rules


class TestLiveLaneCentering(OpenpilotTestCase):
  @parameterized.expand([
    "LaneGuidanceMode", "LaneCenteringMinSpeed", "LaneCenteringPauseOnSignal",
    "LaneCenterOffset", "LaneCenteringStrength", "LaneCenteringE2EAuthority",
  ], names=["key"])
  def test_live_edits_preserve_only_feature_dependency(self, schema, key):
    item = _find_item(schema, key)
    assert item is not None
    rules = item.get("enablement")
    assert "offroad_only" not in _flatten_rule_types(rules)
    assert "not_engaged" not in _flatten_rule_types(rules)
    if key != "LaneGuidanceMode":
      assert "LaneGuidanceMode" in json.dumps(rules)
      assert '"equals": 1' in json.dumps(rules)

  def test_lane_guidance_selector_is_mutually_exclusive_and_gates_sunny(self, schema):
    assert _find_item(schema, "Blendful") is None
    item = _find_item(schema, "LaneGuidanceMode")
    assert item["widget"] == "multiple_button"
    assert [(option["value"], option["label"]) for option in item["options"]] == [
      (0, "Off"), (2, "Blendful"), (1, "Star"),
    ]
    assert "custom_model_active" in json.dumps(item["options"][1]["enablement"])


class TestNotEngagedReplacement(OpenpilotTestCase):
  @parameterized.expand([
    "AlphaLongitudinalEnabled",
    "ToyotaEnforceStockLongitudinal",
    "ToyotaStopAndGoHack",
    "ToyotaEnhancedBsm",
    "ToyotaTSS2Smooth",
  ], names=["key"])
  def test_offroad_only_replaced_with_not_engaged(self, schema, key):
    """These items should use not_engaged, not offroad_only."""
    item = _find_item(schema, key)
    assert item is not None, f"{key} not found"
    rule_types = _flatten_rule_types(item.get("enablement"))
    assert "offroad_only" not in rule_types, f"{key} still uses offroad_only"
    assert "not_engaged" in rule_types, f"{key} missing not_engaged"
