#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Check sc-offline's source provenance and release staging recipe coverage."""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
PROVENANCE = Path("docs/legal/provenance.json")
STATUSES = {"reviewed", "needs-review", "unresolved"}
ORIGINS = {"project-authored", "third-party", "interoperability-derived", "generated"}


def has_text(record: dict, field: str) -> bool:
    return isinstance(record.get(field), str) and bool(record[field].strip())


def load(root: Path) -> dict:
    ledger = json.loads((root / PROVENANCE).read_text(encoding="utf-8"))
    if not isinstance(ledger, dict) or ledger.get("schema_version") != 1 or not isinstance(ledger.get("entries"), list):
        raise ValueError(f"{PROVENANCE}: expected schema_version 1 and an entries array")
    for i, entry in enumerate(ledger["entries"]):
        if not isinstance(entry, dict) or not all(has_text(entry, k) for k in
                                                  ("path", "origin", "license", "copyright", "status")):
            raise ValueError(f"{PROVENANCE}: entry {i} needs path, origin, license, copyright and status")
        if entry["status"] not in STATUSES or entry["origin"] not in ORIGINS:
            raise ValueError(f"{PROVENANCE}: {entry['path']}: unrecognized origin or status")
        if entry["status"] == "unresolved" and not has_text(entry, "note"):
            raise ValueError(f"{PROVENANCE}: {entry['path']}: say what the owner needs to resolve in note")
        if "git_commit" in entry and not (has_text(entry, "git_commit") and
                                          re.fullmatch(r"[0-9a-f]{40}", entry["git_commit"])):
            raise ValueError(f"{PROVENANCE}: {entry['path']}: expected a full gitlink commit")
    return ledger


def match(entries: Iterable[dict], path: str) -> dict | None:
    """Core schema: first match; dir/** is recursive; undelimited patterns are top-level only."""
    for entry in entries:
        pattern = entry["path"]
        if pattern.endswith("/**"):
            if path.startswith(pattern[:-2]):
                return entry
        elif ("/" in pattern or "/" not in path) and fnmatch.fnmatchcase(path, pattern):
            return entry
    return None


def repo_problems(root: Path, entries: list[dict]) -> tuple[int, list[str]]:
    result = subprocess.run(["git", "-C", str(root), "ls-files", "--cached", "--stage", "-z"],
                            capture_output=True, check=True)
    files = result.stdout.decode("utf-8").split("\0")[:-1]
    unresolved = [entry for entry in entries if entry["status"] == "unresolved"]
    problems = []
    for item in files:
        metadata, path = item.split("\t", 1)
        mode, digest, stage = metadata.split()
        entry = match(entries, path)
        dispute = match(unresolved, path)
        if stage != "0":
            problems.append(f"{path}: resolve the unmerged Git index entry")
        elif dispute is not None:
            problems.append(f"{path}: provenance unresolved: {dispute['note']}")
        elif entry is None:
            problems.append(f"{path}: no provenance entry; record its origin, license and status")
        elif mode == "160000" and entry.get("git_commit") != digest:
            problems.append(f"{path}: Git pin {digest} is not recorded; review and update its provenance")
    return len(files), problems


def recipe_index(ledger: dict, section: str) -> dict:
    artifacts = ledger.get("release_artifacts")
    rows = artifacts.get(section) if isinstance(artifacts, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{PROVENANCE}: release_artifacts.{section} must contain recipes")
    recipes = {}
    for i, row in enumerate(rows):
        if (not isinstance(row, dict) or not all(has_text(row, k) for k in ("path", "recipe", "license")) or
                not isinstance(row.get("inputs"), list) or not row["inputs"] or
                not all(isinstance(v, str) and v.strip() for v in row["inputs"]) or
                ("source_path" in row and not has_text(row, "source_path"))):
            raise ValueError(f"{PROVENANCE}: release_artifacts.{section} recipe {i} is incomplete")
        path = row["path"]
        if path in recipes:
            raise ValueError(f"{PROVENANCE}: duplicate release recipe for {path}")
        recipes[path] = row
    return recipes


def check_stage(root: Path, files: list[str], direct_copies: list[str]) -> None:
    """Require a recipe for each staged file. The repo gate governs unresolved rights and inputs."""
    ledger = load(root)
    entries = ledger["entries"]
    artifacts = recipe_index(ledger, "staged")
    recipe_index(ledger, "publication")
    copies = recipe_index(ledger, "direct_copy")
    direct = set(direct_copies)
    problems = []
    for path in files:
        recipe = artifacts.get(path)
        if recipe is not None:
            source_path = recipe.get("source_path")
        elif path in direct and "tracked-source" in copies:
            source_path = path
        else:
            problems.append(f"{path}: no release recipe")
            continue
        if source_path is not None:
            if not (root / source_path).is_file() or match(entries, source_path) is None:
                problems.append(f"{path}: recipe source {source_path} is missing or has no provenance entry")
    if problems:
        raise ValueError("release provenance coverage failed:\n  " + "\n  ".join(problems))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["repo"], help="check all files tracked in the Git index")
    parser.parse_args(argv)
    try:
        count, problems = repo_problems(ROOT, load(ROOT)["entries"])
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ip_audit repo: {error}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"  FAIL {problem}", file=sys.stderr)
    print(f"ip_audit repo: {count} tracked paths checked, {len(problems)} failed")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
