# SPDX-License-Identifier: GPL-3.0-only
"""Isolated Windows witnesses; never import a product DLL or start a game process."""

import _ctypes
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
from queue import Empty, Queue
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
INCUMBENT = "38066870c58f73ccd7751c4fd6d1a44936cdcb32"
TIMEOUT = 15


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def emit(line):
    print(line, flush=True)


def child(root, witness, expected_digest, scenario):
    emit("child-started")
    try:
        request = json.loads((root / "selection.json").read_text(encoding="ascii"))
    except FileNotFoundError:
        emit("handoff-missing")
        return 25
    module_path = root / "inert-module.dll"
    if request["selected"] and digest(module_path) != expected_digest:
        emit("identity-substituted")
        return 26

    probe = subprocess.run([witness, scenario], capture_output=True, text=True, timeout=TIMEOUT)
    emit(probe.stdout.strip())
    if probe.returncode:
        return probe.returncode

    kernel = ctypes.WinDLL("kernel32.dll")
    is_mapped = kernel.GetModuleHandleW
    is_mapped.argtypes = (ctypes.c_wchar_p,)

    module = None
    if request["selected"]:
        with Path("loader-events.txt").open("a", encoding="ascii") as receipt:
            receipt.write("install-attempt\n")
        module = ctypes.WinDLL(str(module_path))
        if module.fixture_start() != 1:
            return 27
    emit(f"running {request['profile']} {request['state']} mapped={int(bool(is_mapped(str(module_path))))}")
    if sys.stdin.readline() != "stop\n":
        return 28
    if module is not None:
        if module.fixture_tick() != 1 or module.fixture_stop() != 1:
            return 29
        if not request["retain"]:
            _ctypes.FreeLibrary(module._handle)
    emit(f"stopped mapped={int(bool(is_mapped(str(module_path))))}")
    return 0


class HostFeasibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform != "win32" or platform.machine().lower() not in {"amd64", "x86_64"} or ctypes.sizeof(ctypes.c_void_p) != 8:
            raise RuntimeError("P3-HOST-001 requires Windows x64 and 64-bit Python")
        compiler = shutil.which(os.environ.get("CXX", "g++"))
        if not compiler:
            raise RuntimeError("P3-HOST-001 requires an x64 Windows g++-compatible compiler (set CXX)")
        scratch = tempfile.TemporaryDirectory(prefix="p3-host-build-")
        cls.addClassCleanup(scratch.cleanup)
        build = Path(scratch.name)
        # No network fallback or recipe repin: fail if the recorded revision is absent.
        header = subprocess.check_output(
            ["git", "show", f"{INCUMBENT}:src/native_activation_policy.h"], cwd=ROOT, timeout=TIMEOUT
        )
        (build / "incumbent_policy.h").write_bytes(header)
        cls.witness, cls.module = build / "admission.exe", build / "inert-module.dll"
        compiler_args = [compiler, "-std=c++20", "-static", str(HERE / "witness.cpp")]
        for output, flags in (
            (cls.witness, ["-I", str(build), "-I", str(ROOT / "src")]),
            (cls.module, ["-shared", "-DBUILD_WITNESS_MODULE"]),
        ):
            subprocess.run([*compiler_args, *flags, "-o", str(output)], check=True, cwd=build, timeout=TIMEOUT)
        cls.module_digest = digest(cls.module)

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="p3-host-session-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.request = self.root / "selection.json"
        self.staged = self.root / "inert-module.dll"
        shutil.copyfile(self.module, self.staged)
        self.set_selection("previous", "marker-kept", selected=False)
        self.previous = self.request.read_bytes()

    def set_selection(self, profile, state, *, selected, retain=False):
        self.request.write_text(json.dumps(dict(profile=profile, state=state, selected=selected, retain=retain)), encoding="ascii")

    def exercise(self, scenario, code, *, ready=None, selected=False):
        run = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.root)))
        loader_receipt = run / "loader-events.txt"
        dll_receipt = run / "dll-events.txt"
        for receipt in (loader_receipt, dll_receipt):
            receipt.touch(exist_ok=False)
        with subprocess.Popen(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(self.root),
             str(self.witness), self.module_digest, scenario],
            cwd=run, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        ) as proc:
            events = []
            received = Queue()

            def collect():
                for line in proc.stdout:
                    received.put(line.rstrip("\n"))
                received.put(None)

            reader = threading.Thread(target=collect)
            reader.start()
            try:
                while (line := received.get(timeout=TIMEOUT)) is not None:
                    events.append(line)
                    if line == ready:
                        self.assertIsNone(proc.poll(), "must still be running at the ready observation")
                        proc.stdin.write("stop\n")
                        proc.stdin.flush()
                self.assertEqual(proc.wait(timeout=TIMEOUT), code, events)
            except Empty:
                self.fail(f"child did not complete the handoff: {events}")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=TIMEOUT)
                reader.join(timeout=TIMEOUT)
            if ready is not None:
                self.assertIn(ready, events)
            # Read both observers after process exit. An attach/unload before a
            # refusal leaves a DLL-owned record even if no handle remains.
            self.assertEqual(loader_receipt.read_text(encoding="ascii").splitlines(),
                             ["install-attempt"] if selected else [])
            self.assertEqual(dll_receipt.read_text(encoding="ascii").splitlines(),
                             ["attach", "start", "turn", "stop"] if selected else [])
            return events

    def test_unsupported_native_start(self):
        self.set_selection("optional", "candidate", selected=True)
        self.assertEqual(self.exercise("incumbent", 23), ["child-started", "native-unsupported"])

    def test_identity_substitution(self):
        self.set_selection("optional", "candidate", selected=True)
        # Same name and length, different bytes, even though the helper staged the authentic file first.
        original = self.staged.read_bytes()
        self.staged.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        self.assertEqual(self.exercise("clear", 26), ["child-started", "identity-substituted"])

    def test_failed_handoff_and_fresh_restoration(self):
        self.assertEqual(digest(self.staged), self.module_digest)
        self.request.unlink()
        self.assertEqual(self.exercise("clear", 25), ["child-started", "handoff-missing"])
        self.request.write_bytes(self.previous)
        self.assertEqual(self.request.read_bytes(), self.previous)
        ready = "running previous marker-kept mapped=0"
        self.assertEqual(self.exercise("clear", 0, ready=ready),
                         ["child-started", "clear clear clear clear", ready, "stopped mapped=0"])

    def test_four_admission_observations_refuse_before_install(self):
        self.set_selection("optional", "candidate", selected=True)
        for scenario, verdicts in {
            "target-substituted": "present clear clear clear",
            "target-unreadable": "unknown clear clear clear",
            "anti-cheat-present": "clear present clear clear",
            "anti-cheat-unreadable": "clear unknown clear clear",
            "isolation-unproven": "clear clear unknown unknown",
            "session-online": "clear clear clear present",
            "session-unreadable": "clear clear clear unknown",
        }.items():
            with self.subTest(scenario=scenario):
                self.assertEqual(self.exercise(scenario, 24), ["child-started", verdicts])

    def test_empty_keeps_the_installed_module_unmapped(self):
        self.assertEqual(digest(self.staged), self.module_digest)
        self.set_selection("empty", "new", selected=False)
        ready = "running empty new mapped=0"
        self.assertEqual(self.exercise("clear", 0, ready=ready),
                         ["child-started", "clear clear clear clear", ready, "stopped mapped=0"])

    def test_selected_positive_control_disposed_or_retained(self):
        for retain in (False, True):
            with self.subTest(retain=retain):
                self.set_selection("optional", "new", selected=True, retain=retain)
                ready = "running optional new mapped=1"
                self.assertEqual(self.exercise("clear", 0, ready=ready, selected=True), [
                    "child-started", "clear clear clear clear", ready, f"stopped mapped={int(retain)}",
                ])


if __name__ == "__main__":
    sys.exit(child(Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]))
