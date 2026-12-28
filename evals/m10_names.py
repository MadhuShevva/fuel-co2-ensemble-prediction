"""Scores the column-name suggester against evals/data/m10_labelled_names.json. Each source file is one 'header row': the suggester sees all its names at once,
so a column and a signal are used once, as in real use. Names only, no values. The `test` split is other apps than the `dev` split; tune on dev only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fuelco2 import mapping  # noqa: E402

DATA = Path(__file__).parent / "data" / "m10_labelled_names.json"
GATES = {"top1_test": 0.90, "precision_confident_test": 0.97, "recall_definite_test": 0.75}      # fixed before the first run on the test split
CONF = 0.8


def load():
    return json.loads(DATA.read_text())


def score(split: str, doc: dict | None = None) -> dict:
    doc = doc or load()
    n = ok = 0
    conf_n = conf_ok = 0
    pos_n = pos_ok = 0
    errors = []
    for src, meta in doc["sources"].items():
        if meta["split"] != split:
            continue
        items = [i for i in doc["items"] if i["source"] == src]
        got = {s["column"]: s for s in mapping.suggest([i["name"] for i in items])["suggestions"]}
        for it in items:
            acc = it["label"] if isinstance(it["label"], list) else [it["label"]]
            sug = got.get(it["name"])
            pred = sug["signal"] if sug else "none"
            hit = pred in acc
            n += 1
            ok += hit
            if sug and sug["confidence"] > CONF:
                conf_n += 1
                conf_ok += hit
            if "none" not in acc:
                pos_n += 1
                pos_ok += hit
            if not hit:
                errors.append({"source": src, "name": it["name"], "label": acc, "predicted": pred, "confidence": sug["confidence"] if sug else None})
    return {"split": split, "names": n, "top1": ok / n if n else None, "confident_predictions": conf_n,
            "precision_confident": conf_ok / conf_n if conf_n else None, "definite_positives": pos_n, "recall_definite": pos_ok / pos_n if pos_n else None, "errors": errors}


if __name__ == "__main__":
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    r = score(split)
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != "errors"})
    for e in r["errors"]:
        print(" ", e)
