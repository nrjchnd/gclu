#include "gclu_core.h"
#include <stdio.h>
#include <string.h>

int mrcp_gclu_build_srgs(const char *node_id, char *out_xml, size_t out_sz) {
    if (!node_id || !out_xml || out_sz == 0) return -1;
    snprintf(out_xml, out_sz, "<grammar root=\"%s\" version=\"1.0\"><rule id=\"%s\"><one-of><item>confirm</item></one-of></rule></grammar>", node_id, node_id);
    return 0;
}

int mrcp_gclu_handle_nlsml(gclu_session_t *sess, const char *nlsml_input, gclu_turn_result_t *out_res) {
    const char *start = strstr(nlsml_input, "<input>");
    const char *end = start ? strstr(start, "</input>") : NULL;
    char buf[256] = {0};
    if (start && end && (size_t)(end - (start + 7)) < sizeof(buf)) {
        size_t len = (size_t)(end - (start + 7));
        memcpy(buf, start + 7, len);
        buf[len] = '\0';
        return gclu_session_step(sess, GCLU_INPUT_SPEECH, buf, out_res);
    }
    return gclu_session_step(sess, GCLU_INPUT_SPEECH, nlsml_input, out_res);
}
