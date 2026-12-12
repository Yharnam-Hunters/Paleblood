// SPDX-License-Identifier: GPL-2.0-or-later
// First-consumer view of the interface's signed DWORD query slot.
#pragma once

#include "yebis_interface.h"

namespace yebis {

// Compose the canonical prefix without changing the existing consumers. The
// observed slot implementations consume only self; the method's name and the
// complete vtable remain unknown. This view is not an allocation or stride.
struct InterfaceQueryVtablePrefix {
    InterfaceVtablePrefix interface;
    void *unknown_slot_20;
    int32_t (*query)(InterfaceStorage *self);
};
static_assert(offsetof(InterfaceQueryVtablePrefix, interface) == 0);
static_assert(offsetof(InterfaceQueryVtablePrefix, query) == 0x28);
static_assert(sizeof(InterfaceQueryVtablePrefix) == 0x30);

}  // namespace yebis
