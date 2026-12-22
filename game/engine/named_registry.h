// SPDX-License-Identifier: GPL-2.0-or-later
// The engine's name-keyed registry, as far as the forwarders of the classes that keep one as a
// member (the forwards_to_registry_member_with_0x<T> families, symbols/families.csv) know it: it
// maps wide-string names (char16_t, the text the verified wide_string_construct 0x02bc0e00 copies)
// to entries. Its functions, all original:
// - 0x013878a0 named_registry_add_0x013878a0: add an entry under a name (0x013878e0 without the
//   accepted flag)
// - 0x013878e0 named_registry_add_reporting_0x013878e0: add an entry under a name or keep, replace
//   or update the one there by mode; *accepted is set when the entry was registered, or the
//   existing one was replaced, kept or handed it (modes 0, 1, 2), cleared otherwise
// - 0x01387c60 named_registry_add_0x01387c60: add an entry under a name (0x01387ca0 without the
//   accepted flag)
// - 0x01387ca0 named_registry_add_reporting_0x01387ca0: the other add under a name (it expects the
//   existing entry in state 1 where 0x013878e0 expects 0; modes 0 and 1); *accepted as for
//   0x013878e0
// - 0x013880a0 named_registry_entry_ready_0x013880a0: whether the entry under a name is ready (its
//   cached flag, or slot 0x18), then slot 0x20 of the entry
// - 0x01387c10 named_registry_call_entry_0x01387c10: slot 0x20 of the entry under a name; whether
//   there was one
// - 0x01387f00 named_registry_remove_0x01387f00: remove the entry under a name and delete it
//   through its allocator
// - 0x01387f90 named_registry_remove_entry_0x01387f90: remove an entry and delete it through its
//   allocator
#ifndef GAME_ENGINE_NAMED_REGISTRY_H
#define GAME_ENGINE_NAMED_REGISTRY_H

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

RT_ORIGINAL(0x013878a0, named_registry_add_0x013878a0, bool(void *registry, const char16_t *name, void *entry, int32_t mode));
RT_ORIGINAL(0x013878e0, named_registry_add_reporting_0x013878e0, bool(void *registry, const char16_t *name, void *entry, bool *accepted, int32_t mode));
RT_ORIGINAL(0x01387c60, named_registry_add_0x01387c60, bool(void *registry, const char16_t *name, void *entry, int32_t mode));
RT_ORIGINAL(0x01387ca0, named_registry_add_reporting_0x01387ca0, bool(void *registry, const char16_t *name, void *entry, bool *accepted, int32_t mode));
RT_ORIGINAL(0x013880a0, named_registry_entry_ready_0x013880a0, bool(void *registry, const char16_t *name));
RT_ORIGINAL(0x01387c10, named_registry_call_entry_0x01387c10, bool(void *registry, const char16_t *name));
RT_ORIGINAL(0x01387f00, named_registry_remove_0x01387f00, bool(void *registry, const char16_t *name));
RT_ORIGINAL(0x01387f90, named_registry_remove_entry_0x01387f90, bool(void *registry, void *entry));

// An object that keeps a registry Offset bytes in: the forwarders know nothing else about it, and
// nothing of the registry but where it starts.
template <std::size_t Offset>
struct OwnerOfNamedRegistry {
    uint8_t unknown_0x0000[Offset];
    uint8_t registry_start;
};

// The registry the object keeps Offset bytes in.
template <std::size_t Offset> void *named_registry_member(void *object)
{
    static_assert(offsetof(OwnerOfNamedRegistry<Offset>, registry_start) == Offset);
    return &static_cast<OwnerOfNamedRegistry<Offset> *>(object)->registry_start;
}

#endif
