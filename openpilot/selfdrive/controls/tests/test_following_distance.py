import itertools
import pytest

from openpilot.common.test import OpenpilotTestCase
from openpilot.common.parameterized import parameterized_class

from openpilot.cereal import log

from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import get_jerk_factor, get_safe_obstacle_distance, get_stopped_equivalence_factor, get_T_FOLLOW
from openpilot.selfdrive.test.longitudinal_maneuvers.maneuver import Maneuver


def desired_follow_distance(v_ego, v_lead, t_follow=None):
  if t_follow is None:
    t_follow = get_T_FOLLOW()
  return get_safe_obstacle_distance(v_ego, t_follow) - get_stopped_equivalence_factor(v_lead)


class FollowingDistanceManeuver(Maneuver):
  # The upstream simulator no longer propagates an e2e kwarg. Exercise both manual selections.
  experimental_mode: bool

  def _make_messages(self, i):
    sm = super()._make_messages(i)
    sm['selfdriveState'].experimentalMode = self.experimental_mode
    return sm


def run_following_distance_simulation(v_lead, t_end=100.0, e2e=False, personality=0):
  man = FollowingDistanceManeuver(
    '',
    duration=t_end,
    initial_speed=float(v_lead),
    lead_relevancy=True,
    initial_distance_lead=100,
    speed_lead_values=[v_lead],
    breakpoints=[0.],
    personality=personality,
  )
  man.experimental_mode = e2e
  valid, output = man.evaluate()
  assert valid
  return output[-1,2] - output[-1,1]


@pytest.mark.parametrize(("personality", "t_follow", "jerk_factor"), (
  (log.LongitudinalPersonality.aggressive, 1.25, 0.5),
  (log.LongitudinalPersonality.standard, 1.45, 1.0),
  (log.LongitudinalPersonality.relaxed, 1.75, 1.0),
  (log.LongitudinalPersonality.econ, 2.25, 1.5),
))
def test_personality_parameters(personality, t_follow, jerk_factor):
  assert get_T_FOLLOW(personality, radar_only=True) == t_follow
  assert get_T_FOLLOW(personality) == (1.45 if personality == log.LongitudinalPersonality.relaxed else t_follow)
  assert get_jerk_factor(personality) == jerk_factor


@parameterized_class(("e2e", "profile", "speed"), itertools.product(
                      [True, False],
                      # Maneuver uses a Civic: nrdr headways, including the 0.9 s minimum.
                      [(log.LongitudinalPersonality.econ, 2.25),
                       (log.LongitudinalPersonality.relaxed, 1.75),
                       (log.LongitudinalPersonality.standard, 1.45),
                       (log.LongitudinalPersonality.aggressive, 0.9)],
                      [0,10,35])) # speed
class TestFollowingDistance(OpenpilotTestCase):
  e2e: bool
  profile: tuple[int, float]
  speed: int

  def test_following_distance(self):
    v_lead = float(self.speed)
    personality, t_follow = self.profile
    simulation_steady_state = run_following_distance_simulation(v_lead, e2e=self.e2e, personality=personality)
    correct_steady_state = desired_follow_distance(v_lead, v_lead, t_follow)
    err_ratio = 0.2 if self.e2e else 0.1
    abs_err_margin = 0.5 if v_lead > 0.0 else 1.15
    self.assertAlmostEqual(simulation_steady_state, correct_steady_state,
                           delta=err_ratio * correct_steady_state + abs_err_margin)
