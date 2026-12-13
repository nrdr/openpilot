"""The steering alert names the angle-mode EPS interlock fault (card publishes the text, selfdrived reads it).

events.py needs the compiled cereal, so the alert callbacks are loaded from source (as the other nrdr tests do) and the
publisher / reader come from opendbc."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace

from opendbc.sunnypilot.car.honda.meps_fault_text import FaultTextPublisher, read_fault_text

ROOT = Path(__file__).resolve().parents[3]
EVENTS = ROOT / "openpilot/selfdrive/selfdrived/events.py"
GENERIC = ("Steering Assist Temporarily Unavailable", "Steering Temporarily Unavailable")


def _alerts(read):
  names = ("_eps_fault_text", "eps_fault_soft_disable_alert", "eps_fault_no_entry_alert")
  body = [n for n in ast.parse(EVENTS.read_text()).body if isinstance(n, ast.FunctionDef) and n.name in names]
  assert [n.name for n in body] == list(names)
  env = {"soft_disable_alert": lambda text: (lambda *_: ("soft", text)), "NoEntryAlert": lambda text: ("no_entry", text),
         "AlertCallbackType": object, "car": SimpleNamespace(CarParams=object, CarState=object), "messaging": SimpleNamespace(SubMaster=object),
         "Alert": object}
  exec(compile(ast.Module(body=body, type_ignores=[]), str(EVENTS), "exec"), env)
  env["_eps_fault_text"] = read
  return env["eps_fault_soft_disable_alert"](GENERIC[0]), env["eps_fault_no_entry_alert"](GENERIC[1])


def test_steer_temp_unavailable_uses_the_named_fault_callbacks():
  source = EVENTS.read_text()
  assert 'ET.SOFT_DISABLE: eps_fault_soft_disable_alert("Steering Assist Temporarily Unavailable")' in source
  assert 'ET.NO_ENTRY: eps_fault_no_entry_alert("Steering Temporarily Unavailable")' in source


def test_generic_text_without_a_published_fault(tmp_path):
  soft, no_entry = _alerts(lambda: read_fault_text(str(tmp_path / "fault")))
  assert soft(None, None, None, False, 300, None) == ("soft", GENERIC[0])
  assert no_entry(None, None, None, False, 300, None) == ("no_entry", GENERIC[1])


def test_named_fault_reaches_both_alerts(tmp_path):
  path = str(tmp_path / "fault")
  soft, no_entry = _alerts(lambda: read_fault_text(path))
  pub = FaultTextPublisher(path)
  for old_build in (0x0A, 0x0B, 0x0E, 0x14):   # the retired angle builds and the prototypes below the final 0x15
    pub.update(SimpleNamespace(fault="unknown_build", build_id=old_build, enabled=True))
    for alert in (soft(None, None, None, False, 300, None), no_entry(None, None, None, False, 300, None)):
      assert "flash build 0x15 or newer" in alert[1]


def test_cleared_fault_and_stale_file_go_back_to_generic(tmp_path):
  path = str(tmp_path / "fault")
  _, no_entry = _alerts(lambda: read_fault_text(path))
  pub = FaultTextPublisher(path)
  pub.update(SimpleNamespace(fault="lost", build_id=0x15, enabled=True))
  assert "status lost" in no_entry(None, None, None, False, 300, None)[1]
  pub.update(SimpleNamespace(fault="", build_id=0x15, enabled=True))
  assert no_entry(None, None, None, False, 300, None)[1] == GENERIC[1]
  pub.update(SimpleNamespace(fault="lost", build_id=0x15, enabled=True))
  old = os.stat(path).st_mtime - 10
  os.utime(path, (old, old))                                # a dead card: the file is older than MAX_AGE_S
  assert no_entry(None, None, None, False, 300, None)[1] == GENERIC[1]
