#include "gclu_core.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int mrcp_gclu_build_srgs(const char *node_id, char *out_xml, size_t out_sz);
int mrcp_gclu_handle_nlsml(gclu_session_t *sess, const char *nlsml_input, gclu_turn_result_t *out_res);

int main(void) {
    gclu_engine_t *eng = gclu_engine_create(NULL);
    char path[512];
    snprintf(path, sizeof(path), "%s/order-status-ivr.gclu.json", GCLU_EXAMPLES_DIR);
    assert(gclu_engine_load_graph_file(eng, path, NULL) == 0);

    gclu_session_t *s = gclu_session_start(eng, "demo-retail", "order-status-ivr", "mrcp-1");
    assert(s != NULL);

    char srgs[512];
    assert(mrcp_gclu_build_srgs("n_welcome", srgs, sizeof(srgs)) == 0);
    assert(strstr(srgs, "<grammar root=\"n_welcome\"") != NULL);

    gclu_turn_result_t res;
    assert(mrcp_gclu_handle_nlsml(s, "<result><interpretation><input>123456</input></interpretation></result>", &res) == 0);
    assert(res.outcome == GCLU_OUTCOME_ACTION);
    assert(strcmp(res.action_id, "act_lookup_order") == 0);

    gclu_session_end(s);
    gclu_engine_destroy(eng);
    printf("[PASS] UniMRCP adapter E2E test passed.\n");
    return 0;
}
