#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Test a Windows release graph and recovered licence files without installing Cargo packages."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rust_dependency_notices import NoticeError, crate_texts, release_graph


def package(name, kind="lib"):
    return {"id": name, "name": name, "version": "1.0.0", "targets": [{"kind": [kind]}]}


def edge(name, kind=None):
    return {"pkg": name, "dep_kinds": [{"kind": kind, "target": None}]}


class ReleaseNotices(unittest.TestCase):
    def test_release_roots_ignore_dev_build_host_and_workspace_only_crates(self):
        deps = {
            "scol-cli": [edge("both"), edge("test-tool", "dev"), edge("compiler-tool", "build"), edge("derive")],
            "scol-menu": [edge("both"), edge("menu-only")],
            "other-workspace": [edge("other-only")],
            # Metadata resolves this edge through feature unification with a dev use.
            "both": [edge("dev-inflated")],
            "derive": [edge("host-only")],
        }
        names = set(deps) | {d["pkg"] for edges in deps.values() for d in edges}
        metadata = {
            "workspace_members": ["scol-cli", "scol-menu", "other-workspace"],
            "packages": [package(n, "proc-macro" if n == "derive" else "lib") for n in names],
            "resolve": {"nodes": [{"id": n, "deps": deps.get(n, [])} for n in names]},
        }
        tree = ("0other-workspace v1.0.0\n1other-only v1.0.0\n\n"
                "0scol-cli v1.0.0\n1both v1.0.0\n\n"
                "0scol-menu v1.0.0\n1both v1.0.0\n1menu-only v1.0.0\n")
        graph = release_graph(metadata, tree)
        self.assertEqual({p["id"] for p in graph["packages"]}, {"scol-cli", "scol-menu", "both", "menu-only"})
        self.assertEqual({n["id"]: n["dependencies"] for n in graph["resolve"]["nodes"]},
                         {"scol-cli": ["both"], "scol-menu": ["both", "menu-only"], "both": [], "menu-only": []})

    def test_crate_must_have_terms_not_just_a_notice(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            crate = {**package("example"), "manifest_path": str(root / "Cargo.toml"), "license_file": None}
            terms = root / "LICENSE-MIT"
            terms.write_bytes(b"Upstream MIT licence text.\r\n")
            notice = root / "src" / "NOTICE"
            notice.parent.mkdir()
            notice.write_bytes(b"Upstream notice.\n")
            self.assertEqual(crate_texts(crate, [], None, {}),
                             {"LICENSE-MIT": "Upstream MIT licence text.\n", "src/NOTICE": "Upstream notice.\n"})
            terms.unlink()
            with self.assertRaisesRegex(NoticeError, "example 1.0.0: no recoverable licence text"):
                crate_texts(crate, [], None, {})


if __name__ == "__main__":
    unittest.main()
