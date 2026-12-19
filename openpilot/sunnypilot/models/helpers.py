"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

import hashlib
import os
import numpy as np

from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.hardware.hw import Paths
from openpilot.selfdrive.modeld.helpers import chestnut_present

# SET ME TO THE EXACT JSON VERSION WE SET IN SUNNYPILOT_MODELS REPO
REQUIRED_JSON_VERSION = 21

CUSTOM_MODEL_PATH = Paths.model_root()
ModelManager = custom.ModelManagerSP

ACTIVE_BUNDLE_KEYS = {
  "qcom": "ModelManager_ActiveBundle",
  "chestnut": "ModelManager_ActiveBundleChestnut",
}
_LAST_VALIDATED_RAW: dict[str, tuple] = {}


def _compute_hash(file_path: str) -> str | None:
  from openpilot.common.file_chunker import open_file_chunked
  try:
    with open_file_chunked(file_path) as file:
      return hashlib.file_digest(file, "sha256").hexdigest().lower()
  except (OSError, ValueError):
    return None


async def verify_file(file_path: str, expected_hash: str) -> bool:
  file_hash = _compute_hash(file_path)
  return file_hash == expected_hash.lower() if file_hash else False


def _verify_file(file_path: str, expected_hash: str) -> bool:
  file_hash = _compute_hash(file_path)
  return file_hash == expected_hash.lower() if file_hash else False


def is_bundle_version_compatible(bundle: dict) -> bool:
  """Accept supported selector fields; artifact execution has separate ABI checks."""
  # Versions 19 and 20 use the same selector fields. Compiler ABI is a
  # separate admission check; preserving selection must not mean trusting its JIT.
  return bundle.get("minimumSelectorVersion", 0) in (19, 20, REQUIRED_JSON_VERSION)


def _bundle_artifacts(bundle: custom.ModelManagerSP.ModelBundle) -> list[tuple[str, str]]:
  from openpilot.common.file_chunker import get_chunk_name
  artifacts = []
  for model in bundle.models:
    artifact = model.artifact
    if artifact.fileName:
      artifacts.append((artifact.fileName, artifact.downloadUri.sha256))
      artifacts.extend((get_chunk_name(artifact.fileName, i, len(artifact.chunks)), chunk.sha256)
                       for i, chunk in enumerate(artifact.chunks))
  return artifacts


def _local_artifact_state(bundle) -> tuple:
  # Recheck replacements and repairs without hashing an entire model every tick.
  from openpilot.common.file_chunker import get_manifest_path
  root = Paths.model_root()
  paths = [os.path.join(root, name) for name, _ in _bundle_artifacts(bundle)]
  paths.extend(get_manifest_path(os.path.join(root, m.artifact.fileName)) for m in bundle.models if m.artifact.chunks)
  state = []
  for path in paths:
    try:
      st = os.stat(path)
      state.append((st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
    except OSError:
      state.append(None)
  return tuple(state)


def _matching_bundle(active_bundle, available_bundles):
  for bundle in available_bundles:
    if active_bundle.ref and bundle.ref:
      if active_bundle.ref == bundle.ref:
        return bundle
    elif active_bundle.internalName == bundle.internalName:
      return bundle
  return None


def _bundle_is_valid_locally(bundle: custom.ModelManagerSP.ModelBundle) -> bool:
  model_root = Paths.model_root()
  return all(_verify_file(os.path.join(model_root, file_name), expected_hash)
             for file_name, expected_hash in _bundle_artifacts(bundle))


def _bundle_needs_reset(active_bundle: custom.ModelManagerSP.ModelBundle, available_bundles: list[custom.ModelManagerSP.ModelBundle] | None) -> bool:
  if active_bundle is None:
    return False

  if available_bundles is not None:
    matching_bundle = _matching_bundle(active_bundle, available_bundles)
    if matching_bundle is None:
      return True
    if active_bundle.minimumSelectorVersion != matching_bundle.minimumSelectorVersion:
      return True
    if active_bundle.runner != matching_bundle.runner:
      return True
    # Automatic repairs use private content-addressed names, but exactly the
    # catalog's bytes. Filename equality is not model/compiler identity.
    from openpilot.nrdr.features.services.model_manager import _artifact_identity
    if active_bundle.tinygradRef != matching_bundle.tinygradRef or _artifact_identity(active_bundle) != _artifact_identity(matching_bundle):
      return True

  return not _bundle_is_valid_locally(active_bundle)


def _parse_active_bundle(raw_bundle) -> "custom.ModelManagerSP.ModelBundle | None":
  try:
    if isinstance(raw_bundle, dict) and raw_bundle and is_bundle_version_compatible(raw_bundle):
      return custom.ModelManagerSP.ModelBundle(**raw_bundle)
  except Exception:
    pass
  return None


def get_selected_bundle(params: Params | None = None, source: str = "qcom") -> "custom.ModelManagerSP.ModelBundle | None":
  params = params or Params()
  raw = params.get(ACTIVE_BUNDLE_KEYS[source])
  bundle = _parse_active_bundle(raw)
  if raw and bundle is None:
    from openpilot.nrdr.features.services import ModelAdmissionError
    raise ModelAdmissionError(f"Saved {source} model selection is unsupported or malformed; preference retained, no default substituted")
  return bundle


def get_active_source(chestnut: bool | None = None, chestnut_active: bool | None = None,
                      chestnut_loading: bool | None = None, offroad: bool | None = None) -> str:
  if chestnut is None:
    chestnut = chestnut_present()
  state_valid = chestnut_active is not None or chestnut_loading is not None or offroad is not None
  big_active = chestnut and (not state_valid or chestnut_active or chestnut_loading or offroad)
  return "chestnut" if big_active else "qcom"


def get_active_bundle(params: Params | None = None, *, chestnut: bool | None = None) -> "custom.ModelManagerSP.ModelBundle | None":
  # no cross-slot fallback: an empty active slot means the hardware default, which
  # only stock modeld can run - modeld_v2 requires a real bundle
  params = params or Params()
  return get_selected_bundle(params, get_active_source(chestnut=chestnut))


def resolve_bundle_by_ref(
  ref: str, source_bundles: dict[str, list[custom.ModelManagerSP.ModelBundle]],
) -> "tuple[custom.ModelManagerSP.ModelBundle, str] | None":
  for source, bundles in source_bundles.items():
    for bundle in bundles:
      if bundle.ref == ref:
        return bundle, source
  return None


def _validate_active_bundle(params: Params, source: str, available_bundles: list[custom.ModelManagerSP.ModelBundle] | None = None) -> None:
  key = ACTIVE_BUNDLE_KEYS[source]
  raw_bundle = params.get(key)
  if not raw_bundle:
    _LAST_VALIDATED_RAW.pop(key, None)
    return

  active_bundle = _parse_active_bundle(raw_bundle)
  matching = _matching_bundle(active_bundle, available_bundles) if active_bundle and available_bundles else None
  # Unavailable catalog, missing entry and a changed entry are distinct. Cache
  # failed checks too; this is diagnostic only, never model execution admission.
  state = (raw_bundle, available_bundles is not None, matching.to_dict() if matching else None,
           _local_artifact_state(active_bundle) if active_bundle else None)
  if _LAST_VALIDATED_RAW.get(key) == state:
    return
  if active_bundle is None or _bundle_needs_reset(active_bundle, available_bundles):
    cloudlog.error(f"Active model bundle for {source} needs repair/migration; selection retained, not reset to default")
  _LAST_VALIDATED_RAW[key] = state


def validate_active_bundles(params: Params, source_bundles: dict[str, list[custom.ModelManagerSP.ModelBundle]]) -> None:
  # an empty list means the fetch failed, not that the catalog dropped the bundle
  for source, bundles in source_bundles.items():
    _validate_active_bundle(params, source, bundles or None)
  get_active_model_runner(params, force_check=True)


def get_active_model_runner(params: Params | None = None, force_check: bool = False) -> int:
  params = params or Params()
  cached_runner_type = params.get("ModelRunnerTypeCache")
  # The runner cache is derived state, never authority over a saved selection.
  # Re-evaluate here (manager/UI only) so an old stock cache cannot bypass ABI admission.
  runner_type = custom.ModelManagerSP.Runner.stock
  if active_bundle := get_active_bundle(params):
    runner_type = active_bundle.runner.raw

  if cached_runner_type != runner_type:
    params.put("ModelRunnerTypeCache", int(runner_type), block=True)

  return runner_type


def _get_model():
  if bundle := get_active_bundle():
    drive_model = next(model for model in bundle.models if model.type == ModelManager.Model.Type.supercombo)
    return drive_model
  return None


# The following method(s) are modeld helper methods
def plan_x_idxs_helper(constants, plan, model_output) -> list[float]:
  # times at X_IDXS according to plan.
  LINE_T_IDXS = [np.nan] * constants.IDX_N
  LINE_T_IDXS[0] = 0.0
  plan_x = model_output['plan'][0, :, plan.POSITION][:, 0].tolist()
  for xidx in range(1, constants.IDX_N):
    tidx = 0
    # increment tidx until we find an element that's further away than the current xidx
    while tidx < constants.IDX_N - 1 and plan_x[tidx + 1] < constants.X_IDXS[xidx]:
      tidx += 1
    if tidx == constants.IDX_N - 1:
      # if the plan doesn't extend far enough, set plan_t to the max value (10s), then break
      LINE_T_IDXS[xidx] = constants.T_IDXS[constants.IDX_N - 1]
      break
    # interpolate to find `t` for the current xidx
    current_x_val = plan_x[tidx]
    next_x_val = plan_x[tidx + 1]
    p = (constants.X_IDXS[xidx] - current_x_val) / (next_x_val - current_x_val) if abs(
      next_x_val - current_x_val) > 1e-9 else float('nan')
    LINE_T_IDXS[xidx] = p * constants.T_IDXS[tidx + 1] + (1 - p) * constants.T_IDXS[tidx]
  return LINE_T_IDXS
