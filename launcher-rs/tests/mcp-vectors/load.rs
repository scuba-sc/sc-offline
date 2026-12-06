// SPDX-License-Identifier: GPL-3.0-only
use std::{env, fs, path::PathBuf};

use serde_json::Value;

const GENERATE: &str =
    "From the repository root, configure and build launcher_mcp_dump as shown in \
    launcher-rs/tests/mcp-vectors/README.md, then run \
    `ctest --test-dir build/launcher-mcp -C Release -R '^launcher_mcp_vectors$'`. \
    Set SCOL_MCP_VECTORS to the absolute path of the generated vectors.json.";

pub fn vectors() -> Value {
    let path = PathBuf::from(
        env::var_os("SCOL_MCP_VECTORS")
            .unwrap_or_else(|| panic!("SCOL_MCP_VECTORS is not set. {GENERATE}")),
    );
    let bytes = fs::read(&path).unwrap_or_else(|err| {
        panic!(
            "cannot read C++ MCP vectors at {}: {err}. {GENERATE}",
            path.display()
        )
    });
    serde_json::from_slice(&bytes).unwrap_or_else(|err| {
        panic!(
            "invalid C++ MCP vectors at {}: {err}. {GENERATE}",
            path.display()
        )
    })
}
