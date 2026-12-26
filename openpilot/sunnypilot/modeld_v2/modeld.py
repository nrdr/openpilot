#!/usr/bin/env python3
"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

from collections.abc import Callable
from functools import partial
import gc
import os
os.environ['GMMU'] = '0'
import numpy as np
import threading
import time
from setproctitle import setproctitle

import openpilot.cereal.messaging as messaging
from openpilot.common.hardware import COMMA_HARDWARE
from openpilot.common.constants import CV
from openpilot.selfdrive.modeld.helpers import chestnut_present, wait_for_chestnut
from openpilot.cereal import log
from opendbc.car.structs import car
from openpilot.cereal.services import SERVICE_LIST
from openpilot.cereal.messaging import PubMaster, SubMaster
from openpilot.cereal.visionipc import VisionStreamType
from msgq.visionipc import VisionIpcClient, VisionBuf
from opendbc.car.car_helpers import get_demo_car_params
from openpilot.common.swaglog import cloudlog
from openpilot.common.params import Params
from openpilot.nrdr.features.model_inputs import LiveAngleLookahead, action_time_input, model_fidx
from openpilot.common.hardware.usb import cable_connected, usb_host_connected
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import config_realtime_process, DT_MDL
from openpilot.common.transformations.camera import DEVICE_CAMERAS
from openpilot.common.transformations.model import get_warp_matrix
from openpilot.selfdrive.controls.lib.desire_helper import DesireHelper
from openpilot.selfdrive.controls.lib.drive_helpers import get_accel_from_plan, smooth_value
from openpilot.selfdrive.modeld.modeld import ChestnutGpuState, set_lateral_action_timing

from openpilot.sunnypilot.modeld_v2.fill_model_msg import fill_model_msg, fill_pose_msg, PublishState, get_curvature_from_output
from openpilot.sunnypilot.modeld_v2.parse_model_outputs import Parser
from openpilot.sunnypilot.modeld_v2.blendful import Blendful
from openpilot.sunnypilot.modeld_v2.constants import ModelConstants, Plan
from openpilot.sunnypilot.modeld_v2.meta_helper import load_meta_constants
from openpilot.sunnypilot.modeld_v2.camera_offset_helper import CameraOffsetHelper
from openpilot.sunnypilot import jetlink_adapter
from openpilot.sunnypilot.modeld_v2.light_frame import get_light_warp_matrix
from openpilot.sunnypilot.modeld_v2.speed_limit_input import SpeedLimitInput
from openpilot.sunnypilot.livedelay.helpers import get_lat_delay
from openpilot.sunnypilot.modeld_v2.modeld_base import ModelStateBase
from openpilot.sunnypilot.modeld_v2.helpers import load_model
from openpilot.sunnypilot.modeld_v2.frame_fusion import fused_with_warp
from openpilot.sunnypilot.modeld_v2.model_adapters import get_model_adapter
from openpilot.sunnypilot.models.helpers import get_active_bundle
from openpilot.sunnypilot.selfdrive.controls.lib.relc import RoadEdgeLaneChangeController
from openpilot.nrdr.features.services import ModelAdmissionError, admit_selected_artifact, admit_default_artifact
from openpilot.nrdr.features.lateral.model_source import PTM_LAT_SMOOTH_SECONDS, delay_input, lateral_source, model_uses_plan
from openpilot.nrdr.features.lateral.lane_guidance import LaneGuidanceMode, lane_guidance_mode_from_params
from openpilot.nrdr.features.lateral.turn_desire_refresh import SINGLE_PULSE_MODELS
from openpilot.nrdr.features.lateral import lateral_speed_bound
from openpilot.nrdr.features.lateral.lateral_speed_bound import LateralSpeedBound, plan_speed

PROCESS_NAME = "openpilot.selfdrive.modeld.modeld_tinygrad"
BIG_MODEL_TIMEOUT = 60


def _pkl_exists(path):
  from openpilot.common.file_chunker import get_manifest_path
  return os.path.isfile(path) or os.path.isfile(get_manifest_path(path))


def _find_driving_pkl(bundle):
  if (override := os.environ.get('COMBINED_MODEL_PKL')) and _pkl_exists(override):
    return override
  if bundle is None or not bundle.models:
    return None
  from openpilot.common.hardware.hw import Paths
  model_root = Paths.model_root()

  pkl_name = bundle.models[0].artifact.fileName
  pkl_path = os.path.join(model_root, pkl_name)
  if _pkl_exists(pkl_path):
    return pkl_path
  return None


class FrameMeta:
  frame_id: int = 0
  timestamp_sof: int = 0
  timestamp_eof: int = 0

  def __init__(self, vipc=None):
    if vipc is not None:
      self.frame_id, self.timestamp_sof, self.timestamp_eof = vipc.frame_id, vipc.timestamp_sof, vipc.timestamp_eof


class ModelState(ModelStateBase):
  inputs: dict[str, np.ndarray]
  prev_desire: np.ndarray

  def __init__(self, cam_w: int, cam_h: int, chestnut: bool = False):
    ModelStateBase.__init__(self)

    env_pkl = os.environ.get('COMBINED_MODEL_PKL')
    if env_pkl and _pkl_exists(env_pkl):
      model_bundle = None
    else:
      model_bundle = get_active_bundle(chestnut=chestnut)
    self.generation = model_bundle.generation if model_bundle is not None else None
    self.single_turn_pulse = getattr(model_bundle, 'internalName', None) in SINGLE_PULSE_MODELS
    self.aragonos = getattr(model_bundle, 'ref', None) == 'nrdr-aragonos-v1'
    overrides = {override.key: override.value for override in model_bundle.overrides} if model_bundle else {}

    self.LAT_SMOOTH_SECONDS = float(overrides.get('lat', ".0"))
    self.LONG_SMOOTH_SECONDS = float(overrides.get('long', ".0"))
    self.MIN_LAT_CONTROL_SPEED = 0.3
    self.PLANPLUS_CONTROL: float = 1.0
    self.chestnut = chestnut

    pkl_path = _find_driving_pkl(model_bundle)
    assert pkl_path is not None, f"No driving pkl found for {'chestnut' if chestnut else 'small model'} — all models must be compiled with compile_modeld.py"
    self._init_combined(pkl_path, cam_w, cam_h, model_bundle)

  def _init_combined(self, pkl_path, cam_w, cam_h, bundle):
    device = ('AMD' if self.chestnut else 'QCOM') if COMMA_HARDWARE else 'CPU'
    pkl_path = (admit_selected_artifact(pkl_path, bundle, (cam_w, cam_h), device=device) if bundle is not None
                else admit_default_artifact(pkl_path))
    cloudlog.warning(f"loading combined pkl: {pkl_path}")
    jits = load_model(pkl_path, extend=fused_with_warp(cam_w, cam_h, self.chestnut))

    metadata = jits['metadata']
    self.WARP_DEV = metadata.get('warp_dev', 'QCOM') if COMMA_HARDWARE else 'CPU'
    self.DEV = device
    self.QUEUE_DEV = self.DEV
    self.adapter = get_model_adapter(jits, cam_w, cam_h, self.DEV, self.QUEUE_DEV, self.WARP_DEV, self.chestnut)
    self.vision_output_slices = self.adapter.vision_output_slices
    self.policy_output_slices = self.adapter.policy_output_slices
    self._policy_slices_list = self.adapter._policy_slices_list
    # Upstream encodes a constant action scale as a slice marker, not a prediction.
    self.action_curvature_speed = next((s['action_curvature_speed'].stop for s in (self.vision_output_slices, *self._policy_slices_list)
                                        if 'action_curvature_speed' in s), None)
    if self.action_curvature_speed is not None and self.action_curvature_speed <= 0:
      raise ValueError("Invalid action curvature speed")
    output_names = set(self.vision_output_slices).union(*self._policy_slices_list)
    self.uses_plan = model_uses_plan(output_names, self.mlsim)
    self._combined_model_type = self.adapter._combined_model_type
    self._vision_input_names = self.adapter._vision_input_names
    self.numpy_inputs = self.adapter.numpy_inputs
    self.timed_action_head = 'action' in output_names and 'action_t' in self.numpy_inputs
    self._policy_keys = self.adapter._policy_keys
    self._has_on_policy = self.adapter._has_on_policy
    self._desire_key = self.adapter._desire_key
    self._road_key = self.adapter._road_key
    self._wide_key = self.adapter._wide_key
    self.frame_buf_params = self.adapter.frame_buf_params

    is_20hz = bundle.is20hz if bundle else self._combined_model_type in ('split', 'multi_policy')
    if is_20hz:
      from openpilot.sunnypilot.models.split_model_constants import SplitModelConstants
      self.constants = SplitModelConstants()
    else:
      self.constants = ModelConstants()

    self.parser = Parser()
    self.prev_desire = np.zeros(self.constants.DESIRE_LEN, dtype=np.float32)

  def warmup(self) -> None:
    dummy_frames, transforms, dummy_inputs = self.adapter.get_dummy_inputs()
    if 'fidx' in dummy_inputs:
      dummy_inputs['fidx'][:] = 3.
    self.run(dummy_frames, transforms, dummy_inputs)
    self.adapter.reset_warmup_buffers()
    self.prev_desire[:] = 0

  def clear_turn_desire(self) -> None:
    for name, queue in self.adapter.input_queues.items():
      if 'desire' in name and queue.shape[-1] == self.constants.DESIRE_LEN:
        # written through the host mapping: a tensor op here compiles a kernel mid-drive, ~0.5 s on the first turn
        buffer = queue.uop.buffer
        history = np.frombuffer(buffer.as_memoryview(allow_zero_copy=True), dtype=queue.dtype.fmt).reshape(queue.shape)
        history[..., [log.Desire.turnLeft, log.Desire.turnRight]] = 0
        if buffer.get_storage().host is None:  # as_memoryview copied non-mapped VRAM
          from tinygrad.tensor import Tensor
          buffer.copy_from(Tensor(history, device='NPY')._buffer())

  @property
  def mlsim(self) -> bool:
    return bool(self.generation is not None and self.generation >= 11)

  @property
  def vision_input_names(self) -> list[str]:
    return self._vision_input_names

  @property
  def desire_key(self) -> str:
    return self._desire_key

  def run(self, bufs: dict[str, VisionBuf], transforms: dict[str, np.ndarray],
          inputs: dict[str, np.ndarray],
          after_enqueue: Callable[[], None] | None = None) -> dict[str, np.ndarray] | None:
    self.adapter.copy_frames(bufs)

    desire_key = self.desire_key
    inputs[desire_key][0] = 0
    (self.numpy_inputs[desire_key].flat if self.adapter.is_native else self.numpy_inputs[desire_key])[:] = \
      np.where(inputs[desire_key] - self.prev_desire > .99, inputs[desire_key], 0)
    self.prev_desire[:] = inputs[desire_key]

    for key in ('traffic_convention', 'lateral_control_params', 'action_t', 'speed_limit'):
      if key in self.numpy_inputs and key in inputs:
        self.numpy_inputs[key][:] = inputs[key]
    if 'fidx' in self.numpy_inputs:
      self.numpy_inputs['fidx'][:] = inputs.get('fidx', 3.)

    if self.adapter.is_native:
      for i, key in enumerate(self._vision_input_names):
        self.numpy_inputs['tfm'][i] = transforms[key].reshape(3, 3)
      if 'light_tfm' in self.numpy_inputs:
        self.numpy_inputs['light_tfm'][0] = transforms['light'].reshape(3, 3)
    else:
      self.numpy_inputs['tfm'][:, :] = transforms[self._road_key].reshape(3, 3)
      self.numpy_inputs['big_tfm'][:, :] = transforms[self._wide_key].reshape(3, 3)

    raw_outputs = self.adapter.run()

    if after_enqueue is not None:
      after_enqueue()

    if self._combined_model_type == 'supercombo':
      model_output = raw_outputs.numpy().flatten()
      if not np.all(np.isfinite(model_output)):
        raise RuntimeError("model output not finite")
      sliced = {k: model_output[np.newaxis, v] for k, v in self.vision_output_slices.items()}
      outputs = self.parser.parse_outputs(sliced)
      if 'prev_feat' in self.numpy_inputs and 'hidden_state' in self.vision_output_slices:
        (self.numpy_inputs['prev_feat'].flat if self.adapter.is_native else self.numpy_inputs['prev_feat'])[:] = \
          model_output[self.vision_output_slices['hidden_state']]
    else:
      model_outputs = [output.numpy().flatten() for output in raw_outputs]
      if not all(np.all(np.isfinite(output)) for output in model_outputs):
        raise RuntimeError("model output not finite")
      vision_output = model_outputs[0]
      vision_sliced = {k: vision_output[np.newaxis, v] for k, v in self.vision_output_slices.items()}
      outputs = self.parser.parse_vision_outputs(vision_sliced)
      vision_hidden_state = outputs.get('hidden_state')

      if 'prev_feat' in self.numpy_inputs and 'hidden_state' in self.vision_output_slices:
        (self.numpy_inputs['prev_feat'].flat if self.adapter.is_native else self.numpy_inputs['prev_feat'])[:] = \
          vision_output[self.vision_output_slices['hidden_state']]

      for i, policy_slices in enumerate(self._policy_slices_list):
        policy_output = model_outputs[i + 1]
        policy_sliced = {k: policy_output[np.newaxis, v] for k, v in policy_slices.items()}
        parsed = self.parser.parse_policy_outputs(policy_sliced)
        if 'off' in self._policy_keys[i] and self._has_on_policy:
          for key in ('plan', 'planplus', 'action'):
            if any(key in self._policy_slices_list[j] for j, k in enumerate(self._policy_keys) if 'on' in k.lower()):
              parsed.pop(key, None)

        outputs = self.parser.merge_policy_outputs(outputs, parsed, vision_hidden_state=vision_hidden_state)

      if 'planplus' in outputs and 'plan' in outputs:
        outputs['plan'] = outputs['plan'] + outputs['planplus']

    if 'desired_curvature' in outputs and 'prev_desired_curv' in self.numpy_inputs:
      buf = self.numpy_inputs['prev_desired_curv']
      buf[0, :-1] = buf[0, 1:]
      buf[0, -1, :] = outputs['desired_curvature'][0, :] if not self.mlsim else 0

    return outputs

  def get_action_from_model(self, model_output: dict[str, np.ndarray], prev_action: log.ModelDataV2.Action,
                            lat_action_t: float, long_action_t: float, v_ego: float,
                            blendful: Callable[[float], float] | None = None, ptm_controller: bool = False,
                            lateral_speed: float | None = None) -> log.ModelDataV2.Action:
    v_lat = v_ego if lateral_speed is None else lateral_speed  # speed that turns the lateral output into curvature
    if 'action' not in model_output:
      plan = model_output['plan'][0]
      desired_accel = get_accel_from_plan(plan[:, Plan.VELOCITY][:, 0], plan[:, Plan.ACCELERATION][:, 0], self.constants.T_IDXS,
                                          action_t=long_action_t)

      curvature_plan = (plan + (self.PLANPLUS_CONTROL - 1.0) * model_output['planplus'][0]
                        if 'planplus' in model_output and self.PLANPLUS_CONTROL != 1.0 else plan)
      desired_curvature = get_curvature_from_output(model_output, curvature_plan, v_lat, lat_action_t, self.mlsim,
                                                   ptm_controller=ptm_controller)
    else:
      desired_accel = model_output['action'][0, 1]
      action_speed = self.action_curvature_speed if self.action_curvature_speed is not None else max(2.5, v_lat)
      desired_curvature = model_output['action'][0, 0] / action_speed**2
      if getattr(self, 'aragonos', False) and 'plan' in model_output and 0. < lat_action_t and v_ego < 50 * CV.MPH_TO_MS:
        # Blend in curvature units at the action head's horizon before guidance and the single output filter.
        weight = 0.25 * min(1., (50. - v_ego * CV.MS_TO_MPH) / 5.)
        path = get_curvature_from_output(model_output, model_output['plan'][0], v_lat, lat_action_t, self.mlsim,
                                         ptm_controller=ptm_controller)
        desired_curvature += weight * (path - desired_curvature)
    if blendful is not None:
      desired_curvature += blendful(desired_curvature)

    stop = v_ego < 0.3 and desired_accel < 0.1
    desired_accel = smooth_value(desired_accel, prev_action.desiredAcceleration, self.LONG_SMOOTH_SECONDS)

    if ptm_controller or (self.generation is not None and self.generation >= 10): # smooth curvature for post FOF models
      if v_ego > self.MIN_LAT_CONTROL_SPEED:
        desired_curvature = smooth_value(desired_curvature, prev_action.desiredCurvature,
                                         PTM_LAT_SMOOTH_SECONDS if ptm_controller else self.LAT_SMOOTH_SECONDS)
      else:
        desired_curvature = prev_action.desiredCurvature

    return log.ModelDataV2.Action(desiredCurvature=float(desired_curvature), desiredAcceleration=float(desired_accel), shouldStop=bool(stop))


def main(demo=False):
  cloudlog.warning("modeld init")

  cloudlog.bind(daemon=PROCESS_NAME)
  setproctitle(PROCESS_NAME)

  # A Jetlink phone also connects over USB. An enumerated Chestnut always takes precedence.
  present = chestnut_present()
  connecting = cable_connected() and not usb_host_connected() and not jetlink_adapter.link_on()
  try:
    CHESTNUT = (present or connecting) and _find_driving_pkl(get_active_bundle(chestnut=True)) is not None
  except ModelAdmissionError:
    cloudlog.exception("invalid chestnut selection, retaining the independent small model")
    CHESTNUT = False
  if CHESTNUT:
    from tinygrad.runtime.ops_amd import AMDDevice
    AMDDevice.wait_timeout_ms = 3000
  JETLINK = jetlink_adapter.prepare(present or CHESTNUT)

  params = Params()
  cap_action_t = params.get_bool("NrdrActionTimeCap")
  speed_bound_enabled = lateral_speed_bound.enabled(params)
  fidx_seconds = np.array([model_fidx(params)], dtype=np.float32)
  params.put_bool("ChestnutLoading", CHESTNUT)
  params.remove("ChestnutActive")

  gc.disable()

  # visionipc clients
  while True:
    available_streams = VisionIpcClient.available_streams("camerad", block=False)
    if available_streams:
      use_extra_client = VisionStreamType.VISION_STREAM_WIDE_ROAD in available_streams and VisionStreamType.VISION_STREAM_NARROW_ROAD in available_streams
      main_wide_camera = VisionStreamType.VISION_STREAM_NARROW_ROAD not in available_streams
      break
    time.sleep(.1)

  vipc_client_main_stream = VisionStreamType.VISION_STREAM_WIDE_ROAD if main_wide_camera else VisionStreamType.VISION_STREAM_NARROW_ROAD
  vipc_client_main = VisionIpcClient("camerad", vipc_client_main_stream, True)
  vipc_client_extra = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_WIDE_ROAD, False)
  cloudlog.warning(f"vision stream set up, main_wide_camera: {main_wide_camera}, use_extra_client: {use_extra_client}")

  while not vipc_client_main.connect(False):
    time.sleep(0.1)
  while use_extra_client and not vipc_client_extra.connect(False):
    time.sleep(0.1)

  cam_w, cam_h = vipc_client_main.width, vipc_client_main.height
  assert cam_w is not None and cam_h is not None
  cloudlog.warning(f"connected main cam with buffer size: {vipc_client_main.buffer_len} ({cam_w} x {cam_h})")
  if use_extra_client:
    cloudlog.warning(f"connected extra cam with buffer size: {vipc_client_extra.buffer_len} ({vipc_client_extra.width} x {vipc_client_extra.height})")

  cloudlog.warning("loading model")
  st = time.monotonic()

  model = None
  if CHESTNUT:
    big_model = None
    def load_big():
      nonlocal big_model
      try:
        wait_for_chestnut()
        m = ModelState(cam_w=cam_w, cam_h=cam_h, chestnut=True)
        m.warmup()
        big_model = m
      except Exception:
        cloudlog.exception("chestnut load failed")
    loader = threading.Thread(target=load_big, daemon=True)
    loader.start()
    loader.join(BIG_MODEL_TIMEOUT)
    model = big_model
    if model is None and not params.get_bool("ChestnutRetry"):
      # a crank can cut the chestnut power during the load, retry once with an onroad cycle
      cloudlog.error("big model load failed, cycling onroad to retry")
      params.put_bool("ChestnutRetry", True)
      params.put_bool("OnroadCycleRequested", True)
    else:
      params.put_bool("ChestnutActive", model is not None)

  small_model = ModelState(cam_w=cam_w, cam_h=cam_h, chestnut=False)
  if model is None:
    model = small_model
  if JETLINK:
    # JetLink owns the big model only when no chestnut is fitted (prepare() above)
    model = jetlink_adapter.attach(model, small_model, cam_w, cam_h)
  params.put_bool("ChestnutLoading", False)
  cloudlog.warning(f"models loaded in {time.monotonic() - st:.1f}s, modeld starting")

  config_realtime_process(7, 54)

  # messaging
  pub_socks = ["modelV2", "drivingModelData", "cameraOdometry", "modelDataV2SP"] + (["chestnutGpuState"] if CHESTNUT else [])
  pm = PubMaster(pub_socks)
  # Subscribe for the fallback as well, even when the primary does not use road context.
  needs_context = any('speed_limit' in m.numpy_inputs for m in (model, small_model))
  speed_limit_input = SpeedLimitInput(1)
  sm = SubMaster(["deviceState", "carState", "narrowRoadCameraState", "extrinsicsCalibration", "driverMonitoringState",
                  "carControl", "controlsState", "lateralDelay"] + (["longitudinalPlanSP", "radarTracks"] if needs_context else []))

  publish_state = PublishState()
  chestnut_state = ChestnutGpuState(pm, model.chestnut) if CHESTNUT else None

  # setup filter to track dropped frames
  frame_dropped_filter = FirstOrderFilter(0., 10., 1. / model.constants.MODEL_FREQ)
  frame_id = 0
  last_vipc_frame_id = 0
  run_count = 0

  model_transform_main = np.zeros((3, 3), dtype=np.float32)
  model_transform_extra = np.zeros((3, 3), dtype=np.float32)
  model_transform_light = np.zeros((3, 3), dtype=np.float32)
  live_calib_seen = False
  buf_main, buf_extra = None, None
  meta_main = FrameMeta()
  meta_extra = FrameMeta()
  camera_offset_helper = CameraOffsetHelper()
  camera_offset_helper.load_offset(params)

  if demo:
    CP = get_demo_car_params()
  else:
    CP = messaging.log_from_bytes(params.get("CarParams", block=True), car.CarParams)
  cloudlog.info("modeld got CarParams: %s", CP.brand)
  from openpilot.nrdr.features.lateral.controller_selection import firmware_controller_profile_for_model
  from openpilot.nrdr.features.lateral.yaw_control_timing import prediction_delay_schedule
  firmware_profile = firmware_controller_profile_for_model(params, CP)
  delay_schedule = prediction_delay_schedule(firmware_profile)
  lookahead = LiveAngleLookahead(params, CP)
  # Opt-in, and never with the PTM torque controllers: their request path is calibrated as shipped.
  speed_bound = LateralSpeedBound() if speed_bound_enabled and firmware_profile is None else None
  model.lat_delay = get_lat_delay(params, model.lat_delay, CP.steerActuatorDelay, delay_schedule=delay_schedule)

  # TODO Move smooth seconds to action function
  long_delay = CP.longitudinalActuatorDelay + model.LONG_SMOOTH_SECONDS
  prev_action = log.ModelDataV2.Action()

  DH = DesireHelper()
  # A joined Jetlink model proxies the active engine, which may not have local queues.
  local_models = (model, small_model) if CHESTNUT and model is not small_model else (small_model,)
  desire_frames = [q.shape[0] for m in local_models for name, q in m.adapter.input_queues.items() if 'desire' in name and q.shape[0] > 2]
  if desire_frames:
    DH.turn_repulse = min(desire_frames) - 2
  meta_constants = load_meta_constants()
  RELC = RoadEdgeLaneChangeController()
  blendful = Blendful()
  turn_clear_pending = False

  while True:
    # Keep receiving frames until we are at least 1 frame ahead of previous extra frame
    while meta_main.timestamp_sof < meta_extra.timestamp_sof + 25000000:
      buf_main = vipc_client_main.recv()
      meta_main = FrameMeta(vipc_client_main)
      if buf_main is None:
        break

    if buf_main is None:
      cloudlog.debug("vipc_client_main no frame")
      continue

    if use_extra_client:
      # Keep receiving extra frames until frame id matches main camera
      while True:
        buf_extra = vipc_client_extra.recv()
        meta_extra = FrameMeta(vipc_client_extra)
        if buf_extra is None or meta_main.timestamp_sof < meta_extra.timestamp_sof + 25000000:
          break

      if buf_extra is None:
        cloudlog.debug("vipc_client_extra no frame")
        continue

      if abs(meta_main.timestamp_sof - meta_extra.timestamp_sof) > 10000000:
        cloudlog.error(f"frames out of sync! main: {meta_main.frame_id} ({meta_main.timestamp_sof / 1e9:.5f}),\
                       extra: {meta_extra.frame_id} ({meta_extra.timestamp_sof / 1e9:.5f})")

    else:
      # Use single camera
      buf_extra = buf_main
      meta_extra = meta_main

    sm.update(0)
    desire = DH.desire
    is_rhd = sm["driverMonitoringState"].isRHD
    frame_id = sm["narrowRoadCameraState"].frameId
    v_ego = max(sm["carState"].vEgo, 0.)
    if delay_schedule is not None or sm.updated["lateralDelay"]:
      model.lat_delay = get_lat_delay(params, sm["lateralDelay"].lateralDelay, CP.steerActuatorDelay,
                                     delay_schedule=delay_schedule, v_ego=v_ego)
    if sm.frame % 60 == 0:
      model.PLANPLUS_CONTROL = params.get("PlanplusControl", return_default=True)
      camera_offset_helper.load_offset(params)
    # Lane-guidance mode is live and safety-critical. Read it every model frame
    # so selecting Model Only takes effect on the next output, not seconds later.
    lane_guidance_mode = lane_guidance_mode_from_params(params)
    lat_delay = model.lat_delay + (PTM_LAT_SMOOTH_SECONDS if firmware_profile is not None else model.LAT_SMOOTH_SECONDS)
    if sm.updated["extrinsicsCalibration"] and sm.seen['narrowRoadCameraState'] and sm.seen['deviceState']:
      device_from_calib_euler = np.array(sm["extrinsicsCalibration"].rpyCalib, dtype=np.float32)
      dc = DEVICE_CAMERAS[(str(sm['deviceState'].deviceType), str(sm['narrowRoadCameraState'].sensor))]
      main_intrinsics = dc.wide_road.intrinsics if main_wide_camera else dc.narrow_road.intrinsics
      model_transform_main = get_warp_matrix(device_from_calib_euler, main_intrinsics, False).astype(np.float32)
      model_transform_extra = get_warp_matrix(device_from_calib_euler, dc.wide_road.intrinsics, True).astype(np.float32)
      model_transform_main, model_transform_extra = camera_offset_helper.update(model_transform_main, model_transform_extra, sm, main_wide_camera)
      model_transform_light = get_light_warp_matrix(device_from_calib_euler, main_intrinsics)
      live_calib_seen = True

    traffic_convention = np.zeros(2)
    traffic_convention[int(is_rhd)] = 1

    vec_desire = np.zeros(model.constants.DESIRE_LEN, dtype=np.float32)
    if desire >= 0 and desire < model.constants.DESIRE_LEN:
      vec_desire[desire] = 1

    # tracked dropped frames
    vipc_dropped_frames = max(0, meta_main.frame_id - last_vipc_frame_id - 1)
    frames_dropped = frame_dropped_filter.update(min(vipc_dropped_frames, 10))
    if run_count < 10: # let frame drops warm up
      frame_dropped_filter.x = 0.
      frames_dropped = 0.
    run_count = run_count + 1

    frame_drop_ratio = frames_dropped / (1 + frames_dropped)

    bufs = {name: buf_extra if 'big' in name else buf_main for name in model.vision_input_names}
    transforms = {name: model_transform_extra if 'big' in name else model_transform_main for name in model.vision_input_names}
    transforms['light'] = model_transform_light

    frame_delay = DT_MDL # compensate for time passed since the frame was captured: current_time - timestamp_eof is 50ms on average
    action_delay = DT_MDL / 2 # middle of the interval between model output (current state) and next frame (expected state)
    lat_delay, lat_action_t = lookahead.times(isinstance(model, ModelState) and model.timed_action_head, sm.frame,
                                              lat_delay, frame_delay, action_delay)
    long_action_t = long_delay + frame_delay + action_delay

    inputs:dict[str, np.ndarray] = {
      model.desire_key: vec_desire,
      'traffic_convention': traffic_convention,
    }

    if 'lateral_control_params' in model.numpy_inputs:
      inputs['lateral_control_params'] = np.array([v_ego, lat_delay], dtype=np.float32)

    # numpy_inputs is the small bundle's, whichever model drives; JetLink's large model always has an
    # action_t input and may take over on any frame, so with the link joined it is supplied regardless
    small_action_t = 'action_t' in model.numpy_inputs
    if small_action_t or JETLINK:
      inputs['action_t'] = action_time_input(lat_action_t, long_action_t, cap_action_t)
    if 'fidx' in model.numpy_inputs:
      inputs['fidx'] = fidx_seconds

    if 'speed_limit' in model.numpy_inputs:
      if speed_limit_input.width != model.numpy_inputs['speed_limit'].size:
        speed_limit_input = SpeedLimitInput(model.numpy_inputs['speed_limit'].size)
      inputs['speed_limit'] = speed_limit_input.update(sm).reshape(model.numpy_inputs['speed_limit'].shape)

    model.frame_drop_ratio = frame_drop_ratio
    mt1 = time.perf_counter()
    try:
      send_chestnut = (chestnut_state is not None and
                       run_count % round(model.constants.MODEL_FREQ / SERVICE_LIST['chestnutGpuState'].frequency) == 0)
      model_output = model.run(bufs, transforms, inputs, chestnut_state.send if send_chestnut else None)
    except Exception:
      if not CHESTNUT or not model.chestnut:
        raise
      cloudlog.exception("big model failed, fall back to small")
      params.put_bool("ChestnutActive", False)
      small_model.lat_delay = model.lat_delay
      model = small_model
      local_models = (model,)
      long_delay = CP.longitudinalActuatorDelay + model.LONG_SMOOTH_SECONDS
      if chestnut_state is not None:
        chestnut_state.big = False
      run_count = 0
      model_output = None
    if jetlink_adapter.handed_over(model):
      run_count, frame_drop_ratio = 0, 0.
    mt2 = time.perf_counter()
    model_execution_time = mt2 - mt1

    if model_output is not None:
      modelv2_send = messaging.new_message('modelV2')
      drivingdata_send = messaging.new_message('drivingModelData')
      posenet_send = messaging.new_message('cameraOdometry')
      mdv2sp_send = messaging.new_message('modelDataV2SP')

      if not sm['carControl'].latActive:
        prev_action.desiredCurvature = sm['controlsState'].curvature
      blendful_active = desire == log.Desire.none and not DH.lane_turn_held and DH.lane_change_state == log.LaneChangeState.off
      lateral_speed = None
      if (speed_bound is not None and getattr(model, 'action_curvature_speed', None) is None and
          'plan' in model_output and sm.all_checks(['carState', 'carControl'])):
        lateral_speed = speed_bound.update(
          v_ego, sm["carState"].aEgo, plan_speed(model.constants.T_IDXS, model_output['plan'][0][:, Plan.VELOCITY][:, 0]),
          2.5 if 'action' in model_output else 1.0, not sm['carControl'].longActive)
      # For an action head, decode and report the horizon it actually received.
      # Plan-only models retain the original actuator/processing horizon.
      if cap_action_t and 'action' in model_output and (small_action_t or (JETLINK and model.chestnut)):
        lat_action_t = min(lat_action_t, 0.4)
      action = model.get_action_from_model(
        model_output, prev_action, lat_action_t, long_action_t, v_ego,
        partial(blendful.update, model_output, v_ego, blendful_active,
                enabled=lane_guidance_mode == LaneGuidanceMode.BLENDFUL),
        ptm_controller=firmware_profile is not None,
        lateral_speed=lateral_speed,
      )
      prev_action = action
      fill_model_msg(drivingdata_send, modelv2_send, model_output, action,
                     publish_state, meta_main.frame_id, meta_extra.frame_id, frame_id,
                     frame_drop_ratio, meta_main.timestamp_eof, model_execution_time, live_calib_seen, meta_constants)
      modelv2_send.modelV2.big = model.chestnut
      set_lateral_action_timing(modelv2_send, mdv2sp_send, lat_action_t,
                                lateral_source=lateral_source(model_output, jetlink_adapter.model_mlsim(model)), delay_input=delay_input(model.numpy_inputs))
      modelv2_send.modelV2.action.laneGuidanceMode = int(lane_guidance_mode)
      drivingdata_send.drivingModelData.action = modelv2_send.modelV2.action

      desire_state = modelv2_send.modelV2.meta.desireState
      l_lane_change_prob = desire_state[log.Desire.laneChangeLeft]
      r_lane_change_prob = desire_state[log.Desire.laneChangeRight]
      lane_change_prob = l_lane_change_prob + r_lane_change_prob
      left_edge, right_edge = RELC.update_and_fill(modelv2_send.modelV2, mdv2sp_send.modelDataV2SP, v_ego)
      turn_active = DH.turn_frames > 0
      # Follow the running engine (including fallback), not the saved picker selection.
      DH.lane_turn_controller.single_pulse = getattr(model, 'single_turn_pulse', False)
      DH.update(sm['carState'], sm['carControl'].latActive, lane_change_prob, left_edge, right_edge)
      # a re-pulse sent late in a turn outlives it and reads as another turn coming: drop it once the model has finished the turn
      turn_clear_pending = (turn_clear_pending or turn_active) and DH.turn_frames == 0
      if turn_clear_pending and desire_state[log.Desire.turnLeft] + desire_state[log.Desire.turnRight] < 0.1:
        turn_clear_pending = False
        for turn_model in local_models:
          turn_model.clear_turn_desire()
      modelv2_send.modelV2.meta.laneChangeState = DH.lane_change_state
      modelv2_send.modelV2.meta.laneChangeDirection = DH.lane_change_direction
      mdv2sp_send.valid = modelv2_send.valid
      mdv2sp_send.modelDataV2SP.laneTurnDirection = DH.lane_turn_direction
      mdv2sp_send.modelDataV2SP.blendfulCurvature = blendful.curvature
      mdv2sp_send.modelDataV2SP.blendfulTrust = float(blendful.trust)
      mdv2sp_send.modelDataV2SP.modelCurvature = float(blendful.model_curvature)
      mdv2sp_send.modelDataV2SP.blendfulGoingAround = bool(blendful.going_around)
      mdv2sp_send.modelDataV2SP.blendfulLeftProb = blendful.l_prob
      mdv2sp_send.modelDataV2SP.blendfulRightProb = blendful.r_prob
      mdv2sp_send.modelDataV2SP.blendfulLaneWidth = float(blendful.lane_width.x)
      mdv2sp_send.modelDataV2SP.laneGuidanceMode = int(lane_guidance_mode)
      drivingdata_send.drivingModelData.meta.laneChangeState = DH.lane_change_state
      drivingdata_send.drivingModelData.meta.laneChangeDirection = DH.lane_change_direction

      fill_pose_msg(posenet_send, model_output, meta_main.frame_id, vipc_dropped_frames, meta_main.timestamp_eof, live_calib_seen)
      pm.send('modelV2', modelv2_send)
      pm.send('modelDataV2SP', mdv2sp_send)
      pm.send('drivingModelData', drivingdata_send)
      pm.send('cameraOdometry', posenet_send)
    last_vipc_frame_id = meta_main.frame_id

if __name__ == "__main__":
  try:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--demo', action='store_true', help='A boolean for demo mode.')
    args = parser.parse_args()
    main(demo=args.demo)
  except KeyboardInterrupt:
    cloudlog.warning(f"child {PROCESS_NAME} got SIGINT")
  except Exception:
    cloudlog.exception("modeld exception")
    raise
