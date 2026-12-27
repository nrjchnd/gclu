#include "gclu_core.h"
#include "json.hpp"
#include "sha256.hpp"

#include <algorithm>
#include <cctype>
#include <fstream>
#include <map>
#include <memory>
#include <mutex>
#include <regex>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netdb.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>
#endif

namespace {

struct EntityDef {
    std::string type;
    std::string pattern;
    std::string dtmf_pattern;
    std::vector<std::string> values;
    bool has_pattern = false;
    std::regex compiled_pattern;
    bool has_dtmf_pattern = false;
    std::regex compiled_dtmf_pattern;
};

struct ActionDef {
    std::string type;
    std::string endpoint;
    std::string method;
    std::vector<std::string> required_entities;
    int timeout_ms = 2000;
    int max_retries = 1;
};

struct NodeDef {
    std::string id;
    std::string kind;
    std::string prompt;
    std::string audio_ref;
    bool barge_in = true;
    int max_retries = 2;
    std::string action_id;
    std::string subgraph_id;
};

struct EdgeDef {
    std::string id;
    std::string from;
    std::string to;
    int priority = 100;
    std::vector<std::string> exact;
    std::vector<std::string> synonyms;
    std::vector<std::string> patterns;
    std::vector<std::regex> compiled_patterns;
    std::vector<std::string> dtmf;
    std::vector<std::string> extract_entities;
    std::vector<std::string> guards;
    bool requires_confirmation = false;
};

struct CompiledGraph {
    std::string spec_version;
    std::string graph_id;
    std::string revision;
    std::string tenant_id;
    std::string entry_node;
    std::string sha256;
    std::unordered_map<std::string, EntityDef> entities;
    std::unordered_map<std::string, ActionDef> actions;
    std::unordered_map<std::string, NodeDef> nodes;
    std::vector<EdgeDef> edges;
    std::string recovery_node_id;
    std::string escalate_node_id;
};

std::string trim(const std::string &s) {
    size_t b = 0;
    while (b < s.size() && std::isspace(static_cast<unsigned char>(s[b]))) ++b;
    size_t e = s.size();
    while (e > b && std::isspace(static_cast<unsigned char>(s[e - 1]))) --e;
    return s.substr(b, e - b);
}

std::string normalise_text(const std::string &s) {
    std::string out;
    bool prev_space = true;
    for (unsigned char c : s) {
        if (std::isspace(c)) {
            if (!prev_space) {
                out.push_back(' ');
                prev_space = true;
            }
        } else {
            out.push_back(static_cast<char>(std::tolower(c)));
            prev_space = false;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

std::string normalise_spoken_numbers(const std::string &norm) {
    static const std::pair<const char *, const char *> words[] = {
        {"twelve", "12"}, {"eleven", "11"}, {"ten", "10"}, {"nine", "9"},
        {"eight", "8"}, {"seven", "7"}, {"six", "6"}, {"five", "5"},
        {"four", "4"}, {"three", "3"}, {"two", "2"}, {"one", "1"}, {"zero", "0"}
    };
    std::string res = norm;
    for (const auto &kv : words) {
        std::regex re(std::string("\\b") + kv.first + "\\b", std::regex::icase);
        res = std::regex_replace(res, re, kv.second);
    }
    return res;
}

std::vector<std::string> read_string_array(const gclu::JsonValue *v) {
    std::vector<std::string> out;
    if (!v || !v->is_array()) return out;
    for (const auto &item : v->as_array()) {
        if (item.is_string()) out.push_back(item.as_string());
    }
    return out;
}

bool parse_graph(const std::string &raw, const std::string &digest, std::shared_ptr<CompiledGraph> &out_graph) {
    gclu::JsonValue root;
    std::string err;
    if (!gclu::parse_json(raw, root, err) || !root.is_object()) return false;

    auto g = std::make_shared<CompiledGraph>();
    g->spec_version = root.get_string("spec_version");
    g->graph_id = root.get_string("graph_id");
    g->revision = root.get_string("revision");
    g->tenant_id = root.get_string("tenant_id");
    g->entry_node = root.get_string("entry_node");
    g->sha256 = digest;

    if (g->spec_version != "0.3" || g->graph_id.empty() || g->revision.empty() ||
        g->tenant_id.empty() || g->entry_node.empty()) {
        return false;
    }

    if (const auto *ents = root.get("entities"); ents && ents->is_object()) {
        for (const auto &[k, v] : ents->as_object()) {
            EntityDef ed;
            ed.type = v.get_string("type");
            ed.pattern = v.get_string("pattern");
            ed.dtmf_pattern = v.get_string("dtmf_pattern");
            ed.values = read_string_array(v.get("values"));
            if (!ed.pattern.empty()) {
                try {
                    ed.compiled_pattern = std::regex(ed.pattern, std::regex::icase);
                    ed.has_pattern = true;
                } catch (...) { return false; }
            }
            if (!ed.dtmf_pattern.empty()) {
                try {
                    ed.compiled_dtmf_pattern = std::regex(ed.dtmf_pattern);
                    ed.has_dtmf_pattern = true;
                } catch (...) { return false; }
            }
            g->entities[k] = std::move(ed);
        }
    }

    if (const auto *acts = root.get("actions"); acts && acts->is_object()) {
        for (const auto &[k, v] : acts->as_object()) {
            ActionDef ad;
            ad.type = v.get_string("type");
            ad.endpoint = v.get_string("endpoint");
            ad.method = v.get_string("method");
            ad.required_entities = read_string_array(v.get("required_entities"));
            ad.timeout_ms = v.get_int("timeout_ms", 2000);
            ad.max_retries = v.get_int("max_retries", 1);
            g->actions[k] = std::move(ad);
        }
    }

    const auto *nodes = root.get("nodes");
    if (!nodes || !nodes->is_object()) return false;
    for (const auto &[k, v] : nodes->as_object()) {
        NodeDef nd;
        nd.id = k;
        nd.kind = v.get_string("kind");
        nd.prompt = v.get_string("prompt");
        nd.audio_ref = v.get_string("audio_ref");
        nd.barge_in = v.get_bool("barge_in", true);
        nd.max_retries = v.get_int("max_retries", 2);
        nd.action_id = v.get_string("action_id");
        nd.subgraph_id = v.get_string("subgraph_id");
        if (nd.kind == "recovery" && g->recovery_node_id.empty()) g->recovery_node_id = k;
        if (nd.kind == "terminal" && !nd.action_id.empty() && g->escalate_node_id.empty()) {
            g->escalate_node_id = k;
        }
        if (!nd.action_id.empty() && g->actions.find(nd.action_id) == g->actions.end()) {
            return false;
        }
        g->nodes[k] = std::move(nd);
    }

    if (g->nodes.find(g->entry_node) == g->nodes.end()) return false;

    const auto *edges = root.get("edges");
    if (!edges || !edges->is_array()) return false;
    for (const auto &ev : edges->as_array()) {
        if (!ev.is_object()) return false;
        EdgeDef ed;
        ed.id = ev.get_string("id");
        ed.from = ev.get_string("from");
        ed.to = ev.get_string("to");
        ed.priority = ev.get_int("priority", 100);
        if (ed.id.empty() || g->nodes.find(ed.from) == g->nodes.end() || g->nodes.find(ed.to) == g->nodes.end()) {
            return false;
        }
        if (const auto *expr = ev.get("expressions"); expr && expr->is_object()) {
            ed.exact = read_string_array(expr->get("exact"));
            ed.synonyms = read_string_array(expr->get("synonyms"));
            ed.patterns = read_string_array(expr->get("patterns"));
            for (const auto &pat : ed.patterns) {
                try {
                    ed.compiled_patterns.emplace_back(pat, std::regex::icase);
                } catch (...) { return false; }
            }
            ed.dtmf = read_string_array(expr->get("dtmf"));
        }
        ed.extract_entities = read_string_array(ev.get("extract_entities"));
        ed.guards = read_string_array(ev.get("guards"));
        ed.requires_confirmation = ev.get_bool("requires_confirmation", false);
        g->edges.push_back(std::move(ed));
    }

    std::stable_sort(g->edges.begin(), g->edges.end(), [](const EdgeDef &a, const EdgeDef &b) {
        return a.priority < b.priority;
    });

    out_graph = std::move(g);
    return true;
}

} // namespace

struct gclu_engine {
    gclu_runtime_config_t config{};
    std::string jepa_endpoint_buf;
    std::mutex mu;
    std::unordered_map<std::string, std::shared_ptr<const CompiledGraph>> active_graphs;
    std::unordered_map<std::string, std::shared_ptr<const CompiledGraph>> revisions;
};

struct gclu_session {
    gclu_engine *engine = nullptr;
    std::shared_ptr<const CompiledGraph> graph;
    std::string call_id;
    std::string current_node_id;
    std::unordered_map<std::string, std::string> entities;
    std::unordered_map<std::string, std::string> action_fields;
    std::unordered_map<std::string, int> node_retries;
    std::vector<std::string> subgraph_stack;
    bool has_action_result = false;
    bool last_action_success = false;

    /* Owned buffers for gclu_turn_result_t string pointers */
    std::string res_node_id;
    std::string res_prompt;
    std::string res_audio_ref;
    std::string res_action_id;
    std::string res_transfer_target;
    bool last_used_jepa = false;

    std::string render_prompt(const std::string &tmpl) const {
        std::string out = tmpl;
        for (const auto &[k, v] : entities) {
            std::string ph = "{" + k + "}";
            size_t pos = 0;
            while ((pos = out.find(ph, pos)) != std::string::npos) {
                out.replace(pos, ph.size(), v);
                pos += v.size();
            }
        }
        for (const auto &[k, v] : action_fields) {
            std::string ph = "{action." + k + "}";
            size_t pos = 0;
            while ((pos = out.find(ph, pos)) != std::string::npos) {
                out.replace(pos, ph.size(), v);
                pos += v.size();
            }
        }
        return out;
    }

    bool eval_guard_atom(const std::string &atom) const {
        std::string g = trim(atom);
        if (g.rfind("entity_present('", 0) == 0 && g.size() > 18 && g.substr(g.size() - 2) == "')") {
            std::string ename = g.substr(16, g.size() - 18);
            return entities.find(ename) != entities.end();
        }
        if (g == "action_success == true") return has_action_result && last_action_success;
        if (g == "action_success == false") return has_action_result && !last_action_success;

        const char *ops[] = {"==", "!=", ">=", "<=", ">", "<"};
        for (const char *op : ops) {
            auto pos = g.find(op);
            if (pos != std::string::npos) {
                std::string lhs = trim(g.substr(0, pos));
                std::string rhs = trim(g.substr(pos + std::char_traits<char>::length(op)));
                if (rhs.size() >= 2 && rhs.front() == '\'' && rhs.back() == '\'') {
                    rhs = rhs.substr(1, rhs.size() - 2);
                }
                auto eit = entities.find(lhs);
                if (eit == entities.end()) return false;
                const std::string &val = eit->second;
                std::string sop(op);
                if (sop == "==") return val == rhs;
                if (sop == "!=") return val != rhs;
                try {
                    double dv = std::stod(val), dr = std::stod(rhs);
                    if (sop == ">") return dv > dr;
                    if (sop == "<") return dv < dr;
                    if (sop == ">=") return dv >= dr;
                    if (sop == "<=") return dv <= dr;
                } catch (...) { return false; }
            }
        }
        return true;
    }

    bool eval_guard(const std::string &guard) const {
        auto or_pos = guard.find("||");
        if (or_pos != std::string::npos) {
            return eval_guard(guard.substr(0, or_pos)) || eval_guard(guard.substr(or_pos + 2));
        }
        auto and_pos = guard.find("&&");
        if (and_pos != std::string::npos) {
            return eval_guard(guard.substr(0, and_pos)) && eval_guard(guard.substr(and_pos + 2));
        }
        return eval_guard_atom(guard);
    }

    bool try_extract_entity(const std::string &ename, gclu_input_kind_t kind, const std::string &raw_input, std::string &out_val) const {
        auto it = graph->entities.find(ename);
        if (it == graph->entities.end()) return false;
        const EntityDef &ed = it->second;

        if (kind == GCLU_INPUT_DTMF) {
            std::string d = trim(raw_input);
            if (ed.has_dtmf_pattern) {
                if (std::regex_match(d, ed.compiled_dtmf_pattern)) {
                    out_val = d;
                    return true;
                }
                return false;
            }
            if (ed.has_pattern) {
                if (std::regex_match(d, ed.compiled_pattern)) {
                    out_val = d;
                    return true;
                }
            }
            return false;
        }

        std::string norm = normalise_spoken_numbers(normalise_text(raw_input));
        if (!ed.values.empty()) {
            for (const auto &v : ed.values) {
                if (norm == normalise_text(v) || norm.find(normalise_text(v)) != std::string::npos) {
                    out_val = v;
                    return true;
                }
            }
            return false;
        }
        if (ed.has_pattern) {
            std::smatch m;
            if (std::regex_search(norm, m, ed.compiled_pattern)) {
                out_val = trim(m.str(0));
                return true;
            }
        }
        return false;
    }

    bool edge_matches(const EdgeDef &edge, gclu_input_kind_t kind, const std::string &raw_input,
                      std::unordered_map<std::string, std::string> &extracted) const {
        extracted.clear();
        bool has_expr = !edge.exact.empty() || !edge.synonyms.empty() || !edge.patterns.empty() || !edge.dtmf.empty();
        bool expr_matched = false;

        if (kind == GCLU_INPUT_DTMF) {
            std::string d = trim(raw_input);
            for (const auto &pat : edge.dtmf) {
                if (d == pat) {
                    expr_matched = true;
                    break;
                }
            }
        } else if (kind == GCLU_INPUT_SPEECH) {
            std::string norm = normalise_text(raw_input);
            for (const auto &ex : edge.exact) {
                if (norm == normalise_text(ex)) {
                    expr_matched = true;
                    break;
                }
            }
            if (!expr_matched) {
                for (const auto &syn : edge.synonyms) {
                    std::string ns = normalise_text(syn);
                    if (norm == ns || norm.find(ns) != std::string::npos) {
                        expr_matched = true;
                        break;
                    }
                }
            }
            if (!expr_matched) {
                for (const auto &re : edge.compiled_patterns) {
                    if (std::regex_search(norm, re)) {
                        expr_matched = true;
                        break;
                    }
                }
            }
        }

        if (has_expr && !expr_matched) return false;
        if (!has_expr && edge.extract_entities.empty() && edge.guards.empty()) return false;

        for (const auto &ename : edge.extract_entities) {
            std::string val;
            if (try_extract_entity(ename, kind, raw_input, val)) {
                extracted[ename] = val;
            }
        }

        return true;
    }

    void populate_result_for_current_node(gclu_turn_result_t *out_result) {
        /* P8-02: Enter/exit reusable subgraphs via call stack */
        while (true) {
            const NodeDef &cur = graph->nodes.at(current_node_id);
            if (cur.kind == "subgraph" && !cur.subgraph_id.empty() &&
                graph->nodes.find(cur.subgraph_id) != graph->nodes.end()) {
                subgraph_stack.push_back(current_node_id);
                current_node_id = cur.subgraph_id;
                continue;
            }
            if (cur.kind == "terminal" && !subgraph_stack.empty()) {
                std::string caller_node = subgraph_stack.back();
                subgraph_stack.pop_back();
                for (const auto &e : graph->edges) {
                    if (e.from == caller_node && eval_guard(e.guards.empty() ? "" : e.guards[0])) {
                        current_node_id = e.to;
                        break;
                    }
                }
                continue;
            }
            break;
        }
        const NodeDef &node = graph->nodes.at(current_node_id);
        res_node_id = node.id;
        res_prompt = render_prompt(node.prompt);
        res_audio_ref = node.audio_ref;
        res_action_id.clear();
        res_transfer_target.clear();

        out_result->current_node_id = res_node_id.c_str();
        out_result->response_text = res_prompt.c_str();
        out_result->audio_ref = res_audio_ref.empty() ? nullptr : res_audio_ref.c_str();
        out_result->action_id = nullptr;
        out_result->transfer_target = nullptr;
        out_result->barge_in = node.barge_in ? 1 : 0;
        out_result->used_jepa_fallback = last_used_jepa ? 1 : 0;

        if (node.kind == "action" && !node.action_id.empty()) {
            res_action_id = node.action_id;
            out_result->action_id = res_action_id.c_str();
            out_result->outcome = GCLU_OUTCOME_ACTION;
        } else if (node.kind == "terminal") {
            if (!node.action_id.empty()) {
                auto ait = graph->actions.find(node.action_id);
                if (ait != graph->actions.end() && ait->second.type == "transfer") {
                    res_action_id = node.action_id;
                    res_transfer_target = ait->second.endpoint;
                    out_result->action_id = res_action_id.c_str();
                    out_result->transfer_target = res_transfer_target.c_str();
                    out_result->outcome = GCLU_OUTCOME_TRANSFER;
                    return;
                }
            }
            out_result->outcome = GCLU_OUTCOME_TERMINAL;
        } else {
            out_result->outcome = GCLU_OUTCOME_CONTINUE;
        }
    }
};

extern "C" {

GCLU_API gclu_engine_t *gclu_engine_create(const gclu_runtime_config_t *config) {
    auto *e = new gclu_engine();
    if (config) {
        e->config = *config;
        if (config->jepa_endpoint) {
            e->jepa_endpoint_buf = config->jepa_endpoint;
            e->config.jepa_endpoint = e->jepa_endpoint_buf.c_str();
        }
    } else {
        e->config.jepa_timeout_ms = 50;
        e->config.jepa_min_conf = 0.72f;
        e->config.jepa_min_margin = 0.15f;
    }
    return e;
}

GCLU_API int gclu_engine_load_graph_memory(gclu_engine_t *engine, const char *json_utf8, size_t len, const char *expected_sha256) {
    if (!engine || !json_utf8 || len == 0) return -1;
    std::string raw(json_utf8, len);

    std::string digest = gclu::sha256_hex(raw);
    if (expected_sha256 && expected_sha256[0] != '\0') {
        std::string exp = normalise_text(expected_sha256);
        if (digest != exp) return -2;
    }

    std::shared_ptr<CompiledGraph> g;
    if (!parse_graph(raw, digest, g)) return -3;

    std::lock_guard<std::mutex> lock(engine->mu);
    std::string active_key = g->tenant_id + ":" + g->graph_id;
    std::string rev_key = active_key + ":" + g->revision;
    engine->revisions[rev_key] = g;
    engine->active_graphs[active_key] = g;
    return 0;
}

GCLU_API int gclu_engine_load_graph_file(gclu_engine_t *engine, const char *path, const char *expected_sha256) {
    if (!engine || !path) return -1;
    std::ifstream ifs(path, std::ios::binary);
    if (!ifs) return -1;
    std::ostringstream ss;
    ss << ifs.rdbuf();
    std::string raw = ss.str();
    return gclu_engine_load_graph_memory(engine, raw.data(), raw.size(), expected_sha256);
}

GCLU_API int gclu_engine_activate_revision(gclu_engine_t *engine, const char *tenant_id, const char *graph_id, const char *revision) {
    if (!engine || !tenant_id || !graph_id || !revision) return -1;
    std::lock_guard<std::mutex> lock(engine->mu);
    std::string active_key = std::string(tenant_id) + ":" + graph_id;
    std::string rev_key = active_key + ":" + revision;
    auto it = engine->revisions.find(rev_key);
    if (it == engine->revisions.end()) return -1;
    engine->active_graphs[active_key] = it->second;
    return 0;
}

GCLU_API void gclu_engine_destroy(gclu_engine_t *engine) {
    delete engine;
}

GCLU_API gclu_session_t *gclu_session_start(gclu_engine_t *engine, const char *tenant_id, const char *graph_id, const char *call_id) {
    if (!engine || !tenant_id || !graph_id) return nullptr;
    std::shared_ptr<const CompiledGraph> g;
    {
        std::lock_guard<std::mutex> lock(engine->mu);
        std::string key = std::string(tenant_id) + ":" + graph_id;
        auto it = engine->active_graphs.find(key);
        if (it == engine->active_graphs.end()) return nullptr;
        g = it->second;
    }
    auto *s = new gclu_session();
    s->engine = engine;
    s->graph = std::move(g);
    s->call_id = call_id ? call_id : "";
    s->current_node_id = s->graph->entry_node;
    return s;
}

GCLU_API int gclu_session_step(gclu_session_t *session, gclu_input_kind_t kind, const char *input_utf8, gclu_turn_result_t *out_result) {
    if (!session || !out_result) return -1;
    session->last_used_jepa = false;
    std::string input = input_utf8 ? input_utf8 : "";

    if (kind == GCLU_INPUT_EVENT && input == "session.start") {
        session->populate_result_for_current_node(out_result);
        return 0;
    }

    const EdgeDef *matched_edge = nullptr;
    std::unordered_map<std::string, std::string> matched_entities;

    for (const auto &edge : session->graph->edges) {
        if (edge.from != session->current_node_id) continue;
        std::unordered_map<std::string, std::string> candidate_entities;
        if (!session->edge_matches(edge, kind, input, candidate_entities)) continue;

        /* Temporarily apply extracted entities to evaluate guards */
        auto saved_entities = session->entities;
        for (const auto &[ek, ev] : candidate_entities) {
            session->entities[ek] = ev;
        }
        bool guards_ok = true;
        for (const auto &g : edge.guards) {
            if (!session->eval_guard(g)) {
                guards_ok = false;
                break;
            }
        }
        session->entities = std::move(saved_entities);

        if (guards_ok) {
            matched_edge = &edge;
            matched_entities = std::move(candidate_entities);
            break;
        }
    }

    if (matched_edge) {
        for (const auto &[ek, ev] : matched_entities) {
            session->entities[ek] = ev;
        }
        session->current_node_id = matched_edge->to;
        session->node_retries[session->current_node_id] = 0;
        session->populate_result_for_current_node(out_result);
        return 0;
    }

    /* Conditional JEPA predictive fallback when primary resolution fails */
    if (kind == GCLU_INPUT_SPEECH && session->engine && session->engine->config.jepa_endpoint &&
        session->engine->config.jepa_endpoint[0] != '\0') {
        std::vector<const EdgeDef *> cand_edges;
        for (const auto &edge : session->graph->edges) {
            if (edge.from != session->current_node_id) continue;
            bool guards_ok = true;
            for (const auto &g : edge.guards) {
                if (!session->eval_guard(g)) { guards_ok = false; break; }
            }
            if (guards_ok) cand_edges.push_back(&edge);
        }
        if (!cand_edges.empty()) {
            std::string ep = session->engine->config.jepa_endpoint;
            uint32_t tmo = session->engine->config.jepa_timeout_ms ? session->engine->config.jepa_timeout_ms : 50;
            std::ostringstream body;
            std::string esc_utt;
            for (char c : input) {
                if (c == '"' || c == '\\') esc_utt.push_back('\\');
                esc_utt.push_back(c);
            }
            body << "{\"graph_id\":\"" << session->graph->graph_id
                 << "\",\"utterance\":\"" << esc_utt
                 << "\",\"permitted_candidate_ids\":[";
            for (size_t i = 0; i < cand_edges.size(); ++i) {
                if (i > 0) body << ",";
                body << "\"" << cand_edges[i]->to << "\"";
            }
            body << "]}";
            std::string bstr = body.str();
            std::string resp;

#if defined(_WIN32)
            WSADATA wsa;
            if (WSAStartup(MAKEWORD(2, 2), &wsa) == 0) {
                if (ep.rfind("http://", 0) == 0) ep = ep.substr(7);
                auto slash = ep.find('/');
                if (slash != std::string::npos) ep = ep.substr(0, slash);
                auto colon = ep.find(':');
                std::string host = (colon == std::string::npos) ? ep : ep.substr(0, colon);
                std::string port = (colon == std::string::npos) ? "50051" : ep.substr(colon + 1);
                struct addrinfo hints{}, *ai = nullptr;
                hints.ai_family = AF_UNSPEC;
                hints.ai_socktype = SOCK_STREAM;
                if (getaddrinfo(host.c_str(), port.c_str(), &hints, &ai) == 0 && ai) {
                    SOCKET fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
                    if (fd != INVALID_SOCKET) {
                        DWORD tv = static_cast<DWORD>(tmo);
                        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char *>(&tv), sizeof(tv));
                        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, reinterpret_cast<const char *>(&tv), sizeof(tv));
                        if (connect(fd, ai->ai_addr, static_cast<int>(ai->ai_addrlen)) == 0) {
                            std::ostringstream req;
                            req << "POST /predict HTTP/1.1\r\nHost: " << host << ":" << port
                                << "\r\nContent-Type: application/json\r\nContent-Length: " << bstr.size()
                                << "\r\nConnection: close\r\n\r\n" << bstr;
                            std::string rstr = req.str();
                            send(fd, rstr.data(), static_cast<int>(rstr.size()), 0);
                            char buf[2048];
                            int n;
                            while ((n = recv(fd, buf, sizeof(buf), 0)) > 0) resp.append(buf, static_cast<size_t>(n));
                        }
                        closesocket(fd);
                    }
                    freeaddrinfo(ai);
                }
                WSACleanup();
            }
#else
            if (ep.rfind("unix://", 0) == 0) {
                std::string sock_path = ep.substr(7);
                int fd = socket(AF_UNIX, SOCK_STREAM, 0);
                if (fd >= 0) {
                    struct timeval tv{ static_cast<time_t>(tmo / 1000), static_cast<suseconds_t>((tmo % 1000) * 1000) };
                    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
                    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
                    struct sockaddr_un addr{};
                    addr.sun_family = AF_UNIX;
                    if (sock_path.size() < sizeof(addr.sun_path)) {
                        std::snprintf(addr.sun_path, sizeof(addr.sun_path), "%s", sock_path.c_str());
                        if (connect(fd, reinterpret_cast<struct sockaddr *>(&addr), sizeof(addr)) == 0) {
                            std::ostringstream req;
                            req << "POST /predict HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: "
                                << bstr.size() << "\r\nConnection: close\r\n\r\n" << bstr;
                            std::string rstr = req.str();
                            send(fd, rstr.data(), rstr.size(), 0);
                            char buf[2048];
                            ssize_t n;
                            while ((n = recv(fd, buf, sizeof(buf), 0)) > 0) resp.append(buf, static_cast<size_t>(n));
                        }
                    }
                    close(fd);
                }
            } else {
                if (ep.rfind("http://", 0) == 0) ep = ep.substr(7);
                auto slash = ep.find('/');
                if (slash != std::string::npos) ep = ep.substr(0, slash);
                auto colon = ep.find(':');
                std::string host = (colon == std::string::npos) ? ep : ep.substr(0, colon);
                std::string port = (colon == std::string::npos) ? "50051" : ep.substr(colon + 1);
                struct addrinfo hints{}, *ai = nullptr;
                hints.ai_family = AF_UNSPEC;
                hints.ai_socktype = SOCK_STREAM;
                if (getaddrinfo(host.c_str(), port.c_str(), &hints, &ai) == 0 && ai) {
                    int fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
                    if (fd >= 0) {
                        struct timeval tv{ static_cast<time_t>(tmo / 1000), static_cast<suseconds_t>((tmo % 1000) * 1000) };
                        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
                        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
                        if (connect(fd, ai->ai_addr, ai->ai_addrlen) == 0) {
                            std::ostringstream req;
                            req << "POST /predict HTTP/1.1\r\nHost: " << host << ":" << port
                                << "\r\nContent-Type: application/json\r\nContent-Length: " << bstr.size()
                                << "\r\nConnection: close\r\n\r\n" << bstr;
                            std::string rstr = req.str();
                            send(fd, rstr.data(), rstr.size(), 0);
                            char buf[2048];
                            ssize_t n;
                            while ((n = recv(fd, buf, sizeof(buf), 0)) > 0) resp.append(buf, static_cast<size_t>(n));
                        }
                        close(fd);
                    }
                    freeaddrinfo(ai);
                }
            }
#endif
            auto hdr_end = resp.find("\r\n\r\n");
            if (hdr_end != std::string::npos) {
                gclu::JsonValue jresp;
                std::string jerr;
                if (gclu::parse_json(resp.substr(hdr_end + 4), jresp, jerr)) {
                    const auto *cands = jresp.get("candidates");
                    if (cands && cands->is_array() && !cands->as_array().empty()) {
                        const auto &arr = cands->as_array();
                        std::string top_node = arr[0].get_string("node_id");
                        const auto *cv0 = arr[0].get("confidence");
                        double c0 = (cv0 && cv0->is_number()) ? std::get<double>(cv0->data) : 0.0;
                        double c1 = 0.0;
                        if (arr.size() > 1) {
                            const auto *cv1 = arr[1].get("confidence");
                            if (cv1 && cv1->is_number()) c1 = std::get<double>(cv1->data);
                        }
                        if (c0 >= session->engine->config.jepa_min_conf &&
                            (c0 - c1) >= session->engine->config.jepa_min_margin) {
                            for (const auto *ce : cand_edges) {
                                if (ce->to == top_node) {
                                    session->current_node_id = ce->to;
                                    session->node_retries[session->current_node_id] = 0;
                                    session->last_used_jepa = true;
                                    session->populate_result_for_current_node(out_result);
                                    return 0;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    /* No match: increment retries and route to recovery / escalation if exceeded */
    int &retries = session->node_retries[session->current_node_id];
    ++retries;
    const NodeDef &cur = session->graph->nodes.at(session->current_node_id);
    if (retries > cur.max_retries) {
        if (cur.kind != "recovery" && !session->graph->recovery_node_id.empty()) {
            session->current_node_id = session->graph->recovery_node_id;
            session->node_retries[session->current_node_id] = 0;
        } else if (!session->graph->escalate_node_id.empty()) {
            session->current_node_id = session->graph->escalate_node_id;
        }
    }

    session->populate_result_for_current_node(out_result);
    return 0;
}

GCLU_API int gclu_session_action_result(gclu_session_t *session, int success, const char *payload_json, gclu_turn_result_t *out_result) {
    if (!session || !out_result) return -1;
    session->has_action_result = true;
    session->last_action_success = (success != 0);
    session->action_fields.clear();

    if (payload_json && payload_json[0] != '\0') {
        gclu::JsonValue v;
        std::string err;
        if (gclu::parse_json(payload_json, v, err) && v.is_object()) {
            for (const auto &[k, val] : v.as_object()) {
                if (val.is_string()) session->action_fields[k] = val.as_string();
                else if (val.is_number()) session->action_fields[k] = std::to_string(val.as_int());
                else if (val.is_bool()) session->action_fields[k] = val.as_bool() ? "true" : "false";
            }
        }
    }

    for (const auto &edge : session->graph->edges) {
        if (edge.from != session->current_node_id) continue;
        bool guards_ok = true;
        for (const auto &g : edge.guards) {
            if (!session->eval_guard(g)) {
                guards_ok = false;
                break;
            }
        }
        if (guards_ok) {
            session->current_node_id = edge.to;
            session->node_retries[session->current_node_id] = 0;
            session->populate_result_for_current_node(out_result);
            return 0;
        }
    }

    return -1;
}

GCLU_API const char *gclu_session_get_revision(gclu_session_t *session) {
    return session ? session->graph->revision.c_str() : nullptr;
}

GCLU_API const char *gclu_session_get_entity(gclu_session_t *session, const char *name) {
    if (!session || !name) return nullptr;
    auto it = session->entities.find(name);
    return it == session->entities.end() ? nullptr : it->second.c_str();
}

GCLU_API void gclu_session_end(gclu_session_t *session) {
    delete session;
}

} // extern "C"
