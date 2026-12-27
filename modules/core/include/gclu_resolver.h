#ifndef GCLU_RESOLVER_H
#define GCLU_RESOLVER_H

#include "gclu_core.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    GCLU_SOURCE_FILE = 0,
    GCLU_SOURCE_DB   = 1,
    GCLU_SOURCE_HTTP = 2
} gclu_source_kind_t;

typedef struct {
    const char *did;
    const char *ani;
    const char *tenant;
    const char *graph_id;
    const char *call_id;
    const char **header_keys;
    const char **header_vals;
    size_t       header_count;
} gclu_call_attrs_t;

/* Host DB callback: given resolved SQL/lookup key, write graph JSON or file path into out_buf */
typedef int (*gclu_db_lookup_fn)(void *db_ctx, const gclu_call_attrs_t *attrs, char *out_buf, size_t out_sz, int *out_is_json);

typedef struct {
    gclu_source_kind_t source_kind;
    const char        *config_file_path;   /* Flat file config (key=value or JSON) */
    const char        *url_template;       /* HTTP/HTTPS URL template with {did}, {ani}, {tenant}, {header.*} */
    int                http_timeout_ms;
    void              *db_ctx;             /* Host system DB handle (Asterisk ODBC, FS DB, etc.) */
    gclu_db_lookup_fn  db_lookup;
} gclu_resolver_config_t;

/* Expand URL/path template variables ({did}, {ani}, {tenant}, {graph}, {call_id}, {header.NAME}) */
GCLU_API int gclu_expand_template(const char *tmpl, const gclu_call_attrs_t *attrs, char *out_buf, size_t out_sz);

/* Resolve and load per-call graph into engine from flat file, host DB, or HTTP/HTTPS endpoint */
GCLU_API int gclu_resolve_and_load_graph(gclu_engine_t *engine, const gclu_resolver_config_t *cfg, const gclu_call_attrs_t *attrs);

#ifdef __cplusplus
}
#endif

#endif /* GCLU_RESOLVER_H */
