#include "App.h"
#include "gclu_core.h"

#include <arpa/inet.h>
#include <curl/curl.h>
#include <sys/stat.h>

#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>

namespace {

std::atomic<uint64_t> m_conn_total{0};
std::atomic<int64_t>  m_conn_active{0};
std::atomic<uint64_t> m_auth_rejected{0};
std::atomic<uint64_t> m_frames_rx{0};
std::atomic<uint64_t> m_frames_tx{0};
std::atomic<uint64_t> m_backpressure_drops{0};
std::atomic<uint64_t> m_jepa_fallback{0};
std::atomic<uint64_t> m_turns_total{0};
std::atomic<uint64_t> m_barge_in_flushes{0};

std::atomic<uint64_t> m_lat_le_10{0};
std::atomic<uint64_t> m_lat_le_100{0};
std::atomic<uint64_t> m_lat_le_500{0};
std::atomic<uint64_t> m_lat_le_1000{0};
std::atomic<uint64_t> m_lat_le_10000{0};
std::atomic<uint64_t> m_lat_le_50000{0};
std::atomic<uint64_t> m_lat_inf{0};
std::atomic<uint64_t> m_lat_us_sum{0};

struct Config {
    std::string graph_path;
    std::string jepa_endpoint;
    uint32_t jepa_timeout_ms = 0;
    std::string action_mode;
    std::string auth_token;
    std::string bound_tenant;
    std::string tls_cert;
    std::string tls_key;
    std::string media_dir = "/tmp/gclu_ws_media";
    int port = 0;
    unsigned int max_buffered_bytes = 65536;
};

Config g_cfg;
gclu_engine_t *g_engine = nullptr;

struct PerSocketData {
    std::string authorized_tenant;
    gclu_session_t *session = nullptr;
    FILE *media_fp = nullptr;
    bool media_capture = false;
};

std::string json_escape(std::string_view s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (char c : s) {
        if (c == '"') out += "\\\"";
        else if (c == '\\') out += "\\\\";
        else if (c == '\n') out += "\\n";
        else if (c == '\r') out += "\\r";
        else out += c;
    }
    return out;
}

std::string json_get_str(std::string_view json, std::string_view key) {
    std::string pat = "\"" + std::string(key) + "\"";
    auto pos = json.find(pat);
    if (pos == std::string_view::npos) return "";
    pos = json.find(':', pos + pat.size());
    if (pos == std::string_view::npos) return "";
    pos = json.find('"', pos + 1);
    if (pos == std::string_view::npos) return "";
    size_t end = pos + 1;
    while (end < json.size() && json[end] != '"') {
        if (json[end] == '\\' && end + 1 < json.size()) end += 2;
        else ++end;
    }
    return std::string(json.substr(pos + 1, end - pos - 1));
}

void record_turn_latency(uint64_t us, int used_jepa) {
    m_turns_total.fetch_add(1);
    if (used_jepa) m_jepa_fallback.fetch_add(1);
    m_lat_us_sum.fetch_add(us);
    if (us <= 10) m_lat_le_10.fetch_add(1);
    if (us <= 100) m_lat_le_100.fetch_add(1);
    if (us <= 500) m_lat_le_500.fetch_add(1);
    if (us <= 1000) m_lat_le_1000.fetch_add(1);
    if (us <= 10000) m_lat_le_10000.fetch_add(1);
    if (us <= 50000) m_lat_le_50000.fetch_add(1);
    m_lat_inf.fetch_add(1);
}

size_t curl_write_cb(void *ptr, size_t size, size_t nmemb, void *ud) {
    auto *s = static_cast<std::string *>(ud);
    s->append(static_cast<char *>(ptr), size * nmemb);
    return size * nmemb;
}

bool dispatch_http_action(const gclu_action_descriptor_t &desc, std::string &out_json) {
    if (g_cfg.action_mode == "mock") {
        out_json = "{\"booking_ref\":\"WS-1001\",\"status\":\"confirmed\"}";
        return true;
    }
    const char *url = desc.endpoint ? desc.endpoint : "";
    if (!url[0]) return false;
    CURL *curl = curl_easy_init();
    if (!curl) return false;
    out_json.clear();
    struct curl_slist *hdrs = curl_slist_append(nullptr, "Content-Type: application/json");
    curl_easy_setopt(curl, CURLOPT_URL, url);
    curl_easy_setopt(curl, CURLOPT_CUSTOMREQUEST, desc.method ? desc.method : "POST");
    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, hdrs);
    curl_easy_setopt(curl, CURLOPT_POSTFIELDS, desc.payload_json ? desc.payload_json : "{}");
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, static_cast<long>(desc.timeout_ms ? desc.timeout_ms : 2000));
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, curl_write_cb);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &out_json);
    CURLcode rc = curl_easy_perform(curl);
    long code = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &code);
    curl_slist_free_all(hdrs);
    curl_easy_cleanup(curl);
    return rc == CURLE_OK && code >= 200 && code < 300;
}

std::string outcome_name(gclu_outcome_t o) {
    switch (o) {
        case GCLU_OUTCOME_CONTINUE: return "continue";
        case GCLU_OUTCOME_ACTION: return "action";
        case GCLU_OUTCOME_TRANSFER: return "transfer";
        case GCLU_OUTCOME_TERMINAL: return "terminal";
        default: return "error";
    }
}

std::string format_metrics() {
    std::ostringstream oss;
    oss << "# HELP gclu_ws_connections_active Active WebSocket connections\n"
        << "# TYPE gclu_ws_connections_active gauge\n"
        << "gclu_ws_connections_active " << m_conn_active.load() << "\n"
        << "# HELP gclu_ws_connections_total Total WebSocket connections accepted\n"
        << "# TYPE gclu_ws_connections_total counter\n"
        << "gclu_ws_connections_total " << m_conn_total.load() << "\n"
        << "# HELP gclu_ws_auth_rejected_total Rejected WebSocket handshakes or tenant checks\n"
        << "# TYPE gclu_ws_auth_rejected_total counter\n"
        << "gclu_ws_auth_rejected_total " << m_auth_rejected.load() << "\n"
        << "# HELP gclu_ws_frames_rx_total Inbound WebSocket frames\n"
        << "# TYPE gclu_ws_frames_rx_total counter\n"
        << "gclu_ws_frames_rx_total " << m_frames_rx.load() << "\n"
        << "# HELP gclu_ws_frames_tx_total Outbound WebSocket frames\n"
        << "# TYPE gclu_ws_frames_tx_total counter\n"
        << "gclu_ws_frames_tx_total " << m_frames_tx.load() << "\n"
        << "# HELP gclu_ws_backpressure_drops_total Frames dropped due to send buffer backpressure\n"
        << "# TYPE gclu_ws_backpressure_drops_total counter\n"
        << "gclu_ws_backpressure_drops_total " << m_backpressure_drops.load() << "\n"
        << "# HELP gclu_ws_jepa_fallback_total Turns resolved via JEPA fallback\n"
        << "# TYPE gclu_ws_jepa_fallback_total counter\n"
        << "gclu_ws_jepa_fallback_total " << m_jepa_fallback.load() << "\n"
        << "# HELP gclu_ws_barge_in_flushes_total Barge-in flushes emitted\n"
        << "# TYPE gclu_ws_barge_in_flushes_total counter\n"
        << "gclu_ws_barge_in_flushes_total " << m_barge_in_flushes.load() << "\n"
        << "# HELP gclu_ws_turn_latency_us WebSocket GCLU turn latency histogram\n"
        << "# TYPE gclu_ws_turn_latency_us histogram\n"
        << "gclu_ws_turn_latency_us_bucket{le=\"10\"} " << m_lat_le_10.load() << "\n"
        << "gclu_ws_turn_latency_us_bucket{le=\"100\"} " << m_lat_le_100.load() << "\n"
        << "gclu_ws_turn_latency_us_bucket{le=\"500\"} " << m_lat_le_500.load() << "\n"
        << "gclu_ws_turn_latency_us_bucket{le=\"1000\"} " << m_lat_le_1000.load() << "\n"
        << "gclu_ws_turn_latency_us_bucket{le=\"10000\"} " << m_lat_le_10000.load() << "\n"
        << "gclu_ws_turn_latency_us_bucket{le=\"50000\"} " << m_lat_le_50000.load() << "\n"
        << "gclu_ws_turn_latency_us_bucket{le=\"+Inf\"} " << m_lat_inf.load() << "\n"
        << "gclu_ws_turn_latency_us_sum " << m_lat_us_sum.load() << "\n"
        << "gclu_ws_turn_latency_us_count " << m_lat_inf.load() << "\n";
    return oss.str();
}

template <bool SSL, typename WS>
void send_text_checked(WS *ws, const std::string &msg) {
    if (ws->getBufferedAmount() > g_cfg.max_buffered_bytes) {
        m_backpressure_drops.fetch_add(1);
        return;
    }
    ws->send(msg, uWS::OpCode::TEXT);
    m_frames_tx.fetch_add(1);
}

template <bool SSL, typename WS>
void emit_turn_and_actions(WS *ws, PerSocketData *d, gclu_turn_result_t &res) {
    for (int guard = 0; guard < 8; ++guard) {
        if (res.barge_in) {
            m_barge_in_flushes.fetch_add(1);
            send_text_checked<SSL>(ws, "{\"type\":\"barge_in.flush\"}");
        }
        std::ostringstream oss;
        oss << "{\"type\":\"turn.result\""
            << ",\"node_id\":\"" << json_escape(res.current_node_id ? res.current_node_id : "") << "\""
            << ",\"prompt\":\"" << json_escape(res.response_text ? res.response_text : "") << "\""
            << ",\"outcome\":\"" << outcome_name(res.outcome) << "\""
            << ",\"barge_in\":" << (res.barge_in ? "true" : "false")
            << ",\"used_jepa\":" << (res.used_jepa_fallback ? "true" : "false")
            << ",\"transfer_target\":\"" << json_escape(res.transfer_target ? res.transfer_target : "") << "\""
            << "}";
        send_text_checked<SSL>(ws, oss.str());

        if (res.outcome != GCLU_OUTCOME_ACTION) {
            break;
        }
        gclu_action_descriptor_t desc{};
        std::string resp_json = "{}";
        gclu_action_status_t st = GCLU_ACTION_STATUS_REJECTED;
        if (gclu_session_get_action_descriptor(d->session, GCLU_ACTION_ABI_V1, &desc) == GCLU_OK && desc.authorized) {
            if (dispatch_http_action(desc, resp_json)) {
                st = GCLU_ACTION_STATUS_CONFIRMED;
            }
        }
        gclu_action_result_v2_t v2{
            GCLU_ACTION_ABI_V1,
            desc.operation_id ? desc.operation_id : "",
            st,
            resp_json.c_str()
        };
        auto t0 = std::chrono::steady_clock::now();
        if (gclu_session_submit_action_result(d->session, &v2, &res) != 0) {
            send_text_checked<SSL>(ws, "{\"type\":\"error\",\"code\":\"action_submit_failed\"}");
            break;
        }
        auto us = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - t0).count();
        record_turn_latency(static_cast<uint64_t>(us), res.used_jepa_fallback);
    }
}

template <bool SSL, typename AppT>
void register_routes(AppT &app) {
    app.get("/health", [](auto *res, auto *) {
        res->writeHeader("Content-Type", "application/json")
           ->end("{\"status\":\"ok\"}");
    });

    app.get("/metrics", [](auto *res, auto *) {
        res->writeHeader("Content-Type", "text/plain; version=0.0.4")
           ->end(format_metrics());
    });

    typename AppT::template WebSocketBehavior<PerSocketData> behavior;
    behavior.maxPayloadLength = 65536;
    behavior.idleTimeout = 60;
    behavior.maxBackpressure = g_cfg.max_buffered_bytes;

    behavior.upgrade = [](auto *res, auto *req, auto *context) {
        std::string_view auth = req->getHeader("authorization");
        std::string_view qtok = req->getQuery("token");
        std::string token;
        if (auth.rfind("Bearer ", 0) == 0) {
            token = std::string(auth.substr(7));
        } else if (!qtok.empty()) {
            token = std::string(qtok);
        }
        if (token != g_cfg.auth_token) {
            m_auth_rejected.fetch_add(1);
            res->writeStatus("401 Unauthorized")->end("{\"error\":\"unauthorized\"}");
            return;
        }
        PerSocketData data;
        data.authorized_tenant = g_cfg.bound_tenant;
        res->template upgrade<PerSocketData>(
            std::move(data),
            req->getHeader("sec-websocket-key"),
            req->getHeader("sec-websocket-protocol"),
            req->getHeader("sec-websocket-extensions"),
            context
        );
    };

    behavior.open = [](auto *) {
        m_conn_total.fetch_add(1);
        m_conn_active.fetch_add(1);
    };

    behavior.message = [](auto *ws, std::string_view msg, uWS::OpCode opCode) {
        m_frames_rx.fetch_add(1);
        auto *d = ws->getUserData();

        if (opCode == uWS::OpCode::BINARY) {
            if (d->media_capture && d->media_fp) {
                std::fwrite(msg.data(), 1, msg.size(), d->media_fp);
                std::fflush(d->media_fp);
            }
            return;
        }

        std::string type = json_get_str(msg, "type");
        if (type == "session.start") {
            std::string tenant = json_get_str(msg, "tenant_id");
            if (tenant.empty()) tenant = d->authorized_tenant;
            if (tenant != d->authorized_tenant) {
                m_auth_rejected.fetch_add(1);
                send_text_checked<SSL>(ws, "{\"type\":\"error\",\"code\":\"tenant_forbidden\"}");
                ws->end(1008, "tenant_forbidden");
                return;
            }
            std::string graph_id = json_get_str(msg, "graph_id");
            if (graph_id.empty()) graph_id = "restaurant-booking";
            std::string call_id = json_get_str(msg, "call_id");
            if (call_id.empty()) call_id = "ws-call";
            std::string capture = json_get_str(msg, "capture_media");
            if (capture == "1" || capture == "true") {
                d->media_capture = true;
                mkdir(g_cfg.media_dir.c_str(), 0777);
                std::string p = g_cfg.media_dir + "/captured_latest.ulaw";
                d->media_fp = std::fopen(p.c_str(), "wb");
            }

            if (d->session) {
                gclu_session_end(d->session);
                d->session = nullptr;
            }
            d->session = gclu_session_start(g_engine, tenant.c_str(), graph_id.c_str(), call_id.c_str());
            if (!d->session) {
                send_text_checked<SSL>(ws, "{\"type\":\"error\",\"code\":\"session_start_failed\"}");
                return;
            }
            gclu_turn_result_t res{};
            auto t0 = std::chrono::steady_clock::now();
            gclu_session_step(d->session, GCLU_INPUT_EVENT, "session.start", &res);
            auto us = std::chrono::duration_cast<std::chrono::microseconds>(
                std::chrono::steady_clock::now() - t0).count();
            record_turn_latency(static_cast<uint64_t>(us), res.used_jepa_fallback);
            emit_turn_and_actions<SSL>(ws, d, res);
            return;
        }

        if (!d->session) {
            send_text_checked<SSL>(ws, "{\"type\":\"error\",\"code\":\"no_active_session\"}");
            return;
        }

        if (type == "session.end") {
            gclu_session_end(d->session);
            d->session = nullptr;
            send_text_checked<SSL>(ws, "{\"type\":\"session.ended\"}");
            ws->end(1000, "done");
            return;
        }

        gclu_input_kind_t kind = GCLU_INPUT_SPEECH;
        std::string payload;
        if (type == "input.dtmf") {
            kind = GCLU_INPUT_DTMF;
            payload = json_get_str(msg, "digit");
        } else if (type == "input.speech") {
            kind = GCLU_INPUT_SPEECH;
            payload = json_get_str(msg, "text");
        } else {
            send_text_checked<SSL>(ws, "{\"type\":\"error\",\"code\":\"unknown_message_type\"}");
            return;
        }

        gclu_turn_result_t res{};
        auto t0 = std::chrono::steady_clock::now();
        int rc = gclu_session_step(d->session, kind, payload.c_str(), &res);
        auto us = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - t0).count();
        record_turn_latency(static_cast<uint64_t>(us), res.used_jepa_fallback);

        if (rc != 0) {
            send_text_checked<SSL>(ws, "{\"type\":\"error\",\"code\":\"step_failed\"}");
            return;
        }
        emit_turn_and_actions<SSL>(ws, d, res);
    };

    behavior.close = [](auto *ws, int, std::string_view) {
        auto *d = ws->getUserData();
        if (d->session) {
            gclu_session_end(d->session);
            d->session = nullptr;
        }
        if (d->media_fp) {
            std::fclose(d->media_fp);
            d->media_fp = nullptr;
        }
        m_conn_active.fetch_sub(1);
    };

    app.template ws<PerSocketData>("/*", std::move(behavior));
}

}  // namespace

int main() {
    if (const char *cfg_file = std::getenv("GCLU_CONFIG_FILE")) {
        FILE *fp = std::fopen(cfg_file, "rb");
        if (fp) {
            std::string raw;
            char buf[4096];
            size_t n = 0;
            while ((n = std::fread(buf, 1, sizeof(buf), fp)) > 0) raw.append(buf, n);
            std::fclose(fp);
            if (auto v = json_get_str(raw, "graph_path"); !v.empty()) g_cfg.graph_path = v;
            if (auto v = json_get_str(raw, "endpoint"); !v.empty()) g_cfg.jepa_endpoint = v;
        }
    }
    if (const char *v = std::getenv("GCLU_GRAPH_PATH")) g_cfg.graph_path = v;
    if (const char *v = std::getenv("GCLU_JEPA_ENDPOINT")) g_cfg.jepa_endpoint = v;
    if (const char *v = std::getenv("GCLU_JEPA_TIMEOUT_MS")) g_cfg.jepa_timeout_ms = static_cast<uint32_t>(std::atoi(v));
    if (const char *v = std::getenv("GCLU_ACTION_MODE")) g_cfg.action_mode = v;
    if (const char *v = std::getenv("GCLU_WS_TOKEN")) g_cfg.auth_token = v;
    if (const char *v = std::getenv("GCLU_WS_TENANT")) g_cfg.bound_tenant = v;
    if (const char *v = std::getenv("GCLU_WS_TLS_CERT")) g_cfg.tls_cert = v;
    if (const char *v = std::getenv("GCLU_WS_TLS_KEY")) g_cfg.tls_key = v;
    if (const char *v = std::getenv("GCLU_WS_MEDIA_DIR")) g_cfg.media_dir = v;
    if (const char *v = std::getenv("GCLU_WS_PORT")) g_cfg.port = std::atoi(v);

    if (g_cfg.graph_path.empty() || g_cfg.port <= 0 || g_cfg.auth_token.empty()) {
        std::cerr << "Missing required config: GCLU_GRAPH_PATH / GCLU_WS_PORT / GCLU_WS_TOKEN\n";
        return 1;
    }

    gclu_runtime_config_t rcfg{
        g_cfg.jepa_endpoint.empty() ? nullptr : g_cfg.jepa_endpoint.c_str(),
        g_cfg.jepa_timeout_ms ? g_cfg.jepa_timeout_ms : 50,
        0.72f,
        0.15f
    };
    g_engine = gclu_engine_create(&rcfg);
    if (!g_engine) {
        std::cerr << "Failed to create gclu_engine\n";
        return 1;
    }
    gclu_engine_set_write_policy(g_engine, 1);
    if (gclu_engine_load_graph_file(g_engine, g_cfg.graph_path.c_str(), nullptr) != 0) {
        std::cerr << "Failed to load graph: " << g_cfg.graph_path << "\n";
        gclu_engine_destroy(g_engine);
        return 1;
    }

    if (!g_cfg.tls_cert.empty() && !g_cfg.tls_key.empty()) {
        uWS::SocketContextOptions opts{};
        opts.cert_file_name = g_cfg.tls_cert.c_str();
        opts.key_file_name = g_cfg.tls_key.c_str();
        uWS::SSLApp app(opts);
        register_routes<true>(app);
        app.listen(g_cfg.port, [](auto *listen_socket) {
            if (listen_socket) {
                std::cout << "gclu_ws_gateway (wss://) listening on :" << g_cfg.port << std::endl;
            }
        }).run();
    } else {
        uWS::App app;
        register_routes<false>(app);
        app.listen(g_cfg.port, [](auto *listen_socket) {
            if (listen_socket) {
                std::cout << "gclu_ws_gateway (ws://) listening on :" << g_cfg.port << std::endl;
            }
        }).run();
    }

    gclu_engine_destroy(g_engine);
    return 0;
}
