"""Cancel decision for PCM cruise when selfdriveState trails carState; no CAN, Params or device I/O.

Runs the real PcmEngagement in the order controlsd.py calls it. `Loop(grace=False)` is controlsd.py before the
grace existed. This does not run controlsd.py itself or establish loop timing on a device.
"""
import pytest

from openpilot.nrdr.tests.test_mvl_host_parity import definitions, source

NRDR = "openpilot/nrdr/features/driver_policy/pcm_engagement.py"
CONTROLSD = "openpilot/selfdrive/controls/controlsd.py"
GRACE = definitions(source(NRDR), {})["PCM_ENGAGE_GRACE_FRAMES"]


class Loop:
  """controlsd.py's cancel expression, one call per loop."""

  def __init__(self, grace=True, pcm_cruise=True):
    self.engagement = definitions(source(NRDR), {})["PcmEngagement"]() if grace else None
    self.pcm_cruise = pcm_cruise

  def cancel(self, pcm_enabled, enabled, longitudinal_allowed=True):
    declined = self.engagement.declined(pcm_enabled, enabled) if self.engagement is not None else not enabled
    return pcm_enabled and (not longitudinal_allowed or declined or not self.pcm_cruise)

  def run(self, sequence):
    return [self.cancel(*step) for step in sequence]


@pytest.mark.parametrize("late", [1, 2, 3, GRACE])
def test_engagement_answered_late_is_not_cancelled(late):
  # selfdriveState.enabled reaches controlsd `late` loops after the carState that reports PCM cruise engaged.
  sequence = [(False, False)] * 3 + [(True, False)] * late + [(True, True)] * 20
  assert not any(Loop().run(sequence))
  assert Loop(grace=False).run(sequence)[3:3 + late] == [True] * late


def test_declined_engagement_is_cancelled_after_the_grace_and_until_the_pcm_drops():
  sequence = [(True, False)] * (GRACE + 4) + [(False, False)] * 2
  assert Loop().run(sequence) == [False] * GRACE + [True] * 4 + [False] * 2


def test_disengagement_with_the_pcm_still_engaged_is_cancelled_at_once():
  loop = Loop()
  assert not any(loop.run([(True, True)] * 50))
  assert loop.cancel(True, False)


def test_every_new_engagement_gets_the_grace():
  loop = Loop()
  for _ in range(3):
    assert loop.run([(True, False)] * GRACE + [(True, False)]) == [False] * GRACE + [True]
    assert not loop.cancel(False, False)


def test_other_reasons_to_cancel_do_not_wait():
  assert Loop().cancel(True, False, longitudinal_allowed=False)
  assert Loop().cancel(True, True, longitudinal_allowed=False)
  assert Loop(pcm_cruise=False).cancel(True, True)
  assert not Loop().cancel(False, False, longitudinal_allowed=False)


def test_controlsd_cancels_through_the_engagement_state():
  text = source(CONTROLSD)
  assert "self.pcm_engagement = PcmEngagement()" in text
  assert "declined = self.pcm_engagement.declined(CS.cruiseState.enabled, CC.enabled)" in text
  assert "CC.cruiseControl.cancel = CS.cruiseState.enabled and (not longitudinal_allowed or declined or not self.CP.pcmCruise)" in text
