#include "asterisk_gclu.h"
#include <stdio.h>

static gclu_engine_t *g_ast_engine = NULL;
static int g_loaded_graphs = 0;

int res_gclu_init(const gclu_runtime_config_t *cfg) {
    if (g_ast_engine) return 0;
    g_ast_engine = gclu_engine_create(cfg);
    g_loaded_graphs = 0;
    return g_ast_engine ? 0 : -1;
}

int res_gclu_load_graph(const char *path, const char *expected_sha256) {
    if (!g_ast_engine) return -1;
    int rc = gclu_engine_load_graph_file(g_ast_engine, path, expected_sha256);
    if (rc == 0) ++g_loaded_graphs;
    return rc;
}

gclu_engine_t *res_gclu_engine(void) {
    return g_ast_engine;
}

void res_gclu_cli_status(char *buf, size_t buf_sz) {
    if (!buf || buf_sz == 0) return;
    snprintf(buf, buf_sz, "res_gclu: engine=%s loaded_graphs=%d",
             g_ast_engine ? "active" : "stopped", g_loaded_graphs);
}

void res_gclu_shutdown(void) {
    if (g_ast_engine) {
        gclu_engine_destroy(g_ast_engine);
        g_ast_engine = NULL;
        g_loaded_graphs = 0;
    }
}
