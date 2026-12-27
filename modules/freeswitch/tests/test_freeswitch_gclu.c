#include "gclu_core.h"
#include "esl_gclu.h"
#include "mod_gclu.h"
#include "../../core/tests/check.h"
#include <stdio.h>
#include <string.h>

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
static int fs_action(void *s, const char *id, char *payload, size_t sz) { (void)s; if (!id) return -1; snprintf(payload, sz, "{\"status\":\"confirmed\"}"); return 0; }
static int fs_action_fail(void *s, const char *id, char *payload, size_t sz) { (void)s; (void)id; (void)payload; (void)sz; return -1; }
static int fs_action_unterminated(void *s, const char *id, char *payload, size_t sz) { (void)s; (void)id; memset(payload, 'x', sz); return 0; }
static int esl_action(void *s, const char *id, char *payload, size_t sz) { (void)s; if (!id) return -1; snprintf(payload, sz, "{\"status\":\"confirmed\"}"); return 0; }
static int esl_action_fail(void *s, const char *id, char *payload, size_t sz) { (void)s; (void)id; (void)payload; (void)sz; return -1; }
static int esl_action_unterminated(void *s, const char *id, char *payload, size_t sz) { (void)s; (void)id; memset(payload, 'x', sz); return 0; }

static int esl_cmds = 0;
static char last_esl_cmd[1024] = {0};
static int db_lookup(void *db_ctx, const gclu_call_attrs_t *attrs, char *out_buf, size_t out_sz, int *out_is_json) {
    (void)db_ctx;
    *out_is_json = 0;
    if (attrs->did && strcmp(attrs->did, "61390001111") == 0) {
        snprintf(out_buf, out_sz, "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
        return 0;
    }
    return -1;
}
static int send_esl(void *conn, const char *raw_cmd) {
    (void)conn;
    esl_cmds++;
    snprintf(last_esl_cmd, sizeof(last_esl_cmd), "%s", raw_cmd);
    return 0;
}

int main(void) {
    gclu_engine_t *eng = gclu_engine_create(NULL);
    char path[512];
    snprintf(path, sizeof(path), "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
    GCLU_CHECK(gclu_engine_load_graph_file(eng, path, NULL) == 0);

    mock_fs_t fs = { .inputs = {"book a table", "eight", "eight", "1"}, .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF} };
    fs_gclu_hooks_t hooks = { fs_speak, fs_recv, fs_esl };
    fs_gclu_action_hooks_t actions = { fs_action };
    GCLU_CHECK(mod_gclu_run_session_with_actions(eng, &fs, "demo-bistro", "restaurant-booking", "fs-uuid-1", &hooks, &actions) == 0);
    GCLU_CHECK(fs.esl_events >= 5);
    GCLU_CHECK(strstr(fs.last_text, "8 at 8") != NULL);
    mock_fs_t fs_missing = { .inputs = {"book a table", "eight", "eight", "1"}, .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF} };
    GCLU_CHECK(mod_gclu_run_session(eng, &fs_missing, "demo-bistro", "restaurant-booking", "fs-uuid-2", &hooks) == -1);
    GCLU_CHECK(strstr(fs_missing.last_text, "8 at 8") == NULL);
    fs_gclu_action_hooks_t fs_fail_actions = { fs_action_fail };
    fs_gclu_action_hooks_t fs_unterminated_actions = { fs_action_unterminated };
    mock_fs_t fs_fail = { .inputs = {"book a table", "eight", "eight", "1"}, .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF} };
    GCLU_CHECK(mod_gclu_run_session_with_actions(eng, &fs_fail, "demo-bistro", "restaurant-booking", "fs-uuid-3", &hooks, &fs_fail_actions) == -1);
    GCLU_CHECK(strstr(fs_fail.last_text, "8 at 8") == NULL);
    mock_fs_t fs_unterminated = { .inputs = {"book a table", "eight", "eight", "1"}, .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF} };
    GCLU_CHECK(mod_gclu_run_session_with_actions(eng, &fs_unterminated, "demo-bistro", "restaurant-booking", "fs-uuid-4", &hooks, &fs_unterminated_actions) == -1);
    GCLU_CHECK(strstr(fs_unterminated.last_text, "8 at 8") == NULL);
    gclu_engine_destroy(eng);

    /* 2. ESL library integration + host DB resolver test */
    gclu_engine_t *esl_eng = gclu_engine_create(NULL);
    gclu_session_t *esl_sess = NULL;
    gclu_resolver_config_t db_cfg = { .source_kind = GCLU_SOURCE_DB, .db_lookup = db_lookup };
    esl_gclu_transport_t tr = { .send_esl_command = send_esl };
    esl_gclu_action_hooks_t esl_actions = { esl_action };

    esl_parsed_event_t ev;
    const char *park_frame =
        "Event-Name: CHANNEL_PARK\n"
        "Unique-ID: fs-esl-001\n"
        "Caller-Destination-Number: 61390001111\n"
        "Caller-Caller-ID-Number: 0400222333\n"
        "variable_sip_h_X-GCLU-Tenant: demo-bistro\n"
        "variable_sip_h_X-GCLU-Graph: restaurant-booking\n\n";
    GCLU_CHECK(esl_parse_plain_event(park_frame, &ev) == 0);
    GCLU_CHECK(esl_gclu_handle_event_with_actions(esl_eng, &esl_sess, &db_cfg, &ev, &tr, NULL, &esl_actions) == 0);
    GCLU_CHECK(esl_sess != NULL);
    GCLU_CHECK(strstr(last_esl_cmd, "sendmsg fs-esl-001") != NULL);

    const char *sp_frame = "Event-Name: DETECTED_SPEECH\nUnique-ID: fs-esl-001\nSpeech-Text: book a table\n\n";
    GCLU_CHECK(esl_parse_plain_event(sp_frame, &ev) == 0);
    GCLU_CHECK(esl_gclu_handle_event(esl_eng, &esl_sess, &db_cfg, &ev, &tr, NULL) == 0);
    GCLU_CHECK(strstr(last_esl_cmd, "How many guests") != NULL);

    const char *bye_frame = "Event-Name: CHANNEL_DESTROY\nUnique-ID: fs-esl-001\n\n";
    GCLU_CHECK(esl_parse_plain_event(bye_frame, &ev) == 0);
    GCLU_CHECK(esl_gclu_handle_event(esl_eng, &esl_sess, &db_cfg, &ev, &tr, NULL) == 0);
    GCLU_CHECK(esl_sess == NULL);
    GCLU_CHECK(esl_cmds >= 2);

    /* Action dispatch is explicit in the ESL adapter and failure is propagated. */
    char order_path[512];
    snprintf(order_path, sizeof(order_path), "%s/order-status-ivr.gclu.json", GCLU_EXAMPLES_DIR);
    GCLU_CHECK(gclu_engine_load_graph_file(esl_eng, order_path, NULL) == 0);
    esl_parsed_event_t action_ev = {0};
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "CHANNEL_PARK");
    snprintf(action_ev.unique_id, sizeof(action_ev.unique_id), "fs-order-001");
    snprintf(action_ev.tenant, sizeof(action_ev.tenant), "demo-retail");
    snprintf(action_ev.graph_id, sizeof(action_ev.graph_id), "order-status-ivr");
    GCLU_CHECK(esl_gclu_handle_event(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL) == 0);
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "DETECTED_SPEECH");
    snprintf(action_ev.speech_text, sizeof(action_ev.speech_text), "123456");
    GCLU_CHECK(esl_gclu_handle_event_with_actions(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL, &esl_actions) == 0);
    GCLU_CHECK(esl_sess != NULL);
    gclu_session_end(esl_sess); esl_sess = NULL;
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "CHANNEL_PARK");
    GCLU_CHECK(esl_gclu_handle_event(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL) == 0);
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "DETECTED_SPEECH");
    GCLU_CHECK(esl_gclu_handle_event(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL) == 0);
    GCLU_CHECK(strstr(last_esl_cmd, "could not find order") != NULL);
    gclu_session_end(esl_sess);
    esl_sess = NULL;
    esl_gclu_action_hooks_t fail_actions = { esl_action_fail };
    esl_gclu_action_hooks_t unterminated_actions = { esl_action_unterminated };
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "CHANNEL_PARK");
    GCLU_CHECK(esl_gclu_handle_event(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL) == 0);
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "DETECTED_SPEECH");
    GCLU_CHECK(esl_gclu_handle_event_with_actions(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL, &fail_actions) == 0);
    GCLU_CHECK(strstr(last_esl_cmd, "could not find order") != NULL);
    gclu_session_end(esl_sess); esl_sess = NULL;
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "CHANNEL_PARK");
    GCLU_CHECK(esl_gclu_handle_event(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL) == 0);
    snprintf(action_ev.event_name, sizeof(action_ev.event_name), "DETECTED_SPEECH");
    GCLU_CHECK(esl_gclu_handle_event_with_actions(esl_eng, &esl_sess, NULL, &action_ev, &tr, NULL, &unterminated_actions) == 0);
    GCLU_CHECK(strstr(last_esl_cmd, "could not find order") != NULL);
    gclu_session_end(esl_sess);
    gclu_engine_destroy(esl_eng);

    printf("[PASS] FreeSWITCH mod_gclu + ESL E2E tests passed.\n");
    return 0;
}
