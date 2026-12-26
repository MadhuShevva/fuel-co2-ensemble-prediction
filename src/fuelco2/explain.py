"""Explanations: SHAP-style contributions and LIME, translated into plain language.

SHAP answers "how much did each input push this prediction up or down compared with a typical
prediction?". For LightGBM we use the model's own exact tree contributions (no extra library);
other tree models go through `shap.TreeExplainer`. LIME fits a small local linear model around one
moment and is used as a second opinion.
"""
from __future__ import annotations

import re

import numpy as np

from . import config as C

# --- plain-language names ---------------------------------------------------------------

SIGNAL_WORDS = {
    "Vehicle Speed [km.h-1]": "vehicle speed",
    "GPS Speed [km.h-1]": "GPS speed",
    "Engine Speed [rpm]": "engine speed (rpm)",
    "Acceleration [m.s-2]": "acceleration",
    "Mass Air Flow Rate [g.s-1]": "air intake flow",
    "Intake Manifold Absolute Pressure [kpa]": "intake manifold pressure",
    "engine_load": "engine load",
    "Phi": "air-fuel mixture (Phi)",
    "Slope [%]": "road slope",
    "Intake Air Temperature [c]": "intake air temperature",
    "Ambient Air Temperature [c]": "outside temperature",
    "Temperature [c]": "engine/coolant temperature",
    "Barometric Pressure [kpa]": "air pressure",
    "Altitude [m]": "altitude",
    "Latitude [deg]": "GPS latitude",
    "Longitude [deg]": "GPS longitude",
    "Fuel Rate1 [g.s-1]": "current fuel rate",
}

ENGINEERED_WORDS = {
    "jerk": "jerk (how abruptly acceleration changes)",
    "rpm_change": "change in engine speed",
    "speed_change": "change in speed",
    "v_a": "speed x acceleration (power demand)",
    "power_proxy": "engine power estimate",
    "rpm_per_speed": "engine rpm per km/h (gear choice / over-revving)",
    "is_idle": "idling",
    "hard_accel": "hard acceleration",
    "hard_brake": "hard braking",
    "high_speed": "high-speed driving",
    "stop_go": "stop-and-go driving",
    "trip_distance": "distance driven so far",
    "trip_max_speed": "highest speed so far in the trip",
    "trip_mean_speed": "average speed so far in the trip",
    "trip_mean_rpm": "average engine speed so far in the trip",
    "idle_frac": "share of the trip spent idling so far",
    "elapsed": "time since the trip started",
    "cold_start": "cold-start period (first 3 minutes)",
    "hour": "hour of day",
    # extended features
    "air_fuel_est": "fuel flow estimated from air intake",
    "maf_per_rpm": "air intake per engine revolution",
    "speed_sq": "speed squared (air-drag demand)",
    "accel_pos": "acceleration (only when speeding up)",
    "accel_neg": "braking (only when slowing down)",
    "x_acc_max_10": "strongest acceleration in the last 10 s",
    "x_spd_max_30": "highest speed in the last 30 s",
    "x_secs_since_stop": "time since the last stop",
    "x_dist_since_stop": "distance since the last stop",
}
EXT_KEYS = {"spd": "Vehicle Speed [km.h-1]", "acc": "Acceleration [m.s-2]", "rpm": "Engine Speed [rpm]",
            "load": "engine_load", "afe": "air_fuel_est"}

# Feature -> cause group, used to say "most of the extra emission comes from X".
GROUP_OF = {
    "Acceleration [m.s-2]": "Acceleration and braking", "jerk": "Acceleration and braking",
    "hard_accel": "Acceleration and braking", "hard_brake": "Acceleration and braking",
    "v_a": "Acceleration and braking", "speed_change": "Acceleration and braking",
    "stop_go": "Acceleration and braking",
    "engine_load": "Engine load and air flow", "Mass Air Flow Rate [g.s-1]": "Engine load and air flow",
    "Intake Manifold Absolute Pressure [kpa]": "Engine load and air flow",
    "power_proxy": "Engine load and air flow", "Phi": "Engine load and air flow",
    "Engine Speed [rpm]": "Engine speed / gear choice", "rpm_change": "Engine speed / gear choice",
    "rpm_per_speed": "Engine speed / gear choice", "trip_mean_rpm": "Engine speed / gear choice",
    "Vehicle Speed [km.h-1]": "Vehicle speed", "GPS Speed [km.h-1]": "Vehicle speed",
    "high_speed": "Vehicle speed", "trip_max_speed": "Vehicle speed", "trip_mean_speed": "Vehicle speed",
    "is_idle": "Idling", "idle_frac": "Idling",
    "cold_start": "Warm-up and temperature", "elapsed": "Warm-up and temperature",
    "Temperature [c]": "Warm-up and temperature", "Intake Air Temperature [c]": "Warm-up and temperature",
    "Ambient Air Temperature [c]": "Warm-up and temperature",
    "Slope [%]": "Road and environment", "Altitude [m]": "Road and environment",
    "Barometric Pressure [kpa]": "Road and environment", "Latitude [deg]": "Road and environment",
    "Longitude [deg]": "Road and environment", "hour": "Road and environment",
    "trip_distance": "Road and environment",
    "Fuel Rate1 [g.s-1]": "Recent fuel rate",
    "air_fuel_est": "Engine load and air flow", "maf_per_rpm": "Engine load and air flow",
    "speed_sq": "Vehicle speed", "accel_pos": "Acceleration and braking", "accel_neg": "Acceleration and braking",
    "x_acc_max_10": "Acceleration and braking", "x_spd_max_30": "Vehicle speed",
    "x_secs_since_stop": "Stops and idling", "x_dist_since_stop": "Stops and idling",
}


def _safe(col: str) -> str:
    return col.replace("[", "").replace("]", "").replace(".", "_").replace(" ", "_")


_SAFE_TO_RAW = {_safe(c): c for c in list(SIGNAL_WORDS) + list(C.LAG_SOURCE_COLUMNS)}
_SUFFIX = re.compile(r"^(?P<base>.+?)_(?:(?P<kind>lag|rmean|rstd)_(?P<n>\d+))$")
_EXT = re.compile(r"^x_(?P<key>spd|acc|rpm|load|afe)_(?P<kind>lag|rmean|rstd|ewm)_(?P<n>\d+)$")


def parse_feature(name: str) -> tuple[str, str | None, int | None]:
    """Split a feature name into (base signal, kind, n); kind is lag/rmean/rstd or None."""
    e = _EXT.match(name)
    if e:
        return EXT_KEYS[e["key"]], e["kind"], int(e["n"])
    m = _SUFFIX.match(name)
    if m:
        base = _SAFE_TO_RAW.get(m["base"], m["base"])
        return base, m["kind"], int(m["n"])
    if name.startswith("fuel_lag"):
        return "Fuel Rate1 [g.s-1]", "lag", int(name.replace("fuel_lag", ""))
    return name, None, None


_LC_SIGNAL = {"spd": ("vehicle speed", "Vehicle speed"), "acc": ("acceleration", "Acceleration and braking"),
              "rpm": ("engine speed", "Engine speed / gear choice"), "load": ("engine load", "Engine load and air flow"),
              "maf": ("air intake flow", "Engine load and air flow")}
_LC_STAT = {"rmax": "highest {w} over the last {n} s", "rmin": "lowest {w} over the last {n} s",
            "rmean": "average {w} over the last {n} s", "rstd": "variability of {w} over the last {n} s"}
_LC_SIGNAL_RE = re.compile(r"^lc_(?P<k>spd|acc|rpm|load|maf)_(?P<s>rmax|rmin|rmean|rstd)_(?P<n>\d+)$")
_LC_FRAC = {"accel": ("speeding up", "Acceleration and braking"), "brake": ("braking", "Acceleration and braking"),
            "idle": ("idling", "Idling"), "low": ("driving slower than 20 km/h", "Vehicle speed")}
_LC_FRAC_RE = re.compile(r"^lc_(?P<k>accel|brake|idle|low)_frac_(?P<n>\d+)$")
_LC_DELTA_RE = re.compile(r"^lc_d(?P<k>spd|rpm|alt)_(?P<n>\d+)$")
_LC_DELTA = {"spd": ("speed", "Acceleration and braking"), "rpm": ("engine speed", "Engine speed / gear choice"),
             "alt": ("altitude (hills)", "Road and environment")}
_FUEL_LC_RE = re.compile(r"^fuel_lc_(?P<s>mean|std|max|trend)_(?P<n>\d+)$")
_FUEL_LC = {"mean": "average fuel rate over the last {n} s", "std": "variability of the fuel rate over the last {n} s",
            "max": "highest fuel rate in the last {n} s", "trend": "recent trend of the fuel rate (last 5 s vs the 5 s before)"}


def _lc(name: str) -> tuple[str, str] | None:
    """Plain-language description and cause group of the long-context features (see features.add_long_context)."""
    if m := _LC_SIGNAL_RE.match(name):
        word, group = _LC_SIGNAL[m["k"]]
        return _LC_STAT[m["s"]].format(w=word, n=m["n"]), group
    if m := _LC_FRAC_RE.match(name):
        word, group = _LC_FRAC[m["k"]]
        return f"share of the last {m['n']} s spent {word}", group
    if m := _LC_DELTA_RE.match(name):
        word, group = _LC_DELTA[m["k"]]
        return f"change in {word} over the last {m['n']} s", group
    if name == "lc_stops_60":
        return "number of stops in the last minute", "Stops and idling"
    if name == "lc_hard_60":
        return "hard accelerations and brakings in the last minute", "Acceleration and braking"
    if m := _FUEL_LC_RE.match(name):
        return _FUEL_LC[m["s"]].format(n=m["n"]), "Recent fuel rate"
    return None


def describe_feature(name: str) -> str:
    """'Vehicle_Speed_km_h-1_rmean_5' -> 'average vehicle speed over the last 5 s'."""
    if name.startswith("class_"):
        return f"vehicle type ({name[6:]})"
    if (lc := _lc(name)):
        return lc[0]
    base, kind, n = parse_feature(name)
    word = SIGNAL_WORDS.get(base) or ENGINEERED_WORDS.get(base) or base
    if kind == "lag":
        return f"{word} {n} s ago"
    if kind == "rmean":
        return f"average {word} over the last {n} s"
    if kind == "rstd":
        return f"variability of {word} over the last {n} s"
    if kind == "ewm":
        return f"smoothed {word} (recent seconds weighted most, span {n} s)"
    return word


def group_of(name: str) -> str:
    if name.startswith("class_"):
        return "Vehicle type"
    if (lc := _lc(name)):
        return lc[1]
    base, _, _ = parse_feature(name)
    return GROUP_OF.get(base, "Other")


# --- SHAP-style contributions -----------------------------------------------------------

class NotExplainable(RuntimeError):
    pass


def contributions(model, X: np.ndarray) -> tuple[np.ndarray, float]:
    """Per-row, per-feature contributions plus the base value, such that
    base + contributions.sum(axis=1) == model.predict(X) (before the app clips at zero)."""
    X = np.asarray(X, dtype=float)
    if hasattr(model, "members_"):                       # GroupedStacking: linear in its members
        total, base = 0.0, float(model.intercept_)
        for w, (_, m) in zip(model.coef_, model.members_):
            c, b = contributions(m, X)
            total = total + w * c
            base += w * b
        return total, float(base)
    if hasattr(model, "coef_") and hasattr(model, "intercept_") and not hasattr(model, "estimators_"):
        # plain linear model: exact attributions around the mean of the data we explain
        mu = X.mean(axis=0)
        return (X - mu) * model.coef_, float(model.intercept_ + mu @ model.coef_)
    if hasattr(model, "booster_"):                       # LightGBM: exact, built in
        c = model.booster_.predict(X, pred_contrib=True)
        return c[:, :-1], float(c[0, -1])
    try:
        import shap
        explainer = shap.TreeExplainer(model)
        values = np.asarray(explainer.shap_values(X))
        base = float(np.ravel(explainer.expected_value)[0])
        return values, base
    except Exception as exc:                             # ensembles of mixed models, linear, ...
        raise NotExplainable(
            "This model type cannot be explained exactly. Serve a single tree model "
            "(LightGBM, XGBoost, CatBoost, RF or ExtraTrees) to get explanations."
        ) from exc


def top_drivers(contrib_row: np.ndarray, value_row: np.ndarray, feature_cols: list[str], k: int = 5) -> list[dict]:
    order = np.argsort(-np.abs(contrib_row))[:k]
    out = []
    for i in order:
        c = float(contrib_row[i])
        out.append({
            "feature": feature_cols[i],
            "meaning": describe_feature(feature_cols[i]),
            "group": group_of(feature_cols[i]),
            "value": _r(value_row[i]),
            "effect": _r(c),
            "direction": "raises" if c > 0 else "lowers",
        })
    return out


def group_effects(contrib: np.ndarray, feature_cols: list[str], nd: int = 3) -> list[dict]:
    """Average push (in the target's units) of each cause group across the given rows.
    The signed effects of all groups add up to the mean total contribution of those rows."""
    groups: dict[str, np.ndarray] = {}
    for j, f in enumerate(feature_cols):
        g = group_of(f)
        groups[g] = groups.get(g, 0) + contrib[:, j]
    rows = [{"group": g, "mean_effect": _r(float(v.mean()), nd)} for g, v in groups.items()]
    return sorted(rows, key=lambda r: -abs(r["mean_effect"]))


def global_importance(contrib: np.ndarray, feature_cols: list[str], k: int = 8) -> list[dict]:
    imp = np.abs(contrib).mean(axis=0)
    order = np.argsort(-imp)[:k]
    total = imp.sum() or 1.0
    return [{"feature": feature_cols[i], "meaning": describe_feature(feature_cols[i]),
             "mean_abs_effect": _r(float(imp[i])), "share": _r(float(imp[i] / total))} for i in order]


# --- LIME (second opinion) --------------------------------------------------------------

def lime_explain(model, row: np.ndarray, feature_cols: list[str], background: np.ndarray,
                 k: int = 6, num_samples: int = 1000) -> dict:
    from lime.lime_tabular import LimeTabularExplainer

    explainer = LimeTabularExplainer(
        np.asarray(background, dtype=float), feature_names=feature_cols, mode="regression",
        discretize_continuous=True, random_state=C.SEED,
    )
    exp = explainer.explain_instance(np.asarray(row, dtype=float), model.predict,
                                     num_features=k, num_samples=num_samples)
    idx_weights = exp.as_map()[1]
    rules = [r for r, _ in exp.as_list()]
    items = []
    for (idx, w), rule in zip(idx_weights, rules):
        name = feature_cols[idx]
        items.append({
            "feature": name, "meaning": describe_feature(name), "rule": rule.replace(name, describe_feature(name)),
            "value": _r(row[idx]), "effect": _r(float(w)), "direction": "raises" if w > 0 else "lowers",
        })
    return {"local_r2": _r(float(exp.score)), "items": items}


LIME_WEAK_R2 = 0.3      # below this the local surrogate says little, so no agreement line is shown
LIME_TIME_LIMIT_S = 5.0
CAVEAT = "These are the factors the model relied on, not proven causes."


def moment_payload(model, contrib_row: np.ndarray, value_row: np.ndarray, feature_cols: list[str], base: float,
                   predicted: float, background: np.ndarray | None = None, with_lime: bool = True, k: int = 5,
                   time_limit_s: float = LIME_TIME_LIMIT_S, lime_fn=None) -> dict:
    """The explanation of one second, in the shape the API returns (docs/stage2/m03-explanations.md).

    SHAP drivers are exact and always present. LIME is a second opinion with a time limit: on timeout or failure the payload
    still holds the drivers and says why LIME is missing. A weak LIME fit (local R² under LIME_WEAK_R2) is flagged and the
    agreement line is left out.
    """
    out = {"predicted": _r(predicted), "typical_prediction": _r(base),
           "drivers": top_drivers(contrib_row, value_row, feature_cols, k), "caveat": CAVEAT}
    if not with_lime:
        out["lime_status"] = "not requested"
        return out
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
    fn = lime_fn or (lambda: lime_explain(model, value_row, feature_cols,
                                          background if background is not None else value_row[None, :], k=k))
    pool = ThreadPoolExecutor(max_workers=1)
    fut = pool.submit(fn)
    try:
        lime = fut.result(timeout=time_limit_s)
    except FutureTimeout:
        out["lime_status"] = f"timed out after {time_limit_s:g} s"
        return out
    except Exception as exc:                                   # LIME is a bonus, never block the explanation
        out["lime_status"] = f"unavailable ({type(exc).__name__})"
        return out
    finally:
        pool.shutdown(wait=False)
    lime["weak"] = bool(lime["local_r2"] is None or lime["local_r2"] < LIME_WEAK_R2)
    out["lime"], out["lime_status"] = lime, "weak fit" if lime["weak"] else "ok"
    if not lime["weak"]:
        out["agreement"] = agreement(out["drivers"], lime)
    return out


def save_contributions(path, contrib: np.ndarray, feature_cols: list[str], base: float) -> None:
    """Store the per-second contribution matrix compressed (float32: far below any displayed precision)."""
    np.savez_compressed(path, contrib=np.asarray(contrib, dtype=np.float32), cols=np.array(feature_cols), base=np.float64(base))


def load_contributions(path) -> tuple[np.ndarray, list[str], float]:
    z = np.load(path, allow_pickle=False)
    return z["contrib"].astype(float), [str(c) for c in z["cols"]], float(z["base"])


def agreement(shap_top: list[dict], lime: dict) -> dict:
    """How much do the two explainers agree on which features matter and in which direction?"""
    s = {d["feature"]: d["direction"] for d in shap_top}
    items = lime["items"]
    same = [i["feature"] for i in items if s.get(i["feature"]) == i["direction"]]
    return {"shared_features": same, "n_shared": len(same), "n_lime": len(items)}


def _r(x, nd: int = 3):
    x = float(x)
    if not np.isfinite(x):
        return None
    return round(x, nd)
