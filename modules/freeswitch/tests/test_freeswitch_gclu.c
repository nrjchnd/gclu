#include "gclu_core.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    int (*speak)(void *fs_sess, const char *text, int barge_in);
    int (*recv)(void *fs_sess, gclu_input_kind_t *kind, char *buf, size_t sz);
    void (*esl_emit)(void *fs_sess, const char *event_name, const char *node_id);
} fs_gclu_hooks_t;

int mod_gclu_run_session(gclu_engine_t *eng, void *fs_sess, const char *tenant, const char *graph, const char *uuid, const fs_gclu_hooks_t *hooks);

typedef struct {
    const char *inputs[4];
    gclu_input_kind_t kinds[4];
    int idx;
    int esl_events;
    char last_text[256];
} mock_fs_t;

static int fs_speak(void *s, const char *t, int b) { (void)b; snprintf(((mock_fs_t *)s)->last_text, 256, "%s", t); return 0; }
static int fs_recv(void *s, gclu_input_kind_t *k, char *buf, size_t sz) {
    mock_fs_t *m = (mock_fs_t *)s;
    if (m->idx >= 4) return -1;
    *k = m->kinds[m->idx];
    snprintf(buf, sz, "%s", m->inputs[m->idx++]);
    return 0;
}
static void fs_esl(void *s, const char *ev, const char *n) { (void)ev; (void)n; ((mock_fs_t *)s)->esl_events++; }

int main(void) {
    gclu_engine_t *eng = gclu_engine_create(NULL);
    char path[512];
    snprintf(path, sizeof(path), "%s/restaurant-booking.gclu.json", GCLU_EXAMPLES_DIR);
    assert(gclu_engine_load_graph_file(eng, path, NULL) == 0);

    mock_fs_t fs = { .inputs = {"book a table", "eight", "eight", "1"}, .kinds = {GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_SPEECH, GCLU_INPUT_DTMF} };
    fs_gclu_hooks_t hooks = { fs_speak, fs_recv, fs_esl };
    assert(mod_gclu_run_session(eng, &fs, "demo-bistro", "restaurant-booking", "fs-uuid-1", &hooks) == 0);
    assert(fs.esl_events >= 5);
    assert(strstr(fs.last_text, "8 at 8") != NULL);
    gclu_engine_destroy(eng);
    printf("[PASS] FreeSWITCH mod_gclu E2E test passed.\n");
    return 0;
}
