#ifndef ASTERISK_STASIS_GCLU_H
#define ASTERISK_STASIS_GCLU_H

#include "gclu_core.h"
#include "gclu_resolver.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    STASIS_EVT_START = 0,
    STASIS_EVT_CHANNEL_DTMF_RECEIVED = 1,
    STASIS_EVT_CHANNEL_TALKING_FINISHED = 2,
    STASIS_EVT_END = 3
} stasis_event_type_t;

typedef struct {
    stasis_event_type_t type;
    const char         *channel_id;
    const char         *did;
    const char         *ani;
    const char         *tenant;
    const char         *graph_id;
    const char         *payload;      /* DTMF digit, ASR transcript, or NULL */
    const char        **header_keys;
    const char        **header_vals;
    size_t              header_count;
} stasis_bus_event_t;

typedef struct {
    void (*publish_stasis_topic)(void *bus_ctx, const char *topic, const char *event_json);
    void (*ari_play)(void *bus_ctx, const char *channel_id, const char *text, int barge_in);
    void (*ari_redirect)(void *bus_ctx, const char *channel_id, const char *target_uri);
    int  (*http_action)(const char *method, const char *url, const char *body, int timeout_ms, char *resp_buf, size_t resp_sz);
} stasis_bus_sink_t;

typedef struct stasis_gclu_app stasis_gclu_app_t;

stasis_gclu_app_t *stasis_gclu_create(gclu_engine_t *engine, const gclu_resolver_config_t *resolver_cfg, const stasis_bus_sink_t *sink, void *bus_ctx);
int                stasis_gclu_dispatch_event(stasis_gclu_app_t *app, const stasis_bus_event_t *evt);
void               stasis_gclu_destroy(stasis_gclu_app_t *app);

#ifdef __cplusplus
}
#endif

#endif /* ASTERISK_STASIS_GCLU_H */
