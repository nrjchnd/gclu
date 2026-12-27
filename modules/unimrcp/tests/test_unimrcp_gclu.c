#include "gclu_core.h"
#include "gclu_resolver.h"
#include "../../core/tests/check.h"
#include <stdio.h>
#include <string.h>

typedef struct {
    void (*emit_mrcp_event)(void *ctx, const char *event_name, const char *channel_id, const char *payload);
} mrcp_gclu_bus_t;

int mrcp_gclu_build_srgs(const char *node_id, char *out_xml, size_t out_sz);
int mrcp_gclu_on_channel_create(gclu_engine_t *eng, const gclu_resolver_config_t *rcfg, const gclu_call_attrs_t *attrs,
                                const mrcp_gclu_bus_t *bus, void *ctx, gclu_session_t **out_sess);
int mrcp_gclu_handle_nlsml(gclu_session_t *sess, const char *nlsml_input, const mrcp_gclu_bus_t *bus, void *ctx,
                          const char *channel_id, gclu_turn_result_t *out_res);

static int mrcp_events = 0;
static void on_mrcp_ev(void *ctx, const char *ev, const char *cid, const char *payload) {
    (void)ctx; (void)ev; (void)cid; (void)payload; mrcp_events++;
}

static int mrcp_db_lookup(void *db_ctx, const gclu_call_attrs_t *attrs, char *out_buf, size_t out_sz, int *out_is_json) {
    (void)db_ctx; (void)attrs;
    *out_is_json = 0;
    snprintf(out_buf, out_sz, "%s/order-status-ivr.gclu.json", GCLU_EXAMPLES_DIR);
    return 0;
}

int main(void) {
    gclu_engine_t *eng = gclu_engine_create(NULL);
    gclu_resolver_config_t rcfg = { .source_kind = GCLU_SOURCE_DB, .db_lookup = mrcp_db_lookup };
    gclu_call_attrs_t attrs = { .did = "61390002222", .tenant = "demo-retail", .graph_id = "order-status-ivr", .call_id = "mrcp-1" };
    mrcp_gclu_bus_t bus = { on_mrcp_ev };

    gclu_session_t *s = NULL;
    GCLU_CHECK(mrcp_gclu_on_channel_create(eng, &rcfg, &attrs, &bus, NULL, &s) == 0);
    GCLU_CHECK(s != NULL);

    char srgs[512];
    GCLU_CHECK(mrcp_gclu_build_srgs("n_welcome", srgs, sizeof(srgs)) == 0);
    GCLU_CHECK(strstr(srgs, "<grammar root=\"n_welcome\"") != NULL);

    gclu_turn_result_t res;
    GCLU_CHECK(mrcp_gclu_handle_nlsml(s, "<result><interpretation><input>123456</input></interpretation></result>", &bus, NULL, "mrcp-1", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_ACTION);
    GCLU_CHECK(strcmp(res.action_id, "act_lookup_order") == 0);
    GCLU_CHECK(mrcp_events == 2);

    gclu_session_end(s);
    gclu_engine_destroy(eng);
    printf("[PASS] UniMRCP adapter + event bus + DB resolver E2E test passed.\n");
    return 0;
}
