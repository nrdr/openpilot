"""Development model input selection and timing."""
import numpy as np


def uses_angle_control(CP) -> bool:
  """Match the LatControlAngle branch in controlsd, not the available firmware options."""
  return getattr(CP, "steerControlType", None) == "angle"


def manual_angle_lookahead(params, CP) -> float | None:
  """Final lateral action horizon in seconds, or None to retain the runner's timing."""
  if not uses_angle_control(CP):
    return None
  if params.get_bool("LagdToggle"):
    return None
  ms = params.get("NrdrClarityAngleLookaheadMs", return_default=True)
  return ms / 1000 if type(ms) is int and ms in range(5, 401, 5) else None


def lateral_model_times(manual: float | None, timed_action_head: bool, lat_delay: float,
                        frame_delay: float, action_delay: float) -> tuple[float, float]:
  """(lateral_control_params delay, action_t horizon) for the model running this frame."""
  if manual is not None and timed_action_head:
    return manual, manual
  return lat_delay, lat_delay + frame_delay + action_delay


class LiveAngleLookahead:
  """Poll at 5 Hz on a local timed angle model. Slew edits one slider tick per model frame."""
  STEP = 0.005

  def __init__(self, params, CP):
    self.params = params
    self.CP = CP
    self.manual: float | None = None
    self.previous: tuple[float, float] | None = None
    self.transitioning = False

  def times(self, timed: bool, frame: int, lat_delay: float, frame_delay: float, action_delay: float) -> tuple[float, float]:
    if not timed or not uses_angle_control(self.CP):
      self.previous = None
      self.transitioning = False
      return lat_delay, lat_delay + frame_delay + action_delay
    if self.previous is None or frame % 4 == 0:
      requested = manual_angle_lookahead(self.params, self.CP)
      if requested != self.manual:
        self.transitioning = self.previous is not None
        self.manual = requested
    target = lateral_model_times(self.manual, timed, lat_delay, frame_delay, action_delay)
    if self.transitioning and self.previous is not None:
      def step(current, desired):
        return max(current - self.STEP, min(current + self.STEP, desired))
      applied = step(self.previous[0], target[0]), step(self.previous[1], target[1])
      self.transitioning = applied != target
    else:
      applied = target
    self.previous = applied
    return applied


def model_fidx(params) -> float:
  value = params.get("NrdrModelFidx", return_default=True)
  return float(value) if value in (1, 2, 3, 4, 5, 6) else 3.0


def action_time_input(lateral: float, longitudinal: float, cap: bool) -> np.ndarray:
  pair = np.array([lateral, longitudinal], dtype=np.float32)
  if cap:
    np.minimum(pair, 0.4, out=pair)
  return pair
