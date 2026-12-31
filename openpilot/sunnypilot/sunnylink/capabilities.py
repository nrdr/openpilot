"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import json

from openpilot.cereal import custom, messaging
from opendbc.car.structs import car
from opendbc.car.hyundai.values import CAR as HYUNDAI_CAR, UNSUPPORTED_LONGITUDINAL_CAR
from opendbc.car.subaru.values import CAR as SUBARU_CAR, SubaruFlags
from opendbc.car.toyota.values import CAR as TOYOTA_CAR, ToyotaFlags
from opendbc.sunnypilot.car.interfaces import has_bsm
from opendbc.sunnypilot.car.tesla.values import TeslaFlagsSP
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.hardware import HARDWARE
from openpilot.nrdr.params import confirmed_vehicle_identity, get_selected_car_identity, handcrafted_lateral_profile_supported
from openpilot.nrdr.params.tuning_policy import mvl_tuning_exempt
from openpilot.nrdr.features.lateral.honda_vgr import get_honda_vgr_profile
from openpilot.nrdr.features.longitudinal.policy import nrdr_longitudinal_enabled, mvl_longitudinal_enabled
from openpilot.nrdr.hooks.driver_monitoring import monitoring_customization_available
from openpilot.nrdr.ui.honda_pcm import pcm_tuning_available, live_gas_available, mvl_pcm_deadzone_available
from openpilot.nrdr.ui.icbm import icbm_available
from openpilot.nrdr.features.lateral.interpolated_torque_pif import supports_interpolated_torque_pif
from openpilot.nrdr.features.lateral.steer_ratio_tuning import (
  RAW_STEER_RATIO_PROFILES, get_raw_steer_ratio_profile, get_steer_ratio_metadata,
)


# Wire-protocol version for the capabilities payload. Bump on breaking changes
# only; additive fields are backward-compatible and do not require a bump.
PROTOCOL_VERSION = 2

# All capability fields that rules may reference.
# Non-boolean fields must have defaults in CAPABILITY_DEFAULTS.
CAPABILITY_FIELDS = (
  "protocol_version",
  "has_longitudinal_control",
  "has_icbm",
  "icbm_available",
  "torque_allowed",
  "brand",
  "car_fingerprint",
  "pcm_cruise",
  "alpha_long_available",
  "steer_control_type",
  "enable_bsm",  # Older v2 clients still use this name.
  "has_bsm",
  "is_release",
  "is_sp_release",
  "is_development",
  "tesla_has_vehicle_bus",
  "has_stop_and_go",
  "stock_longitudinal",
  "device_type",
  "subaru_has_sng",
  "hyundai_alpha_long_available",
  "toyota_enhanced_bsm_available",
  "toyota_tss2",
  "has_handcrafted_lateral_profile",
  "nrdr_honda_tuning_available",
  "nrdr_yaw_controller_available",
  "nrdr_angle_controller_available",
  "nrdr_firmware_prediction_schedule",
  "nrdr_firmware_controller_provisional",
  "nrdr_longitudinal_tuning_available",
  "nrdr_honda_pcm_tuning_available",
  "nrdr_mvl_pcm_deadzone_available",
  "nrdr_honda_mvl_selection_available",
  "nrdr_bosch_radar_controller_available",
  "nrdr_personal_pedal_available",
  "nrdr_mvl_longitudinal_active",
  "nrdr_mvl_tuning_exempt",
  "nrdr_manual_steer_ratio_available",
  "nrdr_raw_steer_ratio_available",
  "nrdr_firmware_steer_ratio_available",
  "nrdr_interpolated_torque_pif_blend_available",
  "custom_model_active",
  "nrdr_driver_monitoring_tuning_available",
)

CAPABILITY_LABELS: dict[str, str] = {
  "protocol_version": "Capabilities protocol version",
  "has_longitudinal_control": "sunnypilot longitudinal control",
  "has_icbm": "ICBM enabled",
  "icbm_available": "ICBM available",
  "torque_allowed": "torque steering (not available for angle or curvature steering vehicles)",
  "brand": "Vehicle brand",
  "car_fingerprint": "Vehicle fingerprint",
  "pcm_cruise": "PCM cruise",
  "alpha_long_available": "Alpha Longitudinal available",
  "steer_control_type": "Steer control type",
  "enable_bsm": "BSM available",
  "has_bsm": "BSM available",
  "is_release": "Release branch",
  "is_sp_release": "SP release branch",
  "is_development": "Development branch",
  "tesla_has_vehicle_bus": "Tesla vehicle bus",
  "has_stop_and_go": "Stop and Go",
  "stock_longitudinal": "stock longitudinal",
  "device_type": "Device type",
  "subaru_has_sng": "Subaru Stop-and-Go available",
  "hyundai_alpha_long_available": "Hyundai Alpha Longitudinal available",
  "toyota_enhanced_bsm_available": "Toyota Enhanced BSM available",
  "toyota_tss2": "Toyota TSS2 platform",
  "has_handcrafted_lateral_profile": "Handcrafted lateral profile available",
  "nrdr_angle_controller_available": "Angle PTM EPS firmware (0x15, or 0x16 on Clarity)",
  "nrdr_yaw_controller_available": "Supported Honda PTM Controller",
  "nrdr_firmware_prediction_schedule": "Measured PTM Controller prediction-delay schedule",
  "nrdr_firmware_controller_provisional": "Provisional firmware-specific calibration; confirm the required EPS build before driving",
  "nrdr_honda_tuning_available": "Confirmed Honda-specific nrdr tuning available",
  "nrdr_longitudinal_tuning_available": "Vehicle explicitly supported by nrdr longitudinal tuning",
  "nrdr_honda_pcm_tuning_available": "Confirmed non-interceptor Honda Nidec; saved tuning applies when openpilot controls longitudinal",
  "nrdr_mvl_pcm_deadzone_available": "Confirmed non-interceptor Civic Nidec PCM; configure while parked, applies only during Experimental PCM shaping",
  "nrdr_honda_mvl_selection_available": "Confirmed Honda; saved MVL selection applies when openpilot controls longitudinal",
  "nrdr_bosch_radar_controller_available": "Honda Bosch-A radar hardware",
  "nrdr_personal_pedal_available": "Honda Nidec with a gas interceptor",
  "nrdr_mvl_longitudinal_active": "Drive-latched MVL longitudinal control; saved tuning choices remain editable",
  "nrdr_mvl_tuning_exempt": "Current vehicle is outside Honda openpilot longitudinal; saved Honda modes do not restrict its tuning",
  "nrdr_manual_steer_ratio_available": "nrdr manual steer-ratio geometry available",
  "nrdr_raw_steer_ratio_available": "Matching nrdr measured steer-ratio curve available (may be provisional)",
  "nrdr_firmware_steer_ratio_available": "Exact nrdr firmware steer-ratio geometry available",
  "nrdr_interpolated_torque_pif_blend_available": "Modified-EPS Honda interpolated torque/P/I/F control available",
  "custom_model_active": "Non-Default custom model selected",
  "nrdr_driver_monitoring_tuning_available": "nrdr driver-monitoring reminder tuning (not in clean builds)",
}

# Fields read from the car (CarParams*, CarPlatformBundle). Until a car is seen these stay at
# their defaults, so a rule failing on one of them means "start the vehicle", not a real reason.
CAR_CAPABILITY_FIELDS = (
  "has_longitudinal_control",
  "has_icbm",
  "icbm_available",
  "torque_allowed",
  "brand",
  "pcm_cruise",
  "alpha_long_available",
  "steer_control_type",
  "enable_bsm",
  "has_bsm",
  "tesla_has_vehicle_bus",
  "has_stop_and_go",
  "subaru_has_sng",
  "hyundai_alpha_long_available",
  "toyota_tss2",
  "toyota_enhanced_bsm_available",
  "car_fingerprint",
  "has_handcrafted_lateral_profile",
  "nrdr_honda_tuning_available",
  "nrdr_yaw_controller_available",
  "nrdr_angle_controller_available",
  "nrdr_firmware_prediction_schedule",
  "nrdr_firmware_controller_provisional",
  "nrdr_longitudinal_tuning_available",
  "nrdr_honda_pcm_tuning_available",
  "nrdr_mvl_pcm_deadzone_available",
  "nrdr_honda_mvl_selection_available",
  "nrdr_bosch_radar_controller_available",
  "nrdr_personal_pedal_available",
  "nrdr_mvl_longitudinal_active",
  "nrdr_mvl_tuning_exempt",
  "nrdr_manual_steer_ratio_available",
  "nrdr_raw_steer_ratio_available",
  "nrdr_firmware_steer_ratio_available",
  "nrdr_interpolated_torque_pif_blend_available",
)

# Explicit defaults for non-boolean capability fields
CAPABILITY_DEFAULTS: dict[str, bool | str | int] = {
  "brand": "",
  "car_fingerprint": "",
  "steer_control_type": "",
  "device_type": "",
  "protocol_version": PROTOCOL_VERSION,
}


def _bundle_field(bundle: dict | None, key: str) -> str:
  return str(bundle.get(key) or "") if isinstance(bundle, dict) else ""


def _resolve_brand_capabilities(caps: dict, bundle_platform: str, CP) -> None:
  """Set brand-specific capabilities from bundle platform or CarParams fallback.

  Bundle (manual car selection) is a pre-fingerprint approximation.
  CarParams (auto-fingerprint) is the authoritative post-fingerprint source.
  Mirrors the per-brand update_settings() logic in device UI layouts.
  """
  brand = caps["brand"]

  if brand == "hyundai":
    if bundle_platform:
      try:
        unsupported = set().union(*UNSUPPORTED_LONGITUDINAL_CAR.values())
        caps["hyundai_alpha_long_available"] = HYUNDAI_CAR[bundle_platform] not in unsupported
      except KeyError:
        cloudlog.exception(f"capabilities: unknown hyundai platform {bundle_platform!r}")
    elif CP is not None:
      caps["hyundai_alpha_long_available"] = bool(CP.alphaLongitudinalAvailable)

  elif brand == "subaru":
    if bundle_platform:
      try:
        flags = SUBARU_CAR[bundle_platform].config.flags
        caps["subaru_has_sng"] = not bool(flags & (SubaruFlags.GLOBAL_GEN2 | SubaruFlags.HYBRID))
        caps["has_stop_and_go"] = caps["subaru_has_sng"]
      except KeyError:
        cloudlog.exception(f"capabilities: unknown subaru platform {bundle_platform!r}")
    elif CP is not None:
      caps["subaru_has_sng"] = not bool(CP.flags & (SubaruFlags.GLOBAL_GEN2 | SubaruFlags.HYBRID))
      caps["has_stop_and_go"] = caps["subaru_has_sng"]

  elif brand == "toyota":
    if bundle_platform:
      try:
        flags = TOYOTA_CAR[bundle_platform].config.flags
        caps["toyota_tss2"] = bool(flags & ToyotaFlags.TSS2)
        caps["toyota_enhanced_bsm_available"] = not bool(flags & ToyotaFlags.SECOC)
      except KeyError:
        cloudlog.exception(f"capabilities: unknown toyota platform {bundle_platform!r}")
    elif CP is not None:
      caps["toyota_tss2"] = bool(CP.flags & ToyotaFlags.TSS2)
      caps["toyota_enhanced_bsm_available"] = not bool(CP.flags & ToyotaFlags.SECOC)


def generate_capabilities(params: Params | None = None) -> dict:
  """Generate a SettingsCapabilities dict from CarParams + boolean params.

  When CarPlatformBundle is present, brand and platform come from the bundle
  (mirrors Raylib). CarParams* deserialization is the fallback before the bundle
  is written (early after first pairing).
  """
  params = params or Params()

  caps: dict = {field: CAPABILITY_DEFAULTS.get(field, False) for field in CAPABILITY_FIELDS}

  # Wire-protocol version is always set explicitly.
  caps["protocol_version"] = PROTOCOL_VERSION

  # Hardware + boolean params (no CarParams dependency)
  caps["device_type"] = HARDWARE.get_device_type()
  caps["is_release"] = False  # params.get_bool("IsReleaseBranch")
  caps["is_sp_release"] = params.get_bool("IsReleaseSpBranch")
  caps["is_development"] = params.get_bool("IsDevelopmentBranch")
  caps["stock_longitudinal"] = params.get_bool("ToyotaEnforceStockLongitudinal")
  # This is the runner manager actually launches; with a Chestnut the big-model slot decides.
  caps["custom_model_active"] = params.get("ModelRunnerTypeCache") == custom.ModelManagerSP.Runner.tinygrad
  caps["nrdr_driver_monitoring_tuning_available"] = monitoring_customization_available()

  bundle = params.get("CarPlatformBundle")
  bundle_brand = _bundle_field(bundle, "brand")
  bundle_platform = _bundle_field(bundle, "platform")
  selection_present, selected_fingerprint, selected_brand = get_selected_car_identity(params)

  # Bundle-first brand resolution; CP is fallback only.
  if bundle_brand:
    caps["brand"] = bundle_brand

  # CarParams-derived capabilities
  CP = None
  CP_bytes = params.get("CarParams") or params.get("CarParamsPersistent")
  if CP_bytes is not None:
    try:
      CP = messaging.log_from_bytes(CP_bytes, car.CarParams)
      caps["alpha_long_available"] = bool(CP.alphaLongitudinalAvailable)
      caps["car_fingerprint"] = str(CP.carFingerprint)
      if CP.alphaLongitudinalAvailable:
        caps["has_longitudinal_control"] = params.get_bool("AlphaLongitudinalEnabled")
      else:
        caps["has_longitudinal_control"] = bool(CP.openpilotLongitudinalControl)
      # CP.steerControlType is the physical control mode (torque / angle / curvature).
      # CP.lateralTuning.which() returns the tuning class (pid / torque / indi)
      # which is a separate concept and is not interchangeable.
      caps["steer_control_type"] = str(CP.steerControlType)
      caps["torque_allowed"] = CP.steerControlType == car.CarParams.SteerControlType.torque
      if not caps["brand"] and CP.brand:
        caps["brand"] = str(CP.brand)
      caps["pcm_cruise"] = bool(CP.pcmCruise)
      # Generic SnG fallback. Brand-specific opaque flags below override.
      caps["has_stop_and_go"] = bool(CP.openpilotLongitudinalControl)
    except Exception:
      CP = None
      cloudlog.exception("capabilities: failed to deserialize CarParamsPersistent")

  # CarParamsSP-derived capabilities
  CP_SP = None
  CP_SP_bytes = params.get("CarParamsSPPersistent")
  if CP_SP_bytes is not None:
    try:
      CP_SP = messaging.log_from_bytes(CP_SP_bytes, custom.CarParamsSP)
      caps["icbm_available"] = icbm_available(CP, CP_SP)
      caps["has_icbm"] = bool(caps["icbm_available"]
                              and not CP.openpilotLongitudinalControl and not CP_SP.pcmCruiseSpeed)
      caps["tesla_has_vehicle_bus"] = bool(CP_SP.flags & TeslaFlagsSP.HAS_VEHICLE_BUS)
    except Exception:
      cloudlog.exception("capabilities: failed to deserialize CarParamsSPPersistent")

  if CP is not None:
    caps["enable_bsm"] = caps["has_bsm"] = has_bsm(CP, CP_SP)

  _resolve_brand_capabilities(caps, bundle_platform, CP)
  confirmed_identity = confirmed_vehicle_identity(
    CP, selected_fingerprint, selected_brand, selection_present=selection_present,
  )
  from openpilot.nrdr.features.lateral.controller_selection import angle_controller_available, firmware_controller_profile
  firmware_profile = firmware_controller_profile(CP, CP_SP) if confirmed_identity is not None else None
  caps["nrdr_angle_controller_available"] = confirmed_identity is not None and angle_controller_available(CP, CP_SP)
  caps["nrdr_yaw_controller_available"] = firmware_profile is not None or (
    caps["nrdr_angle_controller_available"] and firmware_controller_profile(CP, CP_SP, for_picker=True) is not None)
  caps["nrdr_firmware_prediction_schedule"] = firmware_profile is not None and firmware_profile.prediction_schedule
  caps["nrdr_firmware_controller_provisional"] = firmware_profile is not None and firmware_profile.provisional
  caps["nrdr_honda_tuning_available"] = confirmed_identity is not None and confirmed_identity[1] == "honda"
  caps["nrdr_longitudinal_tuning_available"] = confirmed_identity is not None and nrdr_longitudinal_enabled(CP)
  caps["nrdr_honda_pcm_tuning_available"] = pcm_tuning_available(CP, CP_SP, params)
  caps["nrdr_mvl_pcm_deadzone_available"] = mvl_pcm_deadzone_available(CP, CP_SP, params)
  caps["nrdr_honda_mvl_selection_available"] = live_gas_available(CP, CP_SP, params)
  from openpilot.nrdr.ui.honda_pcm import longitudinal_controller_choices
  controller_choices = longitudinal_controller_choices(CP, CP_SP, params)
  caps["nrdr_bosch_radar_controller_available"] = 2 in controller_choices
  caps["nrdr_personal_pedal_available"] = 3 in controller_choices
  caps["nrdr_mvl_longitudinal_active"] = mvl_longitudinal_enabled(CP)
  caps["nrdr_mvl_tuning_exempt"] = mvl_tuning_exempt(CP)
  # A selected platform and deserialized CP must agree before exposing a
  # vehicle-scoped apply command. A stale CP from the previous car cannot make
  # the command appear for a newly selected unsupported vehicle.
  fingerprint = bundle_platform or caps["car_fingerprint"]
  caps["has_handcrafted_lateral_profile"] = handcrafted_lateral_profile_supported(
    CP, CP_SP, selected_fingerprint, selected_brand, selection_present=selection_present,
  )
  from openpilot.nrdr.params.tuning_policy import sunnylink_atm_ratio
  torque_geometry = caps["brand"] == "honda" and not sunnylink_atm_ratio(caps)
  caps["nrdr_manual_steer_ratio_available"] = torque_geometry and get_steer_ratio_metadata(fingerprint) is not None
  raw_profile = RAW_STEER_RATIO_PROFILES.get(fingerprint) if torque_geometry else None
  caps["nrdr_raw_steer_ratio_available"] = raw_profile is not None and (
    not raw_profile.eps_firmware or (
      confirmed_identity is not None and confirmed_identity[0] == fingerprint
      and get_raw_steer_ratio_profile(CP) is raw_profile
    )
  )
  caps["nrdr_firmware_steer_ratio_available"] = torque_geometry and CP is not None and get_honda_vgr_profile(CP) is not None
  caps["nrdr_interpolated_torque_pif_blend_available"] = (
    CP is not None and CP_SP is not None and supports_interpolated_torque_pif(CP, CP_SP)
  )

  return caps


def generate_capabilities_json(params: Params | None = None) -> str:
  """Generate SettingsCapabilities as a JSON string."""
  return json.dumps(generate_capabilities(params), separators=(",", ":"))
