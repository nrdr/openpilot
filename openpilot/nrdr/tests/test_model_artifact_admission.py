"""Artifact admission tests never execute a pickle or change device preferences."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from openpilot.nrdr.features.services import model_artifacts as admission
from openpilot.nrdr.tools import model_rebuild


@pytest.fixture
def runtime(monkeypatch):
  manifest = {'precompiled': {}, 'legacy_rebuilds': {}}
  monkeypatch.setattr(admission, 'runtime_provenance', lambda: manifest)
  monkeypatch.setattr(model_rebuild, 'runtime_provenance', lambda: manifest)
  return manifest


def bundle(path, compiler_ref=''):
  return NS(models=[NS(artifact=NS(downloadUri=NS(sha256=admission.artifact_sha256(path))))], tinygradRef=compiler_ref,
            ref='model-source-ref', internalName='PMV2', displayName='Selected Pop')


def test_local_trial_picker_and_runner_pin_the_same_bytes_and_camera(tmp_path, runtime, monkeypatch):
  trial = json.loads(admission._MANIFEST.read_text())['local_trials'][0]
  entry = trial['catalog_bundle']
  artifact = entry['models'][0]['artifact']
  assert artifact['download_uri']['url'] == '' and entry['short_name'] == entry['ref'] == 'spz_polaris_vega'
  path = tmp_path / artifact['file_name']
  payload = b'test trial'
  artifact['download_uri']['sha256'] = hashlib.sha256(payload).hexdigest()
  runtime['local_trials'] = [trial]
  manifest = tmp_path / 'manifest.json'
  manifest.write_text(json.dumps(runtime))
  monkeypatch.setattr(admission, '_MANIFEST', manifest)
  camera = (1344, 760)
  assert admission.verified_rebuild_bundles(tmp_path, camera) == []
  path.write_bytes(payload)
  # An exact old trial is still the wrong tinygrad ABI. Never relabel the real pin.
  if entry['tinygrad_ref'] != admission.TINYGRAD_RUNTIME_REF:
    assert admission.verified_rebuild_bundles(tmp_path, camera) == []
    stale = bundle(path, compiler_ref=entry['tinygrad_ref'])
    stale.ref = stale.internalName = entry['ref']
    with pytest.raises(admission.ModelAdmissionError):
      admission.admit_selected_artifact(path, stale, camera, device='QCOM')
  entry['tinygrad_ref'] = admission.TINYGRAD_RUNTIME_REF
  manifest.write_text(json.dumps(runtime))
  assert admission.verified_rebuild_bundles(tmp_path, camera) == [entry]
  assert admission.verified_rebuild_bundles(tmp_path, (1928, 1208)) == []
  selected = bundle(path, compiler_ref=entry['tinygrad_ref'])
  selected.ref = selected.internalName = entry['ref']
  assert admission.admit_selected_artifact(path, selected, camera, device='QCOM') == path
  for cam, dev in ((camera, 'AMD'), ((1928, 1208), 'QCOM')):
    with pytest.raises(admission.ModelAdmissionError):
      admission.admit_selected_artifact(path, selected, cam, device=dev)
  selected.ref = 'other'
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, selected, camera, device='QCOM')
  selected.ref = entry['ref']
  path.write_bytes(b'different bytes')
  assert admission.verified_rebuild_bundles(tmp_path, camera) == []
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, selected, camera, device='QCOM')


def test_preset_shares_only_the_pinned_scarab_weights(tmp_path, runtime):
  camera = (1344, 760)
  entry = next(b for b in admission.qcom_experiments(camera) if b['short_name'] == 'Aragonos v2')
  artifact = entry['models'][0]['artifact']
  assert artifact['download_uri']['sha256'] == 'b9a78e49046ce54f296c515de7f1d8566e8dcb38ced271a2b1d7ea9276c48553'
  path = tmp_path / artifact['file_name']
  path.write_bytes(b'SPTGPLN1test')
  artifact['download_uri']['sha256'] = admission.artifact_sha256(path)
  runtime['qcom_experiments'] = [entry]
  selected = bundle(path, entry['tinygrad_ref'])
  selected.ref, selected.internalName = entry['base_ref'], entry['base_short_name']
  assert admission.admit_selected_artifact(path, selected, camera, device='QCOM') == path
  selected.ref = entry['ref']
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, selected, camera, device='QCOM')
  selected.internalName = entry['short_name']
  assert admission.admit_selected_artifact(path, selected, camera, device='QCOM') == path
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, selected, camera, device='AMD')
  path.write_bytes(b'SPTGPLN1changed')
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, selected, camera, device='QCOM')


def test_unknown_default_pkl_is_not_unpickled(tmp_path, runtime):
  path = tmp_path / 'driving.pkl'
  path.write_bytes(b'old ABI')
  with pytest.raises(admission.ModelAdmissionError, match='Rebuild required'):
    admission.admit_default_artifact(path)
  admission.write_artifact_record(path, source_sha256='source')
  assert admission.admit_default_artifact(path) == path
  path.write_bytes(b'changed model')
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_default_artifact(path)


def test_pinned_precompiled_hash_cannot_admit_pointer_or_different_contents(tmp_path, runtime):
  path = tmp_path / 'big_driving_tinygrad.pkl'
  path.write_bytes(b'pinned upstream model')
  runtime['precompiled'][path.name] = admission.artifact_sha256(path)
  assert admission.admit_default_artifact(path) == path
  path.write_bytes(b'version https://git-lfs.github.com/spec/v1')
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_default_artifact(path)


def test_stock_and_fused_warps_cannot_share_pins_or_use_compiler_sidecars(tmp_path, runtime):
  stock = tmp_path / 'big_driving_warp_1344x760_tinygrad.pkl'
  fused = tmp_path / 'modeld_v2' / 'models' / stock.name
  fused.parent.mkdir(parents=True)
  stock.write_bytes(b'stock')
  fused.write_bytes(b'fused')
  runtime['precompiled'][stock.name] = admission.artifact_sha256(stock)
  runtime['portable_warps'] = {fused.name: admission.artifact_sha256(fused)}
  assert admission.admit_default_artifact(stock) == stock
  assert admission.admit_default_artifact(fused) == fused
  for path, payload in ((stock, b'fused'), (fused, b'stock')):
    path.write_bytes(payload)
    admission.write_artifact_record(path, camera=(1344, 760))
    with pytest.raises(admission.ModelAdmissionError):
      admission.admit_default_artifact(path)


def test_compiled_warp_requires_matching_camera_stamp(tmp_path, runtime):
  path = tmp_path / 'driving_warp_1344x760_tinygrad.pkl'
  path.write_bytes(b'compiled warp')
  admission.write_artifact_record(path, camera=(1928, 1208))
  with pytest.raises(admission.ModelAdmissionError, match='Warp camera mismatch'):
    admission.admit_default_artifact(path)
  admission.write_artifact_record(path, camera=(1344, 760))
  assert admission.admit_default_artifact(path) == path


def test_model_ref_is_never_assumed_to_be_compiler_ref(tmp_path, runtime):
  path = tmp_path / 'selected.pkl'
  path.write_bytes(b'legacy')
  selection = bundle(path)
  selection.ref = admission.TINYGRAD_RUNTIME_REF
  with pytest.raises(admission.ModelAdmissionError, match='No default was substituted'):
    admission.admit_selected_artifact(path, selection, (1344, 760))
  assert selection.internalName == 'PMV2'
  selection.tinygradRef = admission.TINYGRAD_RUNTIME_REF
  assert admission.admit_selected_artifact(path, selection, (1344, 760)) == path


def test_portable_admission_requires_catalog_hash_and_preserves_verified_rebuild(tmp_path, runtime):
  path = tmp_path / 'portable.pkl'
  path.write_bytes(b'SPTGPLN1test payload')
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, bundle(path, 'unknown-compiler'), (1344, 760))
  selected = bundle(path, next(iter(admission.PLAIN_ARTIFACT_REFS)))
  assert admission.admit_selected_artifact(path, selected, (1344, 760)) == path
  selected.models[0].artifact.downloadUri.sha256 = '0' * 64
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, selected, (1344, 760))
  selected = bundle(path)
  compiled = tmp_path / 'cheddar-rebuild.pkl'
  compiled.write_bytes(b'known working Cheddar')
  record = {'source_artifact_sha256': admission.artifact_sha256(path), 'model_ref': selected.ref,
            'model_name': selected.internalName, 'verified': True, 'camera': [1344, 760], 'artifact': compiled.name,
            'tinygrad_ref': admission.TINYGRAD_RUNTIME_REF, 'artifact_sha256': admission.artifact_sha256(compiled), 'abi': admission.ARTIFACT_ABI}
  Path(str(path) + '.nrdr-migration.json').write_text(json.dumps(record))
  assert admission.admit_selected_artifact(path, selected, (1344, 760)) == compiled


@pytest.mark.parametrize('change', ['camera', 'sha', 'source', 'verified', 'abi', 'path', 'model', 'compiler'])
def test_migration_requires_every_identity_and_validation_gate(tmp_path, runtime, change):
  path = tmp_path / 'selected.pkl'
  path.write_bytes(b'original selection')
  selected = bundle(path)
  compiled = tmp_path / 'compiled.pkl'
  compiled.write_bytes(b'new compiled model')
  record = {'source_artifact_sha256': selected.models[0].artifact.downloadUri.sha256, 'model_ref': selected.ref,
                'model_name': selected.internalName, 'verified': True, 'camera': [1344, 760], 'artifact': compiled.name,
                'tinygrad_ref': admission.TINYGRAD_RUNTIME_REF, 'artifact_sha256': admission.artifact_sha256(compiled), 'abi': admission.ARTIFACT_ABI}
  stamp = Path(str(path) + '.nrdr-migration.json')
  stamp.write_text(json.dumps(record))
  assert admission.admit_selected_artifact(path, selected, (1344, 760)) == compiled
  key, value = {'camera': ('camera', [1928, 1208]), 'sha': ('artifact_sha256', 'wrong'),
                'source': ('source_artifact_sha256', 'wrong'), 'verified': ('verified', False), 'abi': ('abi', 'old'),
                'path': ('artifact', '../escape.pkl'), 'model': ('model_name', 'default'), 'compiler': ('tinygrad_ref', 'old')}[change]
  record[key] = value
  stamp.write_text(json.dumps(record))
  with pytest.raises(admission.ModelAdmissionError):
    admission.admit_selected_artifact(path, selected, (1344, 760))


def test_atomic_failed_compile_keeps_existing_model_and_stamp(tmp_path, runtime, monkeypatch):
  from openpilot.nrdr.tools import model_compile
  path, source = tmp_path / 'existing.pkl', tmp_path / 'model.onnx'
  path.write_bytes(b'working previous compile')
  source.write_bytes(b'onnx weights')
  stamp = Path(str(path) + '.nrdr-abi.json')
  stamp.write_bytes(b'previous stamp')
  monkeypatch.setattr(model_compile, 'runtime_provenance', lambda: runtime)
  monkeypatch.setattr('sys.argv', ['compile', 'onnx', '--onnx', str(source), '--output', str(path)])
  def fail(*_args, **_kwargs):
    raise RuntimeError('compiler failed')
  monkeypatch.setattr(model_compile.subprocess, 'run', fail)
  with pytest.raises(RuntimeError, match='compiler failed'):
    model_compile.main()
  assert path.read_bytes() == b'working previous compile'
  assert stamp.read_bytes() == b'previous stamp'


def test_pop_recipe_pins_exact_sources_and_preserves_selection(tmp_path, runtime):
  path = tmp_path / 'pop.pkl'
  path.write_bytes(b'selected source')
  digest = hashlib.sha256(path.read_bytes()).hexdigest()
  selection = {'ref': 'source-ref', 'internalName': 'PMV2', 'index': 59, 'overrides': [{'key': 'long', 'value': '.3'}],
                   'models': [{'artifact': {'downloadUri': {'sha256': digest}}}]}
  original = json.dumps(selection, sort_keys=True)
  runtime['legacy_rebuilds'][digest] = {'model_ref': 'source-ref', 'model_name': 'PMV2'}
  assert model_rebuild.rebuild_recipe(selection, path)[0] == digest
  assert json.dumps(selection, sort_keys=True) == original
  selection['internalName'] = 'another model'
  with pytest.raises(admission.ModelAdmissionError):
    model_rebuild.rebuild_recipe(selection, path)


def test_committed_runtime_manifest_matches_the_checked_out_source():
  root = Path(__file__).resolve().parents[3] / 'tinygrad_repo'
  if not (root / 'tinygrad/engine/jit.py').exists():
    pytest.skip('Native source bundle must include tinygrad source')
  manifest = admission.runtime_provenance()
  assert manifest['abi'] == admission.ARTIFACT_ABI
  assert manifest['tinygrad_ref'] == admission.TINYGRAD_RUNTIME_REF
  for name, digest in manifest['tinygrad_files'].items():
    assert hashlib.sha256((root / name).read_bytes().replace(b'\r\n', b'\n')).hexdigest() == digest


@pytest.mark.parametrize('change', [None, 'unverified', 'camera', 'runtime', 'device', 'missing', 'model', 'source'])
def test_local_catalog_only_lists_verified_rebuilds_for_this_camera(tmp_path, monkeypatch, change):
  original = tmp_path / 'original.pkl'
  original.write_bytes(b'upstream artifact')
  compiled = tmp_path / 'compiled.pkl'
  compiled.write_bytes(b'local native model')
  selected = {'ref': 'cheddar-ref', 'short_name': 'CHEDDAR', 'models': [{'artifact': {'file_name': original.name}}]}
  manifest = tmp_path / 'manifest.json'
  manifest.write_text(json.dumps({'legacy_rebuilds': {'source-hash': {'catalog_bundle': selected}}}))
  monkeypatch.setattr(admission, '_MANIFEST', manifest)
  record = {'verified': True, 'abi': admission.ARTIFACT_ABI, 'tinygrad_ref': admission.TINYGRAD_RUNTIME_REF,
            'camera': [1344, 760], 'model_ref': selected['ref'], 'model_name': selected['short_name'],
            'source_artifact_sha256': 'source-hash', 'artifact': compiled.name, 'device': 'QCOM'}
  if change:
    key, value = {'unverified': ('verified', False), 'camera': ('camera', [1928, 1208]), 'runtime': ('tinygrad_ref', 'old'),
                  'device': ('device', 'CPU:LLVM'), 'missing': ('artifact', 'missing.pkl'),
                  'model': ('model_ref', 'other'), 'source': ('source_artifact_sha256', 'other')}[change]
    record[key] = value
  model_rebuild.write_record(model_rebuild.record_path(original), record)
  assert admission.verified_rebuild_bundles(tmp_path, (1344, 760)) == ([] if change else [selected])


@pytest.mark.parametrize('kind', ['native_onnx', 'vision_policy'])
def test_rebuild_uses_existing_native_or_legacy_compiler(tmp_path, runtime, monkeypatch, kind):
  original = tmp_path / 'original.pkl'
  original.write_bytes(b'upstream artifact')
  selected = {'ref': 'model-ref', 'internalName': 'test', 'models': [{'artifact': {
    'downloadUri': {'sha256': admission.artifact_sha256(original)}}}]}
  source = tmp_path / 'cheddar.onnx'
  source.write_bytes(b'original weights')
  recipe = {'model_ref': selected['ref'], 'model_name': selected['internalName'], 'model_type': kind,
            'model_file': source.name, 'model_size': [512, 256], 'frame_skip': None,
            'source_models': {source.name: {'sha256': admission.artifact_sha256(source), 'size': source.stat().st_size}}}
  if kind == 'native_onnx':
    recipe['compiler_env'] = {'IMAGE': '2', 'FLOAT16': '1'}
  runtime['legacy_rebuilds'][admission.artifact_sha256(original)] = recipe
  monkeypatch.setenv('DEV', 'QCOM')
  calls = []
  def compile_model(command, **kwargs):
    calls.append((command, kwargs))
    output = command[4] if kind == 'native_onnx' else command[command.index('--output') + 1]
    Path(output).write_bytes(b'compiled model')
  monkeypatch.setattr(model_rebuild.subprocess, 'run', compile_model)
  record = model_rebuild.build(selected, original, tmp_path, (1344, 760))
  command, options = calls[0]
  assert record['verified'] is False and record['model_ref'] == selected['ref']
  assert original.read_bytes() == b'upstream artifact'
  if kind == 'native_onnx':
    assert command[2] == 'openpilot.sunnypilot.modeld_v2.compile_modeld_v2'
    assert command[3] == str(source.resolve())
    assert command[command.index('--device-input') + 1] == '*'
    assert '--out-of-band' not in command and options['env']['IMAGE'] == '2' and options['env']['FLOAT16'] == '1'
  else:
    assert command[2] == 'openpilot.sunnypilot.modeld_v2.compile_modeld'
    assert '--vision-onnx' in command and '--policy-onnx' in command
