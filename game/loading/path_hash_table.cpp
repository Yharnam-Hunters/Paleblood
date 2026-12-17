// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: finding a resource cap by path name in its holder (FD4ResCapHolder;
// game/loading/resource_cap.h describes both).
//
// The key's hash is computed when first needed; the bucket it picks is searched with the
// engine's path comparison, which decides which cap matches.
#include "resource_cap.h"

using namespace loading::resource_cap;

// The cap whose name is the same path as `key`, or null. A stale hash in `key` is computed and
// stored first.
extern "C" ResourceCap *bb_loading_path_table_find_013e68f0(const Holder *holder, PathKey *key)
{
    if (key->hash_stale) {
        key->hash = path_hash(key->text);
        key->hash_stale = 0;
    }
    ResourceCap *cap = holder->buckets[key->hash % holder->bucket_count];
    while (cap && !same_path(key, &cap->name))
        cap = cap->next;
    return cap;
}
