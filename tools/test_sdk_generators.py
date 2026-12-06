#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Exercise real proof CLI defaults/overrides through the first CMake invocation."""
import importlib.util
import hashlib
import json
import zipfile
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

SDK_VERSION = '9.8.7-dev.6'
SDK_ROOT = 'sco-sdk-' + SDK_VERSION
SDK_SOURCE = 'a' * 40
SDK_DIGEST = '1' * 64
SDK_ARGS = ['--sdk-version', SDK_VERSION, '--sdk-source', SDK_SOURCE,
            '--sdk-sha256', SDK_DIGEST, '--sdk-profile', 'legacy']


def proof_args(root):
    return ['--archive', str(root / (SDK_ROOT + '.zip')), '--sums', str(root / 'SHA256SUMS'),
            '--work', str(root / 'proof'), *SDK_ARGS]


def package_fixture(root, overrides=None, *, unlisted=False, duplicate=False):
    versioned = {'sdk_version': SDK_VERSION, 'source_sha': SDK_SOURCE}
    records = {
        'COMPATIBILITY.json': {'profile': 'legacy', 'core_sdk_version': SDK_VERSION,
                               'source_commits': {'core': SDK_SOURCE, 'game-sc': SDK_SOURCE}},
        'sdk-catalogue.json': versioned,
        'sdk-guides.json': versioned,
        'sdk-workflows.json': versioned,
    }
    records.update(overrides or {})
    files = {'include/sco_api.h': b'fixture', 'VERSION': SDK_VERSION.encode('ascii') + b'\n'}
    files.update({name: json.dumps(value).encode() for name, value in records.items() if value is not None})
    rows = [f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name, data in files.items()]
    if unlisted:
        files['unlisted'] = b'not covered by the package inventory'
    if duplicate:
        rows.append(rows[0])
    archive, sums = root / (SDK_ROOT + '.zip'), root / 'SHA256SUMS'
    with zipfile.ZipFile(archive, 'w') as zip_file:
        for name, data in files.items():
            zip_file.writestr(f'{SDK_ROOT}/{name}', data)
        zip_file.writestr(f'{SDK_ROOT}/SHA256SUMS', ''.join(rows))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    sums.write_text(f'{digest}  {archive.name}\n', encoding='ascii')
    return archive, sums, (SDK_ROOT, digest, SDK_SOURCE, 'legacy')


class Configured(Exception):
    def __init__(self, command):
        self.command = [str(arg) for arg in command]


def first_configure(command, cwd):
    raise Configured(command)


def proof_module(feature):
    spec = importlib.util.spec_from_file_location('generator_' + feature, TOOLS / ('check_' + feature + '_sdk.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GeneratorSelection(unittest.TestCase):
    def test_linux_loadout_sanitizer_uses_selected_clang_runtime(self):
        import check_inspector_sdk as module
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            compiler = root / 'build/CMakeFiles/3.31/CMakeCXXCompiler.cmake'
            compiler.parent.mkdir(parents=True)
            compiler.write_text('set(CMAKE_CXX_COMPILER "/fixture/clang++")\n'
                                'set(CMAKE_CXX_COMPILER_ID "Clang")\n')
            runtime = root / 'runtime with spaces/libclang_rt.asan-x86_64.so'
            runtime.parent.mkdir()
            runtime.touch()
            with patch.object(module.sys, 'platform', 'linux'), \
                 patch.object(module.os, 'uname', return_value=SimpleNamespace(machine='x86_64'), create=True), \
                 patch.object(module, 'run', return_value=SimpleNamespace(stdout=str(runtime))) as run:
                flags = module.linux_clang_sanitizer_options(root / 'build', root)
                self.assertIn('-DCMAKE_MODULE_LINKER_FLAGS=-shared-libasan', flags)
                self.assertIn('-DCMAKE_BUILD_RPATH=' + str(runtime.parent), flags)
                run.assert_called_once_with(['/fixture/clang++', '-print-file-name=' + runtime.name], root)
                runtime.unlink()
                with self.assertRaisesRegex(RuntimeError, 'runtime is unavailable'):
                    module.linux_clang_sanitizer_options(root / 'build', root)
            compiler.write_text('set(CMAKE_CXX_COMPILER "/fixture/g++")\n'
                                'set(CMAKE_CXX_COMPILER_ID "GNU")\n')
            with patch.object(module.sys, 'platform', 'linux'), patch.object(module, 'run') as run:
                self.assertEqual(module.linux_clang_sanitizer_options(root / 'build', root), [])
                run.assert_not_called()

    def test_posix_dependency_trace_flag_is_compiler_specific(self):
        from check_inspector_sdk import posix_dependency_trace_flags
        self.assertEqual(posix_dependency_trace_flags('Debian clang version 19.1.7'), [])
        self.assertEqual(posix_dependency_trace_flags('Apple clang version 16.0.0'), [])
        self.assertEqual(posix_dependency_trace_flags('gcc version 14.2.0'),
                         ['-fno-canonical-system-headers'])

    def test_compiler_system_symlink_header_stays_in_known_search_root(self):
        from check_inspector_sdk import compiler_system_dependency
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            system = root / 'compiler' / 'include'
            project = root / 'checkout'
            outside = root / 'uapi' / 'types.h'
            system.mkdir(parents=True)
            project.mkdir()
            outside.parent.mkdir()
            outside.write_text('// toolchain-owned header\n')
            system_header = system / 'types.h'
            system_header.symlink_to(outside)
            project_header = project / 'types.h'
            project_header.symlink_to(outside)
            self.assertTrue(compiler_system_dependency(system_header, [system]))
            self.assertFalse(compiler_system_dependency(project_header, [system]))

    def test_default_matches_hosted_toolchain_and_override_reaches_configure(self):
        for feature in ('inspector', 'npc', 'build', 'loadout'):
            for requested in (None, 'Visual Studio 17 2022'):
                with self.subTest(feature=feature, requested=requested), tempfile.TemporaryDirectory() as temp:
                    module = proof_module(feature)
                    root = Path(temp)
                    argv = proof_args(root)
                    if requested:
                        argv += ['--generator', requested]
                    args = module.parse_args(argv)
                    expected = requested or 'Visual Studio 18 2026'
                    self.assertEqual(args.generator, expected)
                    with patch.object(module, 'os', SimpleNamespace(name='nt')), \
                         patch.object(module, 'verify_extract', return_value=(root / 'sdk', set())), \
                         patch.object(module, 'run', side_effect=first_configure), \
                         self.assertRaises(Configured) as caught:
                        module.main(args)
                    command = caught.exception.command
                    self.assertEqual(command[command.index('-G') + 1], expected)
                    self.assertEqual(command[command.index('-A') + 1], 'x64')

    def test_npc_configure_uses_verified_include_not_archive_coordinates(self):
        with tempfile.TemporaryDirectory() as temp:
            module = proof_module('npc')
            root = Path(temp)
            args = module.parse_args(proof_args(root))
            sdk = root / 'verified' / SDK_ROOT
            with patch.object(module, 'verify_extract', return_value=(sdk, set())) as verify, \
                 patch.object(module, 'run', side_effect=first_configure), \
                 self.assertRaises(Configured) as caught:
                module.main(args)
            command = caught.exception.command
            self.assertIn('-DSCO_SDK_INCLUDE_DIR=' + str(sdk / 'include'), command)
            self.assertFalse(any(arg.startswith(('-DSCO_SDK_VERSION=', '-DSCO_SDK_SHA256=', '-DSCO_SDK_ARCHIVE='))
                                 for arg in command))
            verify.assert_called_once_with(args.archive.resolve(), args.sums.resolve(), args.work.resolve() / 'sdk',
                                           (SDK_ROOT, SDK_DIGEST, SDK_SOURCE, 'legacy'))

    def test_loadout_isolated_copy_contains_only_needed_shared_picker(self):
        with tempfile.TemporaryDirectory() as temp:
            module = proof_module('loadout')
            root = Path(temp)
            args = module.parse_args(proof_args(root))
            with patch.object(module, 'verify_extract', return_value=(root / 'sdk', set())), \
                 patch.object(module, 'run', side_effect=first_configure), \
                 self.assertRaises(Configured):
                module.main(args)
            source = root / 'proof/source'
            picker = source / 'plugins/picker.h'
            self.assertEqual(picker.read_bytes(), (TOOLS.parent / 'plugins/picker.h').read_bytes())
            from check_inspector_sdk import own_source
            self.assertTrue(own_source(picker, source, 'loadout', ()))
            unrelated = source / 'plugins/unrelated.h'
            unrelated.write_text('// not allowed\n')
            self.assertFalse(own_source(unrelated, source, 'loadout', ()))

    @unittest.skipUnless(shutil.which('cmake'), 'CMake required for configure refusal')
    def test_missing_snapshot_contract_refuses_configure_before_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sdk = root / 'sdk'
            (sdk / 'include').mkdir(parents=True)
            (sdk / 'SHA256SUMS').write_text('')
            for name in ('sco_api.h', 'sc_actors.h', 'sc_entities.h', 'sc_spatial.h'):
                (sdk / 'include' / name).write_text('// synthetic header fixture\n')
            configured = subprocess.run(['cmake', '-S', str(TOOLS.parent / 'plugins'), '-B', str(root / 'build'),
                                         '-DSCO_SDK_INCLUDE_DIR=' + str(sdk / 'include'),
                                         '-DSCO_ADDITIONAL_FEATURES=OFF'], capture_output=True, text=True, timeout=60)
            self.assertNotEqual(configured.returncode, 0)
            self.assertIn('SDK public header missing: sc_actor_stats.h', configured.stdout + configured.stderr)

    def test_feature_entrypoints_refuse_missing_identity_before_work(self):
        modules = (
            'check_build_sdk.py', 'check_crew_sdk.py', 'check_discord_sdk.py',
            'check_inspector_sdk.py', 'check_loadout_sdk.py', 'check_mining_sdk.py',
            'check_npc_sdk.py', 'check_quantum_sdk.py', 'check_spawn_sdk.py',
            'check_teleport_sdk.py', 'check_titanlink_sdk.py', 'check_voxel_bridge_sdk.py',
            'contracts_sdk_check.py',
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for tool in modules:
                with self.subTest(tool=tool):
                    extra = ['--slice', 'read'] if tool == 'contracts_sdk_check.py' else []
                    command = [sys.executable, str(TOOLS / tool), *proof_args(root)[:6], *extra]
                    result = subprocess.run(command, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    for flag in SDK_ARGS[::2]:
                        self.assertIn(flag, result.stderr.rsplit('required:', 1)[-1])
                    self.assertFalse((root / 'proof').exists())

    def test_invalid_development_identity_precedes_extraction_or_configure(self):
        cases = (('--sdk-version', '9.8.7'), ('--sdk-sha256', 'z' * 64), ('--sdk-source', 'a' * 12))
        for flag, bad in cases:
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as temp:
                module = proof_module('inspector')
                args = module.parse_args([*proof_args(Path(temp)), flag, bad])
                with patch.object(module, 'verify_extract') as extract, patch.object(module, 'run') as run:
                    with self.assertRaisesRegex(AssertionError, 'Invalid ' + flag):
                        module.main(args)
                    extract.assert_not_called()
                    run.assert_not_called()
                    self.assertFalse(args.work.exists())

    def test_feature_entrypoints_reject_archive_digest_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / (SDK_ROOT + '.zip')
            archive.write_bytes(b'not matching')
            (root / 'SHA256SUMS').write_text(f'{SDK_DIGEST}  {archive.name}\n', encoding='ascii')
            for feature in ('npc', 'inspector', 'loadout', 'discord', 'crew', 'spawn', 'build',
                            'mining', 'teleport', 'quantum', 'contracts', 'titanlink', 'voxel_bridge'):
                with self.subTest(feature=feature):
                    tool = 'contracts_sdk_check.py' if feature == 'contracts' else f'check_{feature}_sdk.py'
                    extra = ['--slice', 'economy'] if feature == 'contracts' else []
                    work = root / feature
                    result = subprocess.run([sys.executable, str(TOOLS / tool), *proof_args(root),
                                             '--work', str(work), *extra], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('SDK archive SHA256 mismatch', result.stderr)
                    self.assertFalse((work / 'sdk').exists())

    def test_development_source_profile_and_version_metadata_are_bound(self):
        from check_inspector_sdk import verify_extract
        sources = {'core': SDK_SOURCE, 'game-sc': SDK_SOURCE}
        compat = {'profile': 'legacy', 'core_sdk_version': SDK_VERSION, 'source_commits': sources}
        cases = [
            ({'COMPATIBILITY.json': None}, 'metadata missing'),
            ({'COMPATIBILITY.json': {**compat, 'profile': 'core'}}, 'profile mismatch'),
            ({'COMPATIBILITY.json': {key: value for key, value in compat.items() if key != 'profile'}},
             'profile mismatch'),
            ({'COMPATIBILITY.json': {**compat, 'source_commits': {**sources, 'core': 'b' * 40}}},
             'source mismatch'),
            ({'COMPATIBILITY.json': {**compat, 'source_commits': {'core': SDK_SOURCE}}}, 'source mismatch'),
            ({'COMPATIBILITY.json': {**compat, 'core_sdk_version': '9.8.7'}}, 'version mismatch'),
            ({'sdk-guides.json': {'sdk_version': SDK_VERSION, 'source_sha': 'b' * 40}}, 'source mismatch'),
            ({'sdk-catalogue.json': {'sdk_version': '9.8.7', 'source_sha': SDK_SOURCE}}, 'version mismatch'),
            ({'sdk-workflows.json': None}, 'metadata missing'),
        ]
        for overrides, error in cases:
            with self.subTest(overrides=overrides), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                archive, sums, identity = package_fixture(root, overrides)
                with self.assertRaisesRegex(AssertionError, error):
                    verify_extract(archive, sums, root / 'out', identity)

    def test_verified_extraction_has_exact_inventory(self):
        from check_inspector_sdk import verify_extract
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive, sums, identity = package_fixture(root)
            sdk, headers = verify_extract(archive, sums, root / 'out', identity)
            self.assertEqual(headers, {(sdk / 'include/sco_api.h').resolve()})
            for options, error in (({'unlisted': True}, 'not covered by its SHA256SUMS'),
                                   ({'duplicate': True}, 'Duplicate SDK checksum entry')):
                with self.subTest(options=options):
                    archive, sums, identity = package_fixture(root, **options)
                    with self.assertRaisesRegex(AssertionError, error):
                        verify_extract(archive, sums, root / 'bad', identity)
                    shutil.rmtree(root / 'bad')


if __name__ == '__main__':
    unittest.main(verbosity=2)
