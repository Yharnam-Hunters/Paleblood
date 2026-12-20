// SPDX-License-Identifier: GPL-2.0-or-later
// Two families of guarded static initializers (symbols/families.csv), each the copies of one
// function that every unit including the same header constant carries:
//  - initializes_static_identity_3x4_at_0x05ac5540: the 16-byte aligned 3x4 float transform at
//    0x05ac5540 becomes the identity: zeroed as a whole, then the three diagonal ones.
//  - initializes_static_identity_rows_at_0x05ac5570: the two rows of four floats at 0x05ac5570
//    become 1 0 0 0 and 0 1 0 0.
// Each runs only while the low byte of its guard is clear, then stores 1 in the whole guard.
#include <cstdint>
#include <cstring>

#include "runtime/original.h"

namespace {

constexpr int transform_rows = 3;
constexpr int identity_row_count = 2;
constexpr int row_floats = 4;

// The guard of a static object's initialization: its first byte says the object is initialized.
union StaticGuard {
    uint64_t value;
    uint8_t initialized;
};

struct alignas(16) Transform3x4 {
    float row[transform_rows][row_floats];
};

struct IdentityRows {
    float row[identity_row_count][row_floats];
};

RT_GLOBAL(0x05ac5540, identity_transform_05ac5540, Transform3x4);
RT_GLOBAL(0x05ac5590, identity_transform_05ac5540_guard, StaticGuard);
RT_GLOBAL(0x05ac5570, identity_rows_05ac5570, IdentityRows);
RT_GLOBAL(0x05ac5598, identity_rows_05ac5570_guard, StaticGuard);

}  // namespace

extern "C" void bb_engine_initializes_static_identity_3x4_at_0x05ac5540()
{
    StaticGuard &guard = identity_transform_05ac5540_guard.get();
    if (guard.initialized != 0)
        return;
    Transform3x4 &transform = identity_transform_05ac5540.get();
    std::memset(&transform, 0, sizeof transform);
    for (int diagonal = 0; diagonal < transform_rows; ++diagonal)
        transform.row[diagonal][diagonal] = 1.0f;
    guard.value = 1;
}

extern "C" void bb_engine_initializes_static_identity_rows_at_0x05ac5570()
{
    StaticGuard &guard = identity_rows_05ac5570_guard.get();
    if (guard.initialized != 0)
        return;
    identity_rows_05ac5570.get() = IdentityRows{{{1.0f, 0.0f, 0.0f, 0.0f}, {0.0f, 1.0f, 0.0f, 0.0f}}};
    guard.value = 1;
}
