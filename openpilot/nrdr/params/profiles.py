"""Versioned nrdr parameter profiles and their one-shot application contract.

This module is intentionally safe to import before the native Params library is
built. Runtime Params and lateral-feature dependencies are loaded only by the
functions that need them.
"""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Protocol

from openpilot.nrdr.params.generated.keys import NrdrParamKey


type ProfileValue = bool | int | float


class ProfileParamStore(Protocol):
  def get_bool(self, key: str) -> bool: ...
  def get(self, key: str, *, return_default: bool = False): ...
  def get_param_path(self, key: str = "") -> str: ...
  def put_bool(self, key: str, value: bool, *, block: bool = False): ...
  def put(self, key: str, value, *, block: bool = False): ...


@dataclass(frozen=True)
class HandcraftedLateralProfile:
  name: str
  fingerprint: str
  version: int
  values: tuple[tuple[str, ProfileValue], ...]


class HandcraftedLateralUnavailableError(RuntimeError):
  pass


class HandcraftedLateralUnsafeStateError(RuntimeError):
  """Applying failed and the controller's safe pending state could not be verified."""


HONDA_TORQUE_MOD_HANDCRAFTED_FINGERPRINTS = (
  "HONDA_ACCORD",
  "HONDA_CIVIC",
  "HONDA_CIVIC_BOSCH",
  "HONDA_CIVIC_BOSCH_DIESEL",
  "HONDA_CLARITY",
  "HONDA_CRV_5G",
  "HONDA_INSIGHT",
)

# These settings are owned by the base/SunnyPilot registry. Keep borrowed keys
# explicit so the preset cannot silently expand its write boundary.
HANDCRAFTED_EXTERNAL_PARAM_KEYS = frozenset((
  "LagdToggle", "LagdToggleDelay", "TorqueControlTune", "LateralJerkTorqueController",
  "TorqueParamsOverrideEnabled", "TorqueParamsOverrideFriction", "TorqueParamsOverrideLatAccelFactor",
  "LaneCentering", "LaneCenteringE2EAuthority", "LaneCenteringPauseOnSignal", "LaneCenterOffset",
))

# Immutable historical values retained for provenance and import compatibility;
# the active capability-scoped recipe is defined below.
HONDA_TORQUE_MOD_HANDCRAFTED_VALUES = (
  (NrdrParamKey.NRDR_STAR_PILOT_PID.value, False),
  (NrdrParamKey.NRDR_LEARN_STIFFNESS.value, True),
  (NrdrParamKey.NRDR_LEARN_ANGLE_OFFSET.value, True),
  (NrdrParamKey.LAT_P_SCALE_LOW_SPEED.value, 100),
  (NrdrParamKey.LAT_I_SCALE_LOW_SPEED.value, 100),
  (NrdrParamKey.LAT_F_SCALE_LOW_SPEED.value, 100),
  (NrdrParamKey.LAT_P_SCALE_STANDARD.value, 100),
  (NrdrParamKey.LAT_I_SCALE_STANDARD.value, 100),
  (NrdrParamKey.LAT_F_SCALE_STANDARD.value, 100),
  (NrdrParamKey.LAT_P_SCALE_HIGHWAY.value, 100),
  (NrdrParamKey.LAT_I_SCALE_HIGHWAY.value, 100),
  (NrdrParamKey.LAT_F_SCALE_HIGHWAY.value, 100),
  (NrdrParamKey.NRDR_LAT_RATE_DAMPING.value, 0),
  (NrdrParamKey.NRDR_LAT_RATE_DAMPING_FADE_SPEED.value, 30),
  (NrdrParamKey.HONDA_CENTER_SCALE.value, 1.0),
  (NrdrParamKey.HONDA_CENTER_BOOST_THRESHOLD.value, 3.0),
  (NrdrParamKey.HONDA_CENTER_BOOST_MIN_SPEED.value, 50),
  (NrdrParamKey.NRDR_LAT_STICTION.value, True),
  (NrdrParamKey.NRDR_NNLC_ENABLED.value, False),
  (NrdrParamKey.NRDR_TUNE_LEARNER.value, False),
  (NrdrParamKey.NRDR_TUNE_LEARNER_STRENGTH.value, 0),
  (NrdrParamKey.NRDR_TUNE_LEARNER_RATE.value, 10),
  (NrdrParamKey.NRDR_INCREASE_OVERRIDE_TOLERANCE.value, False),
  (NrdrParamKey.NRDR_DRIVER_OVERRIDE_THRESHOLD.value, 2000),
  (NrdrParamKey.NRDR_OVERRIDE_THRESHOLD_CENTER_BOOST.value, 1200),
  (NrdrParamKey.HONDA_DRIVER_ASSIST_DURING_OVERRIDE.value, False),
  (NrdrParamKey.HONDA_OVERRIDE_FADE_DOWN_SECS.value, 0.0),
  (NrdrParamKey.HONDA_OVERRIDE_FADE_UP_SECS.value, 1.0),
  (NrdrParamKey.HONDA_OVERRIDE_TORQUE_SCALE.value, 0),
  (NrdrParamKey.HONDA_TORQUE_LOW_PASS_FILTER.value, True),
  (NrdrParamKey.HONDA_LPF_TAU_LOW_SPEED.value, 0.1),
  (NrdrParamKey.HONDA_LPF_TAU_STANDARD.value, 0.1),
  (NrdrParamKey.HONDA_LPF_TAU_HIGHWAY.value, 0.05),
  (NrdrParamKey.HONDA_STEER_DELTA_LIMITER.value, False),
  (NrdrParamKey.HONDA_STEER_DELTA_UP.value, 4.0),
  (NrdrParamKey.HONDA_STEER_DELTA_DOWN.value, 4.0),
  ("LagdToggle", False),
  ("LagdToggleDelay", 0.5),
)

# Exact 47-key local-date 2026-08-28 Clarity snapshot. Sealed oracle:
# CURRENT_CLARITY_47_ORACLE.json SHA-256
# d9bea117c3ef7a30c8f67c809b386f35e89fd2ba1158dbe7cb30b1b6ded5c97a.
# Canonical manifest SHA-256
# bd8b0ebfc10342ff6405c50659eeb24645439d4f06ea4a145ca25dfa998a8e3d.
# Values are copied exactly from the current device snapshot. The registry's
# fresh-install friction defaults intentionally remain .12 / .10 / .06.
CLARITY_HANDCRAFTED_LATERAL_VALUES_V17 = (
  (NrdrParamKey.NRDR_STAR_PILOT_PID.value, False),
  (NrdrParamKey.NRDR_LEARN_STIFFNESS.value, True),
  (NrdrParamKey.NRDR_LEARN_ANGLE_OFFSET.value, True),
  (NrdrParamKey.LAT_P_SCALE_LOW_SPEED.value, 100),
  (NrdrParamKey.LAT_I_SCALE_LOW_SPEED.value, 100),
  (NrdrParamKey.LAT_F_SCALE_LOW_SPEED.value, 100),
  (NrdrParamKey.LAT_P_SCALE_STANDARD.value, 100),
  (NrdrParamKey.LAT_I_SCALE_STANDARD.value, 100),
  (NrdrParamKey.LAT_F_SCALE_STANDARD.value, 100),
  (NrdrParamKey.LAT_P_SCALE_HIGHWAY.value, 100),
  (NrdrParamKey.LAT_I_SCALE_HIGHWAY.value, 100),
  (NrdrParamKey.LAT_F_SCALE_HIGHWAY.value, 100),
  (NrdrParamKey.NRDR_LAT_RATE_DAMPING.value, 0),
  (NrdrParamKey.NRDR_LAT_RATE_DAMPING_FADE_SPEED.value, 60),
  (NrdrParamKey.HONDA_CENTER_SCALE.value, 0.0),
  (NrdrParamKey.HONDA_CENTER_BOOST_THRESHOLD.value, 5.0),
  (NrdrParamKey.HONDA_CENTER_BOOST_MIN_SPEED.value, 0),
  (NrdrParamKey.NRDR_LAT_STICTION.value, True),
  (NrdrParamKey.NRDR_NNLC_ENABLED.value, False),
  (NrdrParamKey.NRDR_TUNE_LEARNER.value, False),
  (NrdrParamKey.NRDR_TUNE_LEARNER_STRENGTH.value, 0),
  (NrdrParamKey.NRDR_TUNE_LEARNER_RATE.value, 10),
  (NrdrParamKey.NRDR_INCREASE_OVERRIDE_TOLERANCE.value, False),
  (NrdrParamKey.NRDR_DRIVER_OVERRIDE_THRESHOLD.value, 1200),
  (NrdrParamKey.NRDR_OVERRIDE_THRESHOLD_CENTER_BOOST.value, 1200),
  (NrdrParamKey.HONDA_DRIVER_ASSIST_DURING_OVERRIDE.value, False),
  (NrdrParamKey.HONDA_OVERRIDE_FADE_DOWN_SECS.value, 0.0),
  (NrdrParamKey.HONDA_OVERRIDE_FADE_UP_SECS.value, 1.0),
  (NrdrParamKey.HONDA_OVERRIDE_TORQUE_SCALE.value, 0),
  (NrdrParamKey.HONDA_TORQUE_LOW_PASS_FILTER.value, True),
  (NrdrParamKey.HONDA_LPF_TAU_LOW_SPEED.value, 0.1),
  (NrdrParamKey.HONDA_LPF_TAU_STANDARD.value, 0.09),
  (NrdrParamKey.HONDA_LPF_TAU_HIGHWAY.value, 0.07),
  (NrdrParamKey.HONDA_STEER_DELTA_LIMITER.value, False),
  (NrdrParamKey.HONDA_STEER_DELTA_UP.value, 4.0),
  (NrdrParamKey.HONDA_STEER_DELTA_DOWN.value, 4.0),
  ("LagdToggle", False),
  ("LagdToggleDelay", 0.05),
  (NrdrParamKey.NRDR_STEER_RATIO_MODE.value, 3),
  (NrdrParamKey.NRDR_STEER_RATIO_MANUAL_CENTER.value, 20.0),
  (NrdrParamKey.NRDR_STEER_RATIO_MANUAL_FINAL.value, 13.75),
  (NrdrParamKey.NRDR_INTERPOLATED_TORQUE_PIF_BLEND.value, True),
  (NrdrParamKey.NRDR_INTERPOLATED_TORQUE_SHARE.value, 75),
  (NrdrParamKey.NRDR_INTERPOLATED_TORQUE_LAT_ACCEL_FACTOR.value, 10.0),
  (NrdrParamKey.NRDR_INTERPOLATED_TORQUE_FRICTION.value, 0.12),
  (NrdrParamKey.NRDR_INTERPOLATED_TORQUE_FRICTION_STANDARD.value, 0.10),
  (NrdrParamKey.NRDR_INTERPOLATED_TORQUE_FRICTION_HIGHWAY.value, 0.09),
)


def _build_legacy_honda_profile(fingerprint: str) -> HandcraftedLateralProfile:
  if fingerprint not in HONDA_TORQUE_MOD_HANDCRAFTED_FINGERPRINTS:
    raise ValueError(f"unsupported handcrafted-lateral fingerprint: {fingerprint}")
  if fingerprint == "HONDA_CLARITY":
    return HandcraftedLateralProfile(
      name="Honda Clarity Current Lateral 2026-08-28",
      fingerprint=fingerprint,
      version=17,
      values=CLARITY_HANDCRAFTED_LATERAL_VALUES_V17,
    )
  return HandcraftedLateralProfile(
    name="Honda Clarity-Derived Road-Tested 2026-08-28 (steer ratio independent)",
    fingerprint=fingerprint,
    version=15,
    values=HONDA_TORQUE_MOD_HANDCRAFTED_VALUES,
  )


# Historical exports remain immutable records, not the active apply recipe.
CLARITY_CURRENT_LATERAL_2026_08_28 = _build_legacy_honda_profile("HONDA_CLARITY")
CLARITY_ROAD_TESTED_2026_08_21 = CLARITY_CURRENT_LATERAL_2026_08_28

HANDCRAFTED_LATERAL_VERSION = 25
SETTINGS_DEFAULTS_VERSION = 1
# Owner-approved preferences, 2026-11-14. No installation, recording, privacy,
# remote-access, model selection, calibration, or learned-state keys.
SHARED_RECOMMENDED_VALUES = (
  ("QuietMode", False), ("ExperimentalMode", True), ("AccelBoostSP", True),
  ("DynamicExperimentalControl", False), ("SmartCruiseControlVision", False), ("SmartCruiseControlMap", False),
  ("LongitudinalPersonality", 3), ("SpeedLimitMode", 2), ("SpeedLimitOffsetType", 1),
  ("SpeedLimitPolicy", 3), ("SpeedLimitValueOffset", 5),
  ("CustomAccIncrementsEnabled", True), ("CustomAccShortPressIncrement", 5), ("CustomAccLongPressIncrement", 1),
  ("LaneTurnDesire", True), ("LaneTurnValue", 20.0), ("AutoLaneChangeTimer", 1),
  ("BlindSpot", True), ("RoadEdgeLaneChangeEnabled", True),
  ("GreenLightAlert", True), ("LeadDepartAlert", True), ("TorqueBar", True), ("StandstillTimer", True),
  ("RoadNameToggle", True), ("ShowTurnSignals", True), ("TrueVEgoUI", False), ("HideVEgoUI", False),
  ("RainbowMode", False), ("RocketFuel", True), ("ShowAdvancedControls", True),
  ("ChevronInfo", 4), ("DevUIInfo", 3), ("NrdrConfidenceBall", False), ("NrdrDeveloperSidebar", True),
  ("NrdrEngagementSoundPack", 1), ("OnroadScreenOffBrightness", 1), ("OnroadScreenOffTimer", 15),
  ("InteractivityTimeout", 120), ("ScreenSaverEnabled", True), ("ScreenSaverTimeout", 300),
  ("DisengageOnAccelerator", False), ("Mads", True), ("MadsMainCruiseAllowed", False),
  ("MadsSteeringMode", 0), ("MadsUnifiedEngagementMode", True),
  ("BlinkerLateralReengageDelay", 0), ("BlinkerMinLateralControlSpeed", 20), ("BlinkerPauseLateralControl", 0),
)
HONDA_LONGITUDINAL_RECOMMENDED_VALUES = (
  ("NrdrHondaWindBrake", False), ("StaticFeedforwardLong", False), ("NrdrHondaFullBrakeAuthority", True),
  ("LongPidTuneScaleAggressive", 100), ("LongPidTuneScaleStandard", 100),
  ("LongPidTuneScaleRelaxed", 100), ("LongPidTuneScaleEcon", 100),
  ("NrdrCruiseMismatchCorrection", 100.0), ("NrdrStandstillGapExtra", 1.0),
  ("HondaStoppingDecelRate", 30), ("HondaStopAccel", -2.0), ("HondaStoppingDecelRateLong", 0.3),
  ("HondaVEgoStarting", 0.5), ("HondaVEgoStopping", 0.5),
)
HANDCRAFTED_EXTERNAL_PARAM_KEYS |= frozenset(key for key, _ in SHARED_RECOMMENDED_VALUES)


def recommended_shared_values():
  from openpilot.nrdr.hooks.driver_monitoring import monitoring_customization_available
  timing = (("NrdrDriverMonitoringReminderPercent", 250),) if monitoring_customization_available() else ()
  return SHARED_RECOMMENDED_VALUES + timing


def recommended_longitudinal_controller(CP, CP_SP):
  from opendbc.car.honda.values import HondaFlags
  from openpilot.nrdr.params.longitudinal_controller import LongitudinalController
  if CP.brand != "honda":
    return None
  return (LongitudinalController.PERSONAL_PEDAL if CP.flags & HondaFlags.NIDEC and CP_SP.enableGasInterceptor
          else LongitudinalController.MVL)


def vehicle_defaults_pending(params, fingerprint):
  applied = params.get("NrdrVehicleDefaultsApplied") or {}
  return applied.get(str(fingerprint), 0) < SETTINGS_DEFAULTS_VERSION


# Owner-approved C4 lateral snapshot, 2026-11-05. Personal learned geometry is
# deliberately excluded. PTM Controller is added only after exact admission.
CIVIC_DIALED_SETTINGS_SHA256 = "c1faf2291527061621c7bdbb2679fd8f90cfa00f0b8acd08fdd27e5ee9770074"
COMMON_HANDCRAFTED_VALUES = (
  ("LaneGuidanceMode", 2), ("LaneCentering", False), ("LaneCenteringStrength", 1.0),
  ("LaneCenteringMinSpeed", 12), ("LaneCenteringE2EAuthority", 0.0),
  ("LaneCenteringPauseOnSignal", True), ("LaneCenterOffset", 0.0),
  ("LagdToggle", False), ("LagdToggleDelay", 0.05),
)
HONDA_PID_HANDCRAFTED_VALUES = tuple(
  (f"Lat{term}Scale{band}", value)
  for band, feedforward in (("LowSpeed", 100), ("Standard", 150), ("Highway", 200))
  for term, value in (("P", 100), ("I", 100), ("F", feedforward))
) + (
  ("NrdrLatStiction", False), ("NrdrOptimizedLaneChanges", True),
  ("NrdrLatRateDampingLowSpeed", 0), ("NrdrLatRateDampingStandard", 0), ("NrdrLatRateDampingHighway", 0),
  ("HondaCenterScale", 0.0), ("HondaCenterBoostThreshold", 5.0), ("HondaCenterBoostMinSpeed", 0),
  ("NrdrTuneLearner", False), ("NrdrTuneLearnerStrength", 0), ("NrdrTuneLearnerRate", 10),
)
HONDA_FILTER_HANDCRAFTED_VALUES = (
  ("NrdrDriverOverrideThreshold", 1200), ("NrdrOverrideThresholdCenterBoost", 1200),
  ("HondaDriverAssistDuringOverride", True), ("HondaOverrideFadeUpSecs", 1.0),
  ("HondaOverrideFadeDownSecs", 0.10), ("HondaOverrideTorqueScale", 0),
  ("HondaTorqueLowPassFilter", True), ("HondaLpfTauLowSpeed", 0.10),
  ("HondaLpfTauStandard", 0.02), ("HondaLpfTauHighway", 0.0),
  ("HondaSteerDeltaLimiter", False), ("HondaSteerDeltaUp", 4.0), ("HondaSteerDeltaDown", 4.0),
)
# Strength/friction stay internal constants; only the bypass is user-facing.
HYBRID_HANDCRAFTED_VALUES = (("NrdrDeviceYawCorrection", True),)
FIRMWARE_HANDCRAFTED_VALUES = (
  ("NrdrSteerRatioHybrid", False), ("NrdrSteerRatioMode", 3), ("NrdrLateralController", 1),
  ("NrdrSteerRatioModelBlend", True),
)
FIRMWARE_DEFAULTS_KEY = "NrdrSuggestedDefaultsPending"
TORQUE_HANDCRAFTED_VALUES = (
  ("TorqueParamsOverrideEnabled", False), ("TorqueParamsOverrideLatAccelFactor", 2.5),
  ("TorqueParamsOverrideFriction", 0.1), ("TorqueControlTune", 0.0), ("LateralJerkTorqueController", False),
)


def _make_profile(fingerprint: str, values: tuple[tuple[str, ProfileValue], ...], scope: str) -> HandcraftedLateralProfile:
  # These checks apply to every future recipe, not just this captured snapshot.
  if len(values) != len(dict(values)):
    raise ValueError("duplicate handcrafted-lateral setting")
  if any("Calibration" in key or key in ("NrdrLearnStiffness", "NrdrLearnAngleOffset") or
         ("SteerRatio" in key and (key, value) not in (*FIRMWARE_HANDCRAFTED_VALUES, ("NrdrSteerRatioMode", 1)))
         for key, value in values):
    raise ValueError("handcrafted preset must preserve vehicle geometry and calibration")
  return HandcraftedLateralProfile(f"Suggested PTM settings 2026-11-14 ({scope})", fingerprint,
                                  HANDCRAFTED_LATERAL_VERSION, values)


HANDCRAFTED_LATERAL_PROFILES = {
  fingerprint: _make_profile(
    fingerprint, COMMON_HANDCRAFTED_VALUES + HONDA_FILTER_HANDCRAFTED_VALUES + HONDA_PID_HANDCRAFTED_VALUES + HYBRID_HANDCRAFTED_VALUES +
    (TORQUE_HANDCRAFTED_VALUES if fingerprint == "HONDA_CLARITY" else ()),
    "Honda hybrid",
  )
  for fingerprint in HONDA_TORQUE_MOD_HANDCRAFTED_FINGERPRINTS
}

_REQUEST_KEY = NrdrParamKey.NRDR_HANDCRAFTED_LATERAL_TUNE.value
_CONTEXT_KEY = "NrdrHandcraftedLateralRequest"
_STATUS_KEY = NrdrParamKey.NRDR_CAR_HANDCRAFTED_INFO.value
_BLEND_KEY = NrdrParamKey.NRDR_INTERPOLATED_TORQUE_PIF_BLEND.value
_ENABLE_LAST_KEYS = ("NrdrSteerRatioHybrid", "LaneCentering", "LaneGuidanceMode", "NrdrLateralController")


def _profile_value_enables(key: str, value: ProfileValue | None) -> bool:
  return (key == "LaneGuidanceMode" and value in (1, 2)) or (key == "NrdrLateralController" and value == 1) or value is True


def _profile_disabled_value(key: str) -> ProfileValue:
  return 0 if key in ("LaneGuidanceMode", "NrdrLateralController") else False


def _params_or_default(params: ProfileParamStore | None) -> ProfileParamStore:
  if params is not None:
    return params
  from openpilot.common.params import Params
  return Params()


def get_handcrafted_lateral_profile(fingerprint: str, CP=None, CP_SP=None) -> HandcraftedLateralProfile | None:
  """Resolve consumed settings only; a fingerprint-only lookup is informational.

  All application paths pass authoritative CP/CP_SP. The historical Honda map
  remains available to callers describing the full hybrid preset before boot.
  """
  if CP is None:
    return HANDCRAFTED_LATERAL_PROFILES.get(str(fingerprint))
  identity = confirmed_vehicle_identity(CP)
  if identity is None or identity[0] != str(fingerprint) or identity[1] == "mock" or getattr(CP, "notCar", False):
    return None
  brand = identity[1]
  if brand == "honda" and CP_SP is None:
    return None
  mode = str(getattr(CP, "steerControlType", ""))
  try:
    lateral_kind = CP.lateralTuning.which()
  except (AttributeError, TypeError):
    return None
  if mode not in ("torque", "angle", "curvature") or lateral_kind not in ("pid", "torque", "indi", "lqr"):
    return None

  values = COMMON_HANDCRAFTED_VALUES + recommended_shared_values()
  controller = recommended_longitudinal_controller(CP, CP_SP)
  if controller is not None:
    values += HONDA_LONGITUDINAL_RECOMMENDED_VALUES + (
      ("HondaLiveLearningGas", controller == 1), ("NrdrHondaPcmMode", 0), ("NrdrLongitudinalController", int(controller)),
    )
  scopes = ["lane centering / live delay"]
  if mode == "torque" and lateral_kind == "torque":
    values += TORQUE_HANDCRAFTED_VALUES
    scopes.append("native torque options")
  if brand == "honda" and mode == "torque":
    from openpilot.nrdr.features.lateral.capabilities import supports_interpolated_torque_pif
    from openpilot.nrdr.features.lateral.controller_selection import firmware_controller_profile
    from openpilot.nrdr.features.lateral.steer_ratio_tuning import get_steer_ratio_metadata
    hybrid = supports_interpolated_torque_pif(CP, CP_SP)
    values += HONDA_FILTER_HANDCRAFTED_VALUES
    pid_path = lateral_kind == "pid" or (fingerprint == "HONDA_CLARITY" and lateral_kind == "torque")
    if pid_path and (hybrid or get_steer_ratio_metadata(fingerprint) is not None):
      values += HONDA_PID_HANDCRAFTED_VALUES
      scopes.append("Honda PID")
    if hybrid:
      values += HYBRID_HANDCRAFTED_VALUES
      scopes.append("fixed 1% torque / 99% PIF")
    if firmware_controller_profile(CP, CP_SP) is not None:
      values += FIRMWARE_HANDCRAFTED_VALUES
      scopes = [scope for scope in scopes if scope != "fixed 1% torque / 99% PIF"]
      scopes.append("matched PTM Controller / firmware steer ratio")
    else:
      values += (("NrdrSteerRatioMode", 1), ("NrdrSteerRatioModelBlend", True))
  return _make_profile(str(fingerprint), values, ", ".join(scopes))


def confirmed_vehicle_identity(CP, fingerprint: str | None = None,
                               brand: str | None = None, *,
                               selection_present: bool | None = None) -> tuple[str, str] | None:
  """Resolve authoritative CP identity only when any selected car agrees."""
  if CP is None:
    return None
  detected_fingerprint = str(getattr(CP, "carFingerprint", "") or "")
  detected_brand = str(getattr(CP, "brand", "") or "").lower()
  selected_fingerprint = str(fingerprint or "")
  selected_brand = str(brand or "").lower()
  if selection_present is None:
    selection_present = fingerprint is not None or brand is not None
  if not detected_fingerprint or not detected_brand:
    return None
  if selection_present:
    if not selected_fingerprint or not selected_brand:
      return None
    if selected_fingerprint != detected_fingerprint or selected_brand != detected_brand:
      return None
  return detected_fingerprint, detected_brand


def handcrafted_lateral_profile_supported(CP, CP_SP, fingerprint: str | None = None,
                                           brand: str | None = None, *,
                                           selection_present: bool | None = None) -> bool:
  """Return whether confirmed vehicle identity has a compatible preset subset."""
  identity = confirmed_vehicle_identity(
    CP, fingerprint, brand, selection_present=selection_present,
  )
  if identity is None:
    return False
  return get_handcrafted_lateral_profile(identity[0], CP, CP_SP) is not None


def _canonical(value) -> str:
  return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _request_context(CP, CP_SP, profile: HandcraftedLateralProfile) -> dict:
  firmware = sorted((str(getattr(fw, "ecu", "")), bytes(getattr(fw, "fwVersion", b"")).hex())
                    for fw in getattr(CP, "carFw", ()))
  return {
    "version": profile.version, "fingerprint": profile.fingerprint, "brand": str(CP.brand).lower(),
    "controller": str(CP.lateralTuning.which()), "steer_control_type": str(CP.steerControlType),
    "flags_sp": int(getattr(CP_SP, "flags", 0)),
    "firmware_sha256": hashlib.sha256(_canonical(firmware).encode()).hexdigest(),
    "payload_sha256": hashlib.sha256(_canonical(dict(profile.values)).encode()).hexdigest(),
  }


def _put_context(params: ProfileParamStore, context: dict) -> None:
  params.put(_CONTEXT_KEY, context, block=True)
  if _canonical(params.get(_CONTEXT_KEY)) != _canonical(context):
    raise RuntimeError("handcrafted lateral request context readback mismatch")


def request_handcrafted_lateral_profile(CP, CP_SP, params: ProfileParamStore | None = None) -> bool:
  """Bind a fresh offroad request to this vehicle, controller and exact recipe."""
  params = _params_or_default(params)
  if not params.get_bool("IsOffroad") or params.get_bool(_REQUEST_KEY):
    return False
  present, fingerprint, brand = get_selected_car_identity(params)
  if not handcrafted_lateral_profile_supported(CP, CP_SP, fingerprint, brand, selection_present=present):
    return False
  profile = get_handcrafted_lateral_profile(str(CP.carFingerprint), CP, CP_SP)
  assert profile is not None
  _put_context(params, _request_context(CP, CP_SP, profile))
  _put_verified(params, _REQUEST_KEY, True)
  return True


def disable_suggested_settings(params: ProfileParamStore | None = None) -> None:
  """Unlock without restoring a previous tune; cancel an unconsumed request."""
  params = _params_or_default(params)
  _put_verified(params, _REQUEST_KEY, False)
  _put_context(params, {})
  _put_verified(params, "NrdrSuggestedSettings", False)


def _value_matches(actual, expected: ProfileValue) -> bool:
  return type(actual) is type(expected) and actual == expected


def handcrafted_lateral_profile_matches(profile: HandcraftedLateralProfile,
                                         params: ProfileParamStore | None = None) -> bool:
  params = _params_or_default(params)
  return all(_value_matches(params.get(key, return_default=True), value) for key, value in profile.values)


def handcrafted_lateral_success_marker(profile: HandcraftedLateralProfile) -> str:
  return f"Last applied: {profile.name} (v{profile.version}) [{profile.fingerprint}]"


def _stored_success_marker(stored) -> str | None:
  if isinstance(stored, str) and stored.startswith("Last applied:"):
    return stored.split(" | ", 1)[0]
  return None


def handcrafted_lateral_profile_status(CP, CP_SP, params: ProfileParamStore | None = None) -> str:
  """Describe last apply state without writing or reconciling any tune value."""
  params = _params_or_default(params)
  profile = get_handcrafted_lateral_profile(str(getattr(CP, "carFingerprint", "")), CP, CP_SP)
  stored = params.get(_STATUS_KEY)
  stored_marker = _stored_success_marker(stored)
  if profile is None:
    if stored_marker is not None:
      return f"{stored_marker} | unavailable for detected car/EPS"
    return "Unavailable for detected car/EPS"
  marker = handcrafted_lateral_success_marker(profile)
  if not handcrafted_lateral_profile_supported(CP, CP_SP):
    if stored_marker is not None:
      pending = " | apply requested; unavailable for detected car/EPS" if params.get_bool(_REQUEST_KEY) else \
        " | unavailable for detected car/EPS"
      return stored_marker + pending
    return "Unavailable for detected car/EPS"
  if params.get_bool(_REQUEST_KEY):
    if stored_marker is not None:
      return f"{stored_marker} | apply requested; waiting for verified completion"
    return f"Apply requested: {profile.name} (v{profile.version}) | waiting for verified completion"

  if stored_marker != marker:
    if stored_marker is not None:
      return f"{stored_marker} | current profile v{profile.version} not applied"
    return f"Not applied: {profile.name} (v{profile.version})"
  state = "exact match" if handcrafted_lateral_profile_matches(profile, params) else "customized"
  return f"{marker} | {state}"


def _put_typed(params: ProfileParamStore, key: str, value: ProfileValue) -> None:
  if isinstance(value, bool):
    params.put_bool(key, value, block=True)
  else:
    params.put(key, value, block=True)


def _verify_typed(params: ProfileParamStore, key: str, value: ProfileValue) -> None:
  actual = params.get(key, return_default=True)
  if not _value_matches(actual, value):
    raise RuntimeError(f"handcrafted lateral readback mismatch for {key}: {actual!r} != {value!r}")


def _put_verified(params: ProfileParamStore, key: str, value: ProfileValue) -> None:
  _put_typed(params, key, value)
  _verify_typed(params, key, value)


def _param_stamp(params: ProfileParamStore, key: str) -> list[int] | None:
  try:
    path = Path(params.get_param_path(key))
    if not path.is_file():
      return None
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size]
  except (AttributeError, OSError, TypeError, ValueError):
    return None


def seed_firmware_defaults(params: ProfileParamStore) -> None:
  """Remember a genuinely new selector, without enabling an unknown EPS.

  A file stamp distinguishes our seeded zero from an owner subsequently
  selecting PIF, even when both contain the same value. This receipt is not
  backed up or shared between devices and never enables the preset lock.
  """
  keys = ("NrdrSteerRatioHybrid", "NrdrSteerRatioMode", "NrdrLateralController", "NrdrSteerRatioModelBlend")
  if params.get(FIRMWARE_DEFAULTS_KEY) is not None or any(params.get(key) is not None for key in (
    *keys, "NrdrLearnSteerRatio", "NrdrSuggestedSettings", "NrdrFirstRunSetupDone",
  )):
    return
  # Test doubles and tools without an actual Params directory cannot prove
  # whether an owner rewrote a selector. Leave the compatible baseline alone.
  try:
    if not Path(params.get_param_path()).is_dir():
      return
  except (AttributeError, OSError, TypeError, ValueError):
    return
  receipt = {}
  for key, value in zip(keys, (False, 0, 0, True), strict=True):
    _put_verified(params, key, value)
    stamp = _param_stamp(params, key)
    if stamp is None:
      return
    receipt[key] = {"value": value, "stamp": stamp}
  params.put(FIRMWARE_DEFAULTS_KEY, {"version": HANDCRAFTED_LATERAL_VERSION, "seeded": receipt}, block=True)


def consume_firmware_defaults(CP, CP_SP, params: ProfileParamStore) -> list[str]:
  """Resolve the fresh-install preference once, with live vehicle admission."""
  pending = params.get(FIRMWARE_DEFAULTS_KEY)
  if not pending:
    return []
  present, fingerprint, brand = get_selected_car_identity(params)
  if confirmed_vehicle_identity(CP, fingerprint, brand, selection_present=present) is None:
    return []
  keys = {key for key, _ in FIRMWARE_HANDCRAFTED_VALUES}
  receipt = pending.get("seeded") if isinstance(pending, dict) else None
  valid = isinstance(receipt, dict) and set(receipt) == keys and pending.get("version") == HANDCRAFTED_LATERAL_VERSION
  if valid:
    valid = all(isinstance(entry, dict) and _value_matches(params.get(key), entry.get("value")) and
                entry.get("stamp") is not None and _param_stamp(params, key) == entry["stamp"]
                for key, entry in receipt.items())
  profile = get_handcrafted_lateral_profile(str(CP.carFingerprint), CP, CP_SP) if valid else None
  admitted = profile is not None and all(item in profile.values for item in FIRMWARE_HANDCRAFTED_VALUES)
  # Retire before applying: an interrupted initialization must not re-enable
  # control later. The selector is last, after all prerequisites verify.
  params.put(FIRMWARE_DEFAULTS_KEY, {}, block=True)
  if params.get(FIRMWARE_DEFAULTS_KEY) != {}:
    raise RuntimeError("firmware default receipt clear readback mismatch")
  if not admitted:
    return []
  written = []
  try:
    for key, value in FIRMWARE_HANDCRAFTED_VALUES:
      _put_verified(params, key, value)
      written.append(key)
  except Exception as apply_error:
    try:
      _put_verified(params, "NrdrLateralController", 0)
    except Exception as cleanup_error:
      raise HandcraftedLateralUnsafeStateError("could not disable unverified firmware default") from cleanup_error
    raise apply_error
  return written


def get_selected_car_identity(params: ProfileParamStore) -> tuple[bool, str, str]:
  """Return physical selection presence plus a complete parsed identity.

  A malformed JSON value can decode to None just like a missing Param. In that
  case the physical file decides whether CP-only fallback is permitted.
  """
  bundle = params.get("CarPlatformBundle")
  present = bundle is not None
  if bundle is None:
    try:
      present = Path(params.get_param_path("CarPlatformBundle")).is_file()
    except (AttributeError, OSError, TypeError, ValueError):
      present = False
  if isinstance(bundle, dict):
    return present, str(bundle.get("platform") or ""), str(bundle.get("brand") or "")
  return present, "", ""


def _ordered_profile_writes(profile: HandcraftedLateralProfile) -> tuple[tuple[str, ProfileValue], ...]:
  values = dict(profile.values)
  enabled_keys = tuple(key for key in _ENABLE_LAST_KEYS if _profile_value_enables(key, values.get(key)))
  underlying = tuple(
    (key, value) for key, value in profile.values
    if key not in enabled_keys
  )
  return (
    *((key, _profile_disabled_value(key)) for key in enabled_keys),
    *underlying,
    *((key, values[key]) for key in enabled_keys),
  )


def _restore_safe_pending_state(params: ProfileParamStore, profile: HandcraftedLateralProfile, context: dict) -> None:
  """Leave an interrupted command retryable with partial compound features off."""
  errors: list[Exception] = []
  for key in _ENABLE_LAST_KEYS:
    if key not in dict(profile.values):
      continue
    try:
      _put_verified(params, key, _profile_disabled_value(key))
    except Exception as error:
      errors.append(error)
  try:
    _put_context(params, context)
  except Exception as error:
    errors.append(error)
  try:
    params.put_bool(_REQUEST_KEY, True, block=True)
    if not _value_matches(params.get(_REQUEST_KEY, return_default=True), True):
      raise RuntimeError("handcrafted lateral request restore readback mismatch")
  except Exception as error:
    errors.append(error)
  if errors:
    details = "; ".join(f"{type(error).__name__}: {error}" for error in errors)
    raise HandcraftedLateralUnsafeStateError(
      f"handcrafted lateral could not restore its verified safe pending state ({details})"
    ) from errors[0]


def _apply_profile_values(params: ProfileParamStore, profile: HandcraftedLateralProfile) -> list[str]:
  ordered = _ordered_profile_writes(profile)
  enabling = tuple(key for key in _ENABLE_LAST_KEYS if _profile_value_enables(key, dict(profile.values).get(key)))
  payload_end = len(ordered) - len(enabling)
  written = []
  for key, value in ordered[:payload_end]:
    _put_verified(params, key, value)
    written.append(key)
  for key, value in profile.values:
    if key not in enabling:
      _verify_typed(params, key, value)
  for key, value in ordered[payload_end:]:
    _put_verified(params, key, value)
    written.append(key)
  for key, value in profile.values:
    _verify_typed(params, key, value)
  return written


def consume_handcrafted_lateral_request(CP, CP_SP, params: ProfileParamStore | None = None,
                                        *, startup: bool = False) -> list[str]:
  """Consume one pending apply request only after every value verifies exactly.

  Legacy or mismatched requests are cleared without tune writes. In particular,
  an old unsupported Toyota request cannot become permission for the new recipe.
  Unknown vehicle identity and transient I/O failures remain pending. A false
  request is a strict no-op: completed profiles are never reconciled.
  """
  params = _params_or_default(params)
  selection_present, selected_fingerprint, selected_brand = get_selected_car_identity(params)
  identity = confirmed_vehicle_identity(CP, selected_fingerprint, selected_brand, selection_present=selection_present)
  migrated = []
  if startup and identity is not None and identity[1] != "mock" and not getattr(CP, "notCar", False) and \
      vehicle_defaults_pending(params, CP.carFingerprint):
    profile = get_handcrafted_lateral_profile(str(CP.carFingerprint), CP, CP_SP)
    if profile is not None:
      # Shared preferences migrate once in manager, not each time a new car is identified.
      shared_keys = {key for key, _ in recommended_shared_values()}
      vehicle_profile = HandcraftedLateralProfile(profile.name, profile.fingerprint, profile.version,
                                                  tuple(item for item in profile.values if item[0] not in shared_keys))
      try:
        migrated = _apply_profile_values(params, vehicle_profile)
      except Exception:
        _restore_safe_pending_state(params, vehicle_profile, _request_context(CP, CP_SP, vehicle_profile))
        raise
    applied = dict(params.get("NrdrVehicleDefaultsApplied") or {})
    applied[str(CP.carFingerprint)] = SETTINGS_DEFAULTS_VERSION
    params.put("NrdrVehicleDefaultsApplied", applied, block=True)
    if params.get("NrdrVehicleDefaultsApplied") != applied:
      raise RuntimeError("vehicle defaults receipt readback mismatch")
    params.put(FIRMWARE_DEFAULTS_KEY, {}, block=True)
  if not params.get_bool(_REQUEST_KEY):
    if startup:
      return migrated + consume_firmware_defaults(CP, CP_SP, params)
    return []
  if not startup and not params.get_bool("IsOffroad"):
    return []

  if identity is None:
    return migrated
  fingerprint, _detected_brand = identity
  profile = get_handcrafted_lateral_profile(fingerprint, CP, CP_SP)
  if profile is None:
    _put_verified(params, _REQUEST_KEY, False)
    return []
  context = _request_context(CP, CP_SP, profile)
  try:
    context_matches = _canonical(params.get(_CONTEXT_KEY)) == _canonical(context)
  except (TypeError, ValueError):
    context_matches = False
  if not context_matches:
    _put_verified(params, _REQUEST_KEY, False)
    return migrated

  try:
    written = _apply_profile_values(params, profile)
    if not startup and "NrdrLongitudinalController" in dict(profile.values):
      _put_verified(params, "OnroadCycleRequested", True)

    current_version = params.get("ParamsVersion")
    if current_version is not None and type(current_version) is not int:
      raise RuntimeError(f"handcrafted lateral invalid ParamsVersion type: {type(current_version).__name__}")
    version = (current_version or 0) + 1
    params.put("ParamsVersion", version, block=True)
    if not _value_matches(params.get("ParamsVersion"), version):
      raise RuntimeError("handcrafted lateral ParamsVersion readback mismatch")

    marker = handcrafted_lateral_success_marker(profile)
    params.put(_STATUS_KEY, marker, block=True)
    if params.get(_STATUS_KEY) != marker:
      raise RuntimeError("handcrafted lateral status readback mismatch")

    _put_verified(params, "NrdrSuggestedSettings", True)
    _put_context(params, {})
    params.put_bool(_REQUEST_KEY, False, block=True)
    if not _value_matches(params.get(_REQUEST_KEY, return_default=True), False):
      raise RuntimeError("handcrafted lateral command clear readback mismatch")
    return written
  except Exception as apply_error:
    try:
      _restore_safe_pending_state(params, profile, context)
    except HandcraftedLateralUnsafeStateError as cleanup_error:
      raise cleanup_error from apply_error
    raise


__all__ = (
  "CLARITY_CURRENT_LATERAL_2026_08_28",
  "CLARITY_HANDCRAFTED_LATERAL_VALUES_V17",
  "CLARITY_ROAD_TESTED_2026_08_21",
  "CIVIC_DIALED_SETTINGS_SHA256",
  "COMMON_HANDCRAFTED_VALUES",
  "HANDCRAFTED_LATERAL_VERSION",
  "HANDCRAFTED_EXTERNAL_PARAM_KEYS",
  "HANDCRAFTED_LATERAL_PROFILES",
  "HONDA_TORQUE_MOD_HANDCRAFTED_FINGERPRINTS",
  "HONDA_TORQUE_MOD_HANDCRAFTED_VALUES",
  "HandcraftedLateralProfile",
  "HandcraftedLateralUnavailableError",
  "HandcraftedLateralUnsafeStateError",
  "ProfileParamStore",
  "ProfileValue",
  "consume_handcrafted_lateral_request",
  "confirmed_vehicle_identity",
  "get_selected_car_identity",
  "get_handcrafted_lateral_profile",
  "handcrafted_lateral_profile_matches",
  "handcrafted_lateral_profile_status",
  "handcrafted_lateral_profile_supported",
  "handcrafted_lateral_success_marker",
  "request_handcrafted_lateral_profile",
)
