// internal/wake_listener.hpp
// Zero-dependency AF_PACKET wake-on-packet listener.
// Watches IPv4 packets on the host for traffic targeting hibernated VM IPs and triggers wake callbacks.
// Used by orchestrator.hpp to wake sleeping VMs when another VM pings or connects to them.
#pragma once
#include <atomic>
#include <cstring>
#include <functional>
#include <iostream>
#include <mutex>
#include <poll.h>
#include <string>
#include <thread>
#include <unistd.h>
#include <unordered_set>
#include <arpa/inet.h>
#include <linux/if_ether.h>
#include <linux/if_packet.h>
#include <sys/socket.h>

// Zero-dependency AF_PACKET wake-on-packet listener.
// Watches IPv4 packets on the host for traffic targeting hibernated VM IPs and wakes them.
class WakeOnPacketListener {
public:
    using PacketCallback = std::function<void(const std::string& src_ip, const std::string& dst_ip)>;

private:
    int fd_ = -1;
    std::atomic<bool> stop_{false};
    std::thread worker_;
    std::mutex ips_mtx_;
    std::unordered_set<uint32_t> hibernated_ips_;
    std::unordered_set<uint32_t> waking_ips_;
    PacketCallback cb_;

public:
    ~WakeOnPacketListener() { stop(); }

    // Registers a hibernated VM's IPv4 address so incoming packets to it trigger a wake callback.
    void add_hibernated_ip(const std::string& ip) {
        struct in_addr a{};
        if (ip.empty() || inet_pton(AF_INET, ip.c_str(), &a) != 1) return;
        std::lock_guard<std::mutex> lock(ips_mtx_);
        hibernated_ips_.insert(a.s_addr);
        waking_ips_.erase(a.s_addr);
    }

    // Unregisters a VM's IPv4 address once it wakes up or is deleted.
    void remove_hibernated_ip(const std::string& ip) {
        struct in_addr a{};
        if (ip.empty() || inet_pton(AF_INET, ip.c_str(), &a) != 1) return;
        std::lock_guard<std::mutex> lock(ips_mtx_);
        hibernated_ips_.erase(a.s_addr);
        waking_ips_.erase(a.s_addr);
    }

    // Opens a raw AF_PACKET socket (root-only) and spawns a background thread calling `cb(src_ip, dst_ip)` on hits.
    bool start(PacketCallback cb) {
        if (geteuid() != 0) return false;
        cb_ = std::move(cb);

        fd_ = socket(AF_PACKET, SOCK_RAW, htons(ETH_P_IP));
        if (fd_ < 0) {
            std::cerr << "[-] Wake-on-packet AF_PACKET socket() failed: " << std::strerror(errno) << "\n";
            return false;
        }

        stop_.store(false);
        worker_ = std::thread([this]() {
            uint8_t buf[256];
            while (!stop_.load()) {
                struct pollfd pfd{fd_, POLLIN, 0};
                int pr = poll(&pfd, 1, 500);
                if (pr <= 0) continue;

                struct sockaddr_ll sll{};
                socklen_t sll_len = sizeof(sll);
                ssize_t len = recvfrom(fd_, buf, sizeof(buf), 0, reinterpret_cast<struct sockaddr*>(&sll), &sll_len);
                // Minimum Ethernet (14) + IPv4 (20) = 34 bytes
                if (len < 34) continue;
                if (sll.sll_pkttype == PACKET_OUTGOING) continue;

                const uint8_t* iph = buf + 14;
                if ((iph[0] >> 4) != 4) continue;

                uint32_t src_be = 0, dst_be = 0;
                std::memcpy(&src_be, iph + 12, 4);
                std::memcpy(&dst_be, iph + 16, 4);

                {
                    std::lock_guard<std::mutex> lock(ips_mtx_);
                    if (hibernated_ips_.find(dst_be) == hibernated_ips_.end()) continue;
                    if (waking_ips_.find(dst_be) != waking_ips_.end()) continue;
                    waking_ips_.insert(dst_be);
                }

                char src_buf[INET_ADDRSTRLEN]{};
                char dst_buf[INET_ADDRSTRLEN]{};
                inet_ntop(AF_INET, &src_be, src_buf, sizeof(src_buf));
                inet_ntop(AF_INET, &dst_be, dst_buf, sizeof(dst_buf));
                std::string src_ip(src_buf);
                std::string dst_ip(dst_buf);

                std::thread([this, dst_be, src_ip, dst_ip]() {
                    if (cb_) {
                        try { cb_(src_ip, dst_ip); } catch (...) {}
                    }
                    std::lock_guard<std::mutex> lock(ips_mtx_);
                    waking_ips_.erase(dst_be);
                }).detach();
            }
        });
        std::cout << "[+] Wake-on-packet AF_PACKET listener active\n";
        return true;
    }

    // Signals the listener thread to stop, closes the raw socket, and joins the worker thread.
    void stop() {
        stop_.store(true);
        if (fd_ >= 0) {
            shutdown(fd_, SHUT_RDWR);
            close(fd_);
            fd_ = -1;
        }
        if (worker_.joinable()) worker_.join();
    }
};
