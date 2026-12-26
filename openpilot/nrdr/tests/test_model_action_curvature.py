"""Exercise the custom model's output decoder without starting the model daemon."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from openpilot.common.constants import CV
from openpilot.sunnypilot.modeld_v2.constants import ModelConstants, Plan


@pytest.fixture
def decoder():
  path = Path(__file__).resolve().parents[2] / 'sunnypilot/modeld_v2/modeld.py'
  cls = next(n for n in ast.parse(path.read_text(encoding='utf-8')).body if isinstance(n, ast.ClassDef) and n.name == 'ModelState')
  method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'get_action_from_model')
  plan_curvature = Mock(return_value=-0.03125)
  namespace = {'Plan': Plan, 'CV': CV, 'log': NS(ModelDataV2=NS(Action=NS)), 'smooth_value': lambda val, prev, tau: val,
               'get_accel_from_plan': Mock(return_value=0.25), 'get_curvature_from_output': plan_curvature}
  exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), namespace)
  state = NS(generation=None, LONG_SMOOTH_SECONDS=0, constants=ModelConstants, mlsim=False)

  def decode(output, speed, scale=None, bound=None, *, aragonos=False, horizon=.3, guidance=None):
    state.action_curvature_speed = scale
    state.aragonos = aragonos
    return namespace['get_action_from_model'](state, output, NS(desiredAcceleration=0), horizon, 0.4, speed,
                                              blendful=guidance, lateral_speed=bound)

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


@pytest.mark.parametrize('mph,weight', [(5, .25), (25, .25), (45, .25), (47.5, .125), (50, 0.), (70, 0.)])
@pytest.mark.parametrize('direction', [-1, 1])
def test_aragonos_blends_curvatures_before_guidance(decoder, mph, weight, direction):
  decode, plan_curvature = decoder
  speed = mph * CV.MPH_TO_MS
  plan = np.zeros((ModelConstants.IDX_N, ModelConstants.PLAN_WIDTH))
  output = {'action': np.array([[direction * .6, -.25]]), 'plan': [plan]}
  baseline = decode(output, speed)
  plan_curvature.assert_not_called()
  guidance = Mock(return_value=.001)
  candidate = decode(output, speed, aragonos=True, horizon=.325, guidance=guidance)
  if weight:
    plan_curvature.assert_called_once_with(output, plan, speed, .325, False, ptm_controller=False)
  else:
    plan_curvature.assert_not_called()
  expected = (1 - weight) * baseline.desiredCurvature + weight * plan_curvature.return_value
  guidance.assert_called_once_with(pytest.approx(expected))
  assert candidate.desiredCurvature == pytest.approx(expected + .001)
  assert candidate.desiredAcceleration == baseline.desiredAcceleration
  assert candidate.shouldStop == baseline.shouldStop


def test_aragonos_without_path_or_horizon_retains_action(decoder):
  decode, plan_curvature = decoder
  output = {'action': np.array([[-.4, .2]])}
  baseline = decode(output, 10.)
  assert decode(output, 10., aragonos=True) == baseline
  output['plan'] = [np.zeros((ModelConstants.IDX_N, ModelConstants.PLAN_WIDTH))]
  assert decode(output, 10., aragonos=True, horizon=0.) == baseline
  plan_curvature.assert_not_called()
