// SPDX-License-Identifier: GPL-2.0-or-later
// The SET_BASE and DRAW_INDIRECT replacements tell the renderer of their packets, as the library
// observers did before the replacements took the functions over: without SET_BASE the renderer
// stopped at the first indirect dispatch or draw ("no indirect base set"). DRAW_INDEX_INDIRECT,
// which the library observer never reported, still reports nothing. Owned storage only: the bank
// table and the user-PA query live in a sparse image that holds no game data.
#include "../command_packets.h"
#include "runtime/guest.h"
#include "runtime/render_calls.h"
#include "runtime/render_observer.h"

#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/mman.h>

unsigned char *rt_image = nullptr;
extern "C" void bb_render_emit_set_base(render::PacketBuffer *, uint64_t);
extern "C" void bb_render_emit_draw_indirect(render::PacketBuffer *, uint32_t, uint32_t, uint32_t, uint32_t);
extern "C" void bb_render_emit_draw_index_indirect(render::PacketBuffer *, uint32_t, uint32_t, uint32_t, uint32_t);

namespace {
unsigned checks;
#define CHECK(condition) do { ++checks; if (!(condition)) { \
    std::fprintf(stderr, "CHECK failed: %s:%d: %s\n", __FILE__, __LINE__, #condition); std::exit(1); \
} } while (0)

constexpr uint32_t bank_table_address = 0x04b2bf30, user_pa_query_address = 0x01489c40;
constexpr std::size_t image_bytes = bank_table_address - RT_EBOOT_BASE + 0x1000;
constexpr uint32_t register_origin = 0x2c00, vertex_user_data_base = 0x2c4c;
constexpr std::size_t storage_bytes = 512, initial_offset = 64, set_base_bytes = 16, draw_bytes = 28;
constexpr uint8_t accepted = 1, declined = 0;
// mov eax, 1; ret and xor eax, eax; ret: the query answers whether user PA is on.
constexpr std::array<uint8_t, 6> query_on{0xb8, 0x01, 0x00, 0x00, 0x00, 0xc3};
constexpr std::array<uint8_t, 3> query_off{0x31, 0xc0, 0xc3};

// SET_BASE for an address with bits above 39 and below 3 set: the packet and the renderer keep bits 3-39.
constexpr uint64_t base_argument = 0xab00002043490067ull, base_recorded = 0x2043490060ull;
constexpr uint32_t set_base_header = 0xc0021100, indirect_base_index = 1, base_low_word = 0x43490060, base_high_word = 0x20;
// DRAW_INDIRECT with both SGPRs named in the selectors' low bytes (their high bytes are ignored).
constexpr uint32_t draw_header = 0xc0032400, draw_data_offset = 0x30;
constexpr uint32_t base_vertex_selector = 0x1105, start_instance_selector = 0x2206, base_vertex_sgpr = 5, start_instance_sgpr = 6;
constexpr uint32_t no_sgpr = 0;
// Arguments for the cases that are about room, not values.
constexpr uint64_t other_base = 0x1000;
constexpr uint32_t other_data_offset = 0x10;
constexpr std::size_t base_and_draw_calls = 2, writers_called = 2;

struct SetBaseWords {
    uint32_t header, base_index, address_low, address_high;
};
struct IndirectDrawWords {
    uint32_t header, data_offset, first_register_index, second_register_index;
};

void map_image()
{
    void *image = mmap(nullptr, image_bytes, PROT_READ | PROT_WRITE | PROT_EXEC,
                       MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    CHECK(image != MAP_FAILED);
    rt_image = static_cast<unsigned char *>(image);
    // Every bank the tests name gets the same user-data base.
    const uint32_t base = vertex_user_data_base;
    for (uint32_t bank = 0; bank < RT_SHADER_STAGES; ++bank)
        std::memcpy(static_cast<uint8_t *>(rt_guest(bank_table_address)) + bank * sizeof base, &base, sizeof base);
}

template <std::size_t N> void user_pa(const std::array<uint8_t, N> &code)
{
    std::memcpy(rt_guest(user_pa_query_address), code.data(), code.size());
    __builtin___clear_cache(static_cast<char *>(rt_guest(user_pa_query_address)),
                            static_cast<char *>(rt_guest(user_pa_query_address)) + code.size());
}

// The command buffer, with the packet flags the writers read at +0x28 after it.
struct Commands {
    render::PacketBuffer buffer{};
    uint32_t flags{};
    alignas(8) std::array<uint8_t, storage_bytes> words{};
    unsigned callbacks{};
    uint8_t answer = accepted;
    uintptr_t begin() const { return reinterpret_cast<uintptr_t>(words.data()); }
    Commands()
    {
        buffer.begin = begin();
        buffer.cursor = begin() + initial_offset;
        buffer.limit = begin() + storage_bytes;
    }
};
static_assert(offsetof(Commands, flags) == 0x28);

uint8_t room(render::PacketBuffer *buffer, uint32_t, uintptr_t argument)
{
    auto *commands = reinterpret_cast<Commands *>(argument);
    ++commands->callbacks;
    if (commands->answer) buffer->limit = commands->begin() + storage_bytes;
    return commands->answer;
}

void no_room(Commands &commands, uint8_t answer)
{
    commands.buffer.limit = commands.buffer.cursor;
    commands.buffer.space_callback = room;
    commands.buffer.callback_argument = reinterpret_cast<uintptr_t>(&commands);
    commands.answer = answer;
}

const rt_render_call *recorded(const Commands &commands, std::size_t &count)
{
    return rt_render_submitted(commands.begin(), UINT32_MAX, &count);
}

void base_and_draw(bool user_pa_on)
{
    rt_render_forget();
    if (user_pa_on) user_pa(query_on); else user_pa(query_off);
    Commands commands;
    bb_render_emit_set_base(&commands.buffer, base_argument);
    bb_render_emit_draw_indirect(&commands.buffer, draw_data_offset, RT_STAGE_VERTEX, base_vertex_selector,
                                 start_instance_selector);
    CHECK(commands.buffer.cursor == commands.begin() + initial_offset + set_base_bytes + draw_bytes);
    std::size_t count = 0;
    const rt_render_call *calls = recorded(commands, count);
    CHECK(calls && count == base_and_draw_calls);
    // The base keeps the bits SET_BASE carries (3-31 and 32-39), as the observer recorded it.
    CHECK(calls[0].kind == RT_CALL_INDIRECT_BASE && calls[0].offset == initial_offset);
    CHECK(calls[0].u.indirect_base.address == base_recorded);
    CHECK(calls[1].kind == RT_CALL_DRAW_INDIRECT && calls[1].offset == initial_offset + set_base_bytes);
    CHECK(calls[1].u.draw_indirect.data_offset == draw_data_offset && calls[1].u.draw_indirect.stage == RT_STAGE_VERTEX);
    CHECK(calls[1].u.draw_indirect.base_vertex_sgpr == base_vertex_sgpr);
    CHECK(calls[1].u.draw_indirect.start_instance_sgpr == start_instance_sgpr);
    // The packets themselves are unchanged by the reports.
    SetBaseWords base;
    std::memcpy(&base, commands.words.data() + initial_offset, sizeof base);
    CHECK(base.header == set_base_header && base.base_index == indirect_base_index);
    CHECK(base.address_low == base_low_word && base.address_high == base_high_word);
    IndirectDrawWords draw;
    std::memcpy(&draw, commands.words.data() + initial_offset + set_base_bytes, sizeof draw);
    CHECK(draw.header == draw_header && draw.data_offset == draw_data_offset);
    CHECK(draw.first_register_index == vertex_user_data_base + base_vertex_sgpr - register_origin);
    CHECK(draw.second_register_index == vertex_user_data_base + start_instance_sgpr - register_origin);
}

void room_from_the_callback()
{
    // The buffer moves nowhere, but the packets go where the callback's answer lets them.
    rt_render_forget();
    user_pa(query_off);
    Commands commands;
    no_room(commands, accepted);
    bb_render_emit_set_base(&commands.buffer, other_base);
    no_room(commands, accepted);
    bb_render_emit_draw_indirect(&commands.buffer, other_data_offset, RT_STAGE_PIXEL, no_sgpr, no_sgpr);
    CHECK(commands.callbacks == writers_called);
    std::size_t count = 0;
    const rt_render_call *calls = recorded(commands, count);
    CHECK(calls && count == base_and_draw_calls && calls[0].kind == RT_CALL_INDIRECT_BASE && calls[1].kind == RT_CALL_DRAW_INDIRECT);
    CHECK(calls[1].u.draw_indirect.base_vertex_sgpr == no_sgpr && calls[1].u.draw_indirect.start_instance_sgpr == no_sgpr);
}

void declined_room()
{
    // A refused reservation writes no packet, so the renderer is told of none.
    rt_render_forget();
    user_pa(query_off);
    Commands commands;
    const auto untouched = commands.words;
    no_room(commands, declined);
    bb_render_emit_set_base(&commands.buffer, other_base);
    bb_render_emit_draw_indirect(&commands.buffer, other_data_offset, RT_STAGE_VERTEX, no_sgpr, no_sgpr);
    CHECK(commands.callbacks == writers_called && commands.words == untouched);
    std::size_t count = 0;
    recorded(commands, count);
    CHECK(count == 0);
}

void index_indirect_unreported()
{
    rt_render_forget();
    user_pa(query_off);
    Commands commands;
    bb_render_emit_draw_index_indirect(&commands.buffer, draw_data_offset, RT_STAGE_VERTEX, no_sgpr, no_sgpr);
    CHECK(commands.buffer.cursor == commands.begin() + initial_offset + draw_bytes);
    std::size_t count = 0;
    recorded(commands, count);
    CHECK(count == 0);
}
}  // namespace

int main()
{
    CHECK(rt_render_observer_available());
    map_image();
    base_and_draw(false);
    base_and_draw(true);
    room_from_the_callback();
    declined_room();
    index_indirect_unreported();
    rt_render_forget();
    std::printf("indirect packet observers: %u checks, zero failures\n", checks);
    return 0;
}
