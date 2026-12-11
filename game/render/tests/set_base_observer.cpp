// SPDX-License-Identifier: GPL-2.0-or-later
// The SET_BASE replacement tells the renderer the indirect base: the real record, and absent hosts.
#include "../command_flags.h"
#include "../packet_observation.h"

#if !defined(PB_SET_BASE_OBSERVER_ABSENT)
#include "runtime/render_calls.h"
#endif

#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>

extern "C" void bb_render_emit_set_base(render::PacketBuffer *, uint64_t);

namespace {
unsigned checks, scenarios;
#define CHECK(condition) do { ++checks; if (!(condition)) { \
    std::fprintf(stderr, "CHECK failed: %s:%d: %s\n", __FILE__, __LINE__, #condition); std::exit(1); \
} } while (0)
constexpr std::size_t storage_bytes = 512, initial_offset = 64, redirected_offset = 128, packet_bytes = 16;
constexpr uint32_t packet_words = packet_bytes / 4, set_base_header = 0xc0021100, shader_type_bit = 2;
constexpr uint8_t accepted = 0x80, packet_seed = 0x6b, replacement_seed = 0x7c;
constexpr uint64_t low_mask = 0xfffffff8, high_mask = 0xff;
constexpr unsigned high_shift = 32;
// The packet's dwords: header, base index, address bits 3-31, address bits 32-39.
constexpr uintptr_t index_at = 4, low_at = 8, high_at = 12;
constexpr std::size_t sample = 3; // addresses[sample] has bits in both halves
constexpr std::array<uint64_t, 7> addresses{0, 7, 8, 0x12345678, 0xfffffff8, 0xff'ffff'fff8, UINT64_MAX};

template <typename T> void field(render::PacketBuffer *commands, std::size_t offset, T value)
{
    std::memcpy(reinterpret_cast<uint8_t *>(commands) + offset, &value, sizeof(value));
}

uint32_t word_at(uintptr_t at)
{
    uint32_t value;
    std::memcpy(&value, reinterpret_cast<const void *>(at), sizeof value);
    return value;
}


struct Fixture {
    alignas(uintptr_t) std::array<uint8_t, sizeof(render::CommandPacketFlags)> prefix{};
    alignas(uintptr_t) std::array<uint8_t, storage_bytes> packet{}, replacement{};
    unsigned callback_count{};
    uint8_t callback_result = accepted;
    render::PacketBuffer *commands() { return reinterpret_cast<render::PacketBuffer *>(prefix.data()); }
    uintptr_t begin() const { return reinterpret_cast<uintptr_t>(packet.data()); }
    void storage(uintptr_t begin, uintptr_t cursor, uintptr_t limit)
    {
        field(commands(), offsetof(render::PacketBuffer, begin), begin);
        field(commands(), offsetof(render::PacketBuffer, cursor), cursor);
        field(commands(), offsetof(render::PacketBuffer, limit), limit);
    }
    Fixture()
    {
        packet.fill(packet_seed); replacement.fill(replacement_seed);
        storage(begin(), begin() + initial_offset, begin() + storage_bytes);
    }
};

#if !defined(PB_SET_BASE_OBSERVER_ABSENT)
// What SET_BASE carries of an address: bits 3-31 and 32-39.
uint64_t carried(uint64_t address) { return (address & low_mask) | ((address >> high_shift) & high_mask) << high_shift; }

uint8_t reserve(render::PacketBuffer *commands, uint32_t requested, uintptr_t argument)
{
    auto &fixture = *reinterpret_cast<Fixture *>(argument);
    CHECK(requested == packet_words); ++fixture.callback_count;
    const uintptr_t begin = reinterpret_cast<uintptr_t>(fixture.replacement.data());
    field(commands, offsetof(render::PacketBuffer, begin), begin);
    field(commands, offsetof(render::PacketBuffer, cursor), begin + redirected_offset);
    field(commands, offsetof(render::PacketBuffer, limit), begin + storage_bytes);
    return fixture.callback_result;
}

// A full buffer: the reservation goes through the callback, which moves to the replacement storage.
void full(Fixture &fixture)
{
    const uintptr_t cursor = fixture.begin() + initial_offset;
    fixture.storage(fixture.begin(), cursor, cursor);
    field(fixture.commands(), offsetof(render::PacketBuffer, space_callback), render::PacketSpaceCallback(reserve));
    field(fixture.commands(), offsetof(render::PacketBuffer, callback_argument), reinterpret_cast<uintptr_t>(&fixture));
}

#endif

void packet_written(uintptr_t at, uint64_t address, uint32_t flags)
{
    CHECK(word_at(at) == (set_base_header | (flags & shader_type_bit)));
    CHECK(word_at(at + index_at) == 1);
    CHECK(word_at(at + low_at) == (static_cast<uint32_t>(address) & low_mask));
    CHECK(word_at(at + high_at) == (static_cast<uint32_t>(address >> high_shift) & high_mask));
}

#if !defined(PB_SET_BASE_OBSERVER_ABSENT)
void recorded(uintptr_t begin, uintptr_t at, uint64_t address)
{
    std::size_t count;
    const rt_render_call *calls = rt_render_submitted(begin, UINT32_MAX, &count);
    CHECK(calls && count == 1);
    CHECK(calls[0].kind == RT_CALL_INDIRECT_BASE);
    CHECK(calls[0].offset == at - begin);
    CHECK(calls[0].u.indirect_base.address == carried(address));
}

void nothing_recorded(uintptr_t begin)
{
    std::size_t count;
    rt_render_submitted(begin, UINT32_MAX, &count);
    CHECK(count == 0);
}

void observed()
{
    CHECK(rt_render_observer_available());
    for (uint64_t address : addresses) {
        for (uint32_t flags : {0u, shader_type_bit, UINT32_MAX}) {
            ++scenarios; rt_render_forget(); Fixture fixture;
            field(fixture.commands(), offsetof(render::CommandPacketFlags, flags), flags);
            const uintptr_t at = fixture.begin() + initial_offset;
            bb_render_emit_set_base(fixture.commands(), address);
            packet_written(at, address, flags); recorded(fixture.begin(), at, address);
            CHECK(render::packet_cursor(fixture.commands()) == at + packet_bytes);
        }
    }
    // Through the space callback: the call is recorded where the packet went.
    ++scenarios; rt_render_forget(); Fixture moved; full(moved);
    bb_render_emit_set_base(moved.commands(), addresses[sample]);
    const uintptr_t begin = reinterpret_cast<uintptr_t>(moved.replacement.data());
    CHECK(moved.callback_count == 1);
    packet_written(begin + redirected_offset, addresses[sample], 0);
    recorded(begin, begin + redirected_offset, addresses[sample]);
    nothing_recorded(moved.begin());
    // A refused reservation writes no packet and records nothing.
    ++scenarios; rt_render_forget(); Fixture refused; full(refused); refused.callback_result = 0;
    const auto untouched = refused.replacement;
    bb_render_emit_set_base(refused.commands(), addresses[sample]);
    CHECK(refused.callback_count == 1 && refused.replacement == untouched);
    nothing_recorded(reinterpret_cast<uintptr_t>(refused.replacement.data()));
    nothing_recorded(refused.begin());
    // The packet over the command buffer's begin and limit: the call is filed by the begin read
    // before the stores overwrite it (the live cursor, past them, still advances).
    ++scenarios; rt_render_forget(); Fixture aliased;
    const uintptr_t prefix = reinterpret_cast<uintptr_t>(aliased.prefix.data());
    aliased.storage(prefix, prefix, prefix + storage_bytes);
    bb_render_emit_set_base(aliased.commands(), addresses[sample]);
    packet_written(prefix, addresses[sample], 0);
    recorded(prefix, prefix, addresses[sample]);
    CHECK(render::packet_cursor(aliased.commands()) == prefix + packet_bytes);
    rt_render_forget();
}
#endif

// No renderer host: the packet all the same, and no observer call.
void headless()
{
    if (rt_render_observer_available()) return;
    for (uint64_t address : addresses) {
        ++scenarios; Fixture fixture;
        const uintptr_t at = fixture.begin() + initial_offset;
        bb_render_emit_set_base(fixture.commands(), address);
        packet_written(at, address, 0);
        CHECK(render::packet_cursor(fixture.commands()) == at + packet_bytes);
    }
}
}  // namespace

int main()
{
    headless();
#if !defined(PB_SET_BASE_OBSERVER_ABSENT)
    observed();
#else
    CHECK(!rt_render_observer_available());
#endif
    std::printf("SET_BASE observer: %u scenarios, %u checks, zero failures\n", scenarios, checks);
    return 0;
}
