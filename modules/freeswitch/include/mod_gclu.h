#ifndef MOD_GCLU_H
#define MOD_GCLU_H

#include "gclu_core.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int (*speak)(void *fs_sess, const char *text, int barge_in);
    int (*recv)(void *fs_sess, gclu_input_kind_t *kind, char *buf, size_t sz);
    void (*esl_emit)(void *fs_sess, const char *event_name, const char *node_id);
} fs_gclu_hooks_t;

/* Action callbacks return zero only after success and provide a JSON payload. */
typedef struct {
    int (*dispatch_action)(void *fs_sess, const char *action_id, char *payload_json, size_t payload_sz);
} fs_gclu_action_hooks_t;

int mod_gclu_run_session(gclu_engine_t *eng, void *fs_sess, const char *tenant,
                         const char *graph, const char *uuid, const fs_gclu_hooks_t *hooks);
int mod_gclu_run_session_with_actions(gclu_engine_t *eng, void *fs_sess, const char *tenant,
                                      const char *graph, const char *uuid, const fs_gclu_hooks_t *hooks,
                                      const fs_gclu_action_hooks_t *action_hooks);

#ifdef __cplusplus
}
#endif
#endif
