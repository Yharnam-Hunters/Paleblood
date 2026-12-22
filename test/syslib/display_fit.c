/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Where the window shows a frame (runtime/display.h, rt_display_fit): the frame keeps its shape,
   centred, with bars on the sides of a wider window and above and below a taller one. */
#include "../syslib_test.h"

#include "runtime/display.h"

static int rect_is(rt_display_rect r, uint32_t x, uint32_t y, uint32_t width, uint32_t height)
{
    return r.x == x && r.y == y && r.width == width && r.height == height;
}

SYSLIB_TEST(display_fit_keeps_the_frame_shape)
{
    /* Same shape: the whole window, at any scale. */
    CHECK(rect_is(rt_display_fit(1920, 1080, 1920, 1080), 0, 0, 1920, 1080));
    CHECK(rect_is(rt_display_fit(1920, 1080, 3840, 2160), 0, 0, 3840, 2160));
    CHECK(rect_is(rt_display_fit(1920, 1080, 1280, 720), 0, 0, 1280, 720));
    /* A wider window: bars left and right. */
    CHECK(rect_is(rt_display_fit(1920, 1080, 2560, 1080), 320, 0, 1920, 1080));
    CHECK(rect_is(rt_display_fit(1920, 1080, 3440, 1440), 440, 0, 2560, 1440));
    /* A taller window: bars above and below. */
    CHECK(rect_is(rt_display_fit(1920, 1080, 1920, 1200), 0, 60, 1920, 1080));
    CHECK(rect_is(rt_display_fit(1920, 1080, 1000, 1000), 0, 219, 1000, 562));
    /* An odd leftover pixel goes to the far side; the picture stays inside the window. */
    const rt_display_rect odd = rt_display_fit(16, 9, 101, 9);
    CHECK(rect_is(odd, 42, 0, 16, 9));
    CHECK(odd.x + odd.width <= 101);
    /* No size: nothing to show. */
    CHECK(rect_is(rt_display_fit(0, 1080, 1920, 1080), 0, 0, 0, 0));
    CHECK(rect_is(rt_display_fit(1920, 1080, 1920, 0), 0, 0, 0, 0));
}
