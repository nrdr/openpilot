"""Exercise the actual frame-input builders without running a GPU or a vehicle."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from openpilot.nrdr.features.model_inputs import LiveAngleLookahead, action_time_input, manual_angle_lookahead


ROOT = Path(__file__).resolve().parents[2]
KEY = "NrdrClarityAngleLookaheadMs"


class Params(dict):
  def get(self, key, *, return_default=False):
    return super().get(key)

  def get_bool(self, key):
    return bool(self.get(key))


@pytest.mark.parametrize("ms", [0, None, -5, 1, 7, True, 405, 5, 225, 400])
@pytest.mark.parametrize(("brand", "fingerprint"), [("honda", "HONDA_CIVIC"), ("honda", "HONDA_CLARITY"), ("tesla", "TESLA_MODEL_3")])
def test_selected_horizon_only_for_manual_angle_control(ms, brand, fingerprint):
  params = Params({KEY: ms, "LagdToggle": False})
  cp = NS(brand=brand, carFingerprint=fingerprint, steerControlType="angle")
  assert manual_angle_lookahead(params, cp) == (ms / 1000 if ms in (5, 225, 400) else None)
  params["LagdToggle"] = True
  assert manual_angle_lookahead(params, cp) is None
  params["LagdToggle"] = False
  for other in (None, NS(), NS(steerControlType="torque"), NS(steerControlType="curvature")):
    assert manual_angle_lookahead(params, other) is None


@pytest.mark.parametrize("relative", ["selfdrive/modeld/modeld.py", "sunnypilot/modeld_v2/modeld.py"])
@pytest.mark.parametrize("cap", [False, True])
def test_runner_inputs_across_model_changes(relative, cap):
  frame_inputs = _frame_inputs(relative)

  class LocalModel(NS):
    pass

  params = Params()
  ctx = dict(np=np, DT_MDL=.05, ModelState=LocalModel, sm=NS(frame=0), action_time_input=action_time_input,
             cap_action_t=cap, JETLINK=False, v_ego=10., vec_desire=np.zeros(8), traffic_convention=np.zeros(2))
  # Startup inputs for normal/manual timing and for both fallback runners.
  for ms, cls, timed, expected in [(0, LocalModel, True, .225), (5, LocalModel, True, .005), (400, LocalModel, True, .4),
                                    (5, LocalModel, False, .225), (5, NS, True, .225)]:
    model_inputs = {"action_t": None, "lateral_control_params": None}
    model = cls(timed_action_head=timed, numpy_inputs=model_inputs, npy=model_inputs, desire_key="desire")
    params[KEY] = ms
    ctx.update(model=model, lookahead=LiveAngleLookahead(params, NS(steerControlType="angle")), lat_delay=.15, long_delay=.5)
    exec(frame_inputs, ctx)
    assert ctx["lat_action_t"] == pytest.approx(expected)
    assert ctx["inputs"]["action_t"] == pytest.approx([expected, .4 if cap else .575])
    if "lateral_control_params" in ctx["inputs"]:
      assert ctx["inputs"]["lateral_control_params"] == pytest.approx([10., .15 if expected == .225 else expected])


@pytest.mark.parametrize("relative", ["selfdrive/modeld/modeld.py", "sunnypilot/modeld_v2/modeld.py"])
def test_steering_active_live_edits_and_return_to_previous_timing(relative):
  params = Params({KEY: 0})
  model_inputs = {"action_t": None, "lateral_control_params": None}
  model = NS(timed_action_head=True, numpy_inputs=model_inputs, npy=model_inputs, desire_key="desire")
  ctx = dict(np=np, DT_MDL=.05, ModelState=type(model), action_time_input=action_time_input, model=model,
             sm=NS(frame=0), lookahead=LiveAngleLookahead(params, NS(steerControlType="angle")), cap_action_t=False,
             JETLINK=False, v_ego=18., vec_desire=np.zeros(8), traffic_convention=np.zeros(2))
  program = _frame_inputs(relative)

  def frame(n):
    ctx.update(sm=NS(frame=n), lat_delay=.15, long_delay=.5)
    exec(program, ctx)
    assert ctx["inputs"]["action_t"][1] == pytest.approx(.575)
    return ctx["lat_action_t"]

  assert frame(0) == pytest.approx(.225)
  params[KEY] = 400
  assert frame(1) == pytest.approx(.225)
  assert frame(4) == pytest.approx(.230)
  for i in range(5, 42):
    assert frame(i) == pytest.approx(min(.4, .225 + .005 * (i - 3)))
  params[KEY] = 5
  assert frame(44) == pytest.approx(.395)
  # Reversing course and resetting to normal also step, not jump.
  params[KEY] = 400
  assert frame(48) == pytest.approx(.400)
  params[KEY] = 0
  for i in range(52, 110):
    assert frame(i) == pytest.approx(max(.225, .4 - .005 * (i - 51)))
  if "lateral_control_params" in ctx["inputs"]:
    assert ctx["inputs"]["lateral_control_params"] == pytest.approx([18., .15])


def test_return_timing_to_live_learning_and_exclude_untimed_runner():
  params = Params({KEY: 400})
  timing = LiveAngleLookahead(params, NS(steerControlType="angle"))
  assert timing.times(True, 0, .2, .05, .025) == (.4, .4)
  params["LagdToggle"] = True
  assert timing.times(True, 4, .2, .05, .025) == pytest.approx((.395, .395))
  assert timing.times(False, 5, .2, .05, .025) == pytest.approx((.2, .275))
  assert timing.times(True, 6, .3, .05, .025) == pytest.approx((.3, .375))
  # Normal timing varies freely when there is no user edit in progress.
  assert timing.times(True, 7, .1, .05, .025) == pytest.approx((.1, .175))


def _frame_inputs(relative="sunnypilot/modeld_v2/modeld.py"):
  path = ROOT / relative
  main = next(n for n in ast.parse(path.read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef) and n.name == "main")
  loop, = [n for n in main.body if isinstance(n, ast.While) and any(
    isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "frame_delay" for s in n.body)]
  start = next(i for i, n in enumerate(loop.body) if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "frame_delay")
  end = next(i for i, n in enumerate(loop.body[start:], start) if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "model.frame_drop_ratio")
  return compile(ast.Module(loop.body[start:end], type_ignores=[]), str(path), "exec")


@pytest.mark.parametrize("jetlink", [False, True])
@pytest.mark.parametrize("small_has_action_t", [False, True])
def test_jetlink_large_model_always_gets_action_t(jetlink, small_has_action_t):
  """JetLink's large model has an action_t input however the small bundle (e.g. Pop Model v2) is built."""
  class LocalModel(NS):
    pass

  small_inputs = {"desire": None, **({"action_t": None} if small_has_action_t else {})}
  model = LocalModel(timed_action_head=False, numpy_inputs=small_inputs, npy=small_inputs, desire_key="desire")
  ctx = dict(np=np, DT_MDL=.05, ModelState=LocalModel, sm=NS(frame=0), action_time_input=action_time_input,
             cap_action_t=False, JETLINK=jetlink, v_ego=10., vec_desire=np.zeros(8), traffic_convention=np.zeros(2),
             model=model, lookahead=LiveAngleLookahead(Params({KEY: 5}), NS(steerControlType="angle")), lat_delay=.15, long_delay=.5)
  exec(_frame_inputs(), ctx)
  assert ("action_t" in ctx["inputs"]) == (jetlink or small_has_action_t)
  if jetlink or small_has_action_t:
    assert ctx["inputs"]["action_t"] == pytest.approx([ctx["lat_action_t"], .575])
