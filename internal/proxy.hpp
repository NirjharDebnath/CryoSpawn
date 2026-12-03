#pragma once
#include <iostream>
#include <thread>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <sys/un.h>
#include <sys/stat.h>
#include <unistd.h>
#include <cstring>
#include <functional>
#include <map>
#include <unordered_map>
#include <mutex>
#include <vector>
#include <atomic>
#include <chrono>
#include <poll.h>

// Forward declare callbacks
using WakeCallback = std::function<bool(int)>;
using StatusCallback = std::function<bool(int)>;

inline std::mutex proxy_registry_mutex;
inline std::map<std::string, int> active_proxies;
inline std::atomic<int> active_proxy_connections{0};
constexpr int MAX_PROXY_CONNECTIONS = 2048;

inline std::mutex vm_activity_mutex;
inline std::unordered_map<int, int> vm_active_connections;
inline std::unordered_map<int, int64_t> vm_last_activity_epoch;

inline int64_t now_epoch_sec() {
    return std::chrono::duration_cast<std::chrono::seconds>(
        std::chrono::system_clock::now().time_since_epoch()
    ).count();
}

inline void touch_vm_activity(int vm_id) {
    if (vm_id < 0) return;
    int64_t now = now_epoch_sec();
    std::lock_guard<std::mutex> lock(vm_activity_mutex);
    vm_last_activity_epoch[vm_id] = now;
}

inline std::pair<int, int64_t> get_vm_proxy_activity(int vm_id) {
    std::lock_guard<std::mutex> lock(vm_activity_mutex);
    int conns = 0;
    int64_t last = 0;
    auto cit = vm_active_connections.find(vm_id);
    if (cit != vm_active_connections.end()) conns = cit->second;
    auto lit = vm_last_activity_epoch.find(vm_id);
    if (lit != vm_last_activity_epoch.end()) last = lit->second;
    return {conns, last};
}

struct ProxyConnGuard {
    int vm_id;
    explicit ProxyConnGuard(int id) : vm_id(id) {
        active_proxy_connections.fetch_add(1, std::memory_order_relaxed);
        int64_t now = now_epoch_sec();
        std::lock_guard<std::mutex> lock(vm_activity_mutex);
        vm_active_connections[vm_id]++;
        vm_last_activity_epoch[vm_id] = now;
    }
    ~ProxyConnGuard() {
        active_proxy_connections.fetch_sub(1, std::memory_order_relaxed);
        int64_t now = now_epoch_sec();
        std::lock_guard<std::mutex> lock(vm_activity_mutex);
        auto it = vm_active_connections.find(vm_id);
        if (it != vm_active_connections.end() && it->second > 0) {
            it->second--;
        }
        vm_last_activity_epoch[vm_id] = now;
    }
};

inline void relay_bidirectional(int client_fd, int vm_fd, int vm_id = -1) {
    char buffer[32768];
    int64_t last_touch = 0;
    bool client_open = true;
    bool vm_open = true;

    while (client_open || vm_open) {
        struct pollfd fds[2]{};
        int nfds = 0;
        if (client_open) { fds[nfds].fd = client_fd; fds[nfds].events = POLLIN; nfds++; }
        if (vm_open) { fds[nfds].fd = vm_fd; fds[nfds].events = POLLIN; nfds++; }
        if (nfds == 0) break;

        int pr = poll(fds, nfds, 30000);
        if (pr <= 0) break;

        for (int i = 0; i < nfds; ++i) {
            if (!(fds[i].revents & (POLLIN | POLLHUP | POLLERR))) continue;
            int src = fds[i].fd;
            int dst = (src == client_fd) ? vm_fd : client_fd;
            ssize_t bytes = recv(src, buffer, sizeof(buffer), 0);
            if (bytes <= 0) {
                if (src == client_fd) { client_open = false; shutdown(vm_fd, SHUT_WR); }
                else { vm_open = false; shutdown(client_fd, SHUT_WR); }
                continue;
            }
            int64_t now = now_epoch_sec();
            if (now > last_touch) {
                touch_vm_activity(vm_id);
                last_touch = now;
            }
            ssize_t total_sent = 0;
            while (total_sent < bytes) {
                ssize_t s = send(dst, buffer + total_sent, bytes - total_sent, MSG_NOSIGNAL);
                if (s <= 0) {
                    client_open = false;
                    vm_open = false;
                    break;
                }
                total_sent += s;
            }
        }
    }
}

inline void handle_proxy_client(int client_sock, std::string vm_ip, int vm_port, int vm_id, WakeCallback wake_fn, StatusCallback status_fn) {
    ProxyConnGuard conn_guard(vm_id);
    // 1. Is the VM hibernated or stopped? If so, wake or boot it!
    if (status_fn(vm_id)) {
        std::cout << "[Ghost Proxy] Traffic detected! Waking/starting VM " << vm_id << "...\n";
        wake_fn(vm_id);
        std::this_thread::sleep_for(std::chrono::milliseconds(20)); 
    }

    // 2. Connect to the internal VM
    struct sockaddr_in vm_addr;
    std::memset(&vm_addr, 0, sizeof(vm_addr));
    vm_addr.sin_family = AF_INET;
    vm_addr.sin_port = htons(vm_port);
    inet_pton(AF_INET, vm_ip.c_str(), &vm_addr.sin_addr);

    int vm_sock = -1;
    bool connected = false;
    for (int i = 0; i < 250; i++) {
        vm_sock = socket(AF_INET, SOCK_STREAM, 0);
        if (vm_sock < 0) {
            std::this_thread::sleep_for(std::chrono::milliseconds(40));
            continue;
        }
        if (connect(vm_sock, (struct sockaddr*)&vm_addr, sizeof(vm_addr)) == 0) {
            connected = true; 
            break;
        }
        close(vm_sock);
        vm_sock = -1;
        std::this_thread::sleep_for(std::chrono::milliseconds(40));
    }

    if (!connected || vm_sock < 0) {
        std::cerr << "[Ghost Proxy] Failed to route to VM " << vm_id << " on port " << vm_port << " (Timeout)\n";
        close(client_sock);
        if (vm_sock >= 0) close(vm_sock);
        return;
    }

    std::cout << "[Ghost Proxy] Connected to VM " << vm_id << " (" << vm_ip << ":" << vm_port << "). Relaying data...\n";

    // 3. Single-thread poll() bidirectional relay (halves thread overhead per connection)
    relay_bidirectional(client_sock, vm_sock, vm_id);

    close(client_sock);
    close(vm_sock);
}

inline bool is_ghost_proxy_running(const std::string& key) {
    std::lock_guard<std::mutex> lock(proxy_registry_mutex);
    return active_proxies.find(key) != active_proxies.end();
}

inline void stop_ghost_proxy(const std::string& key) {
    std::lock_guard<std::mutex> lock(proxy_registry_mutex);
    auto it = active_proxies.find(key);
    if (it != active_proxies.end()) {
        int fd = it->second;
        shutdown(fd, SHUT_RDWR);
        close(fd);
        active_proxies.erase(it);
        if (key.rfind("/tmp/", 0) == 0) {
            unlink(key.c_str());
        }
        std::cout << "[*] Stopped Ghost Proxy on " << key << "\n";
    }
}

inline void stop_all_ghost_proxies_for_vm(const std::string& hex, int slot_id = -1, int host_port = 0) {
    std::vector<std::string> keys_to_stop;
    std::string prefix = "/tmp/cryo-" + hex + "_";

    {
        std::lock_guard<std::mutex> lock(proxy_registry_mutex);
        for (const auto& [k, v] : active_proxies) {
            if (k.rfind(prefix, 0) == 0) {
                keys_to_stop.push_back(k);
            }
        }
    }

    for (const auto& k : keys_to_stop) {
        stop_ghost_proxy(k);
    }

    if (slot_id >= 0) {
        unlink(("/tmp/cryo_vm_" + std::to_string(slot_id) + "_22.sock").c_str());
        unlink(("/tmp/cryo_vm_" + std::to_string(slot_id) + "_80.sock").c_str());
        unlink(("/tmp/cryo_vm_" + std::to_string(slot_id) + "_443.sock").c_str());
    }

    if (host_port > 0) {
        stop_ghost_proxy("tcp:" + std::to_string(host_port));
    }
}

// Spawns a Unix Domain Socket Ghost Proxy
inline void run_ghost_proxy(const std::string& uds_path, std::string vm_ip, int vm_port, int vm_id, WakeCallback wake_fn, StatusCallback status_fn, int slot_id = -1) {
    int server_fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (server_fd < 0) {
        std::cerr << "[-] Ghost Proxy failed to create Unix socket: " << uds_path << "\n";
        return;
    }
    
    struct sockaddr_un address;
    std::memset(&address, 0, sizeof(address));
    address.sun_family = AF_UNIX;
    std::strncpy(address.sun_path, uds_path.c_str(), sizeof(address.sun_path) - 1);

    unlink(uds_path.c_str());

    if (bind(server_fd, (struct sockaddr*)&address, sizeof(address)) < 0) {
        std::cerr << "[-] Ghost Proxy bind failed on " << uds_path << "\n";
        close(server_fd);
        return;
    }

    chmod(uds_path.c_str(), 0666);

    // Create legacy symlink for nginx/client backwards compatibility (e.g. vm0.cryo -> cryo_vm_0_80.sock)
    if (slot_id >= 0) {
        std::string legacy_sock = "/tmp/cryo_vm_" + std::to_string(slot_id) + "_" + std::to_string(vm_port) + ".sock";
        unlink(legacy_sock.c_str());
        symlink(uds_path.c_str(), legacy_sock.c_str());
    }

    listen(server_fd, 512);
    {
        std::lock_guard<std::mutex> lock(proxy_registry_mutex);
        active_proxies[uds_path] = server_fd;
    }
    std::cout << "[+] Ghost Proxy (UDS) listening on " << uds_path << " -> " << vm_ip << ":" << vm_port << "\n";

    while (true) {
        int client_sock = accept(server_fd, nullptr, nullptr);
        if (client_sock < 0) {
            break; // Socket was closed, terminate listener thread
        }
        if (active_proxy_connections.load(std::memory_order_relaxed) >= MAX_PROXY_CONNECTIONS) {
            close(client_sock);
            continue;
        }
        std::thread(handle_proxy_client, client_sock, vm_ip, vm_port, vm_id, wake_fn, status_fn).detach();
    }
}

// Spawns a native TCP Host Port Ghost Proxy
inline void run_ghost_proxy_tcp(int host_port, std::string vm_ip, int vm_port, int vm_id, WakeCallback wake_fn, StatusCallback status_fn) {
    int server_fd = socket(AF_INET, SOCK_STREAM, 0);
    if (server_fd < 0) {
        std::cerr << "[-] Ghost Proxy failed to create TCP socket for port " << host_port << "\n";
        return;
    }

    int opt = 1;
    setsockopt(server_fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    struct sockaddr_in address;
    std::memset(&address, 0, sizeof(address));
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = INADDR_ANY;
    address.sin_port = htons(host_port);

    if (bind(server_fd, (struct sockaddr*)&address, sizeof(address)) < 0) {
        std::cerr << "[-] Ghost Proxy TCP bind failed on port " << host_port << "\n";
        close(server_fd);
        return;
    }

    listen(server_fd, 512);
    std::string key = "tcp:" + std::to_string(host_port);
    {
        std::lock_guard<std::mutex> lock(proxy_registry_mutex);
        active_proxies[key] = server_fd;
    }
    std::cout << "[+] Ghost Proxy (TCP) listening on 0.0.0.0:" << host_port << " -> " << vm_ip << ":" << vm_port << "\n";

    while (true) {
        int client_sock = accept(server_fd, nullptr, nullptr);
        if (client_sock < 0) {
            break;
        }
        if (active_proxy_connections.load(std::memory_order_relaxed) >= MAX_PROXY_CONNECTIONS) {
            close(client_sock);
            continue;
        }
        std::thread(handle_proxy_client, client_sock, vm_ip, vm_port, vm_id, wake_fn, status_fn).detach();
    }
}