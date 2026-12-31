"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import time

import openpilot.cereal.messaging as messaging
from openpilot.cereal import log, custom

from opendbc.car import structs
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.lane_centering import LaneCenteringController, lane_centering_min_speed_mph, lane_centering_strength
from openpilot.sunnypilot import PARAMS_UPDATE_PERIOD
from openpilot.sunnypilot.livedelay.helpers import get_lat_delay
from openpilot.sunnypilot.modeld_v2.modeld_base import ModelStateBase
from openpilot.nrdr.hooks import initialize_live_parameter_settings
from openpilot.nrdr.params import read_bool, read_float
from openpilot.nrdr.features.longitudinal.civic_pcm import pcm_reference, pcm_coast_eligible
from openpilot.nrdr.features.lateral.lane_guidance import (
  LaneGuidanceMode,
  model_action_lane_guidance_mode,
  model_frame_lane_guidance_mode,
  nrdr_model_action_allowed,
  parse_lane_guidance_mode,
)
from openpilot.sunnypilot.selfdrive.controls.lib.blinker_pause_lateral import BlinkerPauseLateral
from openpilot.sunnypilot.selfdrive.controls.lib.latcontrol_torque_v0 import LatControlTorque as LatControlTorqueV0


LANE_CENTERING_STATE_PUBLISH_INTERVAL = 10  # controlsd is 100 Hz; diagnostics are 10 Hz.


class ControlsExt(ModelStateBase):
  def __init__(self, CP: structs.CarParams, params: Params):
    ModelStateBase.__init__(self)
    self.CP = CP
    self.params = params
    self.lat_delay = get_lat_delay(params, self.lat_delay, CP.steerActuatorDelay)
    self._param_update_time: float = 0.0
    self.blinker_pause_lateral = BlinkerPauseLateral()
    self.lat_active = False
    self._lat_active_frame = None
    self._lead_frame = -1
    self._leads: tuple[dict, dict] = ({}, {})

    self.lane_centering = LaneCenteringController()
    self._lane_centering_state_publish_frame = 0
    initialize_live_parameter_settings(self)
    self.update_lane_centering_params()

    cloudlog.info("controlsd_ext is waiting for CarParamsSP")
    self.CP_SP = messaging.log_from_bytes(params.get("CarParamsSP", block=True), custom.CarParamsSP)
    cloudlog.info("controlsd_ext got CarParamsSP")

    self.sm_services_ext = ['radarState', 'selfdriveStateSP', 'modelDataV2SP', 'longitudinalPlanSP']
    self.pm_services_ext = ['carControlSP', 'laneCenteringStateSP']

  def initialize_lateral_control(self, lac, CI, dt):
    from openpilot.nrdr.features.lateral.controller_selection import firmware_controller_selected, firmware_controller_testing_selected
    if firmware_controller_selected(self.params, self.CP, self.CP_SP):
      if firmware_controller_testing_selected(self.params, self.CP, self.CP_SP):
        from openpilot.nrdr.features.lateral.latcontrol_ptm_testing import LatControlPtmTesting
        return LatControlPtmTesting(self.CP, self.CP_SP, CI, dt)
      from openpilot.nrdr.features.lateral.latcontrol_fw import LatControlFirmware
      return LatControlFirmware(self.CP, self.CP_SP, CI, dt)
    if self.CP.lateralTuning.which() == 'torque' and self.params.get("TorqueControlTune") == 0.0:
      return LatControlTorqueV0(self.CP, self.CP_SP, CI, dt)
    return lac

  def update_lane_centering_params(self, snapshot=None) -> None:
    snapshot = self.nrdr_live_params.snapshot if snapshot is None else snapshot
    self.lane_guidance_mode = parse_lane_guidance_mode(snapshot.get("LaneGuidanceMode"))
    self.lane_centering_enabled = self.lane_guidance_mode == LaneGuidanceMode.NRDR
    self.lane_centering_min_speed_mph = lane_centering_min_speed_mph(snapshot.get("LaneCenteringMinSpeed"))
    self.lane_centering_pause_on_signal = read_bool(snapshot, "LaneCenteringPauseOnSignal", True)
    # Leave nonfinite inputs visible to the controller's existing fail-closed gate.
    self.lane_centering_e2e_authority = read_float(snapshot, "LaneCenteringE2EAuthority", 0.0)
    self.lane_centering_strength = lane_centering_strength(snapshot.get("LaneCenteringStrength"))
    self.lane_center_offset = read_float(snapshot, "LaneCenterOffset", 0.0)

  def get_params_sp(self, sm: messaging.SubMaster) -> None:
    if time.monotonic() - self._param_update_time > PARAMS_UPDATE_PERIOD:
      self.blinker_pause_lateral.get_params()
      self.update_lane_centering_params()

      self._param_update_time = time.monotonic()

  def nrdr_lane_centering_enabled(self, sm: messaging.SubMaster) -> bool:
    """Permit NRDR only when the current model action atomically selected it."""
    return nrdr_model_action_allowed(
      sm['modelV2'].action.laneGuidanceMode,
      bool(sm.all_checks(['modelV2'])),
    )

  def get_lat_active(self, sm: messaging.SubMaster) -> bool:
    # The command and PTM mismatch trace must use the same blinker-pause decision.
    if self._lat_active_frame != sm.frame:
      self.lat_active = self._get_lat_active(sm)
      self._lat_active_frame = sm.frame
    return self.lat_active

  def _get_lat_active(self, sm: messaging.SubMaster) -> bool:
    if self.blinker_pause_lateral.update(sm['carState']):
      return False

    ss_sp = sm['selfdriveStateSP']
    if ss_sp.mads.available:
      return bool(ss_sp.mads.active)

    # MADS not available, use stock state to engage
    return bool(sm['selfdriveState'].active)

  @staticmethod
  def get_lead_data(src: log.RadarState.LeadData) -> dict:
    return {
      'dRel': src.dRel,
      'yRel': src.yRel,
      'vRel': src.vRel,
      'aRel': src.deprecated.aRel,
      'vLead': src.vLead,
      'dPath': src.deprecated.dPath,
      'vLat': src.deprecated.vLat,
      'vLeadK': src.vLeadK,
      'aLeadK': src.aLeadK,
      'fcw': src.deprecated.fcw,
      'status': src.present,
      'aLeadTau': src.aLeadTau,
      'modelProb': src.modelProb,
      'radar': src.radar,
      'radarTrackId': src.radarTrackId,
    }

  def state_control_ext(self, sm: messaging.SubMaster) -> custom.CarControlSP:
    if sm.recv_frame['radarState'] != self._lead_frame:
      self._lead_frame = sm.recv_frame['radarState']
      self._leads = (self.get_lead_data(sm['radarState'].leadOne), self.get_lead_data(sm['radarState'].leadTwo))

    # MADS state
    mads_src = sm['selfdriveStateSP'].mads
    mads = {
      'state': mads_src.state,
      'enabled': mads_src.enabled,
      'active': mads_src.active,
      'available': mads_src.available,
    }

    # ICBM state
    icbm_src = sm['selfdriveStateSP'].intelligentCruiseButtonManagement
    icbm = {
      'state': icbm_src.state,
      'sendButton': icbm_src.sendButton,
      'vTarget': icbm_src.vTarget,
    }

    CC_SP = custom.CarControlSP.new_message(leadOne=self._leads[0], leadTwo=self._leads[1], mads=mads,
                                            intelligentCruiseButtonManagement=icbm)
    (CC_SP.civicPcmEnabled, CC_SP.civicPcmReferenceSpeed, CC_SP.civicPcmReferenceMonoTime) = pcm_reference(
      self.CP, self.CP_SP, sm['longitudinalPlan'].speeds, sm.logMonoTime['longitudinalPlan'],
      sm.all_checks(['longitudinalPlan']),
    )
    if CC_SP.civicPcmEnabled:
      # all_checks adds a rate check. For selfdriveState, the service this loop polls, that is the loop's
      # own rate: it failed below 80 Hz and withheld free cruise most of the time.
      (CC_SP.civicPcmCoastEligible, CC_SP.civicPcmCruiseSpeed) = pcm_coast_eligible(
        sm['longitudinalPlan'], sm['radarState'], sm['carState'].vCruise,
        sm.all_checks(['longitudinalPlan', 'radarState', 'carState', 'driverMonitoringState'])
        and sm.all_alive(['selfdriveState']) and sm.all_valid(['selfdriveState']),
        bool(sm['driverMonitoringState'].noResponseForceDecel or str(sm['selfdriveState'].state) == "softDisabling"),
      )

    return CC_SP

  def lane_centering_state(self, sm: messaging.SubMaster) -> custom.LaneCenteringStateSP:
    state = custom.LaneCenteringStateSP.new_message()
    source = self.lane_centering.diagnostics
    state.reason = source.reason.value
    state.speedArmed = source.speed_armed
    state.active = source.active
    state.correctionCurvature = source.correction_curvature
    state.targetCorrectionCurvature = source.target_correction_curvature
    state.centerError = source.center_error
    state.effectiveCenterError = source.effective_center_error
    state.laneWidth = source.lane_width
    state.lookahead = source.lookahead
    state.minLaneProbability = source.min_lane_probability
    state.maxLaneStd = source.max_lane_std
    model_sp = sm['modelDataV2SP']
    mode = model_action_lane_guidance_mode(
      sm['modelV2'].action.laneGuidanceMode,
      bool(sm.all_checks(['modelV2'])),
    )
    sidecar_mode = model_frame_lane_guidance_mode(
      model_sp.laneGuidanceMode,
      bool(sm.all_checks(['modelV2', 'modelDataV2SP'])),
      model_sp.modelMonoTime,
      sm.logMonoTime['modelV2'],
    )
    state.laneGuidanceMode = int(mode)
    blendful_details_valid = mode == sidecar_mode == LaneGuidanceMode.BLENDFUL
    state.blendfulDetailsValid = blendful_details_valid
    state.blendfulTrust = float(model_sp.blendfulTrust) if blendful_details_valid else 0.0
    state.blendfulCorrectionCurvature = float(model_sp.blendfulCurvature) if blendful_details_valid else 0.0
    state.blendfulActive = blendful_details_valid and (
      state.blendfulTrust > 0.0 or abs(state.blendfulCorrectionCurvature) > 1e-9
    )
    state.blendfulGoingAround = bool(model_sp.blendfulGoingAround) if blendful_details_valid else False
    return state

  @staticmethod
  def publish_ext(CC_SP: custom.CarControlSP, sm: messaging.SubMaster, pm: messaging.PubMaster) -> None:
    cc_sp_send = messaging.new_message('carControlSP')
    cc_sp_send.valid = sm['carState'].canValid
    cc_sp_send.carControlSP = CC_SP

    pm.send('carControlSP', cc_sp_send)

  @staticmethod
  def publish_lane_centering_state(state: custom.LaneCenteringStateSP, pm: messaging.PubMaster) -> None:
    state_send = messaging.new_message('laneCenteringStateSP')
    state_send.valid = True
    state_send.laneCenteringStateSP = state
    pm.send('laneCenteringStateSP', state_send)

  def run_ext(self, sm: messaging.SubMaster, pm: messaging.PubMaster) -> None:
    CC_SP = self.state_control_ext(sm)
    self.publish_ext(CC_SP, sm, pm)
    if self._lane_centering_state_publish_frame == 0:
      self.publish_lane_centering_state(self.lane_centering_state(sm), pm)
    self._lane_centering_state_publish_frame = (
      self._lane_centering_state_publish_frame + 1
    ) % LANE_CENTERING_STATE_PUBLISH_INTERVAL
