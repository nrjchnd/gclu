#include "asterisk_gclu.h"
#include <string.h>

int app_gclu_exec(void *chan_ctx, const char *tenant_id, const char *graph_id, const char *call_id, const ast_gclu_hooks_t *hooks) {
    gclu_engine_t *engine = res_gclu_engine();
    if (!engine || !hooks || !hooks->play_prompt || !hooks->recv_input) return -1;

    gclu_session_t *sess = gclu_session_start(engine, tenant_id, graph_id, call_id);
    if (!sess) return -1;

    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));
    if (gclu_session_step(sess, GCLU_INPUT_EVENT, "session.start", &res) != 0) {
        gclu_session_end(sess);
        return -1;
    }

    int max_turns = 32;
    while (max_turns-- > 0) {
        if (res.response_text && res.response_text[0] != '\0') {
            hooks->play_prompt(chan_ctx, res.response_text, res.audio_ref, res.barge_in);
        }

        if (res.outcome == GCLU_OUTCOME_TERMINAL) {
            gclu_session_end(sess);
            return 0;
        }
        if (res.outcome == GCLU_OUTCOME_TRANSFER) {
            if (hooks->transfer_call && res.transfer_target) {
                hooks->transfer_call(chan_ctx, res.transfer_target);
            }
            gclu_session_end(sess);
            return 0;
        }
        if (res.outcome == GCLU_OUTCOME_ACTION) {
            char resp_buf[1024] = "{}" ;
            int ok = 0;
            if (hooks->http_request) {
                ok = (hooks->http_request("POST", res.action_id ? res.action_id : "", "{}", 2000, resp_buf, sizeof(resp_buf)) == 0);
            }
            if (gclu_session_action_result(sess, ok, resp_buf, &res) != 0) {
                gclu_session_end(sess);
                return -1;
            }
            continue;
        }

        gclu_input_kind_t in_kind = GCLU_INPUT_SPEECH;
        char in_buf[512] = {0};
        if (hooks->recv_input(chan_ctx, &in_kind, in_buf, sizeof(in_buf)) != 0) {
            gclu_session_end(sess);
            return -1;
        }
        if (gclu_session_step(sess, in_kind, in_buf, &res) != 0) {
            gclu_session_end(sess);
            return -1;
        }
    }

    gclu_session_end(sess);
    return -1;
}
