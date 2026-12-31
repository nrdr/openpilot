from types import SimpleNamespace as NS

import pytest

from opendbc.can import CANPacker
from opendbc.car import Bus
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.honda import hondacan
from opendbc.car.honda.values import CAR, DBC
from opendbc.sunnypilot.car.honda import can


# Ascending Pilot sweep: (C3X setpoint in whole mph, cluster reading by exception).
ONE_LOW = {44, 49, 54, 59, 62, 64, 67, 69, 72, 74, 77, 79, 82, 84, 85}
SWEEP_KPH = [round(n * 1.6, 1) for n in range(40, 87)] + [140.8, 142.4, 144.0, 145.0]


def hud_values(platform, raw, imperial=True, options=None):
  cp = NS(carFingerprint=platform)
  hud = NS(leadDistanceBars=3, leadVisible=True, leadVLead=10.)
  return can.update_acc_hud_values({"IMPERIAL_UNIT": int(imperial)}, cp, True, 11., 17, hud, raw, {}, 1, options)


@pytest.mark.parametrize("platform", [CAR.HONDA_PILOT, CAR.HONDA_RIDGELINE, CAR.HONDA_ODYSSEY, CAR.HONDA_ACCORD, CAR.HONDA_INSIGHT])
def test_type2_sweep(platform):
  for mph, kph in enumerate(SWEEP_KPH, 40):
    original = int(kph + 0.5)
    observed = mph - int(mph in ONE_LOW) + int(mph == 87)
    assert round(original / 1.61) == observed
    encoded = hud_values(platform, kph)["CRUISE_SPEED"]
    assert round(int(encoded + 0.5) / 1.61) == mph
    assert abs(int(encoded + 0.5) - original) == int(observed != mph)


def test_every_tenth_kph_through_the_supported_range():
  for tenth in range(1, 1691):
    kph = tenth / 10
    raw = hud_values(CAR.HONDA_PILOT, kph)["CRUISE_SPEED"]
    assert round(int(raw + 0.5) / 1.61) == round(kph * 0.621371)


@pytest.mark.parametrize("platform", [CAR.HONDA_CLARITY, CAR.HONDA_CIVIC, *can.TYPE_2_KPH_HUD])
def test_whole_mph_keeps_cluster_specific_encoding_only_in_hud(platform):
  for mph in range(1, 106):
    kph = mph * CV.MPH_TO_KPH
    values = hud_values(platform, kph, options={"openpilot_kph_hud": True})
    wire = int(values["CRUISE_SPEED"] + 0.5)
    assert round(wire / 1.61 if platform in can.TYPE_2_KPH_HUD else wire * .6233 + .0995) == mph
    assert values["PCM_GAS"] == 17 if platform not in can.HONDA_BOSCH else "PCM_GAS" not in values
    assert hud_values(platform, kph, imperial=False, options={"openpilot_kph_hud": True})["CRUISE_SPEED"] == kph


def test_legacy_encoding_leaves_stock_direct_mph_and_special_codes_alone():
  for raw in (0, 250, 251, 252, 253, 254, 255):
    assert hud_values(CAR.HONDA_CLARITY, raw, options={"openpilot_kph_hud": True})["CRUISE_SPEED"] == raw
  assert hud_values(CAR.HONDA_CLARITY, 75 * CV.MPH_TO_KPH)["CRUISE_SPEED"] == 75 * CV.MPH_TO_KPH
  assert hud_values(CAR.HONDA_ACCORD_11G, 75, options={"openpilot_kph_hud": False})["CRUISE_SPEED"] == 75


@pytest.mark.parametrize("platform,raw,imperial", [
  (CAR.HONDA_PILOT, 70.4, False), (CAR.HONDA_ODYSSEY_TWN, 70.4, False),
  (CAR.HONDA_CLARITY, 70.4, True), (CAR.HONDA_ACCORD_9G, 70.4, True), (CAR.HONDA_CIVIC_BOSCH, 70.4, True),
  *((platform, 70.4, True) for platform in (CAR.HONDA_ACCORD_11G, CAR.HONDA_PILOT_4G, CAR.HONDA_PILOT_4G_MMR, CAR.HONDA_ODYSSEY_5G_MMR)),
  *((CAR.HONDA_PILOT, raw, True) for raw in (0, 250, 251, 252, 253, 254, 255)),
])
def test_other_units_platforms_and_reserved_values_unchanged(platform, raw, imperial):
  assert hud_values(platform, raw, imperial)["CRUISE_SPEED"] == raw


@pytest.mark.parametrize("options,expected", [
  ({"speed_design": can.ALT_SPEED_GPS, "gps_speed_display": 70.4}, 70),
  ({"speed_design": can.ALT_SPEED_LEAD, "lead_speed_display": 70.4}, 70),
  ({"speed_design": can.ALT_SPEED_CLUSTER, "cluster_speed_display": 70.4}, 70),
  ({"max_flash_active": True, "blink_on": False}, 255),
  ({"sub_mode_active": True, "blink_on": False}, 255),
])
def test_alternate_displays_and_blanking_unchanged(options, expected):
  assert hud_values(CAR.HONDA_PILOT, 70.4, options=options)["CRUISE_SPEED"] == expected


@pytest.mark.parametrize("platform,mph,expected", [
  (CAR.HONDA_CLARITY, 61, 98), (CAR.HONDA_CLARITY, 62, 99), (CAR.HONDA_CLARITY, 63, 101),
  (CAR.HONDA_CIVIC, 62, 99), (CAR.HONDA_PILOT, 62, 100),
])
def test_packed_imperial_set_speed(platform, mph, expected):
  cp = NS(carFingerprint=platform, flags=platform.config.flags)
  hud = NS(leadDistanceBars=2, leadVisible=True)
  stock = dict.fromkeys(("FCM_OFF", "FCM_OFF_2", "FCM_PROBLEM", "ICONS"), 0)

  def frame(correct):
    packer = CANPacker(DBC[platform][Bus.pt])
    return hondacan.create_acc_hud(packer, 0, cp, True, 11., 17, hud, mph * CV.MPH_TO_KPH, False, stock, 1, True,
                                    nrdr_options={"openpilot_kph_hud": correct})

  addr, corrected, bus = frame(True)
  orig_addr, original, orig_bus = frame(False)
  assert (addr, bus) == (orig_addr, orig_bus) == (0x30c, 0)
  assert (original[3], corrected[3]) == (round(mph * CV.MPH_TO_KPH), expected)
  assert (corrected[:3], corrected[4:7], corrected[7] >> 4) == (original[:3], original[4:7], original[7] >> 4)


def test_packed_pilot_frame_only_changes_display_byte_and_checksum(monkeypatch):
  platform = CAR.HONDA_PILOT
  cp = NS(carFingerprint=platform, flags=platform.config.flags)
  hud = NS(leadDistanceBars=2, leadVisible=True)

  def frame():
    packer = CANPacker(DBC[platform][Bus.pt])
    stock = dict.fromkeys(("FCM_OFF", "FCM_OFF_2", "FCM_PROBLEM", "ICONS"), 0)
    return hondacan.create_acc_hud(packer, 0, cp, True, 11., 17, hud, 70.4, False, stock, 1, True)

  addr, corrected, bus = frame()
  monkeypatch.setattr(can, "TYPE_2_KPH_HUD", frozenset())
  orig_addr, original, orig_bus = frame()
  assert (addr, bus) == (orig_addr, orig_bus) == (0x30c, 0)
  assert (original[3], corrected[3]) == (70, 71)
  assert (corrected[:3], corrected[4:7], corrected[7] >> 4) == (original[:3], original[4:7], original[7] >> 4)
