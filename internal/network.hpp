// internal/network.hpp
// Linux TAP interface, iptables Zero-Trust firewall, NAT, and inter-VM L3 peering helpers.
// Used by orchestrator.hpp when creating/destroying VMs, linking projects, and reconciling state.
#pragma once
#include <string>
#include <iostream>
#include <cstdlib>
#include <array>
#include <vector>
#include <unordered_set>
#include <unistd.h>
#include <sys/wait.h>
#include <fcntl.h>

// Returns true when the daemon is running as root (UID 0), required for TAPs and iptables.
inline bool is_running_as_root() {
    return (geteuid() == 0);
}

// Forks and runs a networking CLI command (`ip`, `iptables`, `sysctl`) with stdout/stderr silenced.
// Returns the child exit code, or -1 on fork/wait failure.
inline int run_net_exec(const std::vector<std::string>& args) {
    if (args.empty()) return -1;
    pid_t pid = fork();
    if (pid < 0) return -1;
    if (pid == 0) {
        int dev_null = open("/dev/null", O_RDWR);
        if (dev_null >= 0) {
            dup2(dev_null, STDOUT_FILENO);
            dup2(dev_null, STDERR_FILENO);
            close(dev_null);
        }
        std::vector<char*> argv;
        argv.reserve(args.size() + 1);
        for (const auto& a : args) argv.push_back(const_cast<char*>(a.c_str()));
        argv.push_back(nullptr);
        execvp(argv[0], argv.data());
        _exit(127);
    }
    int status = 0;
    if (waitpid(pid, &status, 0) < 0) return -1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

// Checks an iptables rule with `-C` and appends it with `-A` only if missing.
inline void run_idempotent_rule(const std::vector<std::string>& rule_args) {
    if (!is_running_as_root()) return;
    std::vector<std::string> check_cmd = {"iptables", "-C"};
    check_cmd.insert(check_cmd.end(), rule_args.begin(), rule_args.end());
    if (run_net_exec(check_cmd) != 0) {
        std::vector<std::string> add_cmd = {"iptables", "-A"};
        add_cmd.insert(add_cmd.end(), rule_args.begin(), rule_args.end());
        run_net_exec(add_cmd);
    }
}

// Installs global IPv4 forwarding, internet NAT, and Zero-Trust isolation rules for `cryo+` TAPs.
// Blocks VMs from reaching the host's private LAN or each other unless explicitly linked.
inline void init_cryo_firewall_baseline(const std::string& out_iface) {
    if (!is_running_as_root()) {
        std::cout << "[!] CryoSpawn is running without root privileges (UID " << geteuid() 
                  << "). TAP device creation and iptables firewall rules require root.\n";
        return;
    }

    std::cout << "[*] Initializing Zero-Trust firewall baseline...\n";

    // Enable IP forwarding globally
    run_net_exec({"sysctl", "-w", "net.ipv4.ip_forward=1"});

    // 1. NAT Masquerade out to the internet
    if (!out_iface.empty()) {
        run_idempotent_rule({"POSTROUTING", "-t", "nat", "-o", out_iface, "-j", "MASQUERADE"});
    }

    // 2. Allow established and related traffic
    run_idempotent_rule({"FORWARD", "-m", "conntrack", "--ctstate", "RELATED,ESTABLISHED", "-j", "ACCEPT"});

    // 3. Allow DNAT / hairpin traffic between cryo interfaces
    run_idempotent_rule({"FORWARD", "-i", "cryo+", "-o", "cryo+", "-m", "conntrack", "--ctstate", "DNAT", "-j", "ACCEPT"});

    // 4. Drop un-NATed internal cross-talk between isolated subnets
    run_idempotent_rule({"FORWARD", "-i", "cryo+", "-o", "cryo+", "-d", "172.16.0.0/16", "-j", "DROP"});

    // 5. Drop outbound access to physical host's private LAN (fail fast with REJECT)
    run_idempotent_rule({"FORWARD", "-i", "cryo+", "-d", "192.168.0.0/16", "-j", "REJECT", "--reject-with", "icmp-port-unreachable"});
    run_idempotent_rule({"FORWARD", "-i", "cryo+", "-d", "10.0.0.0/8", "-j", "REJECT", "--reject-with", "icmp-port-unreachable"});

    // 6. Seal off the hypervisor host from the VMs
    run_idempotent_rule({"INPUT", "-i", "cryo+", "-m", "conntrack", "--ctstate", "RELATED,ESTABLISHED", "-j", "ACCEPT"});
    run_idempotent_rule({"INPUT", "-i", "cryo+", "-j", "REJECT", "--reject-with", "icmp-port-unreachable"});
}

// Detects the host's default outbound network interface (e.g., eth0, wlan0) for NAT masquerading.
inline std::string get_default_interface() {
    std::array<char, 128> buffer; std::string result;
    FILE* pipe = popen("ip route show default 2>/dev/null | awk '{print $5}'", "r");
    if (pipe) {
        while (fgets(buffer.data(), buffer.size(), pipe) != nullptr) result += buffer.data();
        pclose(pipe);
    }
    if (!result.empty() && result.back() == '\n') result.pop_back();

    // Fallback: check first active non-loopback interface
    if (result.empty()) {
        FILE* p2 = popen("ip -o link show up 2>/dev/null | awk -F': ' '{print $2}' | grep -v '^lo$' | head -n1", "r");
        if (p2) {
            while (fgets(buffer.data(), buffer.size(), p2) != nullptr) result += buffer.data();
            pclose(p2);
            if (!result.empty() && result.back() == '\n') result.pop_back();
        }
    }
    return result;
}

// Creates and brings up a /30 TAP interface (`tap_name`) with `host_ip` and allows outbound NAT via `out_iface`.
inline bool setup_cryo_network(const std::string& tap_name, const std::string& host_ip, const std::string& out_iface) {
    if (!is_running_as_root()) return false;
    std::cout << "[*] Configuring network on " << tap_name << (out_iface.empty() ? "" : (" (NAT out via " + out_iface + ")")) << "...\n";
    run_net_exec({"ip", "tuntap", "add", tap_name, "mode", "tap"});
    run_net_exec({"ip", "addr", "add", host_ip + "/30", "dev", tap_name});
    run_net_exec({"ip", "link", "set", tap_name, "up"});
    run_net_exec({"sysctl", "-w", "net.ipv4.ip_forward=1"});
    if (!out_iface.empty()) {
        run_net_exec({"iptables", "-A", "FORWARD", "-i", tap_name, "-o", out_iface, "-j", "ACCEPT"});
    }
    return true;
}

// Removes iptables forwarding rules for `tap_name` and deletes the TAP interface.
inline void teardown_cryo_network(const std::string& tap_name, const std::string& out_iface = "") {
    if (!is_running_as_root()) return;
    std::cout << "[*] Tearing down network " << tap_name << "...\n";
    if (!out_iface.empty()) {
        run_net_exec({"iptables", "-D", "FORWARD", "-i", tap_name, "-o", out_iface, "-j", "ACCEPT"});
    }
    run_net_exec({"iptables", "-D", "FORWARD", "-i", tap_name, "-j", "ACCEPT"});
    run_net_exec({"iptables", "-D", "FORWARD", "-o", tap_name, "-j", "ACCEPT"});
    run_net_exec({"ip", "link", "set", tap_name, "down"});
    run_net_exec({"ip", "tuntap", "del", tap_name, "mode", "tap"});
}

// Tears down any `cryo-*` TAP devices on the host that are no longer in `active_tap_names`.
// Used at startup in orchestrator.hpp and via `/api/cleanup` in server.hpp.
inline void cleanup_orphaned_taps(const std::unordered_set<std::string>& active_tap_names) {
    if (!is_running_as_root()) return;
    FILE* pipe = popen("ip -o link show 2>/dev/null | awk -F': ' '{print $2}' | grep '^cryo-'", "r");
    if (!pipe) return;
    std::array<char, 128> buffer;
    std::vector<std::string> existing_taps;
    while (fgets(buffer.data(), buffer.size(), pipe) != nullptr) {
        std::string tap = buffer.data();
        while (!tap.empty() && (tap.back() == '\n' || tap.back() == '\r' || tap.back() == ' ')) tap.pop_back();
        if (!tap.empty()) existing_taps.push_back(tap);
    }
    pclose(pipe);

    for (const auto& tap : existing_taps) {
        if (active_tap_names.find(tap) == active_tap_names.end()) {
            std::cout << "[*] Cleaning up orphaned TAP interface: " << tap << "\n";
            teardown_cryo_network(tap);
        }
    }
}

// Returns the host's primary IPv4 address on `iface`, or 127.0.0.1 as fallback.
inline std::string get_lan_ip(const std::string& iface) {
    if (iface.empty()) return "127.0.0.1";
    std::array<char, 128> buffer; std::string result;
    std::string cmd = "ip -4 addr show " + iface + " 2>/dev/null | awk '/inet / {print $2}' | cut -d/ -f1";
    FILE* pipe = popen(cmd.c_str(), "r");
    if (!pipe) return "127.0.0.1";
    while (fgets(buffer.data(), buffer.size(), pipe) != nullptr) result += buffer.data();
    pclose(pipe);
    if (!result.empty() && result.back() == '\n') result.pop_back();
    return result.empty() ? "127.0.0.1" : result;
}

// Adds an iptables DNAT rule forwarding `host_port` on `out_iface` to `vm_ip:vm_port`.
inline void expose_vm_port(const std::string& out_iface, int host_port, const std::string& vm_ip, int vm_port) {
    if (!is_running_as_root() || out_iface.empty() || host_port <= 0 || host_port > 65535 || vm_port <= 0 || vm_port > 65535) return;
    run_net_exec({"iptables", "-t", "nat", "-A", "PREROUTING", "-i", out_iface, "-p", "tcp", "--dport", std::to_string(host_port), "-j", "DNAT", "--to-destination", vm_ip + ":" + std::to_string(vm_port)});
}

// Removes the iptables DNAT rule for `host_port` -> `vm_ip:vm_port`.
inline void unexpose_vm_port(const std::string& out_iface, int host_port, const std::string& vm_ip, int vm_port) {
    if (!is_running_as_root() || out_iface.empty() || host_port <= 0 || host_port > 65535 || vm_port <= 0 || vm_port > 65535) return;
    run_net_exec({"iptables", "-t", "nat", "-D", "PREROUTING", "-i", out_iface, "-p", "tcp", "--dport", std::to_string(host_port), "-j", "DNAT", "--to-destination", vm_ip + ":" + std::to_string(vm_port)});
}

// Enables bidirectional L3 routing and SNAT masquerading between two VM TAP interfaces (`tap1`, `tap2`).
inline void link_taps(const std::string& tap1, const std::string& tap2) {
    if (!is_running_as_root()) return;
    std::cout << "[*] Bridging network: " << tap1 << " <---> " << tap2 << "\n";
    
    // 1. Allow bidirectional routing at the very top of the firewall (idempotent)
    if (run_net_exec({"iptables", "-C", "FORWARD", "-i", tap1, "-o", tap2, "-j", "ACCEPT"}) != 0)
        run_net_exec({"iptables", "-I", "FORWARD", "1", "-i", tap1, "-o", tap2, "-j", "ACCEPT"});
    if (run_net_exec({"iptables", "-C", "FORWARD", "-i", tap2, "-o", tap1, "-j", "ACCEPT"}) != 0)
        run_net_exec({"iptables", "-I", "FORWARD", "1", "-i", tap2, "-o", tap1, "-j", "ACCEPT"});
    
    // 2. Add Source NAT (Masquerade) to bypass guest OS strict subnet drops (idempotent)
    if (run_net_exec({"iptables", "-C", "POSTROUTING", "-t", "nat", "-s", "172.16.0.0/16", "-o", tap2, "-j", "MASQUERADE"}) != 0)
        run_net_exec({"iptables", "-t", "nat", "-I", "POSTROUTING", "1", "-s", "172.16.0.0/16", "-o", tap2, "-j", "MASQUERADE"});
    if (run_net_exec({"iptables", "-C", "POSTROUTING", "-t", "nat", "-s", "172.16.0.0/16", "-o", tap1, "-j", "MASQUERADE"}) != 0)
        run_net_exec({"iptables", "-t", "nat", "-I", "POSTROUTING", "1", "-s", "172.16.0.0/16", "-o", tap1, "-j", "MASQUERADE"});
}

// Removes the bidirectional FORWARD and MASQUERADE rules linking `tap1` and `tap2`.
inline void unlink_taps(const std::string& tap1, const std::string& tap2) {
    if (!is_running_as_root()) return;
    std::cout << "[*] Severing network: " << tap1 << " -X- " << tap2 << "\n";
    
    run_net_exec({"iptables", "-D", "FORWARD", "-i", tap1, "-o", tap2, "-j", "ACCEPT"});
    run_net_exec({"iptables", "-D", "FORWARD", "-i", tap2, "-o", tap1, "-j", "ACCEPT"});
    
    run_net_exec({"iptables", "-t", "nat", "-D", "POSTROUTING", "-s", "172.16.0.0/16", "-o", tap2, "-j", "MASQUERADE"});
    run_net_exec({"iptables", "-t", "nat", "-D", "POSTROUTING", "-s", "172.16.0.0/16", "-o", tap1, "-j", "MASQUERADE"});
}
