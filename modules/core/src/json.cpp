#include "json.hpp"

#include <cmath>
#include <cstdlib>
#include <limits>
#include <string>

namespace gclu {
namespace {
constexpr size_t kMaxBytes = 1024 * 1024;
constexpr size_t kMaxDepth = 64;
constexpr size_t kMaxStringBytes = 256 * 1024;
constexpr double kMaxMagnitude = 1.0e100;

void append_utf8(std::string &out, unsigned int cp) {
    if (cp <= 0x7f) out.push_back(static_cast<char>(cp));
    else if (cp <= 0x7ff) {
        out.push_back(static_cast<char>(0xc0 | (cp >> 6)));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
    } else if (cp <= 0xffff) {
        out.push_back(static_cast<char>(0xe0 | (cp >> 12)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f)));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
    } else {
        out.push_back(static_cast<char>(0xf0 | (cp >> 18)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3f)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f)));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
    }
}

class Parser {
public:
    explicit Parser(const std::string &s) : s_(s) {}

    bool parse(JsonValue &out, std::string &err) {
        skip_ws();
        JsonValue parsed;
        if (!parse_value(parsed, err, 0)) return false;
        skip_ws();
        if (pos_ != s_.size()) return fail(err, "trailing characters after JSON root");
        out = std::move(parsed);
        return true;
    }

private:
    const std::string &s_;
    size_t pos_ = 0;
    bool fail(std::string &err, const char *msg) { err = msg; return false; }
    void skip_ws() {
        while (pos_ < s_.size() && (s_[pos_] == ' ' || s_[pos_] == '\t' || s_[pos_] == '\r' || s_[pos_] == '\n')) ++pos_;
    }
    bool hex4(unsigned int &cp, std::string &err) {
        if (pos_ + 4 > s_.size()) return fail(err, "incomplete unicode escape");
        cp = 0;
        for (int i = 0; i < 4; ++i) {
            const char c = s_[pos_++];
            unsigned int d;
            if (c >= '0' && c <= '9') d = static_cast<unsigned int>(c - '0');
            else if (c >= 'a' && c <= 'f') d = static_cast<unsigned int>(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') d = static_cast<unsigned int>(c - 'A' + 10);
            else return fail(err, "invalid unicode escape");
            cp = (cp << 4) | d;
        }
        return true;
    }
    bool raw_utf8(std::string &out, unsigned char lead, std::string &err) {
        size_t n; unsigned int cp;
        if (lead >= 0xc2 && lead <= 0xdf) { n = 1; cp = lead & 0x1f; }
        else if (lead >= 0xe0 && lead <= 0xef) { n = 2; cp = lead & 0x0f; }
        else if (lead >= 0xf0 && lead <= 0xf4) { n = 3; cp = lead & 0x07; }
        else return fail(err, "invalid UTF-8 in string");
        if (pos_ + n > s_.size()) return fail(err, "incomplete UTF-8 in string");
        const size_t start = pos_ - 1;
        for (size_t i = 0; i < n; ++i) {
            unsigned char b = static_cast<unsigned char>(s_[pos_++]);
            if ((b & 0xc0) != 0x80) return fail(err, "invalid UTF-8 in string");
            cp = (cp << 6) | (b & 0x3f);
        }
        if ((n == 1 && cp < 0x80) || (n == 2 && cp < 0x800) || (n == 3 && cp < 0x10000) ||
            cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff)) return fail(err, "invalid UTF-8 in string");
        if ((lead == 0xe0 && static_cast<unsigned char>(s_[start + 1]) < 0xa0) ||
            (lead == 0xed && static_cast<unsigned char>(s_[start + 1]) >= 0xa0) ||
            (lead == 0xf0 && static_cast<unsigned char>(s_[start + 1]) < 0x90) ||
            (lead == 0xf4 && static_cast<unsigned char>(s_[start + 1]) >= 0x90)) return fail(err, "invalid UTF-8 in string");
        out.append(s_, start, n + 1);
        return true;
    }
    bool parse_string(std::string &out, std::string &err) {
        ++pos_; out.clear();
        while (pos_ < s_.size()) {
            unsigned char c = static_cast<unsigned char>(s_[pos_++]);
            if (c == '"') return true;
            if (c < 0x20) return fail(err, "unescaped control character in string");
            if (c == '\\') {
                if (pos_ >= s_.size()) return fail(err, "unterminated escape");
                char e = s_[pos_++];
                switch (e) {
                    case '"': out.push_back('"'); break; case '\\': out.push_back('\\'); break; case '/': out.push_back('/'); break;
                    case 'b': out.push_back('\b'); break; case 'f': out.push_back('\f'); break; case 'n': out.push_back('\n'); break;
                    case 'r': out.push_back('\r'); break; case 't': out.push_back('\t'); break;
                    case 'u': {
                        unsigned int cp;
                        if (!hex4(cp, err)) return false;
                        if (cp >= 0xd800 && cp <= 0xdbff) {
                            if (pos_ + 2 > s_.size() || s_[pos_] != '\\' || s_[pos_ + 1] != 'u') return fail(err, "unpaired high surrogate");
                            pos_ += 2; unsigned int low;
                            if (!hex4(low, err)) return false;
                            if (low < 0xdc00 || low > 0xdfff) return fail(err, "invalid surrogate pair");
                            cp = 0x10000 + ((cp - 0xd800) << 10) + (low - 0xdc00);
                        } else if (cp >= 0xdc00 && cp <= 0xdfff) return fail(err, "unpaired low surrogate");
                        append_utf8(out, cp); break;
                    }
                    default: return fail(err, "unknown escape sequence");
                }
            } else if (c < 0x80) out.push_back(static_cast<char>(c));
            else if (!raw_utf8(out, c, err)) return false;
            if (out.size() > kMaxStringBytes) return fail(err, "JSON string exceeds byte limit");
        }
        return fail(err, "unterminated string");
    }
    bool parse_number(JsonValue &out, std::string &err) {
        size_t start = pos_;
        if (s_[pos_] == '-') ++pos_;
        if (pos_ >= s_.size()) return fail(err, "invalid number");
        if (s_[pos_] == '0') ++pos_;
        else if (s_[pos_] >= '1' && s_[pos_] <= '9') { while (pos_ < s_.size() && s_[pos_] >= '0' && s_[pos_] <= '9') ++pos_; }
        else return fail(err, "invalid number");
        if (pos_ < s_.size() && s_[pos_] == '.') {
            ++pos_; size_t d = pos_;
            while (pos_ < s_.size() && s_[pos_] >= '0' && s_[pos_] <= '9') ++pos_;
            if (d == pos_) return fail(err, "invalid number fraction");
        }
        if (pos_ < s_.size() && (s_[pos_] == 'e' || s_[pos_] == 'E')) {
            ++pos_; if (pos_ < s_.size() && (s_[pos_] == '+' || s_[pos_] == '-')) ++pos_;
            size_t d = pos_; while (pos_ < s_.size() && s_[pos_] >= '0' && s_[pos_] <= '9') ++pos_;
            if (d == pos_) return fail(err, "invalid number exponent");
        }
        std::string token = s_.substr(start, pos_ - start);
        char *end = nullptr; double v = std::strtod(token.c_str(), &end);
        if (!end || *end || !std::isfinite(v) || std::fabs(v) > kMaxMagnitude) return fail(err, "number outside supported magnitude");
        out.data = v; return true;
    }
    bool parse_value(JsonValue &out, std::string &err, size_t depth) {
        skip_ws(); if (pos_ >= s_.size()) return fail(err, "unexpected end of JSON");
        char c = s_[pos_];
        if (c == '{') return parse_object(out, err, depth);
        if (c == '[') return parse_array(out, err, depth);
        if (c == '"') { std::string v; if (!parse_string(v, err)) return false; out.data = std::move(v); return true; }
        if (c == 't' && s_.compare(pos_, 4, "true") == 0) { pos_ += 4; out.data = true; return true; }
        if (c == 'f' && s_.compare(pos_, 5, "false") == 0) { pos_ += 5; out.data = false; return true; }
        if (c == 'n' && s_.compare(pos_, 4, "null") == 0) { pos_ += 4; out.data = nullptr; return true; }
        if (c == '-' || (c >= '0' && c <= '9')) return parse_number(out, err);
        return fail(err, "invalid JSON value");
    }
    bool parse_array(JsonValue &out, std::string &err, size_t depth) {
        if (depth >= kMaxDepth) return fail(err, "JSON nesting exceeds limit");
        ++pos_; JsonArray arr; skip_ws();
        if (pos_ < s_.size() && s_[pos_] == ']') { ++pos_; out.data = std::move(arr); return true; }
        while (true) {
            JsonValue v; if (!parse_value(v, err, depth + 1)) return false; arr.push_back(std::move(v)); skip_ws();
            if (pos_ < s_.size() && s_[pos_] == ',') { ++pos_; continue; }
            if (pos_ < s_.size() && s_[pos_] == ']') { ++pos_; out.data = std::move(arr); return true; }
            return fail(err, "expected ',' or ']' in array");
        }
    }
    bool parse_object(JsonValue &out, std::string &err, size_t depth) {
        if (depth >= kMaxDepth) return fail(err, "JSON nesting exceeds limit");
        ++pos_; JsonObject obj; skip_ws();
        if (pos_ < s_.size() && s_[pos_] == '}') { ++pos_; out.data = std::move(obj); return true; }
        while (true) {
            skip_ws(); if (pos_ >= s_.size() || s_[pos_] != '"') return fail(err, "expected string key in object");
            std::string key; if (!parse_string(key, err)) return false; skip_ws();
            if (pos_ >= s_.size() || s_[pos_] != ':') return fail(err, "expected ':' after key");
            ++pos_; JsonValue val; if (!parse_value(val, err, depth + 1)) return false;
            if (!obj.emplace(std::move(key), std::move(val)).second) return fail(err, "duplicate object key");
            skip_ws(); if (pos_ < s_.size() && s_[pos_] == ',') { ++pos_; continue; }
            if (pos_ < s_.size() && s_[pos_] == '}') { ++pos_; out.data = std::move(obj); return true; }
            return fail(err, "expected ',' or '}' in object");
        }
    }
};
}

bool parse_json(const std::string &src, JsonValue &out, std::string &err) {
    if (src.size() > kMaxBytes) { err = "JSON document exceeds byte limit"; return false; }
    Parser p(src);
    return p.parse(out, err);
}
} // namespace gclu
