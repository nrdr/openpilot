#!/usr/bin/env python3
import math
from numbers import Number

from openpilot.cereal import log
from opendbc.car.structs import car
import openpilot.cereal.messaging as messaging
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import config_realtime_process, DT_CTRL, Priority, Ratekeeper
from openpilot.common.swaglog import cloudlog
from opendbc.car.car_helpers import interfaces
from opendbc.car.vehicle_model import VehicleModel
from openpilot.selfdrive.controls.lib.drive_helpers import clip_curvature
from openpilot.selfdrive.controls.lib.lane_centering import lane_centering_action_time
from openpilot.selfdrive.controls.lib.latcontrol import LatControl
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle, STEER_ANGLE_SATURATION_THRESHOLD
from openpilot.selfdrive.controls.lib.latcontrol_curvature import LatControlCurvature
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.controls.lib.longcontrol import LongControl
from openpilot.selfdrive.car.lateral_gear import steering_gear_allowed
from openpilot.selfdrive.modeld.modeld import LAT_SMOOTH_SECONDS
from openpilot.selfdrive.locationd.helpers import PoseCalibrator, Pose, gate_calibrated_pose_angular_velocity

from openpilot.sunnypilot.livedelay.helpers import get_lat_delay
from openpilot.sunnypilot.selfdrive.car.opendbc_config import build_sunnypilot_car_config
from openpilot.sunnypilot.selfdrive.controls.controlsd_ext import ControlsExt
from openpilot.nrdr.hooks import allow_longitudinal, apply_hud_lead, finalize_lateral_torque, stopping_inputs, vehicle_model_state
from openpilot.nrdr.hooks.controlsd import lane_change_request
from openpilot.nrdr.features.driver_policy.pcm_engagement import PcmEngagement
from openpilot.nrdr.features.longitudinal.policy import longitudinal_personality, nrdr_longitudinal_enabled
from openpilot.nrdr.features.lateral.model_source import ModelActionRamp, PTM_LAT_SMOOTH_SECONDS

State = log.SelfdriveState.OpenpilotState
LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection

ACTUATOR_FIELDS = tuple(car.CarControl.Actuators.schema.fields.keys())


class Controls(ControlsExt):
  def __init__(self) -> None:
    self.params = Params()
    cloudlog.info("controlsd is waiting for CarParams")
    self.CP = messaging.log_from_bytes(self.params.get("CarParams", block=True), car.CarParams)
    cloudlog.info("controlsd got CarParams")

    # Initialize sunnypilot controlsd extension and base model state
    ControlsExt.__init__(self, self.CP, self.params)

    self.CI = interfaces[self.CP.carFingerprint](self.CP, self.CP_SP, build_sunnypilot_car_config(self.params))

    self.sm = messaging.SubMaster(['lateralDelay', 'vehicleParameters', 'lateralTorqueParameters', 'modelV2', 'selfdriveState',
                                   'extrinsicsCalibration', 'deviceMotion', 'longitudinalPlan', 'lateralManeuverPlan', 'carState', 'carOutput',
                                   'driverMonitoringState', 'onroadEvents', 'driverAssistance'] + self.sm_services_ext,
                                  poll='selfdriveState')
    self.pm = messaging.PubMaster(['carControl', 'controlsState'] + self.pm_services_ext)

    self.steer_limited_by_safety = False
    self.pcm_engagement = PcmEngagement()
    self.curvature = 0.0
    self.desired_curvature = 0.0

    self.pose_calibrator = PoseCalibrator()
    self.calibrated_pose: Pose | None = None

    self.LoC = LongControl(self.CP, self.CP_SP)
    self.VM = VehicleModel(self.CP)
    self.LaC: LatControl
    # Angle/curvature cars can still carry PID or torque tuning data. Only
    # torque-actuated controllers consume the corresponding per-frame hooks.
    self.torque_tuning = self.CP.lateralTuning.which() if self.CP.steerControlType == car.CarParams.SteerControlType.torque else None
    if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
      self.LaC = LatControlAngle(self.CP, self.CP_SP, self.CI, DT_CTRL)
    elif self.CP.steerControlType == car.CarParams.SteerControlType.curvature:
      self.LaC = LatControlCurvature(self.CP, self.CP_SP, self.CI, DT_CTRL)
    else:
      if self.torque_tuning == 'pid':
        self.LaC = LatControlPID(self.CP, self.CP_SP, self.CI, DT_CTRL)
      elif self.torque_tuning == 'torque':
        self.LaC = LatControlTorque(self.CP, self.CP_SP, self.CI, DT_CTRL)
      self.LaC = ControlsExt.initialize_lateral_control(self, self.LaC, self.CI, DT_CTRL)

    ptm_controller = getattr(self.LaC, "firmware_profile", None) is not None
    self.model_action_ramp = ModelActionRamp() if ptm_controller else None

  def update(self):
    self.sm.update(15)
    if self.sm.updated["extrinsicsCalibration"]:
      self.pose_calibrator.feed_extrinsics_calibration(self.sm['extrinsicsCalibration'])
    # deviceMotion runs below the controls rate, so retain its latest calibrated
    # yaw sample while SubMaster's service validity/freshness checks stay green.
    # Once those checks fail, a finite cached sample is explicitly invalid until
    # a new valid deviceMotion message replaces it.
    gate_calibrated_pose_angular_velocity(
      self.calibrated_pose,
      self.sm.all_checks(['deviceMotion']),
      self.pose_calibrator.calib_valid,
    )
    if self.sm.updated["deviceMotion"]:
      device_motion = Pose.from_device_motion(self.sm['deviceMotion'])
      self.calibrated_pose = self.pose_calibrator.build_calibrated_pose(device_motion)
      gate_calibrated_pose_angular_velocity(
        self.calibrated_pose,
        self.sm.all_checks(['deviceMotion']),
        self.pose_calibrator.calib_valid,
      )

  def state_control(self):
    CS = self.sm['carState']
    # Resolve activity before capturing one live settings snapshot for this frame.
    standstill = abs(CS.vEgo) <= max(self.CP.minSteerSpeed, 0.3) or CS.standstill
    requested_lat_active = self.get_lat_active(self.sm)
    lat_active = requested_lat_active and steering_gear_allowed(CS.gearShifter) and not CS.steerFaultTemporary and not CS.steerFaultPermanent and \
                 (not standstill or self.CP.steerAtStandstill)

    # Update VehicleModel
    lp = self.sm['vehicleParameters']
    x, sr, angle_offset, _measured_steer_angle = vehicle_model_state(self, lp, CS, lat_active)
    self.lat_delay = get_lat_delay(self.nrdr_lateral_snapshot, self.sm["lateralDelay"].lateralDelay, self.CP.steerActuatorDelay,
                                   delay_schedule=getattr(self.LaC, "delay_schedule", None), v_ego=CS.vEgo)
    self.VM.update_params(x, sr)

    self.curvature = self.steer_ratio_latch.selection.measured_curvature(
      self.VM, CS.steeringAngleDeg, CS.vEgo, lp.roll, angle_offset_deg=angle_offset)

    # Update Torque Params
    if self.torque_tuning == 'torque':
      torque_params = self.sm['lateralTorqueParameters']
      if self.sm.all_checks(['lateralTorqueParameters']) and torque_params.useParams:
        self.LaC.update_torque_parameters(torque_params.latAccelFactorFiltered, torque_params.latAccelOffsetFiltered,
                                           torque_params.frictionCoefficientFiltered)

        self.LaC.extension.update_limits()

      self.LaC.extension.update_model_v2(self.sm['modelV2'])

      self.LaC.extension.update_lateral_lag(self.lat_delay)

    elif self.torque_tuning == 'pid':
      self.LaC.update_model_v2(self.sm['modelV2'])

    long_plan = self.sm['longitudinalPlan']
    model_v2 = self.sm['modelV2']

    CC = car.CarControl.new_message()
    CC.enabled = self.sm['selfdriveState'].enabled

    CC.latActive = lat_active
    CC.longActive = CC.enabled and allow_longitudinal(CS, self.CI.DRIVABLE_GEARS, self.CP.brand) and \
                    not any(e.overrideLongitudinal for e in self.sm['onroadEvents']) and \
                    (self.CP.openpilotLongitudinalControl or not self.CP_SP.pcmCruiseSpeed)

    actuators = CC.actuators
    actuators.longControlState = self.LoC.long_control_state

    # Enable blinkers while lane changing
    if model_v2.meta.laneChangeState != LaneChangeState.off:
      CC.leftBlinker = model_v2.meta.laneChangeDirection == LaneChangeDirection.left
      CC.rightBlinker = model_v2.meta.laneChangeDirection == LaneChangeDirection.right

    if not CC.latActive:
      self.LaC.reset()
      self.lane_centering.reset()
    if not CC.longActive:
      self.LoC.reset()

    # accel PID loop
    pid_accel_limits = self.CI.get_pid_accel_limits(self.CP, self.CP_SP, CS.vEgo, CS.vCruise * CV.KPH_TO_MS)
    long_pitch, long_drel = stopping_inputs(self.calibrated_pose, long_plan)
    self.LoC.set_plan(long_plan, self.sm.updated['longitudinalPlan'])
    actuators.accel = float(self.LoC.update(CC.longActive, CS, long_plan.aTarget, long_plan.shouldStop, pid_accel_limits,
                                            pitch=long_pitch, drel=long_drel,
                                            personality=self.sm['selfdriveState'].personality))

    # Steering PID loop and lateral MPC
    # Reset desired curvature to current to avoid violating the limits on engage
    if self.sm.valid['lateralManeuverPlan']:
      new_desired_curvature = self.sm['lateralManeuverPlan'].desiredCurvature if CC.latActive else self.curvature
    else:
      new_desired_curvature = model_v2.action.desiredCurvature if CC.latActive else self.curvature
      if self.model_action_ramp is not None:
        new_desired_curvature = self.model_action_ramp.update(new_desired_curvature, self.sm.updated['modelV2'], CC.latActive)

    new_desired_curvature = self.lane_centering.update(
      new_desired_curvature, model_v2, CS.vEgo,
      self.lane_centering_min_speed_mph,
      self.nrdr_lane_centering_enabled(self.sm),
      self.lane_center_offset,
      self.lane_centering_e2e_authority,
      self.lane_centering_strength,
      CC.latActive and not self.sm.valid['lateralManeuverPlan'],
      bool(self.sm.all_checks(['modelV2'])),
      self.lane_centering_pause_on_signal,
      bool(CS.leftBlinker or CS.rightBlinker),
      bool(CS.steeringPressed), model_frame=self.sm.logMonoTime['modelV2'],
      action_time=lane_centering_action_time(model_v2))

    new_desired_curvature = lane_change_request(self, CS, model_v2, lp, new_desired_curvature, CC.latActive, DT_CTRL)
    self.desired_curvature, curvature_limited = clip_curvature(CS.vEgo, self.desired_curvature, new_desired_curvature, lp.roll)
    lat_delay = self.lat_delay + (PTM_LAT_SMOOTH_SECONDS if self.model_action_ramp is not None else LAT_SMOOTH_SECONDS)

    actuators.curvature = self.desired_curvature
    steer, lateral_output, lac_log = self.LaC.update(CC.latActive, CS, self.VM, lp,
                                                     self.steer_limited_by_safety, self.desired_curvature,
                                                     self.calibrated_pose, curvature_limited, lat_delay)
    if self.CP.steerControlType == car.CarParams.SteerControlType.torque:
      steer = finalize_lateral_torque(self, float(steer), CS, CC.latActive, DT_CTRL)
      lac_log.output = float(steer)
    actuators.torque = float(steer)
    if self.CP.steerControlType == car.CarParams.SteerControlType.curvature:
      actuators.curvature = float(lateral_output)
    else:
      actuators.steeringAngleDeg = float(lateral_output)
    # Ensure no NaNs/Infs
    for p in ACTUATOR_FIELDS:
      attr = getattr(actuators, p)
      if not isinstance(attr, Number):
        continue

      if not math.isfinite(attr):
        cloudlog.error(f"actuators.{p} not finite {actuators.to_dict()}")
        setattr(actuators, p, 0.0)

    return CC, lac_log

  def publish(self, CC, lac_log):
    CS = self.sm['carState']
    longitudinal_allowed = allow_longitudinal(CS, self.CI.DRIVABLE_GEARS, self.CP.brand)

    # Orientation and angle rates can be useful for carcontroller
    # Only calibrated (car) frame is relevant for the carcontroller
    CC.currentCurvature = self.curvature
    if self.calibrated_pose is not None:
      CC.orientationNED = self.calibrated_pose.orientation.xyz.tolist()
      CC.angularVelocity = self.calibrated_pose.angular_velocity.xyz.tolist()

    CC.cruiseControl.override = CC.enabled and not CC.longActive and (self.CP.openpilotLongitudinalControl or not self.CP_SP.pcmCruiseSpeed)
    # selfdriveState can trail this carState by a loop. A PCM engagement is cancelled as declined
    # only once selfdrived has had time to enable on it.
    declined = self.pcm_engagement.declined(CS.cruiseState.enabled, CC.enabled)
    CC.cruiseControl.cancel = CS.cruiseState.enabled and (not longitudinal_allowed or declined or not self.CP.pcmCruise)
    CC.cruiseControl.resume = longitudinal_allowed and CC.enabled and CS.cruiseState.standstill and \
                              not self.sm['longitudinalPlan'].shouldStop

    hudControl = CC.hudControl
    hudControl.setSpeed = float(CS.vCruiseCluster * CV.KPH_TO_MS)
    hudControl.speedVisible = CC.enabled
    hudControl.lanesVisible = CC.enabled
    hudControl.leadVisible = self.sm['longitudinalPlan'].hasLead
    hudControl.leadDistanceBars = longitudinal_personality(
      self.sm['selfdriveState'].personality, nrdr_longitudinal_enabled(self.CP),
    ) + 1
    apply_hud_lead(hudControl, self.sm['radarState'].leadOne)
    hudControl.visualAlert = self.sm['selfdriveState'].alertHudVisual

    hudControl.rightLaneVisible = True
    hudControl.leftLaneVisible = True
    if self.sm.valid['driverAssistance']:
      hudControl.leftLaneDepart = self.sm['driverAssistance'].leftLaneDeparture
      hudControl.rightLaneDepart = self.sm['driverAssistance'].rightLaneDeparture

    lat_active_for_mismatch = self.get_lat_active(self.sm)
    if lat_active_for_mismatch:
      CO = self.sm['carOutput']
      if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
        self.steer_limited_by_safety = abs(CC.actuators.steeringAngleDeg - CO.actuatorsOutput.steeringAngleDeg) > \
                                              STEER_ANGLE_SATURATION_THRESHOLD
      else:
        self.steer_limited_by_safety = abs(CC.actuators.torque - CO.actuatorsOutput.torque) > 1e-2

    # TODO: both controlsState and carControl valids should be set by
    #       sm.all_checks(), but this creates a circular dependency

    # controlsState
    dat = messaging.new_message('controlsState')
    dat.valid = CS.canValid
    cs = dat.controlsState

    cs.curvature = self.curvature
    cs.longitudinalPlanMonoTime = self.sm.logMonoTime['longitudinalPlan']
    cs.lateralPlanMonoTime = self.sm.logMonoTime['modelV2']
    cs.desiredCurvature = self.desired_curvature
    cs.longControlState = self.LoC.long_control_state
    cs.upAccelCmd = float(self.LoC.pid.p)
    cs.uiAccelCmd = float(self.LoC.pid.i)
    cs.ufAccelCmd = float(self.LoC.pid.f)
    if self.LoC.personal_pedal:
      cs.deprecated.vPid = float(self.LoC.nrdr_controller.v_pid)
    cs.forceDecel = bool(self.sm['driverMonitoringState'].noResponseForceDecel or
                         (self.sm['selfdriveState'].state == State.softDisabling))

    # trigger the car's stock driver monitoring escalation
    CC.driverMonitoringEscalation = cs.forceDecel

    if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
      cs.lateralControlState.angleState = lac_log
    elif self.CP.steerControlType == car.CarParams.SteerControlType.curvature:
      cs.lateralControlState.curvatureState = lac_log
    elif self.torque_tuning == 'pid':
      if lac_log._has('ptmTesting'):
        # Measurement only: preserve actual subscription IDs and the operands
        # of the existing mismatch check. Normal PTM has no such payload.
        trace = lac_log.ptmTesting
        trace.carStateMonoTime = self.sm.logMonoTime['carState']
        trace.carOutputMonoTime = self.sm.logMonoTime['carOutput']
        trace.vehicleParametersMonoTime = self.sm.logMonoTime['vehicleParameters']
        trace.modelMonoTime = self.sm.logMonoTime['modelV2']
        trace.mismatchEvaluated = lat_active_for_mismatch
        trace.comparedCommand = float(CC.actuators.torque)
        trace.comparedApplied = float(self.sm['carOutput'].actuatorsOutput.torque)
        trace.nextSteerLimited = bool(self.steer_limited_by_safety)
      cs.lateralControlState.pidState = lac_log
    elif self.torque_tuning == 'torque':
      cs.lateralControlState.torqueState = lac_log

    self.pm.send('controlsState', dat)

    # carControl
    cc_send = messaging.new_message('carControl')
    cc_send.valid = CS.canValid
    cc_send.carControl = CC
    self.pm.send('carControl', cc_send)

  def run(self):
    rk = Ratekeeper(100, print_delay_threshold=None)
    while True:
      self.update()
      CC, lac_log = self.state_control()
      self.publish(CC, lac_log)
      self.get_params_sp(self.sm)
      self.run_ext(self.sm, self.pm)
      rk.monitor_time()


def main():
  config_realtime_process(4, Priority.CTRL_HIGH)
  controls = Controls()
  controls.run()


if __name__ == "__main__":
  main()
