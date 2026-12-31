import pytest

from openpilot.system.updated.branch_switch_compat import is_agnos_downgrade


@pytest.mark.parametrize("current,target,downgrade", [
  ("19.7", "20.8-sunnypilot.1", False),
  ("20.8-sunnypilot.1", "19.7", True),
  ("20.8-sunnypilot.1", "20.8", False),
  ("20.8", "20.8-sunnypilot.1", False),
  ("20.8-sunnypilot.1", "20.10", False),
  ("20.10", "20.8-sunnypilot.1", True),
])
def test_agnos_downgrade(current, target, downgrade):
  assert is_agnos_downgrade(current, target) == downgrade


def test_invalid_agnos_base():
  with pytest.raises(ValueError):
    is_agnos_downgrade("19.7", "20.invalid-sunnypilot.1")
