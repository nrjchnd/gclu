#include "asterisk_gclu.h"
#include <assert.h>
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

int main(void) {
    char path[512];
    char status[256];

    assert(res_gclu_init(NULL) == 0);
    snprintf(path, sizeof(path), "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
    assert(res_gclu_load_graph(path, NULL) == 0);
    res_gclu_cli_status(status, sizeof(status));
    assert(strstr(status, "loaded_graphs=1") != NULL);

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
    assert(app_gclu_exec(&ch1, "demo-bistro", "restaurant-booking", "ast-call-1", &hooks) == 0);
    assert(strstr(ch1.last_prompt, "8 at 8") != NULL);

    /* 2. End-to-end retry exhaustion -> recovery -> DTMF 0 transfer to host */
    mock_channel_t ch2 = {
        .inputs = {"hmm", "what", "uhh", "0"},
        .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF},
        .count = 4
    };
    assert(app_gclu_exec(&ch2, "demo-bistro", "restaurant-booking", "ast-call-2", &hooks) == 0);
    assert(strcmp(ch2.last_transfer, "sip:host@demo-bistro.local") == 0);

    res_gclu_shutdown();
    printf("[PASS] Asterisk GCLU E2E tests passed.\n");
    return 0;
}
