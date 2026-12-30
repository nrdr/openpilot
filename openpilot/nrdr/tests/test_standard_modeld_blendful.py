"""Blendful in the standard runner, on the output layout Scarab emits, without loading a model."""
import ast
from functools import partial
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.modeld.constants import ModelConstants, Plan
from openpilot.selfdrive.modeld.parse_model_outputs import Parser
from openpilot.sunnypilot.modeld_v2.blendful import Blendful

ROOT = Path(__file__).resolve().parents[2]
X = np.array(ModelConstants.X_IDXS)
BUILD = 0.5  # m/s^3
LINES = (ModelConstants.NUM_LANE_LINES, ModelConstants.IDX_N, ModelConstants.LANE_LINES_WIDTH)


def scarab_outputs(center=0.0, probs=(0.9, 0.9), line_std=0.1, width=3.5):
  """The raw vectors Blendful and the action read, sized as in Scarab's metadata, through the standard parser."""
  lines = np.zeros(LINES)
  for i, off in enumerate((-1.5 * width, -width / 2, width / 2, 1.5 * width)):
    lines[i, :, 0] = center + off
  lane_lines = np.concatenate([lines.ravel(), np.full(lines.size, np.log(line_std))])
  logits = np.full(8, -5.0)
  logits[[3, 5]] = np.log(np.array(probs) / (1 - np.array(probs)))
  plan = np.zeros((ModelConstants.IDX_N, ModelConstants.PLAN_WIDTH))
  plan[:, 0] = X
  raw = {"lane_lines": lane_lines, "lane_lines_prob": logits, "plan": np.concatenate([plan.ravel(), np.zeros(plan.size)])}
  assert {k: v.size for k, v in raw.items()} == {"lane_lines": 528, "lane_lines_prob": 8, "plan": 990}
  outs = {k: v[np.newaxis].astype(np.float32) for k, v in raw.items()}
  parser = Parser()
  parser.parse_mdn("lane_lines", outs, in_N=0, out_N=0, out_shape=LINES)
  parser.parse_binary_crossentropy("lane_lines_prob", outs)
  parser.parse_mdn("plan", outs, in_N=0, out_N=0, out_shape=(ModelConstants.IDX_N, ModelConstants.PLAN_WIDTH))
  outs["action"] = np.zeros((1, 2), dtype=np.float32)
  return outs


@pytest.fixture
def action():
  env = {"np": np, "DT_CTRL": .01, "DT_MDL": DT_MDL, "ModelConstants": ModelConstants, "Plan": Plan,
         "log": NS(ModelDataV2=NS(Action=NS)), "Callable": object, "LAT_SMOOTH_SECONDS": 0., "LONG_SMOOTH_SECONDS": .3,
         "MIN_LAT_CONTROL_SPEED": .3}
  for path, names in (("selfdrive/controls/lib/drive_helpers.py", None), ("selfdrive/modeld/modeld.py", ("get_action_from_model",))):
    nodes = [n for n in ast.parse((ROOT / path).read_text()).body
             if (isinstance(n, ast.FunctionDef) and (names is None or n.name in names)) or (names is None and isinstance(n, ast.Assign))]
    code = "from __future__ import annotations"
    tree = ast.Module(body=ast.parse(code).body + nodes, type_ignores=[])
    exec(compile(tree, path, "exec"), env)
  return env["get_action_from_model"]


def run(action, seconds=5.0, v=20.0, active=True, enabled=True, **road):
  blendful, prev, out = Blendful(), NS(desiredCurvature=0., desiredAcceleration=0.), []
  outputs = scarab_outputs(**road)
  for _ in range(int(seconds / DT_MDL)):
    prev = action(outputs, prev, .3, .3, v, blendful=partial(blendful.update, outputs, v, active, enabled=enabled))
    out.append((blendful.curvature, prev.desiredCurvature))
  return blendful, np.array(out) * v ** 2


def test_off_center_lane_is_nudged_into_the_action_within_the_build_limit(action):
  blendful, push = run(action, center=0.5)
  assert blendful.trust > 0.9
  assert 0.02 < push[-1, 0] < 0.6
  assert np.all(np.diff(push[:, 0]) <= BUILD * DT_MDL + 1e-6)
  np.testing.assert_allclose(push[:, 1], push[:, 0], atol=1e-9)  # the model's own request is zero here


@pytest.mark.parametrize("case", [{"center": 0.0}, {"center": 0.5, "enabled": False}, {"center": 0.5, "line_std": 0.8}])
def test_centered_off_or_unsure_lines_add_nothing(action, case):
  _, push = run(action, **case)
  np.testing.assert_allclose(push, 0., atol=1e-3)


@pytest.mark.parametrize("speed,added", [(0.3, 0.), (0.31, .002), (20., .002)])
def test_correction_is_added_once_and_only_above_the_lateral_minimum_speed(action, speed, added):
  outputs, prev = scarab_outputs(), NS(desiredCurvature=0., desiredAcceleration=0.)
  seen = []
  result = action(outputs, prev, .3, .3, speed, blendful=lambda k: seen.append(k) or .002)
  assert result.desiredCurvature == pytest.approx(added)
  assert seen == [0.]


def test_missing_lane_outputs_fail_closed(action):
  blendful = Blendful()
  outputs = {k: v for k, v in scarab_outputs(center=0.5).items() if not k.startswith("lane_lines")}
  result = action(outputs, NS(desiredCurvature=0., desiredAcceleration=0.), .3, .3, 20.,
                  blendful=partial(blendful.update, outputs, 20., True, enabled=True))
  assert result.desiredCurvature == 0.


def test_standard_runner_wires_and_logs_blendful_like_modeld_v2():
  def parts(path):
    tree = ast.parse((ROOT / path).read_text())
    active, = [ast.unparse(n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "blendful_active"]
    hook, = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n).startswith("partial(blendful.update")]
    logged = {ast.unparse(n.targets[0]): ast.unparse(n.value) for n in ast.walk(tree)
              if isinstance(n, ast.Assign) and "blendful." in ast.unparse(n.value) and "modelDataV2SP" in ast.unparse(n.targets[0])}
    return active, hook, logged
  standard, custom = parts("selfdrive/modeld/modeld.py"), parts("sunnypilot/modeld_v2/modeld.py")
  assert standard == custom
  assert len(standard[2]) == 7
