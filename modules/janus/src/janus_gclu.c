#include "gclu_core.h"
#include <stdio.h>
#include <string.h>

int janus_gclu_on_datachannel(gclu_session_t *sess, gclu_input_kind_t kind, const char *payload, char *out_dc_json, size_t out_sz) {
    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));
    if (gclu_session_step(sess, kind, payload, &res) != 0) return -1;
    snprintf(out_dc_json, out_sz, "{\"node\":\"%s\",\"outcome\":%d,\"text\":\"%s\"}",
             res.current_node_id ? res.current_node_id : "",
             (int)res.outcome,
             res.response_text ? res.response_text : "");
    return 0;
}
