# Contributing to sc-offline

sc-offline is a Star Citizen offline mod: a mod menu plus a launcher that keeps the game offline while you play. Bug reports, fixes, docs and testing on your PC all help.

See [AGENTS.md](AGENTS.md#contributor-design-rules) for this repository's design rules and SDK contribution workflow, for human contributors and coding agents.

## What fits this project

- **Offline, never CIG's servers.** Two kinds of connection are allowed: local IPC with other processes on the same PC (bridges such as Titanfall 2/Northstar or Minecraft), and private co-presence between sc-offline players over a LAN or VPN through sco-core's `sco.net`. Never: connecting to Star Citizen's servers or online services, public or official online play, getting around anti-cheat or skipping its steps, signature-check bypass, account or entitlement tampering, forcing the game's host type or network context, unauthenticated remote commands between peers, telemetry, or anything that helps anyone cheat in the official game or hurt other players. The same rules bind plugins: [Plugin rules](https://github.com/scuba-sc/sco-core/blob/main/sdk/docs/plugin-rules.md). PRs like that are closed.
- **No game files.** Don't commit Star Citizen files, extracted game data, or anything copied from Cloud Imperium Games. Ship class names and other identifiers in `data/` are fine.
- **No secrets or personal data.** Strip account names, Windows user paths and tokens from logs before you post them.
- **Undo what you change.** Anything the launcher changes on the PC (hosts file, firewall rules, renamed files) must be listed and undone afterwards; see [PC changes](docs/launcher.md#pc-changes).

## Reporting a bug

Use the [Bug report](https://github.com/scuba-sc/sc-offline/issues/new/choose) form. Include the output of `sc-offline.exe status` and attach `data/launcher.log`, `data/mod.log` and the game's `Game.log`. One problem per issue. Check [Troubleshooting](README.md#troubleshooting) first.

For security problems (the self-update, the administrator helper, a change the launcher doesn't undo), **don't open a public issue**; see [SECURITY.md](SECURITY.md).

Questions and ideas: open an issue or ask in the [Discord](https://discord.gg/NJKeVfYCCC).

## Making a change

1. For anything bigger than a small fix, open an issue first so we can agree on the approach.
2. Fork the repo and branch from `main`.
3. Build and check as described in [docs/build.md](docs/build.md):
   - Initialize the pinned submodules with `git submodule update --init`. If the change needs a new Core revision, run `python tools/update_core.py [--rev <ref>]` and review the gitlink and regenerated launcher facts together.
   - Windows: build **Release** x64 with CMake. The mod has two DLLs: `dinput8.dll` (`SCO_HOST_MENU_CLIENT=OFF`, the build that has run in game) and `dinput8-rust-menu.dll` (target `dinput8_rust_menu`, option `SCO_BUILD_RUST_MENU_HOST=ON`). Both build from one configure. The commands are in the [build guide](docs/build.md#build-the-two-game-dlls-windows-x64-msvc).
   - macOS or Linux: `tools/check.sh` must report `0 new` diagnostics. It isn't a build; CI's MSVC build is the real check.
   - `python3 tools/sdk-headers.py` must pass if you touched `src/builtins/` or `plugins/`: it checks public SDK dependencies and recorded legacy exceptions (see [docs/build.md](docs/build.md#include-and-scan-gates)). Do not add an exception for a new feature.
   - Touching a standalone plugin: build and extract the development `legacy` kit from the selected Core, and run the applicable isolated proofs in [SDK workflows](docs/sdk-workflows.md). Do not use Core's checkout headers for the plugin build.
   - Touching the self-update: run `tools/update-test/run.sh` under Wine (see [docs/build.md](docs/build.md#self-update-tests-under-wine)).
   - Touching `launcher/mcp_server.h`, `launcher-rs/crates/scol-mcp` or the `mcp` command: `python tools/check_launcher_mcp.py` must pass, and `--exe <built sc-offline.exe>` for the exe you changed (see [docs/ai-agents.md](docs/ai-agents.md#for-developers)).
   - Touching `launcher-rs/`: `cargo clippy --workspace --all-targets -- -D warnings` and `cargo test --workspace` must pass (see [docs/build.md](docs/build.md#build-the-rust-launcher-and-menu)). The launcher players run is the Rust one; keep the C++ launcher in `launcher/` working as `sc-offline-classic.exe`.
   - Touching the release recipe: `python tools/test_package_release.py` and `python tools/test_release_manifest.py` must pass.
   - Touching menu text players see: `python tools/check_menu_wording.py` must pass.
4. Test in game if you can. Say in the PR what you tested and what you did not, and use the phrase "Not run in game." for the rest.
5. Update the docs your change affects (`README.md`, `docs/`, `sc-offline.ini` comments) in the same PR.
6. Add a line under the top section of [CHANGELOG.md](CHANGELOG.md) for anything a player would notice.
7. Open the PR against `main` and fill in the template. Run the applicable jobs in the [current CI workflow](.github/workflows/build.yml), including the pinned host and source-built SDK consumer checks affected by the change. The optional `core-main` canary does not replace pinned CI, and a skipped release job is not release acceptance.

PRs are squash-merged. Keep one change per PR.

## Code style

- Match the surrounding code: C++ in `src/` (the mod) and `launcher/` (the classic launcher), Rust in `launcher-rs/` (the launcher and the opt-in in-game menu), no new dependencies without discussing it first. Rust dependencies also pass `cargo deny check`.
- In `src/`, don't put `__try` in a function that owns objects with destructors (such as `std::string`); MSVC rejects it (C2712) and `tools/check.sh` screens for it.
- Write messages players will read in plain words: what happened and what to do.

## File provenance

Run `python tools/ip_audit.py repo` before opening a PR. The check uses Git's index,
so stage new files before running it. In [the provenance ledger](docs/legal/provenance.json),
record the source, licence, and status for new files not already covered by a suitable
rule. Put specific origins above directory rules. Cite the upstream revision or other
verifiable source for borrowed, generated, and interoperability material; keep applicable
credit and licence text in [Third-party notices](THIRD_PARTY_NOTICES.md).

If the source or redistribution rights are unknown, mark the entry `unresolved` and
say what evidence is missing. Any matching `unresolved` rule blocks the source check,
even under broader coverage. `needs-review` identifies a recorded origin with a remaining
review question; it is not distribution approval.

## Releases

Maintainers decide, tag, publish and independently verify release assets; contributors don't need to bump versions or qualify published SDK assets to build the product. See [Release policy](docs/build.md#release-policy) and the [release runbook](docs/release-runbook.md).

Release packaging checks that each staged file maps to a recipe in the ledger or to a
recorded source copied in place. For new build outputs or renamed inputs, add a recipe
with the inputs and how they are built or copied. A staging pass checks coverage, not
licence clearance or build authenticity. CI runs the source check before publication;
maintainers still review the release inputs, linked dependency notices, and artifact hashes.

## License

sc-offline is GPL-3.0-only ([LICENSE](LICENSE)): version 3 of the GPL, not "any later version", matching the `SPDX-License-Identifier: GPL-3.0-only` tags in its sources and sco-core. By opening a pull request you agree your contribution is licensed under GPL-3.0-only.
