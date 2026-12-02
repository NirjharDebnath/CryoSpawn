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

    inline std::string get_kernel_path() {
        const char* env = std::getenv("CRYOSPAWN_KERNEL_PATH");
        if (env && std::strlen(env) > 0) return std::string(env);
        return BASE_PATH + "/vmlinux/ubuntu-vmlinux.bin";
    }

    inline std::string get_rootfs_path() {
        const char* env = std::getenv("CRYOSPAWN_ROOTFS_PATH");
        if (env && std::strlen(env) > 0) return std::string(env);
        return BASE_PATH + "/rootfs/ubuntu-rootfs.ext4";
    }

    inline std::string get_db_path() {
        const char* env = std::getenv("CRYOSPAWN_DB_PATH");
        if (env && std::strlen(env) > 0) return std::string(env);
        return BASE_PATH + "/cryospawn.db";
    }

    inline int get_backend_port() {
        const char* env = std::getenv("CRYOSPAWN_BACKEND_PORT");
        if (env && std::strlen(env) > 0) {
            try { return std::stoi(env); } catch (...) {}
        }
        return 9090;
    }

    inline void apply_project_group_perms(const std::string& file_path, mode_t mode) {
        if (geteuid() == 0) {
            struct stat st{};
            if (stat(BASE_PATH.c_str(), &st) == 0) {
                if (chown(file_path.c_str(), static_cast<uid_t>(-1), st.st_gid) != 0) {}
            }
        }
        chmod(file_path.c_str(), mode);
    }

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
}

