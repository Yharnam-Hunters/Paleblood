// SPDX-License-Identifier: GPL-2.0-or-later
// Files opened through the C library's stdio: a holder of three FILE pointers that closes them all.
#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace {

struct CFile;   // the C library's FILE

RT_ORIGINAL(0x02fbe7b8, c_fclose, int32_t(CFile *));

// Three files closed together; which file is which is not known yet.
constexpr size_t stream_file_count = 3;
struct StreamFiles {
    CFile *files[stream_file_count];
};

}  // namespace

// Closes and clears each open file, last to first. Callers around 0x02e62f32..0x02e6309b.
extern "C" void bb_loading_stdio_close_files(StreamFiles *holder)
{
    for (size_t i = stream_file_count; i-- > 0;) {
        if (!holder->files[i]) continue;
        c_fclose(holder->files[i]);
        holder->files[i] = nullptr;
    }
}
