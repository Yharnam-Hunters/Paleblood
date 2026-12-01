/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef RUNTIME_DISPLAY_WINDOW_H
#define RUNTIME_DISPLAY_WINDOW_H

/* The display's window backend: AppKit/Metal on selected macOS builds, Vulkan/SDL3 when
   available elsewhere, or none. Open/show are called with the display's lock held. */

#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

int rt_display_window_available(void);
/* Opens a window for frames of width x height pixels; 0 on success. The display opens it on the
   thread that shows the first frame, which the window system (SDL) then counts as its main one. */
int rt_display_window_open(uint32_t width, uint32_t height);
/* Shows a frame (BGRA, width x height) in the window. */
void rt_display_window_show(const uint32_t *pixels, uint32_t width, uint32_t height);
/* Shows the name alone for an empty status or appends the supplied status to the name.
   AppKit copies the title for delivery on its main queue. SDL changes it on its window thread.
   Return zero to retry on a later frame or one when the backend has accepted the update. */
int rt_display_window_title(const char *status);

#ifdef __cplusplus
}
#endif
#endif
