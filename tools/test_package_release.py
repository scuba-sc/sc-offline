#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for tools/package_release.py on a synthetic source tree and synthetic build outputs.

    python3 tools/test_package_release.py

No game, no real binaries, no network: the "exes" are small byte strings. This proves the folder
layout, the manifest and the zip round trip; it does not prove that any binary works.
"""
from collections import Counter
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from rust_dependency_notices import NOTICE_NAME, render

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("package_release", HERE / "package_release.py")
assert spec and spec.loader
pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr)

COMMIT = "0123456789abcdef0123456789abcdef01234567"
PROFILE = {
    "schema": 1,
    "profiles": {
        "synthetic": {
            "plugins": [
                {"id": "alpha", "artifact_dir": "built/alpha", "module": "alpha.dll", "disabled": False},
                {"id": "beta", "artifact_dir": "built/beta", "module": "beta.dll", "disabled": True},
            ],
            "excluded": {"gamma": "synthetic reason"},
        }
    },
}


LAUNCHER_PAGE = """# Launcher
In the package: [features](features.md#part-one), [the top page](../README.md), [security](../SECURITY.md#reporting)
and [contributing](../CONTRIBUTING.md). A page only on the web site is not a file, and `[code](../nothing.md)` is code.
Not in the package: [plugin page](../plugins/alpha/README.md#usage), [tools folder](../tools/),
[Core header](../external/sco-core/include/sc_x.h#L10)
and [creative](../external/sc-creative/README.md). Web: [site](https://example.com/a) and [mail](mailto:a@example.com).
[inside](#launcher)

```
[fenced](../plugins/alpha/README.md)
```

[ref]: ../tools/check.py
"""


def put(path: Path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


class PackageRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.src = base / "source"
        self.out = base / "out"
        self.art = base / "artifacts"
        self.bin = base / "bin"
        put(self.src / "src/version.h", '#pragma once\n#define SCO_VERSION  "0.8.0"\n')
        put(self.src / "launcher/sc-offline.ini", "# ini\nmenu = imgui\n")
        put(self.src / "launcher/sc-offline.sh", "#!/bin/sh\n")
        for name in ("README.md", "CHANGELOG.md", "LICENSE", "THIRD_PARTY_NOTICES.md"):
            put(self.src / name, name)
        put(self.src / "docs/launcher.md", LAUNCHER_PAGE)
        put(self.src / "docs/features.md", "# Features\n## Part one\n")
        put(self.src / "SECURITY.md", "security\n")
        put(self.src / "CONTRIBUTING.md", "contributing\n")
        put(self.src / "plugins/alpha/README.md", "# Alpha\n## Usage\n")
        put(self.src / "tools/check.py", "pass\n")
        put(self.src / "data/items.txt", "items")
        put(self.src / "data/outfits.txt", "outfits")
        put(self.src / "data/loadout_slots.txt", "loadout slots")
        put(self.src / "plugins/loadout/lists-plugin.ini", "id = loadout_lists\nkind = data\n")
        put(self.src / "data/ships.txt", "ships")
        put(self.src / "data/npcs.txt", "npcs")
        put(self.src / "data/locations.txt", "locations")
        put(self.src / "data/buildables.txt", "player-owned buildables")
        put(self.src / "data/plugins/build_catalog/plugin.ini", "id = build_catalog\nkind = data\n")
        for plugin, disabled in (("alpha", False), ("beta", True)):
            folder = self.art / "built" / plugin
            manifest = f"id = {plugin}\nkind = native\nentry = {plugin}.dll\n"
            put(folder / "plugin.ini", manifest)
            # The product keeps each plugin's manifest (and its disabled marker) under data/plugins.
            put(self.src / "data/plugins" / plugin / "plugin.ini", manifest)
            if disabled:
                put(self.src / "data/plugins" / plugin / "disabled", "")
            put(folder / f"{plugin}.dll", f"module {plugin}")
            if disabled:
                put(folder / "disabled", "")
        put(self.bin / "sc-offline.exe", b"MZ rust launcher")
        put(self.bin / "classic.exe", b"MZ classic launcher")
        put(self.bin / "sc_offline_menu.dll", b"MZ rust menu")
        workspace = self.src / "launcher-rs"
        put(workspace / "Cargo.lock", "version = 4\n")
        put(workspace / "deny.toml", '[licenses]\nallow = ["MIT"]\n')
        self.notices = self.bin / NOTICE_NAME
        package = {"name": "fixture", "version": "1.0.0", "license": "MIT", "source": "registry+https://example.invalid"}
        put(self.notices, render(workspace, self.bin, [(package, {"LICENSE-MIT": "Fixture licence text.\n"})], Counter(MIT=1)))
        put(self.bin / "dinput8.dll", b"MZ mod")
        put(self.bin / "dinput8-rust-menu.dll", b"MZ mod with the rust menu hook")
        self.profile = base / "profiles.json"
        self.profile.write_text(json.dumps(PROFILE), encoding="utf-8")
        self.ledger = self.src / pr.provenance_tool.PROVENANCE
        ledger = pr.provenance_tool.load(ROOT)
        for path in ("data/plugins/alpha/alpha.dll", "data/plugins/beta/beta.dll"):
            ledger["release_artifacts"]["staged"].append({
                "path": path, "recipe": "Copy test module from the build fixture.",
                "license": "GPL-3.0-only", "inputs": ["synthetic test build output"],
            })
        put(self.ledger, json.dumps(ledger))

    def tearDown(self):
        self.tmp.cleanup()

    def argv(self, *extra, tag="v0.8.0"):
        return ["--tag", tag, "--out", str(self.out), "--source", str(self.src),
                "--rust-exe", str(self.bin / "sc-offline.exe"), "--classic-exe", str(self.bin / "classic.exe"),
                "--menu-dll", str(self.bin / "sc_offline_menu.dll"), "--rust-notices", str(self.notices),
                "--dinput8", str(self.bin / "dinput8.dll"),
                "--dinput8-rust-menu", str(self.bin / "dinput8-rust-menu.dll"),
                "--artifact-root", str(self.art), "--profile", "synthetic", "--profile-file", str(self.profile),
                "--commit", COMMIT, *extra]

    def pkg(self):
        return self.out / "sc-offline-v0.8.0"

    def test_layout_manifest_and_zip(self):
        self.assertEqual(pr.main(self.argv()), 0)
        pkg = self.pkg()
        self.assertEqual((pkg / "sc-offline.exe").read_bytes(), b"MZ rust launcher")
        self.assertEqual((pkg / "sc-offline-classic.exe").read_bytes(), b"MZ classic launcher")
        self.assertEqual((pkg / "sc_offline_menu.dll").read_bytes(), b"MZ rust menu")
        self.assertEqual((pkg / "dinput8.dll").read_bytes(), b"MZ mod")
        self.assertEqual((pkg / "dinput8-rust-menu.dll").read_bytes(), b"MZ mod with the rust menu hook")
        for name in ("sc-offline.ini", "sc-offline.sh", "README.md", "CHANGELOG.md", "LICENSE",
                     "THIRD_PARTY_NOTICES.md", "SECURITY.md", "CONTRIBUTING.md", "docs/launcher.md", "data/items.txt",
                     "manifest.json"):
            self.assertTrue((pkg / name).is_file(), name)
        # The legacy list is player-owned: only the build_catalog pack carries it in the release.
        self.assertFalse((pkg / "data/buildables.txt").exists())
        self.assertEqual((pkg / "data/plugins/build_catalog/lists/buildables.txt").read_bytes(), b"player-owned buildables")
        self.assertEqual((pkg / "data/plugins/picker_catalog/lists/ships.txt").read_bytes(), b"ships")
        self.assertEqual((pkg / "data/plugins/picker_catalog/lists/npcs.txt").read_bytes(), b"npcs")
        self.assertEqual((pkg / "data/plugins/locations_catalog/lists/locations.txt").read_bytes(), b"locations")
        # The loadout plugin's list pack: its own manifest and three lists, and no buildables (build_catalog has it).
        loadout = pkg / "data/plugins/loadout_lists"
        self.assertEqual((loadout / "plugin.ini").read_bytes(), b"id = loadout_lists\nkind = data\n")
        self.assertEqual({p.name for p in (loadout / "lists").iterdir()}, {"items.txt", "outfits.txt", "loadout_slots.txt"})
        self.assertEqual((loadout / "lists/items.txt").read_bytes(), b"items")
        self.assertEqual((loadout / "lists/outfits.txt").read_bytes(), b"outfits")
        self.assertEqual((loadout / "lists/loadout_slots.txt").read_bytes(), b"loadout slots")
        self.assertTrue((pkg / "data/plugins/alpha/alpha.dll").is_file())
        self.assertFalse((pkg / "data/plugins/alpha/disabled").exists())
        self.assertTrue((pkg / "data/plugins/beta/disabled").is_file())
        self.assertFalse((pkg / "data/plugins/gamma").exists())
        manifest = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["format"], manifest["version"], manifest["tag"], manifest["commit"]),
                         (1, "0.8.0", "v0.8.0", COMMIT))
        listed = {entry["path"] for entry in manifest["files"]}
        for name in ("sc-offline.exe", "sc-offline-classic.exe", "sc_offline_menu.dll", "dinput8.dll",
                     "dinput8-rust-menu.dll", NOTICE_NAME):
            self.assertIn(name, listed)
        self.assertEqual((pkg / NOTICE_NAME).read_bytes(), self.notices.read_bytes())
        self.assertNotIn("manifest.json", listed)
        archive = self.out / "sc-offline-v0.8.0.zip"
        with zipfile.ZipFile(archive) as z:
            names = set(z.namelist())
            self.assertEqual(names, {f"sc-offline-v0.8.0/{p}" for p in listed | {"manifest.json"}})
            mode = z.getinfo("sc-offline-v0.8.0/sc-offline.sh").external_attr >> 16
            self.assertEqual(mode & 0o111, 0o111)

    def test_refuses_missing_or_stale_rust_notices(self):
        args = pr.parser().parse_args(self.argv())
        data = self.notices.read_bytes()
        self.notices.unlink()
        with self.assertRaisesRegex(pr.PackageError, NOTICE_NAME):
            pr.build(args)
        self.assertFalse(self.pkg().exists())
        self.notices.write_bytes(data)
        put(self.bin / "sc_offline_menu.dll", b"MZ another build")
        with self.assertRaisesRegex(ValueError, "sc_offline_menu.dll SHA-256 does not match"):
            pr.build(args)
        self.assertFalse(self.pkg().exists())

    def test_refuses_truncated_rust_inventory(self):
        report = self.notices.read_bytes()
        preamble, _, _ = report.partition(b"Declared licence expressions:\n")
        self.notices.write_bytes(preamble)
        with self.assertRaisesRegex(ValueError, "inventory SHA-256 does not match its contents"):
            pr.build(pr.parser().parse_args(self.argv()))
        self.assertFalse(self.pkg().exists())

    def test_links_outside_the_package_become_absolute_at_the_tag(self):
        self.assertEqual(pr.main(self.argv()), 0)
        page = (self.pkg() / "docs/launcher.md").read_text(encoding="utf-8")
        repo = "https://github.com/scuba-sc/sc-offline"
        # kept: the target is in the package (anchors untouched)
        for kept in ("(features.md#part-one)", "(../README.md)", "(../SECURITY.md#reporting)",
                     "(../CONTRIBUTING.md)", "(#launcher)", "(https://example.com/a)", "(mailto:a@example.com)"):
            self.assertIn(kept, page)
        # rewritten: not in the package, anchor kept, a folder as tree
        self.assertIn(f"({repo}/blob/v0.8.0/plugins/alpha/README.md#usage)", page)
        self.assertIn(f"({repo}/tree/v0.8.0/tools)", page)
        self.assertIn("(https://github.com/scuba-sc/sco-core/blob/main/include/sc_x.h#L10)", page)
        self.assertIn("(https://github.com/scuba-sc/sc-creative/blob/main/README.md)", page)
        self.assertIn(f"[ref]: {repo}/blob/v0.8.0/tools/check.py", page)
        # untouched: code spans and fenced blocks
        self.assertIn("`[code](../nothing.md)`", page)
        self.assertIn("[fenced](../plugins/alpha/README.md)", page)
        # the repository's own page is not changed
        self.assertEqual((self.src / "docs/launcher.md").read_text(encoding="utf-8"), LAUNCHER_PAGE)
        # no page the package keeps has a relative link that does not resolve
        tree = self.pkg()
        for md in tree.rglob("*.md"):
            for _line, _start, _end, target in pr.markdown_links(md.read_text(encoding="utf-8")):
                parts = pr.split_target(target)
                if parts is None:
                    continue
                resolved = pr.resolve_in_root(md.relative_to(tree).as_posix(), parts[0])
                self.assertIsNotNone(resolved, (md, target))
                self.assertTrue((tree / resolved).exists(), (md, target))

    def test_security_and_contributing_ship(self):
        self.assertEqual(pr.main(self.argv()), 0)
        pkg = self.pkg()
        self.assertEqual((pkg / "SECURITY.md").read_bytes(), b"security\n")
        self.assertEqual((pkg / "CONTRIBUTING.md").read_bytes(), b"contributing\n")
        manifest = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        listed = {entry["path"] for entry in manifest["files"]}
        self.assertIn("SECURITY.md", listed)
        self.assertIn("CONTRIBUTING.md", listed)
        # the manifest records the rewritten page, so the folder and the zip agree with it
        entry = next(e for e in manifest["files"] if e["path"] == "docs/launcher.md")
        self.assertEqual(entry["sha256"], hashlib.sha256((pkg / "docs/launcher.md").read_bytes()).hexdigest())

    def test_a_link_to_a_file_that_exists_nowhere_fails_the_build(self):
        put(self.src / "docs/launcher.md", "a [broken](../no-such-file.md) link\n")
        self.assertEqual(pr.main(self.argv()), 1)
        self.assertFalse(self.pkg().exists())

    def test_no_zip_builds_the_folder_only(self):
        self.assertEqual(pr.main(self.argv("--no-zip")), 0)
        self.assertTrue(self.pkg().is_dir())
        self.assertFalse((self.out / "sc-offline-v0.8.0.zip").exists())

    def test_tag_must_match_version_h_and_leaves_nothing_behind(self):
        self.assertEqual(pr.main(self.argv(tag="v0.8.1")), 1)
        self.assertFalse((self.out / "sc-offline-v0.8.1").exists())

    def test_release_candidate_tag_builds_a_folder_and_zip_named_for_it(self):
        put(self.src / "src/version.h", '#pragma once\n#define SCO_VERSION  "0.8.0-rc.1"\n')
        self.assertEqual(pr.main(self.argv(tag="v0.8.0-rc.1")), 0)
        pkg = self.out / "sc-offline-v0.8.0-rc.1"
        self.assertTrue(pkg.is_dir())
        # the update check looks for exactly sc-offline-<tag>.zip on the release
        self.assertTrue((self.out / "sc-offline-v0.8.0-rc.1.zip").is_file())
        manifest = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["version"], manifest["tag"]), ("0.8.0-rc.1", "v0.8.0-rc.1"))
        self.assertFalse((self.out / "sc-offline-v0.8.0").exists())

    def test_release_candidate_and_final_tags_are_not_interchangeable(self):
        put(self.src / "src/version.h", '#pragma once\n#define SCO_VERSION  "0.8.0-rc.1"\n')
        self.assertEqual(pr.main(self.argv(tag="v0.8.0")), 1)
        self.assertFalse((self.out / "sc-offline-v0.8.0").exists())
        put(self.src / "src/version.h", '#pragma once\n#define SCO_VERSION  "0.8.0"\n')
        self.assertEqual(pr.main(self.argv(tag="v0.8.0-rc.1")), 1)
        self.assertFalse((self.out / "sc-offline-v0.8.0-rc.1").exists())

    def test_bad_tag_missing_binary_and_existing_folder(self):
        self.assertEqual(pr.main(self.argv(tag="0.8.0")), 1)
        (self.bin / "classic.exe").unlink()
        self.assertEqual(pr.main(self.argv()), 1)
        self.assertFalse(self.pkg().exists())
        put(self.bin / "classic.exe", b"MZ classic launcher")
        self.assertEqual(pr.main(self.argv()), 0)
        self.assertEqual(pr.main(self.argv()), 1)  # the folder exists now

    def test_second_game_dll_is_required_and_must_not_be_empty(self):
        (self.bin / "dinput8-rust-menu.dll").unlink()
        self.assertEqual(pr.main(self.argv()), 1)
        self.assertFalse(self.pkg().exists())
        put(self.bin / "dinput8-rust-menu.dll", b"")
        self.assertEqual(pr.main(self.argv()), 1)
        self.assertFalse(self.pkg().exists())
        argv = self.argv()
        at = argv.index("--dinput8-rust-menu")
        del argv[at:at + 2]
        with self.assertRaises(SystemExit):  # argparse: the option is required
            pr.main(argv)

    def test_empty_binary_is_refused(self):
        put(self.bin / "sc_offline_menu.dll", b"")
        self.assertEqual(pr.main(self.argv()), 1)
        self.assertFalse(self.pkg().exists())

    def test_plugin_disabled_marker_mismatch_is_refused(self):
        (self.art / "built/beta/disabled").unlink()
        self.assertEqual(pr.main(self.argv()), 1)
        self.assertFalse(self.pkg().exists())

    def test_new_plugin_payload_cannot_borrow_source_directory_coverage(self):
        profile = json.loads(self.profile.read_text(encoding="utf-8"))
        profile["profiles"]["synthetic"]["plugins"][0]["extra_files"] = ["extra.txt"]
        self.profile.write_text(json.dumps(profile), encoding="utf-8")
        put(self.art / "built/alpha/extra.txt", "unrecorded artifact")
        with self.assertRaisesRegex(ValueError, r"data/plugins/alpha/extra\.txt: no release recipe"):
            pr.build(pr.parser().parse_args(self.argv()))
        self.assertFalse(self.pkg().exists())

    def test_no_plugins_still_stages_data_packs(self):
        self.assertEqual(pr.main(self.argv("--no-plugins", "--no-zip")), 0)
        self.assertFalse((self.pkg() / "data/plugins/alpha/alpha.dll").exists())
        self.assertTrue((self.pkg() / "data/plugins/build_catalog/plugin.ini").is_file())

    def test_bad_commit_is_refused(self):
        argv = self.argv()
        argv[argv.index("--commit") + 1] = "not-a-sha"
        self.assertEqual(pr.main(argv), 1)

    def test_release_job_uses_the_script_with_the_same_file_set(self):
        workflow = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
        step = workflow.split("name: Package sc-offline-<tag>.zip", 1)[1].split("name: Create Release", 1)[0]
        for token in ("tools/package_release.py", "--rust-exe", "--classic-exe", "--menu-dll", "--dinput8", "--dinput8-rust-menu",
                      "--check-tree", "rust-launcher-release"):
            self.assertTrue(token in step or token in workflow, token)
        self.assertEqual([name for _, name in pr.BINARIES],
                         ["sc-offline.exe", "sc-offline-classic.exe", "sc_offline_menu.dll", "dinput8.dll",
                          "dinput8-rust-menu.dll"])

    def test_rust_launcher_job_uses_the_remapping_build_script(self):
        workflow = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
        job = workflow.split("  rust-launcher:", 1)[1].split("\n  launcher-mcp:", 1)[0]
        self.assertIn("python ../tools/build_rust_release.py --target-dir target", job)
        self.assertNotIn("run: cargo build --locked --release --workspace", job)
        self.assertIn("tools/build_rust_release.py", (HERE / "package_release.py").read_text(encoding="utf-8"))

    def test_repository_has_every_top_level_file_the_package_copies(self):
        for src, _ in pr.TOP_FILES:
            self.assertTrue((ROOT / src).is_file(), src)

    def test_real_data_staging_matches_the_tracked_files(self):
        """Stage the real docs/ and data/ of this checkout: the buildables list moves, nothing else is lost."""
        out = Path(self.tmp.name) / "real"
        pr.stage_data(ROOT, out)
        tracked = pr.tracked(ROOT, "data", exclude=(pr.LEGACY_BUILDABLES,))
        for rel in tracked:
            self.assertTrue((out / rel).is_file(), rel)
        self.assertFalse((out / "data/buildables.txt").exists())
        self.assertTrue((out / "data/plugins/build_catalog/lists/buildables.txt").is_file())
        for rel in pr.tracked(ROOT, "docs"):
            self.assertEqual((out / rel).read_bytes(), (ROOT / rel).read_bytes(), rel)
        pack = out / "data/plugins/loadout_lists"
        self.assertEqual({p.name for p in (pack / "lists").iterdir()}, {"items.txt", "outfits.txt", "loadout_slots.txt"})
        self.assertEqual((pack / "plugin.ini").read_bytes(), (ROOT / "plugins/loadout/lists-plugin.ini").read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
