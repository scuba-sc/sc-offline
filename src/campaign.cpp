// 5.0.205.51942 world-entry and player-spawn campaign hook set.
//
// Ported from the campaign hook research into the
// host, so the launcher path completes world entry and spawn without external
// driver processes. The 35 signature rows live in sco-core
// (src/game/campaign_sigs.cpp, capability offline.campaign); this file installs
// the 18 early hooks, the 11 runtime sites and starts the worker that feeds the
// handle map, the GameRules tag and the GrantPlayerOwnedTokens key.
//
// All game code is patched once from StartOffline while the game entry point is
// held by the startup gate. The worker re-checks the patched sites for 65 s
// after the runtime-set point (it only writes when a site differs) and
// otherwise only touches data (handle map entry, tag word, grant key).
//
// Evidence: the recorded offline bring-up runs,
// the campaign status docs. Not verified beyond the recorded runs; see the docs for what
// was and was not run in game.
#include "campaign.h"

#include "common.h"
#include "patches.h"
#include "sco/hook.h"
#include "sco/signatures.h"

#include <cstdint>
#include <cstring>
#include <initializer_list>
#include <vector>

namespace {

// ---- arena layout (one 16 KiB RWX arena within +-2 GiB of .text)
// ------------------------------

constexpr size_t kArenaBytes = 0x4000;
constexpr size_t kCaveSlot = 0x200;
constexpr size_t kFirstCave = 0x1000;
constexpr int kCaveCount = 18;

// Runtime data cells (cave code addresses these RIP-relative).
constexpr size_t kFakeObj =
    0x100; // fake handle-map object; [kFakeObj] = vtable
constexpr size_t kFakeTag = 0x0FC;    // two u16 before the object: 0, 2
constexpr size_t kFakeVt = 0x200;     // vtable (campaign slots through 0x8A0)
constexpr size_t kStubB = 0xA00;      // mov al,1; ret
constexpr size_t kStubC = 0xA10;      // mov al,1; ret
constexpr size_t kStubD = 0xA20;      // mov rax, rdata; ret
constexpr size_t kStubA = 0xA30;      // mov rax, rdata; ret
constexpr size_t kStubE = 0xA40;      // ret
constexpr size_t kFakeData = 0x500;   // [kFakeData] = kFakeString
constexpr size_t kFakeString = 0x540; // "OFFLINE\0"
constexpr size_t kZeroStruct = 0xB00; // 0x100 zero bytes (p2 null path)
constexpr size_t kStore = 0xC00;      // qword: shard store saved by store_hook
constexpr size_t kGate = 0xC08;       // qword: GameRules gate return
constexpr size_t kCtx = 0xC10;        // qword: CreatePlayerStreamingBubble ctx
constexpr size_t kKeyIn = 0xC18;
constexpr size_t kKeyR0 = 0xC20;
constexpr size_t kKeyCalls = 0xC28;
constexpr size_t kKeyRetries = 0xC30;
constexpr size_t kKeyPick = 0xC38; // dword
constexpr size_t kKeyCand = 0xC40; // 4 qwords
constexpr size_t kH5R12 = 0xC60;
constexpr size_t kH5Vt = 0xC68;
constexpr size_t kH5Res = 0xC70;
constexpr size_t kH5Cnt = 0xC78;
constexpr size_t kTypeHits = 0xC80;
constexpr size_t kFbHits = 0xC88;

// Interoperability constants recorded for 5.0.205.51942.
constexpr uint64_t kPlayerGeid = 204100515959ULL; // 0x2F8556B877
constexpr uint64_t kHandleKey = kPlayerGeid - 7;  // 0x2F8556B870
constexpr uint64_t kKeyRoot = 0x2E90EDD001ULL;
constexpr uint64_t kKeyStanton = 0x2E90EDD065ULL;
constexpr uint64_t kKeyNyx = 0x2E90EDD067ULL;
constexpr uint64_t kKeyPyro = 0x2E90EDD004ULL;
constexpr uint64_t kPtrMask = 0xFFFFFFFFFFFFULL; // handle pointers are 48-bit

static_assert(kPlayerGeid == 0x2F8556B877ULL, "player GEID constant");

uint8_t *g_arena = nullptr;
uint8_t *g_handleMapGlobal = nullptr;
uint8_t *g_grantGlobal = nullptr;
uint8_t *g_gameRulesGlobal = nullptr;
ULONGLONG g_startTick = 0;

uint8_t *Cell(size_t off) { return g_arena + off; }
uint8_t *CaveAt(int slot) {
  return g_arena + kFirstCave + static_cast<size_t>(slot) * kCaveSlot;
}

// Image base + RVA. g_text starts at the module base + 0x1000 (.text
// VirtualAddress).
uint8_t *Rv(uintptr_t rva) { return g_text.base - 0x1000 + rva; }

// ---- tiny x86-64 emitter for the caves
// ---------------------------------------------------------

class Asm {
public:
  Asm(uint8_t *base, size_t limit) : base_(base), limit_(limit) {}

  bool Ok() const { return ok_; }
  const char *Error() const { return err_; }

  void B(std::initializer_list<uint8_t> bs) { Put(bs.begin(), bs.size()); }
  void I32(uint32_t v) {
    uint8_t b[4] = {static_cast<uint8_t>(v), static_cast<uint8_t>(v >> 8),
                    static_cast<uint8_t>(v >> 16),
                    static_cast<uint8_t>(v >> 24)};
    Put(b, sizeof(b));
  }
  void I64(uint64_t v) {
    uint8_t b[8];
    for (int i = 0; i < 8; ++i)
      b[i] = static_cast<uint8_t>(v >> (8 * i));
    Put(b, sizeof(b));
  }

  int Label() {
    labels_.push_back(SIZE_MAX);
    return static_cast<int>(labels_.size()) - 1;
  }
  void Bind(int l) {
    if (!ok_)
      return;
    if (l < 0 || static_cast<size_t>(l) >= labels_.size() ||
        labels_[l] != SIZE_MAX) {
      Fail("bad label bind");
      return;
    }
    labels_[l] = code_.size();
  }

  // Rel32/RIP disp fields: the field is 4 bytes and is the last part of the
  // instruction unless `trailing` bytes follow it (e.g. mov [rip+disp32],
  // imm32).
  void Rel32Abs(const void *t) {
    AddFix(4, false, false, true, reinterpret_cast<uintptr_t>(t), -1, 0);
  }
  void Rel32Lbl(int l) { AddFix(4, false, false, false, 0, l, 0); }
  void Rel8Abs(const void *t) {
    AddFix(1, true, false, true, reinterpret_cast<uintptr_t>(t), -1, 0);
  }
  void Rel8Lbl(int l) { AddFix(1, true, false, false, 0, l, 0); }
  void Rip32Abs(const void *t, size_t trailing = 0) {
    AddFix(4, false, true, true, reinterpret_cast<uintptr_t>(t), -1, trailing);
  }

  void Jmp(const void *t) {
    B({0xE9});
    Rel32Abs(t);
  }
  void Jmp(int l) {
    B({0xE9});
    Rel32Lbl(l);
  }
  void Jmp8(int l) {
    B({0xEB});
    Rel8Lbl(l);
  }
  void Call(const void *t) {
    B({0xE8});
    Rel32Abs(t);
  }
  void Jcc32(uint8_t cc, const void *t) {
    B({0x0F, cc});
    Rel32Abs(t);
  }
  void Jcc32(uint8_t cc, int l) {
    B({0x0F, cc});
    Rel32Lbl(l);
  }
  void Jcc8(uint8_t cc, const void *t) {
    B({cc});
    Rel8Abs(t);
  }
  void Jcc8(uint8_t cc, int l) {
    B({cc});
    Rel8Lbl(l);
  }

  bool Finalize(std::vector<uint8_t> &out) {
    if (!ok_)
      return false;
    for (Fix &f : fixes_) {
      uintptr_t target;
      if (f.absolute) {
        target = f.target;
      } else {
        if (f.label < 0 || static_cast<size_t>(f.label) >= labels_.size() ||
            labels_[f.label] == SIZE_MAX) {
          Fail("unbound label");
          return false;
        }
        target = reinterpret_cast<uintptr_t>(base_) + labels_[f.label];
      }
      const int64_t next =
          static_cast<int64_t>(reinterpret_cast<uintptr_t>(base_)) +
          static_cast<int64_t>(f.pos + f.width + f.trailing);
      const int64_t delta = static_cast<int64_t>(target) - next;
      if (f.rel8) {
        if (delta < -128 || delta > 127) {
          Fail("rel8 out of range");
          return false;
        }
        code_[f.pos] = static_cast<uint8_t>(static_cast<int8_t>(delta));
      } else {
        if (delta < INT32_MIN || delta > INT32_MAX) {
          Fail("rel32/rip32 out of range");
          return false;
        }
        const int32_t d = static_cast<int32_t>(delta);
        for (int i = 0; i < 4; ++i)
          code_[f.pos + i] =
              static_cast<uint8_t>(static_cast<uint32_t>(d) >> (8 * i));
      }
    }
    out = code_;
    return true;
  }

private:
  struct Fix {
    size_t pos;
    uint8_t width;
    bool rel8;
    bool rip;
    bool absolute;
    uintptr_t target;
    int label;
    size_t trailing;
  };

  void Fail(const char *why) {
    if (ok_) {
      ok_ = false;
      snprintf(err_, sizeof(err_), "%s", why);
    }
  }
  void Put(const uint8_t *p, size_t n) {
    if (!ok_)
      return;
    if (code_.size() + n > limit_) {
      Fail("cave limit exceeded");
      return;
    }
    code_.insert(code_.end(), p, p + n);
  }
  void AddFix(uint8_t width, bool rel8, bool rip, bool absolute,
              uintptr_t target, int label, size_t trailing) {
    if (!ok_)
      return;
    if (code_.size() + width + trailing > limit_) {
      Fail("cave limit exceeded");
      return;
    }
    const size_t pos = code_.size();
    const uint8_t zeros[4] = {0, 0, 0, 0};
    Put(zeros, width);
    fixes_.push_back(
        Fix{pos, width, rel8, rip, absolute, target, label, trailing});
  }

  uint8_t *base_;
  size_t limit_;
  std::vector<uint8_t> code_;
  std::vector<size_t> labels_;
  std::vector<Fix> fixes_;
  bool ok_ = true;
  char err_[96] = "";
};

// ---- patched-site bookkeeping (worker repair pass)
// ---------------------------------------------

constexpr int kMaxItems = 48;
struct PatchedItem {
  const char *name;
  uint8_t *at;
  uint8_t bytes[24];
  size_t len;
};
PatchedItem g_items[kMaxItems];
int g_itemCount = 0;

static void Hex(char *out, size_t cap, const uint8_t *p, size_t n) {
  size_t used = 0;
  out[0] = '\0';
  for (size_t i = 0; i < n && used + 3 < cap; ++i) {
    used += static_cast<size_t>(
        snprintf(out + used, cap - used, "%s%02x", i ? " " : "", p[i]));
  }
}

static bool Expect(const char *name, const uint8_t *at, const uint8_t *want,
                   size_t n) {
  if (memcmp(at, want, n) == 0)
    return true;
  char have[64], exp[64];
  Hex(have, sizeof(have), at, n > 16 ? 16 : n);
  Hex(exp, sizeof(exp), want, n > 16 ? 16 : n);
  Log("[!] campaign: %s: site bytes differ at 0x%p (have %s, expected %s); "
      "skipped",
      name, at, have, exp);
  return false;
}

// Writes the bytes and records them for the worker repair pass.
static bool Patch(const char *name, uint8_t *at, const uint8_t *bytes,
                  size_t n) {
  if (!sco::hook::WriteCode(at, bytes, n)) {
    Log("[!] campaign: %s: write failed at 0x%p (os %u)", name, at,
        sco::hook::LastOsError());
    return false;
  }
  if (g_itemCount < kMaxItems) {
    PatchedItem &it = g_items[g_itemCount++];
    it.name = name;
    it.at = at;
    it.len = n;
    memcpy(it.bytes, bytes, n);
  }
  return true;
}

static uint8_t *RowAt(const char *id, uintptr_t rva, const char *name) {
  uint8_t *p = sco::Sig(id);
  uint8_t *want = Rv(rva);
  if (!p) {
    Log("[!] campaign: %s: row %s unresolved", name, id);
    return nullptr;
  }
  if (p != want) {
    Log("[!] campaign: %s: row %s resolved at 0x%p, expected 0x%p (unsupported "
        "game build)",
        name, id, p, want);
    return nullptr;
  }
  return p;
}

// Builds the cave in the slot and hooks `site` (E9 rel32 + nops to hookLen).
static bool InstallCave(const char *name, int slot, Asm &a, uint8_t *site,
                        size_t hookLen) {
  std::vector<uint8_t> code;
  if (!a.Finalize(code)) {
    Log("[!] campaign: %s: cave failed (%s)", name, a.Error());
    return false;
  }
  uint8_t *cave = CaveAt(slot);
  if (!sco::hook::WriteCode(cave, code.data(), code.size())) {
    Log("[!] campaign: %s: cave write failed (os %u)", name,
        sco::hook::LastOsError());
    return false;
  }
  const int64_t rel =
      static_cast<int64_t>(reinterpret_cast<uintptr_t>(cave)) -
      static_cast<int64_t>(reinterpret_cast<uintptr_t>(site) + 5);
  if (hookLen < 5 || hookLen > 14 || rel < INT32_MIN || rel > INT32_MAX) {
    Log("[!] campaign: %s: hook out of range or bad length", name);
    return false;
  }
  uint8_t hook[14];
  hook[0] = 0xE9;
  const int32_t r32 = static_cast<int32_t>(rel);
  memcpy(hook + 1, &r32, 4);
  for (size_t i = 5; i < hookLen; ++i)
    hook[i] = 0x90;
  return Patch(name, site, hook, hookLen);
}

// ---- early hooks (installed before the game entry point runs)
// ----------------------------------

static bool InstallKeyLookup(int slot) {
  static const char *kName = "key_lookup";
  uint8_t *site = RowAt("campaign.key_lookup", 0x2CB124D, kName);
  static const uint8_t kExpect[] = {0x48, 0x8B, 0xCF, 0x48,
                                    0x8B, 0x10}; // mov rcx,rdi; mov rdx,[rax]
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  a.B({0x48, 0x8B, 0xCF}); // mov rcx,rdi
  a.B({0x48, 0x8B, 0x10}); // mov rdx,[rax]
  a.B({0x48, 0xFF, 0x05});
  a.Rip32Abs(Cell(kKeyCalls)); // inc qword [keyCalls]
  a.B({0x48, 0x89, 0x15});
  a.Rip32Abs(Cell(kKeyIn));      // mov [keyIn],rdx
  a.B({0x48, 0x83, 0xFA, 0xFC}); // cmp rdx,-4
  const int tryList = a.Label();
  a.Jcc32(0x84, tryList); // je try_list
  a.B({0xFF, 0xD3});      // call rbx
  a.B({0x48, 0x89, 0x05});
  a.Rip32Abs(Cell(kKeyR0)); // mov [keyR0],rax
  a.B({0x48, 0x85, 0xC0});  // test rax,rax
  a.Jcc32(0x84, tryList);
  a.B({0x48, 0x83, 0x38, 0x00}); // cmp qword [rax],0
  a.Jcc32(0x84, tryList);
  a.Jmp(site + 8); // back to the epilogue
  a.Bind(tryList);
  a.B({0x48, 0xFF, 0x05});
  a.Rip32Abs(Cell(kKeyRetries)); // inc qword [keyRetries]
  const uint64_t cands[4] = {kKeyRoot, kKeyNyx, kKeyStanton, kKeyPyro};
  for (int i = 0; i < 4; ++i) {
    a.B({0x48, 0x89, 0xF9}); // mov rcx,rdi
    a.B({0x48, 0xBA});
    a.I64(cands[i]);   // movabs rdx,cand
    a.B({0xFF, 0xD3}); // call rbx
    a.B({0x48, 0x89, 0x05});
    a.Rip32Abs(Cell(kKeyCand + 8 * i)); // mov [keyCand[i]],rax
    a.B({0x48, 0x85, 0xC0});            // test rax,rax
    const int next = a.Label();
    a.Jcc32(0x84, next);
    a.B({0x48, 0x83, 0x38, 0x00}); // cmp qword [rax],0
    a.Jcc32(0x84, next);
    a.B({0xC7, 0x05});
    a.Rip32Abs(Cell(kKeyPick), 4);
    a.I32(static_cast<uint32_t>(i + 1)); // mov dword [keyPick], i+1
    a.Jmp(site + 8);
    a.Bind(next);
  }
  a.Jmp(site + 8);
  return InstallCave(kName, slot, a, site, 6);
}

static bool InstallTypeCheck(int slot) {
  static const char *kName = "type_check";
  uint8_t *site = RowAt("campaign.type_check", 0x2ED14ED, kName);
  static const uint8_t kExpect[] = {0xE8, 0x9E, 0x31, 0x70,
                                    0xFD}; // call 0x5d4690
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  a.B({0x48, 0xFF, 0x05});
  a.Rip32Abs(Cell(kTypeHits));                     // inc qword [typeHits]
  a.B({0x48, 0x89, 0xF1});                         // mov rcx,rsi
  a.B({0x48, 0x8B, 0x41, 0x60});                   // mov rax,[rcx+0x60]
  a.B({0x0F, 0xB6, 0x80, 0xD0, 0x00, 0x00, 0x00}); // movzx eax, byte [rax+0xd0]
  a.B({0x84, 0xC0});                               // test al,al
  const int done = a.Label();
  a.Jcc8(0x75, done);      // jnz done
  a.B({0x4C, 0x8B, 0x01}); // mov r8,[rcx]
  a.B({0x4D, 0x85, 0xC0}); // test r8,r8
  a.Jcc8(0x74, done);      // je done
  const int isSys = a.Label(), isRoot = a.Label(), other = a.Label();
  a.B({0x41, 0x81, 0xF8});
  a.I32(0xE90EDD01u);
  a.Jcc8(0x74, isRoot);
  a.B({0x41, 0x81, 0xF8});
  a.I32(0xE90EDD04u);
  a.Jcc8(0x74, isSys);
  a.B({0x41, 0x81, 0xF8});
  a.I32(0xE90EDD65u);
  a.Jcc8(0x74, isSys);
  a.B({0x41, 0x81, 0xF8});
  a.I32(0xE90EDD67u);
  a.Jcc8(0x74, isSys);
  a.Jcc8(0x75, other); // jne other
  a.Bind(isSys);
  a.B({0xB0, 0x02});
  a.Jmp8(done); // al = 2 (system)
  a.Bind(isRoot);
  a.B({0xB0, 0x01});
  a.Jmp8(done); // al = 1 (root)
  a.Bind(other);
  a.B({0xB0, 0x03}); // al = 3 (other)
  a.Bind(done);
  a.Jmp(site + 5);
  return InstallCave(kName, slot, a, site, 5);
}

static bool InstallB16ff0Guard(int slot) {
  static const char *kName = "b16ff0_guard";
  uint8_t *site = RowAt("campaign.b16ff0_guard", 0xB16FF0, kName);
  static const uint8_t kExpect[] = {
      0x48, 0x83, 0xEC, 0x28, 0x8B, 0x51}; // sub rsp,0x28; mov edx,[rcx+0x38]
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  a.B({0x48, 0x85, 0xC9}); // test rcx,rcx
  const int orig = a.Label();
  a.Jcc8(0x75, orig);      // jnz orig
  a.B({0x31, 0xC0, 0xC3}); // xor eax,eax; ret
  a.Bind(orig);
  a.B({0x48, 0x83, 0xEC, 0x28}); // sub rsp,0x28
  a.B({0x8B, 0x51, 0x38});       // mov edx,[rcx+0x38]
  a.Jmp(site + 7);
  return InstallCave(kName, slot, a, site, 6);
}

static bool InstallMapAt(int slot) {
  static const char *kName = "mapat_fallback";
  uint8_t *site = RowAt("campaign.mapat_fallback", 0x2A668E8, kName);
  static const uint8_t kExpect[] = {0x48, 0x8D,
                                    0x0D}; // lea rcx,[rip+..] (throw path)
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int none = a.Label();
  a.B({0x48, 0x8B, 0x86, 0xA0, 0x00, 0x00, 0x00}); // mov rax,[rsi+0xa0]
  a.B({0x48, 0x85, 0xC0});                         // test rax,rax
  a.Jcc32(0x84, none);
  a.B({0x48, 0x8B, 0x00}); // mov rax,[rax] (first node)
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, none);
  a.B({0x48, 0x8B, 0x78, 0x10}); // mov rdi,[rax+0x10] (key)
  a.B({0x48, 0x8D, 0x58, 0x18}); // lea rbx,[rax+0x18] (value)
  a.B({0x48, 0xB9});
  a.I64(static_cast<uint64_t>(
      reinterpret_cast<uintptr_t>(site - 0x18))); // movabs rcx, epilogue
  a.B({0xFF, 0xE1});                              // jmp rcx
  a.Bind(none);
  a.B({0x31, 0xDB}); // xor ebx,ebx
  a.B({0x48, 0xB9});
  a.I64(static_cast<uint64_t>(reinterpret_cast<uintptr_t>(site - 0x18)));
  a.B({0xFF, 0xE1});
  return InstallCave(kName, slot, a, site, 7);
}

static bool InstallMapAt2(int slot) {
  static const char *kName = "mapat2_fallback";
  uint8_t *site = RowAt("campaign.mapat2_fallback", 0x2B34B40, kName);
  static const uint8_t kExpect[] = {0x48, 0x8D,
                                    0x0D}; // lea rcx,[rip+..] (throw path)
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int none = a.Label();
  a.B({0x49, 0x8B, 0x40, 0x08}); // mov rax,[r8+8] (sentinel)
  a.B({0x48, 0x8B, 0x00});       // mov rax,[rax] (first node)
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, none);
  a.B({0x4C, 0x8B, 0x48, 0x10}); // mov r9,[rax+0x10] (key)
  a.B({0x48, 0xB9});
  a.I64(static_cast<uint64_t>(reinterpret_cast<uintptr_t>(
      site - 0x0E))); // movabs rcx, test rax; add rax,0x18; ...
  a.B({0xFF, 0xE1});
  a.Bind(none);
  a.B({0x31, 0xC0}); // xor eax,eax
  a.B({0x48, 0xB9});
  a.I64(static_cast<uint64_t>(reinterpret_cast<uintptr_t>(
      site - 0x05))); // movabs rcx, add rsp,0x28; ret
  a.B({0xFF, 0xE1});
  return InstallCave(kName, slot, a, site, 7);
}

static bool InstallPredicateGuard(int slot) {
  static const char *kName = "predicate_guard";
  uint8_t *site = RowAt("campaign.predicate_guard", 0x29B08E0, kName);
  static const uint8_t kExpect[] = {0x48, 0x83, 0xEC, 0x28,
                                    0xE8, 0x57}; // sub rsp,0x28; call rel32
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int zero = a.Label();
  a.B({0x48, 0x8B, 0x41, 0x18}); // mov rax,[rcx+0x18]
  a.B({0x48, 0x85, 0xC0});       // test rax,rax
  a.Jcc8(0x74, zero);            // je zero
  a.B({0x0F, 0xB6, 0x40, 0x46}); // movzx eax, byte [rax+0x46]
  a.B({0xC3});                   // ret
  a.Bind(zero);
  a.B({0x31, 0xC0, 0xC3}); // xor eax,eax; ret
  return InstallCave(kName, slot, a, site, 6);
}

static bool InstallP1Guard(int slot) {
  static const char *kName = "p1_guard";
  uint8_t *site = RowAt("campaign.p1_guard", 0x75FD818, kName);
  static const uint8_t kExpect[] = {0x48, 0x8B, 0x08, 0x48,
                                    0x8B}; // mov rcx,[rax]; mov rdx,[rcx+0x240]
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int nul = a.Label();
  a.B({0x48, 0x85, 0xC0});                         // test rax,rax
  a.Jcc32(0x84, nul);                              // je null
  a.B({0x48, 0x8B, 0x08});                         // mov rcx,[rax]
  a.B({0x48, 0x8B, 0x91, 0x40, 0x02, 0x00, 0x00}); // mov rdx,[rcx+0x240]
  a.Jmp(site + 0x0A);                              // mov rcx,rax; call rdx
  a.Bind(nul);
  a.Jmp(site + 0x14); // mov r15d,-1
  return InstallCave(kName, slot, a, site, 5);
}

static bool InstallP2Guard(int slot) {
  static const char *kName = "p2_guard";
  uint8_t *site = RowAt("campaign.p2_guard", 0x75FD862, kName);
  static const uint8_t kExpect[] = {0x48, 0x8B, 0x08, 0x4C,
                                    0x8B}; // mov rcx,[rax]; mov r9,[rcx+0xa8]
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int nul = a.Label();
  a.B({0x48, 0x85, 0xC0}); // test rax,rax
  a.Jcc32(0x84, nul);
  a.B({0x48, 0x8B, 0x08});                         // mov rcx,[rax]
  a.B({0x4C, 0x8B, 0x89, 0xA8, 0x00, 0x00, 0x00}); // mov r9,[rcx+0xa8]
  a.Jmp(site + 0x0A);                              // mov rcx,rax; call r9
  a.Bind(nul);
  a.B({0x48, 0x8D, 0x05});
  a.Rip32Abs(Cell(kZeroStruct)); // lea rax,[zeroStruct]
  a.Jmp(site + 0x5B);            // vmovups ymm0,[rax]
  return InstallCave(kName, slot, a, site, 5);
}

static bool InstallQ1Guard(int slot) {
  static const char *kName = "q1_guard";
  uint8_t *site = RowAt("campaign.q1_guard", 0xBCCA7F, kName);
  static const uint8_t kExpect[] = {0x48, 0x8B, 0x08, 0x48, 0x8B,
                                    0x91, 0x40, 0x02, 0x00, 0x00};
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int nul = a.Label();
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, nul);
  a.B({0x48, 0x8B, 0x08});
  a.B({0x48, 0x8B, 0x91, 0x40, 0x02, 0x00, 0x00});
  a.Jmp(site + 0x0A); // mov rcx,rax; call rdx
  a.Bind(nul);
  a.Jmp(site + 0x11); // mov eax,-1
  return InstallCave(kName, slot, a, site, 10);
}

static bool InstallQ2Guard(int slot) {
  static const char *kName = "q2_guard";
  uint8_t *site = RowAt("campaign.q2_guard", 0xBCCB5D, kName);
  static const uint8_t kExpect[] = {0x48, 0x8B, 0x08, 0x4C, 0x8B,
                                    0x89, 0xA8, 0x00, 0x00, 0x00};
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int nul = a.Label();
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, nul);
  a.B({0x48, 0x8B, 0x08});
  a.B({0x4C, 0x8B, 0x89, 0xA8, 0x00, 0x00, 0x00});
  a.Jmp(site + 0x0A); // mov rcx,rax; call r9
  a.Bind(nul);
  a.Jmp(site + 0x12); // xorps xmm0,xmm0 ...
  return InstallCave(kName, slot, a, site, 10);
}

static bool InstallCallGuard(const char *name, const char *row, uintptr_t rva,
                             int slot) {
  uint8_t *site = RowAt(row, rva, name);
  static const uint8_t kCall = 0xE8;
  if (!site || !Expect(name, site, &kCall, 1))
    return false;
  int32_t disp = 0;
  memcpy(&disp, site + 1, 4);
  uint8_t *callee = site + 5 + disp;

  Asm a(CaveAt(slot), kCaveSlot);
  const int skip = a.Label();
  a.B({0x48, 0x85, 0xF6}); // test rsi,rsi
  a.Jcc8(0x74, skip);      // je skip
  a.Call(callee);          // call callee (rel32 from the live bytes)
  a.Bind(skip);
  a.Jmp(site + 5);
  return InstallCave(name, slot, a, site, 5);
}

static bool InstallU1Guard(int slot) {
  static const char *kName = "u1_guard";
  uint8_t *site = RowAt("campaign.u1_guard", 0x2AAD360, kName);
  static const uint8_t kExpect[] = {
      0x4C, 0x8B, 0xDC, 0x49,
      0x89, 0x5B, 0x20}; // mov r11,rsp; mov [r11+0x20],rbx
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int ret0 = a.Label();
  a.B({0x48, 0x83, 0x79, 0x30, 0x00}); // cmp qword [rcx+0x30],0
  a.Jcc32(0x84, ret0);                 // je ret0
  a.B({0x4C, 0x8B, 0xDC});             // mov r11,rsp
  a.B({0x49, 0x89, 0x5B, 0x20});       // mov [r11+0x20],rbx
  a.Jmp(site + 7);                     // push rbp ...
  a.Bind(ret0);
  a.B({0x31, 0xC0, 0xC3}); // xor eax,eax; ret
  return InstallCave(kName, slot, a, site, 7);
}

static bool InstallStoreHook(int slot) {
  static const char *kName = "store_hook";
  uint8_t *site = RowAt("campaign.store_hook", 0x2CB1130, kName);
  static const uint8_t kExpect[] = {0x48, 0x89, 0x5C, 0x24,
                                    0x08}; // mov [rsp+8],rbx
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int skip = a.Label();
  a.B({0x48, 0x85, 0xC9}); // test rcx,rcx
  a.Jcc8(0x74, skip);      // je skip
  a.B({0x48, 0x89, 0x0D});
  a.Rip32Abs(Cell(kStore)); // mov [store],rcx
  a.Bind(skip);
  a.B({0x48, 0x89, 0x5C, 0x24, 0x08}); // mov [rsp+8],rbx (orig)
  a.Jmp(site + 5);
  return InstallCave(kName, slot, a, site, 5);
}

static bool InstallFallbackBypass(int slot) {
  static const char *kName = "fallback_bypass";
  uint8_t *site = RowAt("campaign.fallback_bypass", 0x2ED1589, kName);
  static const uint8_t kExpect[] = {0x48, 0x8D,
                                    0x0D}; // lea rcx,[rip+..]; call fallback
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int tryroot = a.Label(), loop = a.Label(), left = a.Label();
  const int loop2 = a.Label(), left2 = a.Label();
  const int found = a.Label(), found2 = a.Label(), testv = a.Label();
  const int use0 = a.Label(), use0b = a.Label(), done = a.Label();

  a.B({0x48, 0xFF, 0x05});
  a.Rip32Abs(Cell(kFbHits)); // inc qword [fbHits]
  a.B({0x48, 0x8B, 0x05});
  a.Rip32Abs(Cell(kStore)); // mov rax,[store]
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, tryroot);
  a.B({0x48, 0x8B, 0x40, 0x68}); // mov rax,[rax+0x68] (tree root)
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, tryroot);
  a.B({0x48, 0xB9});
  a.I64(kKeyStanton); // movabs rcx, Stanton key
  a.Bind(loop);
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, tryroot);
  a.B({0x48, 0x39, 0x48, 0x20}); // cmp [rax+0x20],rcx
  a.Jcc32(0x84, found);          // je found
  a.Jcc32(0x82, left);           // jb left
  a.B({0x48, 0x8B, 0x40, 0x08});
  a.Jmp(loop); // mov rax,[rax+8]; jmp loop
  a.Bind(left);
  a.B({0x48, 0x8B, 0x00});
  a.Jmp(loop); // mov rax,[rax]; jmp loop
  a.Bind(tryroot);
  a.B({0x48, 0xB9});
  a.I64(kKeyRoot); // movabs rcx, root key
  a.B({0x48, 0x8B, 0x05});
  a.Rip32Abs(Cell(kStore));
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, use0);
  a.B({0x48, 0x8B, 0x40, 0x68});
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, use0);
  a.Bind(loop2);
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, use0);
  a.B({0x48, 0x39, 0x48, 0x20});
  a.Jcc32(0x84, found2);
  a.Jcc32(0x82, left2);
  a.B({0x48, 0x8B, 0x40, 0x08});
  a.Jmp(loop2);
  a.Bind(left2);
  a.B({0x48, 0x8B, 0x00});
  a.Jmp(loop2);
  a.Bind(found);
  a.B({0x48, 0x8B, 0x40, 0x28});
  a.Jmp(testv); // value ptr = [node+0x28]
  a.Bind(found2);
  a.B({0x48, 0x8B, 0x40, 0x28});
  a.Bind(testv);
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, use0);
  a.B({0x48, 0x8B, 0x00}); // rax = [hierarchy node] = geid
  a.B({0x48, 0x85, 0xC0});
  a.Jcc32(0x84, use0b);
  a.B({0x48, 0x89, 0xC7});
  a.Jmp(done); // mov rdi,rax
  a.Bind(use0);
  a.Bind(use0b);
  a.B({0x48, 0xBF});
  a.I64(kKeyStanton); // movabs rdi, Stanton key
  a.Bind(done);
  a.B({0x48, 0x8B, 0x74, 0x24, 0x68}); // mov rsi,[rsp+0x68]
  a.B({0x48, 0x8B, 0x6C, 0x24, 0x50}); // mov rbp,[rsp+0x50]
  a.B({0x48, 0xB9});
  a.I64(static_cast<uint64_t>(
      reinterpret_cast<uintptr_t>(site + 12))); // 0x2ed1595
  a.B({0xFF, 0xE1});
  return InstallCave(kName, slot, a, site, 7);
}

static bool InstallHook5(int slot) {
  static const char *kName = "hook5";
  uint8_t *site = RowAt("campaign.hook5", 0x21F87FB, kName);
  static const uint8_t kExpect[] = {0x49, 0x8B, 0x04, 0x24, 0xFF,
                                    0x90, 0x88, 0x07, 0x00, 0x00};
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  a.B({0x4C, 0x89, 0x25});
  a.Rip32Abs(Cell(kH5R12));      // mov [h5_r12],r12
  a.B({0x49, 0x8B, 0x04, 0x24}); // mov rax,[r12]
  a.B({0x48, 0x89, 0x05});
  a.Rip32Abs(Cell(kH5Vt));                   // mov [h5_vt],rax
  a.B({0xFF, 0x90, 0x88, 0x07, 0x00, 0x00}); // call [rax+0x788]
  a.B({0x48, 0x89, 0x05});
  a.Rip32Abs(Cell(kH5Res)); // mov [h5_res],rax
  a.B({0x48, 0xFF, 0x05});
  a.Rip32Abs(Cell(kH5Cnt)); // inc qword [h5_cnt]
  a.Jmp(site + 10);
  return InstallCave(kName, slot, a, site, 10);
}

static bool InstallSkipAiPriority() {
  static const char *kName = "skip_ai_priority";
  uint8_t *site = RowAt("campaign.skip_ai_priority", 0x21F8760, kName);
  static const uint8_t kExpect[] = {0x48, 0x89, 0x5C, 0x24,
                                    0x10}; // mov [rsp+0x10],rbx
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;
  static const uint8_t kRet[] = {0xC3};
  return Patch(kName, site, kRet, sizeof(kRet));
}

static bool InstallPriorityStub() {
  static const char *kName = "priority_stub";
  uint8_t *site = RowAt("campaign.priority_stub", 0x21FB6B0, kName);
  static const uint8_t kExpect[] = {0x48, 0x89, 0x5C, 0x24, 0x10, 0x48,
                                    0x89, 0x6C, 0x24, 0x18, 0x48, 0x89,
                                    0x74, 0x24, 0x20, 0x57, 0x48, 0x83};
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;
  // xor eax,eax; mov [rdx],rax; mov [rdx+8],rax; mov [rdx+0x10],rax; mov
  // rax,rdx; ret
  static const uint8_t kStub[] = {0x48, 0x31, 0xC0, 0x48, 0x89, 0x02,
                                  0x48, 0x89, 0x42, 0x08, 0x48, 0x89,
                                  0x42, 0x10, 0x48, 0x89, 0xD0, 0xC3};
  return Patch(kName, site, kStub, sizeof(kStub));
}

// ---- runtime sites (applied on the same gate-held thread)
// --------------------------------------

static bool InstallGateReturn(int slot) {
  static const char *kName = "gate_return";
  uint8_t *site = RowAt("campaign.gate_return", 0x2F15C60, kName);
  static const uint8_t kExpect[] = {0x48, 0x8B, 0xC8, 0x48,
                                    0x85, 0xC0}; // mov rcx,rax; test rax,rax
  if (!site || !Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  a.B({0x48, 0x89, 0x05});
  a.Rip32Abs(Cell(kGate)); // mov [gateCell],rax
  a.B({0x48, 0x89, 0xC1}); // mov rcx,rax
  a.B({0x48, 0x85, 0xC0}); // test rax,rax
  a.Jmp(site + 6);         // jne rel32 ... (orig)
  return InstallCave(kName, slot, a, site, 6);
}

static bool InstallBubbleHook(int slot, uint8_t *bubbleRow) {
  static const char *kName = "streaming_bubble_hook";
  uint8_t *site = bubbleRow - 0xAE; // 0x180B700: mov [rsp+0x18],rbx
  static const uint8_t kExpect[] = {0x48, 0x89, 0x5C, 0x24, 0x18};
  if (!Expect(kName, site, kExpect, sizeof(kExpect)))
    return false;

  Asm a(CaveAt(slot), kCaveSlot);
  const int have = a.Label();
  a.B({0x48, 0x89, 0x0D});
  a.Rip32Abs(Cell(kCtx));        // mov [ctxCell],rcx
  a.B({0x48, 0x8B, 0x41, 0x20}); // mov rax,[rcx+0x20]
  a.B({0x48, 0x85, 0xC0});       // test rax,rax
  a.Jcc8(0x75, have);            // jne have
  a.B({0x48, 0xB8});
  a.I64(kPlayerGeid);            // movabs rax, player GEID
  a.B({0x48, 0x89, 0x41, 0x20}); // mov [rcx+0x20],rax
  a.Bind(have);
  a.B({0x48, 0x89, 0x5C, 0x24, 0x18}); // mov [rsp+0x18],rbx (orig)
  a.Jmp(site + 5);
  return InstallCave(kName, slot, a, site, 5);
}

static bool InstallRuntimeDirect() {
  struct Site {
    const char *name;
    const char *row;
    uintptr_t rva;
    const uint8_t *expect;
    size_t expectLen;
    const uint8_t *write;
    size_t writeLen;
    int writeOff;
  };
  // WaitForAsyncSpawns: live133 is a DONE stub; restore the stock prologue head
  // (14 bytes; the 0x18 byte that completes mov [rax+0x18],rdi follows on
  // disk).
  static const uint8_t kWfaExpect[] = {0xC6, 0x02, 0x01, 0xC7, 0x42,
                                       0x08, 0x00, 0x00, 0x00, 0x00,
                                       0x48, 0x89, 0xD0, 0xC3, 0x18};
  static const uint8_t kWfaWrite[] = {0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08,
                                      0x48, 0x89, 0x70, 0x10, 0x48, 0x89, 0x78};
  static const uint8_t kHasFinExpect[] = {0xB3, 0x01};
  static const uint8_t kHasFinWrite[] = {0x32, 0xDB};
  static const uint8_t kPredExpect[] = {0x80, 0x79, 0x0E, 0x03,
                                        0x0F, 0x93, 0xC0, 0xC3};
  static const uint8_t kPredWrite[] = {0x04};
  static const uint8_t kBubbleExpect[] = {0xE9, 0xD4, 0x00, 0x00, 0x00, 0x90};
  static const uint8_t kBubbleWrite[] = {0x0F, 0x85, 0xD3, 0x00, 0x00, 0x00};
  static const uint8_t kGrantJeExpect[] = {0x90, 0x90};
  static const uint8_t kGrantJeWrite[] = {0x74, 0x0C};
  static const uint8_t kWfpExpect[] = {0x4D, 0x8B, 0x45, 0x10, 0x48,
                                       0xB8, 0x70, 0xB8, 0x56, 0x85,
                                       0x2F, 0x00, 0x00, 0x00};
  uint8_t kWfpWrite[8];
  const uint64_t geid = kPlayerGeid;
  memcpy(kWfpWrite, &geid, 8);
  static const uint8_t kTlsExpect[] = {0x48, 0x83, 0xEC, 0x28, 0xE8};
  static const uint8_t kTlsWrite[] = {0xB0, 0x01, 0xC3};
  static const uint8_t kOccExpect[] = {0x48, 0x8D, 0x4B, 0x08, 0x88,
                                       0x03, 0x4C, 0x8D, 0x0D, 0x2A,
                                       0x14, 0xBA, 0x05, 0xBA, 0x74};
  static const uint8_t kDone[] = {0xC6, 0x02, 0x01, 0xC7, 0x42, 0x08, 0x00,
                                  0x00, 0x00, 0x00, 0x48, 0x89, 0xD0, 0xC3};
  static const uint8_t kWfrExpect[] = {0x48, 0x89, 0x5C, 0x24, 0x08, 0x48,
                                       0x89, 0x74, 0x24, 0x10, 0x48, 0x89,
                                       0x7C, 0x24, 0x18, 0x41, 0x56};
  static const uint8_t kEnteredExpect[] = {0x48, 0x89, 0x5C, 0x24, 0x08, 0x57,
                                           0x48, 0x83, 0xEC, 0x20, 0x48, 0x8B,
                                           0x41, 0x10, 0x48, 0x8B};
  uint8_t kOccWrite[15];
  static const uint8_t kOccHead[] = {0xC6, 0x03, 0x01, 0xC7, 0x43, 0x08,
                                     0x00, 0x00, 0x00, 0x00, 0xE9};
  memcpy(kOccWrite, kOccHead, sizeof(kOccHead));

  const Site sites[] = {
      {"wait_async_spawns", "campaign.wait_async_spawns", 0x2F159A0, kWfaExpect,
       sizeof(kWfaExpect), kWfaWrite, sizeof(kWfaWrite), 0},
      {"has_finalize_deps", "campaign.has_finalize_deps", 0x6D660B6,
       kHasFinExpect, sizeof(kHasFinExpect), kHasFinWrite, sizeof(kHasFinWrite),
       0},
      {"spawn_predicate", "campaign.spawn_predicate", 0x6CBBCF0, kPredExpect,
       sizeof(kPredExpect), kPredWrite, sizeof(kPredWrite), 3},
      {"streaming_bubble", "campaign.streaming_bubble", 0x180B7AE,
       kBubbleExpect, sizeof(kBubbleExpect), kBubbleWrite, sizeof(kBubbleWrite),
       0},
      {"grant_je", "campaign.grant_je", 0x180C0BF, kGrantJeExpect,
       sizeof(kGrantJeExpect), kGrantJeWrite, sizeof(kGrantJeWrite), 0},
      {"wfp_geid", "campaign.wfp_geid", 0x84707AC, kWfpExpect,
       sizeof(kWfpExpect), kWfpWrite, sizeof(kWfpWrite), 6},
      {"tls_flag", "campaign.tls_flag", 0x6F8C70, kTlsExpect,
       sizeof(kTlsExpect), kTlsWrite, sizeof(kTlsWrite), 0},
      {"on_client_connect", "campaign.on_client_connect", 0x2F11FE9, kOccExpect,
       sizeof(kOccExpect), kOccWrite, sizeof(kOccWrite), 0},
      {"wait_gamerules_spawning", "campaign.wait_gamerules_spawning", 0x2F15EC0,
       kWfrExpect, sizeof(kWfrExpect), kDone, sizeof(kDone), 0},
      {"on_client_entered", "campaign.on_client_entered", 0x2F12090,
       kEnteredExpect, sizeof(kEnteredExpect), kDone, sizeof(kDone), 0},
  };

  bool all = true;
  for (const Site &s : sites) {
    uint8_t *row = RowAt(s.row, s.rva, s.name);
    if (!row || !Expect(s.name, row, s.expect, s.expectLen)) {
      all = false;
      continue;
    }
    uint8_t *write = const_cast<uint8_t *>(s.write);
    uint8_t stackBuf[16];
    if (strcmp(s.name, "on_client_connect") == 0) {
      const int64_t rel =
          static_cast<int64_t>(reinterpret_cast<uintptr_t>(Rv(0x2F12072))) -
          static_cast<int64_t>(reinterpret_cast<uintptr_t>(row) + 15);
      if (rel < INT32_MIN || rel > INT32_MAX) {
        Log("[!] campaign: %s: rel32 out of range", s.name);
        all = false;
        continue;
      }
      const int32_t r32 = static_cast<int32_t>(rel);
      memcpy(kOccWrite + 11, &r32, 4);
      write = kOccWrite;
    } else if (s.write == kWfpWrite) {
      write = kWfpWrite;
    } else {
      memcpy(stackBuf, s.write, s.writeLen);
      write = stackBuf;
    }
    if (!Patch(s.name, row + s.writeOff, write, s.writeLen))
      all = false;
  }
  return all;
}

// ---- fake handle-map object
// --------------------------------------------------------------------

// Discord 2027-01-01 02:20. +0xA58008 is outside kArenaBytes and is
// intentionally left for a separate object rather than written out of bounds.
constexpr size_t kFakeVtStubSlots[] = {
    0x018, 0x030, 0x038, 0x060, 0x068, 0x070, 0x0B0, 0x160,
    0x268, 0x6E8, 0x778, 0x7B8, 0x7D0, 0x7E0, 0x8A0, 0x010,
    0x020, 0x028, 0x040, 0x050, 0x058, 0x078, 0x128, 0x130,
    0x220, 0x318, 0x390, 0x6C8, 0x6F0, 0x6F8, 0x700, 0x720,
    0x7F8,
};

static void SetupFakeObject() {
  auto w64 = [](uint8_t *p, uint64_t v) { memcpy(p, &v, 8); };
  auto w16 = [](uint8_t *p, uint16_t v) { memcpy(p, &v, 2); };
  uint8_t *A = g_arena;
  for (size_t slot : kFakeVtStubSlots) {
    w64(A + kFakeVt + slot,
        static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kStubE)));
  }
  w64(A + kFakeObj,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kFakeVt)));
  w16(A + kFakeTag, 0);
  w16(A + kFakeTag + 2, 2);
  w64(A + kFakeVt + 0x008,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kStubA)));
  w64(A + kFakeVt + 0x050,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kStubB)));
  w64(A + kFakeVt + 0x058,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kStubC)));
  w64(A + kFakeVt + 0x078,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kStubD)));
  w64(A + kFakeVt + 0x390,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kStubE)));
  w64(A + kFakeVt + 0x7F8,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kStubE)));
  A[kStubB] = 0xB0;
  A[kStubB + 1] = 0x01;
  A[kStubB + 2] = 0xC3;
  A[kStubC] = 0xB0;
  A[kStubC + 1] = 0x01;
  A[kStubC + 2] = 0xC3;
  A[kStubE] = 0xC3;
  uint8_t movabsRet[13] = {0x48, 0xB8, 0, 0, 0, 0, 0, 0, 0, 0, 0xC3, 0, 0};
  const uint64_t data =
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kFakeData));
  memcpy(movabsRet + 2, &data, 8);
  memcpy(A + kStubD, movabsRet, 11);
  memcpy(A + kStubA, movabsRet, 11);
  w64(A + kFakeData,
      static_cast<uint64_t>(reinterpret_cast<uintptr_t>(A + kFakeString)));
  memcpy(A + kFakeString, "OFFLINE", 8);
  FlushInstructionCache(GetCurrentProcess(), A, kArenaBytes);
}

// ---- worker: data feeds and patch re-check
// -----------------------------------------------------

template <typename T> static bool SafeRead(uintptr_t addr, T *out) {
  __try {
    *out = *reinterpret_cast<const volatile T *>(addr);
    return true;
  } __except (EXCEPTION_EXECUTE_HANDLER) {
    return false;
  }
}

static bool SafeRead64(uintptr_t addr, uint64_t *out) {
  return SafeRead<uint64_t>(addr, out);
}

static bool SafeWrite64(uintptr_t addr, uint64_t v) {
  sco::hook::MemoryProtectScope scope(reinterpret_cast<void *>(addr),
                                      sizeof(uint64_t));
  if (!scope.Succeeded())
    return false;
  *reinterpret_cast<volatile uint64_t *>(addr) = v;
  return true;
}

static bool SafeWrite16(uintptr_t addr, uint16_t v) {
  sco::hook::MemoryProtectScope scope(reinterpret_cast<void *>(addr),
                                      sizeof(uint16_t));
  if (!scope.Succeeded())
    return false;
  *reinterpret_cast<volatile uint16_t *>(addr) = v;
  return true;
}

static size_t HandleIndex(uint64_t key, uint64_t cap) {
  const uint64_t m = ~0ULL;
  const uint64_t r9 = ((key << 21) + (~key)) & m;
  uint64_t rax = r9 ^ (r9 >> 24);
  const uint64_t r8 = (rax * 0x109ULL) & m;
  rax = r8 ^ (r8 >> 14);
  const uint64_t rcx = (rax * 0x15ULL) & m;
  rax = rcx ^ (rcx >> 28);
  rax = (rax * 0x80000001ULL) & m;
  return static_cast<size_t>(rax & (cap - 1));
}

static void RepairPatched(int *repairs, int *checks) {
  for (int i = 0; i < g_itemCount; ++i) {
    PatchedItem &it = g_items[i];
    ++*checks;
    if (memcmp(it.at, it.bytes, it.len) == 0)
      continue;
    if (sco::hook::WriteCode(it.at, it.bytes, it.len)) {
      ++*repairs;
      Log("[campaign] repair: %s at 0x%p rewritten (game had changed its "
          "bytes)",
          it.name, it.at);
    }
  }
}

static void LogSnapshot(ULONGLONG tSec) {
  uint64_t calls = 0, retries = 0, keyIn = 0, keyR0 = 0, typeHits = 0,
           fbHits = 0, h5 = 0, gate = 0, ctx = 0;
  uint32_t pick = 0;
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kKeyCalls)), &calls);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kKeyRetries)), &retries);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kKeyIn)), &keyIn);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kKeyR0)), &keyR0);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kTypeHits)), &typeHits);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kFbHits)), &fbHits);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kH5Cnt)), &h5);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kGate)), &gate);
  SafeRead64(reinterpret_cast<uintptr_t>(Cell(kCtx)), &ctx);
  SafeRead<uint32_t>(reinterpret_cast<uintptr_t>(Cell(kKeyPick)), &pick);
  Log("[campaign] t=%llus key(calls=%llu retries=%llu in=0x%llx r0=0x%llx "
      "pick=%u) typeHits=%llu fbHits=%llu h5=%llu gate=0x%llx ctx=0x%llx",
      tSec, calls, retries, keyIn, keyR0, pick, typeHits, fbHits, h5, gate,
      ctx);
}

// Applies the 11 runtime rows + gate return hook + bubble hook. Called from the
// worker at T+35 s, matching the runtime set (~40 s after launch);
// applying these before the game entry point ran broke frontend boot (access
// violation at 0xA09D92, 2026-12-31).
static bool InstallRuntimeSet() {
  const bool directAll = InstallRuntimeDirect();
  int directOk = 0;
  {
    // Count the 10 direct runtime rows individually for the summary.
    static const char *const kDirect[] = {
        "wait_async_spawns", "has_finalize_deps", "spawn_predicate",
        "streaming_bubble",  "grant_je",          "wfp_geid",
        "tls_flag",          "on_client_connect", "wait_gamerules_spawning",
        "on_client_entered"};
    for (int i = 0; i < g_itemCount; ++i)
      for (const char *d : kDirect)
        if (strcmp(g_items[i].name, d) == 0) {
          ++directOk;
          break;
        }
  }
  const bool gateOk = InstallGateReturn(16);
  uint8_t *bubbleRow =
      RowAt("campaign.streaming_bubble", 0x180B7AE, "streaming_bubble_hook");
  bool bubbleOk = false;
  if (bubbleRow) {
    // The row's bytes were checked by InstallRuntimeDirect; the hook sits 0xAE
    // before it.
    bubbleOk = InstallBubbleHook(17, bubbleRow);
  }
  const int runtime =
      directOk +
      (gateOk ? 1
              : 0); // 11 rows (bubble hook belongs to the streaming_bubble row)
  Log("[+] campaign: runtime rows %d/11 (direct %d/10=%s, gate=%s, "
      "bubble_hook=%s)",
      runtime, directOk, directAll ? "ok" : "FAILED", gateOk ? "ok" : "FAILED",
      bubbleOk ? "ok" : "FAILED");
  return directOk == 10 && gateOk && bubbleOk;
}

static DWORD WINAPI CampaignWorker(LPVOID) {
  Log("[campaign] worker started");
  const ULONGLONG t0 = g_startTick;
  // The runtime set applied ~40 s after launch; StartOffline is a
  // few seconds in.
  for (;;) {
    if (GetTickCount64() - t0 >= 35000)
      break;
    Sleep(100);
  }
  Log("[campaign] worker awake t=%llums", GetTickCount64() - t0);
  // Feed bisect switches (env, =1 to skip): isolate which worker data feed
  // drives the establishment stack overflow seen on 2026-12-31.
  auto envOn = [](const char *name) {
    char buf[8] = "";
    return GetEnvironmentVariableA(name, buf, sizeof(buf)) > 0 && buf[0] == '1';
  };
  const bool noMap = envOn("SC_OFFLINE_CAMPAIGN_NO_MAP");
  const bool noTag = envOn("SC_OFFLINE_CAMPAIGN_NO_TAG");
  const bool noGrant = envOn("SC_OFFLINE_CAMPAIGN_NO_GRANT");
  if (noMap || noTag || noGrant)
    Log("[campaign] feed bisect:%s%s%s", noMap ? " no-map" : "",
        noTag ? " no-tag" : "", noGrant ? " no-grant" : "");
  if (!InstallRuntimeSet())
    Log("[!] campaign: runtime set incomplete (see above); data feeds still "
        "run");

  int repairs = 0, checks = 0, injects = 0, grantsSet = 0, tagAttempts = 0;
  bool tagDone = false, repairLogged = false;
  ULONGLONG lastRepair = 0, lastMap = 0, lastTag = 0, lastGrant = 0,
            lastSnap = 0;

  for (;;) {
    const ULONGLONG now = GetTickCount64();
    const ULONGLONG t = now - t0;

    // 1) Re-check every patched site for 65 s (until T+100 s); write only on
    // mismatch.
    if (t <= 100000 && now - lastRepair >= 250) {
      lastRepair = now;
      RepairPatched(&repairs, &checks);
    }

    // 2) Handle-map entry: keep the fake player object present while the world
    // loads (T+120 s).
    if (!noMap && t <= 120000 && now - lastMap >= 250) {
      lastMap = now;
      uint64_t obj = 0, cap = 0, keys = 0, vals = 0;
      if (SafeRead64(reinterpret_cast<uintptr_t>(g_handleMapGlobal), &obj) &&
          obj && SafeRead64(static_cast<uintptr_t>(obj + 0x120), &cap) && cap &&
          (cap & (cap - 1)) == 0 &&
          SafeRead64(static_cast<uintptr_t>(obj + 0x130), &keys) &&
          SafeRead64(static_cast<uintptr_t>(obj + 0x138), &vals) && keys &&
          vals) {
        const size_t idx = HandleIndex(kHandleKey, cap);
        uint64_t curKey = 0, curVal = 0;
        const uint64_t fake =
            static_cast<uint64_t>(reinterpret_cast<uintptr_t>(Cell(kFakeObj)));
        if (!(SafeRead64(keys + idx * 8, &curKey) &&
              SafeRead64(vals + idx * 8, &curVal) && curKey == kHandleKey &&
              curVal == fake)) {
          if (SafeWrite64(keys + idx * 8, kHandleKey) &&
              SafeWrite64(vals + idx * 8, fake)) {
            ++injects;
            if (injects <= 6 || injects % 20 == 0)
              Log("[campaign] handle-map entry set #%d idx=%zu cap=%llu "
                  "obj=0x%llx",
                  injects, idx, cap, obj);
          }
        }
      }
    }

    // 3) GameRules tag word: [v-2] = 2, once the chain resolves.
    //    gr = [gamerules_global]; p2 = [gr+0x5b8]; g3 = [p2+0x30]; hh = g3 &
    //    mask; h8 = [hh+8]; v = h8 & mask; write u16 [v-2] = 2.
    if (!noTag && !tagDone && t <= 120000 && now - lastTag >= 200) {
      lastTag = now;
      ++tagAttempts;
      uint64_t gr = 0, p2 = 0, g3 = 0, hh = 0, h8 = 0, v = 0;
      if (SafeRead64(reinterpret_cast<uintptr_t>(g_gameRulesGlobal), &gr) &&
          gr && SafeRead64(static_cast<uintptr_t>(gr + 0x5B8), &p2) && p2 &&
          SafeRead64(static_cast<uintptr_t>(p2 + 0x30), &g3) &&
          (g3 & kPtrMask)) {
        hh = g3 & kPtrMask;
        if ((hh >> 47) == 0 &&
            SafeRead64(static_cast<uintptr_t>(hh + 8), &h8) &&
            (h8 & kPtrMask)) {
          v = h8 & kPtrMask;
          if ((v >> 47) == 0 && v > 0x10000) {
            uint16_t cur = 0xFFFF;
            const bool readOk =
                SafeRead<uint16_t>(static_cast<uintptr_t>(v - 2), &cur);
            if (SafeWrite16(static_cast<uintptr_t>(v - 2), 2)) {
              tagDone = true;
              Log("[campaign] gamerules tag set: gr=0x%llx p2=0x%llx hh=0x%llx "
                  "v=0x%llx [v-2]=%u->2 t=%llums (attempts=%d)",
                  gr, p2, hh, v, readOk ? cur : 0xFFFF, t, tagAttempts);
            }
          }
        }
      }
      if (!tagDone && tagAttempts == 1)
        Log("[campaign] gamerules chain not ready yet; retrying");
    }

    // 4) GrantPlayerOwnedTokens key every 1.5 s (T+120 s).
    if (!noGrant && t <= 120000 && now - lastGrant >= 1500) {
      lastGrant = now;
      uint64_t go = 0, cur = 0;
      // go = the grant object stored at the global (ONE deref, matching the recorded reference);
      // the token key lives at go+0x30D8. The earlier port dereferenced go once
      // more and wrote the player GEID into the wrong object, corrupting it;
      // the PU_All run then crashed on a later release (0x301D70).
      if (SafeRead64(reinterpret_cast<uintptr_t>(g_grantGlobal), &go) && go &&
          SafeRead64(static_cast<uintptr_t>(go + 0x30D8), &cur) &&
          cur != kPlayerGeid) {
        if (SafeWrite64(static_cast<uintptr_t>(go + 0x30D8), kPlayerGeid)) {
          ++grantsSet;
          if (grantsSet <= 6 || grantsSet % 10 == 0)
            Log("[campaign] grant key set #%d go=0x%llx 0x%llx -> 0x%llx "
                "t=%llums",
                grantsSet, go, cur, kPlayerGeid, t);
        }
      }
    }

    // 5) Snapshot every 10 s for the first 180 s; one repair-pass summary after
    // it ends.
    if (t <= 180000 && now - lastSnap >= 10000) {
      lastSnap = now;
      LogSnapshot(t / 1000);
    }
    if (!repairLogged && t >= 100000) {
      repairLogged = true;
      Log("[campaign] repair pass done: checks=%d repairs=%d mapInjects=%d "
          "grants=%d tag=%s",
          checks, repairs, injects, grantsSet, tagDone ? "yes" : "no");
    }
    Sleep(50);
  }
  return 0;
}

} // namespace

// ---- entry point
// -------------------------------------------------------------------------------

void CampaignInstall() {
  if (!OfflineCapReady("offline.campaign")) {
    Log("[!] campaign: offline.campaign isn't ready (see the [core] lines); "
        "5.0.205 campaign hooks skipped");
    return;
  }
  if (g_arena)
    return;
  if (!g_text.base) {
    Log("[!] campaign: .text not resolved; skipped");
    return;
  }
  // Diagnostic bisect switches (environment): off = nothing installed, early =
  // early hooks only.
  char modeBuf[16] = "";
  const DWORD modeLen =
      GetEnvironmentVariableA("SC_OFFLINE_CAMPAIGN", modeBuf, sizeof(modeBuf));
  const bool modeOff = modeLen > 0 && strcmp(modeBuf, "off") == 0;
  const bool modeEarly = modeLen > 0 && strcmp(modeBuf, "early") == 0;
  if (modeOff) {
    Log("[i] campaign: SC_OFFLINE_CAMPAIGN=off; nothing installed");
    return;
  }
  uint8_t *arena = sco::hook::AllocateNear(g_text.base, kArenaBytes);
  if (!arena) {
    Log("[!] campaign: no executable memory within +-2 GiB of .text; skipped");
    return;
  }
  memset(arena, 0, kArenaBytes);
  g_arena = arena;
  g_startTick = GetTickCount64();
  g_handleMapGlobal =
      RowAt("campaign.handle_map_global", 0xA564F10, "handle_map_global");
  g_grantGlobal = RowAt("campaign.grant_global", 0xA75C6C8, "grant_global");
  g_gameRulesGlobal =
      RowAt("campaign.gamerules_global", 0xA8978C0, "gamerules_global");
  SetupFakeObject();

  int early = 0;
  early += InstallKeyLookup(0) ? 1 : 0;
  early += InstallTypeCheck(1) ? 1 : 0;
  early += InstallB16ff0Guard(2) ? 1 : 0;
  early += InstallMapAt(3) ? 1 : 0;
  early += InstallMapAt2(4) ? 1 : 0;
  early += InstallPredicateGuard(5) ? 1 : 0;
  early += InstallP1Guard(6) ? 1 : 0;
  early += InstallP2Guard(7) ? 1 : 0;
  early += InstallQ1Guard(8) ? 1 : 0;
  early += InstallQ2Guard(9) ? 1 : 0;
  early +=
      InstallCallGuard("r1_guard", "campaign.r1_guard", 0xBB6088, 10) ? 1 : 0;
  early +=
      InstallCallGuard("r2_guard", "campaign.r2_guard", 0xBB6098, 11) ? 1 : 0;
  early += InstallU1Guard(12) ? 1 : 0;
  early += InstallStoreHook(13) ? 1 : 0;
  early += InstallFallbackBypass(14) ? 1 : 0;
  early += InstallHook5(15) ? 1 : 0;
  early += InstallSkipAiPriority() ? 1 : 0;
  early += InstallPriorityStub() ? 1 : 0;

  const bool anchorsOk =
      g_handleMapGlobal && g_grantGlobal && g_gameRulesGlobal;
  if (modeEarly) {
    Log("[+] campaign: early hooks %d/18, anchors %s "
        "(SC_OFFLINE_CAMPAIGN=early: runtime rows and worker skipped)",
        early, anchorsOk ? "ok" : "FAILED");
    return;
  }
  Log("[+] campaign: early hooks %d/18, anchors %s; runtime rows deferred to "
      "worker (t+35 s)",
      early, anchorsOk ? "ok" : "FAILED");
  if (early != 18 || !anchorsOk) {
    Log("[!] campaign: incomplete (see above); worker not started");
    return;
  }
  HANDLE th = CreateThread(nullptr, 0, CampaignWorker, nullptr, 0, nullptr);
  if (th)
    CloseHandle(th);
  else
    Log("[!] campaign: worker thread failed to start (os %lu)", GetLastError());
}
