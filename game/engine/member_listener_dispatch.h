// SPDX-License-Identifier: GPL-2.0-or-later
// The family calls_0x005c9770_on_member_unless_self (symbols/families.csv): copies of one
// function that differ only in the offset of a member. Called with an object, an argument and a
// sender: when the sender is the object itself it returns true; otherwise it returns what
// 0x005c9770 gives for the member at +K with the argument and the sender. 0x005c9770 walks the
// member's reference-counted listener array and calls each listener's slot 0x90: true when one
// handled it.
#pragma once

#include <cstdint>

#include "runtime/original.h"

namespace engine::member_listener_dispatch {

RT_ORIGINAL(0x005c9770, dispatch_to_listeners, bool(void *listeners, void *argument, void *sender));

inline bool dispatch_unless_self(void *object, void *argument, void *sender, uint32_t member_offset)
{
    if (sender == object)
        return true;
    return dispatch_to_listeners(static_cast<uint8_t *>(object) + member_offset, argument, sender);
}

}  // namespace engine::member_listener_dispatch
