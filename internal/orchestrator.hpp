// internal/orchestrator.hpp
// Core Firecracker MicroVM orchestrator (`VMManager`): handles VM provisioning, cold boot,
// snapshot hibernation, sub-10ms warm resume, TAP networking, volumes, peering, and cron/idle scheduling.
// Used by main.cpp and server.hpp.
#pragma once
#include <iostream>
#include <string>
#include <vector>
#include <unordered_map>
#include <mutex>
#include <thread>
#include <filesystem>
#include <unistd.h>
#include <sys/wait.h>
#include <fcntl.h>
#include <iomanip>
#include <sstream>
#include <random>
#include <unordered_set>
#include <chrono>
#include <atomic>
#include <condition_variable>
#include <fstream>
#include <ctime>

#include "api.hpp"
#include "network.hpp"
#include "config.hpp"
#include "database.hpp" 
#include "proxy.hpp" 
#include "wake_listener.hpp"

namespace fs = std::filesystem;

// In-memory representation of a CryoSpawn MicroVM and its runtime/network/schedule metadata.
struct MicroVM {
    int owner_id = 1;
    std::string uuid;
    std::string name;
    int id = 0;
    pid_t pid = 0;
    std::string ip = ""; 
    std::string host_ip = ""; 
    std::string mac = "";
    std::string tap_name = ""; 
    std::string socket_path = ""; 
    std::string status = "stopped";
    int vcpus = 1; 
    int mem_mib = 512; 
    int rootfs_gb = 3;
    bool ssh_exposed = false; 
    bool http_exposed = false;
    bool https_exposed = false;
    int host_port = 0;
    std::string project_name = "default";
    bool allow_interproject_routing = false;
    int idle_timeout_mins = 0;
    int64_t next_wake_epoch = 0;
    int64_t next_sleep_epoch = 0;
    std::string wake_cron = "";
    std::string sleep_cron = "";
    bool prevent_hibernation = false;
};

class VMManager {
private:
    std::unordered_map<int, MicroVM> vms;
    std::unordered_map<pid_t, int> pid_to_slot;
    std::mutex mtx;
    std::atomic<bool> stop_reaper_{false};
    std::condition_variable reaper_cv_;
    std::mutex reaper_cv_mtx_;
    std::thread reaper_thread_;

    struct VMTelemetry {
        uint64_t tap_bytes = 0;
        uint64_t cpu_ticks = 0;
        int64_t idle_since = 0;
    };
    std::unordered_map<int, VMTelemetry> telemetry_;
    std::atomic<int> global_idle_timeout_mins_{0};
    std::atomic<bool> stop_scheduler_{false};
    std::condition_variable scheduler_cv_;
    std::mutex scheduler_cv_mtx_;
    std::thread scheduler_thread_;
    WakeOnPacketListener wake_listener_;

    std::string generate_vol_id() {
        std::random_device rd;
        std::mt19937 gen(rd()); 
        std::uniform_int_distribution<> dis(0, 15);
        const char* hex_chars = "0123456789abcdef";
        std::string id = "vol-";
        for (int i = 0; i < 8; ++i) id += hex_chars[dis(gen)];
        return id;
    }

    // Forks and executes an external binary (e.g., mkfs.ext4, truncate, resize2fs) and returns its exit code.
    static int run_exec(const std::vector<std::string>& args, bool silence_output = false) {
        if (args.empty()) return -1;
        pid_t pid = fork();
        if (pid < 0) return -1;
        if (pid == 0) {
            if (silence_output) {
                int dev_null = open("/dev/null", O_RDWR);
                if (dev_null >= 0) {
                    dup2(dev_null, STDOUT_FILENO);
                    dup2(dev_null, STDERR_FILENO);
                    close(dev_null);
                }
            }
            std::vector<char*> argv;
            argv.reserve(args.size() + 1);
            for (const auto& a : args) {
                argv.push_back(const_cast<char*>(a.c_str()));
            }
            argv.push_back(nullptr);
            execvp(argv[0], argv.data());
            _exit(127);
        }
        int status = 0;
        if (waitpid(pid, &status, 0) < 0) return -1;
        return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
    }

    // Polls for Firecracker's API socket up to 1.5s, exiting early if the child process dies.
    // Polls up to 1.5s for a Firecracker API Unix socket to appear, failing fast if `pid` exits.
    static bool wait_for_socket(const std::string& socket_path, pid_t pid) {
        for (int i = 0; i < 750; ++i) {
            if (access(socket_path.c_str(), F_OK) == 0) return true;
            if (pid > 0) {
                int status = 0;
                if (waitpid(pid, &status, WNOHANG) > 0 || kill(pid, 0) != 0) return false;
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
        return false;
    }

    static uint64_t read_sysfs_u64(const std::string& path) {
        std::ifstream f(path);
        uint64_t val = 0;
        if (f >> val) return val;
        return 0;
    }

    static uint64_t read_tap_bytes(const std::string& tap_name) {
        if (tap_name.empty()) return 0;
        std::string base = "/sys/class/net/" + tap_name + "/statistics/";
        return read_sysfs_u64(base + "rx_bytes") + read_sysfs_u64(base + "tx_bytes");
    }

    static uint64_t read_proc_cpu_ticks(pid_t pid) {
        if (pid <= 0) return 0;
        std::ifstream f("/proc/" + std::to_string(pid) + "/stat");
        std::string line;
        if (!std::getline(f, line)) return 0;
        size_t rparen = line.rfind(')');
        if (rparen == std::string::npos || rparen + 2 >= line.size()) return 0;
        std::istringstream iss(line.substr(rparen + 2));
        std::string tok;
        uint64_t utime = 0, stime = 0;
        // After ')': field 3 is state (idx 0); utime is field 14 (idx 11), stime is field 15 (idx 12).
        for (int idx = 0; idx <= 12 && (iss >> tok); ++idx) {
            if (idx == 11) { try { utime = std::stoull(tok); } catch (...) {} }
            if (idx == 12) { try { stime = std::stoull(tok); } catch (...) {} }
        }
        return utime + stime;
    }

    static bool parse_cron_field(const std::string& field, int min_v, int max_v, std::vector<bool>& allowed, bool wrap_sunday = false) {
        allowed.assign(max_v + 1, false);
        if (field.empty()) return false;
        std::stringstream ss(field);
        std::string part;
        while (std::getline(ss, part, ',')) {
            if (part.empty()) return false;
            int step = 1;
            size_t slash = part.find('/');
            std::string range = (slash == std::string::npos) ? part : part.substr(0, slash);
            if (slash != std::string::npos) {
                try { step = std::stoi(part.substr(slash + 1)); } catch (...) { return false; }
                if (step <= 0) return false;
            }
            int lo = min_v, hi = max_v;
            if (range == "*") {
                // full range
            } else {
                size_t dash = range.find('-');
                if (dash == std::string::npos) {
                    try { lo = hi = std::stoi(range); } catch (...) { return false; }
                } else {
                    try {
                        lo = std::stoi(range.substr(0, dash));
                        hi = std::stoi(range.substr(dash + 1));
                    } catch (...) { return false; }
                }
            }
            if (lo < min_v || hi > (wrap_sunday ? 7 : max_v) || lo > hi) return false;
            for (int v = lo; v <= hi; v += step) {
                int idx = (wrap_sunday && v == 7) ? 0 : v;
                if (idx >= min_v && idx <= max_v) allowed[idx] = true;
            }
        }
        return true;
    }

    // Evaluates a standard 5-field cron ("min hour dom mon dow") and returns the next matching local epoch > after_epoch, or 0 if invalid.
    static int64_t next_cron_epoch(const std::string& expr, int64_t after_epoch) {
        std::istringstream iss(expr);
        std::vector<std::string> f(5);
        for (int i = 0; i < 5; ++i) {
            if (!(iss >> f[i])) return 0;
        }
        std::string extra;
        if (iss >> extra) return 0;

        std::vector<bool> mins, hours, doms, mons, dows;
        if (!parse_cron_field(f[0], 0, 59, mins) ||
            !parse_cron_field(f[1], 0, 23, hours) ||
            !parse_cron_field(f[2], 1, 31, doms) ||
            !parse_cron_field(f[3], 1, 12, mons) ||
            !parse_cron_field(f[4], 0, 6, dows, true)) {
            return 0;
        }
        bool dom_wild = (f[2] == "*");
        bool dow_wild = (f[4] == "*");

        std::time_t start_t = static_cast<std::time_t>(((after_epoch / 60) + 1) * 60);
        std::tm cur{};
        localtime_r(&start_t, &cur);
        cur.tm_sec = 0;

        for (int day = 0; day < 366; ++day) {
            std::tm day_tm = cur;
            day_tm.tm_mday += day;
            if (day > 0) { day_tm.tm_hour = 0; day_tm.tm_min = 0; }
            day_tm.tm_isdst = -1;
            std::time_t day_t = std::mktime(&day_tm);
            if (day_t < 0) continue;
            localtime_r(&day_t, &day_tm);

            int mon = day_tm.tm_mon + 1;
            int dom = day_tm.tm_mday;
            int dow = day_tm.tm_wday;
            if (!mons[mon]) continue;
            bool day_ok = (!dom_wild && !dow_wild) ? (doms[dom] || dows[dow]) : (doms[dom] && dows[dow]);
            if (!day_ok) continue;

            int h_start = (day == 0) ? cur.tm_hour : 0;
            for (int h = h_start; h < 24; ++h) {
                if (!hours[h]) continue;
                int m_start = (day == 0 && h == cur.tm_hour) ? cur.tm_min : 0;
                for (int m = m_start; m < 60; ++m) {
                    if (!mins[m]) continue;
                    std::tm match_tm = day_tm;
                    match_tm.tm_hour = h;
                    match_tm.tm_min = m;
                    match_tm.tm_sec = 0;
                    match_tm.tm_isdst = -1;
                    int64_t cand = static_cast<int64_t>(std::mktime(&match_tm));
                    if (cand > after_epoch) return cand;
                }
            }
        }
        return 0;
    }

    std::vector<std::string> collect_peer_taps_locked(int vm_id) {
        std::vector<std::string> peer_taps;
        auto links = db.get_all_links();
        for (const auto& link : links) {
            if (link.vm1_id == vm_id && vms.count(link.vm2_id)) {
                peer_taps.push_back(vms[link.vm2_id].tap_name);
            } else if (link.vm2_id == vm_id && vms.count(link.vm1_id)) {
                peer_taps.push_back(vms[link.vm1_id].tap_name);
            }
        }
        return peer_taps;
    }

public:
    static std::string generate_mac(int slot) {
        int base = slot * 4;
        int octet3 = (base / 256) & 0xFF;
        int octet4 = ((base % 256) + 2) & 0xFF;
        char buf[32];
        std::snprintf(buf, sizeof(buf), "06:00:AC:10:%02X:%02X", octet3, octet4);
        return std::string(buf);
    }

    Database db;
    std::unordered_set<std::string> active_uuids;
    std::string active_iface;

    std::string get_hex(const std::string& id) {
        if (id.length() > 3 && id.substr(0, 3) == "vm-") return id.substr(3);
        if (id.length() > 4 && id.substr(0, 4) == "vol-") return id.substr(4);
        return id;
    }

    std::string generate_vm_id() {
        std::random_device rd;
        std::mt19937 gen(rd()); 
        std::uniform_int_distribution<> dis(0, 15);
        const char* hex_chars = "0123456789abcdef";
        std::string id = "vm-";
        for (int i = 0; i < 8; ++i) id += hex_chars[dis(gen)];
        return id;
    }

    int get_slot_by_uuid(const std::string& uuid) {
        std::lock_guard<std::mutex> lock(mtx);
        for (const auto& [slot, vm] : vms) {
            if (vm.uuid == uuid) return slot;
        }
        return -1;
    }

    void set_vm_status(int id, const std::string& status) {
        std::lock_guard<std::mutex> lock(mtx);
        if (vms.find(id) != vms.end()) {
            vms[id].status = status;
            if (status == "stopped" || status == "hibernated") {
                vms[id].pid = 0;
                db.update_pid(id, 0);
            }
        }
        db.update_status(id, status);
    }

    // Sweeps up network taps, sockets, disk images, snapshots, and ghost proxies
    void cleanup_vm_resources(const MicroVM& vm, const std::vector<std::string>& peer_taps = {}) {
        std::cout << "[*] Cleaning up resources for VM " << vm.id << " (" << vm.uuid << ")...\n";
        for (const auto& peer_tap : peer_taps) {
            unlink_taps(vm.tap_name, peer_tap);
        }
        teardown_cryo_network(vm.tap_name, active_iface);
        wake_listener_.remove_hibernated_ip(vm.ip);
        if (vm.ssh_exposed && vm.host_port > 0) {
            unexpose_vm_port(active_iface, vm.host_port, vm.ip, 22);
        }
        unlink(vm.socket_path.c_str());

        // Detach any attached volumes so they are not orphaned
        db.detach_all_volumes_from_vm(vm.id);

        // Delete unique rootfs disk and snapshots
        std::string base_dir = config::BASE_PATH + "/instances";
        std::string vm_rootfs = base_dir + "/cryo-" + get_hex(vm.uuid) + "_rootfs.ext4";
        std::string vm_snap = base_dir + "/cryo-" + get_hex(vm.uuid) + "_state.snap";
        std::string vm_mem = base_dir + "/cryo-" + get_hex(vm.uuid) + "_mem.ram";

        std::error_code ec;
        if (std::filesystem::exists(vm_rootfs, ec)) {
            std::filesystem::remove(vm_rootfs, ec);
            std::cout << "[+] Deleted VM disk: " << vm_rootfs << "\n";
        }
        if (std::filesystem::exists(vm_snap, ec)) {
            std::filesystem::remove(vm_snap, ec);
            std::cout << "[+] Deleted VM state snapshot: " << vm_snap << "\n";
        }
        if (std::filesystem::exists(vm_mem, ec)) {
            std::filesystem::remove(vm_mem, ec);
            std::cout << "[+] Deleted VM RAM snapshot: " << vm_mem << "\n";
        }

        // Clean up Ghost Proxy UDS sockets and TCP listeners
        stop_all_ghost_proxies_for_vm(get_hex(vm.uuid), vm.id, vm.host_port);

        db.remove_vm(vm.id);
        db.cleanup_orphaned_links();
    }

    // Reloads VMs, TAPs, volumes, and links from SQLite at daemon startup; adopts live PIDs and preserves hibernated VMs.
    void reconcile_state() {
        std::cout << "[*] Reconciling state from database...\n";
        std::unordered_set<std::string> active_taps;
        auto records = db.get_all_vms();
        for (const auto& r : records) {
            MicroVM vm;
            vm.id = r.slot; 
            vm.pid = r.pid; 
            vm.status = r.status;
            vm.vcpus = r.vcpus; 
            vm.mem_mib = r.mem_mib; 
            vm.ip = r.guest_ip; 
            vm.host_ip = r.host_ip;
            vm.tap_name = r.tap_name; 
            vm.ssh_exposed = r.ssh_exposed;
            vm.http_exposed = r.http_exposed;
            vm.https_exposed = r.https_exposed;
            vm.rootfs_gb = r.rootfs_gb;
            vm.host_port = r.host_port;
            vm.project_name = r.project_name; 
            vm.socket_path = r.socket_path;
            vm.uuid = r.uuid;
            vm.name = r.name;
            vm.owner_id = r.owner_id;
            vm.allow_interproject_routing = r.allow_interproject_routing;
            vm.idle_timeout_mins = r.idle_timeout_mins;
            vm.next_wake_epoch = r.next_wake_epoch;
            vm.next_sleep_epoch = r.next_sleep_epoch;
            vm.wake_cron = r.wake_cron;
            vm.sleep_cron = r.sleep_cron;
            vm.prevent_hibernation = r.prevent_hibernation;
            vm.mac = r.mac.empty() ? generate_mac(r.slot) : r.mac;
            if (r.mac.empty()) {
                db.update_mac(vm.id, vm.mac);
            }

            if (vm.uuid.empty()) {
                vm.uuid = generate_vm_id();
                if (vm.name.empty()) vm.name = "vm-" + std::to_string(r.slot);
                db.update_uuid_and_name(vm.id, vm.uuid, vm.name);
            }

            // Hibernated or stopped VMs are preserved intact on disk if their rootfs still exists
            if (r.status == "hibernated" || r.status == "stopped") {
                std::error_code ec;
                std::string vm_rootfs = config::BASE_PATH + "/instances/cryo-" + get_hex(vm.uuid) + "_rootfs.ext4";
                if (!std::filesystem::exists(vm_rootfs, ec)) {
                    std::cout << "[-] RootFS missing on disk for VM " << r.slot << " (" << vm.uuid << "), cleaning stale DB entry\n";
                    cleanup_vm_resources(vm);
                    continue;
                }
                if (r.status == "hibernated") {
                    std::string vm_snap = config::BASE_PATH + "/instances/cryo-" + get_hex(vm.uuid) + "_state.snap";
                    std::string vm_mem = config::BASE_PATH + "/instances/cryo-" + get_hex(vm.uuid) + "_mem.ram";
                    if (!std::filesystem::exists(vm_snap, ec) || !std::filesystem::exists(vm_mem, ec)) {
                        vm.status = "stopped";
                        db.update_status(vm.id, "stopped");
                    } else {
                        wake_listener_.add_hibernated_ip(vm.ip);
                    }
                }
                vm.pid = 0;
                active_uuids.insert(vm.uuid);
                active_taps.insert(vm.tap_name);
                vms[r.slot] = vm;
                std::cout << "[+] Preserved " << vm.status << " VM " << r.slot << " (" << vm.uuid << ")\n";
            } else if (r.pid > 0 && kill(r.pid, 0) == 0) {
                // Running VM whose Firecracker process is genuinely active
                wake_listener_.remove_hibernated_ip(vm.ip);
                active_uuids.insert(vm.uuid);
                vms[r.slot] = vm; 
                pid_to_slot[r.pid] = r.slot;
                active_taps.insert(vm.tap_name);
                std::cout << "[+] Adopted running VM " << r.slot << " (PID " << r.pid << ")\n";
            } else {
                std::cout << "[-] Cleaning up stale DB entry for unrecoverable VM " << r.slot << "\n";
                cleanup_vm_resources(vm);
            }
        }
        db.cleanup_orphaned_volumes();
        db.cleanup_orphaned_links();
        for (const auto& link : db.get_all_links()) {
            if (vms.count(link.vm1_id) && vms.count(link.vm2_id)) {
                link_taps(vms[link.vm1_id].tap_name, vms[link.vm2_id].tap_name);
            }
        }
        reconcile_volumes();
        cleanup_orphaned_taps(active_taps);
    }

    void reconcile_volumes() {
        std::error_code ec;
        auto all_vols = db.get_volumes(1, true);
        for (const auto& vol : all_vols) {
            std::string vol_path = config::BASE_PATH + "/volumes/vol_" + std::to_string(vol.id) + ".ext4";
            if (!std::filesystem::exists(vol_path, ec)) {
                std::cout << "[-] Volume file missing on disk (" << vol_path << "), removing stale DB row #" << vol.id << "\n";
                db.remove_volume(vol.id);
            }
        }
    }

    void start_reaper() {
        stop_reaper_.store(false);
        reaper_thread_ = std::thread([this]() {
            while (!stop_reaper_.load()) {
                std::vector<std::pair<MicroVM, std::vector<std::string>>> to_cleanup;
                {
                    std::lock_guard<std::mutex> lock(mtx);
                    std::vector<pid_t> tracked_pids;
                    tracked_pids.reserve(pid_to_slot.size());
                    for (const auto& kv : pid_to_slot) {
                        tracked_pids.push_back(kv.first);
                    }

                    for (pid_t pid : tracked_pids) {
                        int status = 0;
                        if (waitpid(pid, &status, WNOHANG) > 0) {
                            auto pit = pid_to_slot.find(pid);
                            if (pit == pid_to_slot.end()) continue;
                            int slot = pit->second;
                            auto vit = vms.find(slot);
                            if (vit != vms.end()) {
                                if (vit->second.status == "hibernated" || vit->second.status == "restarting" || vit->second.status == "stopped") {
                                    vit->second.pid = 0;
                                    pid_to_slot.erase(pit);
                                } else {
                                    auto peer_taps = collect_peer_taps_locked(slot);
                                    to_cleanup.push_back({vit->second, std::move(peer_taps)});
                                    active_uuids.erase(vit->second.uuid);
                                    vms.erase(vit);
                                    pid_to_slot.erase(pit);
                                }
                            } else {
                                pid_to_slot.erase(pit);
                            }
                        }
                    }

                    // Check for adopted processes or externally killed processes that exited
                    std::vector<int> dead_slots;
                    for (const auto& pair : vms) {
                        const std::string& st = pair.second.status;
                        if (st == "hibernated" || st == "stopped" || st == "restarting" || st == "booting" || st == "waking" || st == "terminating") {
                            continue;
                        }
                        if (pair.second.pid > 0 && kill(pair.second.pid, 0) != 0) {
                            dead_slots.push_back(pair.first);
                        }
                    }
                    for (int slot : dead_slots) {
                        auto vit = vms.find(slot);
                        if (vit != vms.end()) {
                            pid_to_slot.erase(vit->second.pid);
                            auto peer_taps = collect_peer_taps_locked(slot);
                            to_cleanup.push_back({vit->second, std::move(peer_taps)});
                            active_uuids.erase(vit->second.uuid);
                            vms.erase(vit);
                        }
                    }
                }

                for (const auto& item : to_cleanup) {
                    cleanup_vm_resources(item.first, item.second);
                }

                std::unique_lock<std::mutex> cv_lock(reaper_cv_mtx_);
                reaper_cv_.wait_for(cv_lock, std::chrono::seconds(1), [this]() {
                    return stop_reaper_.load();
                });
            }
        });
    }

    void stop_reaper_worker() {
        {
            std::lock_guard<std::mutex> cv_lock(reaper_cv_mtx_);
            stop_reaper_.store(true);
        }
        reaper_cv_.notify_all();
        if (reaper_thread_.joinable()) {
            reaper_thread_.join();
        }
    }

    void start_scheduler() {
        stop_scheduler_.store(false);
        scheduler_thread_ = std::thread([this]() {
            while (!stop_scheduler_.load()) {
                {
                    std::unique_lock<std::mutex> cv_lock(scheduler_cv_mtx_);
                    scheduler_cv_.wait_for(cv_lock, std::chrono::seconds(15), [this]() {
                        return stop_scheduler_.load();
                    });
                }
                if (stop_scheduler_.load()) break;

                int64_t now = now_epoch_sec();
                std::vector<MicroVM> snapshot;
                {
                    std::lock_guard<std::mutex> lock(mtx);
                    snapshot.reserve(vms.size());
                    for (const auto& [id, vm] : vms) snapshot.push_back(vm);
                }

                for (const auto& vm : snapshot) {
                    if (stop_scheduler_.load()) break;
                    int id = vm.id;

                    if (vm.status == "hibernated") {
                        if (vm.next_wake_epoch > 0 && now >= vm.next_wake_epoch) {
                            int64_t next_wake = vm.wake_cron.empty() ? 0 : next_cron_epoch(vm.wake_cron, now);
                            int64_t next_sleep = vm.next_sleep_epoch;
                            if (next_sleep > 0 && next_sleep <= now && !vm.sleep_cron.empty()) {
                                next_sleep = next_cron_epoch(vm.sleep_cron, now);
                            }
                            {
                                std::lock_guard<std::mutex> lock(mtx);
                                auto it = vms.find(id);
                                if (it != vms.end()) {
                                    it->second.next_wake_epoch = next_wake;
                                    it->second.next_sleep_epoch = next_sleep;
                                }
                            }
                            db.update_schedule_epochs(id, next_wake, next_sleep);
                            std::cout << "[Scheduler] Cron wake for VM " << id << " (" << vm.uuid << ")\n";
                            wake_vm(id);
                        }
                        continue;
                    }

                    if (vm.status != "running") {
                        std::lock_guard<std::mutex> lock(mtx);
                        telemetry_.erase(id);
                        continue;
                    }

                    auto [active_conns, last_proxy_ts] = get_vm_proxy_activity(id);

                    // 1. Scheduled cron sleep (skipped if prevent_hibernation is enabled)
                    if (!vm.prevent_hibernation && vm.next_sleep_epoch > 0 && now >= vm.next_sleep_epoch && active_conns == 0) {
                        int64_t next_sleep = vm.sleep_cron.empty() ? 0 : next_cron_epoch(vm.sleep_cron, now);
                        int64_t next_wake = vm.next_wake_epoch;
                        if (next_wake > 0 && next_wake <= now && !vm.wake_cron.empty()) {
                            next_wake = next_cron_epoch(vm.wake_cron, now);
                        }
                        {
                            std::lock_guard<std::mutex> lock(mtx);
                            auto it = vms.find(id);
                            if (it != vms.end()) {
                                it->second.next_wake_epoch = next_wake;
                                it->second.next_sleep_epoch = next_sleep;
                            }
                            telemetry_.erase(id);
                        }
                        db.update_schedule_epochs(id, next_wake, next_sleep);
                        std::cout << "[Scheduler] Cron hibernate for VM " << id << " (" << vm.uuid << ")\n";
                        hibernate_vm(id);
                        continue;
                    }

                    // 2. Idle detection (skipped if prevent_hibernation or VM has its own cron schedule)
                    bool has_cron = !vm.wake_cron.empty() || !vm.sleep_cron.empty();
                    int effective_idle = (vm.idle_timeout_mins > 0) ? vm.idle_timeout_mins : global_idle_timeout_mins_.load();
                    if (!vm.prevent_hibernation && !has_cron && effective_idle > 0) {
                        uint64_t cur_tap = read_tap_bytes(vm.tap_name);
                        uint64_t cur_cpu = read_proc_cpu_ticks(vm.pid);
                        bool should_hibernate = false;
                        {
                            std::lock_guard<std::mutex> lock(mtx);
                            auto& t = telemetry_[id];
                            if (t.idle_since == 0) {
                                t.tap_bytes = cur_tap;
                                t.cpu_ticks = cur_cpu;
                                t.idle_since = now;
                            } else {
                                uint64_t tap_delta = (cur_tap >= t.tap_bytes) ? (cur_tap - t.tap_bytes) : 0;
                                uint64_t cpu_delta = (cur_cpu >= t.cpu_ticks) ? (cur_cpu - t.cpu_ticks) : 0;
                                t.tap_bytes = cur_tap;
                                t.cpu_ticks = cur_cpu;

                                bool proxy_busy = (active_conns > 0) || (last_proxy_ts > 0 && (now - last_proxy_ts) < 15);
                                bool net_busy = tap_delta > 2048;   // > 2 KB in 15s (filters ARP/ICMP noise)
                                bool cpu_busy = cpu_delta > 10;     // > ~100ms CPU in 15s (filters kernel idle ticks)

                                if (proxy_busy || net_busy || cpu_busy) {
                                    t.idle_since = now;
                                } else if ((now - t.idle_since) >= static_cast<int64_t>(effective_idle) * 60) {
                                    should_hibernate = true;
                                    telemetry_.erase(id);
                                }
                            }
                        }
                        if (should_hibernate) {
                            std::cout << "[Idle Detector] VM " << id << " (" << vm.uuid << ") idle for "
                                      << effective_idle << "m -> hibernating\n";
                            hibernate_vm(id);
                        }
                    }
                }
            }
        });
    }

    void stop_scheduler_worker() {
        {
            std::lock_guard<std::mutex> cv_lock(scheduler_cv_mtx_);
            stop_scheduler_.store(true);
        }
        scheduler_cv_.notify_all();
        if (scheduler_thread_.joinable()) {
            scheduler_thread_.join();
        }
    }

    VMManager(const std::string& db_path = config::get_db_path()) : db(db_path) {
        active_iface = get_default_interface();
        init_cryo_firewall_baseline(active_iface);
        std::filesystem::create_directories(config::BASE_PATH + "/instances");
        std::filesystem::create_directories(config::BASE_PATH + "/volumes");
        reconcile_state();
        try {
            global_idle_timeout_mins_.store(std::max(0, std::stoi(db.get_setting("global_idle_timeout_mins", "0"))));
        } catch (...) {
            global_idle_timeout_mins_.store(0);
        }
        start_reaper();
        start_scheduler();
        wake_listener_.start([this](const std::string& src_ip, const std::string& dst_ip) {
            handle_wake_packet(src_ip, dst_ip);
        });
    }

    ~VMManager() {
        wake_listener_.stop();
        stop_scheduler_worker();
        stop_reaper_worker();
    }

    // Provisions slot, IP, UUID, TAP, and saves metadata in SQLite
    // Allocates a free slot/IP, clones a sparse rootfs, creates its TAP device, boots Firecracker, and saves to SQLite.
    MicroVM create_vm(int vcpus, int mem_mib, bool expose_ssh, bool expose_http, bool expose_https, const std::string& project, int rootfs_gb, const std::string& name, int owner_id = 1, bool allow_interproject_routing = false) {
        std::lock_guard<std::mutex> lock(mtx);
        int slot = db.get_next_free_slot();
        int base = slot * 4;
        
        MicroVM vm;
        vm.id = slot;
        vm.name = name.empty() ? ("vm-" + std::to_string(slot)) : name;
        vm.owner_id = owner_id;
        vm.allow_interproject_routing = allow_interproject_routing;
        do {
            vm.uuid = generate_vm_id();
        } while (active_uuids.find(vm.uuid) != active_uuids.end());
        active_uuids.insert(vm.uuid);

        vm.host_ip = "172.16." + std::to_string(base / 256) + "." + std::to_string((base % 256) + 1);
        vm.ip = "172.16." + std::to_string(base / 256) + "." + std::to_string((base % 256) + 2);
        vm.mac = generate_mac(slot);
        vm.tap_name = "cryo-" + get_hex(vm.uuid);
        vm.socket_path = "/tmp/cryo-" + get_hex(vm.uuid) + ".socket";
        vm.vcpus = vcpus;
        vm.mem_mib = mem_mib;
        vm.status = "booting";
        vm.ssh_exposed = expose_ssh; 
        vm.http_exposed = expose_http;
        vm.https_exposed = expose_https;
        vm.project_name = project.empty() ? "default" : project;
        vm.rootfs_gb = (rootfs_gb < 3) ? 3 : rootfs_gb;
        if (expose_ssh) vm.host_port = 2200 + slot;

        setup_cryo_network(vm.tap_name, vm.host_ip, active_iface);

        unlink(vm.socket_path.c_str());
        pid_t pid = fork();
        if (pid == 0) {
            setsid();
            int dev_null = open("/dev/null", O_RDWR);
            dup2(dev_null, STDOUT_FILENO);
            dup2(dev_null, STDERR_FILENO);
            dup2(dev_null, STDIN_FILENO);
            close(dev_null);
            execlp("firecracker", "firecracker", "--api-sock", vm.socket_path.c_str(), (char*)NULL);
            _exit(1);
        }

        vm.pid = pid;
        vms[vm.id] = vm;
        pid_to_slot[pid] = vm.id;
        db.insert_vm(slot, pid, "booting", vcpus, mem_mib, vm.ip, vm.host_ip, vm.tap_name, expose_ssh, vm.host_port, vm.project_name, expose_http, expose_https, vm.rootfs_gb, vm.uuid, vm.name, owner_id, allow_interproject_routing, vm.mac);
        return vm;
    }

    // Configures Firecracker through API socket and boots guest Linux kernel
    bool configure_and_start(int id, const std::string& kernel, const std::string& rootfs, bool cleanup_on_fail = true) {
        auto fail_boot = [&]() {
            if (cleanup_on_fail) {
                terminate_vm(id);
            } else {
                pid_t pid = 0;
                {
                    std::lock_guard<std::mutex> lock(mtx);
                    auto it = vms.find(id);
                    if (it != vms.end()) {
                        pid = it->second.pid;
                        it->second.pid = 0;
                        it->second.status = "stopped";
                        if (pid > 0) pid_to_slot.erase(pid);
                        db.update_status(id, "stopped");
                db.update_pid(id, 0);
                    }
                }
                if (pid > 0) {
                    kill(pid, SIGKILL);
                    int status = 0;
                    for (int i = 0; i < 20; ++i) {
                        if (waitpid(pid, &status, WNOHANG) > 0 || kill(pid, 0) != 0) break;
                        std::this_thread::sleep_for(std::chrono::milliseconds(10));
                    }
                }
            }
            return false;
        };

        MicroVM vm;
        {
            std::lock_guard<std::mutex> lock(mtx);
            if (vms.find(id) == vms.end()) return false;
            if (vms[id].mac.empty()) {
                vms[id].mac = generate_mac(id);
                db.update_mac(id, vms[id].mac);
            }
            vm = vms[id];
        }

        if (!wait_for_socket(vm.socket_path, vm.pid)) return fail_boot();

        std::string boot_args = "console=ttyS0 quiet loglevel=1 random.trust_cpu=on reboot=k panic=1 pci=off root=/dev/vda rw ip=" + vm.ip + "::" + vm.host_ip + ":255.255.255.252::eth0:off";
        std::string boot_payload = "{\"kernel_image_path\": \"" + kernel + "\", \"boot_args\": \"" + boot_args + "\"}";
        if (!send_firecracker_put(vm.socket_path, "/boot-source", boot_payload)) return fail_boot();

        // 1. Create a unique rootfs copy for this VM
        std::filesystem::path base_path(rootfs);
        std::string vm_uuid = vm.uuid;
        std::filesystem::path vm_rootfs = std::filesystem::path(config::BASE_PATH + "/instances") / ("cryo-" + get_hex(vm_uuid) + "_rootfs.ext4");
        
        try {
            if (!std::filesystem::exists(vm_rootfs)) {
                std::cout << "[*] Cloning disk image for VM " << id << "...\n";
                if (run_exec({"cp", "--reflink=auto", base_path.string(), vm_rootfs.string()}) != 0) {
                    std::cerr << "[-] Failed to clone rootfs\n";
                    return fail_boot();
                }
                uintmax_t target_bytes = static_cast<uintmax_t>(vm.rootfs_gb) * 1024ULL * 1024ULL * 1024ULL;
                if (vm.rootfs_gb >= 3 && std::filesystem::file_size(vm_rootfs) < target_bytes) {
                    std::cout << "[*] Expanding rootfs to " << vm.rootfs_gb << "GB...\n";
                    run_exec({"truncate", "-s", std::to_string(vm.rootfs_gb) + "G", vm_rootfs.string()});
                    run_exec({"e2fsck", "-fy", vm_rootfs.string()}, true);
                    run_exec({"resize2fs", vm_rootfs.string()}, true);
                }
            }
        } catch (const std::exception& e) {
            std::cerr << "[-] Failed to clone rootfs: " << e.what() << "\n";
            return fail_boot();
        }

        // 2. Attach instance root disk
        std::string drive_payload = "{\"drive_id\": \"rootfs\", \"path_on_host\": \"" + vm_rootfs.string() + "\", \"is_root_device\": true, \"is_read_only\": false}";
        if (!send_firecracker_put(vm.socket_path, "/drives/rootfs", drive_payload)) return fail_boot();

        // 3. Attach assigned Elastic Volumes
        auto all_vols = db.get_volumes(1, true);
        for (const auto& vol : all_vols) {
            if (vol.attached_vm_id == id) {
                std::string vol_path = config::BASE_PATH + "/volumes/vol_" + std::to_string(vol.id) + ".ext4";
                std::error_code vec;
                if (!std::filesystem::exists(vol_path, vec)) {
                    std::cerr << "[-] Skipping missing volume " << vol.id << " (" << vol_path << ")\n";
                    db.remove_volume(vol.id);
                    continue;
                }
                std::string vol_payload = "{\"drive_id\": \"vol_" + std::to_string(vol.id) + "\", \"path_on_host\": \"" + vol_path + "\", \"is_root_device\": false, \"is_read_only\": false}";
                if (!send_firecracker_put(vm.socket_path, "/drives/vol_" + std::to_string(vol.id), vol_payload)) {
                    std::cerr << "[-] Failed to attach volume " << vol.id << " to VM " << id << "\n";
                } else {
                    std::cout << "[+] Attached Volume " << vol.id << " (" << vol.name << ") to VM " << id << "\n";
                }
            }
        }

        std::string net_payload = "{\"iface_id\": \"eth0\", \"guest_mac\": \"" + vm.mac + "\", \"host_dev_name\": \"" + vm.tap_name + "\"}";
        if (!send_firecracker_put(vm.socket_path, "/network-interfaces/eth0", net_payload)) return fail_boot();

        std::string machine_payload = "{\"vcpu_count\": " + std::to_string(vm.vcpus) + ", \"mem_size_mib\": " + std::to_string(vm.mem_mib) + "}";
        if (!send_firecracker_put(vm.socket_path, "/machine-config", machine_payload)) return fail_boot();

        {
            std::lock_guard<std::mutex> lock(mtx);
            if (vms.find(id) == vms.end() || vms[id].status == "terminating") {
                return false;
            }
        }

        if (!send_firecracker_put(vm.socket_path, "/actions", "{\"action_type\": \"InstanceStart\"}")) return fail_boot();

        { 
            std::lock_guard<std::mutex> lock(mtx);
            if (vms.find(id) == vms.end() || vms[id].status == "terminating") {
                return false;
            }
            vms[id].status = "running";
            telemetry_.erase(id);
            db.update_status(id, "running");
        }
        return true;
    }

    bool reboot_vm(int id, const std::string& kernel, const std::string& rootfs) {
        MicroVM old_vm;
        pid_t old_pid = 0;
        {
            std::lock_guard<std::mutex> lock(mtx);
            if (vms.find(id) == vms.end()) return false;
            if (vms[id].status == "terminating") return false;
            old_pid = vms[id].pid;
            if (old_pid > 0) {
                vms[id].status = "restarting";
                kill(old_pid, SIGKILL);
            }
            old_vm = vms[id];
            if (old_vm.mac.empty()) {
                old_vm.mac = generate_mac(id);
                vms[id].mac = old_vm.mac;
                db.update_mac(id, old_vm.mac);
            }
        }

        // Wait for old process to exit (reap if child, or check exit if adopted)
        if (old_pid > 0) {
            for (int i = 0; i < 30; ++i) {
                int status;
                if (waitpid(old_pid, &status, WNOHANG) > 0 || kill(old_pid, 0) != 0) {
                    break;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(10));
            }
            std::lock_guard<std::mutex> lock(mtx);
            pid_to_slot.erase(old_pid);
            if (vms.find(id) != vms.end()) {
                vms[id].pid = 0;
            }
        }

        // Respawn Firecracker reusing TAP and Rootfs
        {
            std::lock_guard<std::mutex> lock(mtx);
            old_vm.status = "booting";
            unlink(old_vm.socket_path.c_str());
            
            pid_t pid = fork();
            if (pid == 0) {
                setsid();
                int dev_null = open("/dev/null", O_RDWR);
                dup2(dev_null, STDOUT_FILENO);
                dup2(dev_null, STDERR_FILENO);
                dup2(dev_null, STDIN_FILENO);
                close(dev_null);
                execlp("firecracker", "firecracker", "--api-sock", old_vm.socket_path.c_str(), (char*)NULL);
                _exit(1);
            }

            old_vm.pid = pid;
            vms[id] = old_vm;
            pid_to_slot[pid] = id;
            db.update_status(id, "booting");
            db.update_pid(id, pid);
        }

        return configure_and_start(id, kernel, rootfs, false);
    }

    void terminate_vm(int id) {
        MicroVM vm_copy;
        std::vector<std::string> peer_taps;
        pid_t pid = 0;
        {
            std::lock_guard<std::mutex> lock(mtx);
            auto it = vms.find(id);
            if (it == vms.end()) return;
            it->second.status = "terminating";
            db.update_status(id, "terminating");
            pid = it->second.pid;
            vm_copy = it->second;
            peer_taps = collect_peer_taps_locked(id);
            if (pid > 0) {
                pid_to_slot.erase(pid);
            }
            active_uuids.erase(it->second.uuid);
            vms.erase(it);
        }

        if (pid > 0) {
            kill(pid, SIGKILL);
            for (int i = 0; i < 25; ++i) {
                int status;
                if (waitpid(pid, &status, WNOHANG) > 0 || kill(pid, 0) != 0) {
                    break;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(10));
            }
        }
        cleanup_vm_resources(vm_copy, peer_taps);
    }

    // Pauses VM `id`, writes Firecracker state/memory snapshots to disk, kills the VM process, and registers wake-on-packet.
    bool hibernate_vm(int id) {
        std::string vm_uuid;
        std::string socket_path;
        pid_t pid = 0;

        {
            std::lock_guard<std::mutex> lock(mtx);
            if (vms.find(id) == vms.end() || vms[id].status != "running") return false;
            vm_uuid = vms[id].uuid;
            socket_path = vms[id].socket_path;
            pid = vms[id].pid;
        }

        std::string snap_path = config::BASE_PATH + "/instances/cryo-" + get_hex(vm_uuid) + "_state.snap";
        std::string mem_path = config::BASE_PATH + "/instances/cryo-" + get_hex(vm_uuid) + "_mem.ram";
        
        // 1. Pause VM execution
        if (!send_firecracker_patch(socket_path, "/vm", "{\"state\": \"Paused\"}")) return false;
        
        // 2. Dump RAM and CPU state to disk
        std::string snap_payload = "{\"snapshot_type\": \"Full\", \"snapshot_path\": \"" + snap_path + "\", \"mem_file_path\": \"" + mem_path + "\"}";
        if (!send_firecracker_put(socket_path, "/snapshot/create", snap_payload)) return false;
        
        // 3. Mark as hibernated BEFORE killing so Reaper leaves disk & TAP intact
        std::string guest_ip;
        {
            std::lock_guard<std::mutex> lock(mtx);
            vms[id].status = "hibernated";
            vms[id].pid = 0;
            guest_ip = vms[id].ip;
            db.update_status(id, "hibernated");
            db.update_pid(id, 0);
        }
        wake_listener_.add_hibernated_ip(guest_ip);
        
        // 4. Kill the Firecracker process and wait for it to release TAP/disk FDs
        if (pid > 0) {
            kill(pid, SIGKILL);
            int status = 0;
            for (int i = 0; i < 100; ++i) {
                if (waitpid(pid, &status, WNOHANG) > 0 || kill(pid, 0) != 0) break;
                std::this_thread::sleep_for(std::chrono::milliseconds(5));
            }
            std::lock_guard<std::mutex> lock(mtx);
            pid_to_slot.erase(pid);
        }
        // Punch holes in all-zero 4KB pages of _mem.ram to reclaim disk space while keeping wake instant
        run_exec({"fallocate", "-d", mem_path}, true);
        return true;
    }

    void update_vm_ports(int id, bool ssh, bool http, bool https) {
        std::lock_guard<std::mutex> lock(mtx);
        if (vms.find(id) != vms.end()) {
            vms[id].ssh_exposed = ssh;
            vms[id].http_exposed = http;
            vms[id].https_exposed = https;
            if (ssh && vms[id].host_port <= 0) {
                vms[id].host_port = 2200 + id;
            }
            db.update_vm_ports(id, ssh, http, https, vms[id].host_port);
        }
    }

    // Restores microVM from memory snapshot
    bool wake_vm(int id) {
        MicroVM vm;
        {
            std::lock_guard<std::mutex> lock(mtx);
            if (vms.find(id) == vms.end() || vms[id].status != "hibernated") return false;
            vms[id].status = "waking";
            db.update_status(id, "waking");
            vm = vms[id];
        }

        std::string vm_uuid = vm.uuid;
        std::string snap_path = config::BASE_PATH + "/instances/cryo-" + get_hex(vm_uuid) + "_state.snap";
        std::string mem_path = config::BASE_PATH + "/instances/cryo-" + get_hex(vm_uuid) + "_mem.ram";

        unlink(vm.socket_path.c_str());
        pid_t pid = fork();
        if (pid == 0) {
            setsid();
            int dev_null = open("/dev/null", O_RDWR);
            dup2(dev_null, STDOUT_FILENO);
            dup2(dev_null, STDERR_FILENO);
            dup2(dev_null, STDIN_FILENO);
            close(dev_null);
            execlp("firecracker", "firecracker", "--api-sock", vm.socket_path.c_str(), (char*)NULL);
            _exit(1);
        }

        {
            std::lock_guard<std::mutex> lock(mtx);
            vms[id].pid = pid;
            pid_to_slot[pid] = id;
            db.update_pid(id, pid);
        }

        auto fail_wake = [&]() {
            if (pid > 0) {
                kill(pid, SIGKILL);
                int status = 0;
                for (int i = 0; i < 20; ++i) {
                    if (waitpid(pid, &status, WNOHANG) > 0 || kill(pid, 0) != 0) break;
                    std::this_thread::sleep_for(std::chrono::milliseconds(10));
                }
            }
            {
                std::lock_guard<std::mutex> lock(mtx);
                if (pid > 0) pid_to_slot.erase(pid);
                if (vms.find(id) != vms.end()) {
                    vms[id].pid = 0;
                    vms[id].status = "stopped";
                }
                db.update_status(id, "stopped");
                db.update_pid(id, 0);
            }
            return false;
        };

        if (!wait_for_socket(vm.socket_path, pid)) {
            return fail_wake();
        }

        // Load snapshot back into memory
        std::string load_payload = "{\"snapshot_path\": \"" + snap_path + "\", \"mem_file_path\": \"" + mem_path + "\"}";
        if (!send_firecracker_put(vm.socket_path, "/snapshot/load", load_payload)) {
            // If snapshot failed to load, mark stopped instead of destroying the VM
            return fail_wake();
        }

        // Resume VM execution
        if (!send_firecracker_patch(vm.socket_path, "/vm", "{\"state\": \"Resumed\"}")) {
            return fail_wake();
        }

        {
            std::lock_guard<std::mutex> lock(mtx);
            vms[id].status = "running";
            telemetry_.erase(id);
            db.update_status(id, "running");
        }
        wake_listener_.remove_hibernated_ip(vm.ip);
        sync_vm_clock_async(vm.ip);
        return true;
    }

    static void sync_vm_clock_async(const std::string& guest_ip) {
        if (guest_ip.empty()) return;
        std::string key_path = config::BASE_PATH + "/ubuntu-24.04.id_rsa";
        std::error_code ec;
        if (!std::filesystem::exists(key_path, ec)) return;

        std::thread([guest_ip, key_path]() {
            for (int attempt = 0; attempt < 4; ++attempt) {
                std::this_thread::sleep_for(std::chrono::milliseconds(attempt == 0 ? 120 : 400));
                int64_t now = now_epoch_sec();
                int rc = run_exec({
                    "ssh",
                    "-i", key_path,
                    "-o", "StrictHostKeyChecking=no",
                    "-o", "UserKnownHostsFile=/dev/null",
                    "-o", "BatchMode=yes",
                    "-o", "ConnectTimeout=2",
                    "-o", "LogLevel=ERROR",
                    "root@" + guest_ip,
                    "date -u -s @" + std::to_string(now) + " >/dev/null 2>&1"
                }, true);
                if (rc == 0) {
                    std::cout << "[Clock Sync] Synced guest clock on " << guest_ip << " to " << now << "\n";
                    return;
                }
            }
        }).detach();
    }

    void handle_wake_packet(const std::string& src_ip, const std::string& dst_ip) {
        int src_id = -1, dst_id = -1;
        std::string dst_status;
        {
            std::lock_guard<std::mutex> lock(mtx);
            for (const auto& [id, vm] : vms) {
                if (vm.ip == src_ip) src_id = id;
                if (vm.ip == dst_ip) { dst_id = id; dst_status = vm.status; }
            }
        }
        if (dst_id < 0 || src_id < 0 || dst_status != "hibernated") return;

        // Only wake if src_id and dst_id are explicitly linked
        bool linked = false;
        for (const auto& link : db.get_all_links()) {
            if ((link.vm1_id == src_id && link.vm2_id == dst_id) ||
                (link.vm2_id == src_id && link.vm1_id == dst_id)) {
                linked = true;
                break;
            }
        }
        if (!linked) return;

        std::cout << "[Wake-on-Packet] Inter-VM traffic " << src_ip << " -> " << dst_ip << ", waking VM " << dst_id << "...\n";
        wake_vm(dst_id);
    }

    // Unified launcher: resumes snapshot if hibernated, or boots cleanly if stopped
    // Resumes a hibernated VM from its snapshot (or cold-boots a stopped VM) and updates SQLite + wake listener.
    bool start_or_resume_vm(int id, const std::string& kernel, const std::string& rootfs) {
        MicroVM vm;
        {
            std::lock_guard<std::mutex> lock(mtx);
            if (vms.find(id) == vms.end()) return false;
            if (vms[id].status == "terminating") return false;
            vm = vms[id];
        }

        if (vm.status == "running") return true;

        std::string snap_path = config::BASE_PATH + "/instances/cryo-" + get_hex(vm.uuid) + "_state.snap";
        std::string mem_path = config::BASE_PATH + "/instances/cryo-" + get_hex(vm.uuid) + "_mem.ram";

        std::error_code ec;
        if (vm.status == "hibernated" && std::filesystem::exists(snap_path, ec) && std::filesystem::exists(mem_path, ec)) {
            if (wake_vm(id)) return true;
        }

        // Cold boot fallback for stopped VMs or invalidated snapshots
        return reboot_vm(id, kernel, rootfs);
    }

    // --- Volumes ---
    int create_volume(const std::string& name, int size_gb, int owner_id = 1) {
        int vol_id = db.insert_volume(name, size_gb, owner_id);
        std::string vol_path = config::BASE_PATH + "/volumes/vol_" + std::to_string(vol_id) + ".ext4";
        
        run_exec({"truncate", "-s", std::to_string(size_gb) + "G", vol_path});
        run_exec({"mkfs.ext4", "-F", vol_path}, true);
        
        return vol_id;
    }

    void delete_volume(int vol_id) {
        std::string vol_path = config::BASE_PATH + "/volumes/vol_" + std::to_string(vol_id) + ".ext4";
        unlink(vol_path.c_str());
        db.remove_volume(vol_id);
    }

    bool delete_volume_if_unattached(int vol_id) {
        if (!db.remove_volume_if_unattached(vol_id)) {
            return false;
        }
        std::string vol_path = config::BASE_PATH + "/volumes/vol_" + std::to_string(vol_id) + ".ext4";
        unlink(vol_path.c_str());
        return true;
    }

    std::vector<MicroVM> list_vms(int user_id = 1, bool is_admin = true) {
        std::lock_guard<std::mutex> lock(mtx);
        std::vector<MicroVM> list;
        for (const auto& pair : vms) {
            if (is_admin || pair.second.owner_id == user_id) {
                list.push_back(pair.second);
            }
        }
        return list;
    }

    bool user_owns_vm(int id, int user_id) {
        std::lock_guard<std::mutex> lock(mtx);
        if (vms.find(id) == vms.end()) return false;
        return vms[id].owner_id == user_id;
    }

    bool get_vm(int id, MicroVM& vm) {
        std::lock_guard<std::mutex> lock(mtx);
        if (vms.find(id) != vms.end()) {
            vm = vms[id];
            return true;
        }
        return false;
    }

    int get_global_idle_timeout_mins() const {
        return global_idle_timeout_mins_.load();
    }

    bool set_global_idle_timeout_mins(int mins) {
        if (mins < 0) return false;
        global_idle_timeout_mins_.store(mins);
        db.set_setting("global_idle_timeout_mins", std::to_string(mins));
        return true;
    }

    bool update_vm_cron_schedule(int id, int idle_timeout_mins, const std::string& wake_cron,
                                 const std::string& sleep_cron, bool prevent_hibernation = false) {
        if (idle_timeout_mins < 0) return false;
        int64_t now = now_epoch_sec();
        int64_t next_wake = 0;
        int64_t next_sleep = 0;

        if (!wake_cron.empty()) {
            next_wake = next_cron_epoch(wake_cron, now);
            if (next_wake == 0) return false;
        }
        if (!sleep_cron.empty()) {
            next_sleep = next_cron_epoch(sleep_cron, now);
            if (next_sleep == 0) return false;
        }

        {
            std::lock_guard<std::mutex> lock(mtx);
            auto it = vms.find(id);
            if (it == vms.end()) return false;

            it->second.idle_timeout_mins = idle_timeout_mins;
            it->second.wake_cron = wake_cron;
            it->second.sleep_cron = sleep_cron;
            it->second.next_wake_epoch = next_wake;
            it->second.next_sleep_epoch = next_sleep;
            it->second.prevent_hibernation = prevent_hibernation;
            telemetry_.erase(id);
        }

        db.update_vm_cron_schedule(id, idle_timeout_mins, wake_cron, sleep_cron, next_wake, next_sleep, prevent_hibernation);
        return true;
    }

    int get_vm_owner(int id) {
        std::lock_guard<std::mutex> lock(mtx);
        if (vms.find(id) != vms.end()) return vms[id].owner_id;
        return -1;
    }

    void update_vm_routing(int id, bool allow_interproject_routing) {
        std::lock_guard<std::mutex> lock(mtx);
        if (vms.find(id) != vms.end()) {
            vms[id].allow_interproject_routing = allow_interproject_routing;
            db.update_vm_routing(id, allow_interproject_routing);

            // If inter-project routing is revoked, proactively sever any active cross-project links
            if (!allow_interproject_routing) {
                auto links = db.get_all_links();
                for (const auto& link : links) {
                    if (link.vm1_id == id || link.vm2_id == id) {
                        int other_id = (link.vm1_id == id) ? link.vm2_id : link.vm1_id;
                        if (vms.find(other_id) != vms.end()) {
                            if (vms[other_id].project_name != vms[id].project_name) {
                                db.remove_link(link.vm1_id, link.vm2_id);
                                unlink_taps(vms[id].tap_name, vms[other_id].tap_name);
                            }
                        } else {
                            db.remove_link(link.vm1_id, link.vm2_id);
                        }
                    }
                }
            }
        }
    }

    bool can_user_link(int id1, int id2, int user_id, bool is_admin) {
        std::lock_guard<std::mutex> lock(mtx);
        if (id1 == id2) return false;
        if (vms.find(id1) == vms.end() || vms.find(id2) == vms.end()) return false;
        if (vms[id1].status == "terminating" || vms[id2].status == "terminating") return false;
        // Cross-user network links remain strictly forbidden; any attempt to bridge VMs belonging to different owners must be rejected with HTTP 403 Forbidden
        if (vms[id1].owner_id != vms[id2].owner_id) return false;
        // Non-admin users cannot link resources owned by other users
        if (!is_admin && vms[id1].owner_id != user_id) return false;
        return true;
    }

    bool can_user_unlink(int id1, int id2, int user_id, bool is_admin) {
        std::lock_guard<std::mutex> lock(mtx);
        if (id1 == id2) return false;
        if (is_admin) return true;
        if (vms.find(id1) == vms.end() || vms.find(id2) == vms.end()) return false;
        if (vms[id1].owner_id != user_id && vms[id2].owner_id != user_id) return false;
        return true;
    }

    bool can_route_interproject(int id1, int id2) {
        std::lock_guard<std::mutex> lock(mtx);
        if (id1 == id2) return false;
        if (vms.find(id1) == vms.end() || vms.find(id2) == vms.end()) return false;
        if (vms[id1].status == "terminating" || vms[id2].status == "terminating") return false;
        if (vms[id1].project_name == vms[id2].project_name) return true;
        return (vms[id1].allow_interproject_routing && vms[id2].allow_interproject_routing);
    }

    bool link_microvms(int id1, int id2, int owner_id = -1, bool allow_cross_user = false) {
        std::lock_guard<std::mutex> lock(mtx);
        if (id1 == id2) return false;
        if (vms.find(id1) == vms.end() || vms.find(id2) == vms.end()) return false;
        if (vms[id1].status == "terminating" || vms[id2].status == "terminating") return false;
        if (!allow_cross_user) {
            if (vms[id1].owner_id != vms[id2].owner_id) return false;
            bool same_proj = (vms[id1].project_name == vms[id2].project_name);
            if (!same_proj && (!vms[id1].allow_interproject_routing || !vms[id2].allow_interproject_routing)) {
                return false;
            }
        }
        int effective_owner = (owner_id > 0) ? owner_id : vms[id1].owner_id;
        std::string link_proj = allow_cross_user ? "peering" : ((vms[id1].project_name == vms[id2].project_name) ? vms[id1].project_name : "interproject");
        if (db.add_link(link_proj, id1, id2, effective_owner)) {
            link_taps(vms[id1].tap_name, vms[id2].tap_name);
        }
        return true;
    }

    void add_vm_for_test(const MicroVM& vm) {
        std::lock_guard<std::mutex> lock(mtx);
        vms[vm.id] = vm;
        active_uuids.insert(vm.uuid);
        db.insert_vm(vm.id, vm.pid, vm.status, vm.vcpus, vm.mem_mib, vm.ip, vm.host_ip, vm.tap_name, vm.ssh_exposed, vm.host_port, vm.project_name, vm.http_exposed, vm.https_exposed, vm.rootfs_gb, vm.uuid, vm.name, vm.owner_id, vm.allow_interproject_routing, vm.mac);
    }

    bool unlink_microvms(int id1, int id2) {
        std::lock_guard<std::mutex> lock(mtx);
        if (id1 == id2) return false;
        db.remove_link(id1, id2);
        if (vms.find(id1) != vms.end() && vms.find(id2) != vms.end()) {
            unlink_taps(vms[id1].tap_name, vms[id2].tap_name);
        }
        return true;
    }

    std::vector<Database::LinkRow> get_all_links(int user_id = 1, bool is_admin = true) {
        return db.get_all_links(user_id, is_admin);
    }
};
