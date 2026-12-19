"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import base64
import io
import os
import numpy as np

from openpilot.sunnypilot.modeld_v2.frame_fusion import host_shapes, pack_layout, SPLIT_FRAMES
from openpilot.sunnypilot.modeld_v2.helpers import _MetadataUnpickler
from openpilot.sunnypilot.modeld_v2.compile_modeld import (POLICY_INPUTS, derive_frame_skip,
                                                           make_split_input_queues, make_supercombo_input_queues)
from openpilot.sunnypilot.modeld_v2.stock_dependencies import make_input_queues as stock_make_input_queues, nv12_copy_size
from openpilot.system.camerad.cameras.nv12_info import get_nv12_info
from tinygrad.tensor import Tensor
from tinygrad.device import Device


class BaseModelAdapter:
  frame_copy_size: int
  numpy_inputs: dict[str, np.ndarray]
  _vision_input_names: list[str]

  def __init__(self, jits, cam_w, cam_h, model_device, queue_device, warp_device, chestnut=False):
    self.jits = jits
    self.DEV = model_device
    self.QUEUE_DEV = queue_device
    self.WARP_DEV = warp_device
    self.chestnut = chestnut
    self.cam_w = cam_w
    self.cam_h = cam_h
    self._combined_model_type = 'supercombo'
    self._policy_slices_list = []
    self._has_on_policy = False
    self.policy_output_slices = {}
    self._policy_keys = []
    self.full_frames = {}
    self._blob_cache = {}
    self.nv12_info = get_nv12_info(cam_w, cam_h)
    self.is_native = False

  def _init_common(self):
    self._desire_key = next((key for key in getattr(self, 'numpy_inputs', {}) if key.startswith('desire')), 'desire')
    self._road_key = next((key for key in getattr(self, '_vision_input_names', []) if 'big' not in key), 'img')
    self._wide_key = next((key for key in getattr(self, '_vision_input_names', []) if 'big' in key), 'big_img')
    self.frame_buf_params = dict.fromkeys(getattr(self, '_vision_input_names', ['img', 'big_img']), self.nv12_info)

  def get_dummy_inputs(self):
    dummy_size = getattr(self, 'warp_frame_size', self.frame_copy_size if self.is_native else self.frame_buf_params[self._road_key][3])
    dummy_frames = {k: np.zeros(dummy_size, dtype=np.uint8) for k in self._vision_input_names}
    transforms = {k: np.eye(3, dtype=np.float32) for k in [self._road_key, self._wide_key] if k}
    if 'light_tfm' in self.numpy_inputs:
      transforms['light'] = np.eye(3, dtype=np.float32)
    dummy_inputs = {k: np.zeros(v.shape, dtype=v.dtype) for k, v in self.numpy_inputs.items() if k not in ['tfm', 'big_tfm', 'light_tfm', 'prev_feat']}
    return dummy_frames, transforms, dummy_inputs

  def _load_warp(self):
    self.warp_frame_size = self.nv12_info[3]
    return self.jits[(self.cam_w, self.cam_h)]

  def run(self):
    outputs = self._run()
    if self.chestnut and self.DEV == 'AMD' and (err := Device[self.DEV].error_state.host.view(fmt='q')[0]):
      raise RuntimeError(f"chestnut failed with {err}")
    return outputs


def _captures_npy_inputs(run, *names: str) -> bool:
  captured = getattr(run, 'captured', None)
  info = getattr(captured, 'expected_input_info', ())
  args = getattr(captured, 'expected_names', ())
  if not info or len(args) != len(info):
    return False
  devices = dict(zip(args, (spec[-1] for spec in info), strict=True))
  return all(devices.get(name) == 'NPY' for name in names)


class LegacyModelAdapter(BaseModelAdapter):
  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)

    metadata = self.jits['metadata']
    # A warp device names where the warp runs, not where its transforms live.
    # Local JITs record those arguments; portable programs use the bundle marker.
    device_inputs = hasattr(self.jits.get('run_policy'), 'input_names')
    if 'input_devices' in self.jits:
      device_inputs = not (_captures_npy_inputs(self.jits.get((self.cam_w, self.cam_h)), 'tfm', 'big_tfm') and
                           _captures_npy_inputs(self.jits.get('run_policy'), 'packed_npy_inputs'))
    # Untagged pre-portable Chestnut captures kept the packed policy inputs
    # on the device but received both camera transforms from NPY.
    host_transforms = 'input_devices' not in self.jits and not device_inputs and bool(os.getenv('CHESTNUT'))
    self.frame_copy_size = nv12_copy_size(*self.nv12_info[:3])
    # Unified artifacts pack raw frames into the policy input. Separate
    # artifacts always run a warp first, including when hosted on Chestnut.
    self.is_unified = 'run_policy' not in self.jits
    if self.is_unified and 'model' not in metadata:
      raise ValueError('Unified legacy artifact is missing model metadata')

    if self.is_unified:
      self.WARP_DEV = self.DEV

    if 'model' in metadata:
      model_metadata = metadata.get('model', metadata)
      self.input_shapes = model_metadata['input_shapes']
      self.vision_output_slices = model_metadata['output_slices']
      self._vision_input_names = [key for key in self.input_shapes if 'img' in key]
      self.frame_skip = derive_frame_skip({}, self.input_shapes)
      if self.is_unified:
        self.input_queues, self.numpy_inputs, self.frame_slots = stock_make_input_queues(
          self.input_shapes, self.frame_skip, device=self.QUEUE_DEV, frame_copy_size=self.frame_copy_size)
        self._vision_input_names = list(self.frame_slots)
      else:
        self.input_queues, self.numpy_inputs = make_supercombo_input_queues(self.input_shapes, self.frame_skip, device=self.QUEUE_DEV,
                                                                          device_inputs=device_inputs or host_transforms)
      self.run_policy = self.jits['run_policy'] if 'run_policy' in self.jits else self.jits[(self.cam_w, self.cam_h)]
    else:
      self.run_policy = self.jits['run_policy']
      vision_metadata = metadata['vision']
      policy_keys = [k for k in metadata if k not in ('vision', 'warp_dev')]
      self._combined_model_type = 'split' if policy_keys == ['policy'] else 'multi_policy'
      self.vision_output_slices = vision_metadata['output_slices']
      self._policy_keys = policy_keys
      self._policy_slices_list = [metadata[k]['output_slices'] for k in policy_keys]
      self.policy_output_slices = self._policy_slices_list[0]
      self._has_on_policy = any('on' in k.lower() for k in policy_keys)
      self._vision_input_names = [key for key in vision_metadata['input_shapes'] if 'img' in key]
      first_policy_meta = metadata[policy_keys[0]]
      self.frame_skip = derive_frame_skip(vision_metadata['input_shapes'], first_policy_meta['input_shapes'])
      self.input_queues, self.numpy_inputs = make_split_input_queues(vision_metadata['input_shapes'], first_policy_meta['input_shapes'],
                                                                     self.frame_skip, device=self.QUEUE_DEV, device_inputs=device_inputs or host_transforms)

    if not self.is_unified and host_transforms:
      for name in ('tfm', 'big_tfm'):
        self.numpy_inputs[name] = np.zeros((3, 3), dtype=np.float32)
        self.input_queues[name] = Tensor(self.numpy_inputs[name], device='NPY').realize()

    if not self.is_unified and (self.cam_w, self.cam_h) not in self.jits:
      # Generic external warps use input_frame/M_inv, not the legacy
      # frame/big_frame call contract. They cannot replace a missing legacy JIT.
      raise ValueError(f'Legacy model lacks an embedded {self.cam_w}x{self.cam_h} camera warp; rebuild it for this camera')
    self.run_warp = None if self.is_unified else self._load_warp()
    self._init_common()
    if not self.is_unified:
      yuv_size = self.frame_buf_params[self._road_key][3]
      frame_tensor = Tensor(np.zeros(yuv_size, dtype=np.uint8), device=self.WARP_DEV).contiguous().realize()
      big_frame_tensor = Tensor(np.zeros(yuv_size, dtype=np.uint8), device=self.WARP_DEV).contiguous().realize()
      self.run_warp(**{k: self.input_queues[k] for k in ('tfm', 'big_tfm')},
                    frame=frame_tensor, big_frame=big_frame_tensor)

  def copy_frames(self, bufs):
    if self.is_unified:
      for key in self._vision_input_names:
        if key in bufs:
          data = bufs[key].data if hasattr(bufs[key], 'data') else bufs[key]
          np.copyto(self.frame_slots[key], np.frombuffer(data, dtype=np.uint8, count=self.frame_copy_size))
    else:
      for key in bufs.keys():
        data = bufs[key].data if hasattr(bufs[key], 'data') else bufs[key]
        ptr = np.frombuffer(data, dtype=np.uint8).ctypes.data
        yuv_size = self.frame_buf_params[key][3]
        cache_key = (key, ptr)
        if cache_key not in self._blob_cache:
          self._blob_cache[cache_key] = Tensor.from_blob(ptr, (yuv_size,), dtype='uint8', device=self.WARP_DEV)
        self.full_frames[key] = self._blob_cache[cache_key]

  def reset_warmup_buffers(self):
    for v in self.numpy_inputs.values():
      v[:] = 0
    if not self.is_unified:
      self.full_frames.clear()
      self._blob_cache.clear()

  def _run(self):
    if self.is_unified:
      return self.run_policy(**{k: self.input_queues[k] for k in POLICY_INPUTS if k in self.input_queues})

    warped = self.run_warp(**{k: self.input_queues[k] for k in ('tfm', 'big_tfm')},
                           frame=self.full_frames[self._road_key], big_frame=self.full_frames[self._wide_key])
    return self.run_policy(**{k: self.input_queues[k] for k in POLICY_INPUTS if k in self.input_queues}, warped=warped)


class NativeTinygradAdapter(BaseModelAdapter):
  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    self.is_native = True
    self.input_specs = self.jits['input_specs']

    self.model_device = self.input_specs['new_img'][2]
    self.input_shapes = {name: (shape, np.dtype(dtype)) for name, (shape, dtype, _) in self.input_specs.items()}
    self.state_pairs = {name: f'next_{name}' for name in self.input_shapes if f'next_{name}' in self.jits['metadata']['output_shapes']}

    stride, y_height, uv_height, _ = get_nv12_info(self.cam_w, self.cam_h)
    self.frame_copy_size = stride * (y_height + uv_height)

    # ONNX inputs also include recurrent state_img_q. Camera identity is a
    # two-slot interface, not a substring search through model state tensors.
    self._vision_input_names = ['img', 'big_img']
    slices = base64.b64decode(self.jits['metadata']['metadata']['output_slices'])
    self.vision_output_slices = _MetadataUnpickler(io.BytesIO(slices)).load()

    self.warp_frame_size = self.frame_copy_size
    self.run_model = self.jits['run']
    # Older local bundles may supply an embedded camera warp. Never invent a
    # different warp for an unfused model or substitute zeros for a light crop.
    self.run_warp = None
    names = getattr(self.run_model, 'input_names', ())
    if 'host' not in names:
      if (self.cam_w, self.cam_h) not in self.jits or 'light_img' in self.input_specs:
        raise ValueError("Native model requires a compatible fused camera warp")
      self.run_warp = self._load_warp()
    self.split = [name for name in SPLIT_FRAMES if name in names]
    self.frame_inputs: dict[str, Tensor] = {}

    self.input_queues = {name: Tensor(np.zeros(shape, dtype=dtype), device=self.model_device).realize()
                         for name, (shape, dtype) in self.input_shapes.items() if name in self.state_pairs}
    shapes = host_shapes({name: shape for name, (shape, _) in self.input_shapes.items()}, self.state_pairs)
    offsets, packed = pack_layout(shapes, 0 if self.split else self.warp_frame_size)
    self.packed_input = np.zeros(packed, dtype=np.uint8)
    self.host = Tensor(self.packed_input, device='NPY')
    self.numpy_inputs = {name: np.ndarray(shape, dtype=np.float32, buffer=self.packed_input, offset=offsets[name])
                         for name, shape in ({'tfm': (2, 3, 3)} | shapes).items()}
    self.frames = self.packed_input[offsets['frames']:].reshape(2, -1)
    self._init_common()

    self.outputs = {name: Tensor(np.zeros(shape, dtype=dtype), device=device).realize() for name, (shape, dtype, device) in self.jits['output_specs'].items()}

  def copy_frames(self, bufs):
    for i, key in enumerate(self._vision_input_names):
      if not self.split:
        data = bufs[key].data if hasattr(bufs[key], 'data') else bufs[key]
        np.copyto(self.frames[i], np.frombuffer(data, dtype=np.uint8, count=self.warp_frame_size))
      elif (name := ('frame', 'big_frame')[i]) in self.split:
        if isinstance(bufs[key], np.ndarray):  # cached memory: the GPU would read stale lines in place
          self.frame_inputs[name] = Tensor(np.ascontiguousarray(bufs[key][:self.warp_frame_size]), device=self.model_device).realize()
          continue
        ptr = np.frombuffer(bufs[key].data, dtype=np.uint8, count=self.warp_frame_size).ctypes.data  # visionipc buffers are coherent
        if (key, ptr) not in self._blob_cache:
          self._blob_cache[(key, ptr)] = Tensor.from_blob(ptr, (self.warp_frame_size,), dtype='uint8', device=self.model_device)
        self.frame_inputs[name] = self._blob_cache[(key, ptr)]

  def reset_warmup_buffers(self) -> None:
    self.packed_input[:] = 0
    self.frame_inputs.clear()
    self._blob_cache.clear()
    for key in self.state_pairs:
      self.input_queues[key].assign(0).realize()

  def _run(self):
    if self.run_warp is None:
      self.run_model(host=self.host, **self.input_queues, **self.frame_inputs, output_buffers=self.outputs)
    else:
      inputs = {key: Tensor(value, device=self.model_device).realize() for key, value in self.numpy_inputs.items()}
      inputs['new_img'] = self.run_warp(input_frame=Tensor(self.frames, device=self.model_device).realize(), M_inv=inputs.pop('tfm'))
      self.run_model(**self.input_queues, **inputs, output_buffers=self.outputs)
    for name, next_name in self.state_pairs.items():
      self.input_queues[name], self.outputs[next_name] = self.outputs[next_name], self.input_queues[name]
    return self.outputs['outputs']


def get_model_adapter(jits, cam_w, cam_h, model_device, queue_device, warp_device, chestnut=False):
  if 'input_specs' in jits:
    return NativeTinygradAdapter(jits, cam_w, cam_h, model_device, queue_device, warp_device, chestnut=chestnut)
  else:
    return LegacyModelAdapter(jits, cam_w, cam_h, model_device, queue_device, warp_device, chestnut=chestnut)
