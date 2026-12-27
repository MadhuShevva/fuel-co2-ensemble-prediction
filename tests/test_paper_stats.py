"""The scoring code behind the paper tables: weighted R² from per-vehicle sums equals R² computed directly."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import paper_stats as S  # noqa: E402


def _frame(seed=0, vehicles=6, rows=50):
    rng = np.random.RandomState(seed)
    recs, ys, ps = [], [], []
    for v in range(vehicles):
        y = rng.rand(rows) * 3 + v * 0.1
        p = y + rng.randn(rows) * 0.3
        ys.append(y); ps.append(p)
        recs.append(dict(task="co2_h0", protocol="P3", repeat=0, model="m", vehicle=f"v{v}", n=rows, sum_y=y.sum(),
                         sum_y2=(y ** 2).sum(), sse=((y - p) ** 2).sum(), sae=np.abs(y - p).sum()))
    return pd.DataFrame(recs), np.concatenate(ys), np.concatenate(ps)


def test_pooled_r2_from_sufficient_statistics_matches_direct():
    df, y, p = _frame()
    models, veh, sse, sae, ys, have = S.cube(df, ["co2_h0"])
    r2 = S.r2_weighted(sse, ys, np.ones((1, len(veh))))[0, 0, 0, 0]
    direct = 1 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    assert abs(r2 - direct) < 1e-12


def test_bootstrap_weights_equal_to_row_repetition():
    df, y, p = _frame(1)
    models, veh, sse, sae, ys, have = S.cube(df, ["co2_h0"])
    w = np.array([[2, 0, 1, 1, 0, 3]], float)
    r2 = S.r2_weighted(sse, ys, w)[0, 0, 0, 0]
    idx = np.concatenate([np.repeat(np.arange(i * 50, (i + 1) * 50)[None], int(k), 0).ravel() for i, k in enumerate(w[0]) if k])
    yy, pp = y[idx], p[idx]
    assert abs(r2 - (1 - ((yy - pp) ** 2).sum() / ((yy - yy.mean()) ** 2).sum())) < 1e-12


def test_holm_and_outcome_rules_on_a_synthetic_contrast():
    df, _, _ = _frame(2)
    # every model identical -> every contrast is zero -> 'equivalent'
    rows = []
    for m in S.HETERO + S.SINGLES + [S.N1, S.N2, S.N3]:
        for t in S.TASKS:
            rows.append(df.assign(model=m, task=t))
    c = S.contrasts(pd.concat(rows))
    assert (c.delta.abs() < 1e-9).all() and (c.outcome == "equivalent").all()
