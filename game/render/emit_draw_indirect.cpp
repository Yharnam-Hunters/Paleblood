// SPDX-License-Identifier: GPL-2.0-or-later
// Emit DRAW_INDIRECT with its two optional register indices and trailing event or NOP.
// The renderer is told of the draw as the library observer reported it: the bank is the stage, and the
// selectors' low bytes are the base-vertex and start-instance SGPRs (0 for none).
#include "indirect_draw_packet.h"

extern "C" void bb_render_emit_draw_indirect(render::PacketBuffer *commands, uint32_t data_offset,
                                             uint32_t bank, uint32_t first_selector, uint32_t second_selector)
{
    constexpr uint32_t draw_header = 0xc0032400;
    constexpr uint32_t auto_index_source = 2;
    constexpr uint32_t sgpr_selector_mask = 0xff;
    const auto call = render::emit_indirect_draw<draw_header, auto_index_source, true>(commands, data_offset, bank,
                                                                                       first_selector, second_selector);
    if (call.available)
        rt_observe_draw_indirect(call.buffer, call.offset, data_offset, static_cast<rt_shader_stage>(bank),
                                 first_selector & sgpr_selector_mask, second_selector & sgpr_selector_mask);
}
