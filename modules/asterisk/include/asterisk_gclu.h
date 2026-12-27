#ifndef ASTERISK_GCLU_H
#define ASTERISK_GCLU_H

#include "gclu_core.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int (*play_prompt)(void *chan_ctx, const char *text, const char *audio_ref, int barge_in);
    int (*recv_input)(void *chan_ctx, gclu_input_kind_t *out_kind, char *buf, size_t buf_sz);
    int (*transfer_call)(void *chan_ctx, const char *target_uri);
    int (*http_request)(const char *method, const char *url, const char *body_json, int timeout_ms, char *resp_buf, size_t resp_sz);
} ast_gclu_hooks_t;

/* res_gclu: resource / engine lifecycle and CLI operations */
int            res_gclu_init(const gclu_runtime_config_t *cfg);
int            res_gclu_load_graph(const char *path, const char *expected_sha256);
gclu_engine_t *res_gclu_engine(void);
void           res_gclu_cli_status(char *buf, size_t buf_sz);
void           res_gclu_shutdown(void);

/* http_action: non-blocking/bounded-timeout HTTP action dispatcher */
int gclu_http_dispatch_default(const char *method, const char *url, const char *body_json, int timeout_ms, char *resp_buf, size_t resp_sz);

/* app_gclu: dialplan application execution loop */
int app_gclu_exec(void *chan_ctx, const char *tenant_id, const char *graph_id, const char *call_id, const ast_gclu_hooks_t *hooks);

#ifdef __cplusplus
}
#endif

#endif /* ASTERISK_GCLU_H */
