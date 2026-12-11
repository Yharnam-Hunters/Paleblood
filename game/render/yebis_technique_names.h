// SPDX-License-Identifier: GPL-2.0-or-later
// Original empty string returned by name accessors without shared state.
#pragma once

#include "runtime/original.h"

namespace yebis {

using EmptyTechniqueNames = const char[1];
RT_GLOBAL(0x04bfe1a4, empty_technique_names, EmptyTechniqueNames);

}  // namespace yebis
