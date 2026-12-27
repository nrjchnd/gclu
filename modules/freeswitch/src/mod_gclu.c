#include "gclu_core.h"
#include <stdio.h>
#include <string.h>

typedef struct {
    int (*speak)(void *fs_sess, const char *text, int barge_in);
    int (*recv)(void *fs_sess, gclu_input_kind_t *kind, char *buf, size_t sz);
    void (*esl_emit)(void *fs_sess, const char *event_name, const char *node_id);
} fs_gclu_hooks_t;

int mod_gclu_run_session(gclu_engine_t *eng, void *fs_sess, const char *tenant, const char *graph, const char *uuid, const fs_gclu_hooks_t *hooks) {
    gclu_session_t *s = gclu_session_start(eng, tenant, graph, uuid);
    if (!s) return -1;
    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));
    if (gclu_session_step(s, GCLU_INPUT_EVENT, "session.start", &res) != 0) { gclu_session_end(s); return -1; }

    for (int i = 0; i < 32; ++i) {
        if (hooks->esl_emit) hooks->esl_emit(fs_sess, "gclu::transition", res.current_node_id);
        if (res.response_text && res.response_text[0] && hooks->speak) hooks->speak(fs_sess, res.response_text, res.barge_in);
        if (res.outcome == GCLU_OUTCOME_TERMINAL || res.outcome == GCLU_OUTCOME_TRANSFER) { gclu_session_end(s); return 0; }
        if (res.outcome == GCLU_OUTCOME_ACTION) {
            if (gclu_session_action_result(s, 1, "{\"status\":\"confirmed\"}", &res) != 0) { gclu_session_end(s); return -1; }
            continue;
        }
        gclu_input_kind_t k = GCLU_INPUT_SPEECH;
        char buf[256] = {0};
        if (hooks->recv(fs_sess, &k, buf, sizeof(buf)) != 0) { gclu_session_end(s); return -1; }
        if (gclu_session_step(s, k, buf, &res) != 0) { gclu_session_end(s); return -1; }
    }
    gclu_session_end(s);
    return -1;
}
