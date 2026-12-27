"""Tests for the paper benchmark machinery: split integrity, stored predictions, ensemble derivation."""
import numpy as np
import pytest

from fuelco2 import benchmark as B


def _ids(n_veh=12, trips_per=3, rows=40):
    veh, trip = [], []
    for v in range(n_veh):
        for t in range(trips_per):
            veh += [f"v{v}"] * rows
            trip += [f"v{v}_t{t}"] * rows
    return np.array(trip), np.array(veh)


@pytest.mark.parametrize("protocol", ["P2", "P3"])
def test_grouped_protocols_never_share_a_group_and_cover_every_row_once(protocol):
    trip, veh = _ids()
    key = trip if protocol == "P2" else veh
    folds = B.make_folds(protocol, trip, veh, repeat=0)
    assert len(folds) == B.PROTOCOLS[protocol][1]
    seen = np.concatenate([te for _, te in folds])
    assert sorted(seen.tolist()) == list(range(len(trip)))           # each row tested exactly once
    for tr, te in folds:
        assert not set(key[tr]) & set(key[te])                       # no leakage of the grouping unit
        assert len(set(tr) & set(te)) == 0


def test_p3_also_keeps_trips_apart():
    trip, veh = _ids()
    for tr, te in B.make_folds("P3", trip, veh, repeat=1):
        assert not set(trip[tr]) & set(trip[te])


def test_p1_is_random_rows_and_shares_trips():
    trip, veh = _ids()
    (tr, te), = B.make_folds("P1", trip, veh, repeat=0)
    assert len(te) == round(0.2 * len(trip))
    assert set(trip[tr]) & set(trip[te])                             # that is the leak P1 exists to show


def test_repeats_differ_and_same_repeat_is_reproducible():
    trip, veh = _ids()
    a = B.make_folds("P3", trip, veh, 0)
    b = B.make_folds("P3", trip, veh, 0)
    c = B.make_folds("P3", trip, veh, 1)
    assert all(np.array_equal(x[1], y[1]) for x, y in zip(a, b))
    assert any(not np.array_equal(x[1], y[1]) for x, y in zip(a, c))


def test_fewer_groups_than_folds_is_an_error():
    trip, veh = _ids(n_veh=4)
    with pytest.raises(ValueError):
        B.make_folds("P3", trip, veh, 0)


def test_inner_folds_respect_the_protocol_unit():
    trip, veh = _ids()
    tr, _ = B.make_folds("P3", trip, veh, 0)[0]
    inner = B.inner_folds("P3", tr, trip, veh, seed=1)
    vals = [set(veh[tr][i]) for i in inner]
    assert sum(len(v) for v in vals) == len(set(veh[tr]))             # a vehicle is in one inner fold only
    assert sorted(np.concatenate(inner).tolist()) == list(range(len(tr)))


def _synthetic(n=900, seed=0):
    rng = np.random.RandomState(seed)
    cols = ["Vehicle Speed [km.h-1]", "Acceleration [m.s-2]", "is_idle", "engine_load", "class_Class I - HEV",
            "air_fuel_est", "Mass Air Flow Rate [g.s-1]", "maf_per_rpm", "Phi", "noise1", "noise2"]
    X = rng.rand(n, len(cols))
    y = 3 * X[:, 5] + X[:, 0] ** 2 + 0.05 * rng.randn(n)
    return X, y, cols


def test_run_job_stores_everything_the_ensembles_need_and_ensembles_are_sane():
    X, y, cols = _synthetic()
    trip = np.repeat(np.arange(30), 30).astype(str)
    veh = np.repeat(np.arange(10), 90).astype(str)
    tr, te = B.make_folds("P3", trip, veh, 0)[0]
    inner = B.inner_folds("P3", tr, trip, veh, seed=0)
    job = B.run_job(X, y, tr, te, inner, cols, extra=["rf_full"], quick=True)
    for n in B.STACK_MEMBERS + [B.PHYS]:
        assert job[f"pred__{n}"].shape == (len(te),) and job[f"oof__{n}"].shape == (len(tr),)
        assert np.isfinite(job[f"oof__{n}"]).all()
    for n in B.SINGLES + ["rf_full"]:
        assert job[f"pred__{n}"].shape == (len(te),)
    ens = B.derive_ensembles(job)
    assert np.allclose(ens["voting5"], np.mean([job[f"pred__{n}"] for n in B.TREE5], axis=0), atol=1e-5)
    for name, p in ens.items():
        assert p.shape == (len(te),) and np.isfinite(p).all(), name
    assert "gated_stack" in ens and "stack_ext_phys_pos" in ens and "stackmeta_lgbm" in ens
    # a stack of decent members should not be worse than a constant
    assert B.r2(job["y_test"], ens["stack_ext_pos"]) > 0.5


def test_stack_recovers_target_when_one_member_is_exact():
    rng = np.random.RandomState(0)
    y = rng.rand(500)
    job = {"y_train": y.astype(np.float32), "regime_train": rng.rand(500, 3).astype(np.float32),
           "regime_test": rng.rand(100, 3).astype(np.float32)}
    yt = rng.rand(100)
    for n in B.STACK_MEMBERS + [B.PHYS]:
        job[f"oof__{n}"] = (rng.rand(500) if n != "xgb" else y).astype(np.float32)
        job[f"pred__{n}"] = (rng.rand(100) if n != "xgb" else yt).astype(np.float32)
    ens = B.derive_ensembles(job)
    assert B.r2(yt, ens["stack_ext"]) > 0.95
    assert B.r2(yt, ens["stack_ext_pos"]) > 0.95


def test_r2_matches_definition():
    y = np.array([1.0, 2.0, 3.0])
    assert B.r2(y, y) == 1.0
    assert B.r2(y, np.full(3, 2.0)) == 0.0


def test_persistence_gate_picks_naive_where_it_is_better():
    rng = np.random.RandomState(1)
    n = 2000
    regime = rng.rand(n, 2)
    y = rng.rand(n)
    # regime[:,0] > 0.5: naive is exact, the stack is noisy; elsewhere the opposite
    naive = np.where(regime[:, 0] > 0.5, y, y + 0.5)
    stack = np.where(regime[:, 0] > 0.5, y + 0.5, y)
    out = B.persistence_gate(stack, naive, y, regime, regime, stack, naive)
    assert np.mean(np.abs(out - y)) < 0.01
    # degenerate training signal: stack always better -> returns the stack
    out2 = B.persistence_gate(y, y + 1, y, regime, regime, stack, naive)
    assert np.array_equal(out2, stack)


def test_derive_adds_gate_only_with_naive():
    rng = np.random.RandomState(0)
    n_tr, n_te = 600, 100
    y = rng.rand(n_tr)
    job = {"y_train": y.astype(np.float32), "regime_train": rng.rand(n_tr, 3).astype(np.float32),
           "regime_test": rng.rand(n_te, 3).astype(np.float32)}
    for n in B.STACK_MEMBERS + [B.PHYS]:
        job[f"oof__{n}"] = (y + 0.1 * rng.randn(n_tr)).astype(np.float32)
        job[f"pred__{n}"] = rng.rand(n_te).astype(np.float32)
    assert "persistence_gate" not in B.derive_ensembles(job)
    job["naive_train"] = (y + 0.2 * rng.randn(n_tr)).astype(np.float32)
    job["naive_test"] = rng.rand(n_te).astype(np.float32)
    assert "persistence_gate" in B.derive_ensembles(job)
