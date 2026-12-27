#ifndef ESL_GCLU_H
#define ESL_GCLU_H

#include "gclu_core.h"
#include "gclu_resolver.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    char event_name[64];
    char unique_id[128];
    char did[64];
    char ani[64];
    char tenant[64];
    char graph_id[64];
    char dtmf_digit[16];
    char speech_text[512];
} esl_parsed_event_t;

typedef struct {
    int (*send_esl_command)(void *esl_conn, const char *raw_esl_cmd);
} esl_gclu_transport_t;

typedef struct {
    int (*dispatch_action)(void *esl_conn, const char *action_id, char *payload_json, size_t payload_sz);
} esl_gclu_action_hooks_t;

/* Parse plain-text ESL event frame (Key: Value lines) */
int esl_parse_plain_event(const char *raw_frame, esl_parsed_event_t *out_evt);

/* Build ESL sendmsg execute command for a channel UUID */
int esl_format_sendmsg(const char *uuid, const char *app_name, const char *app_arg, char *out_buf, size_t out_sz);

/* Handle one ESL event against libgclu_core + per-call resolver */
int esl_gclu_handle_event(gclu_engine_t *engine, gclu_session_t **io_session, const gclu_resolver_config_t *resolver_cfg,
                          const esl_parsed_event_t *evt, const esl_gclu_transport_t *transport, void *esl_conn);
int esl_gclu_handle_event_with_actions(gclu_engine_t *engine, gclu_session_t **io_session,
                          const gclu_resolver_config_t *resolver_cfg, const esl_parsed_event_t *evt,
                          const esl_gclu_transport_t *transport, void *esl_conn,
                          const esl_gclu_action_hooks_t *action_hooks);

#ifdef __cplusplus
}
#endif

#endif /* ESL_GCLU_H */
