#include "gclu_core.h"
#include "json.hpp"
#include "sha256.hpp"
#include "guards.hpp"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <regex>
#include <sstream>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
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
    bool english = false;
    bool has_minimum = false;
    bool has_maximum = false;
    double minimum = 0;
    double maximum = 0;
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
    std::vector<std::string> clear_entities;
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
    std::unordered_map<std::string, std::vector<size_t>> edges_by_from;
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

std::string normalise_match_text(const std::string &s) {
    std::string out;
    bool prev_space = true;
    for (unsigned char c : s) {
        if (c >= 128 || std::isalnum(c)) {
            out.push_back(static_cast<char>(std::tolower(c)));
            prev_space = false;
        } else if (!prev_space) {
            out.push_back(' ');
            prev_space = true;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

bool contains_phrase(const std::string &text, const std::string &phrase) {
    const std::string nt = normalise_match_text(text);
    const std::string np = normalise_match_text(phrase);
    if (np.empty()) return false;
    return (" " + nt + " ").find(" " + np + " ") != std::string::npos;
}

std::string normalise_spoken_numbers(const std::string &norm) {
    static const std::unordered_map<std::string, std::string> words = {
        {"twelve", "12"}, {"eleven", "11"}, {"ten", "10"}, {"nine", "9"},
        {"eight", "8"}, {"seven", "7"}, {"six", "6"}, {"five", "5"},
        {"four", "4"}, {"three", "3"}, {"two", "2"}, {"one", "1"}, {"zero", "0"}
    };
    std::string res;
    res.reserve(norm.size());
    size_t i = 0;
    while (i < norm.size()) {
        if (std::isalnum(static_cast<unsigned char>(norm[i]))) {
            size_t j = i;
            std::string tok;
            while (j < norm.size() && std::isalnum(static_cast<unsigned char>(norm[j]))) {
                tok.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(norm[j]))));
                ++j;
            }
            auto it = words.find(tok);
            if (it != words.end()) {
                res.append(it->second);
            } else {
                res.append(norm, i, j - i);
            }
            i = j;
        } else {
            res.push_back(norm[i]);
            ++i;
        }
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
            const auto locale = normalise_text(v.get_string("locale", root.get_string("locale", "en-AU")));
            ed.english = locale == "en" || locale.rfind("en-", 0) == 0;
            const auto *minv = v.get("minimum");
            const auto *maxv = v.get("maximum");
            if (minv || maxv) {
                if (ed.type != "integer" && ed.type != "number") return false;
                if ((minv && !minv->is_number()) || (maxv && !maxv->is_number())) return false;
                ed.has_minimum = minv != nullptr;
                ed.has_maximum = maxv != nullptr;
                if (minv) ed.minimum = std::get<double>(minv->data);
                if (maxv) ed.maximum = std::get<double>(maxv->data);
                if ((ed.type == "integer" && ((minv && std::floor(ed.minimum) != ed.minimum) || (maxv && std::floor(ed.maximum) != ed.maximum))) ||
                    (ed.has_minimum && ed.has_maximum && ed.minimum > ed.maximum)) return false;
            }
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
    for (const auto &[id, action] : g->actions) {
        (void)id;
        for (const auto &name : action.required_entities) {
            if (g->entities.find(name) == g->entities.end()) return false;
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
        ed.clear_entities = read_string_array(ev.get("clear_entities"));
        for (const auto &name : ed.clear_entities) {
            if (!g->entities.count(name)) return false;
        }
        for (const auto &name : ed.extract_entities) {
            if (!g->entities.count(name)) return false;
        }
        if (const auto *guards = ev.get("guards")) {
            if (!guards->is_array()) return false;
            for (const auto &guard : guards->as_array()) if (!guard.is_string()) return false;
            ed.guards = read_string_array(guards);
        }
        if (const auto *confirmation = ev.get("requires_confirmation")) {
            if (!confirmation->is_bool()) return false;
            ed.requires_confirmation = confirmation->as_bool();
        }
        g->edges.push_back(std::move(ed));
    }

    std::set<std::string> entity_names;
    for (const auto &[name, def] : g->entities) { (void)def; entity_names.insert(name); }
    for (const auto &edge : g->edges) for (const auto &guard : edge.guards) {
        gclu_guard::Error error;
        gclu_guard::Parser parser(guard, entity_names, error);
        if (!parser.valid()) return false;
    }

    std::stable_sort(g->edges.begin(), g->edges.end(), [](const EdgeDef &a, const EdgeDef &b) {
        return a.priority < b.priority;
    });
    for (size_t i = 0; i < g->edges.size(); ++i) {
        g->edges_by_from[g->edges[i].from].push_back(i);
    }

    out_graph = std::move(g);
    return true;
}

} // namespace

struct gclu_engine {
    gclu_runtime_config_t config{};
    std::string jepa_endpoint_buf;
    bool allow_writes = false;
    std::mutex mu;
    std::unordered_map<std::string, std::shared_ptr<const CompiledGraph>> active_graphs;
    std::unordered_map<std::string, std::shared_ptr<const CompiledGraph>> revisions;
    std::unordered_map<std::string, std::vector<std::string>> revision_order;
};

struct gclu_session {
    gclu_engine *engine = nullptr;
    std::shared_ptr<const CompiledGraph> graph;
    std::string call_id;
    std::string current_node_id;
    std::unordered_map<std::string, std::string> entities;
    std::unordered_set<std::string> fresh_entities;
    uint64_t entity_generation = 0;
    uint64_t confirmed_generation = 0;
    std::string confirmed_action_id;
    std::unordered_map<std::string, std::string> action_fields;
    std::unordered_map<std::string, int> node_retries;
    std::vector<std::string> subgraph_stack;
    size_t total_turns = 0;
    bool started = false;
    bool has_action_result = false;
    bool last_action_success = false;

    /* Owned buffers for gclu_turn_result_t and gclu_action_descriptor_t string pointers */
    std::string res_node_id;
    std::string res_prompt;
    std::string res_audio_ref;
    std::string res_action_id;
    std::string res_transfer_target;
    std::string pending_operation_id;
    uint64_t operation_seq = 0;
    std::string desc_method;
    std::string desc_endpoint;
    std::string desc_payload_json;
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

    bool eval_guard(const std::string &guard) const {
        if (guard.empty()) return true;
        std::set<std::string> names;
        for (const auto &[name, def] : graph->entities) { (void)def; names.insert(name); }
        gclu_guard::Error error;
        gclu_guard::Parser parser(guard, names, error);
        if (!parser.valid()) return false;
        auto resolve = [&](const std::string &name) {
            if (name == "action_success") return has_action_result ? gclu_guard::Value::boolean_value(last_action_success) : gclu_guard::Value{};
            auto it = entities.find(name);
            if (it == entities.end()) return gclu_guard::Value{};
            auto def = graph->entities.find(name);
            if (def != graph->entities.end() && (def->second.type == "integer" || def->second.type == "number")) {
                char *end = nullptr; double n = std::strtod(it->second.c_str(), &end);
                if (!end || end == it->second.c_str() || *end || !std::isfinite(n)) return gclu_guard::Value{};
                return gclu_guard::Value::number_value(n);
            }
            if (def != graph->entities.end() && def->second.type == "boolean") {
                if (it->second == "true") return gclu_guard::Value::boolean_value(true);
                if (it->second == "false") return gclu_guard::Value::boolean_value(false);
                return gclu_guard::Value{};
            }
            return gclu_guard::Value::string_value(it->second);
        };
        auto present = [&](const std::string &name, bool fresh) {
            auto it = entities.find(name);
            return it != entities.end() && (!fresh || fresh_entities.count(name) != 0);
        };
        return parser.evaluate(resolve, present);
    }

    bool transition_allowed(const EdgeDef &edge,
                            const std::unordered_map<std::string, std::string> *candidate_entities = nullptr,
                            bool fresh_confirmation = false) const {
        /* All transition paths use the same guard and destination-action checks. */
        if (edge.requires_confirmation && !fresh_confirmation) return false;
        /* A confirming turn cannot itself establish or replace consent-bound values. */
        if (edge.requires_confirmation && !edge.extract_entities.empty()) return false;
        for (const auto &guard : edge.guards) {
            if (!eval_guard(guard)) return false;
        }
        if (candidate_entities) {
            for (const auto &name : edge.extract_entities) {
                if (candidate_entities->find(name) == candidate_entities->end()) return false;
            }
        } else if (!edge.extract_entities.empty()) {
            return false;
        }
        auto destination = graph->nodes.find(edge.to);
        if (destination != graph->nodes.end() && !destination->second.action_id.empty()) {
            auto action = graph->actions.find(destination->second.action_id);
            if (action != graph->actions.end()) {
                for (const auto &name : action->second.required_entities) {
                        if (edge.requires_confirmation &&
                            std::find(edge.clear_entities.begin(), edge.clear_entities.end(), name) != edge.clear_entities.end()) return false;
                        if (std::find(edge.clear_entities.begin(), edge.clear_entities.end(), name) != edge.clear_entities.end() &&
                            (!candidate_entities || !candidate_entities->count(name))) return false;
                    auto it = entities.find(name);
                    if (candidate_entities && candidate_entities->find(name) != candidate_entities->end()) continue;
                    if (it == entities.end() || it->second.empty()) return false;
                }
            }
        }
        return true;
    }

    bool explicit_confirmation_match(const EdgeDef &edge, gclu_input_kind_t kind,
                                     const std::string &raw_input) const {
        if (!edge.requires_confirmation) return true;
        if (kind == GCLU_INPUT_DTMF) {
            const std::string digits = trim(raw_input);
            return std::find(edge.dtmf.begin(), edge.dtmf.end(), digits) != edge.dtmf.end();
        }
        if (kind != GCLU_INPUT_SPEECH) return false;
        const std::string input = normalise_match_text(raw_input);
        static const std::unordered_set<std::string> affirmative = {
            "yes", "yes please", "yeah", "yep", "correct", "confirm", "confirmed", "i agree", "okay", "ok"
        };
        if (!affirmative.count(input)) return false;
        for (const auto &expression : edge.exact) {
            if (normalise_match_text(expression) == input) return true;
        }
        return false;
    }

    bool try_extract_entity(const std::string &ename, gclu_input_kind_t kind, const std::string &raw_input, std::string &out_val) const {
        auto it = graph->entities.find(ename);
        if (it == graph->entities.end()) return false;
        const EntityDef &ed = it->second;

        const bool keypad = kind == GCLU_INPUT_DTMF;
        if (!keypad && kind != GCLU_INPUT_SPEECH) return false;
        std::string norm = keypad ? trim(raw_input) : normalise_text(raw_input);
        if (keypad) {
            if (norm.empty() || norm.find_first_not_of("0123456789*#ABCD") != std::string::npos) return false;
            if (ed.has_dtmf_pattern && !std::regex_match(norm, ed.compiled_dtmf_pattern)) return false;
        } else if (ed.english && (ed.type == "integer" || ed.type == "number" || ed.type == "time")) {
            if (norm == "noon" && ed.type == "time") norm = "12 pm";
            else if (norm == "midnight" && ed.type == "time") norm = "12 am";
            else norm = normalise_spoken_numbers(norm);
        }
        auto valid_value = [&](const std::string &value) {
            if (keypad && ed.has_dtmf_pattern) return true;
            return !ed.has_pattern || std::regex_match(value, ed.compiled_pattern);
        };
        if (ed.type == "time") {
            static const std::regex time_re(R"(^([0-9]{1,2})(?::([0-9]{2}))? ?(am|pm)?$)");
            std::smatch tm;
            if (!std::regex_match(norm, tm, time_re) || !valid_value(norm)) return false;
            const int hour = std::stoi(tm[1].str());
            const int minute = tm[2].matched ? std::stoi(tm[2].str()) : 0;
            if (minute > 59 || (tm[3].matched ? (hour < 1 || hour > 12) : hour > 23)) return false;
            out_val = norm;
            return true;
        }
        if (ed.type == "integer" || ed.type == "number") {
            static const std::regex integer(R"(^-?[0-9]+$)");
            static const std::regex decimal(R"(^-?[0-9]+(?:\.[0-9]+)?$)");
            if (!std::regex_match(norm, ed.type == "integer" ? integer : decimal) || !valid_value(norm)) return false;
            char *end = nullptr;
            const double n = std::strtod(norm.c_str(), &end);
            if (!std::isfinite(n) || end != norm.data() + norm.size()) return false;
            if ((ed.has_minimum && n < ed.minimum) || (ed.has_maximum && n > ed.maximum)) return false;
            out_val = norm;
            return true;
        }
        if (keypad && (ed.has_pattern || ed.has_dtmf_pattern) && valid_value(norm) && ed.values.empty()) {
            out_val = norm;
            return true;
        }
        if (!ed.values.empty()) {
            for (const auto &v : ed.values) {
                if (contains_phrase(norm, v)) {
                    out_val = v;
                    if (!valid_value(out_val)) return false;
                    return true;
                }
            }
            return false;
        }
        if (ed.has_pattern) {
            std::smatch m;
            if (std::regex_search(norm, m, ed.compiled_pattern)) {
                out_val = trim(m.str(0));
                return valid_value(out_val);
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
                    if (contains_phrase(norm, syn)) {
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

        if (extracted.size() != edge.extract_entities.size()) return false;

        return true;
    }

    void populate_result_for_current_node(gclu_turn_result_t *out_result) {
        constexpr size_t kMaxSubgraphDepth = 16;
        constexpr size_t kMaxAutoSteps = 32;
        size_t auto_steps = 0;
        /* P8-02: Enter/exit reusable subgraphs via call stack */
        while (true) {
            if (auto_steps++ >= kMaxAutoSteps) {
                if (!graph->recovery_node_id.empty()) {
                    current_node_id = graph->recovery_node_id;
                    subgraph_stack.clear();
                } else if (!graph->escalate_node_id.empty()) {
                    current_node_id = graph->escalate_node_id;
                    subgraph_stack.clear();
                }
                break;
            }
            const NodeDef &cur = graph->nodes.at(current_node_id);
            if (cur.kind == "subgraph" && !cur.subgraph_id.empty() &&
                graph->nodes.find(cur.subgraph_id) != graph->nodes.end()) {
                if (subgraph_stack.size() >= kMaxSubgraphDepth) {
                    if (!graph->recovery_node_id.empty()) {
                        current_node_id = graph->recovery_node_id;
                        subgraph_stack.clear();
                    } else if (!graph->escalate_node_id.empty()) {
                        current_node_id = graph->escalate_node_id;
                        subgraph_stack.clear();
                    }
                    break;
                }
                subgraph_stack.push_back(current_node_id);
                current_node_id = cur.subgraph_id;
                continue;
            }
            if (cur.kind == "terminal" && !subgraph_stack.empty()) {
                std::string caller_node = subgraph_stack.back();
                subgraph_stack.pop_back();
                for (const auto &e : graph->edges) {
                    if (e.from == caller_node && transition_allowed(e)) {
                        current_node_id = e.to;
                        break;
                    }
                }
                if (current_node_id == cur.id) break;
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
            if (!confirmed_action_id.empty() && confirmed_action_id == node.action_id &&
                confirmed_generation != entity_generation) {
                /* Stale confirmation from an earlier entity generation cannot dispatch. */
                if (!graph->recovery_node_id.empty()) {
                    current_node_id = graph->recovery_node_id;
                    const NodeDef &rec = graph->nodes.at(current_node_id);
                    res_node_id = rec.id;
                    res_prompt = render_prompt(rec.prompt);
                    res_audio_ref = rec.audio_ref;
                    out_result->current_node_id = res_node_id.c_str();
                    out_result->response_text = res_prompt.c_str();
                    out_result->audio_ref = res_audio_ref.empty() ? nullptr : res_audio_ref.c_str();
                    out_result->outcome = GCLU_OUTCOME_CONTINUE;
                    return;
                }
            }
            res_action_id = node.action_id;
            ++operation_seq;
            pending_operation_id = graph->tenant_id + ":" + graph->graph_id + ":" + graph->revision + ":" +
                                   call_id + ":" + std::to_string(operation_seq);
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
    try {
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
    } catch (...) {
        return nullptr;
    }
}

static int load_or_stage_graph_memory(gclu_engine_t *engine, const char *json_utf8, size_t len, const char *expected_sha256, bool activate) {
    if (!engine || !json_utf8 || len == 0) return GCLU_ERR_INVALID;
    try {
        std::string raw(json_utf8, len);

        std::string digest = gclu::sha256_hex(raw);
        if (expected_sha256 && expected_sha256[0] != '\0') {
            std::string exp = normalise_text(expected_sha256);
            if (digest != exp) return GCLU_ERR_DIGEST;
        }

        std::shared_ptr<CompiledGraph> g;
        if (!parse_graph(raw, digest, g)) return GCLU_ERR_PARSE;

        std::lock_guard<std::mutex> lock(engine->mu);
        std::string active_key = g->tenant_id + ":" + g->graph_id;
        std::string rev_key = active_key + ":" + g->revision;
        auto existing = engine->revisions.find(rev_key);
        if (existing != engine->revisions.end()) {
            if (existing->second->sha256 != digest) {
                /* Immutable revision: reject changed bytes under an existing revision. */
                return GCLU_ERR_DIGEST;
            }
            if (activate) {
                engine->active_graphs[active_key] = existing->second;
            }
            return GCLU_OK;
        }

        engine->revisions[rev_key] = g;
        auto &order = engine->revision_order[active_key];
        order.push_back(rev_key);
        constexpr size_t kMaxRetainedRevisions = 16;
        auto active_it = engine->active_graphs.find(active_key);
        std::shared_ptr<const CompiledGraph> active_ptr = (active_it != engine->active_graphs.end()) ? active_it->second : nullptr;
        while (order.size() > kMaxRetainedRevisions) {
            bool evicted = false;
            for (auto it = order.begin(); it != order.end(); ++it) {
                auto rev_it = engine->revisions.find(*it);
                if (rev_it == engine->revisions.end() || rev_it->second != active_ptr) {
                    engine->revisions.erase(*it);
                    order.erase(it);
                    evicted = true;
                    break;
                }
            }
            if (!evicted) break;
        }
        if (activate) {
            engine->active_graphs[active_key] = g;
        }
        return GCLU_OK;
    } catch (const std::bad_alloc &) {
        return GCLU_ERR_NOMEM;
    } catch (...) {
        return GCLU_ERR_INVALID;
    }
}

GCLU_API int gclu_engine_load_graph_memory(gclu_engine_t *engine, const char *json_utf8, size_t len, const char *expected_sha256) {
    return load_or_stage_graph_memory(engine, json_utf8, len, expected_sha256, true);
}

GCLU_API int gclu_engine_stage_graph_memory(gclu_engine_t *engine, const char *json_utf8, size_t len, const char *expected_sha256) {
    return load_or_stage_graph_memory(engine, json_utf8, len, expected_sha256, false);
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
    try {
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
    } catch (...) {
        return nullptr;
    }
}

GCLU_API int gclu_session_step(gclu_session_t *session, gclu_input_kind_t kind, const char *input_utf8, gclu_turn_result_t *out_result) {
    if (!session || !out_result) return GCLU_ERR_INVALID;
    if (kind != GCLU_INPUT_SPEECH && kind != GCLU_INPUT_DTMF && kind != GCLU_INPUT_EVENT) {
        return GCLU_ERR_INVALID;
    }
    constexpr size_t kMaxInputBytes = 4096;
    if (input_utf8 && std::strlen(input_utf8) > kMaxInputBytes) {
        return GCLU_ERR_INVALID;
    }
    try {
        std::string input = input_utf8 ? input_utf8 : "";

        if (kind == GCLU_INPUT_EVENT) {
            if (input == "session.start") {
                session->last_used_jepa = false;
                session->fresh_entities.clear();
                session->started = true;
                session->populate_result_for_current_node(out_result);
                return GCLU_OK;
            }
            if (input == "barge_in" || input == "session.resume") {
                session->last_used_jepa = false;
                session->fresh_entities.clear();
                session->populate_result_for_current_node(out_result);
                return GCLU_OK;
            }
            return GCLU_ERR_INVALID;
        }

        const NodeDef &cur_before = session->graph->nodes.at(session->current_node_id);
        if (cur_before.kind == "terminal" && session->subgraph_stack.empty()) {
            session->last_used_jepa = false;
            session->fresh_entities.clear();
            session->populate_result_for_current_node(out_result);
            return GCLU_OK;
        }

        constexpr size_t kMaxSessionTurns = 200;
        if (session->total_turns >= kMaxSessionTurns) {
            session->last_used_jepa = false;
            session->fresh_entities.clear();
            if (!session->graph->recovery_node_id.empty()) {
                session->current_node_id = session->graph->recovery_node_id;
            } else if (!session->graph->escalate_node_id.empty()) {
                session->current_node_id = session->graph->escalate_node_id;
            }
            session->populate_result_for_current_node(out_result);
            return GCLU_OK;
        }
        ++session->total_turns;
        session->last_used_jepa = false;
        session->fresh_entities.clear();

    const EdgeDef *matched_edge = nullptr;
    std::unordered_map<std::string, std::string> matched_entities;
    bool ambiguous_match = false;

    auto e_it = session->graph->edges_by_from.find(session->current_node_id);
    if (e_it != session->graph->edges_by_from.end()) {
    for (size_t idx : e_it->second) {
        const auto &edge = session->graph->edges[idx];
        std::unordered_map<std::string, std::string> candidate_entities;
        if (!session->edge_matches(edge, kind, input, candidate_entities)) continue;
        if (!session->explicit_confirmation_match(edge, kind, input)) continue;

        /* Temporarily apply extracted entities to evaluate guards */
        auto saved_entities = session->entities;
        auto saved_fresh = session->fresh_entities;
        session->fresh_entities.clear();
        for (const auto &[ek, ev] : candidate_entities) {
            session->entities[ek] = ev;
            session->fresh_entities.insert(ek);
        }
        bool guards_ok = session->transition_allowed(edge, &candidate_entities, edge.requires_confirmation);
        session->entities = std::move(saved_entities);
        session->fresh_entities = std::move(saved_fresh);

        if (guards_ok) {
            if (!matched_edge) {
                matched_edge = &edge;
                matched_entities = std::move(candidate_entities);
            } else if (edge.priority == matched_edge->priority) {
                /* Equal-priority eligible edges are ambiguous regardless of graph order. */
                ambiguous_match = true;
            } else {
                /* Edges are stable-sorted by priority; this is the next tier. */
                break;
            }
        }
    }
    }

    if (ambiguous_match) {
        /* Do not commit either edge's extracted entities or consult JEPA. */
        if (!session->graph->recovery_node_id.empty()) {
            session->current_node_id = session->graph->recovery_node_id;
            session->node_retries[session->current_node_id] = 0;
        }
        session->populate_result_for_current_node(out_result);
        return 0;
    }

    if (matched_edge) {
        bool entities_changed = false;
        for (const auto &ek : matched_edge->clear_entities) {
            if (session->entities.erase(ek) > 0) entities_changed = true;
            session->fresh_entities.erase(ek);
        }
        for (const auto &[ek, ev] : matched_entities) {
            auto it = session->entities.find(ek);
            if (it == session->entities.end() || it->second != ev) {
                entities_changed = true;
            }
            session->entities[ek] = ev;
            session->fresh_entities.insert(ek);
        }
        if (entities_changed) {
            ++session->entity_generation;
            session->confirmed_action_id.clear();
        }
        if (matched_edge->requires_confirmation) {
            auto dst = session->graph->nodes.find(matched_edge->to);
            if (dst != session->graph->nodes.end() && !dst->second.action_id.empty()) {
                session->confirmed_action_id = dst->second.action_id;
                session->confirmed_generation = session->entity_generation;
            }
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
            /* Prediction cannot invent extracted captures. */
            if (edge.extract_entities.empty() && session->transition_allowed(edge)) cand_edges.push_back(&edge);
        }
        if (!cand_edges.empty()) {
            const auto jepa_deadline = std::chrono::steady_clock::now() +
                std::chrono::milliseconds(session->engine->config.jepa_timeout_ms ? session->engine->config.jepa_timeout_ms : 50);
            std::string ep = session->engine->config.jepa_endpoint;
            uint32_t tmo = session->engine->config.jepa_timeout_ms ? session->engine->config.jepa_timeout_ms : 50;
            std::ostringstream body;
            std::string esc_utt;
            for (char c : input) {
                if (c == '"' || c == '\\') esc_utt.push_back('\\');
                esc_utt.push_back(c);
            }
            body << "{\"tenant_id\":\"" << session->graph->tenant_id
                 << "\",\"graph_id\":\"" << session->graph->graph_id
                 << "\",\"revision\":\"" << session->graph->revision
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
            if (hdr_end != std::string::npos && std::chrono::steady_clock::now() <= jepa_deadline) {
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
    return GCLU_OK;
    } catch (const std::bad_alloc &) {
        return GCLU_ERR_NOMEM;
    } catch (...) {
        return GCLU_ERR_INVALID;
    }
}

GCLU_API int gclu_session_action_result(gclu_session_t *session, int success, const char *payload_json, gclu_turn_result_t *out_result) {
    if (!session || !out_result) return GCLU_ERR_INVALID;
    try {
    std::unordered_map<std::string, std::string> parsed_fields;
    if (payload_json && payload_json[0] != '\0') {
        gclu::JsonValue v;
        std::string err;
        if (!gclu::parse_json(payload_json, v, err) || !v.is_object()) return -3;
        for (const auto &[k, val] : v.as_object()) {
            if (val.is_string()) parsed_fields[k] = val.as_string();
            else if (val.is_number()) {
                std::ostringstream number;
                number << std::setprecision(std::numeric_limits<double>::max_digits10)
                       << std::get<double>(val.data);
                parsed_fields[k] = number.str();
            } else if (val.is_bool()) parsed_fields[k] = val.as_bool() ? "true" : "false";
        }
    }
    session->has_action_result = true;
    session->last_action_success = (success != 0);
    session->action_fields = std::move(parsed_fields);

    for (const auto &edge : session->graph->edges) {
        if (edge.from != session->current_node_id) continue;
        bool guards_ok = session->transition_allowed(edge);
        if (guards_ok) {
            session->current_node_id = edge.to;
            session->node_retries[session->current_node_id] = 0;
            session->populate_result_for_current_node(out_result);
            return 0;
        }
    }

    return GCLU_ERR_INVALID;
    } catch (const std::bad_alloc &) {
        return GCLU_ERR_NOMEM;
    } catch (...) {
        return GCLU_ERR_INVALID;
    }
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

GCLU_API int gclu_engine_set_write_policy(gclu_engine_t *engine, int allow_writes) {
    if (!engine) return GCLU_ERR_INVALID;
    std::lock_guard<std::mutex> lock(engine->mu);
    engine->allow_writes = (allow_writes != 0);
    return GCLU_OK;
}

GCLU_API int gclu_session_get_action_descriptor(gclu_session_t *session, uint32_t struct_version, gclu_action_descriptor_t *out_desc) {
    if (!session || !out_desc || struct_version != GCLU_ACTION_ABI_V1) return GCLU_ERR_INVALID;
    try {
        const NodeDef &node = session->graph->nodes.at(session->current_node_id);
        if (node.kind != "action" || node.action_id.empty() || session->pending_operation_id.empty()) {
            return GCLU_ERR_INVALID;
        }
        auto ait = session->graph->actions.find(node.action_id);
        if (ait == session->graph->actions.end()) return GCLU_ERR_INVALID;
        const ActionDef &act = ait->second;

        for (const auto &req : act.required_entities) {
            auto eit = session->entities.find(req);
            if (eit == session->entities.end() || eit->second.empty()) return GCLU_ERR_INVALID;
        }

        const bool is_write = (act.type == "write" || act.method == "POST" || act.method == "PUT" || act.method == "DELETE");
        bool allow_writes = false;
        if (session->engine) {
            std::lock_guard<std::mutex> lock(session->engine->mu);
            allow_writes = session->engine->allow_writes;
        }
        const bool authorized = (!is_write || allow_writes);

        std::ostringstream payload;
        payload << "{";
        bool first = true;
        for (const auto &[k, v] : session->entities) {
            if (!first) payload << ",";
            first = false;
            payload << "\"" << k << "\":\"";
            for (char c : v) {
                if (c == '"' || c == '\\') payload << '\\';
                payload << c;
            }
            payload << "\"";
        }
        payload << "}";

        session->desc_method = act.method.empty() ? "POST" : act.method;
        session->desc_endpoint = act.endpoint;
        session->desc_payload_json = payload.str();

        out_desc->struct_version = GCLU_ACTION_ABI_V1;
        out_desc->action_id = node.action_id.c_str();
        out_desc->operation_id = session->pending_operation_id.c_str();
        out_desc->tenant_id = session->graph->tenant_id.c_str();
        out_desc->graph_id = session->graph->graph_id.c_str();
        out_desc->revision = session->graph->revision.c_str();
        out_desc->method = session->desc_method.c_str();
        out_desc->endpoint = session->desc_endpoint.c_str();
        out_desc->payload_json = session->desc_payload_json.c_str();
        out_desc->timeout_ms = static_cast<uint32_t>(act.timeout_ms > 0 ? act.timeout_ms : 2000);
        out_desc->is_write = is_write ? 1 : 0;
        out_desc->authorized = authorized ? 1 : 0;
        return authorized ? GCLU_OK : GCLU_ERR_INVALID;
    } catch (const std::bad_alloc &) {
        return GCLU_ERR_NOMEM;
    } catch (...) {
        return GCLU_ERR_INVALID;
    }
}

GCLU_API int gclu_session_submit_action_result(gclu_session_t *session, const gclu_action_result_v2_t *result, gclu_turn_result_t *out_result) {
    if (!session || !result || !out_result || result->struct_version != GCLU_ACTION_ABI_V1) {
        return GCLU_ERR_INVALID;
    }
    if (session->pending_operation_id.empty() || !result->operation_id ||
        session->pending_operation_id != result->operation_id) {
        return GCLU_ERR_INVALID;
    }
    if (result->status != GCLU_ACTION_STATUS_CONFIRMED &&
        result->status != GCLU_ACTION_STATUS_REJECTED &&
        result->status != GCLU_ACTION_STATUS_UNKNOWN) {
        return GCLU_ERR_INVALID;
    }
    const int success = (result->status == GCLU_ACTION_STATUS_CONFIRMED) ? 1 : 0;
    const int rc = gclu_session_action_result(session, success, result->payload_json ? result->payload_json : "{}", out_result);
    if (rc == GCLU_OK) {
        session->pending_operation_id.clear();
    }
    return rc;
}

} // extern "C"
