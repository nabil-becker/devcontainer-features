#!/usr/bin/env python3
"""Print the Features a change touches, for the CI test matrices.

Usage: changed_features.py [--all] [--base SHA] [--root DIR]
       changed_features.py --files FILE...   (changed paths given, no git)

Prints one JSON array of Feature ids (the folders of src/), sorted. Rules:
  src/<id>/** or test/<id>/**   -> <id>
  components/<c>/**             -> every Feature that vendors <c> (has src/<id>/<c>/)
  a Feature in the set          -> plus the Features whose dependsOn names it
                                   (one level; dependsOn on a Feature of this repo)
  shared plumbing               -> every Feature (see SHARED)
  anything else (docs, ADRs, .devcontainer/, local-features/, ...) -> nothing
--all, an empty/zero/unknown base or a failing git diff -> every Feature.
Stdlib only.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ZERO = "0" * 40
# Paths that every Feature's tests share: a change to one tests everything.
SHARED = (
    ".github/workflows/test.yaml",
    ".github/scripts/changed_features.py",
    "test/_global/",
    "test/ci/",
)
OWN_REF = re.compile(r"^ghcr\.io/nabil-becker/devcontainer-features/([^:/]+)")


def all_features(root):
    return sorted(p.name for p in (root / "src").iterdir() if p.is_dir())


def depends_on(root, fid):
    try:
        data = json.loads((root / "src" / fid / "devcontainer-feature.json").read_text())
    except (OSError, ValueError):
        return set()
    return {m.group(1) for ref in data.get("dependsOn", {}) if (m := OWN_REF.match(ref))}


def affected(root, files):
    feats = set(all_features(root))
    if any(f.startswith(SHARED) for f in files):
        return sorted(feats)
    hit = set()
    components = {p.name for p in (root / "components").iterdir() if p.is_dir()} if (root / "components").is_dir() else set()
    for f in files:
        parts = f.split("/")
        if len(parts) < 3:  # a file at the top of src/, test/ or components/ names no Feature
            continue
        if parts[0] in ("src", "test") and parts[1] in feats:
            hit.add(parts[1])
        elif parts[0] == "components" and parts[1] in components:
            hit |= {i for i in feats if (root / "src" / i / parts[1]).is_dir()}
    # one level of dependents
    hit |= {i for i in feats if depends_on(root, i) & hit}
    return sorted(hit)


def changed_files(root, base):
    if not base or base == ZERO:
        return None
    r = subprocess.run(["git", "-C", str(root), "diff", "--name-only", f"{base}...HEAD"],
                       capture_output=True, text=True)
    if r.returncode != 0:  # unknown base (force push, shallow clone): be safe
        r = subprocess.run(["git", "-C", str(root), "diff", "--name-only", base, "HEAD"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return None
    return [line for line in r.stdout.splitlines() if line]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--base", default="")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--files", nargs="*")
    a = ap.parse_args(argv)
    root = Path(a.root)
    if a.files is not None:
        files = a.files
    elif a.all:
        files = None
    else:
        files = changed_files(root, a.base)
    out = all_features(root) if files is None else affected(root, files)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
