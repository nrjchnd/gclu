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
            gclu_action_descriptor_t desc;
            memset(&desc, 0, sizeof(desc));
            char resp_buf[1024] = "{}";
            gclu_action_status_t status = GCLU_ACTION_STATUS_REJECTED;
            int desc_rc = gclu_session_get_action_descriptor(sess, GCLU_ACTION_ABI_V1, &desc);
            if (desc_rc == GCLU_OK && desc.authorized && hooks->http_request) {
                const char *target = (desc.endpoint && desc.endpoint[0] != '\0')
                                         ? desc.endpoint
                                         : (desc.action_id ? desc.action_id : "");
                if (hooks->http_request(
                        desc.method ? desc.method : "POST",
                        target,
                        desc.payload_json ? desc.payload_json : "{}",
                        (int)(desc.timeout_ms ? desc.timeout_ms : 2000),
                        resp_buf,
                        sizeof(resp_buf)) == 0) {
                    status = GCLU_ACTION_STATUS_CONFIRMED;
                }
            }
            if (desc.operation_id && desc.operation_id[0] != '\0') {
                gclu_action_result_v2_t v2 = {
                    .struct_version = GCLU_ACTION_ABI_V1,
                    .operation_id = desc.operation_id,
                    .status = status,
                    .payload_json = resp_buf
                };
                if (gclu_session_submit_action_result(sess, &v2, &res) != 0) {
                    gclu_session_end(sess);
                    return -1;
                }
            } else {
                if (gclu_session_action_result(sess, status == GCLU_ACTION_STATUS_CONFIRMED ? 1 : 0, resp_buf, &res) != 0) {
                    gclu_session_end(sess);
                    return -1;
                }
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
