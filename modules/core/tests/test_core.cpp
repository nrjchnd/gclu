#include "gclu_core.h"
#include "sha256.hpp"

#include "check.h"
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

static std::string example_path(const char *filename) {
    return std::string(GCLU_EXAMPLES_DIR) + "/" + filename;
}

static std::string read_file_str(const std::string &path) {
    std::ifstream ifs(path, std::ios::binary);
    std::ostringstream ss;
    ss << ifs.rdbuf();
    return ss.str();
}

static void test_restaurant_booking_flow() {
    gclu_engine_t *engine = gclu_engine_create(nullptr);
    GCLU_CHECK(engine != nullptr);

    std::string path = example_path("restaurant-booking.gclu.json");
    std::string digest = gclu::sha256_hex(read_file_str(path));

    /* SHA-256 mismatch must be rejected */
    GCLU_CHECK(gclu_engine_load_graph_file(engine, path.c_str(), "0000deadbeef") != 0);
    /* Valid SHA-256 must succeed */
    GCLU_CHECK(gclu_engine_load_graph_file(engine, path.c_str(), digest.c_str()) == 0);

    gclu_session_t *sess = gclu_session_start(engine, "demo-bistro", "restaurant-booking", "call-001");
    GCLU_CHECK(sess != nullptr);
    GCLU_CHECK(std::string(gclu_session_get_revision(sess)) == "2026.12.27-1");

    gclu_turn_result_t res{};
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_EVENT, "session.start", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_CONTINUE);
    GCLU_CHECK(std::string(res.current_node_id) == "n_greet");

    /* User wants to book a table */
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_SPEECH, "I'd like to book a table", &res) == 0);
    GCLU_CHECK(std::string(res.current_node_id) == "n_collect_party_size");

    /* Contextual disambiguation: "eight" -> party_size = 8 */
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_SPEECH, "eight", &res) == 0);
    GCLU_CHECK(std::string(res.current_node_id) == "n_collect_time");
    GCLU_CHECK(std::string(gclu_session_get_entity(sess, "party_size")) == "8");

    /* Contextual disambiguation: "eight" -> reservation_time = 8 */
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_SPEECH, "eight", &res) == 0);
    GCLU_CHECK(std::string(res.current_node_id) == "n_confirm_booking");
    GCLU_CHECK(std::string(gclu_session_get_entity(sess, "reservation_time")) == "8");
    GCLU_CHECK(std::string(res.response_text).find("8 at 8") != std::string::npos);

    /* Confirm with DTMF 1 -> triggers booking API action */
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_DTMF, "1", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_ACTION);
    GCLU_CHECK(std::string(res.action_id) == "act_book_table");

    /* Action succeeds -> terminal confirmation */
    GCLU_CHECK(gclu_session_action_result(sess, 1, "{\"booking_ref\":\"RB-42\"}", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_TERMINAL);
    GCLU_CHECK(std::string(res.current_node_id) == "n_done");

    gclu_session_end(sess);
    gclu_engine_destroy(engine);
    std::printf("[PASS] test_restaurant_booking_flow\n");
}

static void test_order_status_and_recovery() {
    gclu_engine_t *engine = gclu_engine_create(nullptr);
    GCLU_CHECK(gclu_engine_load_graph_file(engine, example_path("order-status-ivr.gclu.json").c_str(), nullptr) == 0);

    gclu_session_t *sess = gclu_session_start(engine, "demo-retail", "order-status-ivr", "call-002");
    GCLU_CHECK(sess != nullptr);

    gclu_turn_result_t res{};
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_DTMF, "123456", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_ACTION);
    GCLU_CHECK(std::string(res.action_id) == "act_lookup_order");

    /* Action succeeds with status field rendered into prompt */
    GCLU_CHECK(gclu_session_action_result(sess, 1, "{\"status\":\"dispatched\"}", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_TERMINAL);
    GCLU_CHECK(std::string(res.response_text).find("123456 is currently dispatched") != std::string::npos);

    gclu_session_end(sess);
    gclu_engine_destroy(engine);
    std::printf("[PASS] test_order_status_and_recovery\n");
}

static void test_retry_recovery_and_escalation() {
    gclu_engine_t *engine = gclu_engine_create(nullptr);
    GCLU_CHECK(gclu_engine_load_graph_file(engine, example_path("restaurant-booking.gclu.json").c_str(), nullptr) == 0);

    gclu_session_t *sess = gclu_session_start(engine, "demo-bistro", "restaurant-booking", "call-003");
    gclu_turn_result_t res{};

    /* Exceed max_retries (2) at n_greet -> routes to n_recover */
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_SPEECH, "nonsense one", &res) == 0);
    GCLU_CHECK(std::string(res.current_node_id) == "n_greet");
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_SPEECH, "nonsense two", &res) == 0);
    GCLU_CHECK(std::string(res.current_node_id) == "n_greet");
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_SPEECH, "nonsense three", &res) == 0);
    GCLU_CHECK(std::string(res.current_node_id) == "n_recover");

    /* DTMF 0 at recovery -> transfer to host */
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_DTMF, "0", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_TRANSFER);
    GCLU_CHECK(std::string(res.transfer_target) == "sip:host@demo-bistro.local");

    gclu_session_end(sess);
    gclu_engine_destroy(engine);
    std::printf("[PASS] test_retry_recovery_and_escalation\n");
}

static void test_subgraph_guards_and_rollback() {
    const char *sg_path = "/tmp/gclu_test_subgraph.json";
#if defined(_WIN32)
    sg_path = "gclu_test_subgraph.json";
#endif
    {
        std::ofstream ofs(sg_path, std::ios::binary);
        ofs << R"JSON({
  "spec_version": "0.3",
  "graph_id": "sg-demo",
  "revision": "1.0",
  "tenant_id": "t1",
  "entry_node": "n_call_sg",
  "entities": { "age": { "type": "integer", "pattern": "^[0-9]+$" } },
  "nodes": {
    "n_call_sg": { "kind": "subgraph", "subgraph_id": "sg_entry", "prompt": "Entering subgraph" },
    "sg_entry": { "kind": "collect", "prompt": "Enter age" },
    "sg_done": { "kind": "terminal", "prompt": "Subgraph done" },
    "n_adult": { "kind": "terminal", "prompt": "Adult verified" },
    "n_minor": { "kind": "terminal", "prompt": "Minor" }
  },
  "edges": [
    { "id": "e_sg", "from": "sg_entry", "to": "sg_done", "extract_entities": ["age"], "guards": ["entity_present('age')"] },
    { "id": "e_ret_adult", "from": "n_call_sg", "to": "n_adult", "priority": 10, "guards": ["age >= 18 && age != 999"] },
    { "id": "e_ret_minor", "from": "n_call_sg", "to": "n_minor", "priority": 20 }
  ]
})JSON";
    }

    gclu_engine_t *engine = gclu_engine_create(nullptr);
    GCLU_CHECK(gclu_engine_load_graph_file(engine, sg_path, nullptr) == 0);
    GCLU_CHECK(gclu_engine_activate_revision(engine, "t1", "sg-demo", "1.0") == 0);
    GCLU_CHECK(gclu_engine_activate_revision(engine, "t1", "sg-demo", "missing") != 0);

    gclu_session_t *sess = gclu_session_start(engine, "t1", "sg-demo", "sg-1");
    gclu_turn_result_t res{};
    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_EVENT, "session.start", &res) == 0);
    GCLU_CHECK(std::string(res.current_node_id) == "sg_entry");

    GCLU_CHECK(gclu_session_step(sess, GCLU_INPUT_SPEECH, "25", &res) == 0);
    GCLU_CHECK(res.outcome == GCLU_OUTCOME_TERMINAL);
    GCLU_CHECK(std::string(res.current_node_id) == "n_adult");

    gclu_session_end(sess);
    gclu_engine_destroy(engine);
    std::remove(sg_path);
    std::printf("[PASS] test_subgraph_guards_and_rollback\n");
}

static void test_concurrent_calls_and_revision_pinning_b21() {
    gclu_engine_t *engine = gclu_engine_create(nullptr);
    GCLU_CHECK(engine != nullptr);

    std::string base = read_file_str(example_path("restaurant-booking.gclu.json"));
    GCLU_CHECK(gclu_engine_load_graph_memory(engine, base.data(), base.size(), nullptr) == 0);

    std::vector<std::thread> workers;
    for (int t = 0; t < 4; ++t) {
        workers.emplace_back([engine, t]() {
            for (int iter = 0; iter < 25; ++iter) {
                std::string cid = "call-" + std::to_string(t) + "-" + std::to_string(iter);
                gclu_session_t *s = gclu_session_start(engine, "demo-bistro", "restaurant-booking", cid.c_str());
                GCLU_CHECK(s != nullptr);
                std::string rev = gclu_session_get_revision(s);
                gclu_turn_result_t res{};
                GCLU_CHECK(gclu_session_step(s, GCLU_INPUT_EVENT, "session.start", &res) == 0);
                GCLU_CHECK(gclu_session_step(s, GCLU_INPUT_SPEECH, "book", &res) == 0);
                GCLU_CHECK(gclu_session_step(s, GCLU_INPUT_SPEECH, "four", &res) == 0);
                GCLU_CHECK(std::string(gclu_session_get_entity(s, "party_size")) == "4");
                GCLU_CHECK(std::string(gclu_session_get_revision(s)) == rev);
                gclu_session_end(s);
            }
        });
    }
    std::thread updater([engine, base]() {
        for (int i = 2; i <= 10; ++i) {
            std::string mod = base;
            auto pos = mod.find("2026.12.27-1");
            if (pos != std::string::npos) {
                mod.replace(pos, 12, "2026.12.27-" + std::to_string(i));
            }
            GCLU_CHECK(gclu_engine_load_graph_memory(engine, mod.data(), mod.size(), nullptr) == 0);
        }
    });
    for (auto &w : workers) w.join();
    updater.join();
    gclu_engine_destroy(engine);
    std::printf("[PASS] test_concurrent_calls_and_revision_pinning_b21\n");
}

int main() {
    test_restaurant_booking_flow();
    test_order_status_and_recovery();
    test_retry_recovery_and_escalation();
    test_subgraph_guards_and_rollback();
    test_concurrent_calls_and_revision_pinning_b21();
    std::printf("All gclu_core unit tests passed.\n");
    return 0;
}
