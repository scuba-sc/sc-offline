# Status: what works

This page says what has been run in the real game and what has not. Read it before you rely on a feature. Other pages link here instead of repeating it.

A build, a mock, a signature match or a test without the game does not count as a game result. Only the list under "Seen in game" does.

**SDK 2.5.0 development line:** the unreleased 0.8 launcher build on this line uses plugin API 1.1 and game pack 0.8.1. Game build **4.10.200.58746** is its static verification target. The launcher Home SDK label and plugin API come from the selected Core; use [SDK coordinates](sdk-candidate.md) to identify your checkout. The revised offline peer handling and a package from this line are **not run in game**.

**Published:** [v0.7.7](https://github.com/scuba-sc/sc-offline/releases/latest) is stable; [v0.8.0-rc.1](https://github.com/scuba-sc/sc-offline/releases/tag/v0.8.0-rc.1) and [v0.8.0-rc.2](https://github.com/scuba-sc/sc-offline/releases/tag/v0.8.0-rc.2) are pre-releases based on an earlier Core SDK. There is no final 0.8.0 release.

## Offline mode and remote players

On the SDK 2.5.0 development line, the Rust launcher keeps supported private
and VPN IPv4 entries in `multiplayer_allow` and reports and skips public or
invalid entries. A missing or unreachable peer never blocks an otherwise
isolated offline launch. Unproven firewall or live connection evidence still
refuses admission, and the anti-cheat and game-process checks still apply.
The firewall setting does not select the host's bind or peer policy and does
not grant Join consent. The checks so far use fixtures, not live Windows
Firewall or in-game acceptance. Not run in game.

LAN or a private VPN remains the private multiplayer option. For community
internet play, the project owner selected **route B** for design and lab
qualification: a separate multiplayer program handles the authenticated,
encrypted outside-game connection after explicit Join. The game sandbox and
Rule 11 stay unchanged. Direct public game-process access (option A) stays
deferred. No public service or wider playtest is authorized.

Route B should be straightforward to install and join, reconnect reliably, and
explain failures clearly. It must behave well with loss, latency and slow peers.
KCD:MP is a benchmark for player experience and polish only, never a source.
Before proposing wider playtests, the lab must measure join and reconnect, tail
latency, jitter, and queue/drop behavior under those conditions. See the
[multiplayer roadmap draft](https://github.com/scuba-sc/sc-mp/pull/34).

A missing or failed multiplayer component will not block offline mode. No
connection to CIG servers, anti-cheat bypass, telemetry or account tampering is
in scope. Not run in game.

## Release candidate evidence (historical)

**0.8.0-rc.2** was the second development pre-release for testers. Its game DLLs and plugins used the same sources as 0.8.0-rc.1; the launcher window changed ([changelog](../CHANGELOG.md)). See [SDK coordinates](sdk-candidate.md) for the published candidate's SDK identity and the current source build policy.

**Not run in game:** the 0.8.0-rc.2 package. Neither that package nor a new source build inherits a game pass from earlier builds. A tester's report belongs in an issue; the maintainer records results here after checking them. The release candidate test order is in [Release candidates](launcher.md#release-candidates).

## Seen in game

The maintainer ran seven things on game build **4.10.200.58746**, in one or two sessions each. The runs used earlier development packages with the classic launcher (`sc-offline-classic.exe`) and the classic menu. They did not use either published 0.8 candidate or a package from the current development line. The default game DLL still uses the classic menu, but a new binary does not inherit those results.

1. **Startup.** The game started with the mod loaded, and the classic menu opened.
2. **Gear.** Equipping items from the Gear page attached them to the character. The game log shows each attachment.
3. **Build.** An item from the Outposts list was placed from the Build page.
4. **Ships.** A ship spawned, the player boarded it, and Flight Ready worked.
5. **Characters.** A character spawned.
6. **Saved spots.** F7 then F8 really moved the player to the saved spot. The game's own check did not report the arrival, so the plugin now also reads the player's position and says "arrived" within 2 m. That fix has not been run in game. Moving while seated in a ship is untested.
7. **Seat event test.** A small test that logs when the player sits down in a ship seat and stands up again recorded both events.

## Ships in 0.8.0 but not run in game

This heading describes the 0.8 package contents, not a final release. The checks below were run without the game on the candidate or development builds identified here. None of them establishes game acceptance.

**The new launcher** (`sc-offline.exe`):

- **Play.** It has run only against a stand-in program, not the real game. This covers the step that asks Windows for administrator rights, the firewall rules that cut the game's network, the hosts-file line, the Easy Anti-Cheat file rename, and starting the game from that step.
- **The window.** Browse, saving a plugin's settings, Stop, Repair, and the restart after an update.
- **Updating.** The update check has run against GitHub and the file swap against local zips, with rollback. No real update from 0.7.x to 0.8.0 has run.
- **The plugin catalogue.** The commands read a signed list from a local folder only. See "Not in 0.8.0" below.

If the new launcher does not work on your PC, use `sc-offline-classic.exe`. It is the launcher the maintainer's game runs used, and it undoes the PC changes the new one makes ([how](launcher.md#the-classic-launcher)).

**The new menu** (`menu = rust` in `sc-offline.ini`, [Which menu](../README.md#which-menu)). Neither the menu nor the second game DLL it needs has been run in game. That covers opening it with **M**, giving the keyboard and mouse back to the game, resizing, and the "Classic pages" entry. The classic menu is the default and is the one that was seen.

**Capability switches other than gear.** Four switches are on by default and have not run: reading what you wear and carry, changing survival stats, reading four console settings, and native sounds. This build refuses native sounds and logs why. One diagnostic switch is off by default. The gear switch is the one that was run in game and worked. [Capabilities](capabilities.md) lists them all.

**Travel.** The Travel page and `quantum.travel` have not run, including the quantum drive boost and named saved spots. They work only inside the star system you are in.

**Other features.** Crew actions beyond sitting down, NPC commands, removing placed objects, contracts, mining, creative controls, the inspector, ship terminals, hangars and ATC calls, the Squadron 42 page, and gear beyond equipping (weapon attachments and outfits). [Features](features.md) says what each one is for.

**The package.** An earlier 0.8 package was assembled and checked against its file list on a development machine. That is package evidence, not a game result.

## Not in 0.8.0

- **Travel to another planet.** The game lets the mod look up only the place you are already in, so a faraway destination cannot be reached. `quantum.travel` refuses it and says so ([why](features.md#travel-between-places)).
- **A published plugin catalogue.** The launcher can install plugins from a catalogue, but none is published yet, so those commands and the window's Catalogue tab do nothing. You can still add a plugin from a folder or a zip.
- **Multiplayer and the Titanfall and Minecraft links.** They are separate projects and are not in the package.

## Report a problem

[Open an issue](https://github.com/scuba-sc/sc-offline/issues/new/choose) and say which launcher and which menu you used. Include the output of `sc-offline.exe status`, the mod version, the game build, and the files `data/launcher.log`, `data/mod.log` and the game's `Game.log`. Read the logs for personal information before you post them. For a security problem, do not open a public issue; see [SECURITY](../SECURITY.md).

The dated 0.8.0 release and integration receipts are kept outside this repository.
