"""Execute production display methods without starting the graphical UI."""

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from openpilot.nrdr.ui.onroad.lateral_state import lateral_control_kind


class CheckedUnion:
  def __init__(self, kind):
    self.kind = kind

  def which(self):
    return self.kind

  def __getattr__(self, name):
    if name != self.kind:
      raise AssertionError(f"Inactive union access: {name}, selected {self.kind}")
    return SimpleNamespace(steeringAngleDesiredDeg=4.2, steeringAngleDeg=3.5)


class Messages(dict):
  def __init__(self, kind, *, received=100, alive=True, valid=True, active=False):
    super().__init__(controlsState=SimpleNamespace(lateralControlState=CheckedUnion(kind)),
                     carState=SimpleNamespace(steeringAngleDeg=1.0), carControl=SimpleNamespace(latActive=active))
    self.recv_frame = {"controlsState": received}
    self.alive = {"controlsState": alive}
    self.valid = {"controlsState": valid}


def production_method(relative, cls_name, method_name, **bindings):
  path = Path(__file__).resolve().parents[2] / relative
  tree = ast.parse(path.read_text(encoding="utf-8"))
  cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == cls_name)
  method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == method_name)
  namespace = {
    "lateral_control_kind": lateral_control_kind,
    "ui_state": SimpleNamespace(started_frame=50, is_metric=False),
    "UiElement": lambda value, label, unit, color: SimpleNamespace(value=value, label=label, unit=unit, color=color),
    "rl": SimpleNamespace(WHITE="white", RED="red", Color=lambda *args: args),
    **bindings,
  }
  exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), "exec"), namespace)
  return namespace[method_name]


@pytest.mark.parametrize("kind,desired", [("angleState", "DESIRED STEER"), ("pidState", "DESIRED STEER"),
                                         ("torqueState", "DESIRED L.A.")])
def test_c3x_blendful_uses_actual_la_slot_and_clears_bottom_bar(kind, desired):
  path = "selfdrive/ui/sunnypilot/onroad/developer_ui/__init__.py"
  labels_and_values = []
  rl = SimpleNamespace(Rectangle=SimpleNamespace, WHITE="white", Vector2=lambda x, y: (x, y),
                       draw_text_ex=lambda font, text, pos, size, spacing, color: labels_and_values.append((text, pos[1], size)))
  bindings = dict(rl=rl, measure_text_cached=lambda *_: SimpleNamespace(x=100),
                  ui_state=SimpleNamespace(sm=Messages(kind), is_metric=False),
                  LaneCenteringStatusElement=SimpleNamespace(BLENDFUL_LABEL="Blendful"))
  draw_column = production_method(path, "DeveloperUiRenderer", "_draw_right_dev_ui", **bindings)
  draw_row = production_method(path, "DeveloperUiRenderer", "_draw_right_dev_ui_element", **bindings)

  def metric(label, value="-"):
    row = SimpleNamespace(label=label, value=value, color="white", unit="")
    return SimpleNamespace(update=lambda *_: row)

  hud = SimpleNamespace(_font_bold=None, rel_dist_elem=metric("REL DIST"), rel_speed_elem=metric("REL SPEED"),
                        steering_angle_elem=metric("REAL STEER"), desired_steer_elem=metric(desired),
                        desired_pid_steer_elem=metric(desired), desired_lat_accel_elem=metric(desired),
                        actual_lat_accel_elem=metric("ACTUAL L.A."))
  hud._draw_right_dev_ui_element = lambda *args: draw_row(hud, *args)
  # C3X: 2160x1080 with a 30 px border. BOTH also reserves the bottom 61 px.
  rect = rl.Rectangle(x=30, y=30, width=2100, height=1020)
  for label, value in (("Star", "OFF"), ("Blendful", "SYNC"), ("Blendful", "WAIT"), ("Blendful", "ON"),
                       ("Blendful", "FADING"), ("LANE CTR", "--"), ("Star", "ON")):
    hud.lane_centering_elem = metric(label, value)
    labels_and_values.clear()
    draw_column(hud, rect)
    expected = ["REL DIST", "REL SPEED", "REAL STEER", desired]
    if label != "Blendful":
      expected.append("ACTUAL L.A.")
    assert [text for text, _, _ in labels_and_values[::2]] == expected + [label]
    if label == "Blendful":
      text, y, size = labels_and_values[-1]
      assert text == value and y + size <= rect.y + rect.height - 61


@pytest.fixture
def display():
  elements = "selfdrive/ui/sunnypilot/onroad/developer_ui/elements.py"
  pid_update = production_method(elements, "DesiredSteeringPIDElement", "update")
  angle_update = production_method(elements, "DesiredSteeringAngleElement", "update")
  desired = production_method("nrdr/ui/onroad/mici_onroad.py", "StripDevUiRenderer", "_desired")
  element = SimpleNamespace(unit="")
  renderer = SimpleNamespace(
    desired_pid_steer_elem=SimpleNamespace(update=lambda sm, metric: pid_update(element, sm, metric)),
    desired_steer_elem=SimpleNamespace(update=lambda sm, metric: angle_update(element, sm, metric)),
    desired_lat_accel_elem=SimpleNamespace(update=lambda *_: SimpleNamespace(value="torque")),
  )
  return lambda sm: desired(renderer, sm), lambda sm: pid_update(element, sm, False), lambda sm: angle_update(element, sm, False)


@pytest.mark.parametrize("state", ("indiStateDEPRECATED", "lqrStateDEPRECATED", "debugState", "curvatureState", "futureState"))
@pytest.mark.parametrize("active", (False, True))
def test_non_pid_union_never_falls_back_to_pid(display, state, active):
  for render in display:
    assert render(Messages(state, active=active)).value == "--"


@pytest.mark.parametrize("changes", ({"received": 0}, {"received": 49}, {"alive": False}, {"valid": False}))
def test_missing_stale_or_invalid_control_state_is_not_read(display, changes):
  messages = Messages("pidState", **changes)
  del messages["controlsState"]  # Fails if any display accesses the unavailable data.
  for render in display:
    assert render(messages).value == "--"


def test_ready_pid_and_angle_displays_preserve_normal_values(display):
  strip, pid, angle = display
  assert strip(Messages("pidState", active=True)).value == "4.2°"
  assert pid(Messages("pidState", active=True)).value == "4.2°"
  assert strip(Messages("angleState", active=True)).value == "3.5°"
  assert angle(Messages("angleState", active=True)).value == "3.5°"
  assert strip(Messages("torqueState", active=True)).value == "torque"
  assert pid(Messages("pidState", active=False)).value == "-"
  assert angle(Messages("angleState", active=False)).value == "-"
  assert pid(Messages("angleState", active=True)).value == "--"
  assert angle(Messages("pidState", active=True)).value == "--"


def test_first_valid_controller_message_recovers_without_recreating_ui(display):
  strip, _, _ = display
  messages = Messages("indiStateDEPRECATED", received=0)
  assert strip(messages).value == "--"
  messages.recv_frame["controlsState"] = 51
  messages["controlsState"].lateralControlState = CheckedUnion("pidState")
  messages["carControl"].latActive = True
  assert strip(messages).value == "4.2°"


def test_native_default_union_and_pid_transition_when_capnp_available(display):
  pytest.importorskip("capnp")
  from openpilot.cereal import log
  messages = Messages("pidState")
  native = log.ControlsState.new_message()
  messages["controlsState"] = native.as_reader()
  strip, pid, angle = display
  assert native.lateralControlState.which() == "indiStateDEPRECATED"
  assert strip(messages).value == pid(messages).value == angle(messages).value == "--"
  native.lateralControlState.init("pidState")
  native.lateralControlState.pidState.steeringAngleDesiredDeg = 4.2
  messages["controlsState"] = native.as_reader()
  messages["carControl"].latActive = True
  assert strip(messages).value == "4.2°"
