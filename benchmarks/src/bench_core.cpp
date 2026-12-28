#include "gclu_core.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#if defined(__linux__)
#include <sys/resource.h>
static long get_rss_kb() {
    struct rusage ru{};
    getrusage(RUSAGE_SELF, &ru);
    return ru.ru_maxrss;
}
#else
static long get_rss_kb() { return 0; }
#endif

static std::string build_synthetic_graph(int num_nodes) {
    std::ostringstream ss;
    ss << "{\n"
       << "  \"spec_version\": \"0.3\",\n"
       << "  \"graph_id\": \"synth-" << num_nodes << "\",\n"
       << "  \"revision\": \"1\",\n"
       << "  \"tenant_id\": \"bench\",\n"
       << "  \"entry_node\": \"n_0\",\n"
       << "  \"nodes\": {\n";
    for (int i = 0; i < num_nodes; ++i) {
        ss << "    \"n_" << i << "\": { \"kind\": \"" << (i == num_nodes - 1 ? "terminal" : "decision")
           << "\", \"prompt\": \"Node " << i << "\" }" << (i + 1 < num_nodes ? "," : "") << "\n";
    }
    ss << "  },\n  \"edges\": [\n";
    for (int i = 0; i < num_nodes - 1; ++i) {
        ss << "    { \"id\": \"e_" << i << "\", \"from\": \"n_" << i << "\", \"to\": \"n_" << (i + 1)
           << "\", \"expressions\": { \"exact\": [\"next\", \"step " << i << "\"], \"dtmf\": [\"1\"] } }"
           << (i + 2 < num_nodes ? "," : "") << "\n";
    }
    ss << "  ]\n}\n";
    return ss.str();
}

static void run_latency_bench(int num_nodes, int iterations) {
    std::string path = "/tmp/gclu_bench_" + std::to_string(num_nodes) + ".json";
    {
        std::ofstream ofs(path, std::ios::binary);
        ofs << build_synthetic_graph(num_nodes);
    }

    gclu_engine_t *engine = gclu_engine_create(nullptr);
    if (!engine || gclu_engine_load_graph_file(engine, path.c_str(), nullptr) != 0) std::abort();

    std::string gid = "synth-" + std::to_string(num_nodes);
    std::vector<double> us;
    us.reserve(iterations);

    gclu_session_t *sess = gclu_session_start(engine, "bench", gid.c_str(), "b-1");
    if (!sess) std::abort();
    gclu_turn_result_t res{};
    for (int i = 0; i < iterations; ++i) {
        auto t0 = std::chrono::steady_clock::now();
        if (gclu_session_step(sess, GCLU_INPUT_SPEECH, "next", &res) != 0) std::abort();
        auto t1 = std::chrono::steady_clock::now();
        us.push_back(std::chrono::duration<double, std::micro>(t1 - t0).count());
        if (res.outcome == GCLU_OUTCOME_TERMINAL) {
            gclu_session_end(sess);
            sess = gclu_session_start(engine, "bench", gid.c_str(), "b-1");
            if (!sess) std::abort();
        }
    }
    gclu_session_end(sess);
    gclu_engine_destroy(engine);

    std::sort(us.begin(), us.end());
    double p50 = us[us.size() * 50 / 100];
    double p95 = us[us.size() * 95 / 100];
    double p99 = us[us.size() * 99 / 100];
    std::printf("LATENCY nodes=%d iters=%d p50_us=%.2f p95_us=%.2f p99_us=%.2f\n",
                num_nodes, iterations, p50, p95, p99);
}

static void run_concurrency_bench(int num_threads, int sessions_per_thread) {
    std::string path = std::string(GCLU_EXAMPLES_DIR) + "/restaurant-booking.gclu.json";
    gclu_engine_t *engine = gclu_engine_create(nullptr);
    gclu_engine_load_graph_file(engine, path.c_str(), nullptr);

    long rss_before = get_rss_kb();
    auto t0 = std::chrono::steady_clock::now();
    std::vector<std::thread> threads;
    for (int t = 0; t < num_threads; ++t) {
        threads.emplace_back([&]() {
            std::vector<gclu_session_t *> sessions;
            sessions.reserve(sessions_per_thread);
            for (int s = 0; s < sessions_per_thread; ++s) {
                auto *sess = gclu_session_start(engine, "demo-bistro", "restaurant-booking", "conc");
                if (!sess) std::abort();
                gclu_turn_result_t res{};
                if (gclu_session_step(sess, GCLU_INPUT_SPEECH, "book a table", &res) != 0) std::abort();
                if (gclu_session_step(sess, GCLU_INPUT_SPEECH, "eight", &res) != 0) std::abort();
                if (gclu_session_step(sess, GCLU_INPUT_SPEECH, "eight", &res) != 0) std::abort();
                if (gclu_session_step(sess, GCLU_INPUT_DTMF, "1", &res) != 0) std::abort();
                if (res.outcome != GCLU_OUTCOME_ACTION) std::abort();
                if (gclu_session_action_result(sess, 1, "{}", &res) != 0) std::abort();
                if (res.outcome != GCLU_OUTCOME_TERMINAL) std::abort();
                sessions.push_back(sess);
            }
            for (auto *sess : sessions) gclu_session_end(sess);
        });
    }
    for (auto &th : threads) th.join();
    auto t1 = std::chrono::steady_clock::now();
    long rss_after = get_rss_kb();
    double sec = std::chrono::duration<double>(t1 - t0).count();
    int total_sessions = num_threads * sessions_per_thread;
    std::printf("CONCURRENCY threads=%d total_sessions=%d elapsed_s=%.4f sessions_per_sec=%.1f rss_delta_kb=%ld\n",
                num_threads, total_sessions, sec, total_sessions / sec, rss_after - rss_before);

    gclu_engine_destroy(engine);
}

int main() {
    run_latency_bench(10, 5000);
    run_latency_bench(100, 5000);
    run_latency_bench(1000, 2000);
    run_concurrency_bench(8, 1250); /* 10,000 concurrent/total calls */
    return 0;
}
