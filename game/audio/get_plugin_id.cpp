// SPDX-License-Identifier: GPL-2.0-or-later
// Look up a registered FMOD plug-in ID by type and pass the list query's status to the caller.
#include "plugin_query_system.h"
#include "runtime/original.h"

namespace {
using audio::plugin::PluginManager;
using audio::plugin::QuerySystem;
using audio::plugin::Type;

RT_ORIGINAL(0x011b4230, audio_fmod_get_registered_output_id, uint32_t(const PluginManager *, int32_t, uint32_t *));
RT_ORIGINAL(0x011b3f30, audio_fmod_get_registered_codec_id, uint32_t(const PluginManager *, int32_t, uint32_t *));
RT_ORIGINAL(0x011b41c0, audio_fmod_get_registered_dsp_id, uint32_t(const PluginManager *, int32_t, uint32_t *));
constexpr uint32_t invalid_parameter = 0x25;
}  // namespace

extern "C" uint32_t bb_audio_fmod_get_plugin_id(const QuerySystem *system, Type type, int32_t index, uint32_t *output)
{
    switch (type) {
    case Type::output:
        return audio_fmod_get_registered_output_id(system->manager, index, output);
    case Type::codec:
        return audio_fmod_get_registered_codec_id(system->manager, index, output);
    case Type::dsp:
        return audio_fmod_get_registered_dsp_id(system->manager, index, output);
    default:
        return invalid_parameter;
    }
}
