# launcher-rs

Rust workspace for `sc-offline.exe` and the opt-in in-game menu `sc_offline_menu.dll`. The published 0.8.0 candidates introduced these binaries. The C++ launcher in `launcher/` ships beside the Rust launcher as `sc-offline-classic.exe`. See the [launcher reference](../docs/rust-launcher.md) and [menu reference](../docs/rust-menu.md).

None of this has been run in game; see [docs/status.md](../docs/status.md).

## Build

Needs rustup and cargo on `PATH`. The toolchain is pinned in `rust-toolchain.toml` (1.99.0, target `x86_64-pc-windows-msvc`). On Windows the MSVC linker must be reachable (Visual Studio 2022 or newer Build Tools). `cargo deny` is a separate tool: `cargo install cargo-deny --locked`.

The commands below apply to a checkout with the [SDK 2.5.0 source-build workflow](../docs/sdk-candidate.md#sdk-250-development-line). For that build, initialize `external/sco-core` and install Python 3. Cargo reads the SDK version from the selected Core's `sdk/VERSION` and the plugin API from `include/sco_api.h`. Set `SCO_CORE_DIR` to choose a different local Core and `PYTHON` to choose the interpreter. See [SDK coordinates](../docs/sdk-candidate.md) to check your actual pin.

```
cd launcher-rs
cargo build --release --workspace --locked
python tests/zip-corpus/generate.py
cargo test --workspace --locked
cargo clippy --workspace --all-targets -- -D warnings
cargo deny check
```

For the workspace test command above, [generate the C++ MCP replay vectors](tests/mcp-vectors/README.md)
and set `SCOL_MCP_VECTORS` in the test shell before running Cargo.

Outputs in `target\release\`: `sc-offline.exe`, `scol.exe` (the same code under the name the parity scripts use), `scol-pm.exe`, `scol-ui.exe`, `scol-hello.exe`, `scol-play-standin.exe` (a stand-in game for tests) and `sc_offline_menu.dll`.

Release settings: LTO, `opt-level = "s"`, stripped, `panic = "unwind"` (the menu DLL catches panics at its exports). `.cargo/config.toml` sets the static CRT, so no exe imports a vcruntime or ucrt DLL. Check it with `dumpbin /dependents target\release\sc-offline.exe`.

## Layout

- `crates/`: `scol-contract`, `scol-config`, `scol-install`, `scol-pcchanges`, `scol-play`, `scol-update`, `scol-plugins`, `scol-catalogue`, `scol-plugin-manager`, `scol-redact`, `scol-mcp`, `scol-ui`, `scol-cli`, `scol-menu`. Add a crate by creating `crates/<name>/`; the root `Cargo.toml` takes `crates/*`. `Cargo.lock` is committed.
- `tests/`: parity scripts, golden files and test vectors. Each folder has a README.
- [`scol-render`](crates/scol-render/) shares wgpu-first renderer selection with the launcher and menu. See the [renderer decision](../docs/rust-launcher.md#decisions).

## Rules

- Public GPL-3.0-only repository. New source files start with `SPDX-License-Identifier: GPL-3.0-only`.
- No personal names, e-mails, private paths or private repository names in any file.
- No test starts the game, asks for administrator rights or changes the firewall, the hosts file or the EAC exe. `scol-play` and `scol-pcchanges` compile their real implementations only with the features `real` and `real-system`, which only `scol-cli` turns on.
- Capability switches default on in release packages (`exp_entities_diag` off). Each is a visible setting the player can turn off, and its text says it has not been run in game.
