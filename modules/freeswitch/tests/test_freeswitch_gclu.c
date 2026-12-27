#include "gclu_core.h"
#include "esl_gclu.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    int (*speak)(void *fs_sess, const char *text, int barge_in);
    int (*recv)(void *fs_sess, gclu_input_kind_t *kind, char *buf, size_t sz);
    void (*esl_emit)(void *fs_sess, const char *event_name, const char *node_id);
} fs_gclu_hooks_t;

int mod_gclu_run_session(gclu_engine_t *eng, void *fs_sess, const char *tenant, const char *graph, const char *uuid, const fs_gclu_hooks_t *hooks);

typedef struct {
    const char *inputs[4];
    gclu_input_kind_t kinds[4];
    int idx;
    int esl_events;
    char last_text[256];
} mock_fs_t;

static int fs_speak(void *s, const char *t, int b) { (void)b; snprintf(((mock_fs_t *)s)->last_text, 256, "%s", t); return 0; }
static int fs_recv(void *s, gclu_input_kind_t *k, char *buf, size_t sz) {
    mock_fs_t *m = (mock_fs_t *)s;
    if (m->idx >= 4) return -1;
    *k = m->kinds[m->idx];
    snprintf(buf, sz, "%s", m->inputs[m->idx++]);
    return 0;
}
static void fs_esl(void *s, const char *ev, const char *n) { (void)ev; (void)n; ((mock_fs_t *)s)->esl_events++; }

int main(void) {
    gclu_engine_t *eng = gclu_engine_create(NULL);
    char path[512];
    snprintf(path, sizeof(path), "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
    assert(gclu_engine_load_graph_file(eng, path, NULL) == 0);

    mock_fs_t fs = { .inputs = {"book a table", "eight", "eight", "1"}, .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF} };
    fs_gclu_hooks_t hooks = { fs_speak, fs_recv, fs_esl };
    assert(mod_gclu_run_session(eng, &fs, "demo-bistro", "restaurant-booking", "fs-uuid-1", &hooks) == 0);
    assert(fs.esl_events >= 5);
    assert(strstr(fs.last_text, "8 at 8") != NULL);
    gclu_engine_destroy(eng);

    /* 2. ESL library integration + host DB resolver test */
    int db_lookup(void *db_ctx, const gclu_call_attrs_t *attrs, char *out_buf, size_t out_sz, int *out_is_json) {
        (void)db_ctx;
        *out_is_json = 0;
        if (attrs->did && strcmp(attrs->did, "61390001111") == 0) {
            snprintf(out_buf, out_sz, "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
            return 0;
        }
        return -1;
    }
    static int esl_cmds = 0;
    static char last_esl_cmd[1024] = {0};
    int send_esl(void *conn, const char *raw_cmd) {
        (void)conn;
        esl_cmds++;
        snprintf(last_esl_cmd, sizeof(last_esl_cmd), "%s", raw_cmd);
        return 0;
    }

    gclu_engine_t *esl_eng = gclu_engine_create(NULL);
    gclu_session_t *esl_sess = NULL;
    gclu_resolver_config_t db_cfg = { .source_kind = GCLU_SOURCE_DB, .db_lookup = db_lookup };
    esl_gclu_transport_t tr = { .send_esl_command = send_esl };

    esl_parsed_event_t ev;
    const char *park_frame =
        "Event-Name: CHANNEL_PARK\n"
        "Unique-ID: fs-esl-001\n"
        "Caller-Destination-Number: 61390001111\n"
        "Caller-Caller-ID-Number: 0400222333\n"
        "variable_sip_h_X-GCLU-Tenant: demo-bistro\n"
        "variable_sip_h_X-GCLU-Graph: restaurant-booking\n\n";
    assert(esl_parse_plain_event(park_frame, &ev) == 0);
    assert(esl_gclu_handle_event(esl_eng, &esl_sess, &db_cfg, &ev, &tr, NULL) == 0);
    assert(esl_sess != NULL);
    assert(strstr(last_esl_cmd, "sendmsg fs-esl-001") != NULL);

    const char *sp_frame = "Event-Name: DETECTED_SPEECH\nUnique-ID: fs-esl-001\nSpeech-Text: book a table\n\n";
    assert(esl_parse_plain_event(sp_frame, &ev) == 0);
    assert(esl_gclu_handle_event(esl_eng, &esl_sess, &db_cfg, &ev, &tr, NULL) == 0);
    assert(strstr(last_esl_cmd, "How many guests") != NULL);

    const char *bye_frame = "Event-Name: CHANNEL_DESTROY\nUnique-ID: fs-esl-001\n\n";
    assert(esl_parse_plain_event(bye_frame, &ev) == 0);
    assert(esl_gclu_handle_event(esl_eng, &esl_sess, &db_cfg, &ev, &tr, NULL) == 0);
    assert(esl_sess == NULL);
    assert(esl_cmds >= 2);
    gclu_engine_destroy(esl_eng);

    printf("[PASS] FreeSWITCH mod_gclu + ESL E2E tests passed.\n");
    return 0;
}
