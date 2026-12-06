#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Run the SDK Python verifier on the shared corpus and compare it with expected.tsv.

    python run_python.py --checker <path to sco-plugin-check>

Run generate.py first to create the shared generated/ archives.

The checker is built from the selected Core checkout (see README.md). The Rust test
`crates/scol-plugins/tests/corpus.rs` compares the Rust verifier with the same expected.tsv, so
when both pass the two tools agree on every file.

For a refused archive only the verdict is compared. The Rust error codes are Rust names and the
Python tool has none.

The run reports the selected Core commit and hashes of the verifier, checker source and checker
binary. It compares current behavior, not source hashes from a previous SDK.
"""
import argparse
import hashlib
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_SDK = HERE.parents[2] / "external" / "sco-core" / "sdk"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def core_commit(sdk):
    core = sdk.parent
    top, head = subprocess.check_output(
        ["git", "-C", str(core), "rev-parse", "--show-toplevel", "HEAD"], text=True
    ).splitlines()
    if not core.samefile(top):
        raise ValueError("expected the sdk/ directory of a Core checkout")
    return head


def load_verifier(path):
    spec = importlib.util.spec_from_file_location("sco_plugin_verify", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rows():
    out = []
    for line in (HERE / "expected.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            out.append(line.split("\t"))
    return out


def python_version_tuple(text):
    return tuple(int(part) for part in text.split("."))


def manifest_folder(data):
    """The folder name to hand the checker: the manifest's own id, else 'pilot'."""
    match = re.search(rb"(?m)^id[ \t]*=[ \t]*([^\r\n;# \t]+)", data)
    return match.group(1).decode("utf-8", "replace") if match else "pilot"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sdk", type=Path, default=DEFAULT_SDK,
                    help="sdk/ directory of a local Core checkout (default: the product submodule)")
    ap.add_argument("--checker", required=True, help="sco-plugin-check built from that checkout")
    args = ap.parse_args()

    sdk = args.sdk.resolve()
    tool = sdk / "tools" / "sco-plugin-verify.py"
    checker_src = sdk / "tools" / "sco-plugin-check.c"
    checker = Path(args.checker).resolve()
    try:
        print(f"Core commit: {core_commit(sdk)}")
        for label, path in (("verifier", tool), ("checker source", checker_src), ("checker binary", checker)):
            print(f"{label} SHA-256: {sha256(path)}")
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        ap.error(str(exc))
    verifier = load_verifier(tool)

    bad = []
    ran = skipped = 0
    for kind, name, verdict, code, min_python, desc in rows():
        if kind == "zip":
            archive = HERE / "generated" / f"{name}.zip"
            if not archive.is_file():
                bad.append(f"zip {name}: missing; run generate.py before the parity check")
                continue
            if min_python != "-" and sys.version_info[:2] < python_version_tuple(min_python):
                skipped += 1
                continue
            try:
                verifier.verify_archive(str(archive), checker)
                got = "ok"
            except verifier.VerifyError:
                got = "refuse"
            except Exception as exc:  # a crash is a disagreement, not a verdict
                got = f"crash {type(exc).__name__}: {exc}"
        else:
            data = (HERE / "manifests" / f"{name}.ini").read_bytes()
            proc = subprocess.run([checker, "--manifest-stdin", manifest_folder(data)],
                                  input=data, capture_output=True, timeout=30, check=False)
            if proc.returncode == 0:
                got = "ok"
            elif proc.returncode == 1:
                got = "refuse"
            else:
                got = f"checker exited {proc.returncode}"
        ran += 1
        if got != verdict:
            bad.append(f"{kind} {name}: expected {verdict}, Python gave {got}")
    for line in bad:
        print(line, file=sys.stderr)
    print(f"python tool: {ran} cases run, {skipped} skipped for the Python version, {len(bad)} differ")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
