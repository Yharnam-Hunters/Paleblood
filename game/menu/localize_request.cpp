// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the localize request byte (0x05973810). The text input steps raise it and wait for it
// (text_input_steps.cpp); a step of the language object (localize_language.h), from the same step
// table as the reload wait step 0x01d53140 (localize_create_steps.cpp), clears it here once both of
// its loads reached the same state. The byte is declared in localize_request.h.
// Two more users are kept original, too short to hook: 0x01d53530 raises the byte, 0x01d53540
// answers whether no request is pending.
#include <cstdint>

#include "localize_language.h"
#include "localize_request.h"
#include "runtime/original.h"

using menu::localize::LocalizeLanguage;
using menu::localize::load_state_awaited;

namespace {

// The state the language object moves to once both loads are awaited (meaning not established).
constexpr int32_t language_state_after_request = 8;

}  // namespace

// Once both loads are in the awaited state, clears the request byte and moves the language
// object to its next state; otherwise changes nothing. Both loads are read before any write.
extern "C" void bb_menu_localize_request_finish_01d53420(LocalizeLanguage *language)
{
    if (language->first_load->state != load_state_awaited)
        return;
    if (language->second_load->state != load_state_awaited)
        return;
    menu::localize::request_pending.get() = 0;
    language->state = language_state_after_request;
}
