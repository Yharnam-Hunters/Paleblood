// SPDX-License-Identifier: GPL-2.0-or-later
// Publish the original Orbis output callbacks. Only the list construction is guarded.
#include "output_description.h"

#include "../engine/static_guard.h"
#include "../render/present_context_shader_reset.h"

extern "C" audio::orbis::OutputDescriptor *bb_audio_fmod_output_get_description()
{
    using namespace audio::orbis;
    OutputDescriptor &descriptor = output_description.get();
    auto *guard = description_guard.address();
    if (__atomic_load_n(reinterpret_cast<const uint8_t *>(guard), __ATOMIC_ACQUIRE) == 0 &&
        engine::static_guard_acquire(guard) != 0) {
        descriptor.list.next = &descriptor.list;
        descriptor.list.previous = &descriptor.list;
        descriptor.list.word_70 = 0;
        engine::static_guard_release(guard);
    }

    // The final callback sits just beyond the cleared range and is explicitly republished.
    render::context_shader_reset_calls::c_memset(&descriptor, 0, offsetof(OutputDescriptor, output_counters));
    descriptor.name = output_name.address();
    constexpr uint32_t published_header_word = 0x10000;
    descriptor.word_08 = published_header_word;
    descriptor.word_0c = 0;
    // Configuration words copied by the registration routine; their meanings are unknown.
    constexpr uint32_t configuration[] = {0x1a, 0x988};
    descriptor.word_78 = configuration[0];
    descriptor.word_7c = configuration[1];
    descriptor.driver_count = driver_count.address();
    descriptor.copy_label = copy_label.address();
    descriptor.defaults = output_defaults.address();
    descriptor.initialize = initialize_output.address();
    descriptor.close = close_output.address();
    descriptor.start_threads = start_output_threads.address();
    descriptor.stop_threads = stop_output_threads.address();
    descriptor.update_port_state = update_port_state.address();
    descriptor.output_counters = contribute_output_counters.address();
    descriptor.record_driver_count = record_driver_count.address();
    descriptor.record_driver_info = record_driver_info.address();
    descriptor.record_open = record_open.address();
    descriptor.record_close = record_close.address();
    descriptor.record_position = record_position.address();
    descriptor.record_lock = record_lock.address();
    descriptor.return_success = return_success.address();
    return &descriptor;
}
