// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: the resource cap holder (FD4ResCapHolder) builds its table, files caps and counts
// their references and holds, and unfiles a cap when its last user lets go
// (game/loading/resource_cap.h describes the cap and the holder).
//
// - loading_rescap_holder_construct_013e67d0: builds a holder from its settings object, with as
//   many empty buckets as the settings ask for, allocated from the settings' allocator.
// - loading_rescap_holder_reference_by_{key,text,name}_013e6a{70,90,b0} and
//   loading_rescap_holder_hold_by_{key,text,name}_013e6{bd0,bf0,c10}: file a new cap unless one
//   with the same path is already filed (the new one is then destroyed), and count a reference
//   (hold) on whichever is filed. The path comes as a key, or as the name of another cap whose
//   text alone or whole name the filed cap takes.
// - loading_rescap_holder_release_013e6ae0, loading_rescap_holder_release_hold_013e6c40: count
//   one reference (hold) less; when no reference and no hold is left the cap is unfiled from its
//   bucket and true returned, false while it is still used. A null cap counts as released.
//
// Counting one more reference or hold on a cap that is already filed (and the texture
// repository's own copy of add hold) is too short to hook on its own: those three are members of
// the leaf family counts_up_dword_of_second_argument (game/leaf).
#include "../engine/allocator.h"
#include "../engine/c_library.h"
#include "../engine/engine.h"
#include "resource_cap.h"

using namespace loading::resource_cap;

namespace {

// The vtable of the class the holder derives from, and the holder's own (their address points).
RT_GLOBAL(0x056fd860, holder_base_vtable, const uint8_t);
RT_GLOBAL(0x056f6570, holder_vtable, const uint8_t);

// What a holder is built from: a polymorphic settings object.
struct Settings;
struct SettingsVtable {
    void *unknown_slots[3];
    uint64_t (*setting_0x08)(Settings *);
    uint64_t (*setting_0x10)(Settings *);
    engine::Allocator *(*allocator)(Settings *);
    uint32_t (*bucket_count)(Settings *);
    uint8_t (*setting_0x18)(Settings *);
};
static_assert(offsetof(SettingsVtable, setting_0x08) == 0x18 && offsetof(SettingsVtable, allocator) == 0x28);
static_assert(offsetof(SettingsVtable, bucket_count) == 0x30 && offsetof(SettingsVtable, setting_0x18) == 0x38);

struct Settings {
    const SettingsVtable *vtable;
};

// The cap filed under the same path as the key or name, or `candidate` filed in its place: an
// existing cap wins and the candidate is destroyed and freed. `by_text` files the candidate
// under a copy of the name's text, `by_name` under a copy of the whole name.
RT_ORIGINAL(0x02db4c10, find_or_file_by_key, ResourceCap *(Holder *, PathKey *key, ResourceCap *candidate));
RT_ORIGINAL(0x02db4d20, find_or_file_by_text, ResourceCap *(Holder *, PathName *name, ResourceCap *candidate));
RT_ORIGINAL(0x02db4ea0, find_or_file_by_name, ResourceCap *(Holder *, PathName *name, ResourceCap *candidate));

enum class Count { references, holds };

int32_t &count_of(ResourceCap *cap, Count count)
{
    return count == Count::references ? cap->references : cap->holds;
}

template <typename FindOrFile, typename Path>
ResourceCap *file_and_add(FindOrFile find_or_file, Holder *holder, Path *path, ResourceCap *candidate, Count count)
{
    if (!candidate)
        return nullptr;
    ResourceCap *cap = find_or_file(holder, path, candidate);
    ++count_of(cap, count);
    return cap;
}

// Takes `cap` out of its bucket, if it is there, and clears its link and holder.
void unfile(Holder *holder, ResourceCap *cap)
{
    ResourceCap **buckets = holder->buckets;
    const uint32_t bucket = current_hash(&cap->name) % holder->bucket_count;
    ResourceCap *previous = nullptr;
    for (ResourceCap *filed = buckets[bucket]; filed; previous = filed, filed = filed->next) {
        if (filed != cap)
            continue;
        if (previous)
            previous->next = cap->next;
        else
            buckets[bucket] = cap->next;
        cap->next = nullptr;
        cap->holder = nullptr;
        return;
    }
}

bool release(Holder *holder, ResourceCap *cap, Count count)
{
    if (!cap)
        return true;
    if (--count_of(cap, count) != 0)
        return false;
    const Count other = count == Count::references ? Count::holds : Count::references;
    if (count_of(cap, other) > 0)
        return false;
    unfile(holder, cap);
    return true;
}

}  // namespace

extern "C" void bb_loading_rescap_holder_construct_013e67d0(Holder *holder, Settings *settings)
{
    holder->vtable = holder_base_vtable.address() + engine::vtable_address_point;
    holder->setting_0x08 = settings->vtable->setting_0x08(settings);
    holder->setting_0x10 = settings->vtable->setting_0x10(settings);
    holder->vtable = holder_vtable.address() + engine::vtable_address_point;
    holder->setting_0x18 = settings->vtable->setting_0x18(settings);
    holder->bucket_count = settings->vtable->bucket_count(settings);
    engine::Allocator *allocator = settings->vtable->allocator(settings);
    const uint64_t bucket_bytes = uint64_t{holder->bucket_count} * sizeof(ResourceCap *);
    holder->buckets = static_cast<ResourceCap **>(allocator->vtable->allocate_default(allocator, bucket_bytes));
    engine::c_memset(holder->buckets, 0, uint64_t{holder->bucket_count} * sizeof(ResourceCap *));
}

extern "C" ResourceCap *bb_loading_rescap_holder_reference_by_key_013e6a70(Holder *holder, PathKey *key,
                                                                          ResourceCap *candidate)
{
    return file_and_add(find_or_file_by_key, holder, key, candidate, Count::references);
}

extern "C" ResourceCap *bb_loading_rescap_holder_reference_by_text_013e6a90(Holder *holder, PathName *name,
                                                                           ResourceCap *candidate)
{
    return file_and_add(find_or_file_by_text, holder, name, candidate, Count::references);
}

extern "C" ResourceCap *bb_loading_rescap_holder_reference_by_name_013e6ab0(Holder *holder, PathName *name,
                                                                           ResourceCap *candidate)
{
    return file_and_add(find_or_file_by_name, holder, name, candidate, Count::references);
}

extern "C" ResourceCap *bb_loading_rescap_holder_hold_by_key_013e6bd0(Holder *holder, PathKey *key,
                                                                     ResourceCap *candidate)
{
    return file_and_add(find_or_file_by_key, holder, key, candidate, Count::holds);
}

extern "C" ResourceCap *bb_loading_rescap_holder_hold_by_text_013e6bf0(Holder *holder, PathName *name,
                                                                      ResourceCap *candidate)
{
    return file_and_add(find_or_file_by_text, holder, name, candidate, Count::holds);
}

extern "C" ResourceCap *bb_loading_rescap_holder_hold_by_name_013e6c10(Holder *holder, PathName *name,
                                                                      ResourceCap *candidate)
{
    return file_and_add(find_or_file_by_name, holder, name, candidate, Count::holds);
}

extern "C" bool bb_loading_rescap_holder_release_013e6ae0(Holder *holder, ResourceCap *cap)
{
    return release(holder, cap, Count::references);
}

extern "C" bool bb_loading_rescap_holder_release_hold_013e6c40(Holder *holder, ResourceCap *cap)
{
    return release(holder, cap, Count::holds);
}
