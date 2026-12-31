#pragma once
// 5.0.205.51942 world-entry / player-spawn campaign hook set.
// Rows: sco-core src/game/campaign_sigs.cpp (capability offline.campaign).
// Call once from StartOffline on the gate-held game thread, before the entry point runs.
void CampaignInstall();
