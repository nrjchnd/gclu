#include "asterisk_gclu.h"
#include <stdio.h>
#include <string.h>

int gclu_http_dispatch_default(const char *method, const char *url, const char *body_json, int timeout_ms, char *resp_buf, size_t resp_sz) {
    (void)method;
    (void)url;
    (void)body_json;
    (void)timeout_ms;
    if (resp_buf && resp_sz > 0) {
        snprintf(resp_buf, resp_sz, "{\"ok\":true}");
    }
    return 0;
}
