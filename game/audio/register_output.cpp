// SPDX-License-Identifier: GPL-2.0-or-later
// Register the Orbis output descriptor without requesting the assigned registration ID.
#include <cstdint>

#include "runtime/original.h"

namespace {

struct OutputSystem;
struct OutputDescriptor;

RT_ORIGINAL(0x0111aed0, get_output_description, OutputDescriptor *());
RT_ORIGINAL(0x011b4f40, register_output_description, uint32_t(OutputSystem *, OutputDescriptor *, uint32_t *));

}  // namespace

extern "C" uint32_t bb_audio_fmod_register_output(OutputSystem *system)
{
    return register_output_description(system, get_output_description(), nullptr);
}
