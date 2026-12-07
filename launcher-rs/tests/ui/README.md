# UI test material

To generate local PNGs of the `scol-ui` window, build with `--features fixtures`, then
run `scol-ui --ui-screenshots tests/ui/screens`. The command saves each page, variants of
Capabilities and Settings, and Russian translations of Plugins and Capabilities.
The screenshots are not tracked: the install is synthetic, but Home shows the host PC's status.
The checks themselves are in `crates/scol-ui/` (`cargo test -p scol-ui` and `scol-ui --ui-self-test`).
None of this has been run in game; see [docs/status.md](../../../docs/status.md).
