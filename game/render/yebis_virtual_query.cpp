// SPDX-License-Identifier: GPL-2.0-or-later
// Interpret the interface query's complete DWORD as signed; only AL is a result.
#include "yebis_interface_query.h"

extern "C" bool bb_render_yebis_virtual_query_is_positive(yebis::InterfaceStorage *object)
{
    const auto *table = reinterpret_cast<const yebis::InterfaceQueryVtablePrefix *>(object->vtable);
    return table->query(object) > 0;
}
