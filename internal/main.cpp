// internal/main.cpp
// Entrypoint for the CryoSpawn C++17 Firecracker orchestrator daemon.
// Loads config, reconciles VM state via VMManager, registers HTTP routes, and starts the REST server.
#include <iostream>
#include <filesystem>
#include <thread>
#include <csignal>
#include <sys/resource.h>
#include "server.hpp"

static httplib::Server* global_svr = nullptr;

// Handles SIGINT/SIGTERM to stop the HTTP server cleanly without killing child Firecracker VMs.
void signal_handler(int sig) {
    std::cout << "\n[*] CryoSpawn Daemon stopping (Signal " << sig << ")...\n";
    if (global_svr) {
        global_svr->stop();
    }
}

// Parses CLI flags (--kernel, --rootfs, --host, --port), initializes VMManager, and starts listening.
int main(int argc, char* argv[]) {
    // Ignore SIGPIPE to prevent unexpected client disconnects from terminating the daemon
    signal(SIGPIPE, SIG_IGN);
    signal(SIGINT, signal_handler);
    signal(SIGTERM, signal_handler);

    // Raise open file descriptor limit flexibly per host (override with CRYOSPAWN_MAX_NOFILE; 0 leaves host default).
    struct rlimit rl{};
    if (getrlimit(RLIMIT_NOFILE, &rl) == 0) {
        rlim_t target = 65536;
        if (const char* env_nofile = std::getenv("CRYOSPAWN_MAX_NOFILE")) {
            try {
                long long parsed = std::stoll(env_nofile);
                target = (parsed <= 0) ? 0 : static_cast<rlim_t>(parsed);
            } catch (...) {}
        }
        if (target > 0 && rl.rlim_cur < target && rl.rlim_cur < rl.rlim_max) {
            rl.rlim_cur = (rl.rlim_max < target) ? rl.rlim_max : target;
            setrlimit(RLIMIT_NOFILE, &rl);
        }
    }

    std::string KERNEL_PATH = config::get_kernel_path();
    std::string ROOTFS_PATH = config::get_rootfs_path();
    std::string BACKEND_HOST = config::get_backend_host();
    int BACKEND_PORT = config::get_backend_port();

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--kernel" && i + 1 < argc) KERNEL_PATH = argv[++i];
        else if (arg == "--rootfs" && i + 1 < argc) ROOTFS_PATH = argv[++i];
        else if (arg == "--host" && i + 1 < argc) BACKEND_HOST = argv[++i];
        else if (arg == "--port" && i + 1 < argc) {
            try { BACKEND_PORT = std::stoi(argv[++i]); } catch (...) {}
        }
    }

    std::cout << "[*] CryoSpawn Daemon Configuration:\n"
              << "    Kernel:  " << KERNEL_PATH << "\n"
              << "    RootFS:  " << ROOTFS_PATH << "\n"
              << "    BaseDir: " << config::BASE_PATH << "\n"
              << "    DB Path: " << config::get_db_path() << "\n"
              << "    Listen:  " << BACKEND_HOST << ":" << BACKEND_PORT << "\n";

    VMManager manager;
    httplib::Server svr;
    svr.new_task_queue = [] { return new httplib::ThreadPool(32); };
    global_svr = &svr;

    register_routes(svr, manager, KERNEL_PATH, ROOTFS_PATH);

    std::cout << "[*] CryoSpawn Daemon (C++) pure REST API running on " << BACKEND_HOST << ":" << BACKEND_PORT << "\n";
    svr.listen(BACKEND_HOST, BACKEND_PORT);
    return 0;
}
