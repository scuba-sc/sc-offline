# Third-party notices

sc-offline is licensed under the GNU General Public License version 3 (full text in
[LICENSE](LICENSE)) and is **based on ChrisWareOffline 0.9.0-rc1** by Chris Ware and
cloudyyrust (GPL-3.0). What this repository has changed since then, with dates:
[CHANGELOG.md](CHANGELOG.md).

The release (`sc-offline-<version>.zip`, and the `dinput8.dll` attached beside it on the
Releases page) also contains third-party code. Each component below keeps its own licence,
which applies to that code only; sc-offline's licence does not replace it. This file records
what the build compiles in and where it comes from. It is not a legal opinion.

## Where the code comes from

| Component | Where it comes from | Compiled into | Licence |
| --- | --- | --- | --- |
| sc-offline's own code | `src/` (except `src/third_party/`), `launcher-rs/`, `launcher/`, `plugins/` | launcher, host, menu and plugin binaries | GPL-3.0-only |
| [Dear ImGui](#dear-imgui-1928-wip) 1.92.8 WIP | `src/third_party/imgui/`, vendored in this repository | `dinput8.dll`, `dinput8-rust-menu.dll`, `sc-offline-classic.exe` | MIT |
| [sco-core](https://github.com/scuba-sc/sco-core) | `external/sco-core` git submodule | host DLLs | GPL-3.0-only |
| [Lua](#lua-548) 5.4.8, modified | sco-core `plugins/lua/third_party/lua/` | host DLLs | MIT |
| [SQLite](#sqlite-3534) 3.53.4 | sco-core `third_party/sqlite/` | host DLLs, `sc-offline-classic.exe` | Public domain |
| [toml++](#toml-340) 3.4.0 | sco-core `third_party/tomlplusplus/` | host DLLs | MIT |
| [Creative](https://github.com/scuba-sc/sc-creative/blob/d91d8b7c01a2b71add2121ae3d0704671ab1a06d/PROVENANCE.md) | `external/sc-creative` at `d91d8b7c01a2b71add2121ae3d0704671ab1a06d`, extracted from sc-offline with history | `data/plugins/creative/creative.dll` | GPL-3.0-only |
| [Unicode and CPython tables](#unicode-and-cpython-tables) | UCD 16.0.0 and CPython 3.14.0 data via the Rust verifier's table generator | Rust `sc-offline.exe` | Unicode-3.0 and PSF-2.0, respectively |

The other plugin DLLs (`data/plugins/*/`) are built from `plugins/` against the
published sco-core SDK archive. Creative uses its own pinned source and the same SDK.
The Gear selector's seven borrowed display labels and class mappings are credited to
[public GPL PR #127](https://github.com/scuba-sc/sc-offline/pull/127),
head `7ea9731b693bb9042ccbb721099ca88acb80d6f4`.

At this revision `external/sco-core` is pinned to `ef4061b123a1f0b4f449e6c0257078d7348520e3`
(the commit of the tag `sdk-v2.4.1-rc.1`, SDK 2.4.1 release candidate 1, a published
GitHub pre-release). The final `sdk-v2.4.1` will move this pin again.
sco-core keeps its own
[`THIRD_PARTY_NOTICES.md`](https://github.com/scuba-sc/sco-core/blob/ef4061b123a1f0b4f449e6c0257078d7348520e3/THIRD_PARTY_NOTICES.md)
and [`docs/legal/third-party-inventory.md`](https://github.com/scuba-sc/sco-core/blob/ef4061b123a1f0b4f449e6c0257078d7348520e3/docs/legal/third-party-inventory.md),
with each component's source and file hashes. Lua, SQLite and toml++ are not in this
repository's own tree; they reach the release only through that submodule.

## Rust launcher and menu dependencies

`RUST_THIRD_PARTY_NOTICES.txt` ships beside `sc-offline.exe` and `sc_offline_menu.dll` in the
release ZIP. It contains the locked Windows x64/MSVC release crates, their declared licence
expressions and their licence and notice texts. It is generated with the build's default
features; test dependencies, build-only tools and non-Windows crates are not listed.
The two `dinput8` DLLs are native C++ builds. The optional `dinput8-rust-menu.dll` loads
`sc_offline_menu.dll` at runtime; it does not link the Rust crates itself.

The [provenance ledger](docs/legal/provenance.json) records the build and staging recipes.

---

## Dear ImGui 1.92.8 WIP

`src/third_party/imgui/`: the ImGui core, the Win32 and Direct3D 11 backends, and the bundled
stb headers. Compiled into the host DLLs (in-game menu) and `sc-offline-classic.exe`
(the C++ launcher window). Upstream: <https://github.com/ocornut/imgui>. The licence also ships in the tree as
[`src/third_party/imgui/LICENSE.txt`](src/third_party/imgui/LICENSE.txt).

```
The MIT License (MIT)

Copyright (c) 2014-2026 Omar Cornut

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### stb libraries bundled with Dear ImGui

`imstb_rectpack.h`, `imstb_textedit.h` and `imstb_truetype.h` are copies of Sean Barrett's
stb_rect_pack.h 1.01, stb_textedit.h 1.14 and stb_truetype.h 1.26, which Dear ImGui modified
slightly (each file's header lists the changes). Each file offers two licences, MIT or public
domain (Unlicense); the MIT alternative reads:

```
Copyright (c) 2017 Sean Barrett
Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## Lua 5.4.8

Via `external/sco-core` (`plugins/lua/third_party/lua/`), compiled into `dinput8.dll` so Lua
plugins can run. Source: <https://www.lua.org/ftp/lua-5.4.8.tar.gz>. **Modified** in sco-core:
the loops in `lstrlib.c` and `ltablib.c` charge a per-script step budget (`SCO_LUA_STEP`), and
`luaconf.h` includes `sco_lua_user.h`. sco-core marks every changed line `/* sco-lua */`.

```
Copyright © 1994–2025 Lua.org, PUC-Rio.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.  IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## SQLite 3.53.4

Via `external/sco-core` (`third_party/sqlite/`), compiled into `dinput8.dll` (sco-core's
`sco.storage` service, which keeps saves) and into `sc-offline-classic.exe`. sco-core
records it as unmodified. SQLite is in the public domain; see <https://sqlite.org/copyright.html>. No notice
is required; it is listed here for completeness.

## toml++ 3.4.0

Via `external/sco-core` (`third_party/tomlplusplus/`), compiled into `dinput8.dll` as part of
sco-core's game pack, which uses it to read DataCore data packs such as
`data/builtin/quantum/datacore/quantum_drive.toml`. sco-core records it as unmodified.
Source: <https://github.com/marzer/tomlplusplus>.

```
MIT License

Copyright (c) Mark Gillard <mark.gillard@outlook.com.au>

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

---

## Unicode and CPython tables

The Rust archive verifier compiles the tables in `launcher-rs/crates/scol-plugins/src/unicode_data.rs`.
The project generator converts character categories and case-fold mappings from
[Unicode Character Database 16.0.0](https://www.unicode.org/Public/16.0.0/ucd/)
(`UnicodeData.txt`, `CaseFolding.txt`) via `unicodedata.category` and `str.casefold`
in [CPython 3.14.0](https://github.com/python/cpython/tree/v3.14.0). For older ZIP
filenames it emits the high-byte decoding map from
[CPython's CP437 codec](https://github.com/python/cpython/blob/v3.14.0/Lib/encodings/cp437.py),
which cites the [CP437 mapping, table version 2.00](https://www.unicode.org/Public/MAPPINGS/VENDORS/MICSFT/PC/CP437.TXT).
The generator emits only the lookup data as Rust constants; it does not include
the Python runtime. Its Rust template is GPL-3.0-only; the underlying data retain
Unicode-3.0 and PSF-2.0 as applicable.

### Unicode License V3

Source: [Unicode copyright and permission notice](https://www.unicode.org/license.txt).

```
UNICODE LICENSE V3

COPYRIGHT AND PERMISSION NOTICE

Copyright © 1991-2026 Unicode, Inc.

NOTICE TO USER: Carefully read the following legal agreement. BY
DOWNLOADING, INSTALLING, COPYING OR OTHERWISE USING DATA FILES, AND/OR
SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND BY, ALL OF THE
TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT
DOWNLOAD, INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.

Permission is hereby granted, free of charge, to any person obtaining a
copy of data files and any associated documentation (the "Data Files") or
software and any associated documentation (the "Software") to deal in the
Data Files or Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, and/or sell
copies of the Data Files or Software, and to permit persons to whom the
Data Files or Software are furnished to do so, provided that either (a)
this copyright and permission notice appear with all copies of the Data
Files or Software, or (b) this copyright and permission notice appear in
associated Documentation.

THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF
THIRD PARTY RIGHTS.

IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE
BE LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES,
OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS,
WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA
FILES OR SOFTWARE.

Except as contained in this notice, the name of a copyright holder shall
not be used in advertising or otherwise to promote the sale, use or other
dealings in these Data Files or Software without prior written
authorization of the copyright holder.
```

### Python Software Foundation License Version 2

Source: [CPython 3.14.0 LICENSE](https://github.com/python/cpython/blob/v3.14.0/LICENSE#L71-L116).

```
1. This LICENSE AGREEMENT is between the Python Software Foundation
("PSF"), and the Individual or Organization ("Licensee") accessing and
otherwise using this software ("Python") in source or binary form and
its associated documentation.

2. Subject to the terms and conditions of this License Agreement, PSF hereby
grants Licensee a nonexclusive, royalty-free, world-wide license to reproduce,
analyze, test, perform and/or display publicly, prepare derivative works,
distribute, and otherwise use Python alone or in any derivative version,
provided, however, that PSF's License Agreement and PSF's notice of copyright,
i.e., "Copyright (c) 2001 Python Software Foundation; All Rights Reserved"
are retained in Python alone or in any derivative version prepared by Licensee.

3. In the event Licensee prepares a derivative work that is based on
or incorporates Python or any part thereof, and wants to make
the derivative work available to others as provided herein, then
Licensee hereby agrees to include in any such work a brief summary of
the changes made to Python.

4. PSF is making Python available to Licensee on an "AS IS"
basis.  PSF MAKES NO REPRESENTATIONS OR WARRANTIES, EXPRESS OR
IMPLIED.  BY WAY OF EXAMPLE, BUT NOT LIMITATION, PSF MAKES NO AND
DISCLAIMS ANY REPRESENTATION OR WARRANTY OF MERCHANTABILITY OR FITNESS
FOR ANY PARTICULAR PURPOSE OR THAT THE USE OF PYTHON WILL NOT
INFRINGE ANY THIRD PARTY RIGHTS.

5. PSF SHALL NOT BE LIABLE TO LICENSEE OR ANY OTHER USERS OF PYTHON
FOR ANY INCIDENTAL, SPECIAL, OR CONSEQUENTIAL DAMAGES OR LOSS AS
A RESULT OF MODIFYING, DISTRIBUTING, OR OTHERWISE USING PYTHON,
OR ANY DERIVATIVE THEREOF, EVEN IF ADVISED OF THE POSSIBILITY THEREOF.

6. This License Agreement will automatically terminate upon a material
breach of its terms and conditions.

7. Nothing in this License Agreement shall be deemed to create any
relationship of agency, partnership, or joint venture between PSF and
Licensee.  This License Agreement does not grant permission to use PSF
trademarks or trade name in a trademark sense to endorse or promote
products or services of Licensee, or any third party.

8. By copying, installing or otherwise using Python, Licensee
agrees to be bound by the terms and conditions of this License
Agreement.
```

---

## Not affiliated

This project is not affiliated with, endorsed by, or sponsored by Cloud Imperium Games or
Roberts Space Industries.
