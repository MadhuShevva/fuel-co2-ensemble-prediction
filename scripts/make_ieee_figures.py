"""Draw the figures of the IEEE paper from the committed result files.

Usage: python scripts/make_ieee_figures.py
Writes vector PDFs to docs/paper/ieee/figures/. Every number comes from results/paper/*.csv.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "paper"
OUT = ROOT / "docs" / "paper" / "ieee" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

COL_W = 3.45   # IEEE single column, inches
BLUE, GREY, DARK, RED = "#1f5fa8", "#9a9a9a", "#222222", "#b3402a"

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["TeX Gyre Termes", "Liberation Serif", "Times New Roman", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
})

FAMILY = {
    "Linear": ["lr", "ridge", "enet", "phys"],
    "kNN / SVR / tree": ["knn", "svr", "dt"],
    "MLP": ["mlp"],
    "Single tree ensembles": ["rf", "et", "xgb", "lgbm", "cat"],
    "Voting and stacks": ["voting5", "voting_ext", "stack5", "stack5_pos", "stack_ext", "stack_ext_pos",
                          "stackmeta_lasso", "stackmeta_enet", "stackmeta_linear", "stackmeta_knn",
                          "stackmeta_tree", "stackmeta_rf", "stackmeta_lgbm", "stackmeta_ridge",
                          "stack_ext_phys", "stack_ext_phys_pos", "gated_stack"],
}
SHORT = {"ridge": "Ridge", "lr": "Linear", "enet": "ElasticNet", "rf": "RF", "lgbm": "LightGBM",
         "xgb": "XGBoost", "cat": "CatBoost", "et": "ET", "mlp": "MLP", "dt": "Decision tree", "knn": "kNN",
         "svr": "SVR", "phys": "Physics-only", "voting5": "Voting-5", "stack_ext_pos": "Ext. stack (nn)",
         "stack_ext_phys_pos": "N2 (nn)", "gated_stack": "N1"}


def fig_leakage_by_family(leak: pd.DataFrame) -> None:
    fams = list(FAMILY)[::-1]
    fig, ax = plt.subplots(figsize=(COL_W, 2.0))
    rng = np.random.default_rng(3)
    for i, fam in enumerate(fams):
        d = leak.loc[[m for m in FAMILY[fam] if m in leak.index], "drop_P1_to_P3"]
        y = i + rng.uniform(-0.12, 0.12, len(d))
        ax.scatter(d, y, s=14, color=BLUE if fam == "Linear" else GREY, edgecolor="white", linewidth=0.3, zorder=3)
        ax.plot([d.median()] * 2, [i - 0.28, i + 0.28], color=DARK, lw=1.2, zorder=4)
        ax.text(0.205, i, f"n={len(d)}", va="center", ha="right", fontsize=6.5, color="#555555")
    for m in ["dt", "svr", "knn", "xgb"]:
        i = fams.index([f for f in FAMILY if m in FAMILY[f]][0])
        ax.annotate(SHORT[m], (leak.loc[m, "drop_P1_to_P3"], i + 0.0), xytext=(0, 7), textcoords="offset points",
                    ha="center", fontsize=6.5, color="#333333")
    ax.set_yticks(range(len(fams)))
    ax.set_yticklabels(fams)
    ax.set_xlim(0, 0.21)
    ax.set_ylim(-0.6, len(fams) - 0.4)
    ax.set_xlabel(r"Fall in mean $R^2$, random rows $\rightarrow$ unseen vehicles")
    ax.grid(axis="x", color="#e5e5e5", lw=0.5, zorder=0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.savefig(OUT / "fig_leakage_family.pdf")
    plt.close(fig)


def _spread(ys, gap):
    """Return label positions at least `gap` apart, keeping the order of `ys`."""
    order = np.argsort(ys)
    pos = np.array(ys, dtype=float)[order]
    for i in range(1, len(pos)):
        pos[i] = max(pos[i], pos[i - 1] + gap)
    pos -= (pos.mean() - np.array(ys, dtype=float).mean())
    out = np.empty_like(pos)
    out[order] = pos
    return out


def fig_rank_flip(leak: pd.DataFrame) -> None:
    show = ["stack_ext_pos", "rf", "lgbm", "xgb", "mlp", "ridge", "lr", "knn"]
    names = dict(SHORT, lr="Linear regr.")
    fig, ax = plt.subplots(figsize=(COL_W, 2.45))
    xs = [0, 1, 2]
    for m in show:
        ys = [leak.loc[m, p] for p in ("P1", "P2", "P3")]
        lin = m in ("ridge", "lr")
        ax.plot(xs, ys, color=BLUE if lin else GREY, lw=1.4 if lin else 0.9, marker="o", ms=2.8,
                zorder=3 if lin else 2)
    for x, side, ha, off in ((0, "P1", "right", -0.07), (2, "P3", "left", 0.07)):
        ys = [leak.loc[m, side] for m in show]
        lab = _spread(ys, 0.0125)
        for m, y0, y1 in zip(show, ys, lab):
            lin = m in ("ridge", "lr")
            ax.text(x + off, y1, names[m], va="center", ha=ha, fontsize=6.5,
                    color=BLUE if lin else "#444444", fontweight="bold" if lin else "normal")
    ax.set_xticks(xs)
    ax.set_xticklabels(["P1 random\nrows", "P2 unseen\ntrips", "P3 unseen\nvehicles"])
    ax.set_xlim(-0.95, 2.95)
    ax.set_ylim(0.64, 0.87)
    ax.set_ylabel(r"Mean $R^2$ (four tasks)")
    ax.grid(axis="y", color="#e5e5e5", lw=0.5, zorder=0)
    for s_ in ("top", "right"):
        ax.spines[s_].set_visible(False)
    fig.savefig(OUT / "fig_rank_flip.pdf")
    plt.close(fig)


def fig_error_corr() -> None:
    d = pd.read_csv(RES / "why_A2_error_corr.csv").set_index("task")
    tasks = ["co2_h0", "fuel_h0", "co2_h5", "fuel_h5"]
    names = ["CO$_2$ T+0", "Fuel T+0", "CO$_2$ W5", "Fuel W5"]
    cols = [("mean_corr_tree_pairs", "Tree vs tree", BLUE), ("mean_corr_tree_vs_ridge", "Tree vs Ridge", "#7a7a7a"),
            ("mean_corr_tree_vs_mlp", "Tree vs MLP", "#c4c4c4")]
    fig, ax = plt.subplots(figsize=(COL_W, 1.9))
    w = 0.26
    for j, (c, lab, colr) in enumerate(cols):
        ax.bar(np.arange(4) + (j - 1) * w, d.loc[tasks, c], w, label=lab, color=colr, zorder=3)
        for i, t in enumerate(tasks):
            ax.text(i + (j - 1) * w, d.loc[t, c] + 0.012, f"{d.loc[t, c]:.2f}", ha="center", fontsize=5.8)
    ax.set_xticks(range(4))
    ax.set_xticklabels(names)
    ax.set_ylim(0, 1.18)
    ax.set_ylabel("Mean error correlation")
    ax.legend(ncol=3, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.12), handlelength=1.0,
              columnspacing=1.0)
    ax.grid(axis="y", color="#e5e5e5", lw=0.5, zorder=0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.savefig(OUT / "fig_error_corr.pdf")
    plt.close(fig)


def fig_shap_stability() -> None:
    d = pd.read_csv(RES / "explain" / "E2_stability.csv").set_index("model")
    order = ["rf", "voting5", "et", "lgbm", "xgb", "cat"]
    names = {"rf": "Random Forest", "voting5": "Voting-5", "et": "Extra Trees", "lgbm": "LightGBM",
             "xgb": "XGBoost", "cat": "CatBoost"}
    fig, ax = plt.subplots(figsize=(COL_W, 1.7))
    v = d.loc[order, "top8_overlap"].values
    colors = [BLUE if m == "voting5" else GREY for m in order]
    y = np.arange(len(order))[::-1]
    ax.hlines(y, 0.6, v, color="#dddddd", lw=0.8, zorder=2)
    ax.scatter(v, y, s=26, color=colors, zorder=3)
    for yi, vi in zip(y, v):
        ax.text(vi + 0.008, yi, f"{vi:.3f}", va="center", fontsize=6.5)
    ax.set_yticks(y)
    ax.set_yticklabels([names[m] for m in order])
    ax.set_xlim(0.6, 1.0)
    ax.set_xlabel("Top-8 SHAP feature overlap over 20 resamples of training vehicles")
    ax.xaxis.label.set_size(7)
    ax.grid(axis="x", color="#e5e5e5", lw=0.5, zorder=0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.savefig(OUT / "fig_shap_stability.pdf")
    plt.close(fig)


def main() -> None:
    leak = pd.read_csv(RES / "leakage.csv", index_col=0)
    fig_leakage_by_family(leak)
    fig_rank_flip(leak)
    fig_error_corr()
    fig_shap_stability()
    print("wrote", sorted(p.name for p in OUT.glob("*.pdf")))


if __name__ == "__main__":
    main()
