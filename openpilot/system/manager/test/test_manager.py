#!/usr/bin/env python3

import os
import unittest
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.common.params import ParamKeyFlag, Params
from openpilot.common.version import terms_version, terms_version_sp, training_version, sunnylink_consent_version
import openpilot.system.manager.manager as manager
from openpilot.system.manager.process_config import managed_processes, procs
from openpilot.common.hardware import HARDWARE
from openpilot.nrdr.params import BOOL_DEFAULTS, VALUE_DEFAULTS

os.environ['FAKEUPLOAD'] = "1"


class TestManager(OpenpilotTestCase):
  def setup_method(self):
    HARDWARE.set_power_save(False)

    # ensure clean CarParams
    params = Params()
    params.clear_all()

  def teardown_method(self):
    manager.manager_cleanup()

  def test_duplicate_procs(self):
    assert len(procs) == len(managed_processes), "Duplicate process names"

  def test_offroad_transition_clears_vehicle_handshake_not_saved_state(self):
    params = Params()
    handshake = ("ControlsReady", "FirmwareQueryDone", "ObdMultiplexingEnabled", "ObdMultiplexingChanged")
    for key in handshake:
      params.put_bool(key, True, block=True)
    params.put("HondaGasFactorParams", 1.25, block=True)
    params.put("ModelManager_ActiveBundle", {"ref": "selected"}, block=True)

    params.clear_all(ParamKeyFlag.CLEAR_ON_OFFROAD_TRANSITION)

    for key in handshake:
      assert params.get(key) is None, key
    assert params.get("HondaGasFactorParams") == 1.25
    assert params.get("ModelManager_ActiveBundle") == {"ref": "selected"}

  def test_set_params_with_default_value(self):
    params = Params()
    params.clear_all()

    with mock.patch.dict(os.environ, PREPAREONLY="1"), mock.patch.object(manager, "run_migration"):
      manager.main()
    nrdr_defaults = {**BOOL_DEFAULTS, **VALUE_DEFAULTS}
    nrdr_defaults.update({
      "EnforceTorqueControl": False,
      "NeuralNetworkLateralControl": False,
      "HasAcceptedTerms": terms_version,
      "HasAcceptedTermsSP": terms_version_sp,
      "CompletedTrainingVersion": training_version,
      "CompletedSunnylinkConsentVersion": sunnylink_consent_version,
      "SunnylinkEnabled": True,
    })
    for k in params.all_keys():
      default_value = params.get_default_value(k)
      expected_value = nrdr_defaults.get(k.decode("utf-8"), default_value)
      if expected_value is not None:
        assert params.get(k) == expected_value
    assert params.get("OpenpilotEnabledToggle")
    assert params.get("RouteCount") == 0


if __name__ == "__main__":
  unittest.main()
