// internal/proxy.hpp
// High-concurrency epoll + EPOLLEXCLUSIVE Ghost Proxy engine (UDS & TCP).
// Listens on per-VM Unix/TCP sockets, auto-wakes hibernated VMs via a single-flight
// waiting room, and relays bidirectional traffic using non-blocking epoll workers.
// Used by server.hpp and orchestrator.hpp.
#pragma once
#include <algorithm>
#include <arpa/inet.h>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <errno.h>
#include <fcntl.h>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <netinet/in.h>
#include <sys/epoll.h>
#include <sys/eventfd.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <thread>
#include <unistd.h>
#include <unordered_map>
#include <vector>

#ifndef EPOLLEXCLUSIVE
#define EPOLLEXCLUSIVE (1U << 28)
#endif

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

inline int64_t now_steady_ms() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()
    ).count();
}

// Records recent proxy activity for `vm_id` so the idle-hibernation timer resets.
inline void touch_vm_activity(int vm_id) {
    if (vm_id < 0) return;
    int64_t now = now_epoch_sec();
    std::lock_guard<std::mutex> lock(vm_activity_mutex);
    vm_last_activity_epoch[vm_id] = now;
}

// Returns {active_connection_count, last_activity_epoch} for `vm_id`. Used by orchestrator.hpp.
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

// RAII guard that tracks active proxy connections per VM and globally.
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

namespace detail {

constexpr uint32_t EP_KIND_WAKE_EFD = 1;
constexpr uint32_t EP_KIND_LISTENER = 2;
constexpr uint32_t EP_KIND_CLIENT   = 3;
constexpr uint32_t EP_KIND_VM       = 4;
constexpr size_t   RELAY_BUF_CHUNK  = 32768;
constexpr int64_t  RELAY_IDLE_MS    = 30000;

inline uint64_t pack_ep_tag(uint32_t kind, int fd) {
    return (static_cast<uint64_t>(kind) << 32) | static_cast<uint32_t>(fd);
}

inline std::pair<uint32_t, int> unpack_ep_tag(uint64_t tag) {
    return {static_cast<uint32_t>(tag >> 32), static_cast<int>(static_cast<uint32_t>(tag & 0xFFFFFFFFULL))};
}

inline bool set_nonblocking(int fd) {
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0) return false;
    return fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0;
}

struct ListenerCtx {
    int server_fd = -1;
    std::string key;
    std::string vm_ip;
    int vm_port = 0;
    int vm_id = -1;
    WakeCallback wake_fn;
    StatusCallback status_fn;
    std::atomic<bool> stopped{false};
    std::mutex stop_mtx;
    std::condition_variable stop_cv;
};

struct ConnState {
    enum class Phase { CONNECTING, RELAYING };

    int client_fd = -1;
    int vm_fd = -1;
    int vm_id = -1;
    Phase phase = Phase::CONNECTING;
    bool client_rd_open = true;
    bool client_wr_open = true;
    bool vm_rd_open = true;
    bool vm_wr_open = true;
    bool client_in_epoll = false;
    bool vm_in_epoll = false;
    uint32_t client_ev_mask = 0;
    uint32_t vm_ev_mask = 0;
    bool client_want_out = false;
    bool vm_want_out = false;
    bool client_want_in = true;
    bool vm_want_in = true;
    bool shutdown_vm_wr_pending = false;
    bool shutdown_client_wr_pending = false;

    std::vector<char> c2v_buf;
    size_t c2v_off = 0;
    std::vector<char> v2c_buf;
    size_t v2c_off = 0;

    int64_t last_activity_ms = 0;
    int64_t last_touch_sec = 0;
    std::shared_ptr<ProxyConnGuard> guard;

    ~ConnState() {
        if (client_fd >= 0) close(client_fd);
        if (vm_fd >= 0) close(vm_fd);
    }
};

struct PendingWaiter {
    int client_fd = -1;
    int worker_idx = 0;
    std::shared_ptr<ProxyConnGuard> guard;
};

struct WakeFlight {
    int vm_id = -1;
    std::string vm_ip;
    int vm_port = 0;
    WakeCallback wake_fn;
    std::vector<PendingWaiter> waiters;
};

struct EpollWorker {
    int idx = 0;
    int epfd = -1;
    int wake_efd = -1;
    std::thread thread;
    std::mutex q_mtx;
    std::vector<std::shared_ptr<ConnState>> ready_queue;
    std::unordered_map<int, std::shared_ptr<ConnState>> fd_map;
};

// Multi-worker epoll + EPOLLEXCLUSIVE relay engine with a single-flight wake waiting room.
class EpollProxyEngine {
public:
    static EpollProxyEngine& instance() {
        static EpollProxyEngine eng;
        return eng;
    }

    void ensure_started() {
        std::call_once(init_flag_, [this]() {
            unsigned hw = std::thread::hardware_concurrency();
            int n = static_cast<int>(std::clamp(hw == 0 ? 4u : hw, 2u, 8u));
            workers_.reserve(n);
            for (int i = 0; i < n; ++i) {
                auto w = std::make_unique<EpollWorker>();
                w->idx = i;
                w->epfd = epoll_create1(EPOLL_CLOEXEC);
                w->wake_efd = eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
                epoll_event ev{};
                ev.events = EPOLLIN;
                ev.data.u64 = pack_ep_tag(EP_KIND_WAKE_EFD, w->wake_efd);
                epoll_ctl(w->epfd, EPOLL_CTL_ADD, w->wake_efd, &ev);
                workers_.push_back(std::move(w));
            }
            for (int i = 0; i < n; ++i) {
                workers_[i]->thread = std::thread(&EpollProxyEngine::worker_loop, this, workers_[i].get());
                workers_[i]->thread.detach();
            }
        });
    }

    // Adds a listening socket (`ctx->server_fd`) to every worker's epoll with EPOLLEXCLUSIVE.
    void register_listener(const std::shared_ptr<ListenerCtx>& ctx) {
        ensure_started();
        set_nonblocking(ctx->server_fd);
        {
            std::lock_guard<std::mutex> lk(listeners_mtx_);
            listeners_[ctx->server_fd] = ctx;
        }
        // Register shared listen_fd across all workers with EPOLLEXCLUSIVE (no thundering herd)
        for (auto& w : workers_) {
            epoll_event ev{};
            ev.events = EPOLLIN | EPOLLEXCLUSIVE;
            ev.data.u64 = pack_ep_tag(EP_KIND_LISTENER, ctx->server_fd);
            epoll_ctl(w->epfd, EPOLL_CTL_ADD, ctx->server_fd, &ev);
        }
    }

    // Removes `server_fd` from all epoll workers and stops accepting new connections on it.
    void unregister_listener(int server_fd) {
        std::shared_ptr<ListenerCtx> ctx;
        {
            std::lock_guard<std::mutex> lk(listeners_mtx_);
            auto it = listeners_.find(server_fd);
            if (it != listeners_.end()) {
                ctx = it->second;
                listeners_.erase(it);
            }
        }
        if (ctx) {
            ctx->stopped.store(true, std::memory_order_release);
        }
        for (auto& w : workers_) {
            if (w->epfd >= 0) {
                epoll_ctl(w->epfd, EPOLL_CTL_DEL, server_fd, nullptr);
            }
        }
        if (ctx) {
            std::lock_guard<std::mutex> lk(ctx->stop_mtx);
            ctx->stop_cv.notify_all();
        }
    }

private:
    EpollProxyEngine() = default;

    std::once_flag init_flag_;
    std::vector<std::unique_ptr<EpollWorker>> workers_;

    std::mutex listeners_mtx_;
    std::unordered_map<int, std::shared_ptr<ListenerCtx>> listeners_;

    std::mutex wake_mtx_;
    std::unordered_map<int, std::shared_ptr<WakeFlight>> wake_flights_;

    std::shared_ptr<ListenerCtx> get_listener(int fd) {
        std::lock_guard<std::mutex> lk(listeners_mtx_);
        auto it = listeners_.find(fd);
        return (it != listeners_.end()) ? it->second : nullptr;
    }

    static int connect_nonblock(const std::string& ip, int port, bool& in_progress) {
        in_progress = false;
        int vm_fd = socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
        if (vm_fd < 0) return -1;
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(port);
        if (inet_pton(AF_INET, ip.c_str(), &addr.sin_addr) <= 0) {
            close(vm_fd);
            return -1;
        }
        int rc = connect(vm_fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr));
        if (rc == 0) return vm_fd;
        if (errno == EINPROGRESS) {
            in_progress = true;
            return vm_fd;
        }
        close(vm_fd);
        return -1;
    }

    void enqueue_ready(int worker_idx, std::shared_ptr<ConnState> conn) {
        EpollWorker* w = workers_[worker_idx % workers_.size()].get();
        {
            std::lock_guard<std::mutex> lk(w->q_mtx);
            w->ready_queue.push_back(std::move(conn));
        }
        uint64_t one = 1;
        ssize_t ignored = write(w->wake_efd, &one, sizeof(one));
        (void)ignored;
    }

    // Single-Flight Waiting Room: 100 simultaneous requests to a sleeping VM
    // share one wake_fn() call and one readiness probe, then connect together.
    // Queues a newly accepted client into a single-flight wake group so concurrent requests
    // to a sleeping VM trigger only one wake_fn() call and share readiness probing.
    void enqueue_wake_flight(
        int client_fd,
        int worker_idx,
        const std::shared_ptr<ListenerCtx>& ctx,
        std::shared_ptr<ProxyConnGuard> guard
    ) {
        bool is_leader = false;
        std::shared_ptr<WakeFlight> flight;
        {
            std::lock_guard<std::mutex> lk(wake_mtx_);
            auto it = wake_flights_.find(ctx->vm_id);
            if (it == wake_flights_.end()) {
                flight = std::make_shared<WakeFlight>();
                flight->vm_id = ctx->vm_id;
                flight->vm_ip = ctx->vm_ip;
                flight->vm_port = ctx->vm_port;
                flight->wake_fn = ctx->wake_fn;
                wake_flights_[ctx->vm_id] = flight;
                is_leader = true;
            } else {
                flight = it->second;
            }
            flight->waiters.push_back(PendingWaiter{client_fd, worker_idx, std::move(guard)});
        }

        if (is_leader) {
            std::thread(&EpollProxyEngine::run_single_flight_wake, this, flight).detach();
        }
    }

    void run_single_flight_wake(std::shared_ptr<WakeFlight> flight) {
        std::cout << "[Ghost Proxy] Traffic detected! Waking/starting VM " << flight->vm_id << "...\n";
        if (flight->wake_fn) {
            flight->wake_fn(flight->vm_id);
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(20));

        // Probe VM port until reachable (up to 10s, matching 250 * 40ms)
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(flight->vm_port);
        inet_pton(AF_INET, flight->vm_ip.c_str(), &addr.sin_addr);

        bool reachable = false;
        for (int i = 0; i < 250; ++i) {
            int probe = socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
            if (probe >= 0) {
                int rc = connect(probe, reinterpret_cast<sockaddr*>(&addr), sizeof(addr));
                if (rc == 0) {
                    close(probe);
                    reachable = true;
                    break;
                }
                if (errno == EINPROGRESS) {
                    struct pollfd pfd{};
                    pfd.fd = probe;
                    pfd.events = POLLOUT;
                    int pr = poll(&pfd, 1, 40);
                    if (pr > 0 && (pfd.revents & POLLOUT)) {
                        int err = 0;
                        socklen_t len = sizeof(err);
                        if (getsockopt(probe, SOL_SOCKET, SO_ERROR, &err, &len) == 0 && err == 0) {
                            close(probe);
                            reachable = true;
                            break;
                        }
                    }
                    close(probe);
                    continue;
                }
                close(probe);
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(40));
        }

        // Drain all queued waiters (including any that arrived while waking)
        while (true) {
            std::vector<PendingWaiter> batch;
            {
                std::lock_guard<std::mutex> lk(wake_mtx_);
                batch.swap(flight->waiters);
                if (batch.empty()) {
                    wake_flights_.erase(flight->vm_id);
                    break;
                }
            }

            for (auto& pw : batch) {
                if (!reachable) {
                    std::cerr << "[Ghost Proxy] Failed to route to VM " << flight->vm_id
                              << " on port " << flight->vm_port << " (Timeout)\n";
                    close(pw.client_fd);
                    continue;
                }
                bool in_prog = false;
                int vm_fd = connect_nonblock(flight->vm_ip, flight->vm_port, in_prog);
                if (vm_fd < 0) {
                    close(pw.client_fd);
                    continue;
                }
                auto conn = std::make_shared<ConnState>();
                conn->client_fd = pw.client_fd;
                conn->vm_fd = vm_fd;
                conn->vm_id = flight->vm_id;
                conn->phase = in_prog ? ConnState::Phase::CONNECTING : ConnState::Phase::RELAYING;
                conn->last_activity_ms = now_steady_ms();
                conn->guard = std::move(pw.guard);
                if (!in_prog) {
                    std::cout << "[Ghost Proxy] Connected to VM " << flight->vm_id
                              << " (" << flight->vm_ip << ":" << flight->vm_port << "). Relaying data...\n";
                }
                enqueue_ready(pw.worker_idx, std::move(conn));
            }
        }
    }

    // Accepts all pending client connections on `listen_fd` and either wakes a sleeping VM
    // or connects directly to a running VM's IP:port.
    void accept_on_listener(EpollWorker* w, int listen_fd) {
        auto ctx = get_listener(listen_fd);
        if (!ctx || ctx->stopped.load(std::memory_order_acquire)) return;

        while (true) {
            int client_fd = accept4(listen_fd, nullptr, nullptr, SOCK_NONBLOCK | SOCK_CLOEXEC);
            if (client_fd < 0) {
                if (errno == EINTR) continue;
                if (errno == EMFILE || errno == ENFILE) {
                    // Avoid level-triggered epoll busy-loop when the FD table is full.
                    std::this_thread::sleep_for(std::chrono::milliseconds(5));
                }
                break;
            }
            if (active_proxy_connections.load(std::memory_order_relaxed) >= MAX_PROXY_CONNECTIONS) {
                close(client_fd);
                continue;
            }

            auto guard = std::make_shared<ProxyConnGuard>(ctx->vm_id);

            // Check if VM needs waking/booting
            if (ctx->status_fn && ctx->status_fn(ctx->vm_id)) {
                enqueue_wake_flight(client_fd, w->idx, ctx, std::move(guard));
                continue;
            }

            // Fast path: VM is already running — try non-blocking connect directly on worker
            bool in_prog = false;
            int vm_fd = connect_nonblock(ctx->vm_ip, ctx->vm_port, in_prog);
            if (vm_fd < 0) {
                // Port might still be binding; fall back to waiting room retry
                enqueue_wake_flight(client_fd, w->idx, ctx, std::move(guard));
                continue;
            }

            auto conn = std::make_shared<ConnState>();
            conn->client_fd = client_fd;
            conn->vm_fd = vm_fd;
            conn->vm_id = ctx->vm_id;
            conn->phase = in_prog ? ConnState::Phase::CONNECTING : ConnState::Phase::RELAYING;
            conn->last_activity_ms = now_steady_ms();
            conn->guard = std::move(guard);
            if (!in_prog) {
                std::cout << "[Ghost Proxy] Connected to VM " << ctx->vm_id
                          << " (" << ctx->vm_ip << ":" << ctx->vm_port << "). Relaying data...\n";
            }
            attach_conn(w, conn);
        }
    }

    void attach_conn(EpollWorker* w, const std::shared_ptr<ConnState>& conn) {
        if (conn->phase == ConnState::Phase::CONNECTING) {
            epoll_event ev_vm{};
            ev_vm.events = EPOLLOUT | EPOLLERR | EPOLLHUP;
            ev_vm.data.u64 = pack_ep_tag(EP_KIND_VM, conn->vm_fd);
            if (epoll_ctl(w->epfd, EPOLL_CTL_ADD, conn->vm_fd, &ev_vm) != 0) {
                return;
            }
            conn->vm_in_epoll = true;
            conn->vm_want_out = true;
            w->fd_map[conn->vm_fd] = conn;
            w->fd_map[conn->client_fd] = conn;
            return;
        }
        arm_relay_events(w, conn);
    }

    void arm_relay_events(EpollWorker* w, const std::shared_ptr<ConnState>& conn) {
        if (conn->client_rd_open || conn->client_wr_open) {
            uint32_t ev_mask = EPOLLERR | EPOLLHUP;
            bool has_interest = false;
            if (conn->client_rd_open) {
                ev_mask |= EPOLLRDHUP;
                if (conn->client_want_in) {
                    ev_mask |= EPOLLIN;
                    has_interest = true;
                }
            }
            if (conn->client_wr_open && conn->client_want_out) {
                ev_mask |= EPOLLOUT;
                has_interest = true;
            }
            if (has_interest) {
                if (!conn->client_in_epoll || conn->client_ev_mask != ev_mask) {
                    epoll_event ev{};
                    ev.events = ev_mask;
                    ev.data.u64 = pack_ep_tag(EP_KIND_CLIENT, conn->client_fd);
                    int op = conn->client_in_epoll ? EPOLL_CTL_MOD : EPOLL_CTL_ADD;
                    if (epoll_ctl(w->epfd, op, conn->client_fd, &ev) == 0) {
                        conn->client_in_epoll = true;
                        conn->client_ev_mask = ev_mask;
                        w->fd_map[conn->client_fd] = conn;
                    }
                }
            } else if (conn->client_in_epoll) {
                epoll_ctl(w->epfd, EPOLL_CTL_DEL, conn->client_fd, nullptr);
                conn->client_in_epoll = false;
                conn->client_ev_mask = 0;
                w->fd_map.erase(conn->client_fd);
            }
        }
        if (conn->vm_rd_open || conn->vm_wr_open) {
            uint32_t ev_mask = EPOLLERR | EPOLLHUP;
            bool has_interest = false;
            if (conn->vm_rd_open) {
                ev_mask |= EPOLLRDHUP;
                if (conn->vm_want_in) {
                    ev_mask |= EPOLLIN;
                    has_interest = true;
                }
            }
            if (conn->vm_wr_open && conn->vm_want_out) {
                ev_mask |= EPOLLOUT;
                has_interest = true;
            }
            if (has_interest) {
                if (!conn->vm_in_epoll || conn->vm_ev_mask != ev_mask) {
                    epoll_event ev{};
                    ev.events = ev_mask;
                    ev.data.u64 = pack_ep_tag(EP_KIND_VM, conn->vm_fd);
                    int op = conn->vm_in_epoll ? EPOLL_CTL_MOD : EPOLL_CTL_ADD;
                    if (epoll_ctl(w->epfd, op, conn->vm_fd, &ev) == 0) {
                        conn->vm_in_epoll = true;
                        conn->vm_ev_mask = ev_mask;
                        w->fd_map[conn->vm_fd] = conn;
                    }
                }
            } else if (conn->vm_in_epoll) {
                epoll_ctl(w->epfd, EPOLL_CTL_DEL, conn->vm_fd, nullptr);
                conn->vm_in_epoll = false;
                conn->vm_ev_mask = 0;
                w->fd_map.erase(conn->vm_fd);
            }
        }
    }

    void close_conn(EpollWorker* w, const std::shared_ptr<ConnState>& conn) {
        if (conn->client_in_epoll && conn->client_fd >= 0) {
            epoll_ctl(w->epfd, EPOLL_CTL_DEL, conn->client_fd, nullptr);
            conn->client_in_epoll = false;
            conn->client_ev_mask = 0;
        }
        if (conn->vm_in_epoll && conn->vm_fd >= 0) {
            epoll_ctl(w->epfd, EPOLL_CTL_DEL, conn->vm_fd, nullptr);
            conn->vm_in_epoll = false;
            conn->vm_ev_mask = 0;
        }
        if (conn->client_fd >= 0) w->fd_map.erase(conn->client_fd);
        if (conn->vm_fd >= 0) w->fd_map.erase(conn->vm_fd);
        conn->client_rd_open = false;
        conn->client_wr_open = false;
        conn->vm_rd_open = false;
        conn->vm_wr_open = false;
    }

    bool flush_buffer(
        int dst_fd,
        std::vector<char>& buf,
        size_t& off,
        bool& dst_wr_open,
        bool& want_out,
        bool& shutdown_wr_pending
    ) {
        while (off < buf.size()) {
            ssize_t s = send(dst_fd, buf.data() + off, buf.size() - off, MSG_NOSIGNAL);
            if (s > 0) {
                off += static_cast<size_t>(s);
                continue;
            }
            if (s < 0 && errno == EINTR) continue;
            if (s < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
                want_out = true;
                return true;
            }
            dst_wr_open = false;
            return false;
        }
        buf.clear();
        off = 0;
        want_out = false;
        if (shutdown_wr_pending && dst_fd >= 0) {
            shutdown(dst_fd, SHUT_WR);
            shutdown_wr_pending = false;
            dst_wr_open = false;
        }
        return true;
    }

    // Handles epoll read/write/half-close events for both client and VM sockets.
    void handle_conn_event(EpollWorker* w, int fd, uint32_t kind, uint32_t events) {
        auto it = w->fd_map.find(fd);
        if (it == w->fd_map.end()) return;
        std::shared_ptr<ConnState> conn = it->second;

        if (conn->phase == ConnState::Phase::CONNECTING && kind == EP_KIND_VM) {
            int err = 0;
            socklen_t len = sizeof(err);
            if (getsockopt(conn->vm_fd, SOL_SOCKET, SO_ERROR, &err, &len) != 0 || err != 0 || (events & EPOLLERR)) {
                close_conn(w, conn);
                return;
            }
            conn->phase = ConnState::Phase::RELAYING;
            conn->vm_want_out = false;
            conn->last_activity_ms = now_steady_ms();
            arm_relay_events(w, conn);
            return;
        }

        const bool is_client = (kind == EP_KIND_CLIENT);
        int64_t now_ms = now_steady_ms();
        int64_t now_s = now_epoch_sec();

        if (events & EPOLLERR) {
            close_conn(w, conn);
            return;
        }

        if (events & (EPOLLIN | EPOLLRDHUP | EPOLLHUP)) {
            char tmp[RELAY_BUF_CHUNK];
            auto& dst_buf = is_client ? conn->c2v_buf : conn->v2c_buf;
            size_t& dst_off = is_client ? conn->c2v_off : conn->v2c_off;
            int dst_fd = is_client ? conn->vm_fd : conn->client_fd;
            bool& src_rd_open = is_client ? conn->client_rd_open : conn->vm_rd_open;
            bool& src_want_in = is_client ? conn->client_want_in : conn->vm_want_in;
            bool& dst_wr_open = is_client ? conn->vm_wr_open : conn->client_wr_open;
            bool& dst_want_out = is_client ? conn->vm_want_out : conn->client_want_out;
            bool& dst_sh_wr = is_client ? conn->shutdown_vm_wr_pending : conn->shutdown_client_wr_pending;

            while (src_rd_open) {
                ssize_t n = recv(fd, tmp, sizeof(tmp), 0);
                if (n > 0) {
                    conn->last_activity_ms = now_ms;
                    if (now_s > conn->last_touch_sec) {
                        touch_vm_activity(conn->vm_id);
                        conn->last_touch_sec = now_s;
                    }
                    if (dst_wr_open) {
                        dst_buf.insert(dst_buf.end(), tmp, tmp + n);
                        flush_buffer(dst_fd, dst_buf, dst_off, dst_wr_open, dst_want_out, dst_sh_wr);
                        if (dst_buf.size() - dst_off >= RELAY_BUF_CHUNK * 4) {
                            src_want_in = false;
                            break;
                        }
                    }
                } else if (n == 0) {
                    src_rd_open = false;
                    src_want_in = false;
                    if (dst_off < dst_buf.size()) {
                        dst_sh_wr = true;
                    } else if (dst_fd >= 0 && dst_wr_open) {
                        shutdown(dst_fd, SHUT_WR);
                        dst_wr_open = false;
                    }
                    break;
                } else {
                    if (errno == EINTR) continue;
                    if (errno == EAGAIN || errno == EWOULDBLOCK) break;
                    src_rd_open = false;
                    src_want_in = false;
                    dst_wr_open = false;
                    break;
                }
            }
        }

        if (events & EPOLLOUT) {
            if (is_client && conn->client_wr_open) {
                flush_buffer(conn->client_fd, conn->v2c_buf, conn->v2c_off, conn->client_wr_open, conn->client_want_out, conn->shutdown_client_wr_pending);
                if (conn->v2c_buf.empty() && conn->vm_rd_open) conn->vm_want_in = true;
            } else if (!is_client && conn->vm_wr_open) {
                flush_buffer(conn->vm_fd, conn->c2v_buf, conn->c2v_off, conn->vm_wr_open, conn->vm_want_out, conn->shutdown_vm_wr_pending);
                if (conn->c2v_buf.empty() && conn->client_rd_open) conn->client_want_in = true;
            }
            conn->last_activity_ms = now_ms;
        }

        // Prevent level-triggered EPOLLHUP busy-loops once a peer has fully hung up.
        if (events & EPOLLHUP) {
            if (is_client) {
                conn->client_rd_open = false;
                conn->client_wr_open = false;
                conn->client_want_in = false;
                conn->client_want_out = false;
            } else {
                conn->vm_rd_open = false;
                conn->vm_wr_open = false;
                conn->vm_want_in = false;
                conn->vm_want_out = false;
            }
        }

        if (!conn->client_rd_open && !conn->client_wr_open && conn->client_in_epoll) {
            epoll_ctl(w->epfd, EPOLL_CTL_DEL, conn->client_fd, nullptr);
            conn->client_in_epoll = false;
            conn->client_ev_mask = 0;
            w->fd_map.erase(conn->client_fd);
        }
        if (!conn->vm_rd_open && !conn->vm_wr_open && conn->vm_in_epoll) {
            epoll_ctl(w->epfd, EPOLL_CTL_DEL, conn->vm_fd, nullptr);
            conn->vm_in_epoll = false;
            conn->vm_ev_mask = 0;
            w->fd_map.erase(conn->vm_fd);
        }

        if (!conn->client_rd_open && !conn->client_wr_open && !conn->vm_rd_open && !conn->vm_wr_open) {
            close_conn(w, conn);
            return;
        }
        arm_relay_events(w, conn);
    }

    // Main event loop for one epoll worker: dispatches accept, relay, ready-queue, and idle-timeout events.
    void worker_loop(EpollWorker* w) {
        constexpr int MAX_EVENTS = 128;
        epoll_event events[MAX_EVENTS];

        while (true) {
            int nfds = epoll_wait(w->epfd, events, MAX_EVENTS, 1000);
            if (nfds < 0) {
                if (errno == EINTR) continue;
                break;
            }

            for (int i = 0; i < nfds; ++i) {
                auto [kind, fd] = unpack_ep_tag(events[i].data.u64);
                if (kind == EP_KIND_WAKE_EFD) {
                    uint64_t val = 0;
                    while (read(w->wake_efd, &val, sizeof(val)) > 0) {}
                    std::vector<std::shared_ptr<ConnState>> batch;
                    {
                        std::lock_guard<std::mutex> lk(w->q_mtx);
                        batch.swap(w->ready_queue);
                    }
                    for (auto& conn : batch) {
                        attach_conn(w, conn);
                    }
                } else if (kind == EP_KIND_LISTENER) {
                    accept_on_listener(w, fd);
                } else if (kind == EP_KIND_CLIENT || kind == EP_KIND_VM) {
                    handle_conn_event(w, fd, kind, events[i].events);
                }
            }

            // Reap idle relay connections after RELAY_IDLE_MS (deduplicated per ConnState)
            int64_t now_ms = now_steady_ms();
            std::vector<std::shared_ptr<ConnState>> expired;
            for (const auto& kv : w->fd_map) {
                if (kv.first == kv.second->vm_fd && kv.second->client_in_epoll) continue;
                if (now_ms - kv.second->last_activity_ms > RELAY_IDLE_MS) {
                    expired.push_back(kv.second);
                }
            }
            for (const auto& c : expired) {
                close_conn(w, c);
            }
        }
    }
};

} // namespace detail

inline bool is_ghost_proxy_running(const std::string& key) {
    std::lock_guard<std::mutex> lock(proxy_registry_mutex);
    return active_proxies.find(key) != active_proxies.end();
}

inline void stop_ghost_proxy(const std::string& key) {
    int fd = -1;
    {
        std::lock_guard<std::mutex> lock(proxy_registry_mutex);
        auto it = active_proxies.find(key);
        if (it != active_proxies.end()) {
            fd = it->second;
            active_proxies.erase(it);
        }
    }
    if (fd >= 0) {
        detail::EpollProxyEngine::instance().unregister_listener(fd);
        shutdown(fd, SHUT_RDWR);
        close(fd);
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

// Spawns a Unix Domain Socket Ghost Proxy (backed by epoll + EPOLLEXCLUSIVE + single-flight wake)
inline void run_ghost_proxy(const std::string& uds_path, std::string vm_ip, int vm_port, int vm_id, WakeCallback wake_fn, StatusCallback status_fn, int slot_id = -1) {
    int server_fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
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

    if (slot_id >= 0) {
        std::string legacy_sock = "/tmp/cryo_vm_" + std::to_string(slot_id) + "_" + std::to_string(vm_port) + ".sock";
        unlink(legacy_sock.c_str());
        symlink(uds_path.c_str(), legacy_sock.c_str());
    }

    listen(server_fd, SOMAXCONN);

    auto ctx = std::make_shared<detail::ListenerCtx>();
    ctx->server_fd = server_fd;
    ctx->key = uds_path;
    ctx->vm_ip = std::move(vm_ip);
    ctx->vm_port = vm_port;
    ctx->vm_id = vm_id;
    ctx->wake_fn = std::move(wake_fn);
    ctx->status_fn = std::move(status_fn);

    {
        std::lock_guard<std::mutex> lock(proxy_registry_mutex);
        active_proxies[uds_path] = server_fd;
    }
    detail::EpollProxyEngine::instance().register_listener(ctx);
    std::cout << "[+] Ghost Proxy (UDS/epoll) listening on " << uds_path << " -> " << ctx->vm_ip << ":" << vm_port << "\n";

    std::unique_lock<std::mutex> lk(ctx->stop_mtx);
    ctx->stop_cv.wait(lk, [&ctx]() { return ctx->stopped.load(std::memory_order_acquire); });
}

// Spawns a native TCP Host Port Ghost Proxy (backed by epoll + EPOLLEXCLUSIVE + single-flight wake)
inline void run_ghost_proxy_tcp(int host_port, std::string vm_ip, int vm_port, int vm_id, WakeCallback wake_fn, StatusCallback status_fn) {
    int server_fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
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

    listen(server_fd, SOMAXCONN);
    std::string key = "tcp:" + std::to_string(host_port);

    auto ctx = std::make_shared<detail::ListenerCtx>();
    ctx->server_fd = server_fd;
    ctx->key = key;
    ctx->vm_ip = std::move(vm_ip);
    ctx->vm_port = vm_port;
    ctx->vm_id = vm_id;
    ctx->wake_fn = std::move(wake_fn);
    ctx->status_fn = std::move(status_fn);

    {
        std::lock_guard<std::mutex> lock(proxy_registry_mutex);
        active_proxies[key] = server_fd;
    }
    detail::EpollProxyEngine::instance().register_listener(ctx);
    std::cout << "[+] Ghost Proxy (TCP/epoll) listening on 0.0.0.0:" << host_port << " -> " << ctx->vm_ip << ":" << vm_port << "\n";

    std::unique_lock<std::mutex> lk(ctx->stop_mtx);
    ctx->stop_cv.wait(lk, [&ctx]() { return ctx->stopped.load(std::memory_order_acquire); });
}