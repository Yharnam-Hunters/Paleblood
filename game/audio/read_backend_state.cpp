// SPDX-License-Identifier: GPL-2.0-or-later
// Read the backend state byte used by the FMOD channel query.
#include <cstddef>
#include <cstdint>

namespace {

struct PlaybackBackend {
    std::byte unknown_0000[0x4c];
    uint8_t flags;
};
static_assert(offsetof(PlaybackBackend, flags) == 0x4c);

constexpr uint32_t missing_output = 0x25;
constexpr uint8_t backend_state_bit = 1u << 5;

}  // namespace

extern "C" uint32_t bb_audio_fmod_read_backend_state(const PlaybackBackend *backend, uint8_t *out)
{
    if (!out)
        return missing_output;
    *out = (backend->flags & backend_state_bit) != 0;
    return 0;
}
