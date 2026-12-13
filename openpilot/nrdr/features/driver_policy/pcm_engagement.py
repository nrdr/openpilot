"""PCM cruise engagement as controlsd sees it."""

PCM_ENGAGE_GRACE_FRAMES = 5  # controlsd loops


class PcmEngagement:
  """Tells a PCM engagement openpilot has declined from one selfdrived has not answered yet.

  controlsd pairs the newest carState with the selfdriveState that woke it. When its loop runs
  behind, the carState reporting PCM cruise engaged is read one loop before the selfdriveState
  that enables on it. A cancel sent on that loop drops the engagement the driver just made.
  """

  def __init__(self):
    self.frames = 0

  def declined(self, pcm_enabled: bool, enabled: bool) -> bool:
    self.frames = min(self.frames + 1, PCM_ENGAGE_GRACE_FRAMES + 1) if pcm_enabled else 0
    return not enabled and self.frames > PCM_ENGAGE_GRACE_FRAMES
