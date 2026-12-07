#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Build/check/install inspector from a verified development SDK, outside the host.

Pass the package archive, its adjacent SHA256SUMS and its expected identity.
POSIX also proves compiler dependency traces and source-mutation controls.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
DEVELOPMENT_VERSION_PATTERN = r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)-dev\.[1-9][0-9]*'
SDK_PROFILE = 'legacy'


def _unique_json_object(pairs):
    """Build a JSON object while rejecting duplicate keys at every nesting level."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON object key: ' + key)
        result[key] = value
    return result


def add_windows_toolchain_options(parser):
    parser.add_argument('--toolset', help='Explicit Visual Studio toolset (CMake -T)')
    parser.add_argument('--try-compile-config', help='Configuration for CMake try_compile probes only')


def windows_cmake_args(args):
    # Call only on Windows. Keep the original x64 and Release proof semantics;
    # try_compile configuration does not change build, test, install or CRT flags.
    options = ['-G', args.generator, '-A', 'x64']
    if getattr(args, 'toolset', None):
        options += ['-T', args.toolset]
    if getattr(args, 'try_compile_config', None):
        options += ['-DCMAKE_TRY_COMPILE_CONFIGURATION=' + args.try_compile_config]
    return options


def run(argv, cwd, success=True):
    p = subprocess.run([str(x) for x in argv], cwd=cwd, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, input="")
    if success and p.returncode:
        raise RuntimeError(p.stdout)
    return p


def linux_clang_sanitizer_options(build, work):
    """Link sanitizer test modules to Clang's shared runtime on Linux."""
    if not sys.platform.startswith('linux'):
        return []
    compiler_files = list((build / 'CMakeFiles').glob('*/CMakeCXXCompiler.cmake'))
    if len(compiler_files) != 1:
        raise RuntimeError('Cannot identify the configured C++ compiler for sanitizer proof')
    metadata = compiler_files[0].read_text(encoding='utf-8')
    identity = re.search(r'^set\(CMAKE_CXX_COMPILER_ID "([^"]+)"\)', metadata, re.M)
    compiler = re.search(r'^set\(CMAKE_CXX_COMPILER "([^"]+)"\)', metadata, re.M)
    if not identity or not compiler:
        raise RuntimeError('Incomplete CMake compiler metadata for sanitizer proof')
    if identity.group(1) != 'Clang':
        return []
    library = 'libclang_rt.asan-' + os.uname().machine + '.so'
    runtime = Path(run([compiler.group(1), '-print-file-name=' + library], work).stdout.strip())
    if not runtime.is_absolute() or not runtime.is_file():
        raise RuntimeError('Clang shared AddressSanitizer runtime is unavailable')
    return ['-DCMAKE_MODULE_LINKER_FLAGS=-shared-libasan',
            '-DCMAKE_EXE_LINKER_FLAGS=-fsanitize=address,undefined -shared-libasan',
            '-DCMAKE_BUILD_RPATH=' + str(runtime.parent)]


def contained(path, root):
    return path == root or root in path.parents


def compiler_system_dependency(dependency, search_roots):
    """Accept dependencies named under compiler roots, including distro header symlinks.

    Linux distributions may place a symlink under /usr/include whose target lives
    in a sibling UAPI directory. Project and SDK dependencies remain resolved and
    checked against their exact allowed roots.
    """
    lexical = Path(os.path.abspath(dependency))
    resolved = lexical.resolve()
    for root in search_roots:
        lexical_root = Path(os.path.abspath(root))
        if contained(lexical, lexical_root) or contained(resolved, lexical_root.resolve()):
            return True
    return False


def posix_dependency_trace_flags(compiler_probe):
    """Use GCC's spelling-preservation flag only with GCC, never with Clang."""
    compiler = compiler_probe.lower()
    if 'clang version' in compiler:
        return []
    if 'gcc version' in compiler:
        return ['-fno-canonical-system-headers']
    return []


def add_sdk_proof_options(parser, *, require_identity=True):
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--sums', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True, help='New directory outside checkout')
    parser.add_argument('--sdk-version', required=require_identity, help='Exact development SDK version')
    parser.add_argument('--sdk-sha256', required=require_identity, help='Expected archive SHA-256')
    parser.add_argument('--sdk-source', required=require_identity, help='Exact full Core source commit')
    parser.add_argument('--sdk-profile', required=require_identity, choices=(SDK_PROFILE,))


def sdk_identity(args):
    if not re.fullmatch(DEVELOPMENT_VERSION_PATTERN, args.sdk_version or ''):
        raise AssertionError('Invalid --sdk-version: expected a development SDK version')
    digest = (args.sdk_sha256 or '').lower()
    if not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise AssertionError('Invalid --sdk-sha256: expected a SHA-256 digest')
    if not re.fullmatch(r'[0-9a-f]{40}', args.sdk_source or ''):
        raise AssertionError('Invalid --sdk-source: expected a full lowercase Core commit')
    if args.sdk_profile != SDK_PROFILE:
        raise AssertionError(f'Invalid --sdk-profile: expected {SDK_PROFILE}')
    return 'sco-sdk-' + args.sdk_version, digest, args.sdk_source, args.sdk_profile


def core_development_identity(core):
    git = ['git', '-C', str(core)]
    if subprocess.check_output(git + ['rev-parse', '--show-prefix'], text=True).strip():
        raise AssertionError(f'Expected the root of the selected Core checkout: {core}')
    commit = subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip()
    version = subprocess.check_output(
        git + ['show', f'{commit}:sdk/DEVELOPMENT_VERSION'], text=True).strip()
    if not re.fullmatch(DEVELOPMENT_VERSION_PATTERN, version):
        raise AssertionError('Invalid development SDK version in selected Core checkout')
    return commit, version


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def checksum_rows(path):
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        row = line.split(None, 1)
        if len(row) != 2 or not re.fullmatch(r'[0-9a-f]{64}', row[0]):
            raise AssertionError(f'Malformed SHA256SUMS row in {path}')
        digest, name = row
        yield digest, name.removeprefix('*')


def safe_sdk_path(name):
    return ('\\' not in name and ':' not in name
            and all(part not in ('', '.', '..') for part in name.split('/')))


def verify_extract(archive, sums, destination, identity):
    sdk_root, sdk_sha256, source, profile = identity
    if archive.name != sdk_root + '.zip':
        raise AssertionError(f'Expected SDK archive {sdk_root}.zip, got {archive.name}')
    hashes = [digest for digest, name in checksum_rows(sums) if name == archive.name]
    if hashes != [sdk_sha256] or sha256_file(archive) != sdk_sha256:
        raise AssertionError('SDK archive SHA256 mismatch')
    sdk = (destination / sdk_root).resolve()
    with zipfile.ZipFile(archive) as z:
        members = set()
        for item in z.infolist():
            if not item.filename.startswith(sdk_root + '/'):
                raise AssertionError('Unexpected SDK archive root: ' + item.filename)
            name = item.filename[len(sdk_root) + 1:]
            path = (sdk / name).resolve()
            if not safe_sdk_path(name) or not contained(path, sdk):
                raise AssertionError('Unsafe SDK archive path: ' + item.filename)
            if path in members:
                raise AssertionError('Duplicate SDK archive path: ' + item.filename)
            members.add(path)
        z.extractall(destination)
    public, listed = set(), set()
    for digest, name in checksum_rows(sdk / 'SHA256SUMS'):
        path = (sdk / name).resolve()
        if not safe_sdk_path(name) or not contained(path, sdk) or not path.is_file() or sha256_file(path) != digest:
            raise AssertionError('Extracted SDK checksum mismatch: ' + name)
        if path in listed:
            raise AssertionError('Duplicate SDK checksum entry: ' + name)
        listed.add(path)
        if name.startswith('include/'):
            public.add(path)
    extracted = {p.resolve() for p in sdk.rglob('*') if p.is_file()} - {(sdk / 'SHA256SUMS').resolve()}
    if extracted != listed:
        raise AssertionError('Extracted SDK files not covered by its SHA256SUMS: ' +
                             ', '.join(sorted(str(p) for p in extracted ^ listed)))

    def metadata(name):
        path = (sdk / name).resolve()
        if path not in listed:
            raise AssertionError('Development SDK identity metadata missing from inventory: ' + name)
        try:
            data = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique_json_object)
        except (ValueError, OSError) as error:
            raise AssertionError('Invalid development SDK identity metadata: ' + name) from error
        if not isinstance(data, dict):
            raise AssertionError('Invalid development SDK identity metadata: ' + name)
        return data

    version = sdk_root.removeprefix('sco-sdk-')
    version_file = (sdk / 'VERSION').resolve()
    compatibility = metadata('COMPATIBILITY.json')
    if (version_file not in listed or version_file.read_text(encoding='utf-8').strip() != version
            or compatibility.get('core_sdk_version') != version):
        raise AssertionError('Development SDK version mismatch')
    commits = compatibility.get('source_commits')
    if compatibility.get('profile') != profile:
        raise AssertionError('Development SDK profile mismatch')
    if not isinstance(commits, dict) or commits.get('core') != source or commits.get('game-sc') != source:
        raise AssertionError('Development SDK source mismatch')
    for name in ('sdk-catalogue.json', 'sdk-guides.json', 'sdk-workflows.json'):
        record = metadata(name)
        if record.get('source_sha') != source:
            raise AssertionError('Development SDK source mismatch: ' + name)
        if record.get('sdk_version') != version:
            raise AssertionError('Development SDK version mismatch: ' + name)
    if not public:
        raise AssertionError('Empty SDK header inventory')
    print(f'Development SDK archive {sdk_root}: SHA256 {sdk_sha256} OK; extracted inventory verified')
    return sdk, public


def own_source(p, source, feature, shared):
    # A feature's own folder, the shared picker header, and only the sibling folders it names.
    allowed = [source / 'plugins' / feature] + [source / 'plugins' / s for s in shared]
    return (any(contained(p, d) for d in allowed) or p == source / 'plugins/picker.h') and p.is_file()


def trace_posix(build, source, sdk, public, feature="inspector", shared=()):
    commands = json.loads((build / 'compile_commands.json').read_text(),
                          object_pairs_hook=_unique_json_object)
    commands = [c for c in commands if any(t in c['command'] for t in
                (f'CMakeFiles/sco-feature-{feature}.dir/', f'CMakeFiles/sc-offline-{feature}.dir/'))]
    if len(commands) != 2:
        raise AssertionError(f'Expected two {feature} translation units')
    for command in commands:
        argv = shlex.split(command['command'])
        i = argv.index('-o'); del argv[i:i + 2]
        argv.remove('-c')
        # Include system-marked dependencies too. Discover the same compiler's toolchain.
        # Do not bless plugin-supplied -I/-isystem directories as toolchain roots.
        # Ask the compiler with only target/sysroot/standard selection retained.
        probe_argv = [argv[0]]
        i = 1
        while i < len(argv):
            flag = argv[i]
            if flag in ('-arch', '-isysroot', '--sysroot', '-target'):
                probe_argv.extend(argv[i:i + 2]); i += 2; continue
            if flag.startswith(('-std=', '-stdlib=', '--sysroot=', '--target=')):
                probe_argv.append(flag)
            i += 1
        probe = run(probe_argv + ['-E', '-x', 'c++', '-v', '-'], command['directory']).stdout
        section = probe.split('#include <...> search starts here:')[-1].split('End of search list.')[0]
        system = []
        for line in section.splitlines():
            text = line.strip().replace(' (framework directory)', '')
            if text and Path(text).is_absolute():
                p = Path(os.path.abspath(text))
                resolved = p.resolve()
                if not contained(resolved, sdk) and not contained(resolved, source) and not contained(resolved, ROOT):
                    system.append(p)
        if not system:
            raise AssertionError('Compiler toolchain include roots not discovered')
        metadata = set()
        if shutil.which("xcrun"):
            sysroot = Path(run(["xcrun", "--show-sdk-path"], build).stdout.strip()).resolve()
            metadata.add(sysroot / "SDKSettings.json")
        # Keep the compiler's spelling for system headers. Some Clang builds
        # canonicalize -M paths through distro symlinks (for example asm/types.h)
        # into a UAPI directory outside the compiler's listed include roots.
        # We still resolve every path before checking SDK/project boundaries, so
        # a project or SDK symlink cannot use this option to escape its root.
        deps = shlex.split(run(argv + ['-M'] + posix_dependency_trace_flags(probe),
                               command['directory']).stdout.replace('\\\n', ' '))[1:]
        if not deps:
            raise AssertionError('Empty compiler dependency trace')
        for dep in deps:
            lexical = Path(os.path.abspath(dep))
            p = lexical.resolve()
            if contained(p, sdk):
                ok = p in public
            elif contained(p, ROOT):
                ok = False
            elif contained(p, source):
                ok = own_source(p, source, feature, shared)
            else:
                ok = p in metadata or compiler_system_dependency(lexical, system)
            if not ok:
                raise AssertionError(f'Non-public {feature} dependency: ' + p.name)
    print(f'{feature}: two full compiler dependency traces clean (including system headers)')


def trace_windows(build, source, sdk, public, feature="inspector", shared=()):
    total = 0
    for target in (f"sco-feature-{feature}", f"sc-offline-{feature}"):
        directory = build / "dependencies" / target
        roots = [Path(p.strip()).resolve() for p in
                 (directory / "toolchain.txt").read_text(encoding="utf-8-sig").splitlines() if p.strip()]
        if not roots:
            raise AssertionError("Empty evaluated MSVC IncludePath")
        expected_sources = _msvc_target_sources(build, target)
        expected = Counter(_source_key(p) for p in expected_sources)
        expected_paths = {_source_key(p): p for p in expected_sources}
        traces = sorted(directory.rglob("*.json"))
        if not traces:
            raise AssertionError(f"Missing MSVC {feature} traces for {target}")
        seen = Counter()
        for trace in traces:
            resolved_trace = trace.resolve()
            if resolved_trace.parent != directory.resolve():
                raise AssertionError(f"Unexpected MSVC {feature} trace path: {trace.name}")
            try:
                document = json.loads(trace.read_text(encoding="utf-8-sig"),
                                      object_pairs_hook=_unique_json_object)
            except (OSError, UnicodeError, ValueError) as error:
                raise AssertionError(f"Malformed MSVC {feature} trace: {trace.name}") from error
            if not isinstance(document, dict):
                raise AssertionError(f"Malformed MSVC {feature} trace document: {trace.name}")
            misplaced = {"ImportedHeaderUnits", "ImportedModules"}.intersection(document)
            if misplaced:
                fields = ", ".join(sorted(misplaced))
                raise AssertionError(f"Misplaced MSVC {feature} dependency fields outside Data: {fields}")
            if set(document) != {"Version", "Data"}:
                raise AssertionError(f"Malformed MSVC {feature} trace top-level fields: {trace.name}")
            if document["Version"] != "1.2":
                raise AssertionError(f"Unsupported MSVC {feature} sourceDependencies version: {document['Version']!r}")
            data = document["Data"]
            if not isinstance(data, dict):
                raise AssertionError(f"Malformed MSVC {feature} v1.2 trace Data: {trace.name}")
            required_data = {"Source", "ProvidedModule", "Includes", "ImportedHeaderUnits", "ImportedModules"}
            if set(data) != required_data:
                missing_data = required_data - set(data)
                extra_data = set(data) - required_data
                if missing_data:
                    fields = ", ".join(sorted(missing_data))
                    raise AssertionError(f"Malformed MSVC {feature} v1.2 trace missing Data fields: {fields}")
                fields = ", ".join(sorted(extra_data))
                raise AssertionError(f"Malformed MSVC {feature} v1.2 trace has unknown Data fields: {fields}")
            if not isinstance(data["Source"], str):
                raise AssertionError(f"Malformed MSVC {feature} trace Source: {trace.name}")
            provided_module = data["ProvidedModule"]
            if provided_module is not None and not isinstance(provided_module, str):
                raise AssertionError(f"Malformed MSVC {feature} ProvidedModule: {trace.name}")
            if isinstance(provided_module, str) and provided_module != provided_module.strip():
                raise AssertionError(f"Malformed MSVC {feature} ProvidedModule: {trace.name}")
            if provided_module:
                raise AssertionError(f"Unsupported MSVC {feature} provided module: {trace.name}")
            for field in ("ImportedHeaderUnits", "ImportedModules"):
                imported = data[field]
                if not isinstance(imported, list):
                    raise AssertionError(f"Malformed MSVC {feature} {field} trace: {trace.name}")
                if imported:
                    raise AssertionError(f"Unsupported MSVC {feature} {field} dependencies: {trace.name}")
            includes = data.get("Includes")
            if not isinstance(includes, list) or not includes or any(not isinstance(p, str) for p in includes):
                raise AssertionError(f"Empty or malformed MSVC include trace: {trace.name}")
            traced_source = _msvc_trace_file(data["Source"], feature, "source")
            source_key = _source_key(traced_source)
            if source_key not in expected:
                raise AssertionError(f"Unexpected MSVC {feature} trace source: {traced_source.name}")
            seen[source_key] += 1
            if seen[source_key] > expected[source_key]:
                raise AssertionError(f"Duplicate MSVC {feature} trace source: {traced_source.name}")
            for p in [traced_source, *(_msvc_trace_file(path, feature, "include") for path in includes)]:
                if contained(p, sdk):
                    ok = p in public
                elif contained(p, ROOT):
                    ok = False
                elif contained(p, source):
                    ok = own_source(p, source, feature, shared)
                else:
                    ok = any(contained(p, d) for d in roots)
                if not ok:
                    raise AssertionError(f"Non-public {feature} dependency: " + p.name)
        missing = {key: count - seen[key] for key, count in expected.items() if seen[key] < count}
        if missing:
            names = ", ".join(sorted(f"{expected_paths[key].name} ({count} missing)"
                                     for key, count in missing.items()))
            raise AssertionError(f"Missing MSVC {feature} traces for {target}: {names}")
        total += sum(seen.values())
    print(f"{feature}: {total} full MSVC compiler dependency traces clean")


def _source_key(path):
    """Canonical comparison key for compiler paths, including Windows case folding."""
    return os.path.normcase(os.path.abspath(str(Path(path).resolve())))


def _msvc_trace_file(value, feature, label):
    """Resolve one file path emitted by MSVC, rejecting blank and incomplete entries."""
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise AssertionError(f"Malformed MSVC {feature} {label} path")
    path = Path(value)
    if not path.is_absolute():
        raise AssertionError(f"Non-absolute MSVC {feature} {label} path: {path.name}")
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as error:
        raise AssertionError(f"Missing MSVC {feature} {label} file: {path.name}") from error
    if not resolved.is_file():
        raise AssertionError(f"Non-file MSVC {feature} {label} path: {path.name}")
    return resolved


def _inventory_source(path, base, target):
    if not isinstance(path, str) or not path.strip() or path != path.strip():
        raise AssertionError(f"Malformed MSVC target source path: {target}")
    if "$(" in path or "%(" in path:
        raise AssertionError(f"Unresolved MSVC target source path: {path}")
    candidate = Path(path)
    if not candidate.is_absolute():
        if not base.is_absolute():
            raise AssertionError(f"Non-absolute MSVC source inventory base: {target}")
        candidate = base / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as error:
        raise AssertionError(f"Missing MSVC target source: {candidate.name}") from error
    if not resolved.is_file():
        raise AssertionError(f"Non-file MSVC target source: {candidate.name}")
    return resolved


def _msvc_target_sources(build, target):
    """Read a target's source inventory from generated CMake metadata.

    Visual Studio generators do not consistently emit compile_commands.json, so
    prefer their target project when present. Ninja and Makefile generators expose
    the same inventory through compile_commands.json.
    """
    project = build / (target + ".vcxproj")
    sources = []
    if project.is_file():
        try:
            document = ET.parse(project)
        except (OSError, ET.ParseError) as error:
            raise AssertionError(f"Malformed MSVC target source inventory: {project.name}") from error
        for item in document.iter():
            if item.tag.rsplit("}", 1)[-1] != "ClCompile":
                continue
            include = item.attrib.get("Include")
            if not include:
                continue
            if "$(" in include or "%(" in include:
                raise AssertionError(f"Unresolved MSVC target source path: {include}")
            sources.append(_inventory_source(include, project.parent.resolve(), target))
    else:
        compile_commands = build / "compile_commands.json"
        if not compile_commands.is_file():
            raise AssertionError(f"Missing MSVC target source inventory: {target}")
        try:
            commands = json.loads(compile_commands.read_text(encoding="utf-8-sig"),
                                  object_pairs_hook=_unique_json_object)
        except (OSError, UnicodeError, ValueError) as error:
            raise AssertionError("Malformed MSVC compile_commands.json") from error
        if not isinstance(commands, list):
            raise AssertionError("Malformed MSVC compile_commands.json")
        marker = re.compile(r"CMakeFiles[/\\]" + re.escape(target) + r"\.dir[/\\]", re.I)
        config_marker = re.compile(r"CMakeFiles[/\\]" + re.escape(target) +
                                   r"\.dir[/\\](Debug|Release|RelWithDebInfo|MinSizeRel)[/\\]", re.I)
        config_definition = re.compile(
            r"(?:CMAKE_INTDIR|CMAKE_BUILD_TYPE)(?:=|:STRING=)[\"\\]*(Debug|Release|RelWithDebInfo|MinSizeRel)", re.I)
        for command in commands:
            if not isinstance(command, dict):
                raise AssertionError("Malformed MSVC compile_commands.json entry")
            text = command.get("command", "")
            if not isinstance(text, str):
                text = ""
            arguments = command.get("arguments", [])
            if not isinstance(arguments, list):
                raise AssertionError("Malformed MSVC compile_commands.json arguments")
            text += " " + " ".join(str(arg) for arg in arguments)
            if not marker.search(text):
                continue
            config = config_marker.search(text) or config_definition.search(text)
            if config and config.group(1).lower() != "release":
                continue
            filename = command.get("file")
            if not isinstance(filename, str):
                raise AssertionError(f"Missing source in MSVC compile command for {target}")
            directory = command.get("directory")
            if not isinstance(directory, str) or not Path(directory).is_absolute():
                raise AssertionError(f"Missing absolute directory in MSVC compile command for {target}")
            sources.append(_inventory_source(filename, Path(directory), target))
    if not sources:
        raise AssertionError(f"Empty MSVC target source inventory: {target}")
    return sources


def main(args):
    work = args.work.resolve()
    if contained(work, ROOT):
        raise AssertionError("Inspector proof must live outside the host checkout")
    identity = sdk_identity(args)
    work.mkdir(parents=True, exist_ok=False)
    sdk, public = verify_extract(args.archive.resolve(), args.sums.resolve(), work / 'sdk', identity)
    source = work / 'source'
    (source / 'plugins').mkdir(parents=True)
    shutil.copy2(ROOT / 'plugins/CMakeLists.txt', source / 'plugins/CMakeLists.txt')
    for feature in ('npc', 'inspector'):
        shutil.copytree(ROOT / 'plugins' / feature, source / 'plugins' / feature)
    (source / 'tools').mkdir()
    for name in ('inspector_test.cpp', 'npc_workflow_test.cpp', 'workflow_module.h', 'panel_dump.h'):
        shutil.copy2(ROOT / 'tools' / name, source / 'tools' / name)
    build = work / 'plugin-build'
    configure = ['cmake', '-S', source / 'plugins', '-B', build,
                 '-DSCO_SDK_INCLUDE_DIR=' + str(sdk / 'include'), '-DSCO_WORKFLOW_TESTS=ON',
                 '-DSCO_ADDITIONAL_FEATURES=OFF',
                 '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON', '-DSCO_INSPECTOR_DEPENDENCY_TRACE=ON']
    if os.name == 'nt':
        configure += windows_cmake_args(args)
    else:
        configure += ['-G', 'Unix Makefiles']
    run(configure, work)
    run(['cmake', '--build', build, '--config', 'Release', '--target',
         'sc-offline-inspector', 'inspector-test', 'inspector-module-test'], work)
    p = run(['ctest', '--test-dir', build, '-C', 'Release', '-R',
             '^inspector-(module-)?workflow$', '--output-on-failure', '-V'], work)
    print(p.stdout)
    trace = trace_windows if os.name == 'nt' else trace_posix
    trace(build, source, sdk, public)
    stage = work / 'stage'
    run(['cmake', '--install', build, '--config', 'Release', '--prefix', stage, '--component', 'inspector'], work)
    folder = stage / 'data/plugins/inspector'
    modules = [p for p in folder.iterdir() if p.suffix in ('.dll', '.so', '.dylib')]
    if len(modules) != 1 or (folder / 'disabled').exists():
        raise AssertionError('Inspector install inventory/default mismatch')
    manifest = folder / 'plugin.ini'
    if os.name != 'nt':
        manifest.write_text(re.sub(r'(?m)^entry[ \t]*=.*$', 'entry = ' + modules[0].name, manifest.read_text()))
    if {p.name for p in folder.iterdir()} != {'plugin.ini', modules[0].name}:
        raise AssertionError('Unexpected files in installed inspector')
    checker_build = work / 'checker-build'
    configure = ['cmake', '-S', sdk, '-B', checker_build]
    if os.name == 'nt':
        configure += windows_cmake_args(args)
    run(configure, work)
    run(['cmake', '--build', checker_build, '--config', 'Release', '--target', 'sco-plugin-check'], work)
    checker = checker_build / ('Release/sco-plugin-check.exe' if os.name == 'nt' else 'sco-plugin-check')
    checked = run([checker, folder, '--invoke', 'inspector.read'], work).stdout
    print(checked)
    for token in ('inspector.read -> ok', 'actor=unavailable', 'health.maximum=unavailable', 'OK: 0 failure(s)'):
        if token not in checked:
            raise AssertionError('Missing-service checker reply missing: ' + token)
    if os.name != 'nt':
        cpp = source / 'plugins/inspector/inspector.cpp'
        original = cpp.read_text()
        mtime = cpp.stat().st_mtime_ns
        mutants = {
            'private host header': ('#include "sco/plugins.h"\n', 'sco/plugins.h'),
            'product header': ('#include "version.h"\n', 'version.h'),
            'private host symbol': ('extern void Menu_RequestClearNpcs();\nnamespace { struct Forbidden { Forbidden() { Menu_RequestClearNpcs(); } } forbidden; }\n', 'Menu_RequestClearNpcs'),
        }
        for label, (mutation, token) in mutants.items():
            cpp.write_text(original + '\n' + mutation)
            os.utime(cpp, ns=(cpp.stat().st_atime_ns, mtime))
            run(['cmake', '--build', build, '--target', 'clean'], work)
            result = run(['cmake', '--build', build, '--target', 'sc-offline-inspector'], work, False)
            if not result.returncode or token not in result.stdout:
                raise AssertionError('Wrong negative-control result: ' + label + '\n' + result.stdout)
            print('inspector boundary rejected: ' + label)
        # An absolute, system-marked transitive include can compile but must fail the trace.
        foreign = work / 'foreign'
        foreign.mkdir()
        (foreign / 'private.h').write_text('#pragma once\n')
        cpp.write_text(original + '\n#include "transitive.h"\n')
        (cpp.parent / 'transitive.h').write_text('#include <private.h>\n')
        cmake = source / 'plugins/CMakeLists.txt'
        cmake.write_text(cmake.read_text() + '\ntarget_include_directories(sco-feature-inspector SYSTEM PRIVATE "' + str(foreign) + '")\n')
        run(['cmake', '-S', source / 'plugins', '-B', build], work)
        run(['cmake', '--build', build, '--target', 'clean'], work)
        run(['cmake', '--build', build, '--target', 'sc-offline-inspector'], work)
        try:
            trace_posix(build, source, sdk, public)
        except AssertionError as error:
            if 'private.h' not in str(error):
                raise
            print('inspector boundary rejected: system-marked transitive foreign header')
        else:
            raise AssertionError('Dependency trace admitted transitive private header')
        cpp.write_text(original)
    print(f'Inspector development SDK {args.sdk_version}: PASS (synthetic, not run in game)')


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_sdk_proof_options(parser)
    parser.add_argument('--generator', default='Visual Studio 18 2026',
                        help='CMake generator for Windows (default: Visual Studio 18 2026)')
    add_windows_toolchain_options(parser)
    return parser.parse_args(argv)


if __name__ == '__main__':
    main(parse_args())
