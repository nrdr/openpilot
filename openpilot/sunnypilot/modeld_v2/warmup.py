#!/usr/bin/env python3
"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

import os
os.environ['GMMU'] = '0'
import multiprocessing
import time
from openpilot.common.hardware import HARDWARE
from openpilot.common.hardware.hw import Paths
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.nrdr.features.services import ModelAdmissionError, admit_selected_artifact
from openpilot.sunnypilot.modeld_v2.helpers import cache_is_fresh, is_plain_artifact, load_model, read_parts
from openpilot.sunnypilot.models.helpers import get_selected_bundle


def _selected(params):
  bundle = get_selected_bundle(params, "qcom")
  return bundle, os.path.join(Paths.model_root(), bundle.models[0].artifact.fileName) if bundle and bundle.models else ""


def _warmup(path):
  # Recheck the selection and admit its bytes in the process that loads it.
  bundle, selected = _selected(Params())
  if selected != path:
    return
  camera = (1344, 760) if HARDWARE.get_device_type() == "mici" else (1928, 1208)
  admitted = str(admit_selected_artifact(path, bundle, camera, device="QCOM"))
  if not is_plain_artifact(admitted) or "input_specs" in read_parts(admitted)[1]:  # native models are fused
    return
  load_model(admitted)
  if not cache_is_fresh(admitted):
    raise RuntimeError(f"model cache warmup failed for {admitted}")


def main():
  """
  The main entry point for offroad cache creation.
  Runs every 10 seconds and checks for a stale qcom model cache.
  """
  params, skipped, spawn = Params(), set(), multiprocessing.get_context("spawn")
  while True:
    try:
      _, path = _selected(params)
      if os.path.isfile(path) and not cache_is_fresh(path) and (attempt := (path, os.stat(path).st_mtime_ns)) not in skipped:
        (worker := spawn.Process(target=_warmup, args=(path,), daemon=True)).start()
        worker.join()
        if worker.exitcode:
          cloudlog.error(f"model cache warmup failed for {path} with exit code {worker.exitcode}")
        if not cache_is_fresh(path):
          skipped.add(attempt)
    except (ModelAdmissionError, OSError):
      cloudlog.exception("unable to check selected model for warmup")
    time.sleep(10)


if __name__ == "__main__":
  main()
