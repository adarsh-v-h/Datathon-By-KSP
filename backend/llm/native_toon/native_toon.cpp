#include <iostream>
#include <string>
#include <string_view>
#include <cstdlib>
#include <cstring>
#include <charconv>

namespace toon {

// SIMD-accelerated string escaper using memchr
__attribute__((hot))
inline void append_escaped(std::string& out, const std::string_view val) {
    const bool needs_quotes = (
        memchr(val.data(), ',',  val.size()) ||
        memchr(val.data(), '"',  val.size()) ||
        memchr(val.data(), '\n', val.size()) ||
        memchr(val.data(), '\r', val.size())
    );

    if (!needs_quotes) {
        out.append(val);
        return;
    }

    out.push_back('"');
    for (const char ch : val) {
        if (ch == '"') {
            out.append("\\\"", 2);
        } else if (ch == '\n') {
            out.append("\\n", 2);
        } else if (ch == '\r') {
            // skip \r for normalized prompt output
        } else {
            out.push_back(ch);
        }
    }
    out.push_back('"');
}

__attribute__((hot))
std::string encode_tabular(
    const std::string_view name,
    const int num_rows,
    const int num_cols,
    const char** headers,
    const char** flat_values
) {
    if (num_rows <= 0 || num_cols <= 0 || !headers || !flat_values) {
        std::string empty_res;
        empty_res.reserve(64);
        empty_res.append(name).append("[0]: empty");
        return empty_res;
    }

    std::string out;
    out.reserve(num_rows * num_cols * 32 + 256);  // Conservative pre-allocation

    // Line 1: name[N]{col1,col2,...}:
    out.append(name);
    out.push_back('[');

    char num_buf[20];
    auto [ptr, ec] = std::to_chars(num_buf, num_buf + sizeof(num_buf), num_rows);
    out.append(num_buf, ptr);
    out.append("]{", 2);

    for (int j = 0; j < num_cols; ++j) {
        if (j > 0) out.push_back(',');
        if (headers[j]) out.append(headers[j]);
    }
    out.append("}:", 2);

    // Rows: val1,val2,... (row pointer hoisted outside inner loop)
    for (int i = 0; i < num_rows; ++i) {
        out.push_back('\n');
        const char** row = flat_values + (i * num_cols);
        for (int j = 0; j < num_cols; ++j) {
            if (j > 0) out.push_back(',');
            if (const char* val = row[j]) {
                append_escaped(out, val);
            }
        }
    }

    return out;
}

} // namespace toon

// C-compatible ABI interface for CPython ctypes
extern "C" {

__attribute__((visibility("default")))
__attribute__((hot))
char* encode_toon_tabular_c(
    const char* name,
    const int num_rows,
    const int num_cols,
    const char** headers,
    const char** flat_values
) {
    const std::string_view dataset_name = name ? name : "records";
    const std::string result = toon::encode_tabular(dataset_name, num_rows, num_cols, headers, flat_values);

    auto const c_str = static_cast<char*>(malloc(result.size() + 1));
    if (c_str) {
        std::memcpy(c_str, result.c_str(), result.size() + 1);
    }
    return c_str;
}

__attribute__((visibility("default")))
void free_toon_string_c(char* ptr) {
    if (ptr) {
        free(ptr);
    }
}

}
