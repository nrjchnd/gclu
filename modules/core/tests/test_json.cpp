#include "json.hpp"

#include "check.h"
#include <string>

using namespace gclu;

static bool parses(const std::string &s, JsonValue *result = nullptr) {
    JsonValue value; std::string error;
    bool ok = parse_json(s, value, error);
    if (ok && result) *result = value;
    return ok;
}

int main() {
    JsonValue value;
    GCLU_CHECK(parses(R"({"a":[true,null,-12.5e2],"b":"hi"})", &value));
    GCLU_CHECK(value.get("a") && value.get("a")->as_array().size() == 3);
    GCLU_CHECK(!parses(R"({"x":1,"x":2})"));
    GCLU_CHECK(!parses("01"));
    GCLU_CHECK(!parses("1."));
    GCLU_CHECK(!parses("1e"));
    GCLU_CHECK(!parses("1e101"));
    GCLU_CHECK(parses("1e99", &value));
    GCLU_CHECK(parses("1e100", &value));
    GCLU_CHECK(parses("-1e100", &value));
    GCLU_CHECK(!parses("1.0000000000000002e100"));
    GCLU_CHECK(!parses("-1.0000000000000002e100"));
    GCLU_CHECK(value.as_int(17) == 17);
    GCLU_CHECK(parses("1.5", &value));
    GCLU_CHECK(value.as_int(17) == 17);
    GCLU_CHECK(!parses(R"("\ud800")"));
    GCLU_CHECK(!parses(R"("\udc00")"));
    GCLU_CHECK(parses(R"("\ud83d\ude00")", &value));
    GCLU_CHECK(value.as_string().size() == 4);
    GCLU_CHECK(!parses(std::string("\"\xc0\x80\"", 4)));
    GCLU_CHECK(!parses(std::string("\"\xed\xa0\x80\"", 5)));
    GCLU_CHECK(!parses(std::string("\"\xe2\x82\"", 4))); // truncated sequence
    GCLU_CHECK(!parses(std::string("\"\x80\"", 3))); // isolated continuation
    GCLU_CHECK(!parses(std::string("\"\xe0\x80\x80\"", 5))); // overlong sequence
    GCLU_CHECK(!parses(std::string("\"\xf4\x90\x80\x80\"", 6))); // above U+10FFFF
    const std::string valid_utf8[] = {
        std::string("\"\xc2\x80\"", 4), std::string("\"\xdf\xbf\"", 4),
        std::string("\"\xe0\xa0\x80\"", 5), std::string("\"\xed\x9f\xbf\"", 5),
        std::string("\"\xee\x80\x80\"", 5), std::string("\"\xef\xbf\xbf\"", 5),
        std::string("\"\xf0\x90\x80\x80\"", 6), std::string("\"\xf4\x8f\xbf\xbf\"", 6)
    };
    for (const auto &utf8 : valid_utf8) GCLU_CHECK(parses(utf8, &value));
    GCLU_CHECK(!parses("null trailing"));
    GCLU_CHECK(!parses("[1"));
    std::string deep(65, '['); deep += '0'; deep.append(65, ']');
    GCLU_CHECK(!parses(deep));
    std::string max_depth(64, '['); max_depth += '0'; max_depth.append(64, ']');
    GCLU_CHECK(parses(max_depth, &value));
    GCLU_CHECK(!parses(std::string(1024 * 1024 + 1, ' ')));
    std::string max_input = "0";
    max_input.append(1024 * 1024 - 1, ' ');
    GCLU_CHECK(parses(max_input, &value));
    GCLU_CHECK(value.as_int() == 0);
    GCLU_CHECK(!parses(std::string("\"", 1) + std::string(256 * 1024 + 1, 'a') + "\""));
    std::string max_string = "\"" + std::string(256 * 1024, 'a') + "\"";
    GCLU_CHECK(parses(max_string, &value));
    GCLU_CHECK(value.as_string().size() == 256 * 1024);
    GCLU_CHECK(!parses("[1,]"));
    GCLU_CHECK(!parses("{\"a\":1,}"));
    return 0;
}
