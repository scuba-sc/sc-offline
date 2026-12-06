#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Exercise advancing and selecting a Core revision in local fixture repositories."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import capabilities
from update_core import GENERATED, ROOT, SUBMODULE, git, update


def put(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def commit(root, subject):
    git(root, "add", ".")
    git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", subject)
    return git(root, "rev-parse", "HEAD")


def core_release(root, patch):
    build = f"8.0.{patch}.0"
    put(root, "sdk/VERSION", f"8.0.{patch}\n")
    put(root, "sdk/DEVELOPMENT_VERSION", f"8.0.{patch + 1}-dev.1\n")
    put(root, "include/sco_api.h", f"#define SCO_API_MAJOR 1\n#define SCO_API_MINOR {patch}\n")
    put(root, "include/sc_game_pack.h", f'#define SCO_GAME_PACK_VERSION "1.0.{patch}"\n'
        f'#define SCO_GAME_PACK_VERIFIED_BUILD "{build}"\n')
    put(root, "docs/game/builds.json", json.dumps({"builds": [
        {"build": build, "patch": f"Alpha {patch}", "changelist": patch}]}))
    names = set(capabilities.SWITCH_CAPS) | set(capabilities.DIAGNOSTIC) | set(capabilities.NOT_SET_BY_LAUNCHER)
    put(root, "src/switches.cpp", "\n".join(f'Enabled("{name}");' for name in sorted(names)))
    caps = [name for group in capabilities.SWITCH_CAPS.values() for name in group]
    caps.append(f"fixture.changed.{patch}")
    put(root, "sdk/status_registry.json", json.dumps({"schema_version": 1, "services": [
        {"service": "fixture", "capabilities": [
            {"name": name, "default": "OFF", "evidence_level": "synthetic_only"} for name in caps]}]}))
    return commit(root, f"Core step {patch}")


class UpdateCoreTests(unittest.TestCase):
    def test_fetched_main_and_explicit_commit_regenerate_their_own_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            core, product = (Path(tmp) / name for name in ("core upstream", "product"))
            for repo in (core, product):
                repo.mkdir()
                git(repo, "init", "-b", "main")
            old = core_release(core, 1)
            git(product, "-c", "protocol.file.allow=always", "submodule", "add",
                "-b", "main", core.as_posix(), SUBMODULE)
            for path in ("tools/game_builds.py", "tools/capabilities.py",
                         "launcher/launcher.cpp", "launcher/sc-offline.ini"):
                target = product / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / path, target)
            for path in GENERATED:
                put(product, path, "before\n")
            commit(product, "Initial product pin")
            new = core_release(core, 2)

            update(product, "main")
            self.assertEqual(git(product / SUBMODULE, "rev-parse", "HEAD"), new)
            self.assertEqual(git(product, "rev-parse", f"HEAD:{SUBMODULE}"), old)
            self.assertEqual(git(product, "diff", "--cached", "--name-only"), "")
            facts = json.loads((product / GENERATED[0]).read_text(encoding="utf-8"))
            self.assertEqual((facts["sdk"], facts["plugin_api"]), ("8.0.2", "1.2"))
            builds = json.loads((product / GENERATED[1]).read_text(encoding="utf-8"))
            self.assertEqual(builds["verified_build"], "8.0.2.0")
            self.assertIn("fixture.changed.2", (product / GENERATED[3]).read_text(encoding="utf-8"))

            with self.assertRaisesRegex(SystemExit, "local edits"):
                update(product, old)
            self.assertEqual(git(product / SUBMODULE, "rev-parse", "HEAD"), new)
            commit(product, "Advance product pin")
            update(product, old)
            self.assertEqual(git(product / SUBMODULE, "rev-parse", "HEAD"), old)
            self.assertEqual(json.loads((product / GENERATED[0]).read_text(encoding="utf-8"))["sdk"], "8.0.1")


if __name__ == "__main__":
    unittest.main()
