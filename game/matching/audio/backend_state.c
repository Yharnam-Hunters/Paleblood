// SPDX-License-Identifier: GPL-2.0-or-later
// Matching source for the state getter reached through FMOD playback backend tables.
struct PlaybackBackend {
    unsigned char unknown_0000[0x4c];
    unsigned char flags;
};

enum {
    MISSING_OUTPUT = 0x25,
    BACKEND_STATE_BIT = 1u << 5,
};

unsigned int audio_fmod_read_backend_state(const struct PlaybackBackend *backend, unsigned char *out)
{
    if (!out)
        return MISSING_OUTPUT;
    *out = (backend->flags & BACKEND_STATE_BIT) != 0;
    return 0;
}
