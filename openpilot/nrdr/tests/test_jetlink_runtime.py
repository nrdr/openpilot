"""Jetlink's stock warp and small-model hand-back, without a GPU or a live link."""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest
from tinygrad import Device, Tensor

from jetlink.onnx_meta import _parse_tinygrad
from jetlink.openpilot import warp
from jetlink.openpilot.stock import Stock
from jetlink.openpilot.testing import FakeTensor, fake_tinygrad
from openpilot.nrdr.features.services import ModelAdmissionError


def test_jetlink_onnx_declarations_do_not_decode_weights():
  def field(number, payload):
    # Length-delimited protobuf fields in this fixture all fit in one byte.
    return bytes([number * 8 + 2, len(payload)]) + payload

  def value(name):
    dims = field(1, bytes([8, 4]))  # a single dimension of size four
    tensor = bytes([8, 1]) + field(2, dims)  # float32
    return field(1, name) + field(2, field(1, tensor))

  graph = field(5, b"not a TensorProto") + field(11, value(b"input")) + field(12, value(b"output"))
  entry = field(1, b"model_checkpoint") + field(2, b"sample")
  data = bytearray(field(7, graph) + field(14, entry))
  meta = _parse_tinygrad(Tensor(np.frombuffer(data, np.uint8), device="NPY"))
  assert meta.inputs == {"input": (4,)}
  assert meta.outputs == {"output": (4,)}
  assert meta.model_checkpoint == "sample"


def _warp():
  jit = Mock()
  jit.captured.expected_names = ["M_inv", "input_frame"]
  jit.captured.ret = Tensor(np.zeros((2, 6, 1, 1), dtype=np.uint8), device="NPY").realize()
  return {"run": jit, "input_specs": {"input_frame": ((2, 12), "|u1", "NPY"), "M_inv": ((2, 3, 3), "<f4", "NPY")}}


def test_warp_admission_precedes_pickle_and_retargeting():
  path = Path(__file__)
  warps = warp.Warps(SimpleNamespace(warp_path=lambda *_: path))
  artifact = _warp()
  captured = artifact["run"].captured
  with patch("openpilot.nrdr.features.services.admit_default_artifact", return_value=path) as admit, \
       patch("tinygrad_repo.examples.openpilot.helpers.load_pickle", return_value=artifact) as load, \
       patch("tinygrad.codegen.compile.lower_and_compile") as lower:
    admit.side_effect = ModelAdmissionError("bad digest")
    with pytest.raises(ModelAdmissionError):
      warps.load(1344, 760, 2, 2)
    load.assert_not_called()
    admit.assert_called_once_with(path, device=Device.DEFAULT)
    admit.side_effect = None
    with pytest.raises(RuntimeError, match="does not produce"):
      warps.load(1344, 760, 4, 2)
    lower.assert_not_called()
    original = captured._linear
    assert warps.load(1344, 760, 2, 2) is artifact
    load.assert_called_with(path)
    lower.assert_called_once_with(original)
    assert captured._linear is lower.return_value


def test_frame_loop_replays_the_live_mappings_in_capture_order():
  artifact = _warp()
  with pytest.raises(RuntimeError, match="past"):
    warp.Warp(artifact, 11)
  w = warp.Warp(artifact, 12)
  frame, wide = np.full(12, 61, np.uint8), np.full(12, 142, np.uint8)
  narrow_tfm, wide_tfm = np.eye(3, dtype=np.float32), np.eye(3, dtype=np.float32) * 2
  w.start(frame.ctypes.data, wide.ctypes.data, narrow_tfm, wide_tfm)
  w.wait()
  replay = artifact["run"].captured
  replay.assert_called_once()
  (tfm, frames), variables = replay.call_args.args
  assert variables == {}
  np.testing.assert_array_equal(np.frombuffer(frames.buffer.as_memoryview(), np.uint8), np.concatenate([frame, wide]))
  np.testing.assert_array_equal(np.frombuffer(tfm.buffer.as_memoryview(), np.float32).reshape(2, 3, 3), [narrow_tfm, wide_tfm])
  # Tensor.numpy() is a snapshot. Write the backing storage as the GPU would.
  replay.ret.uop.base.buffer.as_memoryview(allow_zero_copy=True)[:] = bytes([17]) * 12
  assert bytes(w.output) == bytes([17]) * 12
  with pytest.raises(RuntimeError, match="host-mapped"):
    warp.Warp._view(SimpleNamespace(_host_mv=lambda: None))


@pytest.mark.parametrize("flags", [0, 1 << 31, 3 << 26, warp.COHERENT_WRITEBACK])
def test_qcom_keeps_old_storage_unless_both_flags_are_granted(flags):
  out = Mock(device="QCOM", nbytes=393216)
  out.base = out
  out.is_allocated.return_value = True
  iface = Mock()
  mem = iface.alloc.return_value = SimpleNamespace(meta=(SimpleNamespace(flags=flags), True))
  with patch("tinygrad.device.Device", {"QCOM": SimpleNamespace(iface=iface)}):
    if flags != warp.COHERENT_WRITEBACK:
      with pytest.raises(RuntimeError, match="IO-coherent"):
        warp.make_coherent(out)
      iface.free.assert_called_once_with(mem)
      out.deallocate.assert_not_called()
      out.allocate.assert_not_called()
    else:
      warp.make_coherent(out)
      iface.free.assert_not_called()
      out.deallocate.assert_called_once_with()
      out.allocate.assert_called_once_with(opaque=mem)
    iface.alloc.assert_called_once_with(out.nbytes, flags=warp.COHERENT_WRITEBACK)


@pytest.mark.parametrize("native_v2", [True, False])
@pytest.mark.parametrize("swapped", [True, False])
def test_native_handback_resets_both_recurrent_banks_in_place(native_v2, swapped):
  first, second, prediction = [FakeTensor(np.ones(4), "QCOM") for _ in range(3)]
  state = SimpleNamespace(is_native=True, state_pairs={"q": "next_q"}, input_queues={"q": first},
                          outputs={"next_q": second, "outputs": prediction}, packed_input=np.ones(4))
  small = SimpleNamespace(adapter=state) if native_v2 else state
  small.prev_desire = np.ones(8)
  with patch.dict(sys.modules, fake_tinygrad()):
    reset = Stock().small_reset(small) or warp.prepare_reset(small)
    if swapped:
      state.input_queues["q"], state.outputs["next_q"] = second, first
    for value in (first.array, second.array, state.packed_input, small.prev_desire):
      value.fill(1)
    reset()
  assert state.input_queues["q"] is (second if swapped else first)
  assert state.outputs["next_q"] is (first if swapped else second)
  for value in (first.array, second.array, state.packed_input, small.prev_desire):
    assert not value.any()
  assert prediction.array.all()
