#include "mod_gclu.h"
#include <stdio.h>
#include <string.h>

static int payload_framed(const char *p, size_t cap) {
    const char *end = (const char *)memchr(p, '\0', cap);
    if (!end || p[0] != '{') return 0;
    while (end > p && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\r' || end[-1] == '\n')) --end;
    return end > p && end[-1] == '}';
}

int mod_gclu_run_session_with_actions(gclu_engine_t *eng, void *fs_sess, const char *tenant, const char *graph, const char *uuid, const fs_gclu_hooks_t *hooks, const fs_gclu_action_hooks_t *action_hooks) {
    if (!eng || !hooks || !hooks->recv) return -1;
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
            char payload[1024] = {0};
            int dispatched = res.action_id && action_hooks && action_hooks->dispatch_action &&
                action_hooks->dispatch_action(fs_sess, res.action_id, payload, sizeof(payload)) == 0;
            int terminated = memchr(payload, '\0', sizeof(payload)) != NULL;
            payload[sizeof(payload) - 1] = '\0';
            dispatched = dispatched && terminated && payload_framed(payload, sizeof(payload));
            if (!dispatched) {
                snprintf(payload, sizeof(payload), "{\"status\":\"error\",\"reason\":\"dispatch_failed\"}");
            }
            if (gclu_session_action_result(s, dispatched, payload, &res) != 0) { gclu_session_end(s); return -1; }
            if (!dispatched) {
                if (res.response_text && res.response_text[0] && hooks->speak)
                    hooks->speak(fs_sess, res.response_text, res.barge_in);
                gclu_session_end(s);
                return -1;
            }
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

int mod_gclu_run_session(gclu_engine_t *eng, void *fs_sess, const char *tenant, const char *graph, const char *uuid, const fs_gclu_hooks_t *hooks) {
    return mod_gclu_run_session_with_actions(eng, fs_sess, tenant, graph, uuid, hooks, NULL);
}
