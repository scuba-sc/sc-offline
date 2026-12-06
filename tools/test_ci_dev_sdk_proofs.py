#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Development SDK runner admits only the chosen Core identity and dispatches the requested proofs."""
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('dev_proofs', TOOLS / 'ci-dev-sdk-proofs.py')
PROOFS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROOFS)


class DevelopmentSDKProofs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='offline-dev-proof-test-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.core, self.assets, self.work = (self.root / name for name in ('selected Core', 'assets', 'proofs'))
        self.version = '9.8.7-dev.6'
        self.core.mkdir()
        (self.core / 'sdk').mkdir()
        (self.core / 'sdk/DEVELOPMENT_VERSION').write_text(self.version + '\n', encoding='ascii')
        git = ['git', '-C', str(self.core)]
        subprocess.run(git + ['init', '--quiet', '--object-format=sha1'], check=True)
        subprocess.run(git + ['add', 'sdk/DEVELOPMENT_VERSION'], check=True)
        subprocess.run(git + ['-c', 'user.name=Synthetic SDK fixture', '-c', 'user.email=fixture@example.invalid',
                              '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'fixture'], check=True)
        self.commit = subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip()

        (self.assets / 'first').mkdir(parents=True)
        self.archive = self.assets / 'first' / f'sco-sdk-{self.version}.zip'
        blob = b'synthetic fixture to exercise artifact admission before consumer execution'
        self.archive.write_bytes(blob)
        self.digest = hashlib.sha256(blob).hexdigest()
        self.sums = self.archive.parent / 'SHA256SUMS'
        self.sums.write_text(f'{self.digest}  {self.archive.name}\n', encoding='ascii')
        self.record('core-source.sha', self.commit)
        self.record('sdk-version.txt', self.version)
        self.record('sdk-sha256.txt', self.digest)

    def record(self, name, value):
        (self.assets / name).write_text(value + '\n', encoding='ascii')

    def refuse(self, message):
        result = subprocess.run([sys.executable, str(TOOLS / 'ci-dev-sdk-proofs.py'),
                                 str(self.assets), str(self.work), '--core', str(self.core),
                                 '--feature', 'inspector'], text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stdout)
        self.assertFalse(self.work.exists())

    def test_archive_and_external_sums_must_match_receipt(self):
        self.record('sdk-sha256.txt', '0' * 64)
        self.refuse('development SDK archive digest mismatch')
        self.record('sdk-sha256.txt', self.digest)
        self.sums.write_text(f'{"0" * 64}  {self.archive.name}\n', encoding='ascii')
        self.refuse('development SDK archive digest mismatch')

    def test_receipt_must_match_selected_commit_and_committed_version(self):
        self.record('core-source.sha', '0' * 40)
        self.refuse('development SDK identity does not match selected Core checkout')
        self.record('core-source.sha', self.commit)
        self.record('sdk-version.txt', '9.8.7-dev.7')
        self.refuse('development SDK identity does not match selected Core checkout')
        self.record('sdk-version.txt', '9.8.7')
        self.refuse('invalid development SDK version')

    def test_explicit_core_and_only_requested_features(self):
        calls = []
        with patch.dict(os.environ, SCO_CORE_DIR=str(self.root / 'unused')), \
             patch.object(PROOFS, 'subprocess', SimpleNamespace(run=lambda command, *, check: calls.append(command))):
            PROOFS.main([str(self.assets), str(self.work), '--core', str(self.core),
                         '--feature', 'titanlink', 'voxel_bridge', '--feature', 'contracts'])
        expected = ('check_titanlink_sdk.py', 'check_voxel_bridge_sdk.py', 'contracts_sdk_check.py')
        self.assertEqual(tuple(command[1].name for command in calls), expected)
        for command in calls:
            self.assertEqual(command[command.index('--archive') + 1], self.archive)
            self.assertEqual(command[command.index('--sdk-source') + 1], self.commit)
            self.assertNotIn('--candidate', command)
        self.assertEqual(calls[-1][-2:], ['--slice', 'read'])

    def test_default_group_keeps_creative_and_loadout_staging(self):
        calls = []

        def capture(command, *, check):
            calls.append(command)
            if command[1].name == 'check_loadout_sdk.py':
                (self.work / 'loadout/sdk' / self.archive.stem / 'include/scosdk').mkdir(parents=True)

        product = self.root / 'product'
        creative = product / 'external/sc-creative/tools/check_creative_sdk.py'
        creative.parent.mkdir(parents=True)
        creative.touch()
        with patch.dict(os.environ, SCO_CORE_DIR=str(self.core)), patch.object(PROOFS, 'ROOT', product), \
             patch.object(PROOFS, 'subprocess', SimpleNamespace(run=capture)):
            PROOFS.main([str(self.assets), str(self.work)])
        names = tuple(command[1].name for command in calls)
        self.assertEqual(names, ('check_npc_sdk.py', 'check_inspector_sdk.py', 'check_loadout_sdk.py',
                                 'check_creative_sdk.py', 'check_discord_sdk.py', 'check_crew_sdk.py',
                                 'check_spawn_sdk.py', 'check_build_sdk.py', 'check_mining_sdk.py',
                                 'check_teleport_sdk.py', 'check_quantum_sdk.py', 'contracts_sdk_check.py',
                                 'test_loadout_list_staging.py'))
        creative_call = calls[names.index('check_creative_sdk.py')]
        self.assertEqual(creative_call[1], creative)
        self.assertEqual(creative_call[-3:], ['--candidate', '--archive-sha256', self.digest])
        self.assertEqual(calls[-1][calls[-1].index('--sdk-include') + 1],
                         self.work / 'loadout/sdk' / self.archive.stem / 'include')


if __name__ == '__main__':
    unittest.main()
