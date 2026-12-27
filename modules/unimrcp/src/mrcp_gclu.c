#include "gclu_core.h"
#include "gclu_resolver.h"
#include <stdio.h>
#include <string.h>

typedef struct {
    void (*emit_mrcp_event)(void *ctx, const char *event_name, const char *channel_id, const char *payload);
} mrcp_gclu_bus_t;

int mrcp_gclu_build_srgs(const char *node_id, char *out_xml, size_t out_sz) {
    if (!node_id || !out_xml || out_sz == 0) return -1;
    snprintf(out_xml, out_sz, "<grammar root=\"%s\" version=\"1.0\"><rule id=\"%s\"><one-of><item>confirm</item></one-of></rule></grammar>", node_id, node_id);
    return 0;
}

int mrcp_gclu_on_channel_create(gclu_engine_t *eng, const gclu_resolver_config_t *rcfg, const gclu_call_attrs_t *attrs,
                                const mrcp_gclu_bus_t *bus, void *ctx, gclu_session_t **out_sess) {
    if (!eng || !attrs || !out_sess) return -1;
    if (rcfg && (rcfg->config_file_path || rcfg->url_template || rcfg->db_lookup)) {
        if (gclu_resolve_and_load_graph(eng, rcfg, attrs) != 0) return -1;
    }
    *out_sess = gclu_session_start(eng, attrs->tenant, attrs->graph_id, attrs->call_id);
    if (!*out_sess) return -1;
    if (bus && bus->emit_mrcp_event) bus->emit_mrcp_event(ctx, "MRCP_CHANNEL_CREATE", attrs->call_id, attrs->graph_id);
    return 0;
}

int mrcp_gclu_handle_nlsml(gclu_session_t *sess, const char *nlsml_input, const mrcp_gclu_bus_t *bus, void *ctx,
                          const char *channel_id, gclu_turn_result_t *out_res) {
    const char *start = strstr(nlsml_input, "<input>");
    const char *end = start ? strstr(start, "</input>") : NULL;
    char buf[256] = {0};
    int rc;
    if (start && end && (size_t)(end - (start + 7)) < sizeof(buf)) {
        size_t len = (size_t)(end - (start + 7));
        memcpy(buf, start + 7, len);
        buf[len] = '\0';
        rc = gclu_session_step(sess, GCLU_INPUT_SPEECH, buf, out_res);
    } else {
        rc = gclu_session_step(sess, GCLU_INPUT_SPEECH, nlsml_input, out_res);
    }
    if (rc == 0 && bus && bus->emit_mrcp_event) {
        bus->emit_mrcp_event(ctx, "MRCP_RECOGNIZE_COMPLETE", channel_id, out_res->current_node_id);
    }
    return rc;
}
