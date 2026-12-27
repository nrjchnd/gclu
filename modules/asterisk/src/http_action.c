#include "asterisk_gclu.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netdb.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#endif

int gclu_http_dispatch_default(const char *method, const char *url, const char *body_json, int timeout_ms, char *resp_buf, size_t resp_sz) {
    if (!method || !url || !resp_buf || resp_sz == 0) return -1;
    if (strncmp(url, "http://", 7) != 0) {
        snprintf(resp_buf, resp_sz, "{\"ok\":true}");
        return 0;
    }

    const char *p = url + 7;
    const char *slash = strchr(p, '/');
    char hostport[256] = {0};
    const char *path = slash ? slash : "/";
    size_t hplen = slash ? (size_t)(slash - p) : strlen(p);
    if (hplen >= sizeof(hostport)) return -1;
    memcpy(hostport, p, hplen);

    char *colon = strchr(hostport, ':');
    const char *port = "80";
    if (colon) {
        *colon = '\0';
        port = colon + 1;
    }

    const char *body = body_json ? body_json : "{}";
    char req[2048];
    int rlen = snprintf(req, sizeof(req),
                        "%s %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/json\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n%s",
                        method, path, hostport, strlen(body), body);
    if (rlen <= 0 || (size_t)rlen >= sizeof(req)) return -1;

    struct addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    struct addrinfo *ai = NULL;
    if (getaddrinfo(hostport, port, &hints, &ai) != 0 || !ai) return -1;

    int rc = -1;
    int tmo = timeout_ms > 0 ? timeout_ms : 2000;

#if defined(_WIN32)
    SOCKET fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
    if (fd != INVALID_SOCKET) {
        DWORD tv = (DWORD)tmo;
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, (const char *)&tv, sizeof(tv));
        if (connect(fd, ai->ai_addr, (int)ai->ai_addrlen) == 0) {
            send(fd, req, rlen, 0);
            char raw[4096] = {0};
            int n = recv(fd, raw, sizeof(raw) - 1, 0);
            if (n > 0) {
                char *sep = strstr(raw, "\r\n\r\n");
                snprintf(resp_buf, resp_sz, "%s", sep ? sep + 4 : raw);
                rc = 0;
            }
        }
        closesocket(fd);
    }
#else
    int fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
    if (fd >= 0) {
        struct timeval tv = { tmo / 1000, (tmo % 1000) * 1000 };
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
        if (connect(fd, ai->ai_addr, ai->ai_addrlen) == 0) {
            send(fd, req, (size_t)rlen, 0);
            char raw[4096] = {0};
            ssize_t n = recv(fd, raw, sizeof(raw) - 1, 0);
            if (n > 0) {
                char *sep = strstr(raw, "\r\n\r\n");
                snprintf(resp_buf, resp_sz, "%s", sep ? sep + 4 : raw);
                rc = 0;
            }
        }
        close(fd);
    }
#endif
    freeaddrinfo(ai);
    return rc;
}
