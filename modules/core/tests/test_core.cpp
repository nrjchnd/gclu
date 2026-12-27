#include "gclu_core.h"
#include "sha256.hpp"

#include <cassert>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>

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
    assert(engine != nullptr);

    std::string path = example_path("restaurant-booking.gclu.json");
    std::string digest = gclu::sha256_hex(read_file_str(path));

    /* SHA-256 mismatch must be rejected */
    assert(gclu_engine_load_graph_file(engine, path.c_str(), "0000deadbeef") != 0);
    /* Valid SHA-256 must succeed */
    assert(gclu_engine_load_graph_file(engine, path.c_str(), digest.c_str()) == 0);

    gclu_session_t *sess = gclu_session_start(engine, "demo-bistro", "restaurant-booking", "call-001");
    assert(sess != nullptr);
    assert(std::string(gclu_session_get_revision(sess)) == "2026.12.27-1");

    gclu_turn_result_t res{};
    assert(gclu_session_step(sess, GCLU_INPUT_EVENT, "session.start", &res) == 0);
    assert(res.outcome == GCLU_OUTCOME_CONTINUE);
    assert(std::string(res.current_node_id) == "n_greet");

    /* User wants to book a table */
    assert(gclu_session_step(sess, GCLU_INPUT_SPEECH, "I'd like to book a table", &res) == 0);
    assert(std::string(res.current_node_id) == "n_collect_party_size");

    /* Contextual disambiguation: "eight" -> party_size = 8 */
    assert(gclu_session_step(sess, GCLU_INPUT_SPEECH, "eight", &res) == 0);
    assert(std::string(res.current_node_id) == "n_collect_time");
    assert(std::string(gclu_session_get_entity(sess, "party_size")) == "8");

    /* Contextual disambiguation: "eight" -> reservation_time = 8 */
    assert(gclu_session_step(sess, GCLU_INPUT_SPEECH, "eight", &res) == 0);
    assert(std::string(res.current_node_id) == "n_confirm_booking");
    assert(std::string(gclu_session_get_entity(sess, "reservation_time")) == "8");
    assert(std::string(res.response_text).find("8 at 8") != std::string::npos);

    /* Confirm with DTMF 1 -> triggers booking API action */
    assert(gclu_session_step(sess, GCLU_INPUT_DTMF, "1", &res) == 0);
    assert(res.outcome == GCLU_OUTCOME_ACTION);
    assert(std::string(res.action_id) == "act_book_table");

    /* Action succeeds -> terminal confirmation */
    assert(gclu_session_action_result(sess, 1, "{\"booking_ref\":\"RB-42\"}", &res) == 0);
    assert(res.outcome == GCLU_OUTCOME_TERMINAL);
    assert(std::string(res.current_node_id) == "n_done");

    gclu_session_end(sess);
    gclu_engine_destroy(engine);
    std::printf("[PASS] test_restaurant_booking_flow\n");
}

static void test_order_status_and_recovery() {
    gclu_engine_t *engine = gclu_engine_create(nullptr);
    assert(gclu_engine_load_graph_file(engine, example_path("order-status-ivr.gclu.json").c_str(), nullptr) == 0);

    gclu_session_t *sess = gclu_session_start(engine, "demo-retail", "order-status-ivr", "call-002");
    assert(sess != nullptr);

    gclu_turn_result_t res{};
    assert(gclu_session_step(sess, GCLU_INPUT_DTMF, "123456", &res) == 0);
    assert(res.outcome == GCLU_OUTCOME_ACTION);
    assert(std::string(res.action_id) == "act_lookup_order");

    /* Action succeeds with status field rendered into prompt */
    assert(gclu_session_action_result(sess, 1, "{\"status\":\"dispatched\"}", &res) == 0);
    assert(res.outcome == GCLU_OUTCOME_TERMINAL);
    assert(std::string(res.response_text).find("123456 is currently dispatched") != std::string::npos);

    gclu_session_end(sess);
    gclu_engine_destroy(engine);
    std::printf("[PASS] test_order_status_and_recovery\n");
}

static void test_retry_recovery_and_escalation() {
    gclu_engine_t *engine = gclu_engine_create(nullptr);
    assert(gclu_engine_load_graph_file(engine, example_path("restaurant-booking.gclu.json").c_str(), nullptr) == 0);

    gclu_session_t *sess = gclu_session_start(engine, "demo-bistro", "restaurant-booking", "call-003");
    gclu_turn_result_t res{};

    /* Exceed max_retries (2) at n_greet -> routes to n_recover */
    assert(gclu_session_step(sess, GCLU_INPUT_SPEECH, "nonsense one", &res) == 0);
    assert(std::string(res.current_node_id) == "n_greet");
    assert(gclu_session_step(sess, GCLU_INPUT_SPEECH, "nonsense two", &res) == 0);
    assert(std::string(res.current_node_id) == "n_greet");
    assert(gclu_session_step(sess, GCLU_INPUT_SPEECH, "nonsense three", &res) == 0);
    assert(std::string(res.current_node_id) == "n_recover");

    /* DTMF 0 at recovery -> transfer to host */
    assert(gclu_session_step(sess, GCLU_INPUT_DTMF, "0", &res) == 0);
    assert(res.outcome == GCLU_OUTCOME_TRANSFER);
    assert(std::string(res.transfer_target) == "sip:host@demo-bistro.local");

    gclu_session_end(sess);
    gclu_engine_destroy(engine);
    std::printf("[PASS] test_retry_recovery_and_escalation\n");
}

int main() {
    test_restaurant_booking_flow();
    test_order_status_and_recovery();
    test_retry_recovery_and_escalation();
    std::printf("All gclu_core unit tests passed.\n");
    return 0;
}
