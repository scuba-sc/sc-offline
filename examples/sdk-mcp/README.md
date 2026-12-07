# SDK and MCP tutorial sources

Copyable plugin sources with their own IDs, plus scripts that prove them against a development SDK built from Core source. For the tutorial itself (static discovery, building from an archive, checking, installing and reloading), use [sco-core's SDK and MCP tutorial](https://github.com/scuba-sc/sco-core/blob/main/docs/sdk-mcp-tutorial.md).

Use the commands below with a sc-offline revision that includes the [SDK 2.5.0 source-build workflow](../../docs/sdk-candidate.md#sdk-250-development-line). From the sc-offline checkout root, initialize `external/sco-core` and [check the selected SDK](../../docs/sdk-candidate.md) first. The proof uses the kit built from that Core, not an older release download. Both output directories must be new and outside the checkout:

```sh
assets=/absolute/new/path/sdk-development
bash tools/ci-dev-sdk-preflight.sh external/sco-core "$assets"
version=$(cat "$assets/sdk-version.txt")
python3 tools/check_sdk_tutorial.py --archive "$assets/first/sco-sdk-$version.zip" \
  --sums "$assets/first/SHA256SUMS" --work /absolute/new/path/tutorial-dev \
  --sdk-version "$version" --sdk-sha256 "$(cat "$assets/sdk-sha256.txt")" \
  --sdk-source "$(cat "$assets/core-source.sha")" --sdk-profile legacy
```

Add `--prepare-only` to copy the source without verifying the archive or building. The copy script reads and writes UTF-8 explicitly.

The copy goes to `owned-source/plugins/{tutorial_npc,tutorial_inspector}/`: editable code against the public SDK, with its own IDs, commands and export metadata, and its own copies of the fixtures and the shared picker header. Neither copy replaces a production plugin folder or links to host registration. Public ABI identifiers are unchanged. Keep `LICENSE` when you edit or distribute these sources.

## Checking the earlier snapshot

`check_rc2_mcp.py` reproduces the check against the 2026-10-28 SDK snapshot (source `844e136...`). The validation receipt is kept outside this repository. Do not run the script against the 2.4.0 archive, whose source is `6106fa...`. No MCP transcript against 2.4.0 is recorded here. Use the upstream tutorial for current discovery steps.

```sh
python3 examples/sdk-mcp/check_rc2_mcp.py --sdk /absolute/path/rc2/extracted/sco-sdk-2.4.0   --transcript /absolute/new/path/rc2-mcp-transcript.jsonl   --scaffold /absolute/new/path/rc2_probe
```

The transcript holds full requests and replies, including generated code. The scaffold folder is created and filled but not built. Read its files before you use the kit's CMake check target. The check is not an archive authentication step or a live-host check.

The archived receipt covers checks on real archives and synthetic fixtures, including the Linux toolchain setup for the full tutorial proof. Windows and MSVC, game install, reload and cleanup, and runtime MCP were not verified, and none of it has been run in game ([status](../../docs/status.md)).
