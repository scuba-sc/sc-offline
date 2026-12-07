#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Reproducibly package the selected clean Core checkout.
set -euo pipefail
if [ "$#" -ne 2 ]; then echo "usage: $0 <core-source-root> <new-output-dir>" >&2; exit 2; fi
root=$(cd "$(dirname "$0")/.." && pwd -P)
core=$1
out=$2
py=python3
if command -v cygpath >/dev/null 2>&1; then
    py=python
    root=$(cygpath -am "$root")
    core=$(cygpath -am "$core")
    out=$(cygpath -am "$out")
fi
export PYTHONDONTWRITEBYTECODE=1
"$py" - "$root" "$core" "$out" <<'PY'
import filecmp
from pathlib import Path
import subprocess
import sys

root, core, out = (Path(value).resolve() for value in sys.argv[1:])
sys.path.insert(0, str(root / 'tools'))
from check_inspector_sdk import SDK_PROFILE, contained, core_development_identity, sha256_file, verify_extract

if out.exists():
    raise SystemExit('development output already exists')
if contained(out, root) or contained(out, core):
    raise SystemExit('output must be outside source trees')
commit, version = core_development_identity(core)
out.mkdir(parents=True, exist_ok=False)
first, second = out / 'first', out / 'second'
# Core's packager refuses dirty source and ignored catalogue inputs, and binds
# the generated metadata to this checkout's commit.
for directory in (first, second):
    subprocess.run([sys.executable, core / 'sdk/package.py', '--development',
                    '--profile', SDK_PROFILE, '--out', directory], check=True)
sdk_root = 'sco-sdk-' + version
archive = first / (sdk_root + '.zip')
if not filecmp.cmp(archive, second / archive.name, shallow=False):
    raise SystemExit('development archive is not reproducible')
subprocess.run([sys.executable, core / 'tools/ip_audit.py', 'zip', '--development',
                '--profile', SDK_PROFILE, archive], check=True)
digest = sha256_file(archive)
sums = first / 'SHA256SUMS'
sums.write_bytes(f'{digest}  {archive.name}\n'.encode('ascii'))
verify_extract(archive, sums, out / 'extracted', (sdk_root, digest, commit, SDK_PROFILE))
for name, value in (('core-source.sha', commit), ('sdk-version.txt', version), ('sdk-sha256.txt', digest)):
    (out / name).write_bytes((value + '\n').encode('ascii'))
print(f'Development SDK: source={commit} version={version} archive_sha256={digest}')
PY
