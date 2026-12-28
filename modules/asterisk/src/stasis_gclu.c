#include "asterisk_stasis_gclu.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_STASIS_SESSIONS 64

typedef struct {
    char            channel_id[128];
    gclu_session_t *session;
    int             active;
} stasis_session_entry_t;

struct stasis_gclu_app {
    gclu_engine_t          *engine;
    gclu_resolver_config_t  resolver_cfg;
    stasis_bus_sink_t       sink;
    void                   *bus_ctx;
    stasis_session_entry_t  sessions[MAX_STASIS_SESSIONS];
};

static stasis_session_entry_t *find_slot(stasis_gclu_app_t *app, const char *channel_id, int create) {
    stasis_session_entry_t *free_slot = NULL;
    for (int i = 0; i < MAX_STASIS_SESSIONS; ++i) {
        if (app->sessions[i].active && strcmp(app->sessions[i].channel_id, channel_id) == 0) {
            return &app->sessions[i];
        }
        if (!app->sessions[i].active && !free_slot) {
            free_slot = &app->sessions[i];
        }
    }
    if (create && free_slot) {
        memset(free_slot, 0, sizeof(*free_slot));
        snprintf(free_slot->channel_id, sizeof(free_slot->channel_id), "%s", channel_id);
        free_slot->active = 1;
        return free_slot;
    }
    return NULL;
}

static void publish_turn_to_stasis(stasis_gclu_app_t *app, const char *channel_id, const gclu_turn_result_t *res) {
    if (app->sink.publish_stasis_topic) {
        char msg[1024];
        snprintf(msg, sizeof(msg),
                 "{\"type\":\"gclu.transition\",\"channel_id\":\"%s\",\"node_id\":\"%s\",\"outcome\":%d}",
                 channel_id, res->current_node_id ? res->current_node_id : "", (int)res->outcome);
        app->sink.publish_stasis_topic(app->bus_ctx, "stasis:gclu", msg);
    }
    if (res->response_text && res->response_text[0] && app->sink.ari_play) {
        app->sink.ari_play(app->bus_ctx, channel_id, res->response_text, res->barge_in);
    }
    if (res->outcome == GCLU_OUTCOME_TRANSFER && res->transfer_target && app->sink.ari_redirect) {
        app->sink.ari_redirect(app->bus_ctx, channel_id, res->transfer_target);
    }
}

stasis_gclu_app_t *stasis_gclu_create(gclu_engine_t *engine, const gclu_resolver_config_t *resolver_cfg, const stasis_bus_sink_t *sink, void *bus_ctx) {
    if (!engine || !sink) return NULL;
    stasis_gclu_app_t *app = (stasis_gclu_app_t *)calloc(1, sizeof(stasis_gclu_app_t));
    if (!app) return NULL;
    app->engine = engine;
    if (resolver_cfg) app->resolver_cfg = *resolver_cfg;
    app->sink = *sink;
    app->bus_ctx = bus_ctx;
    return app;
}

int stasis_gclu_dispatch_event(stasis_gclu_app_t *app, const stasis_bus_event_t *evt) {
    if (!app || !evt || !evt->channel_id) return -1;

    if (evt->type == STASIS_EVT_START) {
        gclu_call_attrs_t attrs = {
            .did = evt->did,
            .ani = evt->ani,
            .tenant = evt->tenant,
            .graph_id = evt->graph_id,
            .call_id = evt->channel_id,
            .header_keys = evt->header_keys,
            .header_vals = evt->header_vals,
            .header_count = evt->header_count
        };
        if (app->resolver_cfg.config_file_path || app->resolver_cfg.url_template || app->resolver_cfg.db_lookup) {
            if (gclu_resolve_and_load_graph(app->engine, &app->resolver_cfg, &attrs) != 0) return -1;
        }
        stasis_session_entry_t *slot = find_slot(app, evt->channel_id, 1);
        if (!slot) return -1;
        slot->session = gclu_session_start(app->engine, evt->tenant, evt->graph_id, evt->channel_id);
        if (!slot->session) { slot->active = 0; return -1; }

        gclu_turn_result_t res;
        memset(&res, 0, sizeof(res));
        if (gclu_session_step(slot->session, GCLU_INPUT_EVENT, "session.start", &res) != 0) return -1;
        publish_turn_to_stasis(app, evt->channel_id, &res);
        return 0;
    }

    stasis_session_entry_t *slot = find_slot(app, evt->channel_id, 0);
    if (!slot || !slot->session) return -1;

    if (evt->type == STASIS_EVT_END) {
        gclu_session_end(slot->session);
        slot->session = NULL;
        slot->active = 0;
        return 0;
    }

    gclu_input_kind_t kind = (evt->type == STASIS_EVT_CHANNEL_DTMF_RECEIVED) ? GCLU_INPUT_DTMF : GCLU_INPUT_SPEECH;
    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));
    if (gclu_session_step(slot->session, kind, evt->payload ? evt->payload : "", &res) != 0) return -1;
    publish_turn_to_stasis(app, evt->channel_id, &res);

    if (res.outcome == GCLU_OUTCOME_ACTION) {
        gclu_action_descriptor_t desc;
        memset(&desc, 0, sizeof(desc));
        char resp[1024] = "{}";
        gclu_action_status_t status = GCLU_ACTION_STATUS_REJECTED;
        int desc_rc = gclu_session_get_action_descriptor(slot->session, GCLU_ACTION_ABI_V1, &desc);
        if (desc_rc == GCLU_OK && desc.authorized && app->sink.http_action) {
            const char *target = (desc.endpoint && desc.endpoint[0] != '\0')
                                     ? desc.endpoint
                                     : (desc.action_id ? desc.action_id : "");
            if (app->sink.http_action(
                    desc.method ? desc.method : "POST",
                    target,
                    desc.payload_json ? desc.payload_json : "{}",
                    (int)(desc.timeout_ms ? desc.timeout_ms : 2000),
                    resp,
                    sizeof(resp)) == 0) {
                status = GCLU_ACTION_STATUS_CONFIRMED;
            }
        }
        /* Re-check slot activity in case hangup cancelled the session during dispatch. */
        if (!slot->active || !slot->session) return -1;
        if (desc.operation_id && desc.operation_id[0] != '\0') {
            gclu_action_result_v2_t v2 = {
                .struct_version = GCLU_ACTION_ABI_V1,
                .operation_id = desc.operation_id,
                .status = status,
                .payload_json = resp
            };
            if (gclu_session_submit_action_result(slot->session, &v2, &res) != 0) return -1;
        } else {
            if (gclu_session_action_result(slot->session, status == GCLU_ACTION_STATUS_CONFIRMED ? 1 : 0, resp, &res) != 0) return -1;
        }
        publish_turn_to_stasis(app, evt->channel_id, &res);
    }
    return 0;
}

void stasis_gclu_destroy(stasis_gclu_app_t *app) {
    if (!app) return;
    for (int i = 0; i < MAX_STASIS_SESSIONS; ++i) {
        if (app->sessions[i].active && app->sessions[i].session) {
            gclu_session_end(app->sessions[i].session);
        }
    }
    free(app);
}
