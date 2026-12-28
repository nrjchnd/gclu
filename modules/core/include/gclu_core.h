#ifndef GCLU_CORE_H
#define GCLU_CORE_H

#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32) && defined(GCLU_SHARED)
  #ifdef GCLU_EXPORTS
    #define GCLU_API __declspec(dllexport)
  #else
    #define GCLU_API __declspec(dllimport)
  #endif
#else
  #define GCLU_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct gclu_engine gclu_engine_t;
typedef struct gclu_session gclu_session_t;

typedef enum {
    GCLU_INPUT_SPEECH = 0,
    GCLU_INPUT_DTMF   = 1,
    GCLU_INPUT_EVENT  = 2
} gclu_input_kind_t;

typedef enum {
    GCLU_OUTCOME_CONTINUE = 0,
    GCLU_OUTCOME_ACTION   = 1,
    GCLU_OUTCOME_TRANSFER = 2,
    GCLU_OUTCOME_TERMINAL = 3,
    GCLU_OUTCOME_ERROR    = -1
} gclu_outcome_t;

typedef struct {
    const char *jepa_endpoint;     /* NULL to disable predictive fallback */
    uint32_t    jepa_timeout_ms;   /* Default: 50 ms */
    float       jepa_min_conf;     /* Default: 0.72 */
    float       jepa_min_margin;   /* Default: 0.15 */
} gclu_runtime_config_t;

typedef struct {
    gclu_outcome_t outcome;
    const char    *current_node_id;
    const char    *response_text;
    const char    *audio_ref;
    const char    *action_id;       /* Set when outcome == GCLU_OUTCOME_ACTION */
    const char    *transfer_target; /* Set when outcome == GCLU_OUTCOME_TRANSFER */
    int            barge_in;
    int            used_jepa_fallback;
} gclu_turn_result_t;

/*
 * Error codes returned by integer-returning API functions:
 *   0  Success
 *  -1  Invalid argument, invalid state, or lookup/transition failure
 *  -2  Graph SHA-256 digest mismatch
 *  -3  Malformed JSON or graph validation error
 *  -4  Memory allocation or resource limit failure
 *
 * Pointer lifetimes:
 *  - Strings in gclu_turn_result_t and pointers returned by
 *    gclu_session_get_revision / gclu_session_get_entity are owned by the
 *    session and remain valid until the next gclu_session_* call on that
 *    session or gclu_session_end(session).
 *  - No C++ exceptions escape the C ABI.
 */
#define GCLU_OK          0
#define GCLU_ERR_INVALID -1
#define GCLU_ERR_DIGEST  -2
#define GCLU_ERR_PARSE   -3
#define GCLU_ERR_NOMEM   -4

/* Engine lifecycle (loads and verifies immutable .gclu.json graphs) */
GCLU_API gclu_engine_t *gclu_engine_create(const gclu_runtime_config_t *config);
GCLU_API int            gclu_engine_load_graph_file(gclu_engine_t *engine, const char *path, const char *expected_sha256);
GCLU_API int            gclu_engine_load_graph_memory(gclu_engine_t *engine, const char *json_utf8, size_t len, const char *expected_sha256);
GCLU_API int            gclu_engine_stage_graph_memory(gclu_engine_t *engine, const char *json_utf8, size_t len, const char *expected_sha256);
GCLU_API int            gclu_engine_activate_revision(gclu_engine_t *engine, const char *tenant_id, const char *graph_id, const char *revision);
GCLU_API void           gclu_engine_destroy(gclu_engine_t *engine);

/* Session lifecycle (pinned to the graph revision active at session start) */
GCLU_API gclu_session_t *gclu_session_start(gclu_engine_t *engine, const char *tenant_id, const char *graph_id, const char *call_id);
GCLU_API int             gclu_session_step(gclu_session_t *session, gclu_input_kind_t kind, const char *input_utf8, gclu_turn_result_t *out_result);
GCLU_API int             gclu_session_action_result(gclu_session_t *session, int success, const char *payload_json, gclu_turn_result_t *out_result);
GCLU_API const char     *gclu_session_get_revision(gclu_session_t *session);
GCLU_API const char     *gclu_session_get_entity(gclu_session_t *session, const char *name);
GCLU_API void            gclu_session_end(gclu_session_t *session);

/* Versioned Action Execution & Correlation API (C02-C04, v1+) */
#define GCLU_ACTION_ABI_V1 1

typedef enum {
    GCLU_ACTION_STATUS_PENDING   = 0,
    GCLU_ACTION_STATUS_CONFIRMED = 1,
    GCLU_ACTION_STATUS_REJECTED  = 2,
    GCLU_ACTION_STATUS_UNKNOWN   = 3
} gclu_action_status_t;

typedef struct {
    uint32_t    struct_version;
    const char *action_id;
    const char *operation_id;
    const char *tenant_id;
    const char *graph_id;
    const char *revision;
    const char *method;
    const char *endpoint;
    const char *payload_json;
    uint32_t    timeout_ms;
    int         is_write;
    int         authorized;
} gclu_action_descriptor_t;

typedef struct {
    uint32_t             struct_version;
    const char          *operation_id;
    gclu_action_status_t status;
    const char          *payload_json;
} gclu_action_result_v2_t;

GCLU_API int gclu_engine_set_write_policy(gclu_engine_t *engine, int allow_writes);
GCLU_API int gclu_session_get_action_descriptor(gclu_session_t *session, uint32_t struct_version, gclu_action_descriptor_t *out_desc);
GCLU_API int gclu_session_submit_action_result(gclu_session_t *session, const gclu_action_result_v2_t *result, gclu_turn_result_t *out_result);

#ifdef __cplusplus
}
#endif

#endif /* GCLU_CORE_H */
