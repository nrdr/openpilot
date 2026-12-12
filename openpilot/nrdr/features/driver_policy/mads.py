class AutoLkas:
  def __init__(self):
    self.armed = True
    self.enabled_prev = False

  def request(self, CS, main_enabled: bool, events, event_name) -> None:
    main_available = bool(CS.cruiseState.available)
    if not main_available:
      self.armed = True
    if main_enabled and self.armed and main_available:
      events.add(event_name.lkasEnable)

  def update(self, enabled: bool) -> None:
    if enabled and not self.enabled_prev:
      self.armed = False
    self.enabled_prev = enabled


class PilotMainCruiseStartup:
  """Remember intent only until the Pilot's first authorized lateral engagement."""
  def __init__(self):
    self.main_on: bool | None = None
    self.requested = False
    self.permitted = False

  def observe(self, cs, sm, cp, lkas, cancel, *, fresh, brake_disengage):
    if fresh and cs.canValid:
      main = cs.cruiseState.available
      # A process starting mid-drive cannot know whether the driver canceled
      # earlier. Only infer intent from an already-on switch at standstill.
      if main and not self.main_on and (self.main_on is not None or cs.standstill):
        self.requested = True
      self.main_on = main
      if any(b.pressed and b.type == lkas for b in cs.buttonEvents):
        self.requested = not self.requested
      if not main or brake_disengage or any(b.pressed and b.type == cancel for b in cs.buttonEvents):
        self.requested = False
    else:
      self.requested = False  # a cancel could have been missed in the gap

    states = sm['pandaStates']
    permitted = False
    if fresh and cs.canValid and sm.all_checks(['pandaStates']) and len(states) == len(cp.safetyConfigs) == 1:
      ps, config = states[0], cp.safetyConfigs[0]
      permitted = (ps.safetyModel == config.safetyModel == 'hondaNidec' and ps.safetyParam == config.safetyParam and
                   ps.alternativeExperience == cp.alternativeExperience and ps.controlsAllowedLateral and
                   not (ps.safetyRxChecksInvalid or ps.heartbeatLost or ps.faults) and ps.faultStatus == 'none')
    if self.permitted and not permitted:
      self.requested = False  # a withdrawn grant is not a new engagement request
    self.permitted = permitted
