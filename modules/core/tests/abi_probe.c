#include <stddef.h>
#include <stdio.h>
#include "gclu_core.h"
#include "gclu_resolver.h"

#define FIELD(type, name) printf("field %s %zu\n", #name, offsetof(type, name))

int main(void) {
    printf("size gclu_runtime_config_t %zu %zu\n", sizeof(gclu_runtime_config_t), _Alignof(gclu_runtime_config_t));
    FIELD(gclu_runtime_config_t, jepa_endpoint);
    FIELD(gclu_runtime_config_t, jepa_timeout_ms);
    FIELD(gclu_runtime_config_t, jepa_min_conf);
    FIELD(gclu_runtime_config_t, jepa_min_margin);
    printf("size gclu_turn_result_t %zu %zu\n", sizeof(gclu_turn_result_t), _Alignof(gclu_turn_result_t));
    FIELD(gclu_turn_result_t, outcome);
    FIELD(gclu_turn_result_t, current_node_id);
    FIELD(gclu_turn_result_t, response_text);
    FIELD(gclu_turn_result_t, audio_ref);
    FIELD(gclu_turn_result_t, action_id);
    FIELD(gclu_turn_result_t, transfer_target);
    FIELD(gclu_turn_result_t, barge_in);
    FIELD(gclu_turn_result_t, used_jepa_fallback);
    printf("size gclu_call_attrs_t %zu %zu\n", sizeof(gclu_call_attrs_t), _Alignof(gclu_call_attrs_t));
    FIELD(gclu_call_attrs_t, did);
    FIELD(gclu_call_attrs_t, ani);
    FIELD(gclu_call_attrs_t, tenant);
    FIELD(gclu_call_attrs_t, graph_id);
    FIELD(gclu_call_attrs_t, call_id);
    FIELD(gclu_call_attrs_t, header_keys);
    FIELD(gclu_call_attrs_t, header_vals);
    FIELD(gclu_call_attrs_t, header_count);
    printf("size gclu_resolver_config_t %zu %zu\n", sizeof(gclu_resolver_config_t), _Alignof(gclu_resolver_config_t));
    FIELD(gclu_resolver_config_t, source_kind);
    FIELD(gclu_resolver_config_t, config_file_path);
    FIELD(gclu_resolver_config_t, url_template);
    FIELD(gclu_resolver_config_t, http_timeout_ms);
    FIELD(gclu_resolver_config_t, db_ctx);
    FIELD(gclu_resolver_config_t, db_lookup);
    printf("enum input %d %d %d\n", GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF, GCLU_INPUT_EVENT);
    printf("enum outcome %d %d %d %d %d\n", GCLU_OUTCOME_CONTINUE, GCLU_OUTCOME_ACTION,
           GCLU_OUTCOME_TRANSFER, GCLU_OUTCOME_TERMINAL, GCLU_OUTCOME_ERROR);
    printf("enum source %d %d %d\n", GCLU_SOURCE_FILE, GCLU_SOURCE_DB, GCLU_SOURCE_HTTP);
    return 0;
}
