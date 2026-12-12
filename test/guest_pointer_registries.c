/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The Darwin plugin tests have no family or observer entries. Mach-O still needs
   definitions for the optional tables referenced by the real plugin initializer. */
#include "runtime/observe_hooks.h"

const rt_family_hook game_family_hooks[] = {{0}};
const unsigned game_family_hook_count = 0;
const rt_observe_hook game_observe_hooks[] = {{0}};
const unsigned game_observe_hook_count = 0;
