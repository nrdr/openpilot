"""Shared native/remote tuning admission rules. Never an actuation authority."""

from functools import lru_cache

MVL_DESCRIPTION = (
  "Uses MVL's adaptive acceleration, braking, and driving profiles. Off returns to custom longitudinal " +
      "control while preserving learned values and saved tuning."
)

SUGGESTED_DESCRIPTION = (
  "Applies the recommended settings for your vehicle. Turning this off leaves the applied settings unchanged."
)
PIF_KEYS = frozenset(
  f"Lat{term}Scale{band}" for term in "PIF" for band in ("LowSpeed", "Standard", "Highway")
) | frozenset(("HondaCenterScale", "HondaCenterBoostThreshold", "HondaCenterBoostMinSpeed",
               "NrdrLatStiction", "NrdrDeviceYawCorrection", "NrdrTuneLearner", "NrdrTuneLearnerStrength", "NrdrTuneLearnerRate"))
LONG_SCALE_KEYS = frozenset(("LongPidTuneScale", "LongPidTuneScaleAggressive", "LongPidTuneScaleStandard",
                            "LongPidTuneScaleRelaxed", "LongPidTuneScaleEcon"))
# Target selection is independent of the controller's tune/learning ownership.
CRUISE_PREFERENCE_KEYS = frozenset((
  "SmartCruiseControlVision", "SmartCruiseControlMap", "SpeedLimitMode", "SpeedLimitPolicy",
  "SpeedLimitOffsetType", "SpeedLimitValueOffset", "NrdrSpeedLimitPercentOffset", "NrdrSpeedLimitLeadSeconds",
  "CustomAccIncrementsEnabled", "CustomAccShortPressIncrement", "CustomAccLongPressIncrement",
))
# Historical name retained for RPC type validation, not an edit lock.
# MVL ignores incompatible tuning at runtime; saved choices stay editable.
MVL_LOCK_KEYS = LONG_SCALE_KEYS | frozenset((
  "StaticFeedforwardLong", "NrdrRoenAccelerationLimits",
  "NrdrHondaFullBrakeAuthority", "HondaStoppingDecelRate", "HondaStopAccel", "HondaStoppingDecelRateLong",
  "HondaVEgoStarting", "HondaVEgoStopping", "NrdrStandstillGapExtra", "NrdrCruiseMismatchCorrection",
  "AccelBoostSP", "DynamicExperimentalControl",
))
YAW_FIXED_KEYS = PIF_KEYS | frozenset((
  "HondaTorqueLowPassFilter",
  "HondaLpfTauLowSpeed", "HondaLpfTauStandard", "HondaLpfTauHighway",
  "HondaSteerDeltaLimiter", "HondaSteerDeltaUp", "HondaSteerDeltaDown",
))
RETIRED_TUNING_KEYS = frozenset((
  "HondaClarityAngleMode",
  "HondaClarityAngleCap3",   # EPS build 0x15 has one 3.6 m/s^2 profile: no 3.0 m/s^2 clamp mode to request
  "NrdrPtmTimingRestoration",
  "NrdrMvlPcmDeadzone",
  "NrdrSteerRatioHybrid", "NrdrSteerRatioSourceB", "NrdrSteerRatioBlendStart",
  "NrdrSteerRatioManualCenter", "NrdrSteerRatioManualFinal",
  "NrdrPcmSpeedDeadzone", "NrdrHondaPcmMode", "NrdrRoenAccelerationLimits", "NrdrHondaDashVariantB",
  "NrdrExperimentalEngineBraking", "NrdrCruiseOverspeedAllowance", "NrdrHondaPcmFixedCruise", "NrdrHondaLegacyPcm",
  "NrdrYawDelaySchedule",
  "NrdrLatRateDamping", "NrdrLatRateDampingFadeSpeed",
  "NrdrStarPilotPid", "NrdrIncreaseOverrideTolerance", "NeuralNetworkLateralControl",
  "NrdrInterpolatedTorquePifBlend", "NrdrInterpolatedTorqueShare", "NrdrInterpolatedTorqueLatAccelFactor",
  "NrdrInterpolatedTorqueFriction", "NrdrInterpolatedTorqueFrictionStandard", "NrdrInterpolatedTorqueFrictionHighway",
  "NrdrLaneChangeMinTime", "NrdrLaneChangeEntrySrReduction", "NrdrLaneChangeEntryReturnTime",
  "NrdrLaneChangeTorqueFactor", "NrdrLaneChangeFrictionPercent",
))

ANGLE_TUNING_KEYS = frozenset(("HondaEpsAngleRateLimit",))
ANGLE_LOCKED_KEYS = YAW_FIXED_KEYS | frozenset((
  "NrdrOptimizedLaneChanges", "NrdrSteerRatioMode", "NrdrSteerRatioModelBlend",
  "NrdrDriverOverrideThreshold", "NrdrOverrideThresholdCenterBoost", "HondaDriverAssistDuringOverride",
  "HondaOverrideFadeUpSecs", "HondaOverrideFadeDownSecs", "HondaOverrideTorqueScale",
  "NrdrLatRateDampingLowSpeed", "NrdrLatRateDampingStandard", "NrdrLatRateDampingHighway",
))
SUGGESTED_LOCK_KEYS = PIF_KEYS | frozenset((
  "LaneGuidanceMode", "NrdrLateralController",
  "NrdrOptimizedLaneChanges", "LagdToggle", "LagdToggleDelay", "NrdrClarityAngleLookaheadMs",
  "NrdrDriverOverrideThreshold", "NrdrOverrideThresholdCenterBoost", "HondaDriverAssistDuringOverride",
  "HondaOverrideFadeUpSecs", "HondaOverrideFadeDownSecs", "HondaOverrideTorqueScale",
  "HondaTorqueLowPassFilter", "HondaLpfTauLowSpeed", "HondaLpfTauStandard", "HondaLpfTauHighway",
  "HondaSteerDeltaLimiter", "HondaSteerDeltaUp", "HondaSteerDeltaDown",
))


def _enabled(params, key: str) -> bool:
  value = params.get(key)
  return str(value).strip().lower() in ("true", "1", "b'1'", "b'true'")


@lru_cache(maxsize=4)
def _stored_mvl_context(raw: bytes) -> tuple[bool, bool]:
  from opendbc.car.structs import car
  from openpilot.nrdr.features.longitudinal.policy import mvl_longitudinal_enabled

  with car.CarParams.from_bytes(raw) as cp:
    return mvl_longitudinal_enabled(cp), mvl_tuning_exempt(cp)


def mvl_tuning_exempt(CP) -> bool:
  """A known other vehicle/stock ACC must not inherit a saved Honda-mode lock."""
  brand = str(getattr(CP, "brand", "")).lower()
  return bool(brand and (brand != "honda" or not getattr(CP, "openpilotLongitudinalControl", False)))


def mvl_tuning_locked(params, CP=None) -> bool:
  """Saved ON or the startup mode owns custom tuning while driving.

  Param-only widget callers use current CarParams, then its offroad persistent
  copy. A corrupt existing CP fails closed; no CP yet does not invent a mode.
  This reports mode ownership, not whether parked preconfiguration is allowed.
  """
  from openpilot.nrdr.features.longitudinal.policy import mvl_longitudinal_enabled

  saved = _enabled(params, "HondaLiveLearningGas")
  if CP is not None and getattr(CP, "brand", ""):
    return mvl_longitudinal_enabled(CP) or (saved and not mvl_tuning_exempt(CP))
  try:
    raw = params.get("CarParams") or params.get("CarParamsPersistent")
    if raw:
      active, exempt = _stored_mvl_context(raw)
      return active or (saved and not exempt)
    return saved
  except Exception:
    return True


def sunnylink_atm_ratio(caps: dict) -> bool:
  # Match the effective controller, including a confirmed angle CP when CP_SP is unavailable.
  return caps.get("nrdr_angle_controller_available") is True or (
    caps.get("nrdr_honda_tuning_available") is True and caps.get("steer_control_type") == "angle")


def tuning_write_allowed(params, key: str | None, *, firmware_prediction_schedule: bool = False,
                         CP=None, CP_SP=None, is_offroad: bool | None = None, angle_required: bool = False) -> bool:
  if not key:
    return True
  if key == "NrdrSteerRatioModelBlend" and params.get("NrdrSteerRatioMode") in (1, "1", b"1"):
    return False
  if key in RETIRED_TUNING_KEYS or key.startswith("NrdrNnlc"):
    return False
  if key in ANGLE_TUNING_KEYS or key in ANGLE_LOCKED_KEYS:
    if key in ("NrdrSteerRatioMode", "NrdrSteerRatioModelBlend") and CP is not None:
      from openpilot.nrdr.features.lateral.steer_ratio_tuning import uses_atm_steer_ratio
      if uses_atm_steer_ratio(CP):
        return False
    if CP is not None and CP_SP is not None:
      from openpilot.nrdr.features.lateral.controller_selection import angle_controller_available
      angle_required = angle_controller_available(CP, CP_SP)
    angle = angle_required or params.get("NrdrLateralController") in (3, "3", b"3")
    if (key in ANGLE_TUNING_KEYS) != angle:
      return False
  if key in LONG_SCALE_KEYS or key in ("NrdrHondaFullBrakeAuthority", "StaticFeedforwardLong", "NrdrHondaWindBrake"):
    from openpilot.nrdr.params.longitudinal_controller import LongitudinalController, saved_controller
    controller = saved_controller(params, bosch_radar_available=True)
    if key in LONG_SCALE_KEYS or key == "NrdrHondaFullBrakeAuthority":
      if controller != LongitudinalController.STANDARD:
        return False
    if key in ("StaticFeedforwardLong", "NrdrHondaWindBrake") and controller == LongitudinalController.PERSONAL_PEDAL:
      return False
  # A controller's ownership of its running tune does not prevent preparing
  # another tune while parked. Persistent CP describes the previous drive.
  # Unknown road state retains the onroad guards; no saved choice is rewritten.
  parked = _enabled(params, "IsOffroad") if is_offroad is None else is_offroad is True
  if key == "NrdrClarityAngleLookaheadMs" and _enabled(params, "LagdToggle"):
    return False
  if key == "NrdrTurnDesireRefresh":
    return parked and _enabled(params, "LaneTurnDesire")
  if key in ("JetlinkLink", "JetlinkChargePhone", "NrdrLateralSpeedBound"):
    return parked
  # A completed preset is a starting point, not a permanent edit lock. Keep
  # the short pending-application guard so edits cannot race the preset write.
  if (not parked and _enabled(params, "NrdrSuggestedSettings")) or _enabled(params, "NrdrHandcraftedLateralTune"):
    if key in SUGGESTED_LOCK_KEYS or key.startswith(("NrdrSteerRatio", "LaneCenter", "NrdrLatRateDamping")):
      return False
  if str(params.get("NrdrLateralController")) in ("1", "b'1'", "2", "b'2'"):
    if firmware_prediction_schedule and key in ("LagdToggle", "LagdToggleDelay"):
      return False
    if key in YAW_FIXED_KEYS or key.startswith("NrdrLatRateDamping"):
      return False
  return True


def reset_learning_scales(params) -> None:
  """Compatibility hook: full MVL ignores custom scales without erasing them.

  Older generic UI/defaults callers still invoke this hook. Runtime ownership
  replaces the old learner-only unity reset; returning to custom mode restores
  the user's existing saved tune after restart.
  """
