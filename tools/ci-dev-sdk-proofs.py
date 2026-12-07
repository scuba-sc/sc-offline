#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Run isolated consumer proofs against the selected development SDK artifact."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
from check_inspector_sdk import (DEVELOPMENT_VERSION_PATTERN, SDK_PROFILE, checksum_rows, contained,
                                 core_development_identity, sha256_file)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FEATURES = ('npc', 'inspector', 'loadout', 'creative', 'discord', 'crew',
                    'spawn', 'build', 'mining', 'teleport', 'quantum', 'contracts')
FEATURES = DEFAULT_FEATURES + ('titanlink', 'voxel_bridge')


def run_proofs(features, archive, sums, work, version, digest, commit):
    for feature in features:
        script = ROOT / 'tools' / f'check_{feature}_sdk.py'
        if feature == 'contracts':
            script = ROOT / 'tools/contracts_sdk_check.py'
        elif feature == 'creative':
            script = ROOT / 'external/sc-creative/tools/check_creative_sdk.py'
            if not script.is_file():
                raise SystemExit('creative proof missing: git submodule update --init external/sc-creative')
        command = [sys.executable, script, '--archive', archive, '--sums', sums,
                   '--work', work / feature, '--sdk-version', version, '--sdk-sha256', digest,
                   '--sdk-source', commit, '--sdk-profile', SDK_PROFILE]
        if feature == 'creative':
            # The separately maintained Creative script still accepts this interface.
            command += ['--candidate', '--archive-sha256', digest]
        elif feature == 'contracts':
            command += ['--slice', 'read']
        print(f'Running {feature} against development Core {commit}', flush=True)
        subprocess.run(command, check=True)

    if 'loadout' in features:
        # Reuse Loadout's verified extraction for its separate install-staging control.
        sdk_include = work / 'loadout' / 'sdk' / archive.stem / 'include'
        if not (sdk_include / 'scosdk').is_dir():
            raise SystemExit(f'verified Loadout SDK include directory is missing: {sdk_include}')
        staging_command = [sys.executable, ROOT / 'tools/test_loadout_list_staging.py',
                           '--sdk-include', sdk_include]
        if os.name == 'nt':
            staging_command += ['--generator', 'Visual Studio 18 2026', '--architecture', 'x64']
        else:
            staging_command += ['--generator', 'Unix Makefiles']
        print(f'Running Loadout list staging against development Core {commit}', flush=True)
        subprocess.run(staging_command, check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assets', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('--core', type=Path, default=os.environ.get('SCO_CORE_DIR') or ROOT / 'external/sco-core',
                        help='Selected Core checkout (default: SCO_CORE_DIR or external/sco-core)')
    parser.add_argument('--feature', choices=FEATURES, action='extend', nargs='+',
                        help='Run only the named proofs; the default excludes the optional bridges')
    args = parser.parse_args(argv)
    assets, work, core = args.assets.resolve(), args.work.resolve(), args.core.resolve()
    if work.exists() or any(contained(work, path) for path in (ROOT, core, assets)):
        raise SystemExit('proof directory must be new and outside the source and SDK assets trees')
    version = (assets / 'sdk-version.txt').read_text(encoding='ascii').strip()
    digest = (assets / 'sdk-sha256.txt').read_text(encoding='ascii').strip()
    commit = (assets / 'core-source.sha').read_text(encoding='ascii').strip()
    if not re.fullmatch(DEVELOPMENT_VERSION_PATTERN, version):
        raise SystemExit('invalid development SDK version')
    if not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise SystemExit('invalid development SDK archive digest')
    selected_commit, selected_version = core_development_identity(core)
    if commit != selected_commit or version != selected_version:
        raise SystemExit('development SDK identity does not match selected Core checkout')
    archive = assets / 'first' / ('sco-sdk-' + version + '.zip')
    sums = assets / 'first' / 'SHA256SUMS'
    if (sha256_file(archive) != digest
            or [value for value, name in checksum_rows(sums) if name == archive.name] != [digest]):
        raise SystemExit('development SDK archive digest mismatch')
    work.mkdir(parents=True, exist_ok=False)
    features = tuple(dict.fromkeys(args.feature)) if args.feature else DEFAULT_FEATURES
    run_proofs(features, archive, sums, work, version, digest, commit)
    print('Development SDK consumer proofs passed; no native/game acceptance implied.')


if __name__ == '__main__':
    main()
