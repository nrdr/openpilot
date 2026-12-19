"""Exercise the real C4 overrides without loading a graphics context."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS

import pytest


SOURCE = Path(__file__).parents[1] / "ui/onroad/mici_onroad.py"


def ball(show, sidebar, status=0):
  calls = []

  class Base:
    def __init__(self):
      self._rect = NS(x=72, y=0, width=464, height=240)
      self._hidden = False
      self.MADS_DOT_COLORS = {2: "lat", 3: "long"}
      self._confidence_filter = NS(x=0.5)

    def _update_state(self):
      calls.append("animate")

    def _render(self, rect):
      calls.append(("original", rect))

  tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
  cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "NrdrConfidenceBall")
  state = NS(nrdr_confidence_ball=show, nrdr_developer_sidebar=sidebar, status=status)
  env = {"ConfidenceBall": Base, "ui_state": state, "SIDE_PANEL_WIDTH": 72,
         "UIStatus": NS(ENGAGED=1, LAT_ONLY=2, LONG_ONLY=3, OVERRIDE=4),
         "rl": NS(Color=lambda *v: v), "draw_circle_gradient": lambda *v: calls.append(("fixed", *v))}
  exec(compile(ast.Module(body=[cls], type_ignores=[]), str(SOURCE), "exec"), env)
  return env["NrdrConfidenceBall"](), calls


@pytest.mark.parametrize("show", [False, True])
@pytest.mark.parametrize("sidebar", [False, True])
def test_ball_animation_and_position(show, sidebar):
  instance, calls = ball(show, sidebar)
  instance._update_state()
  assert ("animate" in calls) is show
  if show:  # Widget's visibility gate skips rendering otherwise.
    instance._render(instance._rect)
    assert calls[-1][0] == ("fixed" if sidebar else "original")
    if sidebar:
      assert calls[-1][1:4] == (424, 60, 24)
  else:
    assert not calls


@pytest.mark.parametrize("status,color", [(2, "lat"), (3, "long")])
def test_fixed_ball_uses_mads_color_and_respects_camera_occlusion(status, color):
  instance, calls = ball(True, True, status)
  instance._hidden = True
  instance._render(instance._rect)
  assert not calls
  instance._hidden = False
  instance._render(instance._rect)
  assert calls[-1][-2:] == (color, color)


def test_sidebar_off_skips_all_metric_reads_and_draws():
  tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
  cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "StripDevUiRenderer")
  render = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_render")
  env = {"ui_state": NS(nrdr_developer_sidebar=False)}
  exec(compile(ast.Module(body=[render], type_ignores=[]), str(SOURCE), "exec"), env)
  env["_render"](None, None)  # No other state is available: disabled means no reads/draws.


def test_master_visibility_keeps_alert_suppression():
  text = SOURCE.read_text(encoding="utf-8")
  assert "set_visible(ui_state.nrdr_confidence_ball and _confidence_ball_visible(alert_type))" in text


@pytest.mark.parametrize("started,navigation,alert,overlay", [
  (True, False, False, True),
  (True, False, True, False),
  (True, True, False, False),
  (False, False, False, False),
])
def test_camera_overlays_yield_to_alerts_navigation_and_offroad(started, navigation, alert, overlay):
  calls = []

  class BaseView:
    def _render_left_panel(self, show_navigation):
      calls.append(("panel", show_navigation))
      self._driver_state_renderer.set_position(6, 6)

  class BaseDriver:
    BASE_SIZE = 60

    def set_position(self, x, y):
      calls.append(("driver", x, y))

  tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
  classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name in ("NrdrDriverStateRenderer", "NrdrAugmentedRoadView")]
  env = {"AugmentedRoadView": BaseView, "DriverStateRenderer": BaseDriver, "ui_state": NS(started=started), "SIDE_PANEL_WIDTH": 72}
  exec(compile(ast.Module(body=classes, type_ignores=[]), str(SOURCE), "exec"), env)
  view = env["NrdrAugmentedRoadView"].__new__(env["NrdrAugmentedRoadView"])
  view._content_rect = camera = NS(x=72, y=0, width=464, height=240)
  view._hud_renderer = NS(_can_draw_top_icons=not alert)
  view._driver_state_renderer = env["NrdrDriverStateRenderer"](view)
  view._strip_dev_ui = NS(render=lambda rect: calls.append(("strip", rect)))
  view._render_left_panel(navigation)
  assert calls[0] == ("panel", navigation)
  assert calls[1:] == ([("driver", 388, 164), ("strip", camera)] if overlay else [("driver", 6, 6)])
