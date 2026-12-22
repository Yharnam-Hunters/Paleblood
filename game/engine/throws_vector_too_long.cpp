// SPDX-License-Identifier: GPL-2.0-or-later
// The family throws_vector_too_long (symbols/families.csv): the length error of the engine's
// vector<T>, one copy for each value type, every copy `push rbp; mov rbp, rsp; lea rdi, [message];
// call 0x02fbf1b8`. It throws the C++ library's length error (list_push_back.h) with the one
// message "vector<T> too long" all copies share; the throw does not return.
#include "list_push_back.h"
#include "runtime/original.h"

namespace {

RT_GLOBAL(0x04d40ada, vector_too_long_message, const char);

}  // namespace

extern "C" void bb_engine_throws_vector_too_long(void)
{
    engine::throw_length_error(vector_too_long_message.address());
    __builtin_unreachable();
}
