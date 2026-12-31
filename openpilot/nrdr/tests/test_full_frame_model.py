"""Full-frame catalog, fused transforms and live context, without device output."""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from openpilot.nrdr.features.services import model_artifacts
from openpilot.sunnypilot.modeld_v2 import frame_fusion
from openpilot.sunnypilot.modeld_v2.speed_limit_input import SpeedLimitInput, pack_road_context


@pytest.mark.parametrize("camera", [(1344, 760), (1928, 1208)])
def test_full_frame_selection_and_pins(camera, monkeypatch):
  entry = next(b for b in model_artifacts.qcom_experiments(camera) if b["short_name"] == "ALKV1.2")
  assert entry["tinygrad_ref"] in model_artifacts.PLAIN_ARTIFACT_REFS
  assert entry["models"][0]["artifact"]["download_uri"]["sha256"] == "0c2f778dab1c44f2fc927b4bbf1265e4d180efe05bfa3b097789052b27f9ee8c"
  assert not model_artifacts.qcom_experiments((1, 1))
  monkeypatch.setattr(frame_fusion, "frame_part", lambda warp, parts, extras, light: (warp, light))
  select = frame_fusion.fused_with_warp(*camera, False)
  extras = {"input_specs": {"new_img": (), "light_img": ()}, "metadata": {"metadata": {"view": "foveated"}}}
  warp, light = select({}, extras)
  assert "driving_foveatedwarp_" in warp and "driving_lightwarp_" in light
  with pytest.raises(model_artifacts.ModelAdmissionError):
    frame_fusion.fused_with_warp(*camera, True)({}, extras)
  extras["metadata"]["metadata"].clear()
  assert "driving_warp_" in select({}, extras)[0]


def test_experiment_rejects_mismatched_metadata(tmp_path):
  entry = next(b for b in model_artifacts.qcom_experiments((1344, 760)) if b["short_name"] == "ALKV1.2")
  digest = entry["models"][0]["artifact"]["download_uri"]["sha256"]
  model = NS(models=[NS(artifact=NS(downloadUri=NS(sha256=digest)))], ref=entry["ref"],
             internalName=entry["short_name"], tinygradRef=entry["tinygrad_ref"])
  with pytest.raises(model_artifacts.ModelAdmissionError):
    model_artifacts.admit_selected_artifact(tmp_path / "absent", model, (1344, 760), device="AMD")
  model.ref = "wrong"
  with pytest.raises(model_artifacts.ModelAdmissionError):
    model_artifacts.admit_selected_artifact(tmp_path / "absent", model, (1344, 760), device="QCOM")


def test_context_is_sorted_finite_and_bounded():
  d = [150., -1., 12., 8., 11., 5.] + [90.] * 38
  v = [0.] * len(d)
  v[4] = np.nan
  result = pack_road_context([24.], [d], [[0., 0., 1., 0., 0., 15.] + [0.] * 38], [v], [[np.nan] * len(d)])
  assert result.shape == (1, 162)
  np.testing.assert_allclose(result[0, :12], [.8, 1, .08, 0, 0, 0, 1, .12, .1, 0, 0, 1])
  assert np.all(np.isfinite(result))
  assert result[0, 6::5].sum() == 32


def test_stale_road_context_is_cleared():
  class Messages(dict):
    alive = {"radarTracks": True, "longitudinalPlanSP": True}
    valid = alive.copy()

    @property
    def data(self):
      return self

  sm = Messages(longitudinalPlanSP=NS(speedLimit=NS(resolver=NS(speedLimit=15., speedLimitValid=True))),
                radarTracks=NS(points=[NS(dRel=30., yRel=1., vRel=-3., deprecated=NS(aRel=0.))]))
  context = SpeedLimitInput(162)
  np.testing.assert_allclose(context.update(sm)[0, :7], [.5, 1., .3, .1, -.1, 0., 1.])
  assert SpeedLimitInput(1).update(sm)[0] == 15.
  sm.alive["radarTracks"] = sm.valid["longitudinalPlanSP"] = False
  assert not context.update(sm).any()
  assert not SpeedLimitInput(1).update(sm).any()
