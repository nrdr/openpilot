"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import base64
from copy import deepcopy
import gzip
import json
from pathlib import Path
from unittest.mock import patch

from openpilot.sunnypilot.sunnylink.athena import sunnylinkd
from openpilot.sunnypilot.sunnylink.tools.generate_settings_schema import DEFINITION_PATH
from openpilot.common.test import OpenpilotTestCase
from openpilot.nrdr.features.services.sunnylink import HONDA_TUNING_WRITE_KEYS, ONROAD_WRITE_BLOCKLIST, allow_param_write


def remote_value(value: str, *, compression: bool = False) -> str:
  raw = value.encode()
  if compression:
    raw = gzip.compress(raw)
  return base64.b64encode(raw).decode()


def test_metadata_preserves_standalone_and_setting_linked_menus():
  definition = json.loads(Path(DEFINITION_PATH).read_text(encoding="utf-8"))
  with patch.object(sunnylinkd, "generate_schema", return_value=deepcopy(definition)), \
       patch.object(sunnylinkd, "generate_capabilities", return_value={}), patch.object(sunnylinkd, "params") as params:
    params.get_bool.return_value = False
    wire = json.loads(gzip.decompress(base64.b64decode(sunnylinkd.getParamsMetadata())))

  standalone, linked = [], []
  for panel in definition["panels"]:
    for group in [panel, *panel.get("sections", [])]:
      keys = {item["key"] for item in group.get("items", [])}
      for menu in group.get("sub_panels", []):
        if menu["trigger_key"] is None:
          # The web UI renders menus with unmatched triggers separately, keyed by ID.
          assert "" not in keys
          standalone.append(menu["id"])
          menu["trigger_key"] = ""
        else:
          linked.append(menu["trigger_key"])

  assert "nrdr_pidf_ground" in standalone and "Mads" in linked
  for key, value in definition.items():
    assert wire[key] == value


class TestSunnylinkdMethods(OpenpilotTestCase):
  def setup_method(self):
    self.saved_params = []
    self.params_writes = []
    self.handcrafted_requests = []
    self.handcrafted_request_accepted = True

    self.original_save = sunnylinkd.save_param_from_base64_encoded_string
    self.original_params = sunnylinkd.params
    self.original_generate_capabilities = sunnylinkd.generate_capabilities
    self.original_handcrafted_request = sunnylinkd.request_stored_handcrafted_lateral_profile

    class FakeParams:
      offroad = True
      dm_locked = False

      def get_bool(inner_self, key):
        if key == "AlwaysOnDMLock":
          return inner_self.dm_locked
        assert key == "IsOffroad"
        return inner_self.offroad

      def get(inner_self, key):
        assert key in ("IsOffroad", "ParamsVersion", "NrdrSuggestedSettings", "NrdrHandcraftedLateralTune", "NrdrLateralController",
                       "HondaLiveLearningGas", "CarParams", "CarParamsPersistent")
        if key == "IsOffroad":
          return inner_self.offroad
        return None

      def put(inner_self, key, value, block=False):
        self.params_writes.append((key, value, block))

    self.fake_params = FakeParams()
    sunnylinkd.params = self.fake_params
    sunnylinkd.generate_capabilities = lambda _: {
      "has_handcrafted_lateral_profile": True,
      "nrdr_honda_tuning_available": True,
    }

    def mock_save_param(key, value, compression=False):
      self.saved_params.append((key, value, compression))

    def mock_handcrafted_request(params):
      self.handcrafted_requests.append(params)
      return self.handcrafted_request_accepted

    sunnylinkd.save_param_from_base64_encoded_string = mock_save_param  # ty: ignore[invalid-assignment]
    sunnylinkd.request_stored_handcrafted_lateral_profile = mock_handcrafted_request

  def teardown_method(self):
    sunnylinkd.save_param_from_base64_encoded_string = self.original_save  # ty: ignore[invalid-assignment]
    sunnylinkd.params = self.original_params
    sunnylinkd.generate_capabilities = self.original_generate_capabilities
    sunnylinkd.request_stored_handcrafted_lateral_profile = self.original_handcrafted_request

  def test_saveParams_blocked(self):
    blocked_params = {
      "GithubUsername": "attacker",
      "GithubSshKeys": "ssh-rsa attacker_key",
    }

    sunnylinkd.saveParams(blocked_params)

    assert len(self.saved_params) == 0

  def test_saveParams_allowed(self):
    allowed_params = {
      "SpeedLimitOffset": "5",
      "MyCustomParam": "123"
    }

    sunnylinkd.saveParams(allowed_params)

    # verify content
    assert len(self.saved_params) == 2
    keys_saved = [p[0] for p in self.saved_params]
    assert "SpeedLimitOffset" in keys_saved
    assert "MyCustomParam" in keys_saved

  def test_monitoring_lock_cannot_be_overridden_remotely(self):
    self.fake_params.dm_locked = True
    sunnylinkd.saveParams({"AlwaysOnDMLock": remote_value("0")})
    with self.assertRaisesRegex(ValueError, "locked"):
      sunnylinkd.saveParams({"AlwaysOnDM": remote_value("0")})
    assert not self.saved_params

  def test_torque_default_and_explicit_zero_are_distinct(self):
    key = "TorqueControlTune"
    sunnylinkd.generate_capabilities = lambda _: {"torque_allowed": True}
    for compression in (False, True):
      with patch.object(self.fake_params, "remove", create=True) as remove:
        sunnylinkd.saveParams({key: remote_value("0.0", compression=compression)}, compression)
        assert (key, 0.0, True) in self.params_writes
        remove.assert_not_called()
        sunnylinkd.saveParams({key: remote_value("", compression=compression)}, compression)
        remove.assert_called_once_with(key)
        self.params_writes.clear()
    assert not self.saved_params

  def test_torque_tune_requires_parked_torque_control(self):
    key = "TorqueControlTune"
    for self.fake_params.offroad, allowed in ((False, True), (True, False)):
      sunnylinkd.generate_capabilities = lambda _, torque=allowed: {"torque_allowed": torque}
      with self.assertRaises(ValueError):
        sunnylinkd.saveParams({key: remote_value("0.0")})
    assert not self.params_writes and not self.saved_params

  def test_saveParams_mixed(self):
    mixed_params = {
      "GithubUsername": "attacker",
      "SpeedLimitOffset": "10"
    }

    sunnylinkd.saveParams(mixed_params)

    # should save allowed one
    assert len(self.saved_params) == 1
    assert self.saved_params[0][0] == "SpeedLimitOffset"
    assert self.saved_params[0][1] == "10"

  def test_saveParams_blocks_personality_onroad(self):
    self.fake_params.offroad = False

    sunnylinkd.saveParams({
      "LongitudinalPersonality": "3",
      "SpeedLimitOffset": "10",
    })

    assert self.saved_params == [("SpeedLimitOffset", "10", False)]

  def test_saveParams_allows_lane_centering_stack_onroad(self):
    self.fake_params.offroad = False
    lane_centering = {
      "LaneCentering": "1",
      "LaneCenteringMinSpeed": "50",
      "LaneCenteringPauseOnSignal": "0",
      "LaneCenterOffset": "0.12",
      "LaneCenteringStrength": "0.30",
      "LaneCenteringE2EAuthority": "0.45",
    }

    values = {**lane_centering, "SpeedLimitOffset": "10"}
    sunnylinkd.saveParams(values)

    assert self.saved_params == [(key, value, False) for key, value in values.items()]

  def test_saveParams_allows_lane_centering_stack_offroad(self):
    lane_centering = {
      "LaneCentering": "1",
      "LaneCenteringMinSpeed": "50",
      "LaneCenteringPauseOnSignal": "0",
      "LaneCenterOffset": "0.12",
      "LaneCenteringStrength": "0.30",
      "LaneCenteringE2EAuthority": "0.45",
    }

    sunnylinkd.saveParams(lane_centering)

    assert self.saved_params == [(key, value, False) for key, value in lane_centering.items()]

  def test_lane_centering_strength_is_vehicle_agnostic_and_live(self):
    sunnylinkd.generate_capabilities = lambda _: {
      "has_handcrafted_lateral_profile": False,
      "nrdr_honda_tuning_available": False,
    }

    sunnylinkd.saveParams({"LaneCenteringStrength": "0.55"})
    assert self.saved_params == [("LaneCenteringStrength", "0.55", False)]

    self.saved_params.clear()
    self.fake_params.offroad = False
    sunnylinkd.saveParams({"LaneCenteringStrength": "0.60"})
    assert self.saved_params == [("LaneCenteringStrength", "0.60", False)]

  def test_saveParams_allows_complete_steer_ratio_snapshot_onroad(self):
    self.fake_params.offroad = False

    values = {
      "NrdrSteerRatioMode": "2",
      "NrdrSteerRatioManualCenter": "15.38",
      "NrdrSteerRatioManualFinal": "10.93",
      "SpeedLimitOffset": "10",
    }
    sunnylinkd.saveParams(values)

    assert self.saved_params == [(key, value, False) for key, value in values.items()]

  def test_saveParams_rejects_retired_interpolated_torque_snapshot_onroad(self):
    self.fake_params.offroad = False

    values = {
      "NrdrInterpolatedTorquePifBlend": "1",
      "NrdrInterpolatedTorqueShare": "60",
      "NrdrInterpolatedTorqueLatAccelFactor": "5.0",
      "NrdrInterpolatedTorqueFriction": "0.50",
      "NrdrInterpolatedTorqueFrictionStandard": "0.30",
      "NrdrInterpolatedTorqueFrictionHighway": "0.12",
      "SpeedLimitOffset": "10",
    }
    sunnylinkd.saveParams(values)

    assert self.saved_params == [("SpeedLimitOffset", "10", False)]

  def test_saveParams_rejects_retired_interpolated_torque_snapshot_offroad(self):
    values = {
      "NrdrInterpolatedTorquePifBlend": "1",
      "NrdrInterpolatedTorqueShare": "60",
      "NrdrInterpolatedTorqueLatAccelFactor": "5.0",
      "NrdrInterpolatedTorqueFriction": "0.50",
      "NrdrInterpolatedTorqueFrictionStandard": "0.30",
      "NrdrInterpolatedTorqueFrictionHighway": "0.12",
    }

    sunnylinkd.saveParams(values)

    assert self.saved_params == []

  def test_live_lateral_write_policy_allows_onroad_saves(self):
    for key in (
      "NrdrSteerRatioMode",
      "NrdrSteerRatioManualCenter",
      "NrdrSteerRatioManualFinal",
      "NrdrInterpolatedTorquePifBlend",
      "NrdrInterpolatedTorqueShare",
      "NrdrInterpolatedTorqueLatAccelFactor",
      "NrdrInterpolatedTorqueFriction",
      "NrdrInterpolatedTorqueFrictionStandard",
      "NrdrInterpolatedTorqueFrictionHighway",
    ):
      assert allow_param_write(key, onroad=True, honda_tuning_available=True)
      assert allow_param_write(key, onroad=False, honda_tuning_available=True)

  def test_honda_tuning_cohort_is_fail_closed_for_every_remote_write(self):
    assert len(HONDA_TUNING_WRITE_KEYS) == 45
    assert {"NrdrLateralController", "NrdrDeviceYawCorrection", "NrdrOptimizedLaneChanges"} <= HONDA_TUNING_WRITE_KEYS
    assert not {
      "NrdrLaneChangeEntrySrReduction", "NrdrLaneChangeEntryReturnTime",
      "NrdrLaneChangeTorqueFactor", "NrdrLaneChangeFrictionPercent",
    } & HONDA_TUNING_WRITE_KEYS
    for key in HONDA_TUNING_WRITE_KEYS:
      assert allow_param_write(key, onroad=False, honda_tuning_available=True, device_yaw_correction_available=True)
      assert allow_param_write(key, onroad=True, honda_tuning_available=True, device_yaw_correction_available=True) == (
        key not in ONROAD_WRITE_BLOCKLIST)
      assert not allow_param_write(key, onroad=False, honda_tuning_available=False)
      assert not allow_param_write(key, onroad=False, honda_tuning_available=None)

  def test_saveParams_rejects_honda_tuning_for_confirmed_non_honda(self):
    sunnylinkd.generate_capabilities = lambda _: {
      "has_handcrafted_lateral_profile": False,
      "nrdr_honda_tuning_available": False,
    }
    values = dict.fromkeys(HONDA_TUNING_WRITE_KEYS, remote_value("0"))
    values["SpeedLimitOffset"] = "10"

    # Explicit controller selection rejects the whole batch before any write,
    # even for a valid encoded choice on the wrong vehicle.
    with self.assertRaises(ValueError):
      sunnylinkd.saveParams(values)
    assert not self.saved_params
    values.pop("NrdrLateralController")
    sunnylinkd.saveParams(values)

    assert self.saved_params == [("SpeedLimitOffset", "10", False)]

  def test_onroad_blocklist_is_exact(self):
    assert ONROAD_WRITE_BLOCKLIST == frozenset((
      "LongitudinalPersonality",
      "NrdrHandcraftedLateralTune",
      "NrdrStandstillGapExtra",
      "NrdrSuggestedSettings",
      "NrdrLateralController",
      "NrdrDriverMonitoringReminderPercent",
    ))

  def test_saveParams_rejects_removed_longitudinal_settings(self):
    self.fake_params.offroad = False
    for key in ("NrdrExperimentalEngineBraking", "NrdrCruiseOverspeedAllowance"):
      with self.assertRaises(ValueError):
        sunnylinkd.saveParams({key: remote_value("1")})
    assert not self.saved_params
    assert all(key != "OnroadCycleRequested" for key, _, _ in self.params_writes)

  def test_saveParams_rejects_retired_timing_restoration_before_other_writes(self):
    key = "NrdrPtmTimingRestoration"
    assert key not in HONDA_TUNING_WRITE_KEYS
    for offroad in (False, True):
      self.fake_params.offroad = offroad
      assert not allow_param_write(key, onroad=not offroad, honda_tuning_available=True)
      with self.assertRaisesRegex(ValueError, "Retired settings"):
        sunnylinkd.saveParams({"SpeedLimitOffset": remote_value("10"), key: remote_value("0")})
    assert not self.saved_params
    assert not self.params_writes

  def test_stopped_gap_requires_offroad_write(self):
    assert allow_param_write("NrdrStandstillGapExtra", onroad=False)
    assert not allow_param_write("NrdrStandstillGapExtra", onroad=True)

  def test_handcrafted_apply_command_is_server_enforced_by_road_and_vehicle(self):
    key = "NrdrHandcraftedLateralTune"
    assert not allow_param_write(key, onroad=True, handcrafted_profile_available=True, requested_bool=True)
    assert not allow_param_write(key, onroad=True, handcrafted_profile_available=False, requested_bool=False)
    assert allow_param_write(key, onroad=False, handcrafted_profile_available=True, requested_bool=True)
    assert not allow_param_write(key, onroad=False, handcrafted_profile_available=False, requested_bool=True)
    assert not allow_param_write(key, onroad=False, handcrafted_profile_available=None, requested_bool=True)
    assert allow_param_write(key, onroad=False, handcrafted_profile_available=False, requested_bool=False)
    assert not allow_param_write(key, onroad=False, handcrafted_profile_available=True, requested_bool=None)

  def test_saveParams_accepts_supported_handcrafted_request_offroad(self):
    encoded = remote_value("1")

    sunnylinkd.saveParams({"NrdrHandcraftedLateralTune": encoded})

    assert self.handcrafted_requests == [self.fake_params]
    assert self.saved_params == []

  def test_saveParams_rejected_bound_request_never_falls_through_to_generic_write(self):
    self.handcrafted_request_accepted = False

    sunnylinkd.saveParams({"NrdrHandcraftedLateralTune": remote_value("1")})

    assert self.handcrafted_requests == [self.fake_params]
    assert self.saved_params == []

  def test_saveParams_never_requests_handcrafted_profile_onroad(self):
    self.fake_params.offroad = False

    sunnylinkd.saveParams({"NrdrHandcraftedLateralTune": remote_value("1")})

    assert self.handcrafted_requests == []
    assert self.saved_params == []

  def test_saveParams_rejects_remote_handcrafted_context(self):
    key = "NrdrHandcraftedLateralRequest"
    for offroad in (False, True):
      self.fake_params.offroad = offroad
      assert not allow_param_write(key, onroad=not offroad, handcrafted_profile_available=True)
      sunnylinkd.saveParams({key: remote_value('{"version":18}')})

    assert self.handcrafted_requests == []
    assert self.saved_params == []

  def test_saveParams_rejects_unsupported_handcrafted_enable_but_allows_cancel(self):
    sunnylinkd.generate_capabilities = lambda _: {
      "has_handcrafted_lateral_profile": False,
      "nrdr_honda_tuning_available": False,
    }
    enabled = remote_value("true")
    disabled = remote_value("false")

    sunnylinkd.saveParams({"NrdrHandcraftedLateralTune": enabled})
    assert self.saved_params == []

    sunnylinkd.saveParams({"NrdrHandcraftedLateralTune": disabled})
    assert self.saved_params == [("NrdrHandcraftedLateralTune", disabled, False)]
    assert self.handcrafted_requests == []

  def test_saveParams_fails_closed_on_unknown_capability_or_malformed_bool(self):
    key = "NrdrHandcraftedLateralTune"
    sunnylinkd.generate_capabilities = lambda _: {}
    sunnylinkd.saveParams({key: remote_value("1")})
    sunnylinkd.generate_capabilities = lambda _: {
      "has_handcrafted_lateral_profile": True,
      "nrdr_honda_tuning_available": True,
    }
    sunnylinkd.saveParams({key: remote_value("not-a-bool")})
    sunnylinkd.saveParams({key: "%%%not-base64%%%"})

    assert self.saved_params == []
    assert self.handcrafted_requests == []

  def test_saveParams_enforces_vehicle_policy_for_compressed_values(self):
    key = "NrdrHandcraftedLateralTune"
    encoded = remote_value("yes", compression=True)

    sunnylinkd.saveParams({key: encoded}, compression=True)

    assert self.handcrafted_requests == [self.fake_params]
    assert self.saved_params == []

  def test_toggleLogUpload_survives_session_process(self):
    sunnylinkd.DISALLOW_LOG_UPLOAD.clear()
    session = sunnylinkd.fork(sunnylinkd.toggleLogUpload, False)
    session.join()
    assert sunnylinkd.DISALLOW_LOG_UPLOAD.is_set()
    sunnylinkd.DISALLOW_LOG_UPLOAD.clear()
