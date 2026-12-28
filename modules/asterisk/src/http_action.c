#include "asterisk_gclu.h"
#include <curl/curl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define GCLU_HTTP_MAX_RESPONSE_BYTES 65536

typedef struct {
    char  *data;
    size_t len;
    size_t cap;
    int    overflow;
} gclu_http_buf_t;

static size_t gclu_http_write_cb(void *ptr, size_t size, size_t nmemb, void *userdata) {
    gclu_http_buf_t *buf = (gclu_http_buf_t *)userdata;
    size_t bytes = size * nmemb;
    if (size != 0 && bytes / size != nmemb) {
        buf->overflow = 1;
        return 0;
    }
    if (buf->len + bytes >= buf->cap) {
        buf->overflow = 1;
        return 0;
    }
    memcpy(buf->data + buf->len, ptr, bytes);
    buf->len += bytes;
    buf->data[buf->len] = '\0';
    return bytes;
}

static int gclu_http_is_approved_origin(const char *url) {
    if (!url) return 0;
    if (strncmp(url, "https://", 8) == 0 && url[8] != '\0') return 1;
    if (strncmp(url, "http://127.0.0.1", 16) == 0 && (url[16] == ':' || url[16] == '/' || url[16] == '\0')) return 1;
    if (strncmp(url, "http://localhost", 16) == 0 && (url[16] == ':' || url[16] == '/' || url[16] == '\0')) return 1;
    if (strncmp(url, "http://[::1]", 12) == 0 && (url[12] == ':' || url[12] == '/' || url[12] == '\0')) return 1;
    return 0;
}

static int gclu_http_validate_business_body(const char *body, size_t len) {
    if (!body || len == 0) return 0;
    const char *p = body;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
    if (*p != '{') return 0;
    if (strstr(body, "\"status\":\"rejected\"") || strstr(body, "\"status\": \"rejected\"")) return 0;
    if (strstr(body, "\"status\":\"unknown\"") || strstr(body, "\"status\": \"unknown\"")) return 0;
    if (strstr(body, "\"ok\":false") || strstr(body, "\"ok\": false")) return 0;
    return 1;
}

int gclu_http_dispatch_default(const char *method, const char *url, const char *body_json, int timeout_ms, char *resp_buf, size_t resp_sz) {
    if (!method || !url || !resp_buf || resp_sz == 0) return -1;
    resp_buf[0] = '\0';

    if (!gclu_http_is_approved_origin(url)) {
        return -1;
    }

    CURL *curl = curl_easy_init();
    if (!curl) return -1;

    char *raw = (char *)malloc(GCLU_HTTP_MAX_RESPONSE_BYTES);
    if (!raw) {
        curl_easy_cleanup(curl);
        return -1;
    }
    raw[0] = '\0';
    gclu_http_buf_t buf = { .data = raw, .len = 0, .cap = GCLU_HTTP_MAX_RESPONSE_BYTES, .overflow = 0 };

    long tmo = (timeout_ms > 0) ? (long)timeout_ms : 2000L;
    long connect_tmo = (tmo < 1000L) ? tmo : 1000L;
    const char *payload = body_json ? body_json : "{}";

    struct curl_slist *headers = NULL;
    headers = curl_slist_append(headers, "Content-Type: application/json");

    curl_easy_setopt(curl, CURLOPT_URL, url);
    curl_easy_setopt(curl, CURLOPT_CUSTOMREQUEST, method);
    if (strcmp(method, "GET") != 0 && strcmp(method, "HEAD") != 0) {
        curl_easy_setopt(curl, CURLOPT_POSTFIELDS, payload);
    }
    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers);
    curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 0L);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, connect_tmo);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, tmo);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, gclu_http_write_cb);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &buf);
    curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);

    CURLcode res = curl_easy_perform(curl);
    long http_code = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &http_code);

    curl_slist_free_all(headers);
    curl_easy_cleanup(curl);

    int rc = -1;
    if (res == CURLE_OK && !buf.overflow && http_code >= 200 && http_code < 300 &&
        gclu_http_validate_business_body(buf.data, buf.len)) {
        snprintf(resp_buf, resp_sz, "%s", buf.data);
        rc = 0;
    }
    free(raw);
    return rc;
}
