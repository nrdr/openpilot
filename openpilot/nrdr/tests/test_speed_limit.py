import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from opendbc.can import CANPacker
from opendbc.car import Bus
from opendbc.car.honda import hondacan
from opendbc.car.honda.values import CAR, DBC
from opendbc.car.structs import car
from openpilot.cereal import custom
from openpilot.common.constants import CV
from openpilot.nrdr.features.driver_policy.speed_limit import (
  SpeedLimitConfirmation,
  apply_map_limit,
  compare_cluster_target,
  quantize_set_speed,
  whole_speed,
)
from openpilot.nrdr.tests.test_mvl_cruise_preferences import BUTTON, helper, press, state, SLA
from openpilot.nrdr.tests.test_mvl_host_parity import definitions, environment, source, SP
from openpilot.sunnypilot import get_sanitize_int_param, PARAMS_UPDATE_PERIOD
from openpilot.sunnypilot.selfdrive.controls.lib.speed_limit import LIMIT_MAX_MAP_DATA_AGE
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


def make_resolver(values, metric=False, nrdr_enabled=False):
  params = SimpleNamespace(get=lambda key, **_: values[key], get_bool=lambda key: metric)
  env = environment(custom=custom, Params=lambda: params, get_gps_location_service=lambda _: "gpsLocation",
                    get_sanitize_int_param=get_sanitize_int_param, OffsetType=OffsetType, Policy=Policy,
                    PARAMS_UPDATE_PERIOD=PARAMS_UPDATE_PERIOD, whole_speed=whole_speed,
                    LIMIT_MAX_MAP_DATA_AGE=LIMIT_MAX_MAP_DATA_AGE, apply_map_limit=apply_map_limit)
  return definitions(source(SP + "speed_limit/speed_limit_resolver.py"), env)["SpeedLimitResolver"](nrdr_enabled=nrdr_enabled)


@pytest.mark.parametrize("metric,unit", [(False, CV.MPH_TO_MS), (True, CV.KPH_TO_MS)])
@pytest.mark.parametrize("mvl", [True, False])
@pytest.mark.parametrize("limit,percent,expected", [
  (55, 13, 62), (55, 14, 62), (55, 15, 63), (65, 15, 74), (60, 15, 69), (55, -15, 46), (55.9, 15, 64),
])
def test_offset_changes_reach_cruise_through_real_plan(metric, unit, mvl, limit, percent, expected):
  values = {"SpeedLimitOffsetType": 1, "SpeedLimitPolicy": 0, "SpeedLimitValueOffset": 5,
            "NrdrSpeedLimitPercentOffset": percent}
  resolver = make_resolver(values, metric)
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


def map_resolver(lead=2, percent=0):
  values = {"SpeedLimitOffsetType": 2, "SpeedLimitPolicy": 3, "NrdrSpeedLimitPercentOffset": percent,
            "NrdrSpeedLimitLeadSeconds": lead}
  return make_resolver(values, nrdr_enabled=True), values


@pytest.mark.parametrize("platform,wire", [(CAR.HONDA_CLARITY, 99), (CAR.HONDA_PILOT, 100)])
@pytest.mark.parametrize("mvl", [False, True])
def test_percentage_and_button_set_pack_identical_honda_hud(platform, wire, mvl):
  resolver, _ = map_resolver(percent=13)
  resolver.speed_limit = float(np.float32(55 * CV.MPH_TO_MS))
  resolver.update_speed_limit_states()
  plan = custom.LongitudinalPlanSP.new_message()
  plan.speedLimit.assist.state = SLA.active
  plan.speedLimit.resolver.speedLimitValid = True
  plan.speedLimit.resolver.speedLimitFinalLast = resolver.speed_limit_final_last
  frames = []
  for assisted in (False, True):
    cruise, _ = helper(mvl=mvl, values={"CustomAccShortPressIncrement": 1})
    cruise.CP.carFingerprint = platform
    cruise.v_cruise_kph = cruise.v_cruise_cluster_kph = 61 * CV.MPH_TO_KPH
    if assisted:
      cruise.update_speed_limit_assist(False, plan)
      cruise.update_v_cruise(state(), True, False)
    else:
      press(cruise, BUTTON.accelCruise, metric=False)
    assert cruise.v_cruise_kph == cruise.v_cruise_cluster_kph == 62 * CV.MPH_TO_KPH

    # Include the Float32 conversions at the CarState and CarControl boundaries.
    cs = car.CarState.new_message(vCruiseCluster=cruise.v_cruise_cluster_kph)
    hud = car.CarControl.new_message().hudControl
    hud.setSpeed = cs.vCruiseCluster * CV.KPH_TO_MS
    packer = CANPacker(DBC[platform][Bus.pt])
    stock = dict.fromkeys(("FCM_OFF", "FCM_OFF_2", "FCM_PROBLEM", "ICONS"), 0)
    _, data, _ = hondacan.create_acc_hud(packer, 0, cruise.CP, True, 11., 17, hud, hud.setSpeed / CV.KPH_TO_MS,
                                         False, stock, 1, True, nrdr_options={"openpilot_kph_hud": True})
    assert data[3] == wire
    frames.append(data)
  assert frames[0] == frames[1]


class MapSample(dict):
  pass


def approach(resolver, distance, *, speed=62, current=55, ahead=45, age=0, map_age=0, valid=True):
  data = SimpleNamespace(speedLimitValid=True, speedLimit=current * CV.MPH_TO_MS, speedLimitAheadValid=ahead > 0,
                         speedLimitAhead=ahead * CV.MPH_TO_MS, speedLimitAheadDistance=distance)
  sm = MapSample(liveMapDataSP=data, carStateSP=SimpleNamespace(speedLimit=0.),
                 gpsLocation=SimpleNamespace(unixTimestampMillis=1798200000000))
  sm.recv_time = {"gpsLocation": 100 - age, "liveMapDataSP": 100 - map_age}
  sm.valid = {"liveMapDataSP": valid}
  resolver.update(speed * CV.MPH_TO_MS, sm)
  return resolver.speed_limit_final / CV.MPH_TO_MS


@pytest.mark.parametrize("percent,new_target", [(13, 50), (14, 51)])
def test_map_drop_does_not_select_at_one_kilometer_or_oscillate_while_slowing(percent, new_target):
  resolver, _ = map_resolver(percent=percent)
  for distance in (1100.8, 995.4, 689.7, 238.):
    assert approach(resolver, distance) == 62
    assert resolver.distance == 0.
  assert approach(resolver, 237.) == new_target
  assert resolver.distance == 237.
  for distance, speed in ((230., 60), (210., 57), (215., 53), (100., 50), (5., 49)):
    assert approach(resolver, distance, speed=speed) == new_target
  assert approach(resolver, 500., current=45, ahead=55) == new_target
  assert resolver.distance == 0.
  assert approach(resolver, 350., speed=50) == 62


@pytest.mark.parametrize("lead,threshold", [(-1, 181.76), (0, 181.76), (2, 237.19), (10, 458.92), (11, 458.92)])
def test_extra_seconds_add_travel_distance_to_slowdown(lead, threshold):
  resolver, _ = map_resolver(lead=lead)
  assert approach(resolver, threshold + 0.1) == 55
  assert approach(resolver, threshold - 0.1) == 45


def test_next_approach_uses_live_lead_and_drop_size():
  resolver, values = map_resolver(lead=0)
  assert approach(resolver, 200.) == 55
  values["NrdrSpeedLimitLeadSeconds"] = 2
  assert approach(resolver, 200.) == 45
  assert approach(resolver, 200., ahead=54) == 55
  assert approach(resolver, 200., ahead=35) == 35
  assert approach(resolver, 450., speed=55, ahead=35) == 55
  assert approach(resolver, 20., speed=0) == 55
  assert approach(resolver, 20., ahead=60) == 55
  negative, _ = map_resolver(lead=0, percent=-10)
  assert approach(negative, 200.) == 40


def test_zero_does_not_start_approach_and_crossing_sign_does_not_restore_higher_target():
  resolver, _ = map_resolver(lead=0)
  assert approach(resolver, 0.) == 55
  assert approach(resolver, 100.) == 45
  for distance in (15.8, 9.8, 0., 19.):
    assert approach(resolver, distance, speed=45) == 45
  assert approach(resolver, 0., current=45, ahead=0) == 45


@pytest.mark.parametrize("distance", [-1., math.nan, math.inf])
def test_unusable_distance_clears_approach(distance):
  resolver, _ = map_resolver()
  assert approach(resolver, 200.) == 45
  assert approach(resolver, distance) == 55
  assert approach(resolver, 190., speed=45) == 55


@pytest.mark.parametrize("stale", [{"age": LIMIT_MAX_MAP_DATA_AGE + 1}, {"map_age": LIMIT_MAX_MAP_DATA_AGE + 1}, {"valid": False}])
def test_lost_ahead_limit_or_expired_fix_clears_approach(stale):
  resolver, _ = map_resolver()
  assert approach(resolver, 200.) == 45
  assert approach(resolver, 200., ahead=0) == 55
  assert approach(resolver, 180., speed=45) == 55
  assert approach(resolver, 170.) == 45
  assert approach(resolver, 150., **stale) == 0.
  assert approach(resolver, 130., speed=45) == 55
