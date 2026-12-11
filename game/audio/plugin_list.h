// SPDX-License-Identifier: GPL-2.0-or-later
// FMOD plug-in queries follow the forward links of a sentinel-terminated list.
#pragma once

#include <cstdint>

namespace audio::plugin {

struct ListLink {
    const ListLink *next;
};

inline uint32_t count_entries(const ListLink &head)
{
    uint32_t count = 0;
    for (const ListLink *node = head.next; node != &head; node = node->next)
        ++count;
    return count;
}

constexpr uint32_t invalid_parameter = 0x25;

}  // namespace audio::plugin
