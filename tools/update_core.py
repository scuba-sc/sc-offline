#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Advance the external/sco-core gitlink and regenerate its launcher snapshots."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SUBMODULE = "external/sco-core"
GENERATED = (
    "launcher-rs/crates/scol-contract/src/core.json",
    "launcher-rs/crates/scol-contract/src/game_builds.json",
    "launcher-rs/crates/scol-contract/src/capabilities.json",
    "docs/capabilities.md",
)


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def resolve(core, rev):
    branch = rev.removeprefix("refs/heads/")
    remote = f"refs/remotes/origin/{branch}"
    if not rev.startswith("refs/") or rev.startswith("refs/heads/"):
        probe = subprocess.run(
            ["git", "-C", str(core), "rev-parse", "--verify", "--quiet", remote + "^{commit}"],
            text=True, capture_output=True,
        )
        if probe.returncode == 0:
            return probe.stdout.strip()
    return git(core, "rev-parse", "--verify", "--end-of-options", rev + "^{commit}")


def version(core, commit):
    sdk = git(core, "show", f"{commit}:sdk/VERSION")
    development = git(core, "show", f"{commit}:sdk/DEVELOPMENT_VERSION")
    return f"{sdk} (kit {development})"


def update(root, rev):
    core = root / SUBMODULE
    if git(root, "status", "--porcelain", "--", *GENERATED):
        raise SystemExit("Core-derived files already have local edits; commit or remove those edits first.")
    status = git(root, "submodule", "status", "--", SUBMODULE)
    if status.startswith("U"):
        raise SystemExit("Resolve the external/sco-core gitlink conflict before updating.")
    if status.startswith("-"):
        git(root, "submodule", "update", "--init", "--", SUBMODULE)
    if git(core, "status", "--porcelain"):
        raise SystemExit("external/sco-core has local edits; commit them in Core before updating.")

    old = git(root, "rev-parse", f"HEAD:{SUBMODULE}")
    git(core, "fetch", "--no-tags", "origin")
    new = resolve(core, rev)
    old_version, new_version = version(core, old), version(core, new)
    git(core, "switch", "--detach", new)
    for tool in ("game_builds.py", "capabilities.py"):
        subprocess.run([sys.executable, str(root / "tools" / tool), "--core", str(core)],
                       cwd=root, check=True)
    print(f"Core {old} ({old_version}) -> {new} ({new_version})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rev", default="origin/main", help="commit or branch (default: origin/main)")
    args = parser.parse_args()
    try:
        update(ROOT, args.rev)
    except subprocess.CalledProcessError as error:
        sys.exit(f"Core update failed (exit {error.returncode}). No changes were staged.")


if __name__ == "__main__":
    main()
