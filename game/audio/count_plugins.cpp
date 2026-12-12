// SPDX-License-Identifier: GPL-2.0-or-later
// Count the registered FMOD output, codec or DSP plug-ins, initializing the system if needed.
#include "plugin_query_system.h"
#include "runtime/original.h"

namespace {
using audio::plugin::PluginManager;
using audio::plugin::QuerySystem;
using audio::plugin::Type;

RT_ORIGINAL(0x0110e370, initialize_plugins, uint32_t(QuerySystem *system));
RT_ORIGINAL(0x011b4200, audio_fmod_count_registered_outputs, uint32_t(const PluginManager *, uint32_t *));
RT_ORIGINAL(0x011b3f00, audio_fmod_count_registered_codecs, uint32_t(const PluginManager *, uint32_t *));
RT_ORIGINAL(0x011b4190, audio_fmod_count_registered_dsps, uint32_t(const PluginManager *, uint32_t *));
constexpr uint32_t invalid_parameter = 0x25;
}  // namespace

extern "C" uint32_t bb_audio_fmod_count_plugins(QuerySystem *system, Type type, uint32_t *output)
{
    if (!output)
        return invalid_parameter;
    if (!system->initialized) {
        const uint32_t status = initialize_plugins(system);
        if (status)
            return status;
    }

    switch (type) {
    case Type::output:
        audio_fmod_count_registered_outputs(system->manager, output);
        break;
    case Type::codec:
        audio_fmod_count_registered_codecs(system->manager, output);
        break;
    case Type::dsp:
        audio_fmod_count_registered_dsps(system->manager, output);
        break;
    default:
        return invalid_parameter;
    }
    return 0;
}
