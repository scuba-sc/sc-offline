# AGENTS.md: sc-offline

Guidance for AI coding agents (Claude Code, Cursor, Codex, OmO) working in this
repository or in a fork.

## North Star & Architectural Context
- **`sc-offline`** is the reference consumer, launcher, and modular plugin platform (`plugins/*`,
  `src/`, `launcher/`, `launcher-rs/`) built on top of `sco-core`. The launcher players run is the
  Rust one in `launcher-rs/` (`sc-offline.exe`); `launcher/` is the C++ launcher kept as the
  fallback (`sc-offline-classic.exe`). The in-game host stays C++ in `src/`; the Rust in-game menu
  (`launcher-rs/crates/scol-menu`) is opt-in. `tools/package_release.py` builds the release folder.
- **Core development line.** Initialize `external/sco-core` to build from its recorded revision;
  move the pin with `python tools/update_core.py [--rev <ref>]`, or select a local comparison build
  with `SCO_CORE_DIR`. Build standalone plugins against the public development kit from the same
  Core source, not the host include tree or an older release download. See [Build](docs/build.md)
  and [SDK coordinates](docs/sdk-candidate.md). The game host still uses plugin API 1.x.
- **Two game DLLs.** `dinput8.dll` is built with `SCO_HOST_MENU_CLIENT=OFF`, the configuration that has
  run in game; the launchers install it by default. `dinput8-rust-menu.dll` is the same sources built
  (target `dinput8_rust_menu`, option `SCO_BUILD_RUST_MENU_HOST=ON`) with the menu client on, not run in game. The Rust launcher
  installs it as `dinput8.dll` only when `menu = rust` and the file sits beside the launcher. The C++
  launcher always installs the first. Build commands: [docs/build.md](docs/build.md).
- **Offline only:** never connect to CIG's servers or accounts, bypass anti-cheat or add
  telemetry. Full policy in `CONTRIBUTING.md` and `SECURITY.md`.
- **Clean-room hygiene:** no game binaries, player DNA blobs, encryption keys or raw GUID
  dumps in git or PR text.

## Contributor design rules

These requirements apply to `sc-offline`. They do not establish shared rule numbering in
other repositories. Cite the relevant section or contract path in reviews. Read
[CONTRIBUTING.md](CONTRIBUTING.md) and the public contracts affected by the change.

- **Keep the layer boundary.** Product and plugin features consume the SDK; proposals for
  missing engine primitives belong in sco-core. Keep game-specific types and providers in
  its optional game pack, outside the generic kernel ABI. Follow the extraction guidance
  below while keeping private menu/plugin features private. Existing legacy host code is
  not evidence that the consumer migration is complete; see [host composition](docs/host-composition.md).
- **Respect the public ABI and service lifetime.** Do not reorder or remove fields in a
  frozen 1.x contract or change its enum widths or calling convention. Check the requested
  version, complete member extent, function pointer and required capability before use.
  Follow each service's thread, ownership and copied/borrowed-buffer contract; successful
  lookup is not a lease across provider faults or host shutdown. See [SDK workflows](docs/sdk-workflows.md).
- **Keep consumer dependencies public.** Run the [SDK header gate](tools/sdk-headers.py)
  when changing `plugins/` or `src/builtins/`. Its [allow-list](tools/sdk-headers-allow.txt)
  records legacy exceptions and must not grow to accommodate a new feature. External
  plugin proofs use the extracted public development kit from the selected Core, not private host headers. Run the
  [scan gate](tools/no-scans.sh) for host changes; it has no allow-list.
- **Reuse the existing hook owner.** Before adding a host detour, inspect the pinned
  game-pack provider and its public events. Subscribe to an existing event when it covers
  the need, rather than detouring the same function again. Document ownership and exact-build
  signature evidence when applicable; resolving an address alone does not prove runtime behavior.
- **Preserve provenance and licence notices.** Record the source and licence of new
  distributed third-party code in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and keep
  its notices and verified pins. [LICENSE](LICENSE) describes sc-offline's own code; do not
  apply that statement to every dependency or arbitrary plugin. SDK inventory/provenance
  checks belong to the upstream SDK change and do not become product release approval.
- **Report evidence precisely.** State the exact source and any SDK archive checked, the commands
  and results, and what remains unverified. Keep static resolution, synthetic tests, hosted CI
  and game acceptance distinct. Say **"Not run in game."** when applicable, and link [docs/status.md](docs/status.md). Keep embedded-host
  source and external-plugin archive identities separate; see [SDK coordinates](docs/sdk-candidate.md).
- **Keep changes reviewable and release authority explicit.** Keep one concern per PR.
  Review Core gitlink changes separately from feature behavior and name the exact source commit
  and what changed. Maintainers control tagging and publication under the
  [release policy](docs/build.md#release-policy); passing checks do not establish published
  asset identity or gameplay acceptance.
- **Protect public payloads and other work.** Remove secrets, account details, personal
  paths and private links from public diffs/logs while preserving required attribution and
  licence notices. Use the public author identity authorized for the contribution. Follow
  the user's explicit scope for repository actions; an instruction to edit does not itself
  authorize merging, approving, closing or publishing. Leave unrelated branches and comments alone.

Use the applicable [build and validation checks](docs/build.md), and report skipped or
unavailable checks explicitly. The offline-only and clean-room requirements above apply
throughout this workflow.

---

## Upstreaming SDK primitives and native extraction

When working in a fork or local worktree of `sc-offline` (building plugins in `plugins/*` or
extending host services in `src/*`), keep **private plugin and menu features** separate from
**foundational engine primitives** (raw natives, vtable dispatches, struct layouts, CVars,
DataCore schemas and missing SDK services).

### 1. When to extract and upstream
Whenever your session involves any of the following:
- Calling raw memory offsets, pattern scans, or hardcoded `vt[slot]` dispatches inside `plugins/*` or `src/*` because `sco-core` lacks a service or method.
- Discovering new engine anchor strings, CVars, or DataCore schema layouts.
- Adding or modifying a host adapter in `src/*` that bridges the game binary to `sco-core`.

**Do not leave raw engine primitives trapped inside a private plugin.** Keep the user's proprietary
plugin/menu logic private, and upstream the underlying SDK primitive or gap report using the bundled
skill at `.claude/skills/sco-community-extractor/SKILL.md`.

### 2. Read recent history first
Before drafting a host adapter or proposing an SDK extension, read recent history so your
code follows the project's conventions:
```bash
# Inspect how recent host adapters, SDK pin bumps, and service implementations landed:
git log -n 15 --oneline
git log -n 5 --stat -- src/
# View a full exemplar commit to mirror file layout, naming, and test coverage:
git show <recent-adapter-commit-sha>
```

### 3. Clean-room and privacy
- **Your user's custom features stay private:** the extractor skill isolates only interoperability facts (anchor strings, offsets, vtable slots, struct sizes) and clean SDK or adapter code in a temporary git worktree. It never commits or uploads private menu logic, custom UI or proprietary builder extensions.
- **No binary dumps:** no raw PE segments, encryption keys, player DNA blobs or bulk DataCore GUID dumps in commits, issues or PR bodies.

### 4. Steps
Run the `.claude/skills/sco-community-extractor/SKILL.md` workflow to:
1. Audit `plugins/*` vs. host `src/*` into `.scubamount-scratchpad.md`.
2. Record the 4-part `LIVE/build_manifest.id` and `StarCitizen.exe` SHA-256.
3. Automatically open either an **Isolated Clean-Worktree Draft PR** (if you authored adapter/contract code) or an **Automated SDK-Gap Issue** via `gh`.
