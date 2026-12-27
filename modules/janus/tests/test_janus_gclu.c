#include "gclu_core.h"
#include "gclu_resolver.h"
#include "../../core/tests/check.h"
#include <stdio.h>
#include <string.h>

typedef struct {
    void (*push_event)(void *gw_ctx, const char *plugin_name, const char *session_id, const char *event_json);
    void (*notify_event_bus)(void *gw_ctx, const char *event_json);
} janus_gclu_bus_t;

int janus_gclu_on_session_start(gclu_engine_t *eng, const gclu_resolver_config_t *rcfg, const gclu_call_attrs_t *attrs,
                                const janus_gclu_bus_t *bus, void *gw_ctx, gclu_session_t **out_sess);
int janus_gclu_on_datachannel(gclu_session_t *sess, gclu_input_kind_t kind, const char *payload,
                              const janus_gclu_bus_t *bus, void *gw_ctx, const char *session_id,
                              char *out_dc_json, size_t out_sz);

static int janus_bus_events = 0;
static void on_janus_push(void *ctx, const char *p, const char *sid, const char *json) { (void)ctx; (void)p; (void)sid; (void)json; janus_bus_events++; }
static void on_janus_notify(void *ctx, const char *json) { (void)ctx; (void)json; janus_bus_events++; }

int main(void) {
    const char *cfg_path = "/tmp/janus_routes.json";
#if defined(_WIN32)
    cfg_path = "janus_routes.json";
#endif
    FILE *fp = fopen(cfg_path, "wb");
    GCLU_CHECK(fp != NULL);
    fprintf(fp, "{\"routes\":{\"demo-bistro\":\"%s/restaurant-booking.gclu.json\"}}", GCLU_EXAMPLES_DIR);
    fclose(fp);

    gclu_engine_t *eng = gclu_engine_create(NULL);
    gclu_resolver_config_t rcfg = { .source_kind = GCLU_SOURCE_FILE, .config_file_path = cfg_path };
    gclu_call_attrs_t attrs = { .did = "webrtc", .tenant = "demo-bistro", .graph_id = "restaurant-booking", .call_id = "janus-1" };
    janus_gclu_bus_t bus = { on_janus_push, on_janus_notify };

    gclu_session_t *s = NULL;
    GCLU_CHECK(janus_gclu_on_session_start(eng, &rcfg, &attrs, &bus, NULL, &s) == 0);
    GCLU_CHECK(s != NULL);

    char dc[512];
    GCLU_CHECK(janus_gclu_on_datachannel(s, GCLU_INPUT_SPEECH, "book a table", &bus, NULL, "janus-1", dc, sizeof(dc)) == 0);
    GCLU_CHECK(strstr(dc, "\"node\":\"n_collect_party_size\"") != NULL);
    GCLU_CHECK(janus_bus_events == 4);

    gclu_session_end(s);
    gclu_engine_destroy(eng);
    remove(cfg_path);
    printf("[PASS] Janus Gateway plugin + event bus + resolver E2E test passed.\n");
    return 0;
}
