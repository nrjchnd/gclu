#include "asterisk_gclu.h"
#include "asterisk_stasis_gclu.h"
#include "../../core/tests/check.h"
#include <stdio.h>
#include <string.h>

typedef struct {
    const char *inputs[8];
    gclu_input_kind_t kinds[8];
    int count;
    int idx;
    char last_prompt[512];
    char last_transfer[256];
    int action_calls;
} mock_channel_t;

static int mock_play(void *ctx, const char *text, const char *audio_ref, int barge_in) {
    (void)audio_ref;
    (void)barge_in;
    mock_channel_t *mc = (mock_channel_t *)ctx;
    snprintf(mc->last_prompt, sizeof(mc->last_prompt), "%s", text ? text : "");
    return 0;
}

static int mock_recv(void *ctx, gclu_input_kind_t *out_kind, char *buf, size_t buf_sz) {
    mock_channel_t *mc = (mock_channel_t *)ctx;
    if (mc->idx >= mc->count) return -1;
    *out_kind = mc->kinds[mc->idx];
    snprintf(buf, buf_sz, "%s", mc->inputs[mc->idx]);
    mc->idx++;
    return 0;
}

static int mock_transfer(void *ctx, const char *target_uri) {
    mock_channel_t *mc = (mock_channel_t *)ctx;
    snprintf(mc->last_transfer, sizeof(mc->last_transfer), "%s", target_uri);
    return 0;
}

static int mock_http(const char *method, const char *url, const char *body, int timeout_ms, char *resp_buf, size_t resp_sz) {
    (void)method; (void)url; (void)body; (void)timeout_ms;
    snprintf(resp_buf, resp_sz, "{\"booking_ref\":\"AST-99\",\"status\":\"ready\"}");
    return 0;
}

static int stasis_events_seen = 0;
static char stasis_last_play[256] = {0};
static void on_stasis(void *ctx, const char *topic, const char *json) { (void)ctx; (void)topic; (void)json; stasis_events_seen++; }
static void on_play(void *ctx, const char *cid, const char *txt, int bi) { (void)ctx; (void)cid; (void)bi; snprintf(stasis_last_play, sizeof(stasis_last_play), "%s", txt); }

int main(void) {
    char path[512];
    char status[256];

    GCLU_CHECK(res_gclu_init(NULL) == 0);
    GCLU_CHECK(gclu_engine_set_write_policy(res_gclu_engine(), 1) == 0);
    snprintf(path, sizeof(path), "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
    GCLU_CHECK(res_gclu_load_graph(path, NULL) == 0);
    res_gclu_cli_status(status, sizeof(status));
    GCLU_CHECK(strstr(status, "loaded_graphs=1") != NULL);

    ast_gclu_hooks_t hooks = {
        .play_prompt = mock_play,
        .recv_input = mock_recv,
        .transfer_call = mock_transfer,
        .http_request = mock_http
    };

    /* 1. End-to-end restaurant booking call */
    mock_channel_t ch1 = {
        .inputs = {"book a table", "eight", "eight", "1"},
        .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF},
        .count = 4
    };
    GCLU_CHECK(app_gclu_exec(&ch1, "demo-bistro", "restaurant-booking", "ast-call-1", &hooks) == 0);
    GCLU_CHECK(strstr(ch1.last_prompt, "8 at 8") != NULL);

    /* 2. End-to-end retry exhaustion -> recovery -> DTMF 0 transfer to host */
    mock_channel_t ch2 = {
        .inputs = {"hmm", "what", "uhh", "0"},
        .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF},
        .count = 4
    };
    GCLU_CHECK(app_gclu_exec(&ch2, "demo-bistro", "restaurant-booking", "ast-call-2", &hooks) == 0);
    GCLU_CHECK(strcmp(ch2.last_transfer, "sip:host@demo-bistro.local") == 0);

    res_gclu_shutdown();

    /* 3. Stasis event bus integration + flat-file per-call graph resolution */
    const char *cfg_path = "/tmp/ast_stasis_routes.json";
#if defined(_WIN32)
    cfg_path = "ast_stasis_routes.json";
#endif
    FILE *fp = fopen(cfg_path, "wb");
    GCLU_CHECK(fp != NULL);
    fprintf(fp, "{\"routes\":{\"61390001111\":\"%s/restaurant-booking.gclu.json\"}}", GCLU_EXAMPLES_DIR);
    fclose(fp);

    gclu_engine_t *st_eng = gclu_engine_create(NULL);
    GCLU_CHECK(gclu_engine_set_write_policy(st_eng, 1) == 0);
    gclu_resolver_config_t rcfg = { .source_kind = GCLU_SOURCE_FILE, .config_file_path = cfg_path };
    stasis_bus_sink_t sink = { .publish_stasis_topic = on_stasis, .ari_play = on_play, .http_action = mock_http };
    stasis_gclu_app_t *st_app = stasis_gclu_create(st_eng, &rcfg, &sink, NULL);
    GCLU_CHECK(st_app != NULL);

    const char *hkeys[] = {"X-GCLU-Tenant"};
    const char *hvals[] = {"demo-bistro"};
    stasis_bus_event_t e_start = { STASIS_EVT_START, "chan-101", "61390001111", "0400111222", "demo-bistro", "restaurant-booking", NULL, hkeys, hvals, 1 };
    GCLU_CHECK(stasis_gclu_dispatch_event(st_app, &e_start) == 0);
    stasis_bus_event_t e_book = { .type = STASIS_EVT_CHANNEL_TALKING_FINISHED, .channel_id = "chan-101", .payload = "book a table" };
    GCLU_CHECK(stasis_gclu_dispatch_event(st_app, &e_book) == 0);
    stasis_bus_event_t e_party = { .type = STASIS_EVT_CHANNEL_TALKING_FINISHED, .channel_id = "chan-101", .payload = "eight" };
    GCLU_CHECK(stasis_gclu_dispatch_event(st_app, &e_party) == 0);
    stasis_bus_event_t e_time = { .type = STASIS_EVT_CHANNEL_TALKING_FINISHED, .channel_id = "chan-101", .payload = "eight" };
    GCLU_CHECK(stasis_gclu_dispatch_event(st_app, &e_time) == 0);
    stasis_bus_event_t e_conf = { .type = STASIS_EVT_CHANNEL_DTMF_RECEIVED, .channel_id = "chan-101", .payload = "1" };
    GCLU_CHECK(stasis_gclu_dispatch_event(st_app, &e_conf) == 0);
    stasis_bus_event_t e_end = { .type = STASIS_EVT_END, .channel_id = "chan-101" };
    GCLU_CHECK(stasis_gclu_dispatch_event(st_app, &e_end) == 0);
    GCLU_CHECK(stasis_events_seen >= 6);
    GCLU_CHECK(strstr(stasis_last_play, "8 at 8") != NULL);

    stasis_gclu_destroy(st_app);
    gclu_engine_destroy(st_eng);
    remove(cfg_path);

    printf("[PASS] Asterisk GCLU + Stasis E2E tests passed.\n");
    return 0;
}
