// SPDX-License-Identifier: GPL-2.0-or-later
// Copies of the engine's vector arrays as the original copies them: one vector at a time, in
// order, with unaligned moves, so an array off its 16-byte alignment is copied without a fault.
#pragma once

#include <immintrin.h>

#include <cstdint>

#include "vector.h"

namespace engine {

inline void copy_vectors_unaligned(Vec4 *destination, const Vec4 *source, int32_t count)
{
    auto *to = reinterpret_cast<__m128i *>(destination);
    const auto *from = reinterpret_cast<const __m128i *>(source);
    for (int32_t k = 0; k < count; k++)
        _mm_storeu_si128(to + k, _mm_loadu_si128(from + k));
}

}  // namespace engine
