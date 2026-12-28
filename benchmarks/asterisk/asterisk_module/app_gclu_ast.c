#define AST_MODULE "app_gclu_ast"
#define AST_MODULE_SELF_SYM __internal_app_gclu_ast_self
#include <asterisk.h>
#include <asterisk/module.h>
#include <asterisk/pbx.h>
#include <asterisk/channel.h>
#include <asterisk/app.h>
#include <asterisk/frame.h>
#include <asterisk/file.h>
#include <asterisk/logger.h>
#include <asterisk/utils.h>

#include "asterisk_gclu.h"

#include <arpa/inet.h>
#include <curl/curl.h>
#include <errno.h>
#include <netinet/in.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static const char *app_name = "GCLU";

typedef struct {
    char     graph_path[512];
    char     jepa_endpoint[256];
    uint32_t jepa_timeout_ms;
    float    jepa_min_conf;
    float    jepa_min_margin;
    int      metrics_port;
    uint64_t est_core_turn_us;
    uint64_t est_jepa_turn_us;
    uint64_t est_action_ms;
    uint64_t est_call_total_ms;
} ast_gclu_config_t;

static ast_gclu_config_t g_cfg = {0};

static int read_file_text(const char *path, char *out, size_t cap) {
    FILE *fp = fopen(path, "rb");
    if (!fp) return -1;
    size_t n = fread(out, 1, cap - 1, fp);
    out[n] = '\0';
    fclose(fp);
    return 0;
}

static int json_extract_str(const char *json, const char *key, char *out, size_t cap) {
    char pat[128];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return -1;
    p = strchr(p + strlen(pat), ':');
    if (!p) return -1;
    p = strchr(p + 1, '"');
    if (!p) return -1;
    ++p;
    const char *end = strchr(p, '"');
    if (!end) return -1;
    size_t len = (size_t)(end - p);
    if (len >= cap) len = cap - 1;
    memcpy(out, p, len);
    out[len] = '\0';
    return 0;
}

static int json_extract_u64(const char *json, const char *key, uint64_t *out) {
    char pat[128];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return -1;
    p = strchr(p + strlen(pat), ':');
    if (!p) return -1;
    ++p;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') ++p;
    if (*p < '0' || *p > '9') return -1;
    *out = strtoull(p, NULL, 10);
    return 0;
}

static int json_extract_float(const char *json, const char *key, float *out) {
    char pat[128];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return -1;
    p = strchr(p + strlen(pat), ':');
    if (!p) return -1;
    ++p;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') ++p;
    *out = strtof(p, NULL);
    return 0;
}

static void load_config_file(const char *path, ast_gclu_config_t *cfg) {
    char buf[8192];
    if (!path || !path[0] || read_file_text(path, buf, sizeof(buf)) != 0) return;

    uint64_t uval = 0;
    float fval = 0.0f;
    if (json_extract_u64(buf, "metrics_port", &uval) == 0) cfg->metrics_port = (int)uval;

    const char *jepa_sec = strstr(buf, "\"jepa\"");
    if (jepa_sec) {
        json_extract_str(jepa_sec, "endpoint", cfg->jepa_endpoint, sizeof(cfg->jepa_endpoint));
        if (json_extract_u64(jepa_sec, "timeout_ms", &uval) == 0) cfg->jepa_timeout_ms = (uint32_t)uval;
        if (json_extract_float(jepa_sec, "min_conf", &fval) == 0) cfg->jepa_min_conf = fval;
        if (json_extract_float(jepa_sec, "min_margin", &fval) == 0) cfg->jepa_min_margin = fval;
    }

    const char *est_sec = strstr(buf, "\"estimates\"");
    if (est_sec) {
        if (json_extract_u64(est_sec, "core_turn_us", &uval) == 0) cfg->est_core_turn_us = uval;
        if (json_extract_u64(est_sec, "jepa_turn_us", &uval) == 0) cfg->est_jepa_turn_us = uval;
        if (json_extract_u64(est_sec, "action_ms", &uval) == 0) cfg->est_action_ms = uval;
        if (json_extract_u64(est_sec, "call_total_ms", &uval) == 0) cfg->est_call_total_ms = uval;
    }

    const char *routes_sec = strstr(buf, "\"routes\"");
    if (routes_sec) {
        json_extract_str(routes_sec, "graph_path", cfg->graph_path, sizeof(cfg->graph_path));
    }
}

/* Atomic Prometheus metrics */
static atomic_uint_fast64_t m_calls_started = 0;
static atomic_int_fast64_t  m_calls_active = 0;
static atomic_uint_fast64_t m_calls_completed = 0;
static atomic_uint_fast64_t m_calls_transferred = 0;
static atomic_uint_fast64_t m_calls_failed = 0;

static atomic_uint_fast64_t m_turns_total = 0;
static atomic_uint_fast64_t m_turns_speech = 0;
static atomic_uint_fast64_t m_turns_dtmf = 0;
static atomic_uint_fast64_t m_jepa_fallback_total = 0;

static atomic_uint_fast64_t m_actions_ok = 0;
static atomic_uint_fast64_t m_actions_failed = 0;
static atomic_uint_fast64_t m_action_latency_ms_sum = 0;

static atomic_uint_fast64_t m_breach_core_turn = 0;
static atomic_uint_fast64_t m_breach_jepa_deadline = 0;
static atomic_uint_fast64_t m_breach_action_latency = 0;
static atomic_uint_fast64_t m_breach_call_duration = 0;

static atomic_uint_fast64_t m_media_frames_rx = 0;
static atomic_uint_fast64_t m_media_prompts_tx = 0;

/* Core turn latency histogram (microseconds) */
static atomic_uint_fast64_t m_core_lat_le_10 = 0;
static atomic_uint_fast64_t m_core_lat_le_100 = 0;
static atomic_uint_fast64_t m_core_lat_le_500 = 0;
static atomic_uint_fast64_t m_core_lat_le_1000 = 0;
static atomic_uint_fast64_t m_core_lat_le_10000 = 0;
static atomic_uint_fast64_t m_core_lat_le_50000 = 0;
static atomic_uint_fast64_t m_core_lat_inf = 0;
static atomic_uint_fast64_t m_core_lat_us_sum = 0;

/* JEPA turn latency histogram (microseconds) */
static atomic_uint_fast64_t m_jepa_lat_le_5000 = 0;
static atomic_uint_fast64_t m_jepa_lat_le_15000 = 0;
static atomic_uint_fast64_t m_jepa_lat_le_30000 = 0;
static atomic_uint_fast64_t m_jepa_lat_le_50000 = 0;
static atomic_uint_fast64_t m_jepa_lat_inf = 0;
static atomic_uint_fast64_t m_jepa_lat_us_sum = 0;

static atomic_int g_metrics_running = 0;
static int g_metrics_sock = -1;
static pthread_t g_metrics_thread;

static uint64_t now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000ULL + (uint64_t)ts.tv_nsec / 1000ULL;
}

static void record_turn_latency(uint64_t dt_us, int used_jepa, const ast_gclu_config_t *call_cfg) {
    if (used_jepa) {
        atomic_fetch_add(&m_jepa_fallback_total, 1);
        atomic_fetch_add(&m_jepa_lat_us_sum, dt_us);
        if (dt_us <= 5000ULL) atomic_fetch_add(&m_jepa_lat_le_5000, 1);
        if (dt_us <= 15000ULL) atomic_fetch_add(&m_jepa_lat_le_15000, 1);
        if (dt_us <= 30000ULL) atomic_fetch_add(&m_jepa_lat_le_30000, 1);
        if (dt_us <= 50000ULL) atomic_fetch_add(&m_jepa_lat_le_50000, 1);
        atomic_fetch_add(&m_jepa_lat_inf, 1);
        if (call_cfg->est_jepa_turn_us > 0 && dt_us > call_cfg->est_jepa_turn_us) {
            atomic_fetch_add(&m_breach_jepa_deadline, 1);
        }
    } else {
        atomic_fetch_add(&m_core_lat_us_sum, dt_us);
        if (dt_us <= 10ULL) atomic_fetch_add(&m_core_lat_le_10, 1);
        if (dt_us <= 100ULL) atomic_fetch_add(&m_core_lat_le_100, 1);
        if (dt_us <= 500ULL) atomic_fetch_add(&m_core_lat_le_500, 1);
        if (dt_us <= 1000ULL) atomic_fetch_add(&m_core_lat_le_1000, 1);
        if (dt_us <= 10000ULL) atomic_fetch_add(&m_core_lat_le_10000, 1);
        if (dt_us <= 50000ULL) atomic_fetch_add(&m_core_lat_le_50000, 1);
        atomic_fetch_add(&m_core_lat_inf, 1);
        if (call_cfg->est_core_turn_us > 0 && dt_us > call_cfg->est_core_turn_us) {
            atomic_fetch_add(&m_breach_core_turn, 1);
        }
    }
}

typedef struct {
    char *data;
    size_t len;
    size_t cap;
} curl_buf_t;

static size_t curl_write_cb(void *ptr, size_t size, size_t nmemb, void *userdata) {
    curl_buf_t *b = (curl_buf_t *)userdata;
    size_t n = size * nmemb;
    if (b->len + n >= b->cap) {
        n = b->cap - b->len - 1;
    }
    if (n > 0) {
        memcpy(b->data + b->len, ptr, n);
        b->len += n;
        b->data[b->len] = '\0';
    }
    return size * nmemb;
}

static int ast_gclu_http_call(const char *method, const char *endpoint, const char *body_json,
                              int timeout_ms, uint64_t est_action_ms, char *resp_buf, size_t resp_sz) {
    if (!endpoint || endpoint[0] == '\0') return -1;

    CURL *curl = curl_easy_init();
    if (!curl) return -1;

    resp_buf[0] = '\0';
    curl_buf_t cb = { .data = resp_buf, .len = 0, .cap = resp_sz };
    struct curl_slist *hdrs = NULL;
    hdrs = curl_slist_append(hdrs, "Content-Type: application/json");

    curl_easy_setopt(curl, CURLOPT_URL, endpoint);
    curl_easy_setopt(curl, CURLOPT_CUSTOMREQUEST, method ? method : "POST");
    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, hdrs);
    curl_easy_setopt(curl, CURLOPT_POSTFIELDS, body_json ? body_json : "{}");
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, (long)(timeout_ms > 0 ? timeout_ms : 2000));
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, 1000L);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, curl_write_cb);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &cb);

    uint64_t t0 = now_us();
    CURLcode rc = curl_easy_perform(curl);
    long code = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &code);
    uint64_t dt_ms = (now_us() - t0) / 1000ULL;

    curl_slist_free_all(hdrs);
    curl_easy_cleanup(curl);

    atomic_fetch_add(&m_action_latency_ms_sum, dt_ms);
    if (est_action_ms > 0 && dt_ms > est_action_ms) {
        atomic_fetch_add(&m_breach_action_latency, 1);
    }
    if (rc == CURLE_OK && code >= 200 && code < 300) {
        atomic_fetch_add(&m_actions_ok, 1);
        return 0;
    }
    atomic_fetch_add(&m_actions_failed, 1);
    return -1;
}

static void *metrics_server_loop(void *arg) {
    (void)arg;
    while (atomic_load(&g_metrics_running)) {
        struct sockaddr_in cli;
        socklen_t clilen = sizeof(cli);
        int fd = accept(g_metrics_sock, (struct sockaddr *)&cli, &clilen);
        if (fd < 0) {
            if (errno == EINTR) continue;
            break;
        }
        char req[512];
        ssize_t n = recv(fd, req, sizeof(req) - 1, 0);
        (void)n;

        char body[8192];
        int blen = snprintf(body, sizeof(body),
            "# HELP gclu_calls_started_total Total calls entered GCLU dialplan app\n"
            "# TYPE gclu_calls_started_total counter\n"
            "gclu_calls_started_total %llu\n"
            "# HELP gclu_calls_active Currently active calls in GCLU\n"
            "# TYPE gclu_calls_active gauge\n"
            "gclu_calls_active %lld\n"
            "# HELP gclu_calls_outcome_total Calls finished by outcome\n"
            "# TYPE gclu_calls_outcome_total counter\n"
            "gclu_calls_outcome_total{outcome=\"completed\"} %llu\n"
            "gclu_calls_outcome_total{outcome=\"transferred\"} %llu\n"
            "gclu_calls_outcome_total{outcome=\"failed\"} %llu\n"
            "# HELP gclu_turns_total Total conversational turns processed\n"
            "# TYPE gclu_turns_total counter\n"
            "gclu_turns_total{kind=\"speech\"} %llu\n"
            "gclu_turns_total{kind=\"dtmf\"} %llu\n"
            "# HELP gclu_jepa_fallback_total Turns resolved via JEPA fallback\n"
            "# TYPE gclu_jepa_fallback_total counter\n"
            "gclu_jepa_fallback_total %llu\n"
            "# HELP gclu_actions_total HTTP actions dispatched\n"
            "# TYPE gclu_actions_total counter\n"
            "gclu_actions_total{status=\"ok\"} %llu\n"
            "gclu_actions_total{status=\"failed\"} %llu\n"
            "gclu_action_latency_ms_sum %llu\n"
            "# HELP gclu_estimate_breaches_total Turns or calls exceeding target estimates\n"
            "# TYPE gclu_estimate_breaches_total counter\n"
            "gclu_estimate_breaches_total{kind=\"core_turn_latency\"} %llu\n"
            "gclu_estimate_breaches_total{kind=\"jepa_deadline\"} %llu\n"
            "gclu_estimate_breaches_total{kind=\"action_latency\"} %llu\n"
            "gclu_estimate_breaches_total{kind=\"call_duration\"} %llu\n"
            "# HELP gclu_media_frames_rx_total Incoming RTP voice frames captured\n"
            "# TYPE gclu_media_frames_rx_total counter\n"
            "gclu_media_frames_rx_total %llu\n"
            "# HELP gclu_media_prompts_tx_total Outbound static audio prompts streamed\n"
            "# TYPE gclu_media_prompts_tx_total counter\n"
            "gclu_media_prompts_tx_total %llu\n"
            "# HELP gclu_core_turn_latency_us Deterministic core turn latency histogram\n"
            "# TYPE gclu_core_turn_latency_us histogram\n"
            "gclu_core_turn_latency_us_bucket{le=\"10\"} %llu\n"
            "gclu_core_turn_latency_us_bucket{le=\"100\"} %llu\n"
            "gclu_core_turn_latency_us_bucket{le=\"500\"} %llu\n"
            "gclu_core_turn_latency_us_bucket{le=\"1000\"} %llu\n"
            "gclu_core_turn_latency_us_bucket{le=\"10000\"} %llu\n"
            "gclu_core_turn_latency_us_bucket{le=\"50000\"} %llu\n"
            "gclu_core_turn_latency_us_bucket{le=\"+Inf\"} %llu\n"
            "gclu_core_turn_latency_us_sum %llu\n"
            "gclu_core_turn_latency_us_count %llu\n"
            "# HELP gclu_jepa_turn_latency_us JEPA fallback turn latency histogram\n"
            "# TYPE gclu_jepa_turn_latency_us histogram\n"
            "gclu_jepa_turn_latency_us_bucket{le=\"5000\"} %llu\n"
            "gclu_jepa_turn_latency_us_bucket{le=\"15000\"} %llu\n"
            "gclu_jepa_turn_latency_us_bucket{le=\"30000\"} %llu\n"
            "gclu_jepa_turn_latency_us_bucket{le=\"50000\"} %llu\n"
            "gclu_jepa_turn_latency_us_bucket{le=\"+Inf\"} %llu\n"
            "gclu_jepa_turn_latency_us_sum %llu\n"
            "gclu_jepa_turn_latency_us_count %llu\n",
            (unsigned long long)atomic_load(&m_calls_started),
            (long long)atomic_load(&m_calls_active),
            (unsigned long long)atomic_load(&m_calls_completed),
            (unsigned long long)atomic_load(&m_calls_transferred),
            (unsigned long long)atomic_load(&m_calls_failed),
            (unsigned long long)atomic_load(&m_turns_speech),
            (unsigned long long)atomic_load(&m_turns_dtmf),
            (unsigned long long)atomic_load(&m_jepa_fallback_total),
            (unsigned long long)atomic_load(&m_actions_ok),
            (unsigned long long)atomic_load(&m_actions_failed),
            (unsigned long long)atomic_load(&m_action_latency_ms_sum),
            (unsigned long long)atomic_load(&m_breach_core_turn),
            (unsigned long long)atomic_load(&m_breach_jepa_deadline),
            (unsigned long long)atomic_load(&m_breach_action_latency),
            (unsigned long long)atomic_load(&m_breach_call_duration),
            (unsigned long long)atomic_load(&m_media_frames_rx),
            (unsigned long long)atomic_load(&m_media_prompts_tx),
            (unsigned long long)atomic_load(&m_core_lat_le_10),
            (unsigned long long)atomic_load(&m_core_lat_le_100),
            (unsigned long long)atomic_load(&m_core_lat_le_500),
            (unsigned long long)atomic_load(&m_core_lat_le_1000),
            (unsigned long long)atomic_load(&m_core_lat_le_10000),
            (unsigned long long)atomic_load(&m_core_lat_le_50000),
            (unsigned long long)atomic_load(&m_core_lat_inf),
            (unsigned long long)atomic_load(&m_core_lat_us_sum),
            (unsigned long long)atomic_load(&m_core_lat_inf),
            (unsigned long long)atomic_load(&m_jepa_lat_le_5000),
            (unsigned long long)atomic_load(&m_jepa_lat_le_15000),
            (unsigned long long)atomic_load(&m_jepa_lat_le_30000),
            (unsigned long long)atomic_load(&m_jepa_lat_le_50000),
            (unsigned long long)atomic_load(&m_jepa_lat_inf),
            (unsigned long long)atomic_load(&m_jepa_lat_us_sum),
            (unsigned long long)atomic_load(&m_jepa_lat_inf)
        );

        char hdr[256];
        int hlen = snprintf(hdr, sizeof(hdr),
            "HTTP/1.1 200 OK\r\nContent-Type: text/plain; version=0.0.4\r\nContent-Length: %d\r\nConnection: close\r\n\r\n",
            blen);
        (void)send(fd, hdr, hlen, 0);
        (void)send(fd, body, blen, 0);
        close(fd);
    }
    return NULL;
}

static int recv_channel_input(struct ast_channel *chan, char *speech_buf, int *speech_consumed,
                              FILE *media_fp, gclu_input_kind_t *out_kind, char *buf, size_t buf_sz) {
    if (!*speech_consumed && speech_buf && speech_buf[0] != '\0') {
        *speech_consumed = 1;
        *out_kind = GCLU_INPUT_SPEECH;
        snprintf(buf, buf_sz, "%s", speech_buf);
        atomic_fetch_add(&m_turns_speech, 1);
        return 0;
    }

    int elapsed_ms = 0;
    while (elapsed_ms < 5000) {
        int res = ast_waitfor(chan, 500);
        if (res < 0) return -1;
        if (res == 0) {
            elapsed_ms += 500;
            continue;
        }
        struct ast_frame *f = ast_read(chan);
        if (!f) return -1;

        if (f->frametype == AST_FRAME_VOICE && f->data.ptr && f->datalen > 0) {
            atomic_fetch_add(&m_media_frames_rx, 1);
            if (media_fp) {
                fwrite(f->data.ptr, 1, (size_t)f->datalen, media_fp);
            }
        } else if (f->frametype == AST_FRAME_DTMF_END || f->frametype == AST_FRAME_DTMF_BEGIN) {
            if (f->frametype == AST_FRAME_DTMF_END) {
                char digit = (char)f->subclass.integer;
                ast_frfree(f);
                *out_kind = GCLU_INPUT_DTMF;
                snprintf(buf, buf_sz, "%c", digit);
                atomic_fetch_add(&m_turns_dtmf, 1);
                return 0;
            }
        } else if (f->frametype == AST_FRAME_TEXT && f->data.ptr && f->datalen > 0) {
            size_t copy_len = f->datalen < (int)(buf_sz - 1) ? (size_t)f->datalen : (buf_sz - 1);
            memcpy(buf, f->data.ptr, copy_len);
            buf[copy_len] = '\0';
            ast_frfree(f);
            *out_kind = GCLU_INPUT_SPEECH;
            atomic_fetch_add(&m_turns_speech, 1);
            return 0;
        }
        ast_frfree(f);
    }
    return -1;
}

static int gclu_exec(struct ast_channel *chan, const char *data) {
    char tenant_id[128] = "demo-bistro";
    char graph_id[128] = "restaurant-booking";

    if (data && data[0] != '\0') {
        char copy[256];
        snprintf(copy, sizeof(copy), "%s", data);
        char *comma = strchr(copy, ',');
        if (comma) {
            *comma = '\0';
            if (copy[0] != '\0') snprintf(tenant_id, sizeof(tenant_id), "%s", copy);
            if (*(comma + 1) != '\0') snprintf(graph_id, sizeof(graph_id), "%s", comma + 1);
        } else {
            snprintf(tenant_id, sizeof(tenant_id), "%s", copy);
        }
    }

    if (ast_channel_state(chan) != AST_STATE_UP) {
        if (ast_answer(chan)) {
            atomic_fetch_add(&m_calls_failed, 1);
            return -1;
        }
    }

    gclu_engine_t *engine = res_gclu_engine();
    if (!engine) {
        ast_log(LOG_ERROR, "GCLU engine not initialized\n");
        atomic_fetch_add(&m_calls_failed, 1);
        return -1;
    }

    uint64_t call_t0 = now_us();
    atomic_fetch_add(&m_calls_started, 1);
    atomic_fetch_add(&m_calls_active, 1);

    ast_gclu_config_t call_cfg = g_cfg;
    char speech_input[512] = {0};
    int speech_consumed = 0;
    int media_enabled = 0;
    ast_channel_lock(chan);
    const char *hdr_utt = pbx_builtin_getvar_helper(chan, "GCLU_SPEECH_INPUT");
    if (hdr_utt && hdr_utt[0] != '\0') {
        snprintf(speech_input, sizeof(speech_input), "%s", hdr_utt);
    }
    const char *hdr_media = pbx_builtin_getvar_helper(chan, "GCLU_MEDIA_CAPTURE");
    if (hdr_media && hdr_media[0] == '1') {
        media_enabled = 1;
    }
    const char *hdr_budget = pbx_builtin_getvar_helper(chan, "GCLU_CALL_BUDGET_MS");
    if (hdr_budget && hdr_budget[0] != '\0') {
        call_cfg.est_call_total_ms = strtoull(hdr_budget, NULL, 10);
    }
    ast_channel_unlock(chan);

    const char *call_id = ast_channel_uniqueid(chan);
    FILE *media_fp = NULL;
    char media_tmp_path[256] = {0};
    int prompt_played = 0;
    if (media_enabled) {
        mkdir("/tmp/gclu_media", 0777);
        snprintf(media_tmp_path, sizeof(media_tmp_path), "/tmp/gclu_media/call_%s.ulaw", call_id);
        media_fp = fopen(media_tmp_path, "wb");
    }

    gclu_session_t *sess = gclu_session_start(engine, tenant_id, graph_id, call_id);
    if (!sess) {
        atomic_fetch_sub(&m_calls_active, 1);
        atomic_fetch_add(&m_calls_failed, 1);
        return -1;
    }

    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));
    uint64_t t0 = now_us();
    if (gclu_session_step(sess, GCLU_INPUT_EVENT, "session.start", &res) != 0) {
        if (media_fp) {
        fclose(media_fp);
        rename(media_tmp_path, "/tmp/gclu_media/captured_latest.ulaw");
    }
    gclu_session_end(sess);
        atomic_fetch_sub(&m_calls_active, 1);
        atomic_fetch_add(&m_calls_failed, 1);
        return -1;
    }
    record_turn_latency(now_us() - t0, res.used_jepa_fallback, &call_cfg);
    atomic_fetch_add(&m_turns_total, 1);

    int max_turns = 32;
    int exit_rc = -1;
    while (max_turns-- > 0) {
        if (res.response_text && res.response_text[0] != '\0') {
            ast_verb(3, "GCLU [%s] node=%s prompt=\"%s\"\n",
                     call_id, res.current_node_id ? res.current_node_id : "", res.response_text);
            ast_sendtext(chan, res.response_text);
            if (media_enabled && !prompt_played) {
                prompt_played = 1;
                if (ast_streamfile(chan, "gclu_prompt_ref", ast_channel_language(chan)) == 0) {
                    ast_waitstream(chan, "");
                    atomic_fetch_add(&m_media_prompts_tx, 1);
                }
            }
        }

        if (res.outcome == GCLU_OUTCOME_TERMINAL) {
            atomic_fetch_add(&m_calls_completed, 1);
            exit_rc = 0;
            break;
        }
        if (res.outcome == GCLU_OUTCOME_TRANSFER) {
            ast_verb(3, "GCLU [%s] transfer -> %s\n", call_id, res.transfer_target ? res.transfer_target : "");
            atomic_fetch_add(&m_calls_transferred, 1);
            exit_rc = 0;
            break;
        }
        if (res.outcome == GCLU_OUTCOME_ACTION) {
            gclu_action_descriptor_t desc;
            memset(&desc, 0, sizeof(desc));
            char resp_buf[1024] = "{}";
            gclu_action_status_t status = GCLU_ACTION_STATUS_REJECTED;
            int desc_rc = gclu_session_get_action_descriptor(sess, GCLU_ACTION_ABI_V1, &desc);
            if (desc_rc == GCLU_OK && desc.authorized) {
                if (ast_gclu_http_call(desc.method, desc.endpoint, desc.payload_json,
                                       (int)(desc.timeout_ms ? desc.timeout_ms : 2000),
                                       call_cfg.est_action_ms, resp_buf, sizeof(resp_buf)) == 0) {
                    status = GCLU_ACTION_STATUS_CONFIRMED;
                }
            }
            gclu_action_result_v2_t v2 = {
                .struct_version = GCLU_ACTION_ABI_V1,
                .operation_id = desc.operation_id ? desc.operation_id : "",
                .status = status,
                .payload_json = resp_buf
            };
            t0 = now_us();
            if (gclu_session_submit_action_result(sess, &v2, &res) != 0) {
                atomic_fetch_add(&m_calls_failed, 1);
                break;
            }
            record_turn_latency(now_us() - t0, res.used_jepa_fallback, &call_cfg);
            continue;
        }

        gclu_input_kind_t in_kind = GCLU_INPUT_DTMF;
        char in_buf[512] = {0};
        if (recv_channel_input(chan, speech_input, &speech_consumed, media_fp, &in_kind, in_buf, sizeof(in_buf)) != 0) {
            atomic_fetch_add(&m_calls_failed, 1);
            break;
        }

        t0 = now_us();
        if (gclu_session_step(sess, in_kind, in_buf, &res) != 0) {
            atomic_fetch_add(&m_calls_failed, 1);
            break;
        }
        uint64_t step_us = now_us() - t0;
        record_turn_latency(step_us, res.used_jepa_fallback, &call_cfg);
        atomic_fetch_add(&m_turns_total, 1);
    }

    uint64_t call_ms = (now_us() - call_t0) / 1000ULL;
    if (call_cfg.est_call_total_ms > 0 && call_ms > call_cfg.est_call_total_ms) {
        atomic_fetch_add(&m_breach_call_duration, 1);
    }

    if (media_fp) {
        fclose(media_fp);
        rename(media_tmp_path, "/tmp/gclu_media/captured_latest.ulaw");
    }
    gclu_session_end(sess);
    atomic_fetch_sub(&m_calls_active, 1);
    return exit_rc;
}

static int load_module(void) {
    const char *env_cfg = getenv("GCLU_CONFIG_FILE");
    load_config_file(env_cfg, &g_cfg);

    const char *env_graph = getenv("GCLU_GRAPH_PATH");
    const char *env_jepa = getenv("GCLU_JEPA_ENDPOINT");
    const char *env_tmo = getenv("GCLU_JEPA_TIMEOUT_MS");
    const char *env_port = getenv("GCLU_METRICS_PORT");

    if (env_graph && env_graph[0]) snprintf(g_cfg.graph_path, sizeof(g_cfg.graph_path), "%s", env_graph);
    if (env_jepa && env_jepa[0]) snprintf(g_cfg.jepa_endpoint, sizeof(g_cfg.jepa_endpoint), "%s", env_jepa);
    if (env_tmo && env_tmo[0]) g_cfg.jepa_timeout_ms = (uint32_t)atoi(env_tmo);
    if (env_port && env_port[0]) g_cfg.metrics_port = atoi(env_port);

    if (g_cfg.graph_path[0] == '\0') {
        ast_log(LOG_ERROR, "No GCLU graph_path configured (set GCLU_CONFIG_FILE or GCLU_GRAPH_PATH)\n");
        return AST_MODULE_LOAD_DECLINE;
    }

    gclu_runtime_config_t cfg = {
        .jepa_endpoint = g_cfg.jepa_endpoint[0] ? g_cfg.jepa_endpoint : NULL,
        .jepa_timeout_ms = g_cfg.jepa_timeout_ms ? g_cfg.jepa_timeout_ms : 50,
        .jepa_min_conf = g_cfg.jepa_min_conf > 0.0f ? g_cfg.jepa_min_conf : 0.72f,
        .jepa_min_margin = g_cfg.jepa_min_margin > 0.0f ? g_cfg.jepa_min_margin : 0.15f
    };

    if (res_gclu_init(&cfg) != 0) {
        ast_log(LOG_ERROR, "Failed to initialize GCLU engine\n");
        return AST_MODULE_LOAD_DECLINE;
    }
    gclu_engine_set_write_policy(res_gclu_engine(), 1);

    if (res_gclu_load_graph(g_cfg.graph_path, NULL) != 0) {
        ast_log(LOG_ERROR, "Failed to load GCLU graph: %s\n", g_cfg.graph_path);
        res_gclu_shutdown();
        return AST_MODULE_LOAD_DECLINE;
    }

    if (g_cfg.metrics_port > 0) {
        g_metrics_sock = socket(AF_INET, SOCK_STREAM, 0);
        if (g_metrics_sock >= 0) {
            int opt = 1;
            setsockopt(g_metrics_sock, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
            struct sockaddr_in addr = {0};
            addr.sin_family = AF_INET;
            addr.sin_addr.s_addr = INADDR_ANY;
            addr.sin_port = htons((uint16_t)g_cfg.metrics_port);
            if (bind(g_metrics_sock, (struct sockaddr *)&addr, sizeof(addr)) == 0 && listen(g_metrics_sock, 32) == 0) {
                atomic_store(&g_metrics_running, 1);
                pthread_create(&g_metrics_thread, NULL, metrics_server_loop, NULL);
            } else {
                close(g_metrics_sock);
                g_metrics_sock = -1;
            }
        }
    }

    if (ast_register_application(app_name, gclu_exec, "Execute GCLU conversation graph", "GCLU(tenant_id,graph_id)")) {
        return AST_MODULE_LOAD_DECLINE;
    }

    ast_verb(2, "Loaded app_gclu_ast: graph=%s jepa=%s (timeout=%ums) metrics_port=%d\n",
             g_cfg.graph_path, g_cfg.jepa_endpoint[0] ? g_cfg.jepa_endpoint : "disabled",
             cfg.jepa_timeout_ms, g_cfg.metrics_port);
    return AST_MODULE_LOAD_SUCCESS;
}

static int unload_module(void) {
    ast_unregister_application(app_name);
    if (atomic_load(&g_metrics_running)) {
        atomic_store(&g_metrics_running, 0);
        if (g_metrics_sock >= 0) {
            shutdown(g_metrics_sock, SHUT_RDWR);
            close(g_metrics_sock);
            g_metrics_sock = -1;
        }
        pthread_join(g_metrics_thread, NULL);
    }
    res_gclu_shutdown();
    return 0;
}

AST_MODULE_INFO_STANDARD_EXTENDED(ASTERISK_GPL_KEY, "GCLU Graph-Compiled Language Understanding Application");
