#include "gclu_core.h"
#include "gclu_resolver.h"
#include <stdio.h>
#include <string.h>

typedef struct {
    void (*push_event)(void *gw_ctx, const char *plugin_name, const char *session_id, const char *event_json);
    void (*notify_event_bus)(void *gw_ctx, const char *event_json);
} janus_gclu_bus_t;

int janus_gclu_on_session_start(gclu_engine_t *eng, const gclu_resolver_config_t *rcfg, const gclu_call_attrs_t *attrs,
                                const janus_gclu_bus_t *bus, void *gw_ctx, gclu_session_t **out_sess) {
    if (!eng || !attrs || !out_sess) return -1;
    if (rcfg && (rcfg->config_file_path || rcfg->url_template || rcfg->db_lookup)) {
        if (gclu_resolve_and_load_graph(eng, rcfg, attrs) != 0) return -1;
    }
    *out_sess = gclu_session_start(eng, attrs->tenant, attrs->graph_id, attrs->call_id);
    if (!*out_sess) return -1;
    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));
    if (gclu_session_step(*out_sess, GCLU_INPUT_EVENT, "session.start", &res) != 0) return -1;

    char ev[512];
    snprintf(ev, sizeof(ev), "{\"janus\":\"event\",\"plugindata\":{\"plugin\":\"janus.plugin.gclu\",\"node\":\"%s\",\"text\":\"%s\"}}",
             res.current_node_id ? res.current_node_id : "", res.response_text ? res.response_text : "");
    if (bus && bus->push_event) bus->push_event(gw_ctx, "janus.plugin.gclu", attrs->call_id, ev);
    if (bus && bus->notify_event_bus) bus->notify_event_bus(gw_ctx, ev);
    return 0;
}

int janus_gclu_on_datachannel(gclu_session_t *sess, gclu_input_kind_t kind, const char *payload,
                              const janus_gclu_bus_t *bus, void *gw_ctx, const char *session_id,
                              char *out_dc_json, size_t out_sz) {
    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));
    if (gclu_session_step(sess, kind, payload, &res) != 0) return -1;
    snprintf(out_dc_json, out_sz, "{\"node\":\"%s\",\"outcome\":%d,\"text\":\"%s\"}",
             res.current_node_id ? res.current_node_id : "",
             (int)res.outcome,
             res.response_text ? res.response_text : "");
    if (bus && bus->push_event) bus->push_event(gw_ctx, "janus.plugin.gclu", session_id, out_dc_json);
    if (bus && bus->notify_event_bus) bus->notify_event_bus(gw_ctx, out_dc_json);
    return 0;
}
