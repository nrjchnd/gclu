#include "gclu_resolver.h"
#include "json.hpp"

#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <unordered_map>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netdb.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#endif

namespace {

std::string url_encode(const std::string &s) {
    std::string out;
    for (unsigned char c : s) {
        if (std::isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
            out.push_back(static_cast<char>(c));
        } else {
            char buf[4];
            std::snprintf(buf, sizeof(buf), "%%%02X", c);
            out.append(buf);
        }
    }
    return out;
}

std::string replace_var(std::string s, const std::string &key, const std::string &val) {
    std::string ph = "{" + key + "}";
    size_t pos = 0;
    while ((pos = s.find(ph, pos)) != std::string::npos) {
        s.replace(pos, ph.size(), val);
        pos += val.size();
    }
    return s;
}

bool http_get_raw(const std::string &url, int timeout_ms, std::string &out_body) {
    std::string u = url;
    if (u.rfind("https://", 0) == 0) {
        /* Plain POSIX/WinSock fallback; production HTTPS uses libcurl / TLS proxy */
        return false;
    }
    if (u.rfind("http://", 0) == 0) u = u.substr(7);
    auto slash = u.find('/');
    std::string hostport = (slash == std::string::npos) ? u : u.substr(0, slash);
    std::string path = (slash == std::string::npos) ? "/" : u.substr(slash);
    auto colon = hostport.find(':');
    std::string host = (colon == std::string::npos) ? hostport : hostport.substr(0, colon);
    std::string port = (colon == std::string::npos) ? "80" : hostport.substr(colon + 1);

    struct addrinfo hints{}, *ai = nullptr;
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host.c_str(), port.c_str(), &hints, &ai) != 0 || !ai) return false;

    std::string resp;
    int tmo = timeout_ms > 0 ? timeout_ms : 2000;
#if defined(_WIN32)
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) == 0) {
        SOCKET fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
        if (fd != INVALID_SOCKET) {
            DWORD tv = static_cast<DWORD>(tmo);
            setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char *>(&tv), sizeof(tv));
            if (connect(fd, ai->ai_addr, static_cast<int>(ai->ai_addrlen)) == 0) {
                std::ostringstream req;
                req << "GET " << path << " HTTP/1.1\r\nHost: " << hostport << "\r\nConnection: close\r\n\r\n";
                std::string r = req.str();
                send(fd, r.data(), static_cast<int>(r.size()), 0);
                char buf[4096];
                int n;
                while ((n = recv(fd, buf, sizeof(buf), 0)) > 0) resp.append(buf, static_cast<size_t>(n));
            }
            closesocket(fd);
        }
        WSACleanup();
    }
#else
    int fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
    if (fd >= 0) {
        struct timeval tv{ static_cast<time_t>(tmo / 1000), static_cast<suseconds_t>((tmo % 1000) * 1000) };
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        if (connect(fd, ai->ai_addr, ai->ai_addrlen) == 0) {
            std::ostringstream req;
            req << "GET " << path << " HTTP/1.1\r\nHost: " << hostport << "\r\nConnection: close\r\n\r\n";
            std::string r = req.str();
            send(fd, r.data(), r.size(), 0);
            char buf[4096];
            ssize_t n;
            while ((n = recv(fd, buf, sizeof(buf), 0)) > 0) resp.append(buf, static_cast<size_t>(n));
        }
        close(fd);
    }
#endif
    freeaddrinfo(ai);

    auto sep = resp.find("\r\n\r\n");
    if (sep == std::string::npos) return false;
    std::string status_line = resp.substr(0, resp.find("\r\n"));
    if (status_line.find(" 200 ") == std::string::npos && status_line.find(" 2") == std::string::npos) {
        return false;
    }
    out_body = resp.substr(sep + 4);
    if (out_body.size() > 2 * 1024 * 1024) return false;
    return !out_body.empty();
}

bool is_safe_path_component(const char *v) {
    if (!v || v[0] == '\0') return false;
    std::string s(v);
    if (s == "." || s == "..") return false;
    return s.find_first_of("/\\:{}") == std::string::npos;
}

bool validate_graph_identity(const std::string &raw_json, const gclu_call_attrs_t *attrs) {
    gclu::JsonValue gv;
    std::string err;
    if (!gclu::parse_json(raw_json, gv, err) || !gv.is_object()) return false;
    std::string g_tenant = gv.get_string("tenant_id");
    if (g_tenant.empty()) g_tenant = gv.get_string("tenant");
    if (!attrs->tenant || attrs->tenant[0] == '\0' || g_tenant != attrs->tenant) return false;
    if (attrs->graph_id && attrs->graph_id[0] != '\0') {
        if (gv.get_string("graph_id") != attrs->graph_id) return false;
    }
    return true;
}

} // namespace

extern "C" {

GCLU_API int gclu_expand_template(const char *tmpl, const gclu_call_attrs_t *attrs, char *out_buf, size_t out_sz) {
    if (!tmpl || !attrs || !out_buf || out_sz == 0) return -1;
    std::string res(tmpl);
    bool is_url = (res.rfind("http://", 0) == 0 || res.rfind("https://", 0) == 0);
    auto enc = [is_url](const char *v, bool *ok) -> std::string {
        std::string s = v ? v : "";
        if (is_url) return url_encode(s);
        if (!s.empty() && !is_safe_path_component(s.c_str())) {
            *ok = false;
        }
        return s;
    };
    bool safe = true;
    auto sub = [&](const std::string &key, const char *val) {
        std::string ph = "{" + key + "}";
        if (res.find(ph) != std::string::npos) {
            res = replace_var(res, key, enc(val, &safe));
        }
    };
    sub("did", attrs->did);
    sub("ani", attrs->ani);
    sub("tenant", attrs->tenant);
    sub("graph", attrs->graph_id);
    sub("call_id", attrs->call_id);
    for (size_t i = 0; i < attrs->header_count; ++i) {
        if (attrs->header_keys && attrs->header_keys[i]) {
            sub(std::string("header.") + attrs->header_keys[i],
                attrs->header_vals ? attrs->header_vals[i] : "");
        }
    }
    if (!safe || res.find('{') != std::string::npos || res.find('}') != std::string::npos) {
        return -1;
    }
    if (res.size() >= out_sz) return -1;
    std::memcpy(out_buf, res.c_str(), res.size() + 1);
    return 0;
}

GCLU_API int gclu_resolve_and_load_graph(gclu_engine_t *engine, const gclu_resolver_config_t *cfg, const gclu_call_attrs_t *attrs) {
    if (!engine || !cfg || !attrs || !attrs->tenant || attrs->tenant[0] == '\0') return -1;

    if (cfg->source_kind == GCLU_SOURCE_FILE) {
        if (!cfg->config_file_path) return -1;
        std::ifstream ifs(cfg->config_file_path, std::ios::binary);
        if (!ifs) return -1;
        std::ostringstream ss;
        ss << ifs.rdbuf();
        gclu::JsonValue root;
        std::string err;
        if (!gclu::parse_json(ss.str(), root, err) || !root.is_object()) return -1;

        /* Flat-file JSON supports "routes" keyed by did, tenant, or "default" */
        std::string graph_path;
        if (const auto *routes = root.get("routes"); routes && routes->is_object()) {
            if (attrs->did && !routes->get_string(attrs->did).empty()) graph_path = routes->get_string(attrs->did);
            else if (attrs->tenant && !routes->get_string(attrs->tenant).empty()) graph_path = routes->get_string(attrs->tenant);
            else graph_path = routes->get_string("default");
        } else {
            graph_path = root.get_string("graph_path");
        }
        if (graph_path.empty()) return -1;
        char expanded[1024];
        if (gclu_expand_template(graph_path.c_str(), attrs, expanded, sizeof(expanded)) != 0) return -1;
        std::ifstream gfs(expanded, std::ios::binary);
        if (!gfs) return -1;
        std::ostringstream gss;
        gss << gfs.rdbuf();
        std::string raw_graph = gss.str();
        if (!validate_graph_identity(raw_graph, attrs)) return -1;
        return gclu_engine_load_graph_memory(engine, raw_graph.data(), raw_graph.size(), nullptr);
    }

    if (cfg->source_kind == GCLU_SOURCE_DB) {
        if (!cfg->db_lookup) return -1;
        char buf[65536] = {0};
        int is_json = 0;
        if (cfg->db_lookup(cfg->db_ctx, attrs, buf, sizeof(buf), &is_json) != 0) return -1;
        size_t blen = 0;
        while (blen < sizeof(buf) && buf[blen] != '\0') ++blen;
        if (blen == sizeof(buf) || blen == 0) return -1;
        std::string raw_graph;
        if (is_json) {
            raw_graph.assign(buf, blen);
        } else {
            std::ifstream gfs(buf, std::ios::binary);
            if (!gfs) return -1;
            std::ostringstream gss;
            gss << gfs.rdbuf();
            raw_graph = gss.str();
        }
        if (!validate_graph_identity(raw_graph, attrs)) return -1;
        return gclu_engine_load_graph_memory(engine, raw_graph.data(), raw_graph.size(), nullptr);
    }

    if (cfg->source_kind == GCLU_SOURCE_HTTP) {
        if (!cfg->url_template) return -1;
        char url[2048];
        if (gclu_expand_template(cfg->url_template, attrs, url, sizeof(url)) != 0) return -1;
        std::string body;
        if (!http_get_raw(url, cfg->http_timeout_ms, body)) return -1;
        if (!validate_graph_identity(body, attrs)) return -1;
        return gclu_engine_load_graph_memory(engine, body.data(), body.size(), nullptr);
    }

    return -1;
}

} // extern "C"
