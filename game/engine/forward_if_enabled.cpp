// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the forward of a value to the object of 0x02bf0230 (forward_if_enabled.h). Its callers
// are the localize reload step (game/menu/localize_create_steps.cpp) and two functions kept
// original.
#include "forward_if_enabled.h"

using engine::ForwardTarget;

// While the object's byte at +0x5f8 is set, returns what its slot +0x2e8 returns for the value;
// otherwise returns 0. The object is asked for again before the call, as the original does, and
// the second answer is the one called.
extern "C" uint64_t bb_engine_forward_if_enabled_02bd88c0(const void *value)
{
    if (!engine::forward_target()->enabled)
        return 0;
    ForwardTarget *target = engine::forward_target();
    return target->vtable->take(target, value);
}
