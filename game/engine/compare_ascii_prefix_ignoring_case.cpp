// SPDX-License-Identifier: GPL-2.0-or-later
// Compare at least the first pair, then stop at a mismatch, NUL, or the signed limit.
#include <cstdint>

namespace {

uint8_t ascii_lowercase(uint8_t byte)
{
    if (byte >= 'A' && byte <= 'Z')
        return static_cast<uint8_t>(byte + ('a' - 'A'));
    return byte;
}

}  // namespace

extern "C" int32_t bb_engine_compare_ascii_prefix_ignoring_case(const uint8_t *left, const uint8_t *right,
                                                           int32_t limit)
{
    int32_t index = 0;
    for (;;) {
        const uint8_t first = ascii_lowercase(left[index]);
        const uint8_t second = ascii_lowercase(right[index]);
        if (first == 0 || first != second || ++index >= limit)
            return static_cast<int8_t>(first) - static_cast<int8_t>(second);
    }
}
