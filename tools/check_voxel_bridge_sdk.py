#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Isolated optional voxel bridge archive/module/checker proof; never a release composition."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
from check_inspector_sdk import (add_sdk_proof_options, add_windows_toolchain_options, windows_cmake_args,
                                 contained, run, sdk_identity, verify_extract)

ROOT = Path(__file__).resolve().parent.parent


def trace(build, source, sdk, public):
    """Full -M trace, toolchain roots discovered without consumer include flags."""
    rows = json.loads((build / 'compile_commands.json').read_text())
    rows = [r for r in rows if 'CMakeFiles/sc-offline-voxel_bridge.dir/' in r['command']]
    if len(rows) != 1:
        raise AssertionError('Expected exactly one module translation unit')
    for row in rows:
        argv = shlex.split(row['command'])
        i = argv.index('-o'); del argv[i:i+2]; argv.remove('-c')
        probe = [argv[0]]
        i = 1
        while i < len(argv):
            flag = argv[i]
            if flag in ('-arch', '-isysroot', '--sysroot', '-target'):
                probe += argv[i:i+2]; i += 2; continue
            if flag.startswith(('-std=', '-stdlib=', '--sysroot=', '--target=')):
                probe.append(flag)
            i += 1
        result = subprocess.run(probe + ['-E', '-x', 'c++', '-v', '-'], input='',
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        roots = result.stdout.split('#include <...> search starts here:')[-1].split('End of search list.')[0]
        roots = [Path(line.strip().replace(' (framework directory)', '')).resolve()
                 for line in roots.splitlines() if line.strip().startswith('/')]
        if result.returncode or not roots:
            raise AssertionError('No compiler toolchain roots')
        metadata = set()
        if shutil.which('xcrun'):
            metadata.add(Path(run(['xcrun', '--show-sdk-path'], build).stdout.strip()).resolve() / 'SDKSettings.json')
        deps = shlex.split(run(argv + ['-M'], row['directory']).stdout.replace('\\\n', ' '))[1:]
        if not deps:
            raise AssertionError('Empty trace')
        for dep in deps:
            p = Path(dep).resolve()
            if contained(p, sdk):
                allowed = p in public
            elif contained(p, source):
                allowed = contained(p, source / 'plugins/voxel_bridge')
            elif contained(p, ROOT):
                allowed = False
            else:
                allowed = p in metadata or any(contained(p, r) for r in roots)
            if not allowed:
                raise AssertionError('Non-public voxel dependency: ' + p.name)
    print('voxel_bridge: full compiler dependency trace clean (including system headers)')


def main(args):
    work = args.work.resolve()
    if contained(work, ROOT):
        raise AssertionError('Proof must be outside host checkout')
    identity = sdk_identity(args)
    work.mkdir(parents=True, exist_ok=False)
    sdk, public = verify_extract(args.archive.resolve(), args.sums.resolve(), work / 'sdk', identity)
    source = work / 'source'
    shutil.copytree(ROOT / 'plugins/voxel_bridge', source / 'plugins/voxel_bridge')
    (source / 'tools').mkdir(parents=True)
    for name in ('voxel_bridge_workflow_test.cpp', 'workflow_module.h'):
        shutil.copy2(ROOT / 'tools' / name, source / 'tools' / name)
    build = work / 'build'
    configure = ['cmake', '-S', source / 'plugins/voxel_bridge', '-B', build,
                 '-DSCO_SDK_INCLUDE_DIR=' + str(sdk / 'include'), '-DSCO_WORKFLOW_TESTS=ON',
                 '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON']
    configure += windows_cmake_args(args) if os.name == 'nt' else ['-G', 'Unix Makefiles']
    run(configure, work)
    run(['cmake', '--build', build, '--config', 'Release', '--target', 'voxel-bridge-module-test'], work)
    print(run(['ctest', '--test-dir', build, '-C', 'Release', '-R',
               '^voxel-bridge-module-workflow$', '--output-on-failure', '-V'], work).stdout)
    if os.name != 'nt':
        trace(build, source, sdk, public)
    else:
        print('voxel_bridge: MSVC dependency trace NOT VERIFIED')
    stage = work / 'stage'
    run(['cmake', '--install', build, '--config', 'Release', '--prefix', stage, '--component', 'voxel_bridge'], work)
    folder = stage / 'data/plugins/voxel_bridge'
    modules = [p for p in folder.iterdir() if p.suffix in ('.dll', '.so', '.dylib')]
    if len(modules) != 1 or {p.name for p in folder.iterdir()} != {'disabled', 'plugin.ini', modules[0].name}:
        raise AssertionError('Optional install inventory/default mismatch')
    print('voxel_bridge: staged module + manifest + disabled; optional only')
    # Enable ONLY a checker copy, not the installed folder. Folder still equals ID.
    checked = work / 'checker-plugins/voxel_bridge'
    shutil.copytree(folder, checked)
    (checked / 'disabled').unlink()
    manifest = checked / 'plugin.ini'
    manifest.write_text(re.sub(r'(?m)^entry\s*=.*$', 'entry = ' + modules[0].name, manifest.read_text()))
    checker_build = work / 'checker-build'
    configure = ['cmake', '-S', sdk, '-B', checker_build]
    if os.name == 'nt':
        configure += windows_cmake_args(args)
    run(configure, work)
    run(['cmake', '--build', checker_build, '--config', 'Release', '--target', 'sco-plugin-check'], work)
    checker = checker_build / ('Release/sco-plugin-check.exe' if os.name == 'nt' else 'sco-plugin-check')
    output = run([checker, checked, '--invoke', 'voxel_bridge.status'], work).stdout
    print(output)
    for token in ('voxel_bridge.status -> ok', 'G2 relocation not approved', 'OK: 0 failure(s)'):
        if token not in output:
            raise AssertionError('Missing checker proof: ' + token)
    if os.name != 'nt':
        cpp = source / 'plugins/voxel_bridge/voxel_bridge.cpp'
        original = cpp.read_text(); mtime = cpp.stat().st_mtime_ns
        for label, mutant, token in (
            ('private header', '#include "sco/plugins.h"\n', 'sco/plugins.h'),
            ('private host symbol', 'extern void Menu_RequestClearNpcs();\nnamespace { struct Forbidden { Forbidden() { Menu_RequestClearNpcs(); } } forbidden; }\n', 'Menu_RequestClearNpcs')):
            cpp.write_text(original + '\n' + mutant)
            os.utime(cpp, ns=(cpp.stat().st_atime_ns, mtime))
            run(['cmake', '--build', build, '--target', 'clean'], work)
            result = run(['cmake', '--build', build, '--target', 'sc-offline-voxel_bridge'], work, False)
            if not result.returncode or token not in result.stdout:
                raise AssertionError('Boundary did not reject ' + label + '\n' + result.stdout)
            print('voxel_bridge boundary rejected: ' + label)
        cpp.write_text(original)
        foreign = work / 'foreign'; foreign.mkdir()
        (foreign / 'private.h').write_text('#pragma once\n')
        (cpp.parent / 'transitive.h').write_text('#include <private.h>\n')
        cpp.write_text(original + '\n#include "transitive.h"\n')
        cmake = cpp.parent / 'CMakeLists.txt'; original_cmake = cmake.read_text()
        cmake.write_text(original_cmake + '\ntarget_include_directories(sc-offline-voxel_bridge SYSTEM PRIVATE "' + str(foreign) + '")\n')
        run(['cmake', '-S', cpp.parent, '-B', build], work)
        run(['cmake', '--build', build, '--target', 'clean'], work)
        run(['cmake', '--build', build, '--target', 'sc-offline-voxel_bridge'], work)
        try:
            trace(build, source, sdk, public)
        except AssertionError as error:
            if 'private.h' not in str(error):
                raise
            print('voxel_bridge boundary rejected: SYSTEM transitive foreign header')
        else:
            raise AssertionError('Trace admitted SYSTEM transitive foreign header')
        cpp.write_text(original); cmake.write_text(original_cmake); (cpp.parent / 'transitive.h').unlink()
        run(['cmake', '-S', cpp.parent, '-B', build], work)
        run(['cmake', '--build', build, '--target', 'clean'], work)
        run(['cmake', '--build', build, '--target', 'voxel-bridge-module-test'], work)
        print(run(['ctest', '--test-dir', build, '-R', '^voxel-bridge-module-workflow$', '--output-on-failure'], work).stdout)
        trace(build, source, sdk, public)
    print('voxel_bridge development SDK proof: PASS (synthetic; no in-game or cross-process verification)')


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_sdk_proof_options(parser)
    parser.add_argument('--generator', default='Visual Studio 18 2026',
                        choices=('Visual Studio 16 2019', 'Visual Studio 17 2022', 'Visual Studio 18 2026'),
                        help='Windows Visual Studio generator')
    add_windows_toolchain_options(parser)
    return parser.parse_args(argv)


if __name__ == '__main__':
    main(parse_args())
