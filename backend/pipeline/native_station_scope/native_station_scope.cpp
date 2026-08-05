#include <iostream>
#include <string>
#include <array>
#include <string_view>
#include <cctype>
#include <cstdlib>
#include <cstring>

namespace station_scope {

// Static constexpr clause array — zero heap allocations
static constexpr std::array<std::string_view, 6> CLAUSES = {
    "WHERE", "GROUP BY", "HAVING", "ORDER BY", "LIMIT", "UNION"
};

// Interned static C-strings for zero-allocation C ABI return
static constexpr const char* CLAUSE_STRINGS[] = {
    "WHERE", "GROUP BY", "HAVING", "ORDER BY", "LIMIT", "UNION", ""
};

// Fast ASCII bitmask case-insensitive string view equality (1 instruction per byte)
inline bool iequals_fast(const std::string_view a, const std::string_view b) noexcept {
    if (a.size() != b.size()) return false;
    for (size_t i = 0; i < a.size(); ++i) {
        const char ca = a[i];
        const char cb = b[i];
        const char lower_a = (ca >= 'A' && ca <= 'Z') ? (ca | 0x20) : ca;
        const char lower_b = (cb >= 'A' && cb <= 'Z') ? (cb | 0x20) : cb;
        if (lower_a != lower_b) return false;
    }
    return true;
}

// Find top-level SQL clause (WHERE, GROUP BY, HAVING, ORDER BY, LIMIT, UNION)
// Ignores string literals ('...', "...", `...`) and nested subqueries in parentheses
__attribute__((hot))
std::pair<int, int> find_top_level_clause_idx(const std::string_view sql) noexcept {
    bool in_single = false;
    bool in_double = false;
    bool in_backtick = false;
    int paren_depth = 0;

    const size_t n = sql.size();

    for (size_t i = 0; i < n; ++i) {
        const char ch = sql[i];

        if (ch == '\'' && !in_double && !in_backtick) {
            in_single = !in_single;
            continue;
        } else if (ch == '"' && !in_single && !in_backtick) {
            in_double = !in_double;
            continue;
        } else if (ch == '`' && !in_single && !in_double) {
            in_backtick = !in_backtick;
            continue;
        }

        if (in_single || in_double || in_backtick) {
            continue;
        }

        if (ch == '(') {
            paren_depth++;
            continue;
        } else if (ch == ')') {
            if (paren_depth > 0) paren_depth--;
            continue;
        }

        if (paren_depth == 0) {
            const bool prev_is_word = (i > 0 && (std::isalnum(static_cast<unsigned char>(sql[i - 1])) || sql[i - 1] == '_'));
            if (!prev_is_word) {
                for (size_t idx = 0; idx < CLAUSES.size(); ++idx) {
                    const auto& clause = CLAUSES[idx];
                    const size_t kw_len = clause.size();
                    if (i + kw_len <= n) {
                        const std::string_view candidate = sql.substr(i, kw_len);
                        if (iequals_fast(candidate, clause)) {
                            const char next_char = (i + kw_len < n) ? sql[i + kw_len] : ' ';
                            if (!std::isalnum(static_cast<unsigned char>(next_char)) && next_char != '_') {
                                return { static_cast<int>(idx), static_cast<int>(i) };
                            }
                        }
                    }
                }
            }
        }
    }
    return { -1, -1 };
}

// Inject station scope condition into SQL query string in C++ memory
__attribute__((hot))
std::string inject_condition(const std::string_view sql, const std::string_view condition) {
    const auto [clause_idx, idx] = find_top_level_clause_idx(sql);

    std::string out;
    out.reserve(sql.size() + condition.size() + 64);  // Conservative pre-allocation

    if (clause_idx == 0) { // "WHERE"
        const size_t insert_at = idx + std::string_view("WHERE").size();
        out.append(sql.substr(0, insert_at));
        out.append(" ");
        out.append(condition);
        out.append(" AND");
        out.append(sql.substr(insert_at));
    } else if (clause_idx > 0) {
        std::string_view before = sql.substr(0, idx);
        while (!before.empty() && std::isspace(static_cast<unsigned char>(before.back()))) {
            before.remove_suffix(1);
        }
        out.append(before);
        out.append(" WHERE ");
        out.append(condition);
        out.append(" ");
        out.append(sql.substr(idx));
    } else {
        std::string_view trimmed = sql;
        while (!trimmed.empty() && std::isspace(static_cast<unsigned char>(trimmed.back()))) {
            trimmed.remove_suffix(1);
        }
        out.append(trimmed);
        out.append(" WHERE ");
        out.append(condition);
    }
    return out;
}

} // namespace station_scope

// C-compatible ABI interface for CPython ctypes
extern "C" {

struct ClauseResult {
    const char* clause_name;
    int offset;
};

__attribute__((visibility("default")))
ClauseResult find_top_level_clause_c(const char* sql) {
    if (!sql) return { "", -1 };
    const auto [clause_idx, offset] = station_scope::find_top_level_clause_idx(sql);
    if (clause_idx >= 0 && clause_idx < 6) {
        return { station_scope::CLAUSE_STRINGS[clause_idx], offset };
    }
    return { "", -1 };
}

__attribute__((visibility("default")))
char* inject_scope_condition_c(const char* sql, const char* condition) {
    if (!sql || !condition) return nullptr;
    const std::string result = station_scope::inject_condition(sql, condition);

    auto* c_str = static_cast<char*>(malloc(result.size() + 1));
    if (c_str) {
        std::memcpy(c_str, result.c_str(), result.size() + 1);
    }
    return c_str;
}

__attribute__((visibility("default")))
void free_station_scope_string_c(char* ptr) {
    if (ptr) free(ptr);
}

}

