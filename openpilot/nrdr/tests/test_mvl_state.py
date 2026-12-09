"""MVL persistence remains bounded, host-owned, and off the control thread."""
import os

import pytest

from openpilot.nrdr.car.mvl_state import MVL_STATE_KEYS, MvlStateStore


class MemoryParams(dict):
  """Dict of raw values plus real files for the unsynced write path."""

  def __init__(self, directory, **values):
    super().__init__(values)
    self.directory = directory
    self.writes = []
    self.fail = False

  def check_key(self, key):
    return key

  def get_param_path(self, key):
    if self.fail:
      return os.path.join(self.directory, "missing-dir", key)
    self.writes.append(key)
    return os.path.join(self.directory, key)

  def get(self, key, return_default=False):
    try:
      with open(os.path.join(self.directory, key)) as f:
        return f.read()
    except FileNotFoundError:
      return self.get_default(key)

  def get_default(self, key):
    return dict.get(self, key)


@pytest.fixture
def params(tmp_path):
  return MemoryParams(str(tmp_path))


def test_only_known_domain_keys_can_cross_the_boundary(params):
  store = MvlStateStore(params, start_worker=False)
  with pytest.raises(ValueError):
    store.load("ExperimentalMode", 0)
  with pytest.raises(ValueError):
    store.put_many({"ExperimentalMode": 1})
  assert not params.writes


@pytest.mark.parametrize("raw", [None, b"invalid", float("nan"), float("inf")])
def test_invalid_load_uses_default(raw, tmp_path):
  store = MvlStateStore(MemoryParams(str(tmp_path), HondaGasFactorParams=raw), start_worker=False)
  assert store.load("gas_factor", 1.0) == 1.0


def test_coalesces_without_writes_until_flushed_and_skips_unchanged(params):
  store = MvlStateStore(params, start_worker=False)
  for value in range(100):
    store.put_many({key: value for key in MVL_STATE_KEYS})
  assert len(store._pending) == len(MVL_STATE_KEYS)
  assert not params.writes
  assert store.flush_one()
  assert len(params.writes) == 1
  assert float(params.get(params.writes[0])) == 99.0
  while store.flush_one():
    pass
  assert len(params.writes) == len(MVL_STATE_KEYS)
  store.put_many({key: 99 for key in MVL_STATE_KEYS})
  assert not store.flush_one()
  assert len(params.writes) == len(MVL_STATE_KEYS)


def test_failed_write_retries_latest_snapshot_and_nonfinite_is_ignored(params):
  store = MvlStateStore(params, start_worker=False)
  store.put_many({"gas_factor": 2, "wind_factor": float("nan")})
  params.fail = True
  assert store.flush_one()
  store.put_many({"gas_factor": 3})
  params.fail = False
  assert store.flush_one()
  assert params.writes == ["HondaGasFactorParams"]
  assert float(params.get("HondaGasFactorParams")) == 3.0
  assert not store.flush_one()


def test_flush_does_not_fsync(params, monkeypatch):
  def no_fsync(fd):
    raise AssertionError("fsync must not be called")

  monkeypatch.setattr(os, "fsync", no_fsync)
  store = MvlStateStore(params, start_worker=False)
  store.put_many({"gas_factor": 1.25})
  assert store.flush_one()
  assert float(params.get("HondaGasFactorParams")) == 1.25
  assert not store._pending


def test_failed_replace_leaves_no_temp_file_and_value_is_retried(params, monkeypatch, tmp_path):
  real_replace = os.replace
  calls = []

  def failing_replace(src, dst):
    calls.append(src)
    raise OSError("test replace failure")

  monkeypatch.setattr(os, "replace", failing_replace)
  store = MvlStateStore(params, start_worker=False)
  store.put_many({"gas_factor": 2.0})
  assert store.flush_one()
  assert calls
  assert os.listdir(tmp_path) == []
  assert store._pending == {"gas_factor": 2.0}
  assert store._written == {}

  monkeypatch.setattr(os, "replace", real_replace)
  assert store.flush_one()
  assert float(params.get("HondaGasFactorParams")) == 2.0
  assert os.listdir(tmp_path) == ["HondaGasFactorParams"]
  assert not store.flush_one()
