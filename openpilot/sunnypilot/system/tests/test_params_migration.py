"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.sunnypilot.system.params_migration import (
  TORQUE_CONTROL_TUNE_MIGRATION_VERSION, _migrate_lane_guidance_mode, _migrate_model_bundle_slots, _migrate_torque_control_tune,
)


class TestModelBundleSlotMigration(OpenpilotTestCase):
  """Pre-split, a chestnut user's big-model selection lived in the single ActiveBundle.
  The migration seeds both slots; per-source validation later drops whichever does not
  match its own manifest."""

  def test_seeds_chestnut_slot_from_active_bundle(self):
    params = Params()
    bundle = {"ref": "big", "minimumSelectorVersion": 18}
    params.put("ModelManager_ActiveBundle", bundle, block=True)
    _migrate_model_bundle_slots(params)
    assert params.get("ModelManager_ActiveBundleChestnut") == bundle
    assert params.get("ModelManager_ActiveBundle") == bundle

  def test_noop_when_chestnut_slot_already_set(self):
    params = Params()
    params.put("ModelManager_ActiveBundle", {"ref": "small"}, block=True)
    params.put("ModelManager_ActiveBundleChestnut", {"ref": "big"}, block=True)
    _migrate_model_bundle_slots(params)
    assert params.get("ModelManager_ActiveBundleChestnut") == {"ref": "big"}

  def test_legacy_usbgpu_slot_takes_priority(self):
    params = Params()
    params.put("ModelManager_ActiveBundle", {"ref": "small"}, block=True)
    params.put("ModelManager_ActiveBundleUSBGPU", {"ref": "legacy-big"}, block=True)
    _migrate_model_bundle_slots(params)
    assert params.get("ModelManager_ActiveBundleChestnut") == {"ref": "legacy-big"}

  def test_noop_when_no_selection(self):
    params = Params()
    _migrate_model_bundle_slots(params)
    assert params.get("ModelManager_ActiveBundleChestnut") is None


class TestLaneGuidanceModeMigration(OpenpilotTestCase):
  def setup_method(self):
    self.params = Params()
    self.params.remove("LaneGuidanceMode")
    self.params.put_bool("LaneCentering", False, block=True)

  def test_legacy_lane_centering_becomes_nrdr_mode(self):
    self.params.put_bool("LaneCentering", True, block=True)
    _migrate_lane_guidance_mode(self.params)
    assert self.params.get("LaneGuidanceMode") == 1

  def test_disabled_legacy_setting_becomes_model_only(self):
    _migrate_lane_guidance_mode(self.params)
    assert self.params.get("LaneGuidanceMode") == 0

  def test_existing_mode_is_preserved(self):
    self.params.put("LaneGuidanceMode", 2, block=True)
    self.params.put_bool("LaneCentering", True, block=True)
    _migrate_lane_guidance_mode(self.params)
    assert self.params.get("LaneGuidanceMode") == 2
    assert self.params.get_bool("LaneCentering") is False

  def test_invalid_existing_mode_fails_closed(self):
    self.params.put("LaneGuidanceMode", 99, block=True)
    self.params.put_bool("LaneCentering", True, block=True)
    _migrate_lane_guidance_mode(self.params)
    assert self.params.get("LaneGuidanceMode") == 0
    assert self.params.get_bool("LaneCentering") is False


class TestTorqueControlTuneMigration(OpenpilotTestCase):
  def test_clears_seeded_v0(self):
    params = Params()
    params.put("TorqueControlTune", 0.0, block=True)
    _migrate_torque_control_tune(params)
    assert params.get("TorqueControlTune") is None
    assert params.get("TorqueControlTuneMigrated") == TORQUE_CONTROL_TUNE_MIGRATION_VERSION

  def test_keeps_v0_with_enforce_torque(self):
    params = Params()
    params.put_bool("EnforceTorqueControl", True, block=True)
    params.put("TorqueControlTune", 0.0, block=True)
    _migrate_torque_control_tune(params)
    assert params.get("TorqueControlTune") == 0.0
    assert params.get("TorqueControlTuneMigrated") == TORQUE_CONTROL_TUNE_MIGRATION_VERSION

  def test_keeps_v1(self):
    params = Params()
    params.put("TorqueControlTune", 1.0, block=True)
    _migrate_torque_control_tune(params)
    assert params.get("TorqueControlTune") == 1.0

  def test_keeps_v0_from_nrdr_torque_profiles(self):
    params = Params()
    for key, value in (("NrdrVehicleDefaultsApplied", {"HONDA_CLARITY": 1}), ("NrdrSuggestedSettings", True),
                       ("NrdrCarHandcraftedInfo", "Last applied: Suggested PTM settings")):
      params.remove("TorqueControlTuneMigrated")
      params.put(key, value, block=True)
      params.put("TorqueControlTune", 0.0, block=True)
      _migrate_torque_control_tune(params)
      assert params.get("TorqueControlTune") == 0.0
      assert params.get("TorqueControlTuneMigrated") == TORQUE_CONTROL_TUNE_MIGRATION_VERSION
      params.remove(key)

  def test_v0_chosen_after_migration_stays(self):
    params = Params()
    _migrate_torque_control_tune(params)
    params.put("TorqueControlTune", 0.0, block=True)
    _migrate_torque_control_tune(params)
    assert params.get("TorqueControlTune") == 0.0
