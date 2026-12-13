from opendbc.car import structs


Gear = structs.CarState.GearShifter
STEERING_GEARS = (Gear.drive, Gear.neutral, Gear.sport, Gear.low, Gear.brake, Gear.eco, Gear.manumatic)


def steering_gear_allowed(gear) -> bool:
  # Unknown (including an undecoded or future gear) is not evidence we've left Park.
  return gear in STEERING_GEARS
