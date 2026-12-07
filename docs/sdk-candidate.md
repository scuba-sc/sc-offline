# SDK coordinates

## SDK identity of a checkout

The sc-offline commit records one Core revision in the `external/sco-core` gitlink. Run `git submodule update --init external/sco-core` from the checkout root to select that revision. The submodule's `branch = main` setting does not make this command follow Core's `main`.

Read `external/sco-core/sdk/VERSION` for the source SDK, `external/sco-core/sdk/DEVELOPMENT_VERSION` for the development kit label, and the non-comment line in `external/sco-core/sdk/CANDIDATE_TAG` for the candidate target. A candidate target does not prove publication. If you build with an explicit `SCO_CORE_DIR` override, read the corresponding files in that Core checkout instead. Record the Core commit, plugin API, game pack and game build separately from the SDK version, along with the kit digest for a plugin proof.

## SDK 2.5.0 development line

These are the coordinates of the 2.5.0 development line, not necessarily those of your checkout. Follow the [source-build guide](build.md) and [SDK workflows](sdk-workflows.md) below only with a sc-offline revision that includes the source-built SDK workflow and selects Core SDK 2.5.0. On a revision with an earlier pin, use the instructions for that revision instead of substituting a newer SDK kit.

| Development coordinate | Value on the 2.5.0 line | Source |
|---|---|---|
| Core source SDK shown by the launcher | `2.5.0` | `external/sco-core/sdk/VERSION` |
| Public development kit | `2.5.0-dev.1` | `external/sco-core/sdk/DEVELOPMENT_VERSION` |
| Core candidate target (not published) | `sdk-v2.5.0-rc.1` | `external/sco-core/sdk/CANDIDATE_TAG` |
| Existing host plugin API | `1.1` | Core `include/sco_api.h` |
| Star Citizen game pack / verified static game build | `0.8.1` / `4.10.200.58746` | Selected Core game pack and build metadata |

On this line the host builds from full Core source, while standalone plugins use the public `legacy` kit built from that same source. The SDK 2.5.0 label does not require an API 2 host. To target an older API 1.x minor with this kit, set `SCO_PLUGIN_TARGET_API_MINOR` or use the scaffold option `--target-api`, and guard newer calls by table extent. Core's separate Platform 3.0 work uses ABI 2 and does not change the ABI of this host.

The separate Platform 3.0 launcher is the target for opt-in Wasm plugins, not
this ABI 1.x host. On first explicit enable, it will offer a verified prebuilt
bundle for the exact platform and host ABI before the game starts. The bundle
includes the runtime built from locked dependencies and the applicable licence
notices. The launcher will reuse the verified installation and accept the same
bundle through verified offline import, without player-side Cargo or a
system-wide install. The pinned Wasmtime adapter keeps plugin access behind
host capabilities; it is not a default dependency or a replacement for native
plugins. Promotion depends on a useful plugin working end to end and measured
opt-in cost. The existing Wasmtime redistribution approval does not authorize
a release.

The [stable sc-offline download](https://github.com/scuba-sc/sc-offline/releases/latest) is **v0.7.7**. **v0.8.0-rc.1** and **v0.8.0-rc.2** are published pre-releases. The latest full Core SDK is **sdk-v2.4.0** and **sdk-v2.4.1-rc.1** is a published pre-release. None of those tags publishes this development line or gives it in-game acceptance.

## Published SDK 2.4.1 release candidate 1 (history)

The earlier sc-offline 0.8.0-rc.1 and 0.8.0-rc.2 releases used sco-core SDK **2.4.1** release candidate 1, game pack **0.8.1**, plugin ABI **1.1**, game build **4.10.200.58746**. Tag [`sdk-v2.4.1-rc.1`](https://github.com/scuba-sc/sco-core/releases/tag/sdk-v2.4.1-rc.1) was published as a GitHub pre-release from Core source `ef4061b123a1f0b4f449e6c0257078d7348520e3`.

| Profile | Archive | SHA-256 |
|---|---|---|
| Combined core and game SDK (`legacy`) | `sco-sdk-2.4.1.zip` | `7d17e8671a45129a74b129b4620899ba999d7be783785baa69a8e985a43cb0fd` |
| Core SDK | `sco-sdk-core-2.4.1.zip` | `9f0386c7df4b55a9f3f7af09483a46aede35f3ed6845895268b3af052a5c61e3` |
| Core source | `sco-sdk-core-source-2.4.1.zip` | `e36bb3d70c79d96d038b3f08996ec524c9f5cc7a12064fce431f1fba01a0ac05` |
| Star Citizen game overlay | `sco-sdk-game-sc-0.8.1.zip` | `aeb4ca1cd72a1aae77c4abf66edf8e41d03b2376e43ea7bf6959576caacb4704` |
| Star Citizen host source | `sco-sdk-host-source-sc-2.4.1.zip` | `80792d67bb5b94ab747aad0b9ca519816f5df96fed5a9afed6cec55d75e2eecc` |

These coordinates identify the published candidate assets, not current build prerequisites. Nothing built from those archives has been run in game; see [status.md](status.md).

## Local development archive (record only)

This section records what the local test builds used before the candidate was published. These archives were never published.

The consumer proofs ran against the final local, unpublished SDK 2.4.1 archive (`--candidate`, profile `legacy`):

| Item | Value |
|---|---|
| Archive | `sco-sdk-2.4.1.zip` |
| SHA-256 | `cc06697a2522984427703ab9c6af53b14cd4c2d1622535f90a138f61ed7c0188` |
| Core source (`COMPATIBILITY.json`) | `9735742ca1bf117691ad4da27055544ef79018f8` |
| Proofs that passed | inspector, crew, npc, spawn, build, loadout, mining, discord, teleport, quantum, creative, and contracts (all six slices). Synthetic, MSVC 2022. |

The five archives of this build, packaged twice from a clean LF export of that Core commit (every pair byte for byte equal):

| Profile | Archive | SHA-256 |
|---|---|---|
| Combined core and game SDK (`legacy`) | `sco-sdk-2.4.1.zip` | `cc06697a2522984427703ab9c6af53b14cd4c2d1622535f90a138f61ed7c0188` |
| Core SDK | `sco-sdk-core-2.4.1.zip` | `fb164acba437beca5d9d904d596700338ff46fe254223ab2930408f6f4dc34cd` |
| Core source | `sco-sdk-core-source-2.4.1.zip` | `df5ff6fc7debe4b1b62bab9d4293ba84f53749c349d5d1a9601ca9083e9cd047` |
| Star Citizen game overlay | `sco-sdk-game-sc-0.8.1.zip` | `6609b4dc45ab0f9d48591c7f108c96927a5f23199bbf49eb235c6a46453535aa` |
| Star Citizen host source | `sco-sdk-host-source-sc-2.4.1.zip` | `de0de34c1ec6df1277789b7382326f50c85a6fdce018c48f4783d6d5111a995c` |

The packager reads file bytes from the working tree, so a CRLF checkout gives different hashes from CI. These hashes are from the LF export. These are development receipts. The release's own `SHA256SUMS` and `release.json` are the authority for the published candidate above. Nothing built from these archives has been run in game; see [status.md](status.md). Earlier development archives (`2.4.1-dev.2`, `2.4.1-dev.3`, `2.4.1-dev.6` and the pre-final `5858fdb6` archive) are superseded, and their hashes are in this file's git history.

## Published SDK 2.4.0 (history)

Tag [`sdk-v2.4.0`](https://github.com/scuba-sc/sco-core/releases/tag/sdk-v2.4.0). The annotated tag peels to Core source `6106fa3639cbcc28f78a1ded8de2707de019f4d3`. The candidate run ([41342490537](https://github.com/scuba-sc/sco-core/actions/runs/41342490537)) and the publication run ([41343086992](https://github.com/scuba-sc/sco-core/actions/runs/41343086992)) both finished successfully at that source. The release manifest records the candidate artifact (`13098182566`), the source identity, the components manifest hash, all payload sizes and digests, and the five SDK profiles.

The five archives were checked against the release's `SHA256SUMS` and `release.json`, then rebuilt from a clean checkout of `6106fa36` and compared byte for byte with the published assets.

| Profile | Archive | SHA-256 | Files |
|---|---|---|---:|
| Combined core and game SDK (`legacy`) | `sco-sdk-2.4.0.zip` | `0df4995624e9b094d24e9c5534b1ea7357f517c83a0a8c8ed6ad7d4d475afcbc` | 355 |
| Core SDK | `sco-sdk-core-2.4.0.zip` | `d2a8313ec5e3a7ae9ff95c253841b40e75454bec9799dccba5cbab9346432a7b` | 158 |
| Core source | `sco-sdk-core-source-2.4.0.zip` | `df756719da0de54ead18973258d3bc35640e26d44088b3b6ffcf8672ebb1ee51` | 443 |
| Star Citizen game overlay | `sco-sdk-game-sc-0.8.0.zip` | `a5881e321bb456a3a17894413a07ece9ce6d3787bd6d1ad7dcc34fc288951f6b` | 203 |
| Star Citizen host source | `sco-sdk-host-source-sc-2.4.0.zip` | `a0aaaba07e3d4eb0d8c264912cd6f2ab23f0d237a99fa07816005790a76efc4c` | 986 |

The 2.4.0 archives are historical evidence, not inputs to current CI.

## Release profile composition

The profile `player-offline` in `tools/release-plugin-profiles.json` is the release plugin list: 12 native plugins, with Loadout among them. Discord is disabled; the other eleven are enabled. The staging tool below builds a folder from that profile for inspection. It does not publish a package or approve anything.

Run the staging tool with real, caller-built artifacts for all 12 entries. The tool builds nothing. Choose an existing absolute staging parent outside any game or launcher folder, and restrict its access to your own account:

```sh
python -B tools/stage_loadout_candidate.py --artifact-root <absolute-artifact-root> --staging-parent <absolute-existing-non-install-directory>
```

The tool validates the artifacts and the tracked plugin defaults, then creates a unique `sco-loadout-candidate-*` folder under the parent and prints its path. Files are created exclusively. The tool refuses an occupied path and never replaces a file. It reports module hashes. It cannot establish where each binary came from.

It also copies the tracked list files to their pack paths:

| Tracked source | Path in the staged tree |
| --- | --- |
| `data/buildables.txt` | `data/plugins/build_catalog/lists/buildables.txt` |
| `data/ships.txt` | `data/plugins/picker_catalog/lists/ships.txt` |
| `data/npcs.txt` | `data/plugins/picker_catalog/lists/npcs.txt` |

The top-level `data/buildables.txt` is not copied, and Loadout's optional `loadout_lists` pack gets no second `buildables.txt`, so the Build list has one source. A missing, redirected, changed or conflicting list stops the run before the folder is created.

Product defaults come from committed `HEAD`. The tool refuses staged or working-tree changes, changes made during the run, and extra untracked or ignored paths under `data/plugins` (it does not open them). It stages checkout bytes only after Git's clean filters map them back to the committed blobs, so line endings in the checkout may differ from the raw blobs.

The items and outfits pack is left out by default. To include it, pass `--lists-source <absolute-directory>` holding `items.txt` and `outfits.txt`. The tracked Loadout manifest is used unless you pass `--lists-manifest <absolute-file>`, which needs a list source. The no-replace list helper runs with buildables off, and conflicting destinations are refused. If list staging fails late, the plugin tree stays and the items and outfits pack can be partial; there is no rollback. A write failure can likewise leave the staged folder incomplete. The printed path names it.

The parent must exist, must not be a redirect, and must be separate from the source, artifact and list paths. Nothing else may change these paths while the tool runs. The path checks do not stop a hostile replacement of the parent on Windows, and the tool cannot find every installed game or launcher folder, so check the parent yourself. The tool never writes into an installation. This is a fresh inspection tree, not an upgrade.

## Historical Loadout consumer proofs

The Loadout consumer ran six synthetic CTest cases against a development `legacy` archive, and a content-host check ran 1 of 1 against a clean Core source, using `tools/test_loadout_content_host.ps1`. Both are synthetic. Gear equip has been run in game; nothing else about Loadout has. Neither check shows full outfit or provider parity.
