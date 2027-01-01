// SPDX-License-Identifier: GPL-2.0-or-later
// Save: five steps of SprjSaveDataLoadStepForNotTitleFlow (save_data_load_step.h), the step that
// loads the save data when the game does not come through the title flow: it sets up the manager's
// storage and waits for it, starts the load of each character slot and moves to the next one, and
// starts the load of the options. STEP_LoadSaveData_Wait (0x01dc5350) and
// STEP_LoadOptionSaveData_Wait (0x01dc55a0) read the global at 0x0593b130, which is declared in a
// .cpp file whose rows are recorded, so they stay original for now. STEP_Init and STEP_Finish are
// too short to hook. The manager is read again before each call, as the original does.
#include "save_data_load_step.h"

#include "../engine/loads_idle.h"

namespace data_load_step = save::data_load_step;

using data_load_step::LoadState;
using data_load_step::SaveDataLoadStep;
using data_load_step::SaveLoadMan;
using data_load_step::SaveStorage;
using data_load_step::UserNode;

// STEP_SelectDefaultStorage: a manager without storage gets one, built in memory from the storage
// heap with the id of the first user in the list (-1 when the list is empty); a failed allocation
// stores null. Then the step moves on.
extern "C" void bb_save_data_load_step_select_storage_01dc51d0(SaveDataLoadStep *step)
{
    SaveLoadMan *manager = data_load_step::save_load_man();
    if (manager->storage == nullptr) {
        auto *storage = static_cast<SaveStorage *>(data_load_step::storage_heap()->allocate(
            data_load_step::storage_size, data_load_step::storage_alignment));
        if (storage == nullptr) {
            manager->storage = nullptr;
        } else {
            UserNode *users = data_load_step::user_list_owner()->users;
            UserNode *first = users->next;
            int32_t user_id = first == users ? data_load_step::no_user : first->user_id;
            data_load_step::storage_construct(storage, &user_id);
            manager->storage = storage;
        }
    }
    data_load_step::step_next(step);
}

// STEP_SelectDefaultStorage_Wait: waits while the storage is being set up, moves on once it is
// ready, and goes to STEP_Finish on any other answer.
extern "C" void bb_save_data_load_step_wait_storage_01dc52a0(SaveDataLoadStep *step)
{
    int32_t state = data_load_step::storage_state(data_load_step::save_load_man());
    if (state == data_load_step::storage_busy)
        return;
    if (state == data_load_step::storage_ready)
        data_load_step::step_next(step);
    else
        data_load_step::step_go_to(step, data_load_step::step_finish);
}

// STEP_LoadSaveData: with the engine loads busy it goes to STEP_LoadOptionSaveData; past the last
// character slot, or when the load does not start, it goes to STEP_Finish. The slot is read again
// after the manager is.
extern "C" void bb_save_data_load_step_load_slot_01dc52f0(SaveDataLoadStep *step)
{
    if (!engine::loads_idle()) {
        data_load_step::step_go_to(step, data_load_step::step_load_option_save_data);
        return;
    }
    if (data_load_step::loading_slot.get() > data_load_step::last_character_slot) {
        data_load_step::step_go_to(step, data_load_step::step_finish);
        return;
    }
    SaveLoadMan *manager = data_load_step::save_load_man();
    if (data_load_step::start_load(manager, data_load_step::loading_slot.get(), 0))
        data_load_step::step_next(step);
    else
        data_load_step::step_go_to(step, data_load_step::step_finish);
}

// STEP_LoadSaveData_CompleteCheck: raises the slot; past the last character slot the step moves
// on, otherwise it goes back to STEP_LoadSaveData.
extern "C" void bb_save_data_load_step_next_slot_01dc54d0(SaveDataLoadStep *step)
{
    int32_t slot = ++data_load_step::loading_slot.get();
    if (slot > data_load_step::last_character_slot)
        data_load_step::step_next(step);
    else
        data_load_step::step_go_to(step, data_load_step::step_load_save_data);
}

// STEP_LoadOptionSaveData: from the idle state it starts the options' load, and once that starts
// it marks the load started and moves on. Otherwise (the state reread after the start) it polls the
// manager when the level byte allows it: done marks the load reading, busy leaves it, any other
// answer clears it; below that level it marks the load reading. That branch never moves on.
extern "C" void bb_save_data_load_step_load_options_01dc5500(SaveDataLoadStep *step)
{
    LoadState *load = data_load_step::load_state();
    if (load->state == data_load_step::load_idle) {
        bool started = data_load_step::start_load(data_load_step::save_load_man(), data_load_step::option_slot, 0);
        load = data_load_step::load_state();
        if (started) {
            load->state = data_load_step::load_started;
            data_load_step::step_next(step);
            return;
        }
    }
    if (load->poll_level < data_load_step::poll_from_level) {
        load->state = data_load_step::load_reading;
        return;
    }
    int32_t answer = data_load_step::poll(data_load_step::save_load_man(), 0, 0);
    if (answer == data_load_step::poll_busy)
        return;
    data_load_step::load_state()->state =
        answer == data_load_step::poll_done ? data_load_step::load_reading : data_load_step::load_idle;
}
