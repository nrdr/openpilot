import struct
import unittest
from types import SimpleNamespace

from opendbc.sunnypilot.car.honda.values_ext import HondaFlagsSP
from openpilot.nrdr.features.lateral.steer_ratio_tuning import resolve_steer_ratio_selection
from openpilot.nrdr.features.services.car_tune_report import CarTuneReporter, _longitudinal_pid_info


class TestCarTuneReporter(unittest.TestCase):

  @staticmethod
  def _interpolated_reporter(enabled, device_yaw=None, controller=0):
    values = {
      "NrdrDeviceYawCorrection": device_yaw,
      "NrdrLateralController": controller,
      "NrdrInterpolatedTorqueShare": "60",
      "NrdrInterpolatedTorqueLatAccelFactor": "5.0",
      "NrdrInterpolatedTorqueFriction": "0.50",
      "NrdrInterpolatedTorqueFrictionStandard": "0.30",
      "NrdrInterpolatedTorqueFrictionHighway": "0.12",
    }
    params = SimpleNamespace(
      get_bool=lambda key: enabled if key == "NrdrInterpolatedTorquePifBlend" else False,
      get=lambda key, **_kwargs: values.get(key),
    )
    reporter = CarTuneReporter(params)
    reporter._cp_sp = lambda: SimpleNamespace(flags=HondaFlagsSP.EPS_MODIFIED.value)
    return reporter

  @staticmethod
  def _interpolated_cp():
    return SimpleNamespace(
      brand="honda",
      carFingerprint="HONDA_CIVIC",
      lateralTuning=SimpleNamespace(which=lambda: "pid"),
    )

  @staticmethod
  def _steer_ratio_selection(mode, fingerprint="HONDA_CLARITY", brand="honda"):
    CP = SimpleNamespace(brand=brand, carFingerprint=fingerprint, steerRatio=16.5, carFw=[])
    return resolve_steer_ratio_selection(CP, {
      "NrdrSteerRatioMode": mode,
      "NrdrSteerRatioManualCenter": 15.38,
      "NrdrSteerRatioManualFinal": 10.93,
    })

  def test_static_pid_base_is_reported_for_all_speeds(self):
    pid = SimpleNamespace(kpV=[0.03], kiV=[0.01], kf=0.000012, kfV=[])
    CP = SimpleNamespace(lateralTuning=SimpleNamespace(which=lambda: "pid", pid=pid))

    self.assertEqual(
      CarTuneReporter(params=None)._pid_info(CP),
      ("P 0.03 | I 0.01", "0.000012", "all speeds"),
    )

  def test_mixed_pid_base_reports_feedforward_schedule_separately(self):
    pid = SimpleNamespace(
      kpV=[0.2],
      kiV=[0.05],
      kf=0.0000036,
      kfV=[0.0000024, 0.0000018, 0.0000036, 0.000006],
    )
    CP = SimpleNamespace(lateralTuning=SimpleNamespace(which=lambda: "pid", pid=pid))

    self.assertEqual(
      CarTuneReporter(params=None)._pid_info(CP),
      ("P 0.2 | I 0.05", "0.0000024/0.0000018/0.0000036/0.000006", "P/I all speeds | F 0 / <25 / 25 / 50 mph"),
    )

  def test_legacy_blend_settings_do_not_change_fixed_report(self):
    for legacy_enabled in (False, True):
      report, effective = self._interpolated_reporter(legacy_enabled)._interpolated_torque_pif_info(self._interpolated_cp())
      self.assertTrue(effective)
      self.assertEqual(report, "Fixed 1% torque / 99% PIF | LAF 10 | friction 1/1/1 | optimized lane changes bypass blend")
      self.assertNotIn("60%", report)
      self.assertNotIn("NNLC", report)

  def test_device_yaw_switch_and_full_yaw_controller_are_reported_separately(self):
    for enabled, controller, expected in ((False, 0, False), (True, 0, True), (True, 1, False), (True, "1", False)):
      with self.subTest(enabled=enabled, controller=controller):
        reporter = self._interpolated_reporter(True, device_yaw=enabled, controller=controller)
        report, effective = reporter._interpolated_torque_pif_info(self._interpolated_cp())
        self.assertEqual(effective, expected)
        self.assertEqual("Fixed 1%" in report, expected)

  def test_small_scalar_feedforward_never_uses_exponent_notation(self):
    pid = SimpleNamespace(kpV=[0.2], kiV=[0.05], kf=0.0000036, kfV=[])
    CP = SimpleNamespace(lateralTuning=SimpleNamespace(which=lambda: "pid", pid=pid))

    self.assertEqual(
      CarTuneReporter(params=None)._pid_info(CP),
      ("P 0.2 | I 0.05", "0.0000036", "all speeds"),
    )

  def test_float32_noise_does_not_leak_into_feedforward_output(self):
    noisy_float32 = struct.unpack("f", struct.pack("f", 0.00006))[0]
    pid = SimpleNamespace(kpV=[0.2], kiV=[0.05], kf=noisy_float32, kfV=[])
    CP = SimpleNamespace(lateralTuning=SimpleNamespace(which=lambda: "pid", pid=pid))

    self.assertEqual(
      CarTuneReporter(params=None)._pid_info(CP),
      ("P 0.2 | I 0.05", "0.00006", "all speeds"),
    )

  def test_zero_feedforward_is_reported_without_exponent_notation(self):
    pid = SimpleNamespace(kpV=[0.2], kiV=[0.05], kf=-0.0, kfV=[])
    CP = SimpleNamespace(lateralTuning=SimpleNamespace(which=lambda: "pid", pid=pid))

    self.assertEqual(
      CarTuneReporter(params=None)._pid_info(CP),
      ("P 0.2 | I 0.05", "0", "all speeds"),
    )

  def test_deprecated_longitudinal_feedforward_uses_decimal_output(self):
    noisy_float32 = struct.unpack("f", struct.pack("f", 0.00006))[0]
    longitudinal = SimpleNamespace(
      deprecated=SimpleNamespace(kpV=[0.4], kf=noisy_float32),
      kiV=[0.05],
    )

    self.assertEqual(_longitudinal_pid_info(longitudinal), "P 0.4 | I 0.05 | F 0.00006")

  def test_atm_report_shows_only_the_platform_ratio(self):
    cp = SimpleNamespace(brand="honda", steerControlType="angle", steerRatio=17.47, carFingerprint="HONDA_PILOT")
    selection = resolve_steer_ratio_selection(cp, {"NrdrSteerRatioMode": 1})
    report = CarTuneReporter._steer_ratio_info(selection)
    self.assertIn("ATM (Firmware) | fixed 17.47:1", report)
    self.assertNotIn("PTM", report)

  def test_steer_ratio_report_names_selected_and_effective_manual_geometry(self):
    report = CarTuneReporter._steer_ratio_info(self._steer_ratio_selection(0))

    self.assertIn("selected Manual override | effective Manual override", report)
    self.assertIn("15.38 center -> 10.93 final by 250 deg", report)
    self.assertIn("no lane fade", report)

  def test_steer_ratio_report_exposes_raw_provenance_and_clamped_tail(self):
    report = CarTuneReporter._steer_ratio_info(self._steer_ratio_selection(2))

    self.assertIn("selected NRDR measured-angle curve | effective NRDR measured-angle curve", report)
    self.assertIn("audited near-lock anchor 435.7 deg (VM ratio 14.165673), endpoint-clamped", report)
    self.assertIn("54f74ae3e5973aa681904780f8cac140870a2b5f", report)
    self.assertIn("8a96cab2b8d5fcfa055709e997bea38e3f5724b0", report)

  def test_steer_ratio_report_makes_unsupported_mode_fallback_explicit(self):
    report = CarTuneReporter._steer_ratio_info(self._steer_ratio_selection(2, "HONDA_CIVIC_BOSCH"))

    self.assertIn("selected NRDR measured-angle curve | effective Comma steer-ratio learner", report)
    self.assertIn("No matching NRDR measured curve exists", report)
    self.assertIn("CP 16.5", report)

  def test_civic_draft_report_does_not_claim_clarity_near_lock_evidence(self):
    CP = SimpleNamespace(brand="honda", carFingerprint="HONDA_CIVIC", steerRatio=15.38,
                         carFw=[SimpleNamespace(ecu="eps", fwVersion=b"39990-TEG-A010")])
    selection = resolve_steer_ratio_selection(CP, {"NrdrSteerRatioMode": 2})
    report = CarTuneReporter._steer_ratio_info(selection)
    for text in ("provisional v0", "3.292-58.671 deg", "nearest anchor held, unmeasured",
                 "no live learning", "not road-validated", "15.8207->14.7617"):
      self.assertIn(text, report)
    self.assertNotIn("audited near-lock", report)
    self.assertNotIn("435.7", report)


if __name__ == "__main__":
  unittest.main()
