# Plugin zip corpus

Good and hostile plugin archives and `plugin.ini` files, shared by the Rust verifier
(`crates/scol-plugins`) and the SDK Python tool (`sdk/tools/sco-plugin-verify.py` in sco-core).

From `launcher-rs/`, run this preparation step before the workspace tests or the Python parity run:

```sh
python tests/zip-corpus/generate.py
cargo test --workspace --locked
```

The first command writes the ZIPs to the ignored `generated/` directory next to `generate.py`.
The Rust verifier, Catalogue and UI tests, and the SDK Python parity runner all read those same ZIPs.
The archives are built byte for byte with the Python standard library and contain inert test bytes.

`manifests/` and `expected.tsv` stay in Git. The verdicts are authored in `generate.py`, not copied
from either verifier. After editing the cases in the generator, run `generate.py --update-inputs`
to refresh those tracked inputs, then rerun the preparation step and tests.

CI checks the tracked inputs with `generate.py --check-inputs`, generates the ZIPs twice with
different Python hash seeds, and compares the file sets and bytes before running the workspace tests.

For Python parity, build `sco-plugin-check` with the CMake file in the product's `external/sco-core/sdk/`.
After preparing the ZIPs, run this from `launcher-rs/`:

```sh
python tests/zip-corpus/run_python.py --checker <path to sco-plugin-check>
```

For a local Core override, pass `--sdk <sco-core>/sdk` and build the checker from that same checkout.
The run reports the Core commit and hashes of the verifier, checker source and checker binary;
changes in these hashes are not failures, but changes in the expected verdicts are.
`PYTHON-TOOL.txt` records a previous run for history. Run this check manually when the verifier,
corpus or selected Core changes.

Only the pass or refuse verdict is compared with Python for refused archives. Message text is not
guaranteed identical (quoting of names and number formatting differ). The Rust test checks the exact
Rust error code against `expected.tsv`.

Both tools passed all files at the pinned commit. Static checks only. None of this has been run in game; see [docs/status.md](../../../docs/status.md).
