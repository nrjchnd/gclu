#include "esl_gclu.h"
#include <stdio.h>
#include <string.h>

static void copy_hdr(const char *line, const char *prefix, char *dst, size_t dst_sz) {
    size_t plen = strlen(prefix);
    if (strncmp(line, prefix, plen) == 0) {
        const char *val = line + plen;
        while (*val == ' ' || *val == '\t') ++val;
        snprintf(dst, dst_sz, "%s", val);
        size_t len = strlen(dst);
        while (len > 0 && (dst[len - 1] == '\r' || dst[len - 1] == '\n')) dst[--len] = '\0';
    }
}

int esl_parse_plain_event(const char *raw_frame, esl_parsed_event_t *out_evt) {
    if (!raw_frame || !out_evt) return -1;
    memset(out_evt, 0, sizeof(*out_evt));
    const char *p = raw_frame;
    while (*p) {
        const char *nl = strchr(p, '\n');
        char line[1024];
        size_t len = nl ? (size_t)(nl - p) : strlen(p);
        if (len >= sizeof(line)) len = sizeof(line) - 1;
        memcpy(line, p, len);
        line[len] = '\0';

        copy_hdr(line, "Event-Name:", out_evt->event_name, sizeof(out_evt->event_name));
        copy_hdr(line, "Unique-ID:", out_evt->unique_id, sizeof(out_evt->unique_id));
        copy_hdr(line, "Caller-Destination-Number:", out_evt->did, sizeof(out_evt->did));
        copy_hdr(line, "Caller-Caller-ID-Number:", out_evt->ani, sizeof(out_evt->ani));
        copy_hdr(line, "variable_sip_h_X-GCLU-Tenant:", out_evt->tenant, sizeof(out_evt->tenant));
        copy_hdr(line, "variable_sip_h_X-GCLU-Graph:", out_evt->graph_id, sizeof(out_evt->graph_id));
        copy_hdr(line, "DTMF-Digit:", out_evt->dtmf_digit, sizeof(out_evt->dtmf_digit));
        copy_hdr(line, "Speech-Text:", out_evt->speech_text, sizeof(out_evt->speech_text));

        if (!nl) break;
        p = nl + 1;
    }
    return out_evt->event_name[0] ? 0 : -1;
}

int esl_format_sendmsg(const char *uuid, const char *app_name, const char *app_arg, char *out_buf, size_t out_sz) {
    if (!uuid || !app_name || !out_buf || out_sz == 0) return -1;
    snprintf(out_buf, out_sz,
             "sendmsg %s\ncall-command: execute\nexecute-app-name: %s\nexecute-app-arg: %s\n\n",
             uuid, app_name, app_arg ? app_arg : "");
    return 0;
}

static int payload_framed(const char *p, size_t cap) {
    const char *end = (const char *)memchr(p, '\0', cap);
    if (!end || p[0] != '{') return 0;
    while (end > p && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\r' || end[-1] == '\n')) --end;
    return end > p && end[-1] == '}';
}

int esl_gclu_handle_event_with_actions(gclu_engine_t *engine, gclu_session_t **io_session, const gclu_resolver_config_t *resolver_cfg,
                          const esl_parsed_event_t *evt, const esl_gclu_transport_t *transport, void *esl_conn,
                          const esl_gclu_action_hooks_t *action_hooks) {
    if (!engine || !io_session || !evt || !transport || !transport->send_esl_command) return -1;

    gclu_turn_result_t res;
    memset(&res, 0, sizeof(res));

    if (strcmp(evt->event_name, "CHANNEL_PARK") == 0) {
        if (resolver_cfg && (resolver_cfg->config_file_path || resolver_cfg->url_template || resolver_cfg->db_lookup)) {
            gclu_call_attrs_t attrs = {
                .did = evt->did, .ani = evt->ani, .tenant = evt->tenant,
                .graph_id = evt->graph_id, .call_id = evt->unique_id
            };
            if (gclu_resolve_and_load_graph(engine, resolver_cfg, &attrs) != 0) return -1;
        }
        *io_session = gclu_session_start(engine, evt->tenant, evt->graph_id, evt->unique_id);
        if (!*io_session) return -1;
        if (gclu_session_step(*io_session, GCLU_INPUT_EVENT, "session.start", &res) != 0) return -1;
    } else if (strcmp(evt->event_name, "CHANNEL_DESTROY") == 0) {
        if (*io_session) { gclu_session_end(*io_session); *io_session = NULL; }
        return 0;
    } else {
        if (!*io_session) return -1;
        gclu_input_kind_t kind = evt->dtmf_digit[0] ? GCLU_INPUT_DTMF : GCLU_INPUT_SPEECH;
        const char *input = evt->dtmf_digit[0] ? evt->dtmf_digit : evt->speech_text;
        if (gclu_session_step(*io_session, kind, input, &res) != 0) return -1;
    }

    char cmd[1024];
    if (res.response_text && res.response_text[0]) {
        esl_format_sendmsg(evt->unique_id, "speak", res.response_text, cmd, sizeof(cmd));
        transport->send_esl_command(esl_conn, cmd);
    }
    if (res.outcome == GCLU_OUTCOME_ACTION) {
        char payload[1024] = {0};
        int dispatched = res.action_id && action_hooks && action_hooks->dispatch_action &&
            action_hooks->dispatch_action(esl_conn, res.action_id, payload, sizeof(payload)) == 0;
        int terminated = memchr(payload, '\0', sizeof(payload)) != NULL;
        payload[sizeof(payload) - 1] = '\0';
        dispatched = dispatched && terminated && payload_framed(payload, sizeof(payload));
        if (!dispatched) snprintf(payload, sizeof(payload), "{\"status\":\"error\",\"reason\":\"dispatch_failed\"}");
        if (gclu_session_action_result(*io_session, dispatched, payload, &res) != 0) return -1;
        if (res.response_text && res.response_text[0]) {
            esl_format_sendmsg(evt->unique_id, "speak", res.response_text, cmd, sizeof(cmd));
            transport->send_esl_command(esl_conn, cmd);
        }
    } else if (res.outcome == GCLU_OUTCOME_TRANSFER && res.transfer_target) {
        esl_format_sendmsg(evt->unique_id, "transfer", res.transfer_target, cmd, sizeof(cmd));
        transport->send_esl_command(esl_conn, cmd);
    }
    return 0;
}

int esl_gclu_handle_event(gclu_engine_t *engine, gclu_session_t **io_session, const gclu_resolver_config_t *resolver_cfg,
                          const esl_parsed_event_t *evt, const esl_gclu_transport_t *transport, void *esl_conn) {
    return esl_gclu_handle_event_with_actions(engine, io_session, resolver_cfg, evt, transport, esl_conn, NULL);
}
