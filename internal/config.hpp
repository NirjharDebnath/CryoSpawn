// internal/config.hpp
// Configuration, path resolution, .env loading, and crypto helpers for the C++ daemon.
// Used by main.cpp, orchestrator.hpp, database.hpp, and server.hpp.
#pragma once
#include <string>
#include <filesystem>
#include <unistd.h>
#include <limits.h>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <random>
#include <sstream>
#include <sys/stat.h>

namespace config {
    // Dynamically resolves the absolute path to the CryoSpawn project root.
    // It finds the location of the `cryospawn` binary being executed and 
    // sets the base path accordingly, regardless of where you run it from!
    inline std::string get_base_path() {
        const char* env_base = std::getenv("CRYOSPAWN_BASE_PATH");
        if (env_base && std::strlen(env_base) > 0) {
            return std::string(env_base);
        }

        char result[PATH_MAX];
        ssize_t count = readlink("/proc/self/exe", result, PATH_MAX);
        if (count == -1) return ".";
        
        std::filesystem::path exe_path(std::string(result, count));
        std::filesystem::path dir = exe_path.parent_path();
        
        // If the user compiled the binary inside `internal/`, the project root is one level up.
        if (dir.filename() == "internal") {
            return dir.parent_path().string();
        }
        
        // Otherwise, assume the binary is in the project root.
        return dir.string();
    }
    
    inline const std::string BASE_PATH = get_base_path();

    // Reads a single-line active image name from `.active_kernel` or `.active_rootfs`,
    // ignoring unsafe path characters. Used by get_kernel_path() and get_rootfs_path().
    inline std::string read_active_marker(const std::string& dir, const std::string& marker_name) {
        std::ifstream f(dir + "/" + marker_name);
        if (!f.is_open()) return "";
        std::string name;
        std::getline(f, name);
        while (!name.empty() && (name.back() == '\r' || name.back() == '\n' || name.back() == ' ' || name.back() == '\t')) {
            name.pop_back();
        }
        if (name.empty() || name.find('/') != std::string::npos || name.find('\\') != std::string::npos || name.find("..") != std::string::npos) {
            return "";
        }
        std::string candidate = dir + "/" + name;
        if (std::filesystem::is_regular_file(candidate)) {
            return candidate;
        }
        return "";
    }

    // Returns the kernel image path (env override -> active marker -> default). Used by main.cpp.
    inline std::string get_kernel_path() {
        const char* env = std::getenv("CRYOSPAWN_KERNEL_PATH");
        if (env && std::strlen(env) > 0) return std::string(env);
        std::string active = read_active_marker(BASE_PATH + "/vmlinux", ".active_kernel");
        if (!active.empty()) return active;
        return BASE_PATH + "/vmlinux/ubuntu-vmlinux.bin";
    }

    // Returns the base rootfs image path (env override -> active marker -> default). Used by main.cpp.
    inline std::string get_rootfs_path() {
        const char* env = std::getenv("CRYOSPAWN_ROOTFS_PATH");
        if (env && std::strlen(env) > 0) return std::string(env);
        std::string active = read_active_marker(BASE_PATH + "/rootfs", ".active_rootfs");
        if (!active.empty()) return active;
        return BASE_PATH + "/rootfs/ubuntu-rootfs.ext4";
    }

    // Returns the SQLite database file path. Used by database.hpp and main.cpp.
    inline std::string get_db_path() {
        const char* env = std::getenv("CRYOSPAWN_DB_PATH");
        if (env && std::strlen(env) > 0) return std::string(env);
        return BASE_PATH + "/cryospawn.db";
    }

    // Returns the HTTP port the C++ daemon listens on (default 9090). Used by main.cpp.
    inline int get_backend_port() {
        const char* env = std::getenv("CRYOSPAWN_BACKEND_PORT");
        if (env && std::strlen(env) > 0) {
            try { return std::stoi(env); } catch (...) {}
        }
        return 9090;
    }

    // Returns the bind IP for the C++ daemon (default 127.0.0.1). Used by main.cpp.
    inline std::string get_backend_host() {
        const char* env = std::getenv("CRYOSPAWN_BACKEND_HOST");
        if (env && std::strlen(env) > 0) {
            return std::string(env);
        }
        return "127.0.0.1";
    }

    // Sets file permissions and matches the project directory's group so non-root services can read/write.
    inline void apply_project_group_perms(const std::string& file_path, mode_t mode) {
        if (geteuid() == 0) {
            struct stat st{};
            if (stat(BASE_PATH.c_str(), &st) == 0) {
                if (chown(file_path.c_str(), static_cast<uid_t>(-1), st.st_gid) != 0) {}
            }
        }
        chmod(file_path.c_str(), mode);
    }

    // Loads key=value pairs from `.env` into process environment without overwriting existing vars.
    inline void load_dotenv() {
        std::ifstream f(BASE_PATH + "/.env");
        if (!f.is_open()) return;
        std::string line;
        while (std::getline(f, line)) {
            size_t start = line.find_first_not_of(" \t\r\n");
            if (start == std::string::npos || line[start] == '#') continue;
            size_t eq = line.find('=', start);
            if (eq == std::string::npos) continue;
            std::string key = line.substr(start, eq - start);
            while (!key.empty() && (key.back() == ' ' || key.back() == '\t')) key.pop_back();
            std::string val = line.substr(eq + 1);
            while (!val.empty() && (val.back() == '\r' || val.back() == '\n' || val.back() == ' ' || val.back() == '\t')) val.pop_back();
            size_t vs = val.find_first_not_of(" \t");
            if (vs != std::string::npos) val = val.substr(vs);
            if (val.size() >= 2 && ((val.front() == '"' && val.back() == '"') || (val.front() == '\'' && val.back() == '\''))) {
                val = val.substr(1, val.size() - 2);
            }
            if (!key.empty()) setenv(key.c_str(), val.c_str(), 0);
        }
    }

    // Generates a random hex string of `bytes` length. Used by get_internal_secret().
    inline std::string generate_hex_secret(size_t bytes = 32) {
        static constexpr char hex[] = "0123456789abcdef";
        std::random_device rd;
        std::string out;
        out.reserve(bytes * 2);
        for (size_t i = 0; i < bytes; ++i) {
            unsigned int b = rd() & 0xFF;
            out.push_back(hex[(b >> 4) & 0xF]);
            out.push_back(hex[b & 0xF]);
        }
        return out;
    }

    // Returns the shared internal API secret, generating and saving it to `.env` if missing.
    // Used by server.hpp to authenticate requests from the frontend and admin panel.
    inline std::string get_internal_secret() {
        load_dotenv();
        const char* env = std::getenv("CRYOSPAWN_INTERNAL_SECRET");
        if (env && std::strlen(env) > 0) return std::string(env);

        std::string sec = generate_hex_secret(32);
        std::string env_path = BASE_PATH + "/.env";
        std::ofstream out(env_path, std::ios::app);
        if (out.is_open()) {
            out << "CRYOSPAWN_INTERNAL_SECRET=" << sec << "\n";
            out.close();
            apply_project_group_perms(env_path, 0640);
        }
        setenv("CRYOSPAWN_INTERNAL_SECRET", sec.c_str(), 1);
        return sec;
    }

    // Computes a lowercase SHA-256 hex digest of `input`. Used for token/secret hashing.
    inline std::string sha256_hex(const std::string& input) {
        static constexpr uint32_t K[64] = {
            0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
            0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
            0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
            0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
            0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
            0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
            0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
            0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
        };
        auto rotr = [](uint32_t x, uint32_t n) { return (x >> n) | (x << (32 - n)); };
        uint32_t H[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
        std::vector<uint8_t> msg(input.begin(), input.end());
        uint64_t bit_len = static_cast<uint64_t>(msg.size()) * 8;
        msg.push_back(0x80);
        while ((msg.size() % 64) != 56) msg.push_back(0x00);
        for (int i = 7; i >= 0; --i) msg.push_back(static_cast<uint8_t>((bit_len >> (i * 8)) & 0xFF));

        for (size_t off = 0; off < msg.size(); off += 64) {
            uint32_t w[64]{};
            for (int i = 0; i < 16; ++i) {
                w[i] = (uint32_t(msg[off + i * 4]) << 24) | (uint32_t(msg[off + i * 4 + 1]) << 16) |
                       (uint32_t(msg[off + i * 4 + 2]) << 8) | uint32_t(msg[off + i * 4 + 3]);
            }
            for (int i = 16; i < 64; ++i) {
                uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
                uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
                w[i] = w[i - 16] + s0 + w[i - 7] + s1;
            }
            uint32_t a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
            for (int i = 0; i < 64; ++i) {
                uint32_t S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
                uint32_t ch = (e & f) ^ ((~e) & g);
                uint32_t temp1 = h + S1 + ch + K[i] + w[i];
                uint32_t S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
                uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
                uint32_t temp2 = S0 + maj;
                h = g; g = f; f = e; e = d + temp1; d = c; c = b; b = a; a = temp1 + temp2;
            }
            H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
        }
        static constexpr char hex[] = "0123456789abcdef";
        std::string out;
        out.reserve(64);
        for (int i = 0; i < 8; ++i) {
            for (int j = 7; j >= 0; --j) out.push_back(hex[(H[i] >> (j * 4)) & 0xF]);
        }
        return out;
    }
}

