// SPDX-License-Identifier: GPL-2.0-or-later
// The characters of the engine's strings: a string keeps its text in its own buffer while its
// capacity is below the inline size, and on the heap from then on.
#pragma once

#include "narrow_string.h"
#include "wide_string.h"

namespace engine {

inline char16_t *characters(WideString &string)
{
    return string.capacity >= wide_string_inline_capacity ? string.heap : string.inline_text;
}

inline char *characters(NarrowString &string)
{
    return string.capacity >= narrow_string_inline_capacity ? string.heap : string.inline_text;
}

}  // namespace engine
