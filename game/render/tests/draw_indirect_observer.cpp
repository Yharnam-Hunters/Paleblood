// SPDX-License-Identifier: GPL-2.0-or-later
// The DRAW_INDIRECT replacement tells the renderer its draw; DRAW_INDEX_INDIRECT, which shares the
// packet writer, tells nothing. Absent hosts get the packets alone.
#include "../indirect_draw_packet.h"
#include "../packet_observation.h"

#if !defined(PB_DRAW_INDIRECT_OBSERVER_ABSENT)
#include "runtime/render_calls.h"
#endif

#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/mman.h>

unsigned char *rt_image = nullptr;
extern "C" void bb_render_emit_draw_indirect(render::PacketBuffer *, uint32_t, uint32_t, uint32_t, uint32_t);
extern "C" void bb_render_emit_draw_index_indirect(render::PacketBuffer *, uint32_t, uint32_t, uint32_t, uint32_t);

namespace {
unsigned checks, scenarios;
#define CHECK(condition) do { ++checks; if (!(condition)) { \
    std::fprintf(stderr, "CHECK failed: %s:%d: %s\n", __FILE__, __LINE__, #condition); std::exit(1); \
} } while (0)
constexpr std::size_t storage_bytes = 512, initial_offset = 64, redirected_offset = 128;
constexpr std::size_t draw_bytes = sizeof(render::IndirectDrawPacket), trailing_bytes = 8;
constexpr uint32_t packet_words = 7, draw_header = 0xc0032400, index_draw_header = 0xc0032500;
constexpr uint8_t accepted = 0x80, packet_seed = 0x6b, replacement_seed = 0x7c;
constexpr uint32_t banks = 4, bank_base_step = 0x100, register_origin = 0x2c00;
constexpr uint8_t mov_eax = 0xb8, ret = 0xc3; // the stand-in for the original's PA query: mov eax, imm32; ret
constexpr std::size_t stub_bytes = 6, image_bytes = std::size_t(128) << 20; // past the bank table
struct Draw {
    uint32_t data_offset, bank, first_selector, second_selector;
};
constexpr std::array<Draw, 6> draws{{{0, 0, 0, 0}, {4, 1, 1, 2}, {0x40, 2, 0x1ff, 0x2fe}, {0xfffc, 3, 0xff, 0},
                                     {0x100, 0, 0x12345601, 0xabcdef02}, {UINT32_MAX & ~3u, 3, 0, 0x80}}};
constexpr std::size_t sample = 2; // draws[sample] has selector bits above the low byte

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

// A stand-in image holding what the writer reads of the original: the PA query and the bank table.
void map_image()
{
    void *image = mmap(nullptr, image_bytes, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
    CHECK(image != MAP_FAILED);
    rt_image = static_cast<unsigned char *>(image);
    auto *table = const_cast<uint32_t *>(render::indirect_register_base_words.address());
    const auto query = reinterpret_cast<uintptr_t>(render::record_step_user_pa_enabled.address());
    const uintptr_t image_end = reinterpret_cast<uintptr_t>(rt_image) + image_bytes;
    CHECK(reinterpret_cast<uintptr_t>(table + banks) <= image_end && query + stub_bytes <= image_end);
    for (uint32_t bank = 0; bank < banks; bank++) table[bank] = register_origin + bank * bank_base_step;
}

// The PA query's answer: an event write (1) or a NOP (0) after the draw.
void pa_enabled(uint8_t enabled)
{
    auto *code = static_cast<uint8_t *>(render::record_step_user_pa_enabled.address());
    const std::array<uint8_t, stub_bytes> stub{mov_eax, enabled, 0, 0, 0, ret};
    std::memcpy(code, stub.data(), stub.size());
    __builtin___clear_cache(reinterpret_cast<char *>(code), reinterpret_cast<char *>(code + stub.size()));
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

constexpr uint32_t event_write_header = 0xc0004600, nop_header = 0xc0001000, auto_index = 2, dma_index = 0;

// The draw packet and the trailing packet the PA query chose (flags 0: no shader-type bit).
void packet_written(uintptr_t at, uint32_t header, const Draw &d, uint8_t enabled)
{
    const auto *packet = reinterpret_cast<const render::IndirectDrawPacket *>(at);
    CHECK(word_at(at) == header);
    CHECK(packet->initiator.get() == (header == draw_header ? auto_index : dma_index));
    CHECK(word_at(at + draw_bytes) == (enabled ? event_write_header : nop_header));
    CHECK(packet->data_offset.get() == d.data_offset);
    const uint32_t base = register_origin + d.bank * bank_base_step;
    const auto index = [base](uint32_t selector) {
        return static_cast<uint8_t>(selector) ? static_cast<uint16_t>(base + static_cast<uint8_t>(selector) - register_origin) : 0u;
    };
    CHECK(packet->first_register_index.get() == index(d.first_selector));
    CHECK(packet->second_register_index.get() == index(d.second_selector));
}

#if !defined(PB_DRAW_INDIRECT_OBSERVER_ABSENT)
constexpr uint32_t selector_mask = 0xff;
// A packet starting this many bytes before the command buffer's fields ends inside its begin, short of
// its cursor; the trailing packet then lands on its limit.
constexpr uintptr_t overlap_lead = 12, overlap_limit = 0x100;

// Packet storage with the command buffer's fields right after it.
struct Overlapped {
    alignas(uintptr_t) std::array<uint8_t, storage_bytes + sizeof(render::CommandPacketFlags)> bytes{};
    uintptr_t storage() const { return reinterpret_cast<uintptr_t>(bytes.data()); }
    uintptr_t prefix() const { return storage() + storage_bytes; }
    render::PacketBuffer *commands() { return reinterpret_cast<render::PacketBuffer *>(bytes.data() + storage_bytes); }
    void layout(uintptr_t begin, uintptr_t cursor, uintptr_t limit)
    {
        field(commands(), offsetof(render::PacketBuffer, begin), begin);
        field(commands(), offsetof(render::PacketBuffer, cursor), cursor);
        field(commands(), offsetof(render::PacketBuffer, limit), limit);
    }
};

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

void recorded(uintptr_t begin, uintptr_t at, const Draw &d)
{
    std::size_t count;
    const rt_render_call *calls = rt_render_submitted(begin, UINT32_MAX, &count);
    CHECK(calls && count == 1);
    CHECK(calls[0].kind == RT_CALL_DRAW_INDIRECT);
    CHECK(calls[0].offset == at - begin);
    CHECK(calls[0].u.draw_indirect.data_offset == d.data_offset);
    CHECK(calls[0].u.draw_indirect.stage == static_cast<rt_shader_stage>(d.bank));
    CHECK(calls[0].u.draw_indirect.base_vertex_sgpr == (d.first_selector & selector_mask));
    CHECK(calls[0].u.draw_indirect.start_instance_sgpr == (d.second_selector & selector_mask));
}

void nothing_recorded(uintptr_t begin)
{
    std::size_t count;
    rt_render_submitted(begin, UINT32_MAX, &count);
    CHECK(count == 0);
}

void emit(Fixture &fixture, const Draw &d)
{
    bb_render_emit_draw_indirect(fixture.commands(), d.data_offset, d.bank, d.first_selector, d.second_selector);
}

void observed()
{
    CHECK(rt_render_observer_available());
    for (uint8_t enabled : {uint8_t(0), uint8_t(1)}) {
        pa_enabled(enabled);
        for (const Draw &d : draws) {
            ++scenarios; rt_render_forget(); Fixture fixture;
            const uintptr_t at = fixture.begin() + initial_offset;
            emit(fixture, d);
            packet_written(at, draw_header, d, enabled); recorded(fixture.begin(), at, d);
            CHECK(render::packet_cursor(fixture.commands()) == at + draw_bytes + trailing_bytes);
            // the indexed writer shares the packet code and reports nothing
            ++scenarios; rt_render_forget(); Fixture indexed;
            bb_render_emit_draw_index_indirect(indexed.commands(), d.data_offset, d.bank, d.first_selector, d.second_selector);
            packet_written(indexed.begin() + initial_offset, index_draw_header, d, enabled); nothing_recorded(indexed.begin());
            // The packet over the command buffer's begin (not its cursor): filed by the begin read
            // before the stores overwrite it.
            ++scenarios; rt_render_forget(); Overlapped overlapped;
            const uintptr_t storage = overlapped.storage(), cursor = overlapped.prefix() - overlap_lead;
            overlapped.layout(storage, cursor, overlapped.prefix() + overlap_limit);
            bb_render_emit_draw_indirect(overlapped.commands(), d.data_offset, d.bank, d.first_selector, d.second_selector);
            recorded(storage, cursor, d);
            CHECK(render::packet_cursor(overlapped.commands()) == cursor + draw_bytes + trailing_bytes);
        }
    }
    const Draw &d = draws[sample];
    // Through the space callback: the call is recorded where the packet went.
    ++scenarios; rt_render_forget(); Fixture moved; full(moved); emit(moved, d);
    const uintptr_t begin = reinterpret_cast<uintptr_t>(moved.replacement.data());
    CHECK(moved.callback_count == 1);
    packet_written(begin + redirected_offset, draw_header, d, 1);
    recorded(begin, begin + redirected_offset, d);
    nothing_recorded(moved.begin());
    // A refused reservation writes no packet and records nothing.
    ++scenarios; rt_render_forget(); Fixture refused; full(refused); refused.callback_result = 0;
    const auto untouched = refused.replacement;
    emit(refused, d);
    CHECK(refused.callback_count == 1 && refused.replacement == untouched);
    nothing_recorded(reinterpret_cast<uintptr_t>(refused.replacement.data()));
    nothing_recorded(refused.begin());
    rt_render_forget();
}
#endif

// No renderer host: the packet all the same, and no observer call.
void headless()
{
    if (rt_render_observer_available()) return;
    pa_enabled(0);
    for (const Draw &d : draws) {
        ++scenarios; Fixture fixture;
        const uintptr_t at = fixture.begin() + initial_offset;
        bb_render_emit_draw_indirect(fixture.commands(), d.data_offset, d.bank, d.first_selector, d.second_selector);
        packet_written(at, draw_header, d, 0);
        CHECK(render::packet_cursor(fixture.commands()) == at + draw_bytes + trailing_bytes);
    }
}
}  // namespace

int main()
{
    map_image();
    headless();
#if !defined(PB_DRAW_INDIRECT_OBSERVER_ABSENT)
    observed();
#else
    CHECK(!rt_render_observer_available());
#endif
    std::printf("DRAW_INDIRECT observer: %u scenarios, %u checks, zero failures\n", scenarios, checks);
    return 0;
}
