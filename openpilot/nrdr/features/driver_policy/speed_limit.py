import math
import time

from openpilot.common.constants import CV
from openpilot.sunnypilot.selfdrive.controls.lib.speed_limit import LIMIT_ADAPT_ACC
from opendbc.car.structs import car


HONDA_MPH_PER_KPH = 0.6233
HONDA_MPH_OFFSET = 0.0995
LIMIT_AHEAD_PREEMPTIVE_DISTANCE = 1000.0
MAP_UPDATE_PERIOD = 1.0  # seconds


def is_honda(CP: car.CarParams) -> bool:
  return str(getattr(CP, "brand", getattr(CP, "carName", ""))).lower() == "honda"


def honda_kph_to_mph(kph: float) -> int:
  return int(round(kph * HONDA_MPH_PER_KPH + HONDA_MPH_OFFSET))


def honda_mph_to_kph(mph: float) -> float:
  return (mph - HONDA_MPH_OFFSET) / HONDA_MPH_PER_KPH


def whole_speed(value: float) -> int:
  # A whole mph or km/h can come back a few millionths low through Float32 m/s.
  return math.floor(value + 1e-5)


def compare_cluster_target(v_cruise_cluster: float, target_set_speed: float,
                           is_metric: bool, CP: car.CarParams) -> tuple[bool, bool]:
  speed_conv = CV.MS_TO_KPH if is_metric else CV.MS_TO_MPH
  current = round(v_cruise_cluster * speed_conv)
  target = whole_speed(target_set_speed * speed_conv)
  return current < target, current > target


def quantize_set_speed(kph: float, is_metric: bool, CP: car.CarParams, minimum: float = 0., maximum: float | None = None) -> float:
  """Floor in display units, keeping both bounds inside the allowed kph range."""
  step = 1. if is_metric else CV.MPH_TO_KPH
  units = max(math.ceil(minimum / step), whole_speed(kph / step))
  if maximum is not None:
    units = min(units, math.floor(maximum / step))
  return units * step


class SpeedLimitConfirmation:
  def __init__(self, button_type, hold_seconds: float = 0.5):
    self._button = button_type.gapAdjustCruise
    self._hold_seconds = hold_seconds
    self._held_until = 0.0

  def update(self, released: int) -> None:
    if released & (1 << self._button):
      self._held_until = max(self._held_until, time.monotonic() + self._hold_seconds)

  def consume(self, allowed: bool = True) -> bool:
    if not allowed:
      return False
    held_until = self._held_until
    self._held_until = 0.0
    return time.monotonic() <= held_until


def apply_map_limit(resolver, map_data, speed_limit: float, next_speed_limit: float, source) -> bool:
  distance = map_data.speedLimitAheadDistance
  resolver.limit_solutions[source] = speed_limit
  resolver.distance_solutions[source] = 0.0
  previous = resolver.map_approach
  resolver.map_approach = None
  if not (0.0 < next_speed_limit < speed_limit and 0.0 <= distance <= LIMIT_AHEAD_PREEMPTIVE_DISTANCE):
    return True

  # Use sunnypilot's approach deceleration. Positive offsets must not shorten
  # the allowance for the posted limit; a lower selected target needs more room.
  speed = max(0.0, resolver.v_ego)
  target = min(next_speed_limit, resolver.target_for_limit(next_speed_limit))
  slowdown = max(0.0, (speed ** 2 - target ** 2) / (-2.0 * LIMIT_ADAPT_ACC))
  threshold = slowdown + speed * resolver.lead_seconds

  # Slowing shrinks the threshold. Don't return to the higher SET while
  # approaching the same sign, but drop the hold if the sign recedes.
  # Map distance is unsigned and can increase for one update at the boundary.
  if (previous is not None and previous[:2] == (speed_limit, next_speed_limit)
      and distance <= previous[2] + speed * MAP_UPDATE_PERIOD):
    resolver.map_approach = (speed_limit, next_speed_limit, min(distance, previous[2]))
  elif 0.0 < distance <= threshold:  # Zero also represents a missing map position.
    resolver.map_approach = (speed_limit, next_speed_limit, distance)

  if resolver.map_approach is not None:
    resolver.limit_solutions[source] = next_speed_limit
    resolver.distance_solutions[source] = distance
  return True


def pre_active_icon(alpha: float):
  return None, None, alpha, 0, 0
