# Release runbook: 0.8.0

This is the maintainer's release procedure for the [SDK 2.5.0 source-build workflow](sdk-candidate.md#sdk-250-development-line). Verify that your sc-offline revision includes that workflow and check its Core pin before using it. The commands use `v0.8.0` as an example, not as an existing or approved release. The source-built workflow does not require a published Core SDK tag or a match to previously published Core release assets.

Only maintainers decide what to release, tag, publish, promote or withdraw. A successful CI run is not that decision. A package rebuilt by CI is new evidence: local builds and previous gameplay observations do not establish that this package works in game. See [Status](status.md) for recorded results.

## Release candidate

A product tag with `-rc.<number>` publishes as a pre-release, never Latest. Bump the candidate number for a replacement; do not reuse a tag. Candidates use the same pinned-source build and package checks as other product tags; they do not require a corresponding Core SDK publication. Use candidate-specific release notes that say what testers should try, how to report problems and how to roll back.

For the earlier 0.8.0 candidates and their Core SDK assets, see [historical SDK coordinates](sdk-candidate.md). Those releases are records, not instructions for a new build.

## 1. Prepare the product revision

- Use a clean checkout of the exact product revision you intend to release, with `external/sco-core` and `external/sc-creative` initialized at the recorded gitlinks.
- Agree on the product version, update the version and release notes, and make sure the Rust and C++ launcher versions agree. The product tag must be `v` plus `SCO_VERSION` in `src/version.h`.

## 2. Review the Core pin

Keep the recorded Core revision unless the release intentionally moves it. To change it, run `python tools/update_core.py` (or pass `--rev <ref>`), then review and commit the gitlink together with its generated launcher facts. Do not replace it with a moving checkout in release CI.

## 3. Use a development kit from that exact source

Pinned CI builds the public `legacy` kit from the selected Core commit and passes it to the plugin jobs in the same run. For local reproduction, follow [SDK workflows](sdk-workflows.md). A source-built kit's proof receipt identifies the kit checked; it neither qualifies published assets nor grants authority to publish them.

## 4. Check generated facts

```bash
python tools/capabilities.py --core external/sco-core --check
python tools/game_builds.py --core external/sco-core --check
python tools/check_capability_names.py --core external/sco-core
python tools/check_menu_wording.py
python tools/check_host_wiring.py
```

`game_builds.py` generates the launcher facts for the game builds and the Core SDK/ABI. `capabilities.py` generates the capability snapshot and its reference page. `tools/update_core.py` runs both generators for the selected pin; include those files with any gitlink change.

## 5. Push and open a pull request

```bash
git switch -c release/0.8.0
git commit -am "Prepare sc-offline 0.8.0"
git push -u origin release/0.8.0
gh pr create --draft --base main --title "sc-offline 0.8.0"
```

## 6. Jobs that must be green

| Job | What it proves |
| --- | --- |
| `check` | Host wiring, menu wording, capability names, script and package tests, and the reproducible `development-sdk-kit` from the pinned Core source. |
| `no-scans`, `sdk-headers` | No memory scans in the product source, and only public SDK headers in the plugins. |
| `build` | Release x64 builds with MSVC. **The two-DLL split check:** `dinput8.dll` has no Rust menu hook and `dinput8-rust-menu.dll` has it, and both forward `DirectInput8Create`, are x64 and import no dynamic C runtime. |
| `rust-launcher` | The **Rust launcher job**: the capability table is current, clippy with warnings as errors, every crate's tests, status, dry-run play, install and uninstall compared with the C++ launcher, the golden contract files, the exe's version against `src/version.h`, no dynamic C runtime in the exes, `cargo deny`. It uploads `sc-offline.exe` and `sc_offline_menu.dll`. |
| `launcher-mcp`, `launcher-localization`, `install-aliases` | The read-only MCP server, the launcher's text catalogues, and game-folder discovery. |
| `inspector-sdk-posix`, `npc-sdk-posix`, `loadout-sdk-posix`, `development-sdk-proofs` | Isolated POSIX consumer proofs against the current CI run's kit, plus optional bridge checks on Windows and POSIX. |
| `inspector-sdk`, `npc-sdk`, `loadout-sdk`, `contracts-sdk`, `external-sdk`, `creative-sdk` | Windows player plugins build, run their applicable module tests and the kit's checker, and stage their folders. |
| `release` (tags only) | **The package job.** See step 8. |

None of these jobs runs the game. The scheduled or manually dispatched `core-main` canary is separate from the pinned release build. A green run proves the reported builds and synthetic checks, not behavior in game.

## 7. Merge

Merging is the maintainer's decision. Merge when the jobs above are green and you have read the diff. Release from the merge commit on `main`.

## 8. Tag and let the release job run

Maintainer only. Tag the reviewed merge commit whose pinned checks passed:

```bash
git switch main && git pull
git tag -a v0.8.0 -m "sc-offline 0.8.0" <merge commit>
git push origin v0.8.0
```

The `release` job then:

1. checks the product version against its tag;
2. downloads the launcher, DLL and plugin artifacts built by that same run, including the Rust dependency notices bound to the launcher and menu binaries;
3. runs `tools/package_release.py --check-tree`, which assembles the folder and zip, writes `manifest.json`, checks the zip against the manifest, checks staging provenance, and runs `tools/check_package_tree.py`;
4. publishes under the [product release policy](build.md#release-policy) with the zip and `dinput8.dll`. For `v0.8.0` that means a pre-release, not Latest.

## 9. Verify the published zip

The maintainer independently verifies the downloaded release assets before announcing or promoting them. These are post-publication checks, not package build prerequisites. For the product zip:

```bash
gh release download v0.8.0 -R scuba-sc/sc-offline -p 'sc-offline-v0.8.0.zip' -D check
gh release view v0.8.0 -R scuba-sc/sc-offline --json assets --jq '.assets[] | [.name, .digest]'
python -c "import hashlib,sys; print(hashlib.sha256(open('check/sc-offline-v0.8.0.zip','rb').read()).hexdigest())"
unzip -q check/sc-offline-v0.8.0.zip -d check
python tools/release-manifest.py check check/sc-offline-v0.8.0
python tools/check_package_tree.py --tree check/sc-offline-v0.8.0
```

- The zip's hash equals GitHub's digest.
- **Manifest check:** every file matches `manifest.json`, and no file is unlisted. The manifest's `commit` is the merge commit.
- **Package tree check:** it must print `PASS`. This also runs the **binary path scan** (no drive letter and user folder, home folder, cargo registry or toolchain path in any `.exe` or `.dll`) and the link check.
- Open `docs/launcher.md` in the unpacked folder and follow one link into the repository: it should open the file at tag `v0.8.0`.

Also verify the standalone `dinput8.dll` against the published asset digest and the DLL in the verified zip. Confirm that a candidate is a pre-release and is not Latest. If Core assets are published separately, verify them independently against Core's own publication metadata; product CI does not qualify them.

## 10. First checks in game

These are maintainer-run acceptance checks for the exact package, not part of build or release CI. Use an authorized offline game setup and a folder you can restore. Stop at the first failure and report what did not run in [Status](status.md).

1. **The default path: the new launcher and the classic menu.** Extract the zip, leave `menu = imgui`, run `sc-offline.exe` and press Play. Expect one administrator prompt, the firewall rules for `StarCitizen.exe`, the RSI Launcher and `CrashHandler.exe` (and **no** multiplayer rule, because `multiplayer = off`), the hosts-file line and the Easy Anti-Cheat rename. The game starts, the classic menu opens on **M**, and gear equip from the Gear page attaches items. Close the game: `sc-offline.exe status` must then show no PC change left over.
2. **The classic launcher.** Run `sc-offline-classic.exe play` the same way. This is the launcher the earlier runs used. Then run `sc-offline-classic.exe uninstall` and check `status` again.
3. **The new menu.** Set `menu = rust`, run `sc-offline.exe` and Play. The launcher installs `dinput8-rust-menu.dll` as `dinput8.dll`. Check that the menu opens on **M**, gives the keyboard and mouse back to the game, and resizes. Set `menu = imgui` again afterwards.

Also run once, before promoting: **Stop** from the window and `sc-offline.exe stop`; and, if the 0.7.x launcher you have supports `update_channel = prerelease`, an update from 0.7.x to 0.8.0 on a copy of an old install.

## 11. Mark the release latest

Maintainer only. The stable channel checks `/releases/latest`, which does not return pre-releases, and the launcher refuses pre-releases on that channel. A release candidate stays a pre-release. To promote a final version such as `v0.8.0`:

```bash
gh release edit v0.8.0 -R scuba-sc/sc-offline --prerelease=false --latest
```

Verify the published assets before promoting. Follow [Release policy](build.md#release-policy) for gameplay evidence; if the build has not been run in game, say so in the release notes and the CHANGELOG.

## 12. Rollback

**A player returns to 0.7.x.**

1. Run `sc-offline.exe uninstall` (or `sc-offline-classic.exe uninstall`). It takes the mod out of the game folder and undoes the PC changes. `status` must show nothing left over.
2. Download the 0.7.x zip you want (for example 0.7.8.3) from the [releases page](https://github.com/scuba-sc/sc-offline/releases) and extract it over the folder. `sc-offline.ini` and `data\` (wallet, saved places) are kept. The 0.7.x launcher warns about settings it does not know and carries on. Plugin folders that only 0.8.0 had stay in `data\plugins\`; remove them if 0.7.x logs a problem with one. This path has not been run.
3. Turn `check_updates` off in `sc-offline.ini` if you do not want the launcher to offer 0.8.0 again.

**Pull the release.**

1. Make an earlier release the latest: `gh release edit v0.7.8.3 -R scuba-sc/sc-offline --latest`. Players who have not updated stop being offered 0.8.0.
2. Mark 0.8.0 as a pre-release again: `gh release edit v0.8.0 -R scuba-sc/sc-offline --prerelease`. Or delete it with `gh release delete v0.8.0 -R scuba-sc/sc-offline --cleanup-tag`, which also removes the tag and cannot be undone; delete only on the maintainer's decision.
3. Say so in the CHANGELOG and the release notes.

Players who already updated stay on 0.8.0: the updater only offers a newer version, so it cannot move them back. They follow the steps above by hand.
