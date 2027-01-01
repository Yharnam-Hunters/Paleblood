// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: the object of SprjRemoRes, which loads and releases the resources of one cutscene
// ("remo" is the game's word for a cutscene), and what its steps call. The setup at 0x02102940
// fills its thirteen-entry step table (STEP_Init, STEP_Load_Init, STEP_LoadRemobnd_Init,
// STEP_LoadRemobnd_Wait, STEP_LoadExtraResource_Init, STEP_LoadExtraResource_Wait,
// STEP_LoadMapTpf_Init, STEP_LoadMapTpf_Wait, STEP_ResourceIsReady, STEP_Unload_Init,
// STEP_Unload_Wait, STEP_ResourceIsEmpty, STEP_Finish); remo_res_steps.cpp replaces seven of them.
// What the fields are beyond what these steps do with them is not established: those are named
// after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

#include "../engine/wide_string.h"
#include "../menu/scaleform_glue.h"

// The file singleton's type, defined in ai/area_block_step.h; this header only passes pointers to it.
namespace ai::area_block {
struct SprjFile;
}

namespace loading::remo_res {

using LoadingFile = menu::scaleform::LoadingFile;

struct RemoRes;
struct RemoResVtable {
    void *unknown_slots[5];
    void (*go_to_step)(RemoRes *, int32_t step);   // stores the table entry that runs next
    void *unknown_slot_0x30;
    void (*mark_done)(RemoRes *);                  // sets the byte at +0x58
};
static_assert(offsetof(RemoResVtable, go_to_step) == 0x28 && offsetof(RemoResVtable, mark_done) == 0x38);

// The object the step table's entries are called with, as far as these steps see it.
struct RemoRes {
    const RemoResVtable *vtable;
    uint8_t unknown_0x08[0xd0];
    uint32_t remo_id;            // the cutscene's id, which names its remobnd file
    uint32_t map_id;             // the map's id, which names its msb file
    uint8_t unknown_0xe0[0xc];
    uint8_t flags;
    uint8_t unknown_0xed[0x3];
    LoadingFile *remobnd_file;
    LoadingFile *msb_file;
};
static_assert(offsetof(RemoRes, remo_id) == 0xd8 && offsetof(RemoRes, map_id) == 0xdc);
static_assert(offsetof(RemoRes, flags) == 0xec && offsetof(RemoRes, remobnd_file) == 0xf0);
static_assert(offsetof(RemoRes, msb_file) == 0xf8 && sizeof(RemoRes) == 0x100);

// The flags. What sets bit 0 is not established; the steps only load while it is clear and bit 1
// is set. Bits 2 and 4 let the remobnd and the map texture steps go on. The class sets bits 1, 2
// and 4 through small functions of its own; who calls them is not established.
constexpr uint8_t flag_bit_0 = 0x01;
constexpr uint8_t flag_load_wanted = 0x02;
constexpr uint8_t flag_bit_2 = 0x04;
constexpr uint8_t flag_bit_4 = 0x10;
constexpr uint8_t flag_ready = 0x20;   // set by STEP_ResourceIsReady
constexpr uint8_t flag_empty = 0x40;   // set by STEP_ResourceIsEmpty

inline bool load_wanted(uint8_t flags)
{
    return (flags & (flag_bit_0 | flag_load_wanted)) == flag_load_wanted;
}

// Table entries the steps go to.
constexpr int32_t step_load_init = 1;
constexpr int32_t step_unload_init = 9;

// Raises the index of the table entry that runs next; it ends with the step counter's debug report
// (236 bytes, kept original).
RT_ORIGINAL(0x02105cf0, count_step, void(RemoRes *));

// Walks the object's list of map parts and passes them to a manager; its answer ends the wait for
// the map's textures (248 bytes, kept original; what it waits for is not established).
RT_ORIGINAL(0x02100ee0, check_map_parts, bool(RemoRes *));

// Build the path of the cutscene's remobnd file and of the map's msb file from an id, in a string
// they construct (240 bytes each, kept original).
RT_ORIGINAL(0x02106bc0, remobnd_path, void(engine::WideString *out, const uint32_t *remo_id));
RT_ORIGINAL(0x01ec8640, msb_path, void(engine::WideString *out, const uint32_t *map_id));

// Ask the file singleton for a file by path; the answer may still be loading (384 and 389 bytes,
// kept original). The msb request's last argument is 0 at this call (its meaning is not
// established).
RT_ORIGINAL(0x01823070, request_remobnd, LoadingFile *(ai::area_block::SprjFile *, const char16_t *path));
RT_ORIGINAL(0x01823450, request_msb,
            LoadingFile *(ai::area_block::SprjFile *, const char16_t *path, uint64_t unknown));

}  // namespace loading::remo_res
