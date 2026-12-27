#ifndef GCLU_JSON_HPP
#define GCLU_JSON_HPP

#include <map>
#include <cmath>
#include <limits>
#include <string>
#include <variant>
#include <vector>

namespace gclu {

struct JsonValue;
using JsonArray = std::vector<JsonValue>;
using JsonObject = std::map<std::string, JsonValue>;

struct JsonValue {
    using Variant = std::variant<std::nullptr_t, bool, double, std::string, JsonArray, JsonObject>;
    Variant data{nullptr};

    bool is_null() const { return std::holds_alternative<std::nullptr_t>(data); }
    bool is_bool() const { return std::holds_alternative<bool>(data); }
    bool is_number() const { return std::holds_alternative<double>(data); }
    bool is_string() const { return std::holds_alternative<std::string>(data); }
    bool is_array() const { return std::holds_alternative<JsonArray>(data); }
    bool is_object() const { return std::holds_alternative<JsonObject>(data); }

    std::string as_string(const std::string &def = "") const {
        return is_string() ? std::get<std::string>(data) : def;
    }
    bool as_bool(bool def = false) const {
        return is_bool() ? std::get<bool>(data) : def;
    }
    int as_int(int def = 0) const {
        if (!is_number()) return def;
        const double value = std::get<double>(data);
        if (!std::isfinite(value) || value < std::numeric_limits<int>::min() ||
            value > std::numeric_limits<int>::max() || std::floor(value) != value) return def;
        return static_cast<int>(value);
    }
    const JsonArray &as_array() const {
        static const JsonArray empty;
        return is_array() ? std::get<JsonArray>(data) : empty;
    }
    const JsonObject &as_object() const {
        static const JsonObject empty;
        return is_object() ? std::get<JsonObject>(data) : empty;
    }
    const JsonValue *get(const std::string &key) const {
        if (!is_object()) return nullptr;
        const auto &obj = std::get<JsonObject>(data);
        auto it = obj.find(key);
        return it == obj.end() ? nullptr : &it->second;
    }
    std::string get_string(const std::string &key, const std::string &def = "") const {
        const auto *v = get(key);
        return v ? v->as_string(def) : def;
    }
    bool get_bool(const std::string &key, bool def = false) const {
        const auto *v = get(key);
        return v ? v->as_bool(def) : def;
    }
    int get_int(const std::string &key, int def = 0) const {
        const auto *v = get(key);
        return v ? v->as_int(def) : def;
    }
};

// Parses strict UTF-8 JSON. Limits: 1 MiB input, 64 nested arrays/objects,
// 256 KiB decoded bytes per string, and finite numbers with magnitude <= 1e100.
// Duplicate object keys, malformed UTF-8, and unpaired UTF-16 surrogates fail.
bool parse_json(const std::string &src, JsonValue &out, std::string &err);

} // namespace gclu

#endif
