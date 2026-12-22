// SPDX-License-Identifier: GPL-2.0-or-later
// The engine's (FD4's) resource caps and the holder that files them by path (FD4ResCap,
// FD4ResCapHolder; the executable names both classes).
//
// A resource cap is a loaded resource filed under a path name. Its holder is a hashed table: the
// caps are chained in buckets picked by the hash of their path modulo the bucket count. A cap
// counts two kinds of users, references and holds; it stays filed while either count is above
// zero, and the holder unfiles it when the last one is released.
//
// The path hash folds ASCII capitals to lower case and reads '\' as '/', so "A\B" and "a/b"
// hash alike. Keys and names keep the hash once computed, with a byte that says it is stale.
#pragma once

#include <cstddef>
#include <cstdint>

#include "../engine/wide_string.h"
#include "runtime/original.h"

namespace loading::resource_cap {

using engine::WideString;

// A path to look a cap up by: a pointer to wide text and the text's hash.
struct PathKey {
    const char16_t *text;
    uint32_t hash;
    uint8_t hash_stale;  // nonzero when the text changed: the hash is computed again
};
static_assert(offsetof(PathKey, hash) == 0x8 && offsetof(PathKey, hash_stale) == 0xc);

// The name a cap is filed under, as the path comparison reads it: the path as the engine's wide
// string object and the hash of its text, cached and marked stale like a key's.
struct PathName {
    uint8_t unknown_0x00[0x8];
    WideString text;
    uint32_t hash;
    uint8_t hash_stale;
};
static_assert(offsetof(PathName, text) == 0x8 && offsetof(PathName, hash) == 0x40);
static_assert(offsetof(PathName, hash_stale) == 0x44 && sizeof(PathName) == 0x48);

struct Holder;

struct ResourceCap {
    uint8_t unknown_0x00[0x8];
    PathName name;       // wide string at +0x10, hash +0x48, stale byte +0x4c
    Holder *holder;      // the holder it is filed in, null once unfiled
    ResourceCap *next;   // in the same bucket
    int32_t references;
    int32_t holds;
};
static_assert(offsetof(ResourceCap, name) == 0x8 && offsetof(ResourceCap, holder) == 0x50);
static_assert(offsetof(ResourceCap, next) == 0x58 && offsetof(ResourceCap, references) == 0x60);
static_assert(offsetof(ResourceCap, holds) == 0x64);

struct Holder {
    const uint8_t *vtable;
    uint64_t setting_0x08;  // from the holder's settings, meaning not known yet
    uint64_t setting_0x10;
    uint8_t setting_0x18;
    uint32_t bucket_count;
    ResourceCap **buckets;
};
static_assert(offsetof(Holder, setting_0x18) == 0x18 && offsetof(Holder, bucket_count) == 0x1c);
static_assert(offsetof(Holder, buckets) == 0x20 && sizeof(Holder) == 0x28);

// The engine's path comparison: whether a key names the same path as a cap's name (it also
// brings a stale hash in the name up to date).
RT_ORIGINAL(0x02db46f0, same_path, bool(PathKey *key, PathName *name));

constexpr uint32_t hash_multiplier = 0x89;

inline char16_t fold(char16_t c)
{
    if (c >= u'A' && c <= u'Z')
        return static_cast<char16_t>(c + (u'a' - u'A'));
    if (c == u'\\')
        return u'/';
    return c;
}

// The hash of `text` up to its terminator; a null text hashes to 0.
inline uint32_t path_hash(const char16_t *text)
{
    uint32_t hash = 0;
    if (!text)
        return hash;
    for (; fold(*text) != 0; ++text)
        hash = hash * hash_multiplier + fold(*text);
    return hash;
}

// The characters of a wide string: inline up to seven, on the heap past that.
inline const char16_t *text_of(const WideString *s)
{
    return s->capacity >= engine::wide_string_inline_capacity ? s->heap : s->inline_text;
}

// A name's hash, computed and stored first if it is stale.
inline uint32_t current_hash(PathName *name)
{
    if (name->hash_stale) {
        name->hash = path_hash(text_of(&name->text));
        name->hash_stale = 0;
    }
    return name->hash;
}

}  // namespace loading::resource_cap
