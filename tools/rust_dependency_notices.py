#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Generate notices for the Windows Rust launcher and menu from the locked release graph."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import file_digest, sha256
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
TARGET = "x86_64-pc-windows-msvc"
RELEASE_ROOTS = {"scol-cli": "sc-offline.exe", "scol-menu": "sc_offline_menu.dll"}
# The release builds the workspace with its default features. Both graph commands and the build
# use these same feature flags; only build and tree take an explicit --workspace selection.
RELEASE_FEATURES: tuple[str, ...] = ()
NOTICE_NAME = "RUST_THIRD_PARTY_NOTICES.txt"
TITLE = f"Third-party Rust notices (format 1; {TARGET})"
LEGAL = re.compile(r"(?:licen[cs]e|copying|unlicense|copyright|notice)(?:[-_. ].*)?", re.I)
TERMS = re.compile(r"(?:licen[cs]e|copying|unlicense)(?:[-_. ].*)?", re.I)
TREE_ROW = re.compile(r"(\d+)([\w-]+) v(\S+)(?: .*)?")


class NoticeError(ValueError):
    pass


def digest(path: Path) -> str:
    with path.open("rb") as src:
        return file_digest(src, "sha256").hexdigest()


def cargo(workspace: Path, *args: str) -> str:
    return subprocess.run(["cargo", *args], cwd=workspace, check=True, stdout=subprocess.PIPE,
                          encoding="utf-8").stdout


def release_graph(metadata: dict, tree: str) -> dict:
    """Intersect metadata's normal-edge closure with Cargo's release feature tree.

    Metadata alone unifies features from additional dev/host uses even after filtering out those
    edge kinds. Cargo tree without those edges resolves the normal target feature set instead.
    Keep workspace selection (as in build), then take only the subtrees of the two shipped roots.
    """
    workspace_ids = set(metadata["workspace_members"])
    packages = {p["id"]: p for p in metadata["packages"]}
    roots = {i for i in workspace_ids if packages[i]["name"] in RELEASE_ROOTS}
    nodes = {n["id"]: n for n in metadata["resolve"]["nodes"]}
    pending = list(roots)
    candidates: dict[tuple[str, str], list[str]] = {}
    visited = set()
    while pending:
        key = pending.pop()
        if key in visited:
            continue
        package = packages[key]
        if any("proc-macro" in target["kind"] for target in package["targets"]):
            continue
        visited.add(key)
        candidates.setdefault((package["name"], package["version"]), []).append(key)
        pending.extend(d["pkg"] for d in nodes[key]["deps"]
                       if any(k["kind"] is None for k in d["dep_kinds"]))

    selected = set()
    selected_root = False
    for row in tree.splitlines():
        if not row:
            continue
        match = TREE_ROW.fullmatch(row)
        if match is None:
            raise NoticeError(f"unexpected cargo tree row: {row!r}")
        depth, name, version = match.groups()
        if depth == "0":
            selected_root = name in RELEASE_ROOTS
        if selected_root:
            matches = candidates.get((name, version), [])
            if len(matches) != 1:
                raise NoticeError(f"{name} {version}: cargo tree identity is absent or ambiguous in cargo metadata")
            selected.add(matches[0])
    if len(roots) != len(RELEASE_ROOTS) or not roots <= selected or not selected - workspace_ids:
        raise NoticeError("cargo did not resolve both shipped Rust roots and their dependencies")

    selected_nodes = []
    for key in sorted(selected):
        node = nodes[key]
        deps = [{**d, "dep_kinds": [k for k in d["dep_kinds"] if k["kind"] is None]}
                for d in node["deps"] if d["pkg"] in selected and any(k["kind"] is None for k in d["dep_kinds"])]
        selected_nodes.append({**node, "deps": deps, "dependencies": sorted({d["pkg"] for d in deps})})
    return {**metadata, "packages": [packages[i] for i in sorted(selected)],
            "workspace_members": sorted(roots), "workspace_default_members": sorted(roots),
            "resolve": {"root": None, "nodes": selected_nodes}}


def check_policy(workspace: Path, graph: dict) -> None:
    # Use the same SPDX evaluator and policy as the release gate (including OR, AND and WITH).
    # Supply the pruned graph so this report cannot pass on policy for some other set of crates.
    with tempfile.TemporaryDirectory(prefix="sco-rust-licenses-") as tmp:
        path = Path(tmp) / "metadata.json"
        path.write_text(json.dumps(graph), encoding="utf-8")
        subprocess.run(["cargo", "deny", "--locked", "--offline", "--metadata-path", str(path),
                        "--config", "deny.toml", "check", "licenses"], cwd=workspace, check=True)


def legal_text(data: bytes, label: str) -> str:
    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError as error:
        raise NoticeError(f"{label}: licence text is not UTF-8") from error
    if not text.strip() or "\0" in text:
        raise NoticeError(f"{label}: empty or invalid licence text")
    return text


def supplemental_texts(sources: list[dict], checksum: str | None, fetched: dict[str, str]):
    for source in sources:
        # A supplement is evidence for one or more exact crates.io archives with omissions,
        # never a substitute for a missing file from any other version or crate.
        if checksum not in source["archives"].values():
            continue
        for name, expected in sorted(source["files"].items()):
            url = source["base_url"] + "/" + name
            if url not in fetched:
                with urlopen(url, timeout=15) as response:
                    data = response.read()
                if sha256(data).hexdigest() != expected:
                    raise NoticeError(f"{url}: upstream licence text hash changed")
                fetched[url] = legal_text(data, url)
            yield url, fetched[url]


def crate_texts(package: dict, sources: list[dict], checksum: str | None, fetched: dict[str, str]):
    root = Path(package["manifest_path"]).parent.resolve()
    texts = {}
    explicit = package["license_file"]
    license_path = root / explicit if explicit else None
    paths = {p for p in root.rglob("*") if LEGAL.fullmatch(p.name) and p.is_file()}
    if license_path is not None:
        paths.add(license_path)
    for path in sorted(paths):
        path = path.resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise NoticeError(f"{package['name']} {package['version']}: invalid licence-file in Cargo package")
        relative = path.relative_to(root).as_posix()
        texts[relative] = legal_text(path.read_bytes(), f"{package['name']}/{relative}")
    has_terms = license_path is not None or any(TERMS.fullmatch(Path(path).name) for path in texts)
    if not has_terms:
        for label, text in supplemental_texts(sources, checksum, fetched):
            texts[label] = text
            has_terms |= bool(TERMS.fullmatch(label.rsplit("/", 1)[-1]))
    if not has_terms:
        raise NoticeError(f"{package['name']} {package['version']}: no recoverable licence text in its Cargo package")
    return texts


def header(workspace: Path, binaries: Path | None) -> list[str]:
    return [TITLE, f"Cargo.lock SHA-256: {digest(workspace / 'Cargo.lock')}",
            f"deny.toml SHA-256: {digest(workspace / 'deny.toml')}",
            *(f"{name} SHA-256: {digest(binaries / name) if binaries is not None else 'not supplied'}"
              for name in RELEASE_ROOTS.values())]


def verify_staged_notices(workspace: Path, staged: Path) -> None:
    path = staged / NOTICE_NAME
    if not path.is_file() or path.is_symlink():
        raise NoticeError(f"{NOTICE_NAME} is missing or not a regular file")
    with path.open("rb") as report:
        for expected in header(workspace, staged):
            if report.readline() != expected.encode("ascii") + b"\n":
                raise NoticeError(f"{NOTICE_NAME}: {expected.split(':', 1)[0]} does not match the package inputs")
        inventory = re.fullmatch(rb"Inventory SHA-256: ([0-9a-f]{64})\n", report.readline())
        if inventory is None:
            raise NoticeError(f"{NOTICE_NAME}: missing inventory SHA-256")
        if file_digest(report, "sha256").hexdigest().encode("ascii") != inventory[1]:
            raise NoticeError(f"{NOTICE_NAME}: inventory SHA-256 does not match its contents")


def render(workspace: Path, binaries: Path | None, crates: list, totals: Counter) -> bytes:
    lines = [f"Registry crates: {len(crates)}", "", "Declared licence expressions:"]
    lines.extend(f"  {count:3}  {expression}" for expression, count in sorted(totals.items()))
    lines += ["", "Crate inventory (build-only tools and dev-dependencies are excluded):"]
    texts: dict[str, int] = {}
    for package, files in crates:
        lines += ["", f"{package['name']} {package['version']} ({package['license']})", f"  Source: {package['source']}"]
        for label, text in files.items():
            number = texts.setdefault(text, len(texts) + 1)
            lines.append(f"  Text {number}: {label}")
    lines += ["", "Licence and notice texts:"]
    for text, number in texts.items():
        lines += ["", f"----- Text {number} -----", text.removesuffix("\n")]
    inventory = ("\n".join(lines) + "\n").encode("utf-8")
    preamble = "\n".join([*header(workspace, binaries), f"Inventory SHA-256: {sha256(inventory).hexdigest()}", ""])
    return preamble.encode("ascii") + inventory


def generate(workspace: Path, out: Path, binaries: Path | None) -> None:
    metadata = json.loads(cargo(workspace, "metadata", "--locked", "--offline", "--format-version", "1",
                                "--filter-platform", TARGET, *RELEASE_FEATURES))
    tree = cargo(workspace, "tree", "--locked", "--offline", "--workspace", "--target", TARGET,
                 "--edges", "normal,no-proc-macro", "--prefix", "depth", "--no-dedupe", "--format", "{p}",
                 *RELEASE_FEATURES)
    graph = release_graph(metadata, tree)
    check_policy(workspace, graph)
    lock = tomllib.loads((workspace / "Cargo.lock").read_text(encoding="utf-8"))
    checksums = {(p["name"], p["version"], p["source"]): p.get("checksum") for p in lock["package"] if "source" in p}
    sources = tomllib.loads((HERE / "rust_notice_sources.toml").read_text(encoding="utf-8"))["source"]
    members = set(metadata["workspace_members"])
    crates = []
    totals: Counter[str] = Counter()
    fetched: dict[str, str] = {}
    for package in sorted(graph["packages"], key=lambda p: (p["name"], p["version"])):
        if package["id"] in members:
            continue
        name, version, source = package["name"], package["version"], package["source"]
        if not source or not source.startswith(("registry+", "sparse+")):
            raise NoticeError(f"{name} {version}: no Cargo registry source for the release inventory")
        if not package["license"]:
            raise NoticeError(f"{name} {version}: no declared licence expression")
        crates.append((package, crate_texts(package, sources, checksums.get((name, version, source)), fetched)))
        totals[package["license"]] += 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(render(workspace, binaries, crates, totals))
    print(f"{len(crates)} registry crate(s), {len(totals)} declared licence expression(s) for {TARGET}:")
    for expression, count in sorted(totals.items()):
        print(f"  {count:3}  {expression}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HERE.parent, help="checkout providing launcher-rs/")
    parser.add_argument("--out", type=Path, required=True, help=f"output licence report, normally {NOTICE_NAME}")
    parser.add_argument("--release-dir", type=Path, help="folder with both built binaries (required for packaging)")
    args = parser.parse_args()
    try:
        generate(args.source.resolve() / "launcher-rs", args.out, args.release_dir)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"rust_dependency_notices: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
