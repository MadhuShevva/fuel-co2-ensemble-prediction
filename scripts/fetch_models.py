#!/usr/bin/env python3
"""Download the serving models from a release asset and verify every file against the committed manifest.

Usage: python scripts/fetch_models.py <url-of-fuelco2-serving-models.tar.gz>     (or --check-local to verify what is already in Models/serving)
Exit 0 only if every bundle listed in Models/serving/manifest.json is present with the recorded SHA-256.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVING = ROOT / "Models" / "serving"


def verify(folder: Path) -> list[str]:
    manifest = json.loads((SERVING / "manifest.json").read_text())
    problems = []
    for e in manifest["bundles"]:
        f = folder / e["file"]
        if not f.exists():
            problems.append(f"missing: {e['file']}")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != e["sha256"]:
            problems.append(f"hash differs from the manifest: {e['file']}")
    return problems


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    if sys.argv[1] == "--check-local":
        problems = verify(SERVING)
    else:
        with tempfile.TemporaryDirectory() as t:
            tgz = Path(t) / "models.tar.gz"
            urllib.request.urlretrieve(sys.argv[1], tgz)
            with tarfile.open(tgz) as tf:
                for m in tf.getmembers():                       # only plain files under serving/; nothing that could write elsewhere
                    if not (m.isfile() and m.name.startswith("serving/") and ".." not in Path(m.name).parts):
                        if not m.isdir():
                            print(f"refused an unexpected entry in the archive: {m.name}")
                            return 1
                tf.extractall(Path(t) / "x", filter="data")
            problems = verify(Path(t) / "x" / "serving")
            if not problems:
                for p in (Path(t) / "x" / "serving").rglob("*"):
                    if p.is_file():
                        dest = SERVING / p.relative_to(Path(t) / "x" / "serving")
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(p.read_bytes())
    for p in problems:
        print(p)
    print("models verified" if not problems else "models NOT verified")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
