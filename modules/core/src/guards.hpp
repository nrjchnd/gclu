#ifndef GCLU_GUARDS_HPP
#define GCLU_GUARDS_HPP

#include <cmath>
#include <cstdlib>
#include <functional>
#include <set>
#include <string>
#include <utility>
#include <vector>

namespace gclu_guard
{

constexpr size_t max_length = 4096;
constexpr int max_nesting = 64;
struct Value
{
    enum class Kind
    {
        missing,
        null_value,
        boolean,
        number,
        string
    } kind = Kind::missing;
    bool boolean = false;
    double number = 0;
    std::string string;
    static Value null()
    {
        Value v;
        v.kind = Kind::null_value;
        return v;
    }
    static Value boolean_value(bool b)
    {
        Value v;
        v.kind = Kind::boolean;
        v.boolean = b;
        return v;
    }
    static Value number_value(double n)
    {
        Value v;
        v.kind = Kind::number;
        v.number = n;
        return v;
    }
    static Value string_value(std::string s)
    {
        Value v;
        v.kind = Kind::string;
        v.string = std::move(s);
        return v;
    }
};
struct Error
{
    std::string code = "invalid_guard_syntax";
};
struct Token
{
    std::string kind, value;
    size_t offset = 0;
};

class Parser
{
  public:
    Parser(const std::string &s, const std::set<std::string> &entities, Error &e)
        : source(s), declared(entities), error(e)
    {
        tokenize();
    }
    bool valid()
    {
        if (!ok)
            return false;
        or_expr();
        return ok && peek().kind == "eof";
    }
    bool evaluate(const std::function<Value(const std::string &)> &resolve,
                  const std::function<bool(const std::string &, bool)> &present)
    {
        this->resolve = resolve;
        this->present = present;
        pos = 0;
        if (!ok)
            return false;
        bool v = or_expr();
        return ok && peek().kind == "eof" && v;
    }

  private:
    std::string source;
    const std::set<std::string> &declared;
    Error &error;
    std::vector<Token> ts;
    size_t pos = 0;
    bool ok = true;
    int depth = 0;
    std::function<Value(const std::string &)> resolve;
    std::function<bool(const std::string &, bool)> present;
    const Token &peek() const
    {
        static Token eof{"eof", "", 0};
        return pos < ts.size() ? ts[pos] : eof;
    }
    bool accept(const std::string &v)
    {
        if (peek().kind == "op" && peek().value == v)
        {
            ++pos;
            return true;
        }
        return false;
    }
    void fail(const std::string &code = "invalid_guard_syntax")
    {
        if (ok)
            error.code = code;
        ok = false;
    }
    bool tokenize()
    {
        if (source.size() > max_length)
        {
            fail();
            return false;
        }
        for (size_t i = 0; i < source.size();)
        {
            unsigned char c = static_cast<unsigned char>(source[i]);
            if (c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '\v' || c == '\f')
            {
                ++i;
                continue;
            }
            if (c < 32 || c == 127)
            {
                fail();
                return false;
            }
            if (c == '\'' || c == '"')
            {
                char q = static_cast<char>(c);
                size_t start = i++;
                std::string s;
                bool closed = false;
                while (i < source.size())
                {
                    char x = source[i++];
                    if (x == q)
                    {
                        closed = true;
                        break;
                    }
                    if (static_cast<unsigned char>(x) < 32 || x == 127)
                    {
                        fail();
                        return false;
                    }
                    if (x == '\\')
                    {
                        if (i >= source.size() || (source[i] != q && source[i] != '\\'))
                        {
                            fail();
                            return false;
                        }
                        x = source[i++];
                    }
                    s.push_back(x);
                }
                if (!closed)
                {
                    fail();
                    return false;
                }
                ts.push_back({"string", s, start});
                continue;
            }
            if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_')
            {
                size_t b = i++;
                while (i < source.size())
                {
                    unsigned char x = source[i];
                    if ((x >= 'A' && x <= 'Z') || (x >= 'a' && x <= 'z') || (x >= '0' && x <= '9') || x == '_')
                        ++i;
                    else
                        break;
                }
                ts.push_back({"ident", source.substr(b, i - b), b});
                continue;
            }
            if ((c >= '0' && c <= '9') ||
                (c == '-' && i + 1 < source.size() && source[i + 1] >= '0' && source[i + 1] <= '9'))
            {
                size_t b = i++;
                const size_t first_digit = c == '-' ? b + 1 : b;
                if (source[first_digit] == '0' && first_digit + 1 < source.size() &&
                    source[first_digit + 1] >= '0' && source[first_digit + 1] <= '9')
                {
                    fail();
                    return false;
                }
                while (i < source.size() && source[i] >= '0' && source[i] <= '9')
                    ++i;
                if (i < source.size() && source[i] == '.')
                {
                    ++i;
                    size_t d = i;
                    while (i < source.size() && source[i] >= '0' && source[i] <= '9')
                        ++i;
                    if (i == d)
                    {
                        fail();
                        return false;
                    }
                }
                if (i < source.size() && (source[i] == 'e' || source[i] == 'E'))
                {
                    ++i;
                    if (i < source.size() && (source[i] == '+' || source[i] == '-'))
                        ++i;
                    size_t d = i;
                    while (i < source.size() && source[i] >= '0' && source[i] <= '9')
                        ++i;
                    if (i == d)
                    {
                        fail();
                        return false;
                    }
                }
                std::string n = source.substr(b, i - b);
                char *end = nullptr;
                double d = std::strtod(n.c_str(), &end);
                if (!end || *end || !std::isfinite(d))
                {
                    fail();
                    return false;
                }
                ts.push_back({"number", n, b});
                continue;
            }
            bool found = false;
            for (const char *op : {"&&", "||", "==", "!=", "<=", ">="})
                if (source.compare(i, 2, op) == 0)
                {
                    ts.push_back({"op", op, i});
                    i += 2;
                    found = true;
                    break;
                }
            if (found)
                continue;
            if (std::string("()<> ").find(static_cast<char>(c)) != std::string::npos && c != ' ')
            {
                ts.push_back({"op", std::string(1, static_cast<char>(c)), i++});
                continue;
            }
            fail();
            return false;
        }
        ts.push_back({"eof", "", source.size()});
        return true;
    }
    bool enter()
    {
        if (++depth > max_nesting)
        {
            fail();
            return false;
        }
        return true;
    }
    void leave()
    {
        --depth;
    }
    bool or_expr()
    {
        bool v = and_expr();
        while (ok &&
               ((peek().kind == "ident" && peek().value == "or") || (peek().kind == "op" && peek().value == "||")))
        {
            ++pos;
            bool r = and_expr();
            v = v || r;
        }
        return v;
    }
    bool and_expr()
    {
        bool v = unary();
        while (ok &&
               ((peek().kind == "ident" && peek().value == "and") || (peek().kind == "op" && peek().value == "&&")))
        {
            ++pos;
            bool r = unary();
            v = v && r;
        }
        return v;
    }
    bool unary()
    {
        if (peek().kind == "ident" && peek().value == "not")
        {
            if (!enter())
                return false;
            ++pos;
            bool v = unary();
            leave();
            return !v;
        }
        if (accept("("))
        {
            if (!enter())
                return false;
            bool v = or_expr();
            if (!accept(")"))
                fail();
            leave();
            return v;
        }
        return predicate();
    }
    bool predicate()
    {
        if (peek().kind != "ident")
        {
            fail();
            return false;
        }
        std::string name = ts[pos++].value;
        if (name == "entity_present" || name == "entity_fresh")
        {
            if (!accept("(") || peek().kind != "string")
            {
                fail();
                return false;
            }
            std::string en = ts[pos++].value;
            if (!declared.count(en))
            {
                fail("unknown_guard_reference");
                return false;
            }
            if (!accept(")"))
            {
                fail();
                return false;
            }
            return present ? present(en, name == "entity_fresh") : false;
        }
        if (peek().value == "(")
        {
            fail("unknown_guard_function");
            return false;
        }
        if (name == "true" || name == "false" || name == "null" || name == "and" || name == "or")
        {
            fail();
            return false;
        }
        std::string op = peek().value;
        if (peek().kind != "op" || (op != "==" && op != "!=" && op != "<" && op != "<=" && op != ">" && op != ">="))
        {
            fail();
            return false;
        }
        if (name != "action_success" && !declared.count(name))
        {
            fail("unknown_guard_reference");
            return false;
        }
        ++pos;
        Value rhs;
        if (peek().kind == "string")
        {
            rhs = Value::string_value(ts[pos++].value);
        }
        else if (peek().kind == "number")
        {
            char *e = nullptr;
            double n = std::strtod(ts[pos].value.c_str(), &e);
            ++pos;
            rhs = Value::number_value(n);
        }
        else if (peek().kind == "ident" &&
                 (peek().value == "true" || peek().value == "false" || peek().value == "null"))
        {
            std::string x = ts[pos++].value;
            rhs = x == "null" ? Value::null() : Value::boolean_value(x == "true");
        }
        else
        {
            fail();
            return false;
        }
        Value lhs = resolve ? resolve(name) : Value{};
        if (lhs.kind == Value::Kind::missing || lhs.kind == Value::Kind::null_value ||
            rhs.kind == Value::Kind::null_value)
            return false;
        int cmp = 0;
        bool comparable = false;
        if (lhs.kind == rhs.kind)
        {
            comparable = true;
            if (lhs.kind == Value::Kind::number)
                cmp = lhs.number < rhs.number ? -1 : lhs.number > rhs.number ? 1 : 0;
            else if (lhs.kind == Value::Kind::string)
                cmp = lhs.string < rhs.string ? -1 : lhs.string > rhs.string ? 1 : 0;
            else if (lhs.kind == Value::Kind::boolean)
                cmp = lhs.boolean == rhs.boolean ? 0 : lhs.boolean ? 1 : -1;
        }
        if (!comparable)
            return false;
        if (op == "==")
            return cmp == 0;
        if (op == "!=")
            return cmp != 0;
        if (lhs.kind != Value::Kind::number)
            return false;
        if (op == "<")
            return cmp < 0;
        if (op == "<=")
            return cmp <= 0;
        if (op == ">")
            return cmp > 0;
        return cmp >= 0;
    }
};
} // namespace gclu_guard
#endif
