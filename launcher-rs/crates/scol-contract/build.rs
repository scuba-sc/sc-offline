// SPDX-License-Identifier: GPL-3.0-only
use std::{env, path::PathBuf, process::Command};

fn main() {
    let manifest = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").unwrap());
    let repo = manifest.join("../../..");
    let generator = repo.join("tools/game_builds.py");
    let core = env::var_os("SCO_CORE_DIR")
        .filter(|path| !path.is_empty())
        .map_or_else(|| repo.join("external/sco-core"), PathBuf::from);
    let out = env::var_os("OUT_DIR").unwrap();
    let python = env::var_os("PYTHON")
        .unwrap_or_else(|| if cfg!(windows) { "python" } else { "python3" }.into());

    println!("cargo:rerun-if-env-changed=SCO_CORE_DIR");
    println!("cargo:rerun-if-env-changed=PYTHON");
    println!("cargo:rerun-if-changed={}", generator.display());
    for input in [
        "sdk/VERSION",
        "include/sco_api.h",
        "include/sc_game_pack.h",
        "docs/game/builds.json",
    ] {
        println!("cargo:rerun-if-changed={}", core.join(input).display());
    }

    let status = Command::new(python)
        .arg(generator)
        .arg("--core")
        .arg(core)
        .arg("--out-dir")
        .arg(out)
        .status()
        .expect("launch Core metadata generator (install Python 3 or set PYTHON)");
    assert!(
        status.success(),
        "Core metadata generation failed; initialize external/sco-core or set SCO_CORE_DIR to a checkout"
    );
}
