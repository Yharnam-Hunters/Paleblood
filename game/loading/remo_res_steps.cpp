// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: seven steps of SprjRemoRes (remo_res_step.h), which loads and releases the resources of
// one cutscene: they request the cutscene's remobnd file and the map's msb file, wait for them,
// wait for the map's textures, and mark the resources ready or empty. Apart from
// STEP_ResourceIsEmpty, a step that finds the load no longer wanted goes to STEP_Unload_Init.
// STEP_LoadExtraResource_Init, STEP_LoadExtraResource_Wait and STEP_Unload_Init stay original for
// now; STEP_Init, STEP_Unload_Wait and STEP_Finish have copies elsewhere.
#include "remo_res_step.h"

#include "../engine/next_step_missing_report.h"
#include "../menu/title_menu_step.h"

namespace remo_res = loading::remo_res;

using ai::area_block::SprjFile;
using engine::WideString;
using engine::next_step_missing::text_of;
using remo_res::RemoRes;

namespace {

// Moves on to the next entry of the step table. The vtable is read after the count.
void move_on(RemoRes *step)
{
    remo_res::count_step(step);
    step->vtable->mark_done(step);
}

void go_to_unload(RemoRes *step)
{
    step->vtable->go_to_step(step, remo_res::step_unload_init);
}

bool is_loaded(const remo_res::LoadingFile *file)
{
    return file->state == menu::scaleform::loading_file_loaded;
}

}  // namespace

// STEP_Load_Init: the resources are neither ready nor empty from here on, whatever comes next.
extern "C" void bb_loading_remo_res_step_load_init_02101000(RemoRes *step)
{
    uint8_t flags = step->flags;
    step->flags = flags & static_cast<uint8_t>(~(remo_res::flag_ready | remo_res::flag_empty));
    if (remo_res::load_wanted(flags))
        move_on(step);
    else
        go_to_unload(step);
}

// STEP_LoadRemobnd_Init: once bit 2 is set, requests the cutscene's remobnd file and the map's msb
// file, and moves on. SprjFile is taken again for the second request, each time before the path is
// built. The files are stored as they come, null included.
extern "C" void bb_loading_remo_res_step_load_remobnd_init_02101050(RemoRes *step)
{
    uint8_t flags = step->flags;
    if (!remo_res::load_wanted(flags)) {
        go_to_unload(step);
        return;
    }
    if (!(flags & remo_res::flag_bit_2))
        return;

    SprjFile *files = menu::title::require_sprj_file();
    WideString remobnd_path;
    remo_res::remobnd_path(&remobnd_path, &step->remo_id);
    step->remobnd_file = remo_res::request_remobnd(files, text_of(remobnd_path));
    engine::wide_string_release(&remobnd_path);

    files = menu::title::require_sprj_file();
    WideString msb_path;
    remo_res::msb_path(&msb_path, &step->map_id);
    step->msb_file = remo_res::request_msb(files, text_of(msb_path), 0);
    engine::wide_string_release(&msb_path);

    move_on(step);
}

// STEP_LoadRemobnd_Wait: waits for both files. The second one is only looked at once the first one
// is loaded.
extern "C" void bb_loading_remo_res_step_load_remobnd_wait_02101200(RemoRes *step)
{
    if (!remo_res::load_wanted(step->flags)) {
        go_to_unload(step);
        return;
    }
    if (is_loaded(step->remobnd_file) && is_loaded(step->msb_file))
        move_on(step);
}

// STEP_LoadMapTpf_Init: runs the map check without waiting for its answer, then moves on once bit 4
// is set (the flags are read again after the check).
extern "C" void bb_loading_remo_res_step_load_map_tpf_init_02102210(RemoRes *step)
{
    if (!remo_res::load_wanted(step->flags)) {
        go_to_unload(step);
        return;
    }
    remo_res::check_map_parts(step);
    if (step->flags & remo_res::flag_bit_4)
        move_on(step);
}

// STEP_LoadMapTpf_Wait: waits until the map check answers yes.
extern "C" void bb_loading_remo_res_step_load_map_tpf_wait_02102270(RemoRes *step)
{
    if (!remo_res::load_wanted(step->flags)) {
        go_to_unload(step);
        return;
    }
    if (remo_res::check_map_parts(step))
        move_on(step);
}

// STEP_ResourceIsReady: marks the resources ready and stays here, running the map check every time,
// until the load is no longer wanted.
extern "C" void bb_loading_remo_res_step_resource_is_ready_021022d0(RemoRes *step)
{
    uint8_t flags = step->flags;
    step->flags = flags | remo_res::flag_ready;
    if (remo_res::load_wanted(flags))
        remo_res::check_map_parts(step);
    else
        go_to_unload(step);
}

// STEP_ResourceIsEmpty: marks the resources empty and stays here until a load is wanted, which goes
// back to STEP_Load_Init, or until bit 0 is set, which moves on to STEP_Finish. The first one marks
// the step done itself, since going to a step does not.
extern "C" void bb_loading_remo_res_step_resource_is_empty_02102770(RemoRes *step)
{
    uint8_t flags = step->flags;
    step->flags = flags | remo_res::flag_empty;
    if (remo_res::load_wanted(flags)) {
        step->vtable->go_to_step(step, remo_res::step_load_init);
        step->vtable->mark_done(step);
    } else if (flags & remo_res::flag_bit_0) {
        move_on(step);
    }
}
