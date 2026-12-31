"""Exercise the custom model's output decoder without starting the model daemon."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from openpilot.common.constants import CV
from openpilot.nrdr.features.lateral.turn_desire_refresh import SINGLE_PULSE_MODELS
from openpilot.nrdr.features.services.model_artifacts import qcom_experiments
from openpilot.sunnypilot.modeld_v2.constants import ModelConstants, Plan


@pytest.fixture
def decoder():
  path = Path(__file__).resolve().parents[2] / 'sunnypilot/modeld_v2/modeld.py'
  tree = ast.parse(path.read_text(encoding='utf-8'))
  cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ModelState')
  cutoff = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'ARAGONOS_V2_CUTOFF')
  helpers = path.parents[2] / 'selfdrive/controls/lib/drive_helpers.py'
  smooth = next(n for n in ast.parse(helpers.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == 'smooth_value')
  methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ('__init__', 'get_action_from_model')]
  plan_curvature = Mock(return_value=-0.03125)
  bundle = Mock()
  namespace = {'Plan': Plan, 'CV': CV, 'np': np, 'DT_MDL': .05, 'PTM_LAT_SMOOTH_SECONDS': .1, 'log': NS(ModelDataV2=NS(Action=NS)),
               'os': NS(environ={}), 'ModelStateBase': object, 'get_active_bundle': bundle, '_find_driving_pkl': lambda _: 'test.pkl',
               'SINGLE_PULSE_MODELS': SINGLE_PULSE_MODELS,
               'get_accel_from_plan': Mock(return_value=0.25), 'get_curvature_from_output': plan_curvature}
  exec(compile(ast.Module(body=[cutoff, smooth, *methods], type_ignores=[]), str(path), 'exec'), namespace)
  preset = next(b for b in qcom_experiments((1344, 760)) if b['ref'] == 'nrdr-aragonos-v2')
  state = NS(constants=ModelConstants, mlsim=False, _init_combined=Mock())

  def decode(output, speed, scale=None, bound=None, *, v2=None, previous=0., guidance=None, ptm=False):
    bundle.return_value = None
    if v2 is not None:
      bundle.return_value = NS(ref=preset['ref' if v2 else 'base_ref'], internalName=preset['short_name' if v2 else 'base_short_name'],
                               generation=int(preset['generation']), overrides=[NS(key=k, value=v) for k, v in preset['overrides'].items()])
    namespace['__init__'](state, 1344, 760)
    assert not state.single_turn_pulse
    state.action_curvature_speed = scale
    prev = NS(desiredAcceleration=0, desiredCurvature=previous)
    return namespace['get_action_from_model'](state, output, prev, .3, .4, speed, blendful=guidance, lateral_speed=bound, ptm_controller=ptm)

  return decode, plan_curvature


@pytest.mark.parametrize('speed,lateral,expected', [
  (0.0, 0.5, 0.08), (1.0, -0.5, -0.08), (2.49, 0.5, 0.08), (2.5, 0.5, 0.08), (5.0, 0.5, 0.02),
])
def test_action_curvature(decoder, speed, lateral, expected):
  decode, plan_curvature = decoder
  action = decode({'action': np.array([[lateral, -0.25]])}, speed)
  assert action.desiredCurvature == pytest.approx(expected)
  assert action.desiredAcceleration == -0.25
  plan_curvature.assert_not_called()


@pytest.mark.parametrize('speed', [0., 1., 5., 27., 45.])
@pytest.mark.parametrize('scale', [20, 40])
def test_declared_action_scale_is_independent_of_speed_and_bound(decoder, speed, scale):
  decode, _ = decoder
  output = {'action': np.array([[-24., .25]])}
  action = decode(output, speed, scale=scale, bound=12.)
  assert action.desiredCurvature == pytest.approx(-24 / scale**2)
  assert action.desiredAcceleration == .25
  assert decode(output, speed, bound=12.).desiredCurvature == pytest.approx(-24 / 12**2)


def test_plan_decoder_still_uses_actual_speed(decoder):
  decode, plan_curvature = decoder
  plan = np.zeros((ModelConstants.IDX_N, ModelConstants.PLAN_WIDTH))
  output = {'plan': [plan]}
  action = decode(output, 1.0)
  plan_curvature.assert_called_once_with(output, plan, 1.0, 0.3, False, ptm_controller=False)
  assert action.desiredCurvature == -0.03125
  assert action.desiredAcceleration == 0.25


@pytest.mark.parametrize('mph', [1., 5., 25., 45., 49.99, 50., 50.01, 70.])
@pytest.mark.parametrize('direction', [-1, 1])
def test_aragonos_v2_only_filters_scarab_lateral_output(decoder, mph, direction):
  decode, plan_curvature = decoder
  speed = float(np.float32(mph * CV.MPH_TO_MS))
  output = {'action': np.array([[direction * .6, -.25]]), 'plan': [np.zeros((ModelConstants.IDX_N, ModelConstants.PLAN_WIDTH))]}
  previous = -.002 * direction
  # The optional action speed bound must not change which side of the cutoff we're on.
  bound = 26. if mph < 50 else 12.
  guidance = Mock(return_value=.001)
  baseline = decode(output, speed, bound=bound, v2=False, previous=previous, guidance=guidance)
  guidance.reset_mock()
  candidate = decode(output, speed, bound=bound, v2=True, previous=previous, guidance=guidance)
  guidance.assert_called_once_with(pytest.approx(direction * .6 / bound**2))
  plan_curvature.assert_not_called()
  expected = baseline.desiredCurvature
  if mph < 50:
    expected += (previous - expected) * np.exp(-.05 / .1)
  assert candidate.desiredCurvature == pytest.approx(expected)
  assert candidate.desiredAcceleration == baseline.desiredAcceleration
  assert candidate.shouldStop == baseline.shouldStop


def test_aragonos_v2_crossing_uses_latest_output(decoder):
  decode, _ = decoder
  prev = 0.
  for mph, raw in [(49., .01), (49.9, .01), (50., -.02), (51., -.01), (49.9, .01)]:
    speed = mph * CV.MPH_TO_MS
    output = {'action': np.array([[raw * speed**2, .1]])}
    action = decode(output, speed, v2=True, previous=prev)
    assert action.desiredCurvature == pytest.approx(raw + (prev - raw) * np.exp(-.5) if mph < 50 else raw)
    prev = action.desiredCurvature


@pytest.mark.parametrize('speed,ptm', [(0., False), (.3, False), (10., True), (30., True)])
def test_aragonos_v2_preserves_standstill_and_ptm(decoder, speed, ptm):
  decode, _ = decoder
  output = {'action': np.array([[-.4, -.2]])}
  stock = decode(output, speed, v2=False, previous=.005, ptm=ptm)
  assert decode(output, speed, v2=True, previous=.005, ptm=ptm) == stock
  if speed <= .3:
    assert stock.desiredCurvature == .005
