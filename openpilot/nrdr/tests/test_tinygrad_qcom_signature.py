"""The QCOM texture-signature regression from nrdr/tinygrad 87846ccb3b on the current loader."""
from tinygrad import dtypes
from tinygrad.renderer import TinyELF
from tinygrad.runtime.support.hcq2 import make_program

from openpilot.sunnypilot.modeld_v2.helpers import _program_uop


def test_same_binary_keeps_distinct_image_signatures_and_program_slots():
  def program(dtype, width):
    call = {"name": "same_binary", "target": {"device": "QCOM"}, "globals": [0], "outs": [], "ins": [0],
            "global_size": [1, 1, 1], "local_size": [1, 1, 1],
            "signature": [["image", 0, dtype, [512 // (width * 4), width, 4]]]}
    return _program_uop(call, b"identical kernel")

  programs = [program("dtypes.half", 16), program("dtypes.float", 16), program("dtypes.half", 32)]
  assert [TinyELF.from_program(p).signature[0][2:] for p in programs] == [
    (dtypes.half, (8, 16, 4)), (dtypes.float, (8, 16, 4)), (dtypes.half, (4, 32, 4))]
  assert len({make_program(p, 16, "QCOM").arg.slot for p in programs}) == 3
