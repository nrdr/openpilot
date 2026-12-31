from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory, mkdtemp
from threading import Event, get_ident
import unittest
import weakref
from unittest.mock import patch

from opendbc.car.honda.interface import CarInterface as HondaCarInterface
from opendbc.car.honda.values import CAR as HONDA
from opendbc.sunnypilot.car.runtime_config import HondaLiveTuning

from openpilot.nrdr.car.opendbc import (
  FAST_PARAM_GROUP,
  HondaParamsProvider,
  NrdrHondaParamKey,
  OpendbcParamKey,
  SLOW_PARAM_GROUPS,
  build_nrdr_honda_config,
)
from openpilot.sunnypilot.selfdrive.car.opendbc_config import (
  SunnypilotCarParamKey,
  build_sunnypilot_car_config,
)


class UnknownKeyName(Exception):
  pass


HOST_STARTUP_DEFAULTS = {
  SunnypilotCarParamKey.HONDA_ENFORCE_STOCK_LONGITUDINAL: False,
  SunnypilotCarParamKey.HYUNDAI_LONGITUDINAL_TUNING: 0,
  SunnypilotCarParamKey.SUBARU_STOP_AND_GO: False,
  SunnypilotCarParamKey.SUBARU_STOP_AND_GO_MANUAL_PARKING_BRAKE: False,
  SunnypilotCarParamKey.TESLA_COOPERATIVE_STEERING: False,
  SunnypilotCarParamKey.TESLA_MADS_SCREEN_BUTTON: 0,
  SunnypilotCarParamKey.TOYOTA_ENFORCE_STOCK_LONGITUDINAL: False,
  SunnypilotCarParamKey.TOYOTA_STOP_AND_GO_HACK: False,
  SunnypilotCarParamKey.TOYOTA_ENHANCED_BSM: False,
  SunnypilotCarParamKey.TOYOTA_TSS2_SMOOTH: False,
}


class FakeParams:
  def __init__(self, values=None, defaults=None, unknown=()):
    self.values = {str(key): value for key, value in (values or {}).items()}
    self.defaults = {str(key): value for key, value in (defaults or HOST_STARTUP_DEFAULTS).items()}
    self.unknown = {str(key) for key in unknown}
    self.fail_keys = set()
    self.fail_writes = set()
    self.reads = []
    self.writes = []
    self.write_event = Event()
    self.noop_writes = set()
    # Unsynced writes (temp file + os.replace) land as real files here and are
    # read back by get(); a file wins over the seeded `values` entry. Keys in
    # noop_writes are redirected to a sink directory, modelling a write that did
    # not take effect.
    self.directory = mkdtemp(prefix="fake-params-")
    weakref.finalize(self, shutil.rmtree, self.directory, True)
    self.unsynced_writes = []

  def check_key(self, key):
    key = str(key)
    if key in self.unknown:
      raise UnknownKeyName(key)
    return key

  def get_param_path(self, key):
    key = str(key)
    self.unsynced_writes.append((key, get_ident()))
    self.write_event.set()
    if key in self.fail_writes:
      return os.path.join(self.directory, "missing-dir", key)
    if key in self.noop_writes:
      os.makedirs(os.path.join(self.directory, "sink"), exist_ok=True)
      return os.path.join(self.directory, "sink", key)
    return os.path.join(self.directory, key)

  def forget(self, key):
    key = str(key)
    self.values.pop(key, None)
    try:
      os.unlink(os.path.join(self.directory, key))
    except FileNotFoundError:
      pass

  def get(self, key, return_default=False):
    key = str(key)
    self.reads.append((key, get_ident()))
    if key in self.unknown:
      raise UnknownKeyName(key)
    if key in self.fail_keys:
      raise OSError(key)
    try:
      with open(os.path.join(self.directory, key)) as f:
        return f.read()
    except FileNotFoundError:
      pass
    if key in self.values:
      return self.values[key]
    return self.defaults.get(key) if return_default else None

  def put_bool(self, key, value, block=False):
    self.put(key, bool(value), block)

  def put(self, key, value, block=False):
    key = str(key)
    if key in self.unknown:
      raise UnknownKeyName(key)
    if key in self.fail_writes:
      raise OSError(key)
    self.writes.append((key, value, block, get_ident()))
    self.write_event.set()
    self.values[key] = value


class TestOpendbcBoundary(unittest.TestCase):
  def setUp(self):
    self._temporary_directory = TemporaryDirectory()
    self.addCleanup(self._temporary_directory.cleanup)
    self.tmp_path = Path(self._temporary_directory.name)

  def test_nrdr_honda_consumers_have_one_canonical_key_owner(self):
    grouped_keys = [key for group in (*SLOW_PARAM_GROUPS, FAST_PARAM_GROUP) for key in group]
    self.assertEqual(len(grouped_keys), len(set(grouped_keys)))
    self.assertSetEqual(set(grouped_keys), {
      OpendbcParamKey.HONDA_OVERRIDE_FADE_DOWN_SECS,
      OpendbcParamKey.HONDA_OVERRIDE_FADE_UP_SECS,
      OpendbcParamKey.HONDA_OVERRIDE_TORQUE_SCALE,
      OpendbcParamKey.HONDA_DRIVER_ASSIST_DURING_OVERRIDE,
      OpendbcParamKey.HONDA_LIVE_LEARNING_GAS,
      OpendbcParamKey.HONDA_TORQUE_LOW_PASS_FILTER,
      OpendbcParamKey.HONDA_LPF_TAU_LOW_SPEED,
      OpendbcParamKey.HONDA_LPF_TAU_STANDARD,
      OpendbcParamKey.HONDA_LPF_TAU_HIGHWAY,
      OpendbcParamKey.HONDA_STEER_DELTA_LIMITER,
      OpendbcParamKey.HONDA_STEER_DELTA_UP,
      OpendbcParamKey.HONDA_STEER_DELTA_DOWN,
      OpendbcParamKey.HONDA_STOPPING_DECEL_RATE,
      OpendbcParamKey.NRDR_INCREASE_OVERRIDE_TOLERANCE,
      OpendbcParamKey.NRDR_DRIVER_OVERRIDE_THRESHOLD,
      OpendbcParamKey.HONDA_CENTER_BOOST_THRESHOLD,
      OpendbcParamKey.NRDR_OVERRIDE_THRESHOLD_CENTER_BOOST,
      OpendbcParamKey.HONDA_ALT_DASHBOARD_SPEED,
      OpendbcParamKey.HONDA_ALT_DASHBOARD_DISTANCE,
      OpendbcParamKey.NRDR_CLEAR_DASH_FAULTS,
      OpendbcParamKey.HONDA_SPOOF_CAMERA_MESSAGES,
      OpendbcParamKey.NRDR_CRUISE_BUTTON_SUB_MODE,
      OpendbcParamKey.NRDR_HUD_SUB_MODE_UNTIL,
      OpendbcParamKey.NRDR_HONDA_FULL_BRAKE_AUTHORITY,
      OpendbcParamKey.NRDR_LATERAL_CONTROLLER,
      OpendbcParamKey.NRDR_HONDA_WIND_BRAKE,
      OpendbcParamKey.HONDA_EPS_ANGLE_RATE_LIMIT,
    })
    self.assertIs(OpendbcParamKey, NrdrHondaParamKey)
    self.assertTrue(set(HOST_STARTUP_DEFAULTS).isdisjoint(set(NrdrHondaParamKey)))
    self.assertSetEqual(set(NrdrHondaParamKey), set(grouped_keys) | {
      NrdrHondaParamKey.HONDA_BOSCH_A_RADAR,
      OpendbcParamKey.HONDA_GAS_ALPHA,
      OpendbcParamKey.HONDA_GAS_FACTOR,
      OpendbcParamKey.HONDA_WIND_FACTOR,
      OpendbcParamKey.NRDR_HONDA_ECU_MATCHED_LONG,
      OpendbcParamKey.NRDR_HONDA_PCM_MODE,
      OpendbcParamKey.NRDR_MVL_PCM_DEADZONE,
    })

  def test_missing_startup_values_preserve_previous_interface_behavior(self):
    params = FakeParams()
    config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
    self.assertFalse(config.honda.bosch_a_radar)
    self.assertFalse(config.honda.enforce_stock_longitudinal)
    self.assertEqual(config.honda.nidec_pcm_mode, 0)
    self.assertTrue(config.honda.nidec_wind_brake)
    self.assertTrue(config.honda.mvl_longitudinal)
    self.assertEqual(config.honda.mvl_pcm_deadzone, 0.0)
    self.assertEqual(config.hyundai.longitudinal_tuning, 0)
    self.assertFalse(config.subaru.stop_and_go)
    self.assertFalse(config.subaru.stop_and_go_manual_parking_brake)
    self.assertFalse(config.tesla.cooperative_steering)
    self.assertEqual(config.tesla.mads_screen_button, 0)
    self.assertFalse(config.toyota.enforce_stock_longitudinal)
    self.assertFalse(config.toyota.stop_and_go_hack)
    self.assertEqual([key for key, _ in params.reads], [
      str(NrdrHondaParamKey.HONDA_BOSCH_A_RADAR),
      str(NrdrHondaParamKey.NRDR_HONDA_PCM_MODE),
      "NrdrLongitudinalController",
      str(NrdrHondaParamKey.HONDA_LIVE_LEARNING_GAS),
      str(NrdrHondaParamKey.NRDR_HONDA_WIND_BRAKE),
      str(NrdrHondaParamKey.NRDR_LATERAL_CONTROLLER),
      *(str(key) for key in HOST_STARTUP_DEFAULTS),
    ])

  def test_only_explicit_angle_selection_requests_angle_at_startup(self):
    for selected in (None, 0, 1, 2, "bad", 3, "3", b"3"):
      params = FakeParams({"HondaClarityAngleMode": True, "NrdrLateralController": selected})
      config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
      self.assertEqual(config.honda.meps_angle_mode, selected in (3, "3", b"3"))
      self.assertEqual(params.writes, [])

  def test_longitudinal_controller_selection_uses_existing_startup_boundary(self):
    for mode, mvl, radar, personal in ((-1, True, True, False), (0, False, False, False),
                                       (1, True, True, False), (2, False, True, False), (3, False, True, True)):
      with self.subTest(mode=mode):
        params = FakeParams({"NrdrLongitudinalController": mode, "HondaLiveLearningGas": True, "HondaBoschARadar": True})
        config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        self.assertEqual((config.honda.mvl_longitudinal, config.honda.bosch_a_radar, config.honda.personal_pedal), (mvl, radar, personal))
        self.assertEqual(params.writes, [])

  def test_pcm_choices_are_startup_latched_and_old_bool_does_not_migrate(self):
    for value, expected in ((None, 0), (True, 0), (False, 0), (3, 0), (-1, 0), (1.0, 0),
                            (0, 0), (1, 1), (2, 2), (b"1", 1), ("2", 2)):
      with self.subTest(value=value):
        params = FakeParams({"NrdrHondaPcmMode": value, "NrdrHondaWindBrake": False, "NrdrHondaEcuMatchedLong": True})
        config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        self.assertEqual(config.honda.nidec_pcm_mode, expected)
        self.assertFalse(config.honda.nidec_wind_brake)
        params.values.update(NrdrHondaPcmMode=2, NrdrHondaWindBrake=True)
        config.honda.provider.refresh_all()
        self.assertEqual(config.honda.nidec_pcm_mode, expected)
        self.assertFalse(config.honda.nidec_wind_brake)
        self.assertFalse(config.honda.provider.get_live_tuning().ecu_matched_long)

  def test_retired_acceleration_deadzone_is_never_selected(self):
    for value in (None, True, False, -1, 1, 3, 100, 2.0, "02", b" 5", "5.0", b"\xff", {}, 0, 2, 5, 10, b"2", "5", b"10"):
      with self.subTest(value=value):
        params = FakeParams({"NrdrMvlPcmDeadzone": value})
        config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        self.assertEqual(config.honda.mvl_pcm_deadzone, 0.0)  # Retired, never reinterpreted as speed.
        params.values["NrdrMvlPcmDeadzone"] = 10
        config.honda.provider.refresh_all()
        self.assertEqual(config.honda.mvl_pcm_deadzone, 0.0)
        restarted = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        self.assertEqual(restarted.honda.mvl_pcm_deadzone, 0.0)
        self.assertFalse(params.writes)
    grouped = {key for group in (*SLOW_PARAM_GROUPS, FAST_PARAM_GROUP) for key in group}
    self.assertNotIn(OpendbcParamKey.NRDR_MVL_PCM_DEADZONE, grouped)

  def test_honda_workers_stay_dormant_until_honda_interface_activation(self):
    params = FakeParams()
    honda = build_nrdr_honda_config(
      params,
      start_worker=True,
      metadata_path=self.tmp_path / "meta.json",
    )
    provider = honda.provider
    try:
      self.assertFalse(honda.bosch_a_radar)
      self.assertFalse(provider._workers_started)
      # Honda reads these longitudinal settings and the angle-controller selection
      # once at startup, before the background refresh starts.
      slow_keys = {str(key) for group in SLOW_PARAM_GROUPS for key in group}
      self.assertCountEqual([key for key, _ in params.reads if key in slow_keys], [
        str(NrdrHondaParamKey.HONDA_LIVE_LEARNING_GAS),
        str(NrdrHondaParamKey.NRDR_HONDA_WIND_BRAKE),
        str(NrdrHondaParamKey.NRDR_LATERAL_CONTROLLER),
      ])
      provider.initialize_live_learning_gas(False)
      self.assertTrue(provider._workers_started)
    finally:
      provider.close()

  def test_honda_state_and_controller_receive_the_same_typed_boundary(self):
    config = build_sunnypilot_car_config(FakeParams(), start_worker=False, metadata_path=self.tmp_path / "meta.json")
    cp = HondaCarInterface.get_non_essential_params(HONDA.HONDA_CLARITY, config)
    cp_sp = HondaCarInterface.get_non_essential_params_sp(cp, HONDA.HONDA_CLARITY)
    interface = HondaCarInterface(cp, cp_sp, config)

    self.assertIs(interface.interface_config, config)
    self.assertIs(interface.CS.nrdr.config, config.honda)
    self.assertIs(interface.CC.nrdr.config, config.honda)
    self.assertIs(interface.CS.nrdr.config.provider, interface.CC.nrdr.config.provider)

  def test_explicit_startup_values_preserve_typed_parity(self):
    params = FakeParams(values={key: (2 if key in (
      SunnypilotCarParamKey.HYUNDAI_LONGITUDINAL_TUNING,
      SunnypilotCarParamKey.TESLA_MADS_SCREEN_BUTTON,
    ) else True) for key in HOST_STARTUP_DEFAULTS})
    params.values[str(NrdrHondaParamKey.HONDA_BOSCH_A_RADAR)] = True
    config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")

    self.assertTrue(config.honda.bosch_a_radar)
    self.assertTrue(config.honda.enforce_stock_longitudinal)
    self.assertEqual(config.hyundai.longitudinal_tuning, 2)
    self.assertTrue(config.subaru.stop_and_go)
    self.assertTrue(config.subaru.stop_and_go_manual_parking_brake)
    self.assertTrue(config.tesla.cooperative_steering)
    self.assertEqual(config.tesla.mads_screen_button, 2)
    self.assertTrue(config.toyota.enforce_stock_longitudinal)
    self.assertTrue(config.toyota.stop_and_go_hack)

  def test_unknown_keys_receive_characterized_safe_fallbacks(self):
    params = FakeParams(unknown={*HOST_STARTUP_DEFAULTS, NrdrHondaParamKey.HONDA_BOSCH_A_RADAR})
    config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")

    self.assertFalse(config.honda.bosch_a_radar)
    self.assertFalse(config.honda.enforce_stock_longitudinal)
    self.assertEqual(config.hyundai.longitudinal_tuning, 0)
    self.assertFalse(config.subaru.stop_and_go)
    self.assertFalse(config.tesla.cooperative_steering)
    self.assertFalse(config.toyota.enforce_stock_longitudinal)

  def test_missing_live_values_match_suggested_defaults(self):
    provider = HondaParamsProvider(FakeParams(), start_worker=False, metadata_path=self.tmp_path / "meta.json")
    tuning = provider.get_live_tuning()

    expected = HondaLiveTuning(
      generation=tuning.generation,
      override_fade_down_s=0.1,
      override_fade_up_s=1.0,
      override_torque_scale=0.0,
      driver_assist_during_override=True,
      live_learning_gas=True,
      torque_lpf_enabled=True,
      lpf_tau_low=0.1,
      lpf_tau_standard=0.02,
      lpf_tau_highway=0.0,
      steer_delta_limiter_enabled=False,
      steer_delta_up=4.0,
      steer_delta_down=4.0,
      stopping_decel_rate=0.3,
      increase_override_tolerance=False,
      driver_override_threshold=1200.0,
      center_override_threshold=1200.0,
      center_boost_angle=0.0,
      alt_dashboard_speed=0,
      alt_dashboard_distance=0,
      clear_dash_faults=True,
      spoof_camera_messages=False,
      sub_mode_enabled=False,
      sub_mode_until=0.0,
      ecu_matched_long=False,
      full_brake_authority=True,
      roen_acceleration_limits=False,
    )
    self.assertEqual(tuning, expected)

  def test_control_loop_can_get_defaults_without_synchronous_storage_reads(self):
    params = FakeParams()
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
    before_reads = list(params.reads)
    tuning = provider.get_live_tuning(refresh_if_uninitialized=False)
    self.assertEqual(params.reads, before_reads)
    self.assertTrue(tuning.torque_lpf_enabled)
    self.assertEqual((tuning.lpf_tau_low, tuning.lpf_tau_standard, tuning.lpf_tau_highway), (0.1, 0.02, 0.0))
    params.values[str(OpendbcParamKey.HONDA_LPF_TAU_HIGHWAY)] = 0.07
    provider.refresh_all()  # Simulate the background worker's successful refresh.
    before_reads = list(params.reads)
    self.assertEqual(provider.get_live_tuning(refresh_if_uninitialized=False).lpf_tau_highway, 0.07)
    self.assertEqual(params.reads, before_reads)

  def test_live_values_preserve_conversion_scaling_and_clamps(self):
    params = FakeParams(values={
      OpendbcParamKey.HONDA_OVERRIDE_FADE_DOWN_SECS: -1.0,
      OpendbcParamKey.HONDA_OVERRIDE_FADE_UP_SECS: 20.0,
      OpendbcParamKey.HONDA_OVERRIDE_TORQUE_SCALE: 25,
      OpendbcParamKey.HONDA_STOPPING_DECEL_RATE: 30,
      OpendbcParamKey.NRDR_DRIVER_OVERRIDE_THRESHOLD: -1,
      OpendbcParamKey.NRDR_OVERRIDE_THRESHOLD_CENTER_BOOST: "1800",
      OpendbcParamKey.HONDA_CENTER_BOOST_THRESHOLD: -5.0,
      OpendbcParamKey.HONDA_ALT_DASHBOARD_SPEED: 9,
      OpendbcParamKey.HONDA_ALT_DASHBOARD_DISTANCE: 9,
    })
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
    tuning = provider.get_live_tuning()

    self.assertEqual(tuning.override_fade_down_s, 0.0)
    self.assertEqual(tuning.override_fade_up_s, 10.0)
    self.assertEqual(tuning.override_torque_scale, 0.25)
    self.assertEqual(tuning.stopping_decel_rate, 0.3)
    self.assertEqual(tuning.driver_override_threshold, 1200.0)
    self.assertEqual(tuning.center_override_threshold, 1800.0)
    self.assertEqual(tuning.center_boost_angle, 0.0)
    self.assertEqual(tuning.alt_dashboard_speed, 3)
    self.assertEqual(tuning.alt_dashboard_distance, 2)

  def test_live_learning_default_is_initialized_by_openpilot(self):
    for gas_interceptor, expected in ((True, True), (False, True)):
      with self.subTest(gas_interceptor=gas_interceptor, expected=expected):
        params = FakeParams()
        provider = HondaParamsProvider(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        provider.initialize_live_learning_gas(gas_interceptor)

        self.assertIs(params.values[str(OpendbcParamKey.HONDA_LIVE_LEARNING_GAS)], expected)
        self.assertIs(provider.get_live_tuning().live_learning_gas, expected)

  def test_mvl_mode_is_one_startup_choice_not_a_live_control_law_switch(self):
    for initial in (True, False):
      with self.subTest(initial=initial):
        params = FakeParams({"HondaLiveLearningGas": initial})
        config = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        self.assertIs(config.honda.mvl_longitudinal, initial)
        params.values["HondaLiveLearningGas"] = not initial
        config.honda.provider.refresh_all()
        self.assertIs(config.honda.mvl_longitudinal, initial)
        restarted = build_sunnypilot_car_config(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        self.assertIs(restarted.honda.mvl_longitudinal, not initial)

  def test_live_learning_user_override_is_preserved(self):
    for existing in (True, False):
      with self.subTest(existing=existing):
        params = FakeParams(values={OpendbcParamKey.HONDA_LIVE_LEARNING_GAS: existing})
        provider = HondaParamsProvider(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
        provider.initialize_live_learning_gas(not existing)

        self.assertIs(params.values[str(OpendbcParamKey.HONDA_LIVE_LEARNING_GAS)], existing)
        self.assertEqual(params.writes, [])

  def test_group_refresh_is_atomic_and_fast_deadline_is_independent(self):
    values = {key: 1 for group in (*SLOW_PARAM_GROUPS, FAST_PARAM_GROUP) for key in group}
    params = FakeParams(values=values)
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")
    initial = provider.get_live_tuning()

    first_group = SLOW_PARAM_GROUPS[0]
    params.values.update({str(key): 2 for key in first_group})
    self.assertTrue(provider.poll_once())
    self.assertGreater(provider.get_live_tuning().generation, initial.generation)

    stable = provider.get_live_tuning()
    failed_key = first_group[-1]
    provider._slot = 0
    params.values.update({str(key): 3 for key in first_group})
    params.fail_keys.add(str(failed_key))
    self.assertFalse(provider.poll_once())
    self.assertIs(provider.get_live_tuning(), stable)

    params.fail_keys.clear()
    params.values[str(FAST_PARAM_GROUP[0])] = 25.0
    self.assertTrue(provider.poll_fast())
    self.assertEqual(provider.get_live_tuning().sub_mode_until, 25.0)

  def test_factor_loading_validates_fingerprint_version_and_bounds(self):
    metadata_path = self.tmp_path / "meta.json"
    metadata_path.write_text(json.dumps({"car_fingerprint": "HONDA_CLARITY", "learn_version": 2}), encoding="utf-8")
    params = FakeParams(values={
      OpendbcParamKey.HONDA_GAS_FACTOR: 2.0,
      OpendbcParamKey.HONDA_WIND_FACTOR: 0.5,
    })
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)

    self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.6, 0.6))
    self.assertEqual(provider.load_longitudinal_factors("HONDA_CIVIC"), (1.0, 1.0))

  def test_gas_alpha_loading_is_fingerprint_safe_finite_and_clamped(self):
    metadata_path = self.tmp_path / "meta.json"
    metadata_path.write_text(json.dumps({"car_fingerprint": "HONDA_CLARITY", "learn_version": 2}), encoding="utf-8")
    params = FakeParams(values={
      OpendbcParamKey.HONDA_GAS_ALPHA: 0.2,
      OpendbcParamKey.HONDA_GAS_FACTOR: 1.0,
      OpendbcParamKey.HONDA_WIND_FACTOR: 1.0,
    })
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)

    self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.2)
    self.assertEqual(provider.load_gas_alpha("HONDA_CIVIC"), 0.0)
    for raw, expected in ((-1.0, 0.0), (1.0, 0.4), (float("nan"), 0.0), (float("inf"), 0.0), ("bad", 0.0)):
      with self.subTest(raw=raw):
        params.values[str(OpendbcParamKey.HONDA_GAS_ALPHA)] = raw
        self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), expected)

  def test_longitudinal_metadata_shape_and_version_are_strict(self):
    metadata_path = self.tmp_path / "meta.json"
    params = FakeParams(values={
      OpendbcParamKey.HONDA_GAS_ALPHA: 0.2,
      OpendbcParamKey.HONDA_GAS_FACTOR: 1.2,
      OpendbcParamKey.HONDA_WIND_FACTOR: 0.8,
    })
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)

    def assert_defaults():
      self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.0)
      self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.0, 1.0))

    for malformed in ([], None, "metadata", 1, True):
      with self.subTest(malformed=malformed):
        metadata_path.write_text(json.dumps(malformed), encoding="utf-8")
        assert_defaults()

    provider._write_longitudinal_state(0.2, 1.2, 0.8, "HONDA_CLARITY")
    valid = json.loads(metadata_path.read_text(encoding="utf-8"))
    invalid_envelopes = (
      {**valid, "state_digest_version": True},
      {key: value for key, value in valid.items() if key != "state_digest_version"},
      {"car_fingerprint": "HONDA_CLARITY", "learn_version": 2, "pending": False},
      {**valid, "unexpected": True},
    )
    for metadata in invalid_envelopes:
      with self.subTest(metadata=metadata):
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        assert_defaults()

  def test_committed_state_is_indivisible_when_any_value_is_missing_or_corrupt(self):
    params = FakeParams()
    metadata_path = self.tmp_path / "meta.json"
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)
    expected = {
      OpendbcParamKey.HONDA_GAS_ALPHA: 0.2,
      OpendbcParamKey.HONDA_GAS_FACTOR: 1.2,
      OpendbcParamKey.HONDA_WIND_FACTOR: 0.8,
    }
    for key, valid in expected.items():
      for invalid in (None, "corrupt", float("nan"), float("inf"), valid + 0.01):
        with self.subTest(key=key, invalid=invalid):
          provider._write_longitudinal_state(0.2, 1.2, 0.8, "HONDA_CLARITY")
          if invalid is None:
            params.forget(key)
          else:
            params.forget(key)
            params.values[str(key)] = invalid
          self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.0)
          self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.0, 1.0))

  def test_factor_persistence_runs_off_controller_thread(self):
    params = FakeParams()
    metadata_path = self.tmp_path / "meta.json"
    provider = HondaParamsProvider(params, refresh_period=1000.0, start_worker=True, metadata_path=metadata_path)
    caller_thread = get_ident()
    try:
      provider.persist_longitudinal_state(0.2, 1.2, 0.8, "HONDA_CLARITY")
      self.assertTrue(params.write_event.wait(1.0))
      for _ in range(100):
        if len(params.unsynced_writes) >= 3 and metadata_path.exists():
          metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
          if metadata.get("pending") is False:
            break
        Event().wait(0.01)

      self.assertEqual([key for key, _ in params.unsynced_writes[-3:]], [
        str(OpendbcParamKey.HONDA_GAS_ALPHA),
        str(OpendbcParamKey.HONDA_GAS_FACTOR),
        str(OpendbcParamKey.HONDA_WIND_FACTOR),
      ])
      self.assertEqual([float(params.get(key)) for key, _ in params.unsynced_writes[-3:]], [0.2, 1.2, 0.8])
      self.assertTrue(all(thread_id != caller_thread for _, thread_id in params.unsynced_writes[-3:]))
      metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
      self.assertEqual(metadata["car_fingerprint"], "HONDA_CLARITY")
      self.assertEqual(metadata["learn_version"], 2)
      self.assertEqual(metadata["state_digest_version"], 1)
      self.assertIs(metadata["pending"], False)
      self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.2)
      self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.2, 0.8))
    finally:
      provider.close()

  def test_persistence_rejects_invalid_state_without_queueing_or_writing(self):
    params = FakeParams()
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=self.tmp_path / "meta.json")

    for values in ((float("nan"), 1.0, 1.0), (0.1, float("inf"), 1.0), (0.1, 1.0, "bad")):
      with self.subTest(values=values):
        provider.persist_longitudinal_state(*values, "HONDA_CLARITY")
    provider.persist_longitudinal_state(0.1, 1.0, 1.0, "")

    self.assertTrue(provider._write_queue.empty())
    self.assertEqual(params.writes, [])
    self.assertEqual(params.unsynced_writes, [])

  def test_legacy_partial_param_writes_fail_closed_and_retry_atomically(self):
    write_keys = (
      OpendbcParamKey.HONDA_GAS_ALPHA,
      OpendbcParamKey.HONDA_GAS_FACTOR,
      OpendbcParamKey.HONDA_WIND_FACTOR,
    )
    for fail_key in write_keys:
      with self.subTest(fail_key=fail_key):
        metadata_path = self.tmp_path / f"{fail_key}.json"
        metadata_path.write_text(json.dumps({"car_fingerprint": "HONDA_CLARITY", "learn_version": 2}), encoding="utf-8")
        params = FakeParams(values={
          OpendbcParamKey.HONDA_GAS_ALPHA: 0.1,
          OpendbcParamKey.HONDA_GAS_FACTOR: 1.1,
          OpendbcParamKey.HONDA_WIND_FACTOR: 0.9,
        })
        params.fail_writes.add(str(fail_key))
        provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)

        provider._write_longitudinal_state(0.3, 1.3, 0.7, "HONDA_CLARITY")

        self.assertIs(json.loads(metadata_path.read_text(encoding="utf-8"))["pending"], True)
        self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.0)
        self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.0, 1.0))

        params.fail_writes.clear()
        provider._write_longitudinal_state(0.3, 1.3, 0.7, "HONDA_CLARITY")
        self.assertIs(json.loads(metadata_path.read_text(encoding="utf-8"))["pending"], False)
        self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.3)
        self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.3, 0.7))

  def test_metadata_failures_cannot_publish_a_mixed_longitudinal_state(self):
    metadata_path = self.tmp_path / "meta.json"
    metadata_path.write_text(json.dumps({"car_fingerprint": "HONDA_CLARITY", "learn_version": 2}), encoding="utf-8")
    params = FakeParams(values={
      OpendbcParamKey.HONDA_GAS_ALPHA: 0.1,
      OpendbcParamKey.HONDA_GAS_FACTOR: 1.1,
      OpendbcParamKey.HONDA_WIND_FACTOR: 0.9,
    })
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)

    with patch.object(provider, "_commit_longitudinal_metadata", return_value=False):
      provider._write_longitudinal_state(0.3, 1.3, 0.7, "HONDA_CLARITY")
    self.assertEqual(params.writes, [])
    self.assertEqual(params.unsynced_writes, [])

    original_commit = provider._commit_longitudinal_metadata
    commits = 0

    def fail_final_commit(metadata):
      nonlocal commits
      commits += 1
      return original_commit(metadata) if commits == 1 else False

    with patch.object(provider, "_commit_longitudinal_metadata", side_effect=fail_final_commit):
      provider._write_longitudinal_state(0.3, 1.3, 0.7, "HONDA_CLARITY")
    self.assertIs(json.loads(metadata_path.read_text(encoding="utf-8"))["pending"], True)
    self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.0)
    self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.0, 1.0))

  def test_ineffective_param_write_is_detected_by_typed_readback(self):
    for noop_key in (
      OpendbcParamKey.HONDA_GAS_ALPHA,
      OpendbcParamKey.HONDA_GAS_FACTOR,
      OpendbcParamKey.HONDA_WIND_FACTOR,
    ):
      with self.subTest(noop_key=noop_key):
        metadata_path = self.tmp_path / f"noop-{noop_key}.json"
        params = FakeParams(values={noop_key: 0.0})
        params.noop_writes.add(str(noop_key))
        provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)

        provider._write_longitudinal_state(0.3, 1.3, 0.7, "HONDA_CLARITY")

        self.assertIs(json.loads(metadata_path.read_text(encoding="utf-8"))["pending"], True)
        self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.0)
        self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.0, 1.0))

  def test_longitudinal_persistence_never_fsyncs(self):
    params = FakeParams()
    metadata_path = self.tmp_path / "meta.json"
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)

    def no_fsync(fd):
      raise AssertionError("fsync must not be called")

    with patch.object(os, "fsync", no_fsync):
      provider._write_longitudinal_state(0.2, 1.2, 0.8, "HONDA_CLARITY")
      self.assertTrue(provider._commit_longitudinal_metadata({"pending": False}))
      provider._write_longitudinal_state(0.2, 1.2, 0.8, "HONDA_CLARITY")
    self.assertIs(json.loads(metadata_path.read_text(encoding="utf-8"))["pending"], False)
    self.assertEqual(provider.load_gas_alpha("HONDA_CLARITY"), 0.2)
    self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.2, 0.8))
    self.assertEqual(params.writes, [])

  def test_failed_replace_leaves_no_temp_file_and_state_is_retried(self):
    params = FakeParams()
    metadata_path = self.tmp_path / "meta.json"
    provider = HondaParamsProvider(params, start_worker=False, metadata_path=metadata_path)
    real_replace = os.replace

    def failing_param_replace(src, dst):
      if os.path.dirname(os.fspath(dst)) == params.directory:
        raise OSError("test replace failure")
      return real_replace(src, dst)

    with patch.object(os, "replace", failing_param_replace):
      provider._write_longitudinal_state(0.2, 1.2, 0.8, "HONDA_CLARITY")
    self.assertEqual(os.listdir(params.directory), [])
    self.assertIs(json.loads(metadata_path.read_text(encoding="utf-8"))["pending"], True)
    self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.0, 1.0))

    provider._write_longitudinal_state(0.2, 1.2, 0.8, "HONDA_CLARITY")
    self.assertIs(json.loads(metadata_path.read_text(encoding="utf-8"))["pending"], False)
    self.assertEqual(provider.load_longitudinal_factors("HONDA_CLARITY"), (1.2, 0.8))

  def test_opendbc_and_all_production_callers_use_only_the_typed_boundary(self):
    repository_root = Path(__file__).resolve().parents[3]
    opendbc_root = repository_root / "opendbc_repo" / "opendbc"
    for path in opendbc_root.rglob("*.py"):
      if "tests" in path.parts:
        continue
      source = path.read_text(encoding="utf-8")
      self.assertNotIn("openpilot.common.params", source, str(path))

    nrdr_source = (repository_root / "openpilot/nrdr/car/opendbc.py").read_text(encoding="utf-8")
    host_source = (repository_root / "openpilot/sunnypilot/selfdrive/car/opendbc_config.py").read_text(encoding="utf-8")
    for host_owned_name in (
      "HondaEnforceStockLongitudinal",
      "HyundaiLongitudinalTuning",
      "SubaruStopAndGo",
      "TeslaCoopSteering",
      "ToyotaEnforceStockLongitudinal",
      "HondaCarConfig",
      "HyundaiCarConfig",
      "SubaruCarConfig",
      "TeslaCarConfig",
      "ToyotaCarConfig",
      "SunnypilotCarConfig",
    ):
      with self.subTest(host_owned_name=host_owned_name):
        self.assertNotIn(host_owned_name, nrdr_source)
        self.assertIn(host_owned_name, host_source)
    self.assertNotIn("openpilot.sunnypilot", nrdr_source)
    self.assertIn("build_nrdr_honda_config", host_source)

    caller_expectations = {
      "openpilot/selfdrive/car/card.py": "build_sunnypilot_car_config(self.params)",
      "openpilot/selfdrive/controls/controlsd.py": "build_sunnypilot_car_config(self.params)",
      "openpilot/selfdrive/test/process_replay/process_replay.py": "build_sunnypilot_car_config(params)",
      "openpilot/nrdr/features/services/car_tune_report.py": "build_sunnypilot_car_config(self.params, start_worker=False)",
      "openpilot/nrdr/ui/settings/lateral_tuning.py": "build_sunnypilot_car_config(ui_state.params, start_worker=False)",
    }
    for relative_path, seam in caller_expectations.items():
      with self.subTest(relative_path=relative_path):
        source = (repository_root / relative_path).read_text(encoding="utf-8")
        self.assertTrue(
          "from openpilot.sunnypilot.selfdrive.car.opendbc_config import build_sunnypilot_car_config" in source
          or "CI.interface_config" in source
          or "sunnypilot_interfaces.initialize_params" in source,
        )
        self.assertIn(seam, source)
        if relative_path.startswith("openpilot/selfdrive/"):
          self.assertNotIn("from openpilot.nrdr.car.opendbc import", source)

    legacy_source = (repository_root / "openpilot/sunnypilot/selfdrive/car/interfaces.py").read_text(encoding="utf-8")
    self.assertNotIn("init_params_list_sp", legacy_source)
    self.assertIn("from openpilot.sunnypilot.selfdrive.car.opendbc_config import build_sunnypilot_car_config", legacy_source)
    self.assertIn("return build_sunnypilot_car_config(params)", legacy_source)

    explicit_host_reconstruction = sorted(
      str(path.relative_to(repository_root)).replace("\\", "/")
      for path in (repository_root / "openpilot/nrdr").rglob("*.py")
      if "tests" not in path.parts and "openpilot.sunnypilot.selfdrive.car.opendbc_config" in path.read_text(encoding="utf-8")
    )
    self.assertEqual(explicit_host_reconstruction, [
      "openpilot/nrdr/features/services/car_tune_report.py",
      "openpilot/nrdr/ui/settings/lateral_tuning.py",
    ])

  def test_live_snapshot_is_plain_immutable_typed_data(self):
    provider = HondaParamsProvider(FakeParams(), start_worker=False, metadata_path=self.tmp_path / "meta.json")
    tuning = provider.get_live_tuning()
    self.assertSetEqual(set(asdict(tuning)), {field.name for field in tuning.__dataclass_fields__.values()})
    with self.assertRaises((AttributeError, TypeError)):
      tuning.lpf_tau_highway = 1.0
