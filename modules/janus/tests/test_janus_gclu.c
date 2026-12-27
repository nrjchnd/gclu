#include "gclu_core.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int janus_gclu_on_datachannel(gclu_session_t *sess, gclu_input_kind_t kind, const char *payload, char *out_dc_json, size_t out_sz);

int main(void) {
    gclu_engine_t *eng = gclu_engine_create(NULL);
    char path[512];
    snprintf(path, sizeof(path), "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
    assert(gclu_engine_load_graph_file(eng, path, NULL) == 0);

    gclu_session_t *s = gclu_session_start(eng, "demo-bistro", "restaurant-booking", "janus-1");
    char dc[512];
    assert(janus_gclu_on_datachannel(s, GCLU_INPUT_SPEECH, "book a table", dc, sizeof(dc)) == 0);
    assert(strstr(dc, "\"node\":\"n_collect_party_size\"") != NULL);

    gclu_session_end(s);
    gclu_engine_destroy(eng);
    printf("[PASS] Janus Gateway plugin E2E test passed.\n");
    return 0;
}
