// SPDX-License-Identifier: GPL-3.0-only
//! The generated facts about the pinned Core (`tools/game_builds.py` writes `core.json`).

use scol_contract::pinned_core::{plugin_api, sdk, JSON};

/// The hand reader gives what a JSON parser gives, so a regenerated file cannot be misread.
#[test]
fn the_hand_reader_matches_a_json_parser() {
    let doc: serde_json::Value = serde_json::from_str(JSON).expect("core.json is JSON");
    assert_eq!(doc["sdk"].as_str(), Some(sdk().as_str()));
    let (major, minor) = plugin_api();
    assert_eq!(
        doc["plugin_api"].as_str(),
        Some(format!("{major}.{minor}").as_str())
    );
    assert!(
        !JSON.contains("\\\""),
        "the hand reader assumes no escaped quotes"
    );
}

/// The SDK version is a plain release version: three numbers, as the catalogue compares them.
#[test]
fn the_sdk_version_is_three_numbers() {
    let sdk = sdk();
    let core = sdk.split('-').next().unwrap_or_default();
    let parts: Vec<&str> = core.split('.').collect();
    assert_eq!(parts.len(), 3, "{sdk}");
    assert!(
        parts
            .iter()
            .all(|p| !p.is_empty() && p.bytes().all(|b| b.is_ascii_digit())),
        "{sdk}"
    );
}
