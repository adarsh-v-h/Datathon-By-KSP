#include <iostream>
#include <string>
#include <vector>
#include <string_view>
#include <array>
#include <cctype>
#include <cstdlib>
#include <cstring>
#include <charconv>

namespace speech_normalizer {

static constexpr std::array<const char*, 20> ONES = {
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen"
};

static constexpr std::array<const char*, 10> TENS = {
    "", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"
};

static constexpr std::array<std::pair<std::string_view, std::string_view>, 12> REPLACEMENTS = {{
    {"FIR", "F I R"},
    {"WHI", "Whitefield"},
    {"KOR", "Koramangala"},
    {"BTM", "B T M Layout"},
    {"HSR", "H S R Layout"},
    {"JPN", "J P Nagar"},
    {"RAJ", "Rajajinagar"},
    {"MAL", "Malleshwaram"},
    {"YES", "Yeshwanthpur"},
    {"ECE", "Electronic City"},
    {"HEB", "Hebbal"},
    {"SHI", "Shivajinagar"}
}};

__attribute__((hot))
void int_to_words(long long n, std::string& out) {
    if (n < 0) {
        out.append("minus ");
        int_to_words(-n, out);
        return;
    }
    if (n < 20) {
        out.append(ONES[n]);
        return;
    }
    if (n < 100) {
        out.append(TENS[n / 10]);
        long long rem = n % 10;
        if (rem > 0) {
            out.push_back('-');
            out.append(ONES[rem]);
        }
        return;
    }
    if (n < 1000) {
        out.append(ONES[n / 100]);
        out.append(" hundred");
        long long rem = n % 100;
        if (rem > 0) {
            out.push_back(' ');
            int_to_words(rem, out);
        }
        return;
    }
    if (n < 1000000) {
        int_to_words(n / 1000, out);
        out.append(" thousand");
        long long rem = n % 1000;
        if (rem > 0) {
            out.push_back(' ');
            int_to_words(rem, out);
        }
        return;
    }
    out.append(std::to_string(n));
}

__attribute__((hot))
void number_to_natural_words(long long n, std::string& out) {
    if (n >= 1900 && n <= 2099) {
        if (n == 2000) {
            out.append("two thousand");
            return;
        }
        if (n >= 2001 && n <= 2009) {
            out.append("two thousand ");
            out.append(ONES[n - 2000]);
            return;
        }
        long long first_two = n / 100;
        long long last_two = n % 100;
        int_to_words(first_two, out);
        out.push_back(' ');
        int_to_words(last_two, out);
        return;
    }
    int_to_words(n, out);
}

__attribute__((hot))
void strip_markdown(const std::string_view text, std::string& out) {
    bool in_table = false;
    for (size_t i = 0; i < text.size(); ++i) {
        const char ch = text[i];
        if (ch == '|') {
            in_table = true;
            continue;
        }
        if (ch == '\n') {
            in_table = false;
            out.push_back(' ');
            continue;
        }
        if (in_table) continue;
        if (ch == '*' || ch == '_' || ch == '#' || ch == '`') continue;
        out.push_back(ch);
    }
}

__attribute__((hot))
void expand_abbreviations(const std::string_view text, std::string& out) {
    size_t i = 0;
    const size_t n = text.size();

    while (i < n) {
        if (std::isalpha(static_cast<unsigned char>(text[i]))) {
            size_t start = i;
            while (i < n && std::isalpha(static_cast<unsigned char>(text[i]))) {
                i++;
            }
            std::string_view word = text.substr(start, i - start);
            
            bool prev_boundary = (start == 0 || !std::isalnum(static_cast<unsigned char>(text[start - 1])));
            bool next_boundary = (i == n || !std::isalnum(static_cast<unsigned char>(text[i])));

            bool matched = false;
            if (prev_boundary && next_boundary) {
                for (const auto& pair : REPLACEMENTS) {
                    if (pair.first == word) {
                        out.append(pair.second);
                        matched = true;
                        break;
                    }
                }
            }
            if (!matched) {
                out.append(word);
            }
        } else {
            out.push_back(text[i]);
            i++;
        }
    }
}

__attribute__((hot))
void convert_numbers_in_text(const std::string_view text, std::string& out) {
    size_t i = 0;
    const size_t n = text.size();

    while (i < n) {
        if (std::isdigit(static_cast<unsigned char>(text[i]))) {
            size_t start = i;
            while (i < n && std::isdigit(static_cast<unsigned char>(text[i]))) {
                i++;
            }
            std::string_view num_str = text.substr(start, i - start);

            bool prev_boundary = (start == 0 || !std::isalnum(static_cast<unsigned char>(text[start - 1])));
            bool next_boundary = (i == n || !std::isalnum(static_cast<unsigned char>(text[i])));

            if (prev_boundary && next_boundary) {
                long long n_val = 0;
                auto [ptr, ec] = std::from_chars(num_str.data(), num_str.data() + num_str.size(), n_val);
                if (ec == std::errc{}) {
                    number_to_natural_words(n_val, out);
                } else {
                    out.append(num_str);
                }
            } else {
                out.append(num_str);
            }
        } else {
            out.push_back(text[i]);
            i++;
        }
    }
}

__attribute__((hot))
std::string normalize_speech_text(const std::string_view text) {
    std::string stage1;
    stage1.reserve(text.size());
    strip_markdown(text, stage1);

    std::string stage2;
    stage2.reserve(stage1.size() + 64);
    expand_abbreviations(stage1, stage2);

    std::string final_out;
    final_out.reserve(stage2.size() * 2 + 64);
    convert_numbers_in_text(stage2, final_out);

    return final_out;
}

} // namespace speech_normalizer

// C-compatible ABI interface for CPython ctypes
extern "C" {

__attribute__((visibility("default")))
char* normalize_for_speech_c(const char* text) {
    if (!text) return nullptr;
    const std::string result = speech_normalizer::normalize_speech_text(text);

    auto* c_str = static_cast<char*>(malloc(result.size() + 1));
    if (c_str) {
        std::memcpy(c_str, result.c_str(), result.size() + 1);
    }
    return c_str;
}

__attribute__((visibility("default")))
void free_speech_normalizer_string_c(char* ptr) {
    if (ptr) free(ptr);
}

}
