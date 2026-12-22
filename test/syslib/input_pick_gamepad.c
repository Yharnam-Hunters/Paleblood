/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Choosing the host gamepad by name (runtime/input_host.h, rt_input_pick_gamepad, PB_GAMEPAD). */
#include "../syslib_test.h"

#include "runtime/input_host.h"

#include <stddef.h>

SYSLIB_TEST(input_pick_gamepad_by_name)
{
    const char *const pads[] = {"Steam Controller", "Steam Virtual Gamepad", NULL, "PS4 Controller"};
    /* No wish: the first one; no gamepads: none. */
    CHECK(rt_input_pick_gamepad(pads, 4, NULL) == 0);
    CHECK(rt_input_pick_gamepad(pads, 4, "") == 0);
    CHECK(rt_input_pick_gamepad(pads, 0, NULL) == -1);
    CHECK(rt_input_pick_gamepad(pads, 0, "steam") == -1);
    /* Part of a name, any case; the first match wins; a nameless pad never matches. */
    CHECK(rt_input_pick_gamepad(pads, 4, "virtual") == 1);
    CHECK(rt_input_pick_gamepad(pads, 4, "STEAM") == 0);
    CHECK(rt_input_pick_gamepad(pads, 4, "ps4") == 3);
    CHECK(rt_input_pick_gamepad(pads, 4, "Controller") == 0);
    /* No match: none, not a wrong pad. */
    CHECK(rt_input_pick_gamepad(pads, 4, "DualSense") == -1);
    CHECK(rt_input_pick_gamepad(pads, 4, "Steam Controllers") == -1);
}
