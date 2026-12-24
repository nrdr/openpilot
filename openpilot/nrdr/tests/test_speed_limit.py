import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from openpilot.cereal import custom
from openpilot.common.constants import CV
from openpilot.nrdr.features.driver_policy.speed_limit import (
  SpeedLimitConfirmation,
  apply_map_limit,
  compare_cluster_target,
  quantize_set_speed,
  whole_speed,
)
from openpilot.nrdr.tests.test_mvl_cruise_preferences import helper, state, SLA
from openpilot.nrdr.tests.test_mvl_host_parity import definitions, environment, source, SP
from openpilot.sunnypilot import get_sanitize_int_param, PARAMS_UPDATE_PERIOD
from openpilot.sunnypilot.selfdrive.controls.lib.speed_limit.common import OffsetType, Policy


class Button:
  gapAdjustCruise = 3


def test_distance_button_is_the_only_confirmation():
  confirmation = SpeedLimitConfirmation(Button)
  confirmation.update(1 << Button.gapAdjustCruise)
  assert confirmation.consume()
  confirmation.update(1 << 1)
  assert not confirmation.consume()


def test_honda_imperial_target_uses_real_mph():
  CP = SimpleNamespace(brand="honda")
  target = quantize_set_speed(100.0, False, CP)
  assert target == 62 * CV.MPH_TO_KPH
  assert compare_cluster_target(target / 3.6, 100.0 / 3.6, False, CP) == (False, False)


def test_sunnylink_offset_sliders_are_mutually_exclusive():
  schema = json.loads(source("openpilot/sunnypilot/sunnylink/settings_ui.json"))
  cruise = next(panel for panel in schema["panels"] if panel["id"] == "cruise")
  limits = next(section for section in cruise["sections"] if section["id"] == "speed_limits")
  items = {item["key"]: item for item in limits["sub_panels"][0]["items"]}
  assert items["SpeedLimitValueOffset"]["unit"] == {"metric": "km/h", "imperial": "mph"}
  assert items["NrdrSpeedLimitPercentOffset"]["unit"] == "%"
  for mode, key in ((1, "SpeedLimitValueOffset"), (2, "NrdrSpeedLimitPercentOffset")):
    slider = items[key]
    assert slider["visibility"] == [{"type": "param", "key": "SpeedLimitOffsetType", "equals": mode}]
    assert (slider["min"], slider["max"], slider["step"]) == (-30, 30, 1)


@pytest.mark.parametrize("metric,unit", [(False, CV.MPH_TO_MS), (True, CV.KPH_TO_MS)])
@pytest.mark.parametrize("mvl", [True, False])
@pytest.mark.parametrize("limit,percent,expected", [(55, 15, 63), (65, 15, 74), (60, 15, 69), (55, -15, 46), (55.9, 15, 64)])
def test_offset_changes_reach_cruise_through_real_plan(metric, unit, mvl, limit, percent, expected):
  values = {"SpeedLimitOffsetType": 1, "SpeedLimitPolicy": 0, "SpeedLimitValueOffset": 5,
            "NrdrSpeedLimitPercentOffset": percent}
  params = SimpleNamespace(get=lambda key, **_: values[key], get_bool=lambda key: metric)
  env = environment(custom=custom, math=math, Params=lambda: params, get_gps_location_service=lambda _: "gpsLocation",
                    get_sanitize_int_param=get_sanitize_int_param, OffsetType=OffsetType, Policy=Policy,
                    PARAMS_UPDATE_PERIOD=PARAMS_UPDATE_PERIOD, whole_speed=whole_speed)
  resolver = definitions(source(SP + "speed_limit/speed_limit_resolver.py"), env)["SpeedLimitResolver"]()
  resolver.speed_limit = float(np.float32(limit * unit))
  cruise, _ = helper(mvl=mvl)
  plan = custom.LongitudinalPlanSP.new_message()
  plan.speedLimit.assist.state = SLA.active
  plan.speedLimit.resolver.speedLimitValid = True
  for mode, speed in [(1, int(limit) + 5), (2, expected), (0, int(limit)), (1, int(limit) + 5)]:
    values["SpeedLimitOffsetType"] = mode
    resolver.frame = 0
    resolver.update_params()
    resolver.update_speed_limit_states()
    assert resolver.speed_limit_final == resolver.speed_limit_final_last == speed * unit
    plan.speedLimit.resolver.speedLimitFinalLast = resolver.speed_limit_final_last
    cruise.update_speed_limit_assist(metric, plan)
    cruise.update_v_cruise(state(), True, metric)
    assert cruise.v_cruise_kph == cruise.v_cruise_cluster_kph == speed * (1. if metric else CV.MPH_TO_KPH)
  resolver.speed_limit = 0.
  resolver.update_speed_limit_states()
  assert resolver.speed_limit_offset == resolver.speed_limit_final == 0.
  assert resolver.speed_limit_final_last == (int(limit) + 5) * unit


def test_upcoming_lower_map_limit_is_selected():
  resolver = SimpleNamespace(limit_solutions={}, distance_solutions={})
  map_data = SimpleNamespace(speedLimitAheadDistance=750.0)
  assert apply_map_limit(resolver, map_data, 30.0, 20.0, "map")
  assert resolver.limit_solutions["map"] == 20.0
  assert resolver.distance_solutions["map"] == 750.0
