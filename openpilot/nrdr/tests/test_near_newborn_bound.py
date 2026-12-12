"""Near-range newborn disagreement bound (C-016; replay-shaped synthetic sequences, static tests only, not road tested).

Shaped on route 11c8fa231c0499ed|0000014c--908c27a58d seg 15-17: a young camera-object-list track at 11-22 m publishes a vLead near
0 (U11 vRel ~ -vEgo) while its own range slope plus vEgo and the vision lead say the lead is moving at 3-7 m/s. Driven through
BoschALeadPolicy.update_tracks and leads() with a minimal fake SubMaster, like test_held_vrel_slope_bound.py.
"""
import json
import math
from types import SimpleNamespace

import pytest

from openpilot.common.realtime import DT_MDL
from openpilot.nrdr.features.radar import bosch_a_lead_policy as radar_mod
from openpilot.nrdr.features.radar.bosch_a_lead_policy import (NEWBORN_DV_RATE, NEWBORN_GAP_S, NEWBORN_MARGIN, NEWBORN_T, BoschALeadPolicy)

V_EGO = 8.0
SLEW_STEP = NEWBORN_DV_RATE * DT_MDL


class KalmanParams:
  def __init__(self, dt):
    assert abs(dt - 0.05) < 1e-9
    self.A = [[1.0, dt], [0.0, 1.0]]
    self.C = [1.0, 0.0]
    self.K = [[0.1988689], [0.28555364]]


def model_lead(x, v):
  return SimpleNamespace(x=[x], y=[0.0], v=[v], a=[0.0], xStd=[1.0], yStd=[0.5], vStd=[1.0], prob=0.99)


class FakeSM:
  def __init__(self):
    self.recv_frame = {'radarTracks': 0}
    self.logMonoTime = {'radarTracks': 0}
    self.msgs = {}

  def __getitem__(self, key):
    return self.msgs[key]


class Rig:
  """One radar track at d0 whose range changes at `slope` m/s and whose U11 vRel reads about -vEgo (published vLead ~ 0.2);
  the vision lead sits at the track's range with speed `vision_v`."""
  def __init__(self, d0=15.0, slope=-3.0, vision_v=6.0, track_id=13, v_rel=-V_EGO + 0.2):
    self.policy = BoschALeadPolicy()
    self.radar = SimpleNamespace(ready=True, v_ego=V_EGO, tracks={}, kalman_params=KalmanParams(DT_MDL), v_ego_hist=[V_EGO],
                                 lead_prob_filters=[SimpleNamespace(x=0.5), SimpleNamespace(x=0.0)])
    self.sm = FakeSM()
    self.d, self.slope, self.vision_v, self.track_id, self.v_rel = d0, slope, vision_v, track_id, v_rel

  def step(self, d_rel=None, v_rel=None, vision_v=None, track_id=None):
    self.d = self.d + self.slope * DT_MDL if d_rel is None else d_rel
    v_rel = self.v_rel if v_rel is None else v_rel
    tid = self.track_id if track_id is None else track_id
    point = SimpleNamespace(trackId=tid, dRel=self.d, yRel=0.0, vRel=v_rel, deprecated=SimpleNamespace(measured=True))
    self.sm.recv_frame['radarTracks'] += 1
    lead0 = model_lead(self.d + radar_mod.RADAR_TO_CAMERA, self.vision_v if vision_v is None else vision_v)
    self.sm.msgs = {'carState': SimpleNamespace(standstill=False), 'modelV2': SimpleNamespace(leadsV3=[lead0, model_lead(300.0, V_EGO)])}
    self.policy.update_tracks(self.sm, SimpleNamespace(points=[point]), self.radar)
    return self.policy.leads(self.sm, self.radar, V_EGO)[0]

  def run(self, n, **kw):
    return [self.step(**kw) for _ in range(n)]


@pytest.fixture
def on(monkeypatch):
  monkeypatch.setattr(radar_mod, 'NEAR_NEWBORN_BOUND', True)


def v_leads(outs):
  return [o['vLead'] for o in outs]


def check_no_step(outs, base):
  prev = base
  for o in outs:
    assert o['vLead'] - prev <= SLEW_STEP + 1e-6
    prev = o['vLead']


@pytest.mark.parametrize('d0,slope,vision_v,tid', [(15.4, -3.0, 6.0, 13), (22.2, -2.5, 7.0, 47), (11.0, -5.0, 5.0, 41)])
def test_chronos_like_cases_engage_and_rise_without_a_step(on, d0, slope, vision_v, tid):
  rig = Rig(d0=d0, slope=slope, vision_v=vision_v, track_id=tid)
  outs = rig.run(36)  # 1.8 s, inside NEWBORN_T
  assert all(o['radar'] and o['present'] and o['radarTrackId'] == tid for o in outs)
  base = outs[0]['vLead']
  assert base < 1.0                       # the U11 reading: vLead near 0
  target = min(V_EGO + slope, vision_v) - NEWBORN_MARGIN
  assert outs[-1]['vLead'] == pytest.approx(target, abs=0.3)
  assert outs[-1]['vLead'] > base + 2.0
  check_no_step(outs, base)
  last = outs[-1]
  assert last['vRel'] == pytest.approx(last['vLead'] - V_EGO, abs=1e-6)
  # nothing else moves: compare to the flag-off run of the same sequence
  off = Rig(d0=d0, slope=slope, vision_v=vision_v, track_id=tid)
  radar_mod.NEAR_NEWBORN_BOUND = False
  try:
    ref = off.run(36)
  finally:
    radar_mod.NEAR_NEWBORN_BOUND = True
  for a, b in zip(outs, ref, strict=True):
    for key in ('dRel', 'yRel', 'aLeadK', 'radarTrackId', 'present', 'radar'):
      assert a[key] == b[key]


def test_waits_for_the_gap_hold_time(on):
  rig = Rig()
  outs = rig.run(30)
  # the first NEWBORN_GAP_S after the slope becomes available publishes the raw value
  first_raise = next(i for i, o in enumerate(outs) if o['vLead'] > outs[0]['vLead'] + 1e-6)
  assert first_raise * DT_MDL >= NEWBORN_GAP_S - 1e-9


def test_real_close_cut_in_braking_to_a_stop_is_not_raised(on):
  # dRel slope -8 -> speed about 0, vision slow too: slope speed < 2 and no gap
  rig = Rig(d0=12.0, slope=-V_EGO + 0.2, vision_v=0.5, v_rel=-V_EGO + 0.2)
  for o in rig.run(36):
    assert o['vLead'] < 1.0


def test_vision_slow_caps_the_raise_at_vision_minus_margin(on):
  rig = Rig(d0=20.0, slope=0.0, vision_v=3.0)   # slope speed 8, vision 3
  outs = rig.run(36)
  assert outs[-1]['vLead'] == pytest.approx(3.0 - NEWBORN_MARGIN, abs=1e-6)
  assert max(v_leads(outs)) <= 3.0 - NEWBORN_MARGIN + 1e-6


def test_never_lowers_a_published_vlead(on):
  # radar already reads a fast lead (vLead 7), slope speed 5: target below published, no change
  rig = Rig(d0=20.0, slope=-3.0, vision_v=6.0, v_rel=-1.0)
  outs = rig.run(36)
  off = Rig(d0=20.0, slope=-3.0, vision_v=6.0, v_rel=-1.0)
  radar_mod.NEAR_NEWBORN_BOUND = False
  try:
    ref = off.run(36)
  finally:
    radar_mod.NEAR_NEWBORN_BOUND = True
  for a, b in zip(outs, ref, strict=True):
    assert a['vLead'] >= b['vLead'] - 1e-9
    assert a['vLead'] == pytest.approx(b['vLead'])


def test_far_lead_is_untouched(on):
  rig = Rig(d0=55.0, slope=-3.0, vision_v=6.0)
  outs = rig.run(36)
  assert max(v_leads(outs)) < 1.0


def test_old_track_is_untouched_and_engaged_bound_slews_out(on):
  rig = Rig(d0=40.0, slope=-0.5, vision_v=6.0)
  outs = rig.run(round((NEWBORN_T + 1.0) / DT_MDL))
  engaged = [i for i, o in enumerate(outs) if o['vLead'] > 1.0]
  assert engaged, 'bound should engage while newborn'
  assert outs[-1]['vLead'] < 1.0         # slewed back out after age > NEWBORN_T
  # the decay has no step larger than the slew
  prev = outs[engaged[0]]['vLead']
  for o in outs[engaged[0]:]:
    assert abs(o['vLead'] - prev) <= SLEW_STEP + 0.3  # base KF drift allowance
    prev = o['vLead']
  # a track that is already old when it first matches is never raised
  rig2 = Rig(d0=40.0, slope=-0.5, vision_v=6.0)
  rig2.policy_ready = True
  for _ in range(round(NEWBORN_T / DT_MDL) + 4):   # age it with the vision lead absent (prob 0): no engagement possible
    rig2.radar.lead_prob_filters[0].x = 0.0
    rig2.step()
  rig2.radar.lead_prob_filters[0].x = 0.5
  assert max(v_leads(rig2.run(30))) < 1.0


def test_new_track_id_resets_state(on):
  rig = Rig(d0=18.0, slope=-3.0, vision_v=6.0, track_id=13)
  outs = rig.run(30)
  assert outs[-1]['vLead'] > 3.0
  out = rig.step(track_id=14)
  assert out['radarTrackId'] == 14 and out['vLead'] < 1.0
  assert rig.policy.near_newborn_bound.dv[0] == 0.0


def test_default_is_on():
  assert radar_mod.NEAR_NEWBORN_BOUND is True


def test_flag_false_is_byte_identical_and_never_calls_the_bound(monkeypatch):
  monkeypatch.setattr(radar_mod, 'NEAR_NEWBORN_BOUND', False)
  def sequence():
    rig = Rig()
    return rig.run(40)
  def boom(*a, **k):
    raise AssertionError('bound called with flag off')
  monkeypatch.setattr(radar_mod.NearNewbornBound, 'apply', boom)
  off = sequence()
  monkeypatch.undo()
  monkeypatch.setattr(radar_mod, 'NEAR_NEWBORN_BOUND', True)
  on_ = sequence()
  assert json.dumps(off, sort_keys=True) != json.dumps(on_, sort_keys=True)  # the sequence does engage
  assert all(not math.isnan(o['vLead']) for o in off)
  assert max(v_leads(off)) < 1.0


def test_decelerating_lead_is_not_raised(on):
  # replay 2026-12-09 (14c 1048 s, 14e 125 s / 677 s): the range-slope speed was falling; the bound must not raise a slowing lead
  rig = Rig(d0=20.0, slope=-3.0, vision_v=6.0)
  outs = []
  for _ in range(36):
    rig.slope -= 2.0 * DT_MDL   # range-slope speed falls at 2 m/s^2 (still above NEWBORN_SLOPE_V_MIN and the gap for 1.8 s)
    outs.append(rig.step())
  assert all(o['vLead'] < 1.0 for o in outs)


def test_track_2p2_s_old_still_engages(on):
  # Chronos 14c track 47 (~970 s) was 2.2 s old when it braked: inside NEWBORN_T = 2.5
  assert NEWBORN_T >= 2.2
  rig = Rig(d0=40.0, slope=-0.5, vision_v=1.0, track_id=47)
  rig.run(round(1.4 / DT_MDL))   # the slope says ~7.5 m/s but vision says ~1: target clamps to ~0.5, no real raise yet
  rig.vision_v = 7.0
  outs = rig.run(round(0.8 / DT_MDL))   # ends at 2.2 s
  assert outs[-1]['vLead'] > 2.0


def test_falling_target_releases_at_the_slew_rate(on):
  # D-042: when the target drops while engaged (vision lead slows), the correction must not step down
  rig = Rig(d0=15.4, slope=-3.0, vision_v=6.0)
  outs = rig.run(30)
  assert outs[-1]['vLead'] > 4.0
  rig.vision_v = 1.0
  after = rig.run(20)
  prev = outs[-1]['vLead']
  for o in after:
    assert prev - o['vLead'] <= SLEW_STEP + 1e-6
    prev = o['vLead']
  assert after[-1]['vLead'] < outs[-1]['vLead'] - 2.0
