// SPDX-License-Identifier: GPL-2.0-or-later
// The debug message the game's step machines send when the step after the current one would be
// past their last step: a wide string built on the default container heap, formatted from a fixed
// text with no arguments and passed on with its message id. The dungeon gate's step counter
// (frame_timing/fixed_step_helpers.cpp) and the eight-step machines' (counts_step_of_8_step_machine.cpp)
// send it through here.
#pragma once

#include <cstdint>

#include "allocator.h"
#include "container.h"
#include "default_allocator.h"
#include "engine.h"
#include "runtime/original.h"
#include "wide_string.h"

namespace engine::next_step_missing {

// Formats into a wide string (printf style, wide format; another unit's copy of wide_string_format.h's).
RT_ORIGINAL(0x02a295d0, wide_string_format_02a295d0, void(WideString *out, const char16_t *format, ...));
// Formats a debug message from an id and a wide format (not analyzed further: the text is passed as
// the format, with no arguments).
RT_ORIGINAL(0x01385b10, debug_message, void(uint32_t id, const char16_t *format, ...));
// The message's text in the image and the id it is passed with.
RT_GLOBAL(0x04dc0d20, message_format, const char16_t);
constexpr uint32_t message_id = 0x59682f01;

inline const char16_t *text_of(const WideString &s)
{
    return s.capacity >= wide_string_inline_capacity ? s.heap : s.inline_text;
}

// Builds the message in an empty wide string on the checked default heap, passes its text on, and
// frees the text if it went to the heap.
inline void report()
{
    Allocator *const allocator = default_allocator();
    check_container_heap(allocator);
    WideString message;
    message.unknown_0x00 = 0;  // the original leaves it as the stack had it; nothing here reads it
    message.allocator = allocator;
    message.capacity = wide_string_inline_capacity - 1;
    message.size = 0;
    message.inline_text[0] = 0;
    message.owns = 1;
    wide_string_format_02a295d0(&message, message_format.address());
    debug_message(message_id, text_of(message));
    wide_string_release(&message);
}

}  // namespace engine::next_step_missing
