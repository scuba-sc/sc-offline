// SPDX-License-Identifier: GPL-3.0-only
#ifdef BUILD_WITNESS_MODULE
#include <windows.h>
#include <cstddef>

namespace {
bool started = false, running = false;

// This is an inert test DLL. DllMain uses only Kernel32 file operations on
// the precreated receipt in its private child working directory.
template <std::size_t Size>
bool Record(const char (&event)[Size]) {
    const HANDLE receipt = CreateFileW(L"dll-events.txt", FILE_APPEND_DATA, FILE_SHARE_READ,
                                       nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (receipt == INVALID_HANDLE_VALUE) return false;
    constexpr auto length = static_cast<DWORD>(Size - 1);
    DWORD written = 0;
    const bool ok = WriteFile(receipt, event, length, &written, nullptr) && written == length;
    CloseHandle(receipt);
    return ok;
}
}

BOOL WINAPI DllMain(HINSTANCE, DWORD reason, LPVOID) {
    return reason != DLL_PROCESS_ATTACH || Record("attach\n");
}

extern "C" __declspec(dllexport) int fixture_start() {
    if (started || !Record("start\n")) return 0;
    started = running = true;
    return 1;
}
extern "C" __declspec(dllexport) int fixture_tick() {
    return running && Record("turn\n");
}
extern "C" __declspec(dllexport) int fixture_stop() {
    if (!running || !Record("stop\n")) return 0;
    running = false;
    return 1;
}
#else
#include "admission_evidence.h"
#include "incumbent_policy.h" // extracted unchanged from the named Git object by the test

#include <iostream>
#include <string_view>

int main(int argc, char** argv) {
    if (argc != 2) return 64;
    const std::string_view scenario = argv[1];
    if (scenario == "incumbent") {
        // Only call the actual old predicate. Do not link DllMain, product installs,
        // a Core runtime or any engine-side code into this executable.
        if (offline_host::NativeActivationAvailable()) return 65;
        std::cout << "native-unsupported\n";
        return 23;
    }
    using namespace admission;
    Tri target = Tri::Clear;
    Tri ac = Tri::Clear;
    constexpr auto exe = L"FictionalInstall\\InertHost.exe";
    constexpr uint32_t pid = 17;
    FwRuleView rule;
    rule.propsOk = rule.enabled = rule.block = rule.interfacesEmpty = true;
    rule.profiles = kProfilePrivate;
    rule.protocol = kProtocolAny;
    rule.appName = exe;
    rule.remoteAddrs = rule.localAddrs = rule.localPorts = rule.remotePorts = L"*";
    rule.interfaceTypes = L"All";
    rule.direction = kDirIn;
    FwSnapshot firewall;
    firewall.activeProfiles = firewall.enabledProfiles = kProfilePrivate;
    firewall.profilesOk = firewall.rulesOk = true;
    firewall.rules.push_back(rule);
    rule.direction = kDirOut;
    firewall.rules.push_back(rule);
    TcpSnapshot tcp;
    tcp.ok = true;
    if (scenario == "target-substituted") target = Tri::Present;
    else if (scenario == "target-unreadable") target = Tri::Unknown;
    else if (scenario == "anti-cheat-present") ac = Tri::Present;
    else if (scenario == "anti-cheat-unreadable") ac = Tri::Unknown;
    else if (scenario == "isolation-unproven") firewall.rules.pop_back();
    else if (scenario == "session-unreadable") tcp.ok = false;
    else if (scenario == "session-online") {
        // Documentation-only address in memory. No connection is opened.
        TcpRow peer{};
        peer.pid = pid;
        peer.state = 5;
        peer.remote[0] = 192;
        peer.remote[1] = 0;
        peer.remote[2] = 2;
        peer.remote[3] = 17;
        tcp.rows.push_back(peer);
    } else if (scenario != "clear") return 64;
    const Evidence ev = Decide(ac, target, firewall, exe, tcp, pid);
    const auto verdict = [](Tri t) {
        switch (t) {
        case Tri::Clear: return "clear";
        case Tri::Present: return "present";
        default: return "unknown";
        }
    };
    std::cout << verdict(ev.targetProcess) << ' ' << verdict(ev.antiCheat) << ' '
              << verdict(ev.officialNetwork) << ' ' << verdict(ev.session) << '\n';
    return ev.admitted() ? 0 : 24;
}
#endif
