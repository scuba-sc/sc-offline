// SPDX-License-Identifier: GPL-3.0-only
#include "patches.h"
#include "sco/caps.h"
#include "sco/game/features.h"
#include "sco/game/offline.h"
#include "sco/hook.h"
#include "sco/signatures.h"

#include <array>
#include <string_view>

namespace off = sco::game::offline;
namespace {
// The real product patch function writes to this synthetic image, never to game
// memory.
std::array<uint8_t, 256> image{};
constexpr size_t kHandshake = 32;
constexpr size_t kStride = 24;
constexpr size_t kBoot = 176;
constexpr size_t kFlag = 196;
constexpr size_t kMegamap = 208;
const uint8_t *denied = nullptr;
bool denyHandshake = false;
int activeScopes = 0;
int deniedAttempts = 0;

bool Ready(std::string_view cap) {
  return cap == "offline.force_offline" || cap == "offline.boot_pu_all" ||
         cap == "offline.megamap_case" ||
         (cap == "offline.handshake" && !denyHandshake);
}

int Fail(const char *message) {
  std::fprintf(stderr, "%s\n", message);
  return 1;
}
} // namespace

Section g_text, g_rdata;
Section FindSection(const char *) { return {image.data(), image.size()}; }
void Log(const char *, ...) {}
void LogPatch(const char *, const PatchStatus &) {}
uint8_t *NearData(size_t) { std::abort(); }

bool WriteCode(uint8_t *at, const uint8_t *data, size_t size, DWORD &err) {
  if (at == denied) {
    ++deniedAttempts;
    err = ERROR_ACCESS_DENIED;
    return false;
  }
  std::memcpy(at, data, size);
  return true;
}

namespace sco {
uint8_t *Sig(const char *id) {
  const std::string_view row(id);
  if (row == "offline.is_online_store")
    return image.data();
  if (row == "offline.is_online_flag")
    return image.data() + kFlag;
  if (row == "offline.boot_frontend_request")
    return image.data() + kBoot;
  if (row == "offline.str_megamap_pu_all")
    return image.data() + 224;
  if (row == "offline.str_sc_default")
    return image.data() + 248;
  if (row == "offline.megamap_tolower_call")
    return image.data() + kMegamap;
  if (row.starts_with("offline.handshake_gate.")) {
    const int index = row.back() - '1';
    if (index >= 0 && index < off::kHandshakeSites)
      return image.data() + kHandshake + index * kStride;
  }
  std::fprintf(stderr, "Unexpected synthetic signature lookup: %s\n", id);
  std::abort();
}
int32_t Rel32(const uint8_t *) { std::abort(); }
} // namespace sco

namespace sco::caps {
Result SetFromSignatures(const char *name, const char *const *, size_t) {
  return Ready(name) ? Result::Ok : Result::Unavailable;
}
bool Has(const char *name) { return Ready(name); }
} // namespace sco::caps

namespace sco::game::offline {
const Capability *Capabilities(size_t &count) {
  static constexpr Capability caps[] = {
      {"offline.force_offline", nullptr, 0},
      {"offline.handshake", nullptr, 0},
      {"offline.megamap_case", nullptr, 0},
      {"offline.boot_pu_all", nullptr, 0},
  };
  count = sizeof(caps) / sizeof(*caps);
  return caps;
}
} // namespace sco::game::offline

namespace sco::game::features {
const Capability *Capabilities(size_t &count) {
  count = 0;
  return nullptr;
}
} // namespace sco::game::features

namespace sco::hook {
MemoryProtectScope::MemoryProtectScope(void *address, size_t) {
  if (address == denied) {
    ++deniedAttempts;
    return;
  }
  ok_ = true;
  ++activeScopes;
}
MemoryProtectScope::~MemoryProtectScope() {
  if (ok_)
    --activeScopes;
}
uint32_t LastOsError() { return ERROR_ACCESS_DENIED; }
} // namespace sco::hook

int main(int argc, char **argv) {
  if (argc != 2)
    return Fail("Supply one offline patch test scenario.");
  const std::string_view scenario = argv[1];
  denyHandshake = scenario == "missing-handshake";
  if (scenario == "write-refused")
    denied = image.data() + kHandshake + (off::kHandshakeSites - 1) * kStride +
             off::kHandshakeJe;
  else if (!denyHandshake && scenario != "complete")
    return Fail("Unknown offline patch test scenario.");
  if (!SetEnvironmentVariableA("SC_OFFLINE_BOOT_MAP", "PU_All"))
    return Fail("Cannot configure test boot request.");
  const auto original = image;
  const bool applied = ApplyOfflinePatches();
  if (activeScopes != 0)
    return Fail("Writable memory left on exit from offline patching.");

  if (scenario == "complete") {
    if (!applied || g_isOnlineFlag != image.data() + kFlag ||
        image[0] == original[0] || image[kBoot + 3] == original[kBoot + 3] ||
        image[kMegamap] == original[kMegamap])
      return Fail("A complete offline pair did not enable the requested boot "
                  "and independent patches.");
    for (int i = 0; i < off::kHandshakeSites; ++i) {
      const size_t at = kHandshake + i * kStride + off::kHandshakeJe;
      if (image[at] == original[at])
        return Fail("A handshake site was not applied.");
    }
    return 0;
  }

  if (denied && deniedAttempts != 1)
    return Fail("The test did not reach the late handshake write refusal.");
  if (applied)
    return Fail(
        "Incomplete offline handshake was reported as a successful boot.");
  if (image != original || g_isOnlineFlag)
    return Fail("Incomplete offline handshake left partial boot state.");
  return 0;
}
