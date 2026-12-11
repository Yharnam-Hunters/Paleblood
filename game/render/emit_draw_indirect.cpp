// SPDX-License-Identifier: GPL-2.0-or-later
// Emit DRAW_INDIRECT with its two optional register indices and trailing event or NOP.
#include "indirect_draw_packet.h"
#include "packet_observation.h"

namespace {
// The renderer's observe hook no longer runs here: report the draw where its packet landed.
struct DrawObserver {
    uint32_t data_offset, bank, first_selector, second_selector;
    render::PacketObservation call{};
    void reserved(const render::PacketBuffer *commands, uintptr_t cursor) { call = render::observe_packet(commands, cursor); }
    void written()
    {
        constexpr uint32_t selector_mask = 0xff; // the register selectors are bytes
        if (call.available)
            rt_observe_draw_indirect(call.buffer, call.offset, data_offset, static_cast<rt_shader_stage>(bank),
                                     first_selector & selector_mask, second_selector & selector_mask);
    }
};
}  // namespace

extern "C" void bb_render_emit_draw_indirect(render::PacketBuffer *commands, uint32_t data_offset,
                                             uint32_t bank, uint32_t first_selector, uint32_t second_selector)
{
    constexpr uint32_t draw_header = 0xc0032400;
    constexpr uint32_t auto_index_source = 2;
    render::emit_indirect_draw<draw_header, auto_index_source>(commands, data_offset, bank, first_selector, second_selector,
                                                             DrawObserver{data_offset, bank, first_selector, second_selector});
}
