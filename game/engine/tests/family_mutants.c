/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Engine-specific deliberately wrong replacements for the engine function families
   (game/engine/family_cases.py MUTANTS), built into libbbfamily_mutants beside the generic ones
   (test/family_mutants.c), whose bbgame_init records the image these reach through rt_guest. */
#include <stdint.h>
#include <xmmintrin.h>

#include "runtime/guest.h"

/* The guard of the static wide string the initialize_static_wide_string members build. */
#define STATIC_WIDE_STRING_GUARD 0x05acebc8u

/* Publishes the guard and does nothing else: wrong for initialize_static_wide_string, which
   builds the string and registers its destructor first on a clear guard and leaves a set guard
   alone. */
void bb_mutant_static_wide_string_guard_only(void)
{
    *(volatile uint64_t *)rt_guest(STATIC_WIDE_STRING_GUARD) = 1;
}

/* The engine array (game/engine/container.h's Array): begin, end and capacity end after a first
   qword, then its allocator, whose vtable's allocate (slot 0x58) and free (slot 0x70) these
   call. */
struct mutant_array {
    uint64_t unknown_0x00;
    uint8_t *begin;
    uint8_t *end;
    uint8_t *capacity_end;
    void *allocator;
};
struct mutant_allocator_vtable {
    void *unknown_slots[11];
    void *(*allocate)(void *allocator, uint64_t size, uint64_t alignment);
    void *unknown_slots_1[2];
    void (*free)(void *allocator, void *data);
};

/* A reallocation without the failure report: the elements copied forwards (a null buffer skips
   the copy), the old buffer freed unless keep_old, the three pointers set. */
static void mutant_array_reserve(struct mutant_array *array, uint64_t capacity, uint64_t element,
                                 uint64_t alignment, int keep_old)
{
    const struct mutant_allocator_vtable *vtable = *(const struct mutant_allocator_vtable **)array->allocator;
    uint8_t *buffer = vtable->allocate(array->allocator, capacity * element, alignment);
    uint64_t count = (uint64_t)(array->end - array->begin) / element;
    if (buffer)
        for (uint64_t i = 0; i < count * element; i++)
            buffer[i] = array->begin[i];
    if (array->begin && !keep_old)
        vtable->free(array->allocator, array->begin);
    array->capacity_end = buffer + capacity * element;
    array->end = buffer + count * element;
    array->begin = buffer;
}

#define MUTANT_ELEMENT_8 8u
#define MUTANT_ELEMENT_4 4u
#define MUTANT_ELEMENT_12 12u
#define MUTANT_ELEMENT_16 16u
#define MUTANT_ALIGN_4 4u
#define MUTANT_ALIGN_8 8u

/* Reallocates as if the elements were 8 bytes: wrong for reallocates_array_of_4_byte_elements
   and reallocates_array_of_12_byte_elements (the size asked for, the copy and the pointers). */
void bb_mutant_array_reserve_8_byte_elements(struct mutant_array *array, uint64_t capacity)
{
    mutant_array_reserve(array, capacity, MUTANT_ELEMENT_8, MUTANT_ALIGN_8, 0);
}

/* Reallocates 4-byte elements but keeps the old buffer: wrong for
   reallocates_array_of_4_byte_elements, which frees it. */
void bb_mutant_array32_reserve_keeps_old_buffer(struct mutant_array *array, uint64_t capacity)
{
    mutant_array_reserve(array, capacity, MUTANT_ELEMENT_4, MUTANT_ALIGN_4, 1);
}

/* The same for reallocates_array_of_12_byte_elements. */
void bb_mutant_array96_reserve_keeps_old_buffer(struct mutant_array *array, uint64_t capacity)
{
    mutant_array_reserve(array, capacity, MUTANT_ELEMENT_12, MUTANT_ALIGN_4, 1);
}

/* Grows a full array of 16-byte elements by one element only: wrong for
   grows_full_array_of_16_byte_elements, which grows to one and a half times the count. */
void bb_mutant_array128_grows_by_one(struct mutant_array *array)
{
    uint64_t count = (uint64_t)(array->end - array->begin) / MUTANT_ELEMENT_16;
    if (array->end == array->capacity_end)
        mutant_array_reserve(array, count + 1, MUTANT_ELEMENT_16, MUTANT_ALIGN_8, 0);
}

/* Grows the array of 16-byte elements whether or not it is full: wrong for
   grows_full_array_of_16_byte_elements, which leaves an array with room alone. */
void bb_mutant_array128_grows_with_room(struct mutant_array *array)
{
    uint64_t count = (uint64_t)(array->end - array->begin) / MUTANT_ELEMENT_16;
    mutant_array_reserve(array, count + (count >> 1) + 1, MUTANT_ELEMENT_16, MUTANT_ALIGN_8, 0);
}

/* takes_and_erases_map_entry_at_0x3b0: the map at +0x3b0 of the object (its head at +0x3b8),
   the nodes of game/engine/msvc_tree.h keyed by 32-bit ids and holding counted objects (count at
   +0x8), and the map's erase by iterator, which takes the iterator by value. */
#define MUTANT_MAP_OFFSET 0x3b0u
#define MUTANT_MAP_ERASE 0x022a8a80u
#define MUTANT_OBJECT_REFERENCES 0x8u
struct mutant_map_node {
    struct mutant_map_node *left;
    struct mutant_map_node *parent;
    struct mutant_map_node *right;
    uint8_t color;
    uint8_t is_nil;
    uint8_t unknown_0x1a[6];
    uint32_t key;
    uint8_t unknown_0x24[4];
    uint8_t *object;
};
struct mutant_map {
    uint64_t unknown_0x00;
    struct mutant_map_node *head;
};
struct mutant_map_iterator {
    uint8_t unknown_0x00[0x10];
    struct mutant_map_node *node;
};
typedef struct mutant_map_iterator mutant_map_erase(struct mutant_map *, struct mutant_map_iterator);

/* The first node whose key is not below `key` (signed: compared as signed ids), when its key is
   `key`; else null. */
static struct mutant_map_node *mutant_map_find(struct mutant_map *map, uint32_t key, int is_signed)
{
    struct mutant_map_node *found = map->head;
    for (struct mutant_map_node *node = map->head->parent; !node->is_nil;) {
        int below = is_signed ? (int32_t)node->key < (int32_t)key : node->key < key;
        if (below) {
            node = node->right;
        } else {
            found = node;
            node = node->left;
        }
    }
    return found != map->head && found->key == key ? found : 0;
}

static uint8_t **mutant_map_take(uint8_t **out, uint8_t *owner, const uint32_t *key, int is_signed, int retains,
                                 int erases)
{
    struct mutant_map *map = (struct mutant_map *)(owner + MUTANT_MAP_OFFSET);
    struct mutant_map_node *node = mutant_map_find(map, *key, is_signed);
    *out = 0;
    if (!node)
        return out;
    if (node->object) {
        *out = node->object;
        if (retains)
            __atomic_fetch_add((int32_t *)(node->object + MUTANT_OBJECT_REFERENCES), 1, __ATOMIC_SEQ_CST);
    }
    if (erases) {
        struct mutant_map_iterator where = {{0}, node};
        ((mutant_map_erase *)rt_guest(MUTANT_MAP_ERASE))(map, where);
    }
    return out;
}

/* Takes the reference but leaves the entry in the map: wrong for
   takes_and_erases_map_entry_at_0x3b0, which erases it. */
uint8_t **bb_mutant_map_take_keeps_entry(uint8_t **out, uint8_t *owner, const uint32_t *key)
{
    return mutant_map_take(out, owner, key, 0, 1, 0);
}

/* Hands the object out without a new reference: wrong for takes_and_erases_map_entry_at_0x3b0. */
uint8_t **bb_mutant_map_take_without_reference(uint8_t **out, uint8_t *owner, const uint32_t *key)
{
    return mutant_map_take(out, owner, key, 0, 0, 1);
}

/* Orders the ids as signed: wrong for takes_and_erases_map_entry_at_0x3b0, whose ids are
   unsigned. */
uint8_t **bb_mutant_map_take_signed_ids(uint8_t **out, uint8_t *owner, const uint32_t *key)
{
    return mutant_map_take(out, owner, key, 1, 1, 1);
}

/* releases_slot_blocks_at_0x38: the slot table (count at +0x1c, ids at +0x28, second ids at
   +0x30, blocks at +0x38, the byte at +0x8) and the free the global 0x056c45d0 points at, which
   takes the block 8 bytes before the pointer a slot holds. Each control changes one read the
   cases show comes after a free. */
#define MUTANT_FREE_BLOCK_GLOBAL 0x056c45d0u
#define MUTANT_BLOCK_HEADER 0x8u
struct mutant_slot_table {
    uint8_t unknown_0x00[0x8];
    uint8_t released;
    uint8_t unknown_0x09[0x13];
    int32_t count;
    uint8_t unknown_0x20[0x8];
    uint32_t *ids;
    uint32_t *second_ids;
    uint8_t **blocks;
};
typedef void mutant_free_block(void *block);
enum mutant_slot_change { slot_as_game, slot_id_after_free, slot_count_once, slot_blocks_once };

static void mutant_slot_release(uint8_t *held)
{
    (*(mutant_free_block **)rt_guest(MUTANT_FREE_BLOCK_GLOBAL))(held - MUTANT_BLOCK_HEADER);
}

static void mutant_slot_blocks(struct mutant_slot_table *table, int keep, enum mutant_slot_change change)
{
    const int32_t count = table->count;
    uint8_t **const entry_blocks = table->blocks;
    if (keep) {
        for (int64_t slot = (int64_t)count - 1; slot >= 0; --slot) {
            uint32_t id = table->ids[slot];
            uint8_t *held = (change == slot_blocks_once ? entry_blocks : table->blocks)[slot];
            if (held)
                mutant_slot_release(held);
            if (change == slot_id_after_free)
                id = table->ids[slot];
            (change == slot_blocks_once ? entry_blocks : table->blocks)[slot] = 0;
            table->ids[slot] = id;
            table->second_ids[slot] = id;
        }
        return;
    }
    int32_t remaining = count;
    if (count > 0) {
        for (uint32_t slot = 0; slot != (uint32_t)count; ++slot) {
            uint8_t **blocks = change == slot_blocks_once ? entry_blocks : table->blocks;
            if (blocks[slot])
                mutant_slot_release(blocks[slot]);
            blocks = change == slot_blocks_once ? entry_blocks : table->blocks;
            int64_t from = (int64_t)count + slot;
            int32_t limit = change == slot_count_once ? count : table->count;
            if ((int32_t)(count + slot) < limit) {
                blocks[slot] = blocks[from];
                table->ids[slot] = table->ids[from];
            } else {
                blocks[slot] = 0;
            }
        }
        remaining = change == slot_count_once ? count : table->count;
    }
    table->count = remaining - count;
    table->released = 1;
}

/* Reads the slot's id again after its free (the game keeps the one read before). */
void bb_mutant_slot_blocks_id_after_free(struct mutant_slot_table *table, int keep)
{
    mutant_slot_blocks(table, keep, slot_id_after_free);
}

/* Takes the count once on entry (the game reads it again after each free). */
void bb_mutant_slot_blocks_count_once(struct mutant_slot_table *table, int keep)
{
    mutant_slot_blocks(table, keep, slot_count_once);
}

/* Takes the blocks array once on entry (the game reads it again after each free). */
void bb_mutant_slot_blocks_array_once(struct mutant_slot_table *table, int keep)
{
    mutant_slot_blocks(table, keep, slot_blocks_once);
}

/* ---- variant property, wide string copy, pool appends ----------------------------------------
   Control mutants for game/engine/variant_string_pool_families.cpp: each changes one claim (a
   rounding, a skipped reference, or a value read before or after a call instead of where the
   original reads it), so the cases whose calls change that value must catch it. */

#define VSP_INVALID_UNREF_MESSAGE 0x04d40331u
#define VSP_INCOMPATIBLE_HEAP_MESSAGE 0x04b37dc0u
#define VSP_FATAL_ERROR 0x024b55b0u
#define VSP_THREAD_HEAP_ALLOCATOR 0x0247d7a0u
#define VSP_WIDE_STRING_ASSIGN 0x02a2a310u
#define VSP_ENGINE_MEMCPY 0x02a1a1b0u
#define VSP_POOL_MAP_ENTRY 0x02edc8e0u

enum {
    VSP_REPORT_LINE = 0x3e,
    VSP_VARIANT_FLOAT = 1,
    VSP_VARIANT_INTEGER = 2,
    VSP_VARIANT_OBJECT = 3,
    VSP_PROPERTY_AT_0X168 = 0x3ea,
    VSP_PROPERTY_AT_0X16C = 0x3eb,
    VSP_WIDE_INLINE_CAPACITY = 8,
    VSP_HEAP_VALID = 0x20,
    VSP_ELEMENT_BYTES = 4,
    VSP_SELECTED_SLOT = 16,
    VSP_DEFAULT_SLOT = 5,
};

typedef void (*vsp_fatal_error_fn)(const char *file, int32_t line, const char *format, ...);

static void vsp_report(uint32_t message)
{
    ((vsp_fatal_error_fn)rt_guest(VSP_FATAL_ERROR))(0, VSP_REPORT_LINE, (const char *)rt_guest(message));
}

/* -- the variant property setter -- */

struct vsp_variant {
    uint64_t value;
    int32_t type;
};

struct vsp_ref_object;
struct vsp_ref_table {
    void (*destroy)(struct vsp_ref_object *);
};
struct vsp_ref_object {
    const struct vsp_ref_table *vtable;
    int32_t references;
};

struct vsp_property_owner {
    uint8_t unknown_0x0[0x168];
    int32_t property_0x3ea;
    int32_t property_0x3eb;
};

/* The setter with a rounding conversion (round to nearest instead of truncation), or without the
   reference taken and dropped for an object variant. */
static void vsp_variant_property(struct vsp_property_owner *owner, int32_t property, const struct vsp_variant *variant,
                                 int round, int keep_reference)
{
    const int32_t type = variant->type;
    struct vsp_ref_object *object = (struct vsp_ref_object *)(uintptr_t)variant->value;
    if (keep_reference && type == VSP_VARIANT_OBJECT)
        __atomic_fetch_add(&object->references, 1, __ATOMIC_SEQ_CST);
    const uint32_t bits = (uint32_t)variant->value;
    float number;
    __builtin_memcpy(&number, &bits, sizeof number);
    int32_t value = 0;
    if (type == VSP_VARIANT_FLOAT)
        value = round ? (int32_t)__builtin_lrintf(number) : (int32_t)number;
    else if (type == VSP_VARIANT_INTEGER)
        value = (int32_t)bits;
    if (property == VSP_PROPERTY_AT_0X16C)
        owner->property_0x3eb = value;
    else if (property == VSP_PROPERTY_AT_0X168)
        owner->property_0x3ea = value;
    if (keep_reference && type == VSP_VARIANT_OBJECT) {
        const int32_t before = __atomic_fetch_sub(&object->references, 1, __ATOMIC_SEQ_CST);
        if (before == 1)
            object->vtable->destroy(object);
        else if (before <= 0)
            vsp_report(VSP_INVALID_UNREF_MESSAGE);
    }
}

void bb_mutant_variant_property_rounds(struct vsp_property_owner *owner, int32_t property,
                                       const struct vsp_variant *variant)
{
    vsp_variant_property(owner, property, variant, 1, 1);
}

void bb_mutant_variant_property_skips_reference(struct vsp_property_owner *owner, int32_t property,
                                                const struct vsp_variant *variant)
{
    vsp_variant_property(owner, property, variant, 0, 0);
}

/* -- the wide string copy -- */

struct vsp_wide_string {
    uint64_t unknown_0x00;
    union {
        uint16_t inline_text[VSP_WIDE_INLINE_CAPACITY];
        const uint16_t *heap;
    };
    uint64_t size;
    uint64_t capacity;
    void *allocator;
    uint8_t owns;
};

struct vsp_string_holder {
    uint8_t unknown_0x0[0x28];
    struct vsp_wide_string text;
};

struct vsp_allocator_info {
    uint8_t flags;
    uint8_t unknown_0x1[0xf];
};

struct vsp_allocator;
struct vsp_allocator_table {
    void *unknown_slots[4];
    void (*info)(struct vsp_allocator_info *out, struct vsp_allocator *allocator, int32_t);
};
struct vsp_allocator {
    const struct vsp_allocator_table *vtable;
};

typedef struct vsp_allocator *(*vsp_thread_heap_fn)(void);
typedef void (*vsp_assign_fn)(struct vsp_wide_string *, const uint16_t *, uint64_t);

static const uint16_t *vsp_characters(const struct vsp_wide_string *text)
{
    return text->capacity >= VSP_WIDE_INLINE_CAPACITY ? text->heap : text->inline_text;
}

/* The copy reading the text and size after the heap check, or the owns flag before the
   assignment. */
static struct vsp_wide_string *vsp_wide_string_copy(struct vsp_wide_string *copy, const struct vsp_string_holder *source,
                                                    int text_late, int owns_early)
{
    const uint16_t *characters = vsp_characters(&source->text);
    uint64_t size = source->text.size;
    struct vsp_allocator *heap = ((vsp_thread_heap_fn)rt_guest(VSP_THREAD_HEAP_ALLOCATOR))();
    struct vsp_allocator_info info = {0};
    heap->vtable->info(&info, heap, 0);
    if (!(info.flags & VSP_HEAP_VALID))
        vsp_report(VSP_INCOMPATIBLE_HEAP_MESSAGE);
    if (text_late) {
        characters = vsp_characters(&source->text);
        size = source->text.size;
    }
    copy->allocator = heap;
    copy->capacity = VSP_WIDE_INLINE_CAPACITY - 1;
    copy->size = 0;
    copy->inline_text[0] = 0;
    const uint8_t owns = source->text.owns;
    ((vsp_assign_fn)rt_guest(VSP_WIDE_STRING_ASSIGN))(copy, characters, size);
    copy->owns = owns_early ? owns : source->text.owns;
    return copy;
}

struct vsp_wide_string *bb_mutant_wide_string_copy_reads_text_late(struct vsp_wide_string *copy,
                                                                   const struct vsp_string_holder *source)
{
    return vsp_wide_string_copy(copy, source, 1, 0);
}

struct vsp_wide_string *bb_mutant_wide_string_copy_reads_owns_early(struct vsp_wide_string *copy,
                                                                    const struct vsp_string_holder *source)
{
    return vsp_wide_string_copy(copy, source, 0, 1);
}

/* -- the pool appends -- */

struct vsp_block_pair {
    uint8_t unknown_0x0[0x8];
    const void *first;
    const void *second;
    uint32_t count;
};

struct vsp_pool {
    void *map;
    uint8_t *bases[VSP_SELECTED_SLOT + 1];
    uint8_t unknown_0x90[0x28];
    uint32_t used[VSP_SELECTED_SLOT + 1];
};

typedef void (*vsp_memcpy_fn)(void *, const void *, int64_t);
typedef uint8_t **(*vsp_map_entry_fn)(void *, const void *const *);

/* The append with the used size moved on from the value read before the copy. */
static void vsp_pool_append(struct vsp_pool *pool, uint32_t slot, const void *block, uint32_t count, int used_snapshot)
{
    const uint32_t bytes = count * VSP_ELEMENT_BYTES;
    const uint32_t before = pool->used[slot];
    uint8_t *destination = pool->bases[slot] + before;
    ((vsp_memcpy_fn)rt_guest(VSP_ENGINE_MEMCPY))(destination, block, bytes);
    pool->used[slot] = used_snapshot ? before + bytes : pool->used[slot] + bytes;
    const void *key = block;
    *((vsp_map_entry_fn)rt_guest(VSP_POOL_MAP_ENTRY))(pool->map, &key) = destination;
}

/* The appends with the first count kept for the second block, the used size from a snapshot, or
   the second block's address read before the first append. */
static uint8_t vsp_pool_appends(struct vsp_pool *pool, const struct vsp_block_pair *pair, uint64_t select,
                                int count_snapshot, int used_snapshot, int second_early)
{
    const uint32_t slot = (uint8_t)select ? VSP_SELECTED_SLOT : VSP_DEFAULT_SLOT;
    const void *first = pair->first;
    const void *second = pair->second;
    uint32_t count = pair->count;
    if (first) {
        vsp_pool_append(pool, slot, first, count, used_snapshot);
        if (!count_snapshot)
            count = pair->count;
    }
    if (!second_early)
        second = pair->second;
    if (second)
        vsp_pool_append(pool, slot, second, count, used_snapshot);
    return 1;
}

uint8_t bb_mutant_pool_appends_keep_first_count(void *unused, struct vsp_pool *pool, const struct vsp_block_pair *pair,
                                                uint64_t select)
{
    (void)unused;
    return vsp_pool_appends(pool, pair, select, 1, 0, 0);
}

uint8_t bb_mutant_pool_appends_used_from_snapshot(void *unused, struct vsp_pool *pool, const struct vsp_block_pair *pair,
                                                  uint64_t select)
{
    (void)unused;
    return vsp_pool_appends(pool, pair, select, 0, 1, 0);
}

uint8_t bb_mutant_pool_appends_second_read_early(void *unused, struct vsp_pool *pool, const struct vsp_block_pair *pair,
                                                 uint64_t select)
{
    (void)unused;
    return vsp_pool_appends(pool, pair, select, 0, 0, 1);
}

/* The heap the global at 0x057e7320 points at: its slot 0x68 frees. */
#define MUTANT_GLOBAL_HEAP 0x057e7320u
/* A stored vtable pointer is past the table's two header words. */
#define MUTANT_VTABLE_ADDRESS_POINT 0x10u

struct mutant_global_heap_vtable {
    void *unknown_slots[13];
    void (*free)(void *heap, void *data);
};

static void mutant_free_to_global_heap(void *data)
{
    void *heap = *(void **)rt_guest(MUTANT_GLOBAL_HEAP);
    (*(const struct mutant_global_heap_vtable **)heap)->free(heap, data);
}

/* Frees a null pointer to the global heap whatever it is given: wrong for frees_to_global_heap. */
void bb_mutant_global_heap_frees_null(void *data)
{
    (void)data;
    mutant_free_to_global_heap(0);
}

/* The eight destroys_with_0x..._then_deletes families (game/engine/destroy_then_delete_families.cpp):
   the family's destructor, then operator delete (0x02fbe588), with the object. */
#define DELETING_DTOR_OPERATOR_DELETE 0x02fbe588u
typedef void mutant_destroyed_fn(void *object);

static void mutant_call_on_object(uint32_t function, void *object)
{
    ((mutant_destroyed_fn *)rt_guest(function))(object);
}

/* Deletes without destroying: wrong for every destroys_with_0x..._then_deletes family. */
void bb_mutant_deleting_dtor_skips_destructor(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
}

/* Per family: destroys without deleting, and deletes before destroying. */
#define DELETING_DTOR_0x010f6190 0x010f6190u
void bb_mutant_deleting_dtor_0x010f6190_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x010f6190, object);
}
void bb_mutant_deleting_dtor_0x010f6190_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x010f6190, object);
}

#define DELETING_DTOR_0x02af2b00 0x02af2b00u
void bb_mutant_deleting_dtor_0x02af2b00_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x02af2b00, object);
}
void bb_mutant_deleting_dtor_0x02af2b00_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x02af2b00, object);
}

#define DELETING_DTOR_0x02af4240 0x02af4240u
void bb_mutant_deleting_dtor_0x02af4240_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x02af4240, object);
}
void bb_mutant_deleting_dtor_0x02af4240_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x02af4240, object);
}

#define DELETING_DTOR_0x02af6d40 0x02af6d40u
void bb_mutant_deleting_dtor_0x02af6d40_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x02af6d40, object);
}
void bb_mutant_deleting_dtor_0x02af6d40_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x02af6d40, object);
}

#define DELETING_DTOR_0x02af8220 0x02af8220u
void bb_mutant_deleting_dtor_0x02af8220_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x02af8220, object);
}
void bb_mutant_deleting_dtor_0x02af8220_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x02af8220, object);
}

#define DELETING_DTOR_0x02af9940 0x02af9940u
void bb_mutant_deleting_dtor_0x02af9940_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x02af9940, object);
}
void bb_mutant_deleting_dtor_0x02af9940_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x02af9940, object);
}

#define DELETING_DTOR_0x02afc240 0x02afc240u
void bb_mutant_deleting_dtor_0x02afc240_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x02afc240, object);
}
void bb_mutant_deleting_dtor_0x02afc240_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x02afc240, object);
}

#define DELETING_DTOR_0x02afee40 0x02afee40u
void bb_mutant_deleting_dtor_0x02afee40_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x02afee40, object);
}
void bb_mutant_deleting_dtor_0x02afee40_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x02afee40, object);
}

#define DELETING_DTOR_0x0244fb50 0x0244fb50u
void bb_mutant_deleting_dtor_0x0244fb50_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x0244fb50, object);
}
void bb_mutant_deleting_dtor_0x0244fb50_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x0244fb50, object);
}

#define DELETING_DTOR_0x0138cc00 0x0138cc00u
void bb_mutant_deleting_dtor_0x0138cc00_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x0138cc00, object);
}
void bb_mutant_deleting_dtor_0x0138cc00_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x0138cc00, object);
}

#define DELETING_DTOR_0x0137bd50 0x0137bd50u
void bb_mutant_deleting_dtor_0x0137bd50_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x0137bd50, object);
}
void bb_mutant_deleting_dtor_0x0137bd50_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x0137bd50, object);
}

#define DELETING_DTOR_0x013915e0 0x013915e0u
void bb_mutant_deleting_dtor_0x013915e0_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x013915e0, object);
}
void bb_mutant_deleting_dtor_0x013915e0_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x013915e0, object);
}

#define DELETING_DTOR_0x01885070 0x01885070u
void bb_mutant_deleting_dtor_0x01885070_kept(void *object)
{
    mutant_call_on_object(DELETING_DTOR_0x01885070, object);
}
void bb_mutant_deleting_dtor_0x01885070_deletes_first(void *object)
{
    mutant_call_on_object(DELETING_DTOR_OPERATOR_DELETE, object);
    mutant_call_on_object(DELETING_DTOR_0x01885070, object);
}

/* Mutants from #1170. */

/* The class whose tables start at 0x0579c8a0 (the object's +0x10, a second +0x90); its base's
   tables at 0x0579a880 (+0x10, +0x78), its member's at 0x0579a0f0, the held blocks' at 0x0579a060.
   Offsets as vtable_0x0579c8a0_destructor_family.cpp names them. */
#define VT_OBJECT_TABLES 0x0579c8a0u
#define VT_BASE_TABLES 0x0579a880u
#define VT_MEMBER_TABLES 0x0579a0f0u
#define VT_HELD_TABLES 0x0579a060u
#define VT_TABLE_START 0x10u
#define VT_OBJECT_SECOND_TABLE 0x90u
#define VT_BASE_SECOND_TABLE 0x78u
#define VT_SECOND_VTABLE 0x48u
#define VT_BASE_MEMBER 0xa70u
#define VT_BASE_HELD 0xd30u
#define VT_FIRST_MEMBER 0xd90u
#define VT_MEMBER 0x1f20u
#define VT_MEMBER_HELD 0x1f30u
#define VT_TEXT 0x1fb0u
#define VT_CALLABLE_STORAGE 0x1ff0u
#define VT_CALLABLE 0x2010u
#define VT_HELD_AREA 0x30u
#define VT_HELD_RELEASER 0x40u
#define VT_HELD_FLAGS 0x48u
#define VT_HELD_VALUE 0x50u
#define VT_HELD_SET 0x40u
#define VT_TEXT_HEAP 0x8u
#define VT_TEXT_SIZE 0x18u
#define VT_TEXT_CAPACITY 0x20u
#define VT_TEXT_ALLOCATOR 0x28u
#define VT_TEXT_INLINE_CAPACITY 8u
#define VT_CALLABLE_DESTROY_SLOT 4
#define VT_FREE_SLOT 14
#define VT_RELEASE_SLOT 3
#define VT_DESTROY_FIRST_MEMBER 0x01f4cbb0u
#define VT_DESTROY_BASE_MEMBER 0x01ed24f0u
#define VT_DESTROY_BASE 0x01ed5390u
#define VT_OPERATOR_DELETE 0x02fbe588u

#define VT_FIELD(object, offset, type) (*(type *)((object) + (offset)))

typedef void (*vt_one_function)(void *);
typedef void (*vt_two_function)(void *, uint64_t);
typedef void (*vt_three_function)(void *, void *, uint64_t);

static void vt_call_one(uint32_t address, void *argument)
{
    ((vt_one_function)rt_guest(address))(argument);
}

/* What a held block's release reads: the flags and the releaser, on entry (snapshot) or when the
   code reaches it. */
struct vt_held_snapshot {
    uint32_t flags;
    void **releaser;
};

static void vt_release_held(uint8_t *held, uint32_t table, const struct vt_held_snapshot *snapshot)
{
    VT_FIELD(held, 0, uint64_t) = (uint64_t)((uint8_t *)rt_guest(table) + VT_TABLE_START);
    uint32_t flags = snapshot ? snapshot->flags : VT_FIELD(held, VT_HELD_FLAGS, uint32_t);
    void **releaser = snapshot ? snapshot->releaser : VT_FIELD(held, VT_HELD_RELEASER, void **);
    if (flags & VT_HELD_SET) {
        vt_three_function release = (vt_three_function)((void **)*releaser)[VT_RELEASE_SLOT];
        release(releaser, held + VT_HELD_AREA, VT_FIELD(held, VT_HELD_VALUE, uint64_t));
        VT_FIELD(held, VT_HELD_RELEASER, void *) = 0;
    }
    VT_FIELD(held, VT_HELD_FLAGS, uint32_t) = 0;
}

/* The destructor, with every field read where the code reads it unless `snapshot` (all of the
   string's capacity, the flags and the releasers read on entry), and the delete when `delete`. */
static void vt_destroy(uint8_t *object, int snapshot, int delete)
{
    uint8_t *text = object + VT_TEXT;
    uint64_t capacity = VT_FIELD(text, VT_TEXT_CAPACITY, uint64_t);
    struct vt_held_snapshot member_held = {VT_FIELD(object + VT_MEMBER_HELD, VT_HELD_FLAGS, uint32_t),
                                           VT_FIELD(object + VT_MEMBER_HELD, VT_HELD_RELEASER, void **)};
    struct vt_held_snapshot base_held = {VT_FIELD(object + VT_BASE_HELD, VT_HELD_FLAGS, uint32_t),
                                         VT_FIELD(object + VT_BASE_HELD, VT_HELD_RELEASER, void **)};
    uint8_t *tables = rt_guest(VT_OBJECT_TABLES);
    VT_FIELD(object, 0, uint64_t) = (uint64_t)(tables + VT_TABLE_START);
    VT_FIELD(object, VT_SECOND_VTABLE, uint64_t) = (uint64_t)(tables + VT_OBJECT_SECOND_TABLE);
    VT_FIELD(object, VT_MEMBER, uint64_t) = (uint64_t)((uint8_t *)rt_guest(VT_MEMBER_TABLES) + VT_TABLE_START);
    void **callable = VT_FIELD(object, VT_CALLABLE, void **);
    if (callable) {
        vt_two_function destroy = (vt_two_function)((void **)*callable)[VT_CALLABLE_DESTROY_SLOT];
        destroy(callable, (uint8_t *)callable != object + VT_CALLABLE_STORAGE);
        VT_FIELD(object, VT_CALLABLE, void *) = 0;
    }
    if (!snapshot)
        capacity = VT_FIELD(text, VT_TEXT_CAPACITY, uint64_t);
    if (capacity >= VT_TEXT_INLINE_CAPACITY) {
        void **allocator = VT_FIELD(text, VT_TEXT_ALLOCATOR, void **);
        vt_two_function release = (vt_two_function)((void **)*allocator)[VT_FREE_SLOT];
        release(allocator, VT_FIELD(text, VT_TEXT_HEAP, uint64_t));
    }
    VT_FIELD(text, VT_TEXT_CAPACITY, uint64_t) = VT_TEXT_INLINE_CAPACITY - 1;
    VT_FIELD(text, VT_TEXT_SIZE, uint64_t) = 0;
    VT_FIELD(text, VT_TEXT_HEAP, uint16_t) = 0;
    vt_release_held(object + VT_MEMBER_HELD, VT_HELD_TABLES, snapshot ? &member_held : 0);
    vt_call_one(VT_DESTROY_FIRST_MEMBER, object + VT_FIRST_MEMBER);
    tables = rt_guest(VT_BASE_TABLES);
    VT_FIELD(object, 0, uint64_t) = (uint64_t)(tables + VT_TABLE_START);
    VT_FIELD(object, VT_SECOND_VTABLE, uint64_t) = (uint64_t)(tables + VT_BASE_SECOND_TABLE);
    vt_release_held(object + VT_BASE_HELD, VT_HELD_TABLES, snapshot ? &base_held : 0);
    vt_call_one(VT_DESTROY_BASE_MEMBER, object + VT_BASE_MEMBER);
    vt_call_one(VT_DESTROY_BASE, object);
    if (delete)
        vt_call_one(VT_OPERATOR_DELETE, object);
}

/* Reads the string's capacity, both blocks' flags and both releasers on entry: wrong for
   stores_vtable_0x0579c8a0_releases_members_then_destroys, which reads each after the calls
   before it (the callable's destruction, the member at +0xd90's destructor). */
void bb_mutant_vtable_0x0579c8a0_destroy_reads_first(uint8_t *object)
{
    vt_destroy(object, 1, 0);
}

/* The same for the deleting twin. */
void bb_mutant_vtable_0x0579c8a0_delete_reads_first(uint8_t *object)
{
    vt_destroy(object, 1, 1);
}

/* Deletes the object too: wrong for stores_vtable_0x0579c8a0_releases_members_then_destroys. */
void bb_mutant_vtable_0x0579c8a0_destroy_then_delete(uint8_t *object)
{
    vt_destroy(object, 0, 1);
}

/* Does not delete the object: wrong for the deleting twin. */
void bb_mutant_vtable_0x0579c8a0_delete_without_delete(uint8_t *object)
{
    vt_destroy(object, 0, 0);
}

/* The quicksort of 16-byte elements by a comparator (sort_16_byte_elements_family.cpp), with
   three ways to get it wrong: the pivot by reference (no copy), the pivot taken at `first`, and the
   right part sorted by the call and the left by the loop. */
struct sort_element {
    uint8_t unknown_0x00[0x10];
};
typedef uint8_t (*sort_before)(const struct sort_element *, const struct sort_element *);
#define SORT_PIVOT_BY_REFERENCE 1
#define SORT_PIVOT_AT_FIRST 2
#define SORT_RECURSE_RIGHT 4

static void sort_elements(struct sort_element *elements, int32_t first, int32_t last, sort_before before, int how)
{
    for (;;) {
        int32_t middle = (int32_t)((uint32_t)first + (uint32_t)last) >> 1;
        if (how & SORT_PIVOT_AT_FIRST)
            middle = first;
        struct sort_element copy = elements[middle];
        const struct sort_element *pivot = (how & SORT_PIVOT_BY_REFERENCE) ? &elements[middle] : &copy;
        int32_t i = first, j = last;
        do {
            while (before(&elements[i], pivot))
                ++i;
            while (before(pivot, &elements[j]))
                --j;
            if (i <= j) {
                if (i != j) {
                    struct sort_element held = elements[j];
                    elements[j] = elements[i];
                    elements[i] = held;
                }
                ++i;
                --j;
            }
        } while (i <= j);
        if (how & SORT_RECURSE_RIGHT) {
            if (i < last)
                sort_elements(elements, i, last, before, how);
            if (first >= j)
                return;
            last = j;
            continue;
        }
        if (first < j)
            sort_elements(elements, first, j, before, how);
        if (i >= last)
            return;
        first = i;
    }
}

/* Compares with the middle element in place instead of a copy: wrong for
   sorts_16_byte_elements_with_comparator once a swap or a comparator moves or rewrites it. */
void bb_mutant_sort_pivot_by_reference(struct sort_element *elements, int32_t first, int32_t last, sort_before before)
{
    sort_elements(elements, first, last, before, SORT_PIVOT_BY_REFERENCE);
}

/* Takes the pivot at `first`: wrong for sorts_16_byte_elements_with_comparator (the middle). */
void bb_mutant_sort_pivot_at_first(struct sort_element *elements, int32_t first, int32_t last, sort_before before)
{
    sort_elements(elements, first, last, before, SORT_PIVOT_AT_FIRST);
}

/* Sorts the right part first: the same order in the end, but not the same calls. */
void bb_mutant_sort_recurses_right(struct sort_element *elements, int32_t first, int32_t last, sort_before before)
{
    sort_elements(elements, first, last, before, SORT_RECURSE_RIGHT);
}

/* The lookup of an id pair in nested hash tables (nested_hash_lookup_family.cpp): a table's end
   node (+0x8), buckets (+0x28, two 24-byte iterators each, the node at +0x10), mask (+0x48) and
   bucket count (+0x50); a node's next (+0x0), id (+0x10) and value (+0x18). The hash goes
   through the C library's ldiv (0x02fbfd68). Each mutant gets one thing wrong. */
#define HASH_LDIV 0x02fbfd68u
#define HASH_SEED 0xdeadbeefu
#define HASH_DIVISOR 127773
#define HASH_REMAINDER_FACTOR 16807u
#define HASH_QUOTIENT_FACTOR 2836u
#define HASH_WRAP 0x7fffffffffffffffu
#define HASH_OWNER_TABLE 0x8u
#define HASH_TABLE_END 0x8u
#define HASH_TABLE_BUCKETS 0x28u
#define HASH_TABLE_MASK 0x48u
#define HASH_TABLE_COUNT 0x50u
#define HASH_BUCKET_SIZE 0x30u
#define HASH_ITERATOR_NODE 0x10u
#define HASH_BUCKET_LAST 0x18u
#define HASH_NODE_ID 0x10u
#define HASH_NODE_VALUE 0x18u
#define HASH_SIGNED_IDS 1
#define HASH_NO_FOLD 2
#define HASH_FIRST_ONLY 4

#define HASH_FIELD(base, offset, type) (*(type *)((uint8_t *)(base) + (offset)))

struct hash_quotient {
    int64_t quotient;
    int64_t remainder;
};
typedef struct hash_quotient (*hash_ldiv)(int64_t, int64_t);

static int hash_below(uint32_t a, uint32_t b, int how)
{
    return (how & HASH_SIGNED_IDS) ? (int32_t)a < (int32_t)b : a < b;
}

static uint8_t *hash_find(uint8_t *table, uint32_t id, int how)
{
    struct hash_quotient q = ((hash_ldiv)rt_guest(HASH_LDIV))((int64_t)(id ^ HASH_SEED), HASH_DIVISOR);
    uint64_t hash = (uint64_t)q.remainder * HASH_REMAINDER_FACTOR - (uint64_t)q.quotient * HASH_QUOTIENT_FACTOR;
    if ((int64_t)hash < 0)
        hash += HASH_WRAP;
    uint64_t mask = HASH_FIELD(table, HASH_TABLE_MASK, uint64_t);
    uint64_t index = hash & mask;
    if (!(how & HASH_NO_FOLD) && HASH_FIELD(table, HASH_TABLE_COUNT, uint64_t) <= index)
        index -= (mask >> 1) + 1;
    uint8_t *end = HASH_FIELD(table, HASH_TABLE_END, uint8_t *);
    uint8_t *bucket = HASH_FIELD(table, HASH_TABLE_BUCKETS, uint8_t *) + index * HASH_BUCKET_SIZE;
    uint8_t *node = HASH_FIELD(bucket, HASH_ITERATOR_NODE, uint8_t *);
    if (node == end)
        return end;
    uint8_t *stop = *(uint8_t **)HASH_FIELD(bucket, HASH_BUCKET_LAST + HASH_ITERATOR_NODE, uint8_t *);
    for (; node != stop; node = *(uint8_t **)node) {
        uint32_t key = HASH_FIELD(node, HASH_NODE_ID, uint32_t);
        if (!hash_below(key, id, how))
            return hash_below(id, key, how) ? end : node;
    }
    return end;
}

static uint8_t hash_pair(uint8_t *owner, const uint32_t *ids, int how)
{
    uint8_t *table = owner + HASH_OWNER_TABLE;
    uint8_t *node = hash_find(table, ids[0], how);
    if (node == HASH_FIELD(table, HASH_TABLE_END, uint8_t *))
        return 0;
    if (how & HASH_FIRST_ONLY)
        return 1;
    uint8_t *inner = HASH_FIELD(node, HASH_NODE_VALUE, uint8_t *);
    return hash_find(inner, ids[1], how) != HASH_FIELD(inner, HASH_TABLE_END, uint8_t *);
}

/* Orders ids as signed: wrong for finds_id_pair_in_nested_hash_maps (unsigned). */
uint8_t bb_mutant_hash_pair_signed_ids(uint8_t *owner, const uint32_t *ids)
{
    return hash_pair(owner, ids, HASH_SIGNED_IDS);
}

/* Does not fold an index past the bucket count: wrong once a hash lands there. */
uint8_t bb_mutant_hash_pair_without_fold(uint8_t *owner, const uint32_t *ids)
{
    return hash_pair(owner, ids, HASH_NO_FOLD);
}

/* Answers on the first id alone: wrong when the second is missing. */
uint8_t bb_mutant_hash_pair_first_only(uint8_t *owner, const uint32_t *ids)
{
    return hash_pair(owner, ids, HASH_FIRST_ONLY);
}

/* Mutants from #1171. */

/* The engine array (game/engine/container.h's Array) as array_resize_families.cpp's reallocations
   see it: begin, end and capacity end after a first qword, then its allocator, whose vtable's
   allocate (slot 0x58) and free (slot 0x70) they call. */
struct mutant_resize_array {
    uint64_t unknown_0x00;
    uint8_t *begin;
    uint8_t *end;
    uint8_t *capacity_end;
    void *allocator;
};
struct mutant_resize_allocator_vtable {
    void *unknown_slots[11];
    void *(*allocate)(void *allocator, uint64_t size, uint64_t alignment);
    void *unknown_slots_1[2];
    void (*free)(void *allocator, void *data);
};

/* A reallocation without the failure report: the elements copied forwards (a null buffer skips
   the copy), the old buffer freed unless keep_old, the three pointers set. */
static void mutant_resize_reserve(struct mutant_resize_array *array, uint64_t capacity, uint64_t element,
                                  uint64_t alignment, int keep_old)
{
    const struct mutant_resize_allocator_vtable *vtable =
        *(const struct mutant_resize_allocator_vtable **)array->allocator;
    uint8_t *buffer = vtable->allocate(array->allocator, capacity * element, alignment);
    uint64_t count = (uint64_t)(array->end - array->begin) / element;
    if (buffer)
        for (uint64_t i = 0; i < count * element; i++)
            buffer[i] = array->begin[i];
    if (array->begin && !keep_old)
        vtable->free(array->allocator, array->begin);
    array->capacity_end = buffer + capacity * element;
    array->end = buffer + count * element;
    array->begin = buffer;
}

#define MUTANT_RESIZE_ELEMENT_8 8u
#define MUTANT_RESIZE_ELEMENT_16 16u
#define MUTANT_RESIZE_ALIGN_4 4u
#define MUTANT_RESIZE_ALIGN_8 8u

/* Reallocates 8-byte elements asking for 8-byte alignment: wrong for
   reallocates_array_of_8_byte_4_aligned_elements, which asks for 4. */
void bb_mutant_array64_reserve_8_aligned(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_resize_reserve(array, capacity, MUTANT_RESIZE_ELEMENT_8, MUTANT_RESIZE_ALIGN_8, 0);
}

/* Reallocates 4-aligned 8-byte elements but keeps the old buffer: wrong for
   reallocates_array_of_8_byte_4_aligned_elements, which frees it. */
void bb_mutant_array64_4_aligned_reserve_keeps_old_buffer(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_resize_reserve(array, capacity, MUTANT_RESIZE_ELEMENT_8, MUTANT_RESIZE_ALIGN_4, 1);
}

/* Reallocates 16-byte elements asking for 8-byte alignment: wrong for
   reallocates_array_of_16_byte_4_aligned_elements, which asks for 4. */
void bb_mutant_array128_reserve_8_aligned(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_resize_reserve(array, capacity, MUTANT_RESIZE_ELEMENT_16, MUTANT_RESIZE_ALIGN_8, 0);
}

/* Reallocates 4-aligned 16-byte elements but keeps the old buffer: wrong for
   reallocates_array_of_16_byte_4_aligned_elements, which frees it. */
void bb_mutant_array128_4_aligned_reserve_keeps_old_buffer(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_resize_reserve(array, capacity, MUTANT_RESIZE_ELEMENT_16, MUTANT_RESIZE_ALIGN_4, 1);
}

/* Reallocates 4-aligned 16-byte elements copying byte by byte: wrong for
   reallocates_array_of_16_byte_4_aligned_elements, which reads a whole element before writing it
   (seen when the new buffer overlaps the old one by half an element). */
void bb_mutant_array128_4_aligned_reserve_bytewise(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_resize_reserve(array, capacity, MUTANT_RESIZE_ELEMENT_16, MUTANT_RESIZE_ALIGN_4, 0);
}

/* Reallocates as if the elements were 8 bytes: wrong for reallocates_array_of_16_byte_elements
   (the size asked for, the copy and the pointers). */
void bb_mutant_array128_reserve_as_8_byte_elements(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_resize_reserve(array, capacity, MUTANT_RESIZE_ELEMENT_8, MUTANT_RESIZE_ALIGN_8, 0);
}

/* Reallocates 16-byte elements but keeps the old buffer: wrong for
   reallocates_array_of_16_byte_elements, which frees it. */
void bb_mutant_array128_reserve_keeps_old_buffer(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_resize_reserve(array, capacity, MUTANT_RESIZE_ELEMENT_16, MUTANT_RESIZE_ALIGN_8, 1);
}

/* The handle records reallocates_array_of_24_byte_handle_records moves: 24 bytes, a handle that
   0x02fa7870 copy-constructs and 0x02fa7940 destroys, then a dword at +0x10. */
#define MUTANT_HANDLE_COPY 0x02fa7870u
#define MUTANT_HANDLE_DESTROY 0x02fa7940u
#define MUTANT_HANDLE_RECORD 24u
#define MUTANT_HANDLE_RECORD_VALUE 0x10u
#define MUTANT_HANDLE_RECORD_ALIGN 8u
typedef void mutant_handle_copy_fn(void *to, const void *from);
typedef void mutant_handle_destroy_fn(void *handle);

/* The reallocation without the failure report, with the reads as given: reload_copy_end reads
   the end before every copy, snapshot keeps the begin and end read before the copies, free_early
   frees with the begin and allocator read before the destruction, destroy whether the old records
   are destroyed. */
static void mutant_handle_records(struct mutant_resize_array *array, uint64_t capacity, int reload_copy_end,
                                  int snapshot, int free_early, int destroy)
{
    mutant_handle_copy_fn *copy = (mutant_handle_copy_fn *)rt_guest(MUTANT_HANDLE_COPY);
    mutant_handle_destroy_fn *destroy_handle = (mutant_handle_destroy_fn *)rt_guest(MUTANT_HANDLE_DESTROY);
    const struct mutant_resize_allocator_vtable *vtable =
        *(const struct mutant_resize_allocator_vtable **)array->allocator;
    uint8_t *buffer = vtable->allocate(array->allocator, capacity * MUTANT_HANDLE_RECORD, MUTANT_HANDLE_RECORD_ALIGN);
    uint8_t *first = array->begin;
    uint8_t *last = array->end;
    uint8_t *to = buffer;
    for (uint8_t *from = first; from != (reload_copy_end ? array->end : last); from += MUTANT_HANDLE_RECORD) {
        if (to) {
            copy(to, from);
            *(uint32_t *)(to + MUTANT_HANDLE_RECORD_VALUE) = *(const uint32_t *)(from + MUTANT_HANDLE_RECORD_VALUE);
        }
        to += MUTANT_HANDLE_RECORD;
    }
    uint8_t *begin = snapshot ? first : array->begin;
    uint8_t *end = snapshot ? last : array->end;
    void *allocator = array->allocator;
    if (begin) {
        if (destroy)
            for (uint8_t *record = begin; record != end; record += MUTANT_HANDLE_RECORD)
                destroy_handle(record);
        const struct mutant_resize_allocator_vtable *free_vtable;
        if (free_early) {
            free_vtable = *(const struct mutant_resize_allocator_vtable **)allocator;
            free_vtable->free(allocator, begin);
        } else {
            free_vtable = *(const struct mutant_resize_allocator_vtable **)array->allocator;
            free_vtable->free(array->allocator, array->begin);
        }
    }
    uint64_t count = (uint64_t)(end - begin) / MUTANT_HANDLE_RECORD;
    array->capacity_end = buffer + capacity * MUTANT_HANDLE_RECORD;
    array->end = buffer + count * MUTANT_HANDLE_RECORD;
    array->begin = buffer;
}

/* Keeps the begin and end read before the copies: wrong for
   reallocates_array_of_24_byte_handle_records, which reads them again after the copies. */
void bb_mutant_handle_records_snapshot_ends(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_handle_records(array, capacity, 0, 1, 0, 1);
}

/* Reads the end before every copy: wrong for reallocates_array_of_24_byte_handle_records, which
   copies up to the end read before the first. */
void bb_mutant_handle_records_reload_copy_end(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_handle_records(array, capacity, 1, 0, 0, 1);
}

/* Frees with the begin and allocator read before the destruction: wrong for
   reallocates_array_of_24_byte_handle_records, which reads both again after it. */
void bb_mutant_handle_records_free_early(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_handle_records(array, capacity, 0, 0, 1, 1);
}

/* Frees the old buffer without destroying its records: wrong for
   reallocates_array_of_24_byte_handle_records. */
void bb_mutant_handle_records_without_destroy(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_handle_records(array, capacity, 0, 0, 0, 0);
}

/* reallocates_array_of_counted_references (counted_reference_array_family.cpp): 8-byte references
   to objects with a plain count at +8; the drop to zero deletes through the heap that owns the
   object (0x0247b720), the object's first slot and the heap's free. Each mutant gets the copy, the
   drop, the order of the deletion or a read of the array wrong; none reports a failed
   allocation. reallocates_array_of_ref_object_references's mutants (atomic) are the same over
   DLReferenceCountObjects: the release at a count of 1 destroys through the first slot, one at 0
   or below is reported (fatal error 0x024b55b0, line 0x3e, message 0x04d40331). */
#define MUTANT_HEAP_OWNING 0x0247b720u
#define MUTANT_COUNTED_REFERENCE 8u
#define MUTANT_COUNTED_REFERENCE_ALIGN 8u
#define MUTANT_REF_OBJECT_FATAL_ERROR 0x024b55b0u
#define MUTANT_REF_OBJECT_UNREF_MESSAGE 0x04d40331u
#define MUTANT_REF_OBJECT_UNREF_LINE 0x3e
typedef void mutant_ref_object_fatal_fn(void *context, int32_t line, const char *message);

struct mutant_counted_object {
    void (**vtable)(struct mutant_counted_object *);
    int32_t references;
};
typedef void *mutant_heap_owning_fn(const void *object);

enum mutant_counted_fault {
    MUTANT_COUNTED_COPY_WITHOUT_REFERENCE,
    MUTANT_COUNTED_KEPT,
    MUTANT_COUNTED_NOT_CLEARED,
    MUTANT_COUNTED_DESTROY_BEFORE_LOOKUP,
    MUTANT_COUNTED_DELETE_AT_OR_BELOW_ZERO,
    MUTANT_COUNTED_REREAD_END,
    MUTANT_COUNTED_FREE_EARLY,
    MUTANT_COUNTED_NEVER_REPORTS,
    MUTANT_COUNTED_RANGE_BEFORE_ALLOCATION,
};

static void mutant_ref_object_release(struct mutant_counted_object *object, enum mutant_counted_fault fault)
{
    const int32_t before = __atomic_fetch_sub(&object->references, 1, __ATOMIC_SEQ_CST);
    if (fault == MUTANT_COUNTED_DELETE_AT_OR_BELOW_ZERO ? before <= 1 : before == 1)
        object->vtable[0](object);
    else if (before <= 0 && fault != MUTANT_COUNTED_NEVER_REPORTS)
        ((mutant_ref_object_fatal_fn *)rt_guest(MUTANT_REF_OBJECT_FATAL_ERROR))(
            0, MUTANT_REF_OBJECT_UNREF_LINE, (const char *)rt_guest(MUTANT_REF_OBJECT_UNREF_MESSAGE));
}

static void mutant_counted_drop(struct mutant_counted_object **reference, enum mutant_counted_fault fault, int atomic)
{
    struct mutant_counted_object *object = *reference;
    if (!object)
        return;
    if (atomic) {
        mutant_ref_object_release(object, fault);
        if (fault != MUTANT_COUNTED_NOT_CLEARED)
            *reference = 0;
        return;
    }
    const int32_t left = --object->references;
    if (fault == MUTANT_COUNTED_DELETE_AT_OR_BELOW_ZERO ? left <= 0 : left == 0) {
        mutant_heap_owning_fn *heap_owning = (mutant_heap_owning_fn *)rt_guest(MUTANT_HEAP_OWNING);
        void *heap;
        if (fault == MUTANT_COUNTED_DESTROY_BEFORE_LOOKUP) {
            object->vtable[0](object);
            heap = heap_owning(object);
        } else {
            heap = heap_owning(object);
            object->vtable[0](object);
        }
        (*(const struct mutant_resize_allocator_vtable **)heap)->free(heap, object);
    }
    if (fault != MUTANT_COUNTED_NOT_CLEARED)
        *reference = 0;
}

static void mutant_counted_references(struct mutant_resize_array *array, uint64_t capacity, enum mutant_counted_fault fault,
                                      int atomic)
{
    const struct mutant_resize_allocator_vtable *vtable =
        *(const struct mutant_resize_allocator_vtable **)array->allocator;
    uint8_t *const early_begin = array->begin;
    uint8_t *const early_end = array->end;
    uint8_t *buffer = vtable->allocate(array->allocator, capacity * MUTANT_COUNTED_REFERENCE, MUTANT_COUNTED_REFERENCE_ALIGN);
    const int early = fault == MUTANT_COUNTED_RANGE_BEFORE_ALLOCATION;
    uint8_t *const begin = early ? early_begin : array->begin;
    uint8_t *const end = early ? early_end : array->end;
    void *const allocator = array->allocator;
    uint8_t *to = buffer;
    for (uint8_t *from = begin; from != end; from += MUTANT_COUNTED_REFERENCE, to += MUTANT_COUNTED_REFERENCE) {
        if (!to)
            continue;
        struct mutant_counted_object *object = *(struct mutant_counted_object **)from;
        *(struct mutant_counted_object **)to = object;
        if (object && fault != MUTANT_COUNTED_COPY_WITHOUT_REFERENCE) {
            if (atomic)
                __atomic_fetch_add(&object->references, 1, __ATOMIC_SEQ_CST);
            else
                ++object->references;
        }
    }
    if (begin) {
        if (fault != MUTANT_COUNTED_KEPT)
            for (uint8_t *reference = begin; reference != (fault == MUTANT_COUNTED_REREAD_END ? array->end : end);
                 reference += MUTANT_COUNTED_REFERENCE)
                mutant_counted_drop((struct mutant_counted_object **)reference, fault, atomic);
        if (fault == MUTANT_COUNTED_FREE_EARLY)
            (*(const struct mutant_resize_allocator_vtable **)allocator)->free(allocator, begin);
        else
            (*(const struct mutant_resize_allocator_vtable **)array->allocator)->free(array->allocator, array->begin);
    }
    uint64_t count = (uint64_t)(end - begin) / MUTANT_COUNTED_REFERENCE;
    array->capacity_end = buffer + capacity * MUTANT_COUNTED_REFERENCE;
    array->end = buffer + count * MUTANT_COUNTED_REFERENCE;
    array->begin = buffer;
}

/* Copies the references without taking one. */
void bb_mutant_counted_references_copy_without_reference(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_COPY_WITHOUT_REFERENCE, 0);
}

/* Frees the old buffer without dropping its references. */
void bb_mutant_counted_references_kept(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_KEPT, 0);
}

/* Drops the old references without clearing them. */
void bb_mutant_counted_references_not_cleared(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_NOT_CLEARED, 0);
}

/* Destroys the object before looking up the heap that owns it. */
void bb_mutant_counted_references_destroy_before_lookup(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_DESTROY_BEFORE_LOOKUP, 0);
}

/* Deletes when the count drops to zero or below. */
void bb_mutant_counted_references_delete_at_or_below_zero(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_DELETE_AT_OR_BELOW_ZERO, 0);
}

/* Reads the end again before every drop. */
void bb_mutant_counted_references_reread_end(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_REREAD_END, 0);
}

/* Frees with the begin and allocator read before the drops. */
void bb_mutant_counted_references_free_early(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_FREE_EARLY, 0);
}

/* Reads the begin and end before the allocation. */
void bb_mutant_counted_references_range_before_allocation(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_RANGE_BEFORE_ALLOCATION, 0);
}

/* Reads the begin and end before the allocation. */
void bb_mutant_ref_object_references_range_before_allocation(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_RANGE_BEFORE_ALLOCATION, 1);
}

/* Copies the DLReferenceCountObject references without retaining them. */
void bb_mutant_ref_object_references_copy_without_retain(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_COPY_WITHOUT_REFERENCE, 1);
}

/* Frees the old buffer without releasing its references. */
void bb_mutant_ref_object_references_kept(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_KEPT, 1);
}

/* Releases the old references without clearing them. */
void bb_mutant_ref_object_references_not_cleared(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_NOT_CLEARED, 1);
}

/* Destroys at a count of 1 or below, reporting nothing. */
void bb_mutant_ref_object_references_destroy_at_or_below_one(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_DELETE_AT_OR_BELOW_ZERO, 1);
}

/* Never reports a release at a count of 0 or below. */
void bb_mutant_ref_object_references_never_reports(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_NEVER_REPORTS, 1);
}

/* Reads the end again before every release. */
void bb_mutant_ref_object_references_reread_end(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_REREAD_END, 1);
}

/* Frees with the begin and allocator read before the releases. */
void bb_mutant_ref_object_references_free_early(struct mutant_resize_array *array, uint64_t capacity)
{
    mutant_counted_references(array, capacity, MUTANT_COUNTED_FREE_EARLY, 1);
}

#define MUTANT_HANDLE_ASSIGN 0x02fa7bc0u
typedef void mutant_handle_assign_fn(void *to, const void *from);
/* The iterator erases_range_of_24_byte_handle_records takes by value and returns: the record
   pointer at +0x10. */
struct mutant_record_iterator {
    uint64_t unknown_0x0;
    uint64_t unknown_0x8;
    uint8_t *record;
};

/* The range erase with the reads as given: reload_assign_end reads the end before every
   assignment, snapshot_end destroys up to the end read before the assignments, whole_snapshot
   sets a wholly erased array's end to the begin read first, destroy whether records are
   destroyed. */
static struct mutant_record_iterator *mutant_erase_records(struct mutant_record_iterator *result,
                                                           struct mutant_resize_array *array,
                                                           const struct mutant_record_iterator *first,
                                                           const struct mutant_record_iterator *last,
                                                           int reload_assign_end, int snapshot_end, int whole_snapshot,
                                                           int destroy)
{
    mutant_handle_assign_fn *assign = (mutant_handle_assign_fn *)rt_guest(MUTANT_HANDLE_ASSIGN);
    mutant_handle_destroy_fn *destroy_handle = (mutant_handle_destroy_fn *)rt_guest(MUTANT_HANDLE_DESTROY);
    uint8_t *begin = array->begin;
    if (first->record == begin && last->record == array->end) {
        uint8_t *new_end = begin;
        if (begin != last->record) {
            if (destroy)
                for (uint8_t *record = begin; record != last->record; record += MUTANT_HANDLE_RECORD)
                    destroy_handle(record);
            new_end = whole_snapshot ? begin : array->begin;
        }
        array->end = new_end;
        result->record = begin;
        return result;
    }
    if (first->record != last->record) {
        uint8_t *end = array->end;
        uint8_t *kept_end = first->record;
        uint8_t *destroy_end = last->record;
        if (last->record != end) {
            for (uint8_t *from = last->record; from != (reload_assign_end ? array->end : end);
                 from += MUTANT_HANDLE_RECORD, kept_end += MUTANT_HANDLE_RECORD) {
                assign(kept_end, from);
                *(uint32_t *)(kept_end + MUTANT_HANDLE_RECORD_VALUE) = *(const uint32_t *)(from + MUTANT_HANDLE_RECORD_VALUE);
            }
            destroy_end = snapshot_end ? end : array->end;
        }
        if (destroy)
            for (uint8_t *record = kept_end; record != destroy_end; record += MUTANT_HANDLE_RECORD)
                destroy_handle(record);
        array->end = kept_end;
    }
    result->record = first->record;
    return result;
}

/* Reads the end before every assignment: wrong for erases_range_of_24_byte_handle_records,
   which moves the records up to the end read before the first. */
struct mutant_record_iterator *bb_mutant_erase_records_reload_assign_end(
    struct mutant_record_iterator *result, struct mutant_resize_array *array, struct mutant_record_iterator first,
    struct mutant_record_iterator last)
{
    return mutant_erase_records(result, array, &first, &last, 1, 0, 0, 1);
}

/* Destroys up to the end read before the assignments: wrong for
   erases_range_of_24_byte_handle_records, which reads it again after them. */
struct mutant_record_iterator *bb_mutant_erase_records_snapshot_end(
    struct mutant_record_iterator *result, struct mutant_resize_array *array, struct mutant_record_iterator first,
    struct mutant_record_iterator last)
{
    return mutant_erase_records(result, array, &first, &last, 0, 1, 0, 1);
}

/* Sets a wholly erased array's end to the begin read first: wrong for
   erases_range_of_24_byte_handle_records, which reads the begin again after the destruction. */
struct mutant_record_iterator *bb_mutant_erase_records_whole_snapshot_begin(
    struct mutant_record_iterator *result, struct mutant_resize_array *array, struct mutant_record_iterator first,
    struct mutant_record_iterator last)
{
    return mutant_erase_records(result, array, &first, &last, 0, 0, 1, 1);
}

/* Moves the records but destroys none: wrong for erases_range_of_24_byte_handle_records. */
struct mutant_record_iterator *bb_mutant_erase_records_without_destroy(
    struct mutant_record_iterator *result, struct mutant_resize_array *array, struct mutant_record_iterator first,
    struct mutant_record_iterator last)
{
    return mutant_erase_records(result, array, &first, &last, 0, 0, 0, 0);
}

/* Mutants from #1172. */

/* The kind-sized storage families (game/engine/kind_sized_storage.cpp): an object with a vtable
   whose slot 0x88 reports the kind, a buffer at +0x8, the elements at +0x10 and the count at
   +0x18. Each mutant below gets one detail wrong; the controls move one read across the kind
   calls. */
#define KIND_STORAGE_ALLOCATE 0x02fa1b80u
#define KIND_STORAGE_FREE 0x02fa1c20u
#define KIND_STORAGE_ALLOCATOR 0x05ac8288u
#define KIND_STORAGE_SLOT 17
#define KIND_THREE_PER_ENTRY 4u
#define KIND_THREE_PER_ENTRY_AND_TWO 6u
#define KIND_PER_ENTRY 3u
#define KIND_EXTRA 2u
#define KIND_ENTRY_SIZE 4u
#define KIND_DWORD_SIZE 4u
#define KIND_VEC4_SIZE 16u
#define KIND_VEC4_MASK 15u

struct kind_storage;
typedef int32_t (*kind_storage_kind)(struct kind_storage *, int32_t);
typedef void *(*kind_storage_allocate)(void *, uint64_t, uint64_t);
typedef void (*kind_storage_free)(void *, void *, uint64_t, uint64_t);

struct kind_storage {
    void **vtable;
    void *storage;
    void *elements;
    int32_t count;
    uint32_t unknown_0x1c;
    int32_t attachment_state;
    uint32_t unknown_0x24;
    void *attachment;
};

/* What the mutant gets wrong. */
#define KIND_RIGHT 0
#define KIND_ALLOCATOR_LATE 1  /* reads the allocator after the kind calls */
#define KIND_COUNT_EARLY 2  /* reads the count before the kind calls */
#define KIND_ASKS_ONCE 4  /* uses the first answer for the kind 6 test too */
#define KIND_CACHES_VTABLE 8  /* calls the second time through the first vtable */
#define KIND_UNROUNDED 16  /* frees without rounding the entries up to 16 bytes */
#define KIND_NO_ENTRY_OFFSET 32  /* points the elements at the buffer itself */
#define KIND_TRUE_ON_FAILURE 64  /* reports success when the allocation fails */

static void *kind_storage_allocator(void)
{
    return *(void *volatile *)rt_guest(KIND_STORAGE_ALLOCATOR);
}

static uint32_t kind_storage_ask(struct kind_storage *object, void **vtable)
{
    return (uint32_t)((kind_storage_kind)vtable[KIND_STORAGE_SLOT])(object, 0) & ~1u;
}

/* The element count (32-bit arithmetic) and, in *COUNT, the count it was made from. */
static int32_t kind_storage_elements(struct kind_storage *object, int wrong, int32_t *count)
{
    volatile int32_t *field = &object->count;
    int32_t early = *field;
    void **vtable = object->vtable;
    uint32_t first = kind_storage_ask(object, vtable);
    if (first == KIND_THREE_PER_ENTRY) {
        *count = (wrong & KIND_COUNT_EARLY) ? early : *field;
        return (int32_t)((uint32_t)*count * KIND_PER_ENTRY);
    }
    uint32_t second = kind_storage_ask(object, (wrong & KIND_CACHES_VTABLE) ? vtable : object->vtable);
    if (wrong & KIND_ASKS_ONCE)
        second = first;
    *count = (wrong & KIND_COUNT_EARLY) ? early : *field;
    if (second == KIND_THREE_PER_ENTRY_AND_TWO)
        return (int32_t)((uint32_t)*count * KIND_PER_ENTRY + KIND_EXTRA);
    return *count;
}

static void kind_storage_free_with(struct kind_storage *object, int wrong)
{
    void *allocator = kind_storage_allocator();
    int32_t count;
    int32_t elements = kind_storage_elements(object, wrong, &count);
    if (wrong & KIND_ALLOCATOR_LATE)
        allocator = kind_storage_allocator();
    uint64_t entries = (uint64_t)(int64_t)count * KIND_ENTRY_SIZE;
    if (!(wrong & KIND_UNROUNDED))
        entries = (entries + KIND_VEC4_MASK) & ~(uint64_t)KIND_VEC4_MASK;
    ((kind_storage_free)rt_guest(KIND_STORAGE_FREE))(allocator, object->storage,
                                                     (uint64_t)(int64_t)elements * KIND_VEC4_SIZE + entries, KIND_VEC4_SIZE);
}

static uint8_t kind_storage_allocate_with(struct kind_storage *object, int wrong)
{
    void *allocator = kind_storage_allocator();
    int32_t count;
    int32_t elements = kind_storage_elements(object, wrong, &count);
    if (wrong & KIND_ALLOCATOR_LATE)
        allocator = kind_storage_allocator();
    uint64_t entries = (uint64_t)(int64_t)count * KIND_ENTRY_SIZE;
    uint8_t *storage = ((kind_storage_allocate)rt_guest(KIND_STORAGE_ALLOCATE))(
        allocator, (uint64_t)(int64_t)elements * KIND_DWORD_SIZE + entries, KIND_DWORD_SIZE);
    if (!storage)
        return (wrong & KIND_TRUE_ON_FAILURE) ? 1 : 0;
    object->storage = storage;
    object->elements = (wrong & KIND_NO_ENTRY_OFFSET) ? storage : storage + entries;
    return 1;
}

void bb_mutant_kind_storage_free_reads_allocator_late(struct kind_storage *object)
{
    kind_storage_free_with(object, KIND_ALLOCATOR_LATE);
}

void bb_mutant_kind_storage_free_reads_count_early(struct kind_storage *object)
{
    kind_storage_free_with(object, KIND_COUNT_EARLY);
}

void bb_mutant_kind_storage_free_asks_once(struct kind_storage *object)
{
    kind_storage_free_with(object, KIND_ASKS_ONCE);
}

void bb_mutant_kind_storage_free_caches_vtable(struct kind_storage *object)
{
    kind_storage_free_with(object, KIND_CACHES_VTABLE);
}

void bb_mutant_kind_storage_free_unrounded(struct kind_storage *object)
{
    kind_storage_free_with(object, KIND_UNROUNDED);
}

uint8_t bb_mutant_kind_storage_allocate_reads_allocator_late(struct kind_storage *object)
{
    return kind_storage_allocate_with(object, KIND_ALLOCATOR_LATE);
}

uint8_t bb_mutant_kind_storage_allocate_reads_count_early(struct kind_storage *object)
{
    return kind_storage_allocate_with(object, KIND_COUNT_EARLY);
}

uint8_t bb_mutant_kind_storage_allocate_asks_once(struct kind_storage *object)
{
    return kind_storage_allocate_with(object, KIND_ASKS_ONCE);
}

uint8_t bb_mutant_kind_storage_allocate_caches_vtable(struct kind_storage *object)
{
    return kind_storage_allocate_with(object, KIND_CACHES_VTABLE);
}

uint8_t bb_mutant_kind_storage_allocate_no_entry_offset(struct kind_storage *object)
{
    return kind_storage_allocate_with(object, KIND_NO_ENTRY_OFFSET);
}

uint8_t bb_mutant_kind_storage_allocate_true_on_failure(struct kind_storage *object)
{
    return kind_storage_allocate_with(object, KIND_TRUE_ON_FAILURE);
}

/* The setter twin: leaves the count alone, or stores it only after asking the kind. */
uint8_t bb_mutant_kind_storage_set_count_skipped(struct kind_storage *object, int32_t count)
{
    (void)count;
    return kind_storage_allocate_with(object, KIND_RIGHT);
}

uint8_t bb_mutant_kind_storage_set_count_after_kind(struct kind_storage *object, int32_t count)
{
    void *allocator = kind_storage_allocator();
    uint32_t kind = kind_storage_ask(object, object->vtable);
    if (kind != KIND_THREE_PER_ENTRY)
        kind = kind_storage_ask(object, object->vtable);
    object->count = count;
    int32_t elements = kind == KIND_THREE_PER_ENTRY ? (int32_t)((uint32_t)count * KIND_PER_ENTRY)
                     : kind == KIND_THREE_PER_ENTRY_AND_TWO ? (int32_t)((uint32_t)count * KIND_PER_ENTRY + KIND_EXTRA) : count;
    uint64_t entries = (uint64_t)(int64_t)count * KIND_ENTRY_SIZE;
    uint8_t *storage = ((kind_storage_allocate)rt_guest(KIND_STORAGE_ALLOCATE))(
        allocator, (uint64_t)(int64_t)elements * KIND_DWORD_SIZE + entries, KIND_DWORD_SIZE);
    if (!storage)
        return 0;
    object->storage = storage;
    object->elements = storage + entries;
    return 1;
}

/* Mutants from #1175. */

/* forwards_to_referenced_node_slot_0x28 (game/engine/virtual_method_families.cpp): a reference's
   16-bit kind (+0x8) and signed index (+0xa) resolved by 0x02c4f560 into a node whose vtable slot
   0x28 is called. */
#define MUTANT_RESOLVE_NODE 0x02c4f560u
struct mutant_node_reference {
    uint8_t unknown_0x00[0x8];
    uint16_t kind;
    int16_t index;
};
struct mutant_node;
typedef void *mutant_node_method_fn(struct mutant_node *node, void *context, void *argument, uint8_t flag);
struct mutant_node_vtable {
    void *unknown_slots[5];
    mutant_node_method_fn *method_0x28;
};
struct mutant_node {
    const struct mutant_node_vtable *vtable;
};
typedef struct mutant_node *mutant_resolve_node_fn(void *context, uint32_t kind, uint32_t index);

static void *mutant_node_forward(const struct mutant_node_reference *reference, void *context, void *argument,
                                 uint8_t flag, uint32_t index)
{
    mutant_resolve_node_fn *resolve = (mutant_resolve_node_fn *)rt_guest(MUTANT_RESOLVE_NODE);
    struct mutant_node *node = resolve(context, reference->kind, index);
    return node->vtable->method_0x28(node, context, argument, flag);
}

/* Widens the index without its sign: wrong for forwards_to_referenced_node_slot_0x28. */
void *bb_mutant_node_forward_unsigned_index(const struct mutant_node_reference *reference, void *context,
                                            void *argument, uint8_t flag)
{
    return mutant_node_forward(reference, context, argument, flag, (uint16_t)reference->index);
}

/* Passes no flag on: wrong for forwards_to_referenced_node_slot_0x28. */
void *bb_mutant_node_forward_drops_flag(const struct mutant_node_reference *reference, void *context,
                                        void *argument, uint8_t flag)
{
    (void)flag;
    return mutant_node_forward(reference, context, argument, 0, (uint32_t)(int32_t)reference->index);
}

/* posts_event_9_when_accepted: the base handler 0x0139c240, the stop bits of the event's flag
   byte +0x1b, the handler's slot 0x78, and the post 0x0139bc30. */
#define MUTANT_HANDLE_EVENT_BASE 0x0139c240u
#define MUTANT_POST_HANDLER_EVENT 0x0139bc30u
#define MUTANT_EVENT_FLAGS_HIGH_BYTE 0x1b
#define MUTANT_EVENT_STOP_BITS 0x90u
#define MUTANT_ACCEPTED_EVENT_KIND 9
#define MUTANT_ANSWER_BYTE 0xffu
struct mutant_handler;
typedef uint64_t mutant_accepts_fn(struct mutant_handler *handler, uint8_t *event);
struct mutant_handler_vtable {
    void *unknown_slots[15];
    mutant_accepts_fn *accepts;
};
struct mutant_handler {
    const struct mutant_handler_vtable *vtable;
};
typedef void mutant_handle_event_fn(struct mutant_handler *handler, void *source, uint8_t *event);
typedef void mutant_post_event_fn(struct mutant_handler *handler, int32_t kind, void *source, uint64_t value,
                                  uint8_t *event);

static void mutant_post_event(struct mutant_handler *handler, void *source, uint8_t *event, uint64_t answer)
{
    if (answer == 0)
        return;
    ((mutant_post_event_fn *)rt_guest(MUTANT_POST_HANDLER_EVENT))(handler, MUTANT_ACCEPTED_EVENT_KIND, source, 0,
                                                                  event);
}

/* Reads the flag byte before the base handler (a control for the order claim): wrong for
   posts_event_9_when_accepted, which reads it after. */
void bb_mutant_event_flags_read_before_base(struct mutant_handler *handler, void *source, uint8_t *event)
{
    const uint8_t flags = event[MUTANT_EVENT_FLAGS_HIGH_BYTE];
    ((mutant_handle_event_fn *)rt_guest(MUTANT_HANDLE_EVENT_BASE))(handler, source, event);
    if (flags & MUTANT_EVENT_STOP_BITS)
        return;
    mutant_post_event(handler, source, event, handler->vtable->accepts(handler, event) & MUTANT_ANSWER_BYTE);
}

/* Tests the whole answer register instead of its byte: wrong for posts_event_9_when_accepted. */
void bb_mutant_event_accepts_whole_register(struct mutant_handler *handler, void *source, uint8_t *event)
{
    ((mutant_handle_event_fn *)rt_guest(MUTANT_HANDLE_EVENT_BASE))(handler, source, event);
    if (event[MUTANT_EVENT_FLAGS_HIGH_BYTE] & MUTANT_EVENT_STOP_BITS)
        return;
    mutant_post_event(handler, source, event, handler->vtable->accepts(handler, event));
}

/* syncs_selected_id_and_index and selects_entry_id_by_index: a selector (flags +0xc, id +0x20,
   id slot +0x28, list +0x30) over 24-byte entries with an id at +0x10. */
#define MUTANT_APPLY_SELECTED_INDEX 0x02752100u
#define MUTANT_APPLY_SELECTED_ID 0x02762360u
struct mutant_id_entry {
    uint8_t unknown_0x00[0x10];
    uint32_t id;
    uint8_t unknown_0x14[0x4];
};
struct mutant_id_list {
    uint8_t unknown_0x00[0x18];
    struct mutant_id_entry *begin;
    struct mutant_id_entry *end;
};
struct mutant_id_selector {
    uint8_t unknown_0x00[0xc];
    uint8_t flags;
    uint8_t unknown_0x0d[0x13];
    uint32_t id;
    uint32_t *id_slot;
    struct mutant_id_list *list;
};
typedef void mutant_apply_index_fn(struct mutant_id_selector *selector, int32_t index);
typedef void mutant_apply_id_fn(struct mutant_id_selector *selector);

static void mutant_sync_selected(struct mutant_id_selector *selector, int last, int store)
{
    const uint32_t *slot = selector->id_slot;
    if (!slot || *slot == selector->id)
        return;
    const uint32_t id = *slot;
    if (store)
        selector->id = id;
    const uint32_t count = (uint32_t)(selector->list->end - selector->list->begin);
    int32_t index = -1;
    for (uint32_t i = 0; i < count; i++) {
        if (selector->list->begin[i].id == id) {
            index = (int32_t)i;
            if (!last)
                break;
        }
    }
    ((mutant_apply_index_fn *)rt_guest(MUTANT_APPLY_SELECTED_INDEX))(selector, index);
}

/* Passes the last entry with the id on: wrong for syncs_selected_id_and_index (the first). */
void bb_mutant_selected_id_last_match(struct mutant_id_selector *selector)
{
    mutant_sync_selected(selector, 1, 1);
}

/* Does not keep the new id: wrong for syncs_selected_id_and_index. */
void bb_mutant_selected_id_not_stored(struct mutant_id_selector *selector)
{
    mutant_sync_selected(selector, 0, 0);
}

static void mutant_select_entry(struct mutant_id_selector *selector, uint32_t index, int inclusive, int lock)
{
    if (lock && (selector->flags & 1u))
        return;
    const uint64_t count = (uint64_t)(selector->list->end - selector->list->begin);
    if (inclusive ? (uint64_t)index > count : (uint64_t)index >= count)
        return;
    const uint32_t id = selector->list->begin[index].id;
    selector->id = id;
    *selector->id_slot = id;
    ((mutant_apply_id_fn *)rt_guest(MUTANT_APPLY_SELECTED_ID))(selector);
}

/* Also selects the index equal to the count: wrong for selects_entry_id_by_index. */
void bb_mutant_entry_index_inclusive(struct mutant_id_selector *selector, uint32_t index)
{
    mutant_select_entry(selector, index, 1, 1);
}

/* Selects while locked: wrong for selects_entry_id_by_index. */
void bb_mutant_entry_index_ignores_lock(struct mutant_id_selector *selector, uint32_t index)
{
    mutant_select_entry(selector, index, 0, 0);
}

/* releases_counted_reference_at_0x20: the counted object at +0x20 (counts at +0x8: strong bits
   0-14, weak bits 15-29, alive bit 30; destroy slot 0x18, free slot 0x20), then +0x28 cleared and
   0x02759cc0. */
#define MUTANT_RELEASE_BASE 0x02759cc0u
#define MUTANT_COUNT_MASK 0x7fffu
#define MUTANT_WEAK_SHIFT 15
#define MUTANT_ALIVE 0x40000000u
#define MUTANT_KEEP_WITH_WEAK 0xc0007fffu
struct mutant_counted;
typedef void mutant_counted_fn(struct mutant_counted *counted);
struct mutant_counted_vtable {
    void *unknown_slots[3];
    mutant_counted_fn *destroy;
    mutant_counted_fn *free;
};
struct mutant_counted {
    const struct mutant_counted_vtable *vtable;
    uint32_t counts;
};
struct mutant_counted_holder {
    uint8_t unknown_0x00[0x20];
    struct mutant_counted *counted;
    uint64_t value_0x28;
};
typedef void mutant_release_base_fn(struct mutant_counted_holder *holder);

static void mutant_release(struct mutant_counted_holder *holder, int reload, int weak_marked, int clear_pointer)
{
    struct mutant_counted *counted = holder->counted;
    if (counted) {
        const uint32_t old = counted->counts;
        uint32_t counts = (old & ~MUTANT_COUNT_MASK) | ((old - 1) & MUTANT_COUNT_MASK);
        counted->counts = counts;
        if (!(counts & MUTANT_COUNT_MASK) && (old & MUTANT_ALIVE)) {
            counted->vtable->destroy(counted);
            counts = (reload ? counted->counts : counts) & ~MUTANT_ALIVE;
            counted->counts = counts;
        }
        const uint32_t weak = ((counts >> MUTANT_WEAK_SHIFT) - 1) & MUTANT_COUNT_MASK;
        counted->counts = (counts & MUTANT_KEEP_WITH_WEAK) | (weak << MUTANT_WEAK_SHIFT);
        if (!weak) {
            if (weak_marked)
                counted->counts = counts | (MUTANT_COUNT_MASK << MUTANT_WEAK_SHIFT);
            counted->vtable->free(counted);
        }
        if (clear_pointer)
            holder->counted = 0;
    }
    holder->value_0x28 = 0;
    ((mutant_release_base_fn *)rt_guest(MUTANT_RELEASE_BASE))(holder);
}

/* Keeps the counts from before the destroy (a control for the order claim): wrong for
   releases_counted_reference_at_0x20, which reads them again. */
void bb_mutant_counted_release_no_reload(struct mutant_counted_holder *holder)
{
    mutant_release(holder, 0, 1, 1);
}

/* Leaves the weak count at zero when freeing: wrong for releases_counted_reference_at_0x20,
   which sets every weak bit. */
void bb_mutant_counted_release_weak_zero(struct mutant_counted_holder *holder)
{
    mutant_release(holder, 1, 0, 1);
}

/* Keeps the pointer at +0x20: wrong for releases_counted_reference_at_0x20. */
void bb_mutant_counted_release_keeps_pointer(struct mutant_counted_holder *holder)
{
    mutant_release(holder, 1, 1, 0);
}

/* registers_new_entry_at_0x30: an entry from the function the global 0x056c45c8 points at,
   constructed (0x02aebf90), given the value (0x02aebf60) and registered (0x02aeb740). */
#define MUTANT_ENTRY_ALLOCATOR 0x056c45c8u
#define MUTANT_CONSTRUCT_ENTRY 0x02aebf90u
#define MUTANT_SET_ENTRY_VALUE 0x02aebf60u
#define MUTANT_REGISTER_ENTRY 0x02aeb740u
#define MUTANT_ENTRY_SIZE 0x20u
struct mutant_registrant {
    uint8_t unknown_0x00[0x28];
    void *registry;
    void *entry;
};
typedef void *mutant_allocate_fn(uint64_t size);
typedef void mutant_entry_fn(void *entry);
typedef void mutant_set_value_fn(void *entry, void *value);
typedef void mutant_register_fn(void *registry, struct mutant_registrant *self, void *entry);

static void mutant_register(struct mutant_registrant *self, void *value, void *registry, int reload, int set_null)
{
    self->registry = registry;
    void *entry = (*(mutant_allocate_fn **)rt_guest(MUTANT_ENTRY_ALLOCATOR))(MUTANT_ENTRY_SIZE);
    if (entry)
        ((mutant_entry_fn *)rt_guest(MUTANT_CONSTRUCT_ENTRY))(entry);
    self->entry = entry;
    if (entry || set_null)
        ((mutant_set_value_fn *)rt_guest(MUTANT_SET_ENTRY_VALUE))(entry, value);
    if (reload)
        ((mutant_register_fn *)rt_guest(MUTANT_REGISTER_ENTRY))(self->registry, self, self->entry);
    else
        ((mutant_register_fn *)rt_guest(MUTANT_REGISTER_ENTRY))(registry, self, entry);
}

/* Registers the owner and entry from before the value is set (a control for the order claim):
   wrong for registers_new_entry_at_0x30, which reads both again. */
void bb_mutant_entry_registration_no_reload(struct mutant_registrant *self, void *value, void *registry)
{
    mutant_register(self, value, registry, 0, 1);
}

/* Does not set the value of a missing entry: wrong for registers_new_entry_at_0x30, which sets it
   on null too. */
void bb_mutant_entry_registration_skips_null_entry(struct mutant_registrant *self, void *value, void *registry)
{
    mutant_register(self, value, registry, 1, 0);
}

/* Mutants from #1176. */

/* frees_kind_sized_dword_storage_through_0x05ac8288 (game/engine/kind_sized_dword_free_family.cpp):
   an object with a vtable whose slot 0x88 reports the kind, a buffer at +0x8 and the count at
   +0x18. Each mutant below gets one detail wrong; the controls move one read across the kind
   calls. */
#define DWORD_FREE_SIZED_FREE 0x02fa1c20u
#define DWORD_FREE_ALLOCATOR 0x05ac8288u
#define DWORD_FREE_KIND_SLOT 17
#define DWORD_FREE_THREE_PER_ENTRY 4u
#define DWORD_FREE_THREE_PER_ENTRY_AND_TWO 6u
#define DWORD_FREE_PER_ENTRY 3u
#define DWORD_FREE_EXTRA 2u
#define DWORD_FREE_SIZE 4u

struct dword_storage;
typedef int32_t (*dword_storage_kind)(struct dword_storage *, int32_t);
typedef void (*dword_storage_sized_free)(void *, void *, uint64_t, uint64_t);

struct dword_storage {
    void **vtable;
    void *storage;
    void *unknown_0x10;
    int32_t count;
};

/* What the mutant gets wrong. */
#define DWORD_FREE_ALLOCATOR_LATE 1  /* reads the allocator after the kind calls */
#define DWORD_FREE_COUNT_EARLY 2  /* reads the count before the kind calls */
#define DWORD_FREE_ASKS_ONCE 4  /* uses the first answer for the kind 6 test too */
#define DWORD_FREE_CACHES_VTABLE 8  /* calls the second time through the first vtable */
#define DWORD_FREE_NO_ENTRIES 16  /* leaves the entries out of the size */
#define DWORD_FREE_STORAGE_EARLY 32  /* reads the buffer pointer before the kind calls */

static void *dword_storage_allocator(void)
{
    return *(void *volatile *)rt_guest(DWORD_FREE_ALLOCATOR);
}

static uint32_t dword_storage_ask(struct dword_storage *object, void **vtable)
{
    return (uint32_t)((dword_storage_kind)vtable[DWORD_FREE_KIND_SLOT])(object, 0) & ~1u;
}

/* Frees the buffer *storage_at points at (the object's own field, or a copy), to the allocator
   read now, or to *early_allocator when it is given. */
static void dword_storage_free_from(struct dword_storage *object, void *const *storage_at, void *const *early_allocator,
                                    int wrong)
{
    volatile int32_t *field = &object->count;
    void *allocator = early_allocator ? *early_allocator : dword_storage_allocator();
    void *const early_storage = *storage_at;
    int32_t early = *field;
    void **vtable = object->vtable;
    int32_t count;
    int32_t elements;
    uint32_t first = dword_storage_ask(object, vtable);
    if (first == DWORD_FREE_THREE_PER_ENTRY) {
        count = (wrong & DWORD_FREE_COUNT_EARLY) ? early : *field;
        elements = (int32_t)((uint32_t)count * DWORD_FREE_PER_ENTRY);
    } else {
        uint32_t second = dword_storage_ask(object, (wrong & DWORD_FREE_CACHES_VTABLE) ? vtable : object->vtable);
        if (wrong & DWORD_FREE_ASKS_ONCE)
            second = first;
        count = (wrong & DWORD_FREE_COUNT_EARLY) ? early : *field;
        elements = second == DWORD_FREE_THREE_PER_ENTRY_AND_TWO
                       ? (int32_t)((uint32_t)count * DWORD_FREE_PER_ENTRY + DWORD_FREE_EXTRA) : count;
    }
    if (wrong & DWORD_FREE_ALLOCATOR_LATE)
        allocator = dword_storage_allocator();
    int64_t dwords = (int64_t)elements + ((wrong & DWORD_FREE_NO_ENTRIES) ? 0 : (int64_t)count);
    void *const storage = (wrong & DWORD_FREE_STORAGE_EARLY) ? early_storage : *storage_at;
    ((dword_storage_sized_free)rt_guest(DWORD_FREE_SIZED_FREE))(allocator, storage,
                                                               (uint64_t)dwords * DWORD_FREE_SIZE, DWORD_FREE_SIZE);
}

static void dword_storage_free_with(struct dword_storage *object, int wrong)
{
    dword_storage_free_from(object, (void *const *)&object->storage, 0, wrong);
}

void bb_mutant_dword_storage_free_reads_storage_early(struct dword_storage *object)
{
    dword_storage_free_with(object, DWORD_FREE_STORAGE_EARLY);
}

void bb_mutant_dword_storage_free_reads_allocator_late(struct dword_storage *object)
{
    dword_storage_free_with(object, DWORD_FREE_ALLOCATOR_LATE);
}

void bb_mutant_dword_storage_free_reads_count_early(struct dword_storage *object)
{
    dword_storage_free_with(object, DWORD_FREE_COUNT_EARLY);
}

void bb_mutant_dword_storage_free_asks_once(struct dword_storage *object)
{
    dword_storage_free_with(object, DWORD_FREE_ASKS_ONCE);
}

void bb_mutant_dword_storage_free_caches_vtable(struct dword_storage *object)
{
    dword_storage_free_with(object, DWORD_FREE_CACHES_VTABLE);
}

void bb_mutant_dword_storage_free_without_entries(struct dword_storage *object)
{
    dword_storage_free_with(object, DWORD_FREE_NO_ENTRIES);
}

/* deletes_work_holder (game/engine/work_holder_delete_family.cpp): a holder (vtable, work at +0x8)
   of shared work (reference count +0x8, signal +0x10, users +0x30). */
#define WORK_HOLDER_BASE_VTABLE 0x057b1a80u
#define WORK_HOLDER_SIGNAL_SET 0x0247e780u
#define WORK_HOLDER_FATAL_ERROR 0x024b55b0u
#define WORK_HOLDER_DELETE 0x02fbe588u
#define WORK_HOLDER_INVALID_UNREF 0x04d40331u
#define WORK_HOLDER_UNREF_LINE 0x3e

struct mutant_work {
    void (**vtable)(struct mutant_work *);
    int32_t references;
    int32_t unknown_0x0c;
    uint8_t unknown_0x10[0x20];  /* the signal */
    int32_t users;
};
struct mutant_work_holder {
    const void *vtable;
    struct mutant_work *work;
};
typedef uint64_t (*work_holder_signal_set)(void *, uint8_t);
typedef void (*work_holder_fatal_error)(const char *, int32_t, const char *, ...);
typedef void (*work_holder_delete)(void *);

#define WORK_HOLDER_RIGHT 0
#define WORK_HOLDER_WORK_ONCE 1  /* does not read the work again after the signal */
#define WORK_HOLDER_SIGNAL_ON_ONE 2  /* sets the signal only when the users were exactly 1 */
#define WORK_HOLDER_KEPT 4  /* does not delete the holder */

static void work_holder_delete_with(struct mutant_work_holder *holder, int wrong)
{
    holder->vtable = rt_guest(WORK_HOLDER_BASE_VTABLE);
    struct mutant_work *work = holder->work;
    if (work) {
        int32_t users = __atomic_fetch_sub(&work->users, 1, __ATOMIC_SEQ_CST);
        if ((wrong & WORK_HOLDER_SIGNAL_ON_ONE) ? users == 1 : users <= 1)
            ((work_holder_signal_set)rt_guest(WORK_HOLDER_SIGNAL_SET))(work->unknown_0x10, 1);
        if (!(wrong & WORK_HOLDER_WORK_ONCE))
            work = *(struct mutant_work *volatile *)&holder->work;
        if (work) {
            int32_t references = __atomic_fetch_sub(&work->references, 1, __ATOMIC_SEQ_CST);
            if (references == 1)
                work->vtable[0](work);
            else if (references <= 0)
                ((work_holder_fatal_error)rt_guest(WORK_HOLDER_FATAL_ERROR))(
                    0, WORK_HOLDER_UNREF_LINE, (const char *)rt_guest(WORK_HOLDER_INVALID_UNREF));
        }
    }
    if (!(wrong & WORK_HOLDER_KEPT))
        ((work_holder_delete)rt_guest(WORK_HOLDER_DELETE))(holder);
}

void bb_mutant_work_holder_delete_work_once(struct mutant_work_holder *holder)
{
    work_holder_delete_with(holder, WORK_HOLDER_WORK_ONCE);
}

void bb_mutant_work_holder_delete_signal_on_one(struct mutant_work_holder *holder)
{
    work_holder_delete_with(holder, WORK_HOLDER_SIGNAL_ON_ONE);
}

void bb_mutant_work_holder_delete_kept(struct mutant_work_holder *holder)
{
    work_holder_delete_with(holder, WORK_HOLDER_KEPT);
}

/* creates_0xe40_byte_object_with_0x020e9820 (game/engine/object_create_family.cpp): the owner's
   first field is an allocator whose slot 0x58 allocates. */
#define CREATE_OBJECT_SIZE 0xe40u
#define CREATE_OBJECT_ALIGNMENT 0x10u
#define CREATE_WRONG_ALIGNMENT 8u
#define CREATE_ALLOCATE_SLOT 11
#define CREATE_CONSTRUCT 0x020e9820u

typedef void *(*create_allocate)(void *, uint64_t, uint64_t);
typedef void (*create_construct)(void *, void *);

static void *create_with(void ***owner, uint64_t alignment, int construct_always)
{
    void **allocator = *owner;
    void *object = ((create_allocate)(*(void ***)allocator)[CREATE_ALLOCATE_SLOT])(allocator, CREATE_OBJECT_SIZE, alignment);
    if (object || construct_always)
        ((create_construct)rt_guest(CREATE_CONSTRUCT))(object, owner);
    return object;
}

/* Allocates with alignment 8 instead of 16. */
void *bb_mutant_create_object_aligned_8(void ***owner)
{
    return create_with(owner, CREATE_WRONG_ALIGNMENT, 0);
}

/* Constructs even when the allocation failed. */
void *bb_mutant_create_object_constructs_on_failure(void ***owner)
{
    return create_with(owner, CREATE_OBJECT_ALIGNMENT, 1);
}

/* Returns what the constructor returns instead of the object. */
void *bb_mutant_create_object_returns_constructor_result(void ***owner)
{
    void **allocator = *owner;
    void *object = ((create_allocate)(*(void ***)allocator)[CREATE_ALLOCATE_SLOT])(allocator, CREATE_OBJECT_SIZE,
                                                                                    CREATE_OBJECT_ALIGNMENT);
    if (!object)
        return 0;
    return ((void *(*)(void *, void *))rt_guest(CREATE_CONSTRUCT))(object, owner);
}

/* destroys_owner_of_two_objects and deletes_owner_of_two_objects
   (game/engine/owner_of_two_family.cpp): the owner (vtable, first +0x8, second +0x10) and its
   objects, whose vtable slot 0x18 releases them. */
#define OWNER_VTABLE 0x0570f800u
#define OWNER_VTABLE_POINT 0x10u
#define OWNER_RELEASE_SLOT 3
#define OWNER_SIZED_FREE 0x02fa1c20u
#define OWNER_ALLOCATOR 0x05ac8288u
#define OWNER_SIZE 0x18u
#define OWNER_ALIGNMENT 8u

struct mutant_owned {
    void (**vtable)(struct mutant_owned *);
};
struct mutant_owner_of_two {
    const void *vtable;
    struct mutant_owned *first;
    struct mutant_owned *second;
};
typedef void (*owner_sized_free)(void *, void *, uint64_t, uint64_t);

#define OWNER_RIGHT 0
#define OWNER_SECOND_EARLY 1  /* reads the second object before the first release */
#define OWNER_FIRST_CLEARED_LATE 2  /* clears the first field only after both releases */
#define OWNER_NO_FINAL_CLEAR 4  /* does not clear the fields again at the end */
#define OWNER_SECOND_ALONE 8  /* releases the second object without a first one */
#define OWNER_ALLOCATOR_EARLY 16  /* reads the allocator before the releases */

static void owner_release(struct mutant_owned *object)
{
    object->vtable[OWNER_RELEASE_SLOT](object);
}

static void owner_destroy_with(struct mutant_owner_of_two *owner, int wrong)
{
    owner->vtable = (const uint8_t *)rt_guest(OWNER_VTABLE) + OWNER_VTABLE_POINT;
    struct mutant_owned *volatile *first = &owner->first;
    struct mutant_owned *volatile *second = &owner->second;
    if (!*first) {
        if ((wrong & OWNER_SECOND_ALONE) && *second)
            owner_release(*second);
        return;
    }
    struct mutant_owned *early = *second;
    owner_release(*first);
    if (!(wrong & OWNER_FIRST_CLEARED_LATE))
        *first = 0;
    struct mutant_owned *object = (wrong & OWNER_SECOND_EARLY) ? early : *second;
    if (object) {
        owner_release(object);
        *second = 0;
    }
    if (!(wrong & OWNER_NO_FINAL_CLEAR) || (wrong & OWNER_FIRST_CLEARED_LATE)) {
        *second = 0;
        *first = 0;
    }
}

static void owner_delete_with(struct mutant_owner_of_two *owner, int wrong)
{
    void *allocator = *(void *volatile *)rt_guest(OWNER_ALLOCATOR);
    owner_destroy_with(owner, wrong);
    if (!(wrong & OWNER_ALLOCATOR_EARLY))
        allocator = *(void *volatile *)rt_guest(OWNER_ALLOCATOR);
    ((owner_sized_free)rt_guest(OWNER_SIZED_FREE))(allocator, owner, OWNER_SIZE, OWNER_ALIGNMENT);
}

void bb_mutant_owner_of_two_second_early(struct mutant_owner_of_two *owner)
{
    owner_destroy_with(owner, OWNER_SECOND_EARLY);
}

void bb_mutant_owner_of_two_first_cleared_late(struct mutant_owner_of_two *owner)
{
    owner_destroy_with(owner, OWNER_FIRST_CLEARED_LATE);
}

void bb_mutant_owner_of_two_no_final_clear(struct mutant_owner_of_two *owner)
{
    owner_destroy_with(owner, OWNER_NO_FINAL_CLEAR);
}

void bb_mutant_owner_of_two_second_alone(struct mutant_owner_of_two *owner)
{
    owner_destroy_with(owner, OWNER_SECOND_ALONE);
}

void bb_mutant_owner_of_two_delete_second_early(struct mutant_owner_of_two *owner)
{
    owner_delete_with(owner, OWNER_SECOND_EARLY);
}

void bb_mutant_owner_of_two_delete_first_cleared_late(struct mutant_owner_of_two *owner)
{
    owner_delete_with(owner, OWNER_FIRST_CLEARED_LATE);
}

void bb_mutant_owner_of_two_delete_allocator_early(struct mutant_owner_of_two *owner)
{
    owner_delete_with(owner, OWNER_ALLOCATOR_EARLY);
}

/* Mutants from #1177. */

/* fills_owner_block_with_two_addresses and fills_owner_block_with_one_address
   (game/engine/owner_block_families.cpp): the addresses 0x05acd45c and 0x05acd1bc in the block's
   first three pointers, 12 qwords cleared from +0x18, the owner at +0x78, 0 returned. */
#define MUTANT_BLOCK_ADDRESS_A 0x05acd45cu
#define MUTANT_BLOCK_ADDRESS_B 0x05acd1bcu
#define MUTANT_BLOCK_CLEARED 12
struct mutant_owner_block {
    const void *first;
    const void *second;
    const void *third;
    uint64_t cleared[MUTANT_BLOCK_CLEARED];
    void *owner;
};

static int32_t mutant_fill_block(void *owner, struct mutant_owner_block *block, uint32_t third, int keep_last)
{
    block->first = rt_guest(MUTANT_BLOCK_ADDRESS_A);
    block->second = rt_guest(MUTANT_BLOCK_ADDRESS_A);
    block->third = rt_guest(third);
    for (int i = 0; i < MUTANT_BLOCK_CLEARED - keep_last; ++i)
        block->cleared[i] = 0;
    block->owner = owner;
    return 0;
}

/* Stores 0x05acd45c in the third pointer too: wrong for fills_owner_block_with_two_addresses. */
int32_t bb_mutant_owner_block_one_address(void *owner, struct mutant_owner_block *block)
{
    return mutant_fill_block(owner, block, MUTANT_BLOCK_ADDRESS_A, 0);
}

/* Stores 0x05acd1bc in the third pointer: wrong for fills_owner_block_with_one_address. */
int32_t bb_mutant_owner_block_two_addresses(void *owner, struct mutant_owner_block *block)
{
    return mutant_fill_block(owner, block, MUTANT_BLOCK_ADDRESS_B, 0);
}

/* Leaves the last cleared qword (+0x70) alone: wrong for both block families. */
int32_t bb_mutant_owner_block_keeps_0x70(void *owner, struct mutant_owner_block *block)
{
    return mutant_fill_block(owner, block, MUTANT_BLOCK_ADDRESS_A, 1);
}

/* Fills the block right and returns 1: wrong for both block families, which return 0. */
int32_t bb_mutant_owner_block_returns_one(void *owner, struct mutant_owner_block *block)
{
    mutant_fill_block(owner, block, MUTANT_BLOCK_ADDRESS_A, 0);
    return 1;
}

/* updates_and_calls_slot_0x38_unless_refused (game/engine/forwarding_method_families.cpp): the
   source at +0xe0 (target +0x18, value +0x24) checked by 0x01c3f3b0, the update 0x020ce2f0, then
   the object's slot 0x38. */
#define MUTANT_CHECK_UPDATE_TARGET 0x01c3f3b0u
#define MUTANT_UPDATE_OBJECT 0x020ce2f0u
struct mutant_update_source {
    uint8_t unknown_0x00[0x18];
    void *target;
    uint8_t unknown_0x20[0x4];
    uint32_t value;
};
struct mutant_updated;
struct mutant_updated_vtable {
    void *unknown_slots[7];
    void (*method_0x38)(struct mutant_updated *);
};
struct mutant_updated {
    const struct mutant_updated_vtable *vtable;
    uint8_t unknown_0x08[0xd8];
    struct mutant_update_source *source;
};
typedef uint64_t mutant_check_target_fn(void *target, uint32_t value);
typedef void mutant_update_fn(struct mutant_updated *object);

static void mutant_update(struct mutant_updated *object, int whole_register, int table_first, int stop_without_target)
{
    struct mutant_update_source *source = object->source;
    if (source->target == 0) {
        if (stop_without_target)
            return;
    } else {
        uint64_t answer = ((mutant_check_target_fn *)rt_guest(MUTANT_CHECK_UPDATE_TARGET))(source->target, source->value);
        if ((whole_register ? answer : (uint32_t)answer) == 0)
            return;
    }
    const struct mutant_updated_vtable *vtable = object->vtable;
    ((mutant_update_fn *)rt_guest(MUTANT_UPDATE_OBJECT))(object);
    (table_first ? vtable : object->vtable)->method_0x38(object);
}

/* Tests the check's whole register: wrong for updates_and_calls_slot_0x38_unless_refused, which
   tests its low 32 bits. */
void bb_mutant_update_check_whole_register(struct mutant_updated *object)
{
    mutant_update(object, 1, 0, 0);
}

/* Reads the table before the update (a control for the order claim): wrong for
   updates_and_calls_slot_0x38_unless_refused, which reads it after. */
void bb_mutant_update_table_read_first(struct mutant_updated *object)
{
    mutant_update(object, 0, 1, 0);
}

/* Stops when the source has no target: wrong for updates_and_calls_slot_0x38_unless_refused,
   which then updates. */
void bb_mutant_update_stops_without_target(struct mutant_updated *object)
{
    mutant_update(object, 0, 0, 1);
}

/* adopts_buffer_at_0x10_after_slot_0x78: slot 0x78 told 0, the count at +0x20, the old buffer at
   +0x10 freed from 8 bytes before it by the function the global 0x056c45d0 points at, then the
   new buffer and the count at +0x18 and +0x1c. */
#define MUTANT_FREE_BLOCK_GLOBAL 0x056c45d0u
#define MUTANT_LOADED_FREE_BLOCK 0x02b11cb0u
#define MUTANT_BUFFER_HEADER 8
struct mutant_buffer_holder;
struct mutant_buffer_holder_vtable {
    void *unknown_slots[15];
    void (*method_0x78)(struct mutant_buffer_holder *, uint32_t);
};
struct mutant_buffer_holder {
    const struct mutant_buffer_holder_vtable *vtable;
    uint8_t unknown_0x08[0x8];
    uint8_t *buffer;
    uint32_t count_0x18;
    uint32_t count_0x1c;
    uint32_t count_0x20;
};
typedef void mutant_free_block_fn(void *block);

static void mutant_adopt(struct mutant_buffer_holder *holder, uint8_t *buffer, uint32_t count, int early,
                         int header, int fixed_free)
{
    uint8_t *old = holder->buffer;
    if (early)
        holder->count_0x20 = count;
    holder->vtable->method_0x78(holder, 0);
    if (!early) {
        holder->count_0x20 = count;
        old = holder->buffer;
    }
    if (old) {
        mutant_free_block_fn *free_block = fixed_free ? (mutant_free_block_fn *)rt_guest(MUTANT_LOADED_FREE_BLOCK)
                                                      : *(mutant_free_block_fn **)rt_guest(MUTANT_FREE_BLOCK_GLOBAL);
        free_block(old - header);
    }
    holder->buffer = buffer;
    holder->count_0x18 = count;
    holder->count_0x1c = count;
}

/* Reads the old buffer and stores the count at +0x20 before slot 0x78 (a control for the order
   claim): wrong for adopts_buffer_at_0x10_after_slot_0x78, which does both after it. */
void bb_mutant_adopt_buffer_read_first(struct mutant_buffer_holder *holder, uint8_t *buffer, uint32_t count)
{
    mutant_adopt(holder, buffer, count, 1, MUTANT_BUFFER_HEADER, 0);
}

/* Frees the old buffer's own address: wrong for adopts_buffer_at_0x10_after_slot_0x78, which frees
   from 8 bytes before it. */
void bb_mutant_adopt_frees_buffer_itself(struct mutant_buffer_holder *holder, uint8_t *buffer, uint32_t count)
{
    mutant_adopt(holder, buffer, count, 0, 0, 0);
}

/* Calls the function the image loads into the global instead of reading the global: wrong for
   adopts_buffer_at_0x10_after_slot_0x78. */
void bb_mutant_adopt_fixed_free_function(struct mutant_buffer_holder *holder, uint8_t *buffer, uint32_t count)
{
    mutant_adopt(holder, buffer, count, 0, MUTANT_BUFFER_HEADER, 1);
}

/* destroys_with_0x0139bf90_then_deletes: 0x0139bf90, then operator delete (0x02fbe588). */
#define MUTANT_DESTROY_OBJECT 0x0139bf90u
#define MUTANT_OPERATOR_DELETE 0x02fbe588u
typedef void mutant_object_fn(void *object);

/* Destroys without deleting: wrong for destroys_with_0x0139bf90_then_deletes. */
void bb_mutant_destroy_without_delete(void *object)
{
    ((mutant_object_fn *)rt_guest(MUTANT_DESTROY_OBJECT))(object);
}

/* Deletes without destroying: wrong for destroys_with_0x0139bf90_then_deletes. */
void bb_mutant_delete_without_destroy(void *object)
{
    ((mutant_object_fn *)rt_guest(MUTANT_OPERATOR_DELETE))(object);
}

/* Deletes, then destroys: wrong for destroys_with_0x0139bf90_then_deletes. */
void bb_mutant_delete_then_destroy(void *object)
{
    ((mutant_object_fn *)rt_guest(MUTANT_OPERATOR_DELETE))(object);
    ((mutant_object_fn *)rt_guest(MUTANT_DESTROY_OBJECT))(object);
}

/* clears_0x28_and_passes_0x18_to_0x027286b0: +0x28 cleared, then the object at +0x18, when there
   is one, passed to 0x027286b0. */
#define MUTANT_PASS_TARGET 0x027286b0u
struct mutant_cleared_holder {
    uint8_t unknown_0x00[0x18];
    void *target;
    uint8_t unknown_0x20[0x8];
    uint64_t cleared;
};

/* Clears +0x28 after passing the target on: wrong for clears_0x28_and_passes_0x18_to_0x027286b0,
   whose callee sees it clear. */
void bb_mutant_clear_after_passing(struct mutant_cleared_holder *holder)
{
    if (holder->target)
        ((mutant_object_fn *)rt_guest(MUTANT_PASS_TARGET))(holder->target);
    holder->cleared = 0;
}

/* Passes a null target on too: wrong for clears_0x28_and_passes_0x18_to_0x027286b0. */
void bb_mutant_clear_passes_null_target(struct mutant_cleared_holder *holder)
{
    holder->cleared = 0;
    ((mutant_object_fn *)rt_guest(MUTANT_PASS_TARGET))(holder->target);
}

/* passes_float_to_0x01b5f7f0_when_0x010edc70_agrees: the float passed on when 0x010edc70's byte
   answer is not 0. */
#define MUTANT_AGREES 0x010edc70u
#define MUTANT_TAKE_FLOAT 0x01b5f7f0u
typedef uint64_t mutant_agrees_fn(void *object);
typedef void mutant_take_float_fn(void *object, float value);

/* Tests the answer's whole register: wrong for passes_float_to_0x01b5f7f0_when_0x010edc70_agrees,
   which tests its low byte. */
void bb_mutant_float_check_whole_register(void *object, float value)
{
    if (((mutant_agrees_fn *)rt_guest(MUTANT_AGREES))(object))
        ((mutant_take_float_fn *)rt_guest(MUTANT_TAKE_FLOAT))(object, value);
}

/* Passes the float on whatever the answer: wrong for
   passes_float_to_0x01b5f7f0_when_0x010edc70_agrees. */
void bb_mutant_float_passed_unconditionally(void *object, float value)
{
    ((mutant_agrees_fn *)rt_guest(MUTANT_AGREES))(object);
    ((mutant_take_float_fn *)rt_guest(MUTANT_TAKE_FLOAT))(object, value);
}

/* Mutants from #1179. */


/* destroys_holder_of_shared_work (game/engine/shared_work_holder_family.cpp): a holder with a
   vtable and its work at +0x8; the work's references at +0x8, signal at +0x10, users at +0x30.
   Each mutant below gets one detail wrong. */
#define HOLDER_BASE_VTABLE 0x057b1a80u
#define HOLDER_SIGNAL_SET 0x0247e780u
#define HOLDER_FATAL_ERROR 0x024b55b0u
#define HOLDER_INVALID_UNREF 0x04d40331u
#define HOLDER_INVALID_UNREF_LINE 0x3e
#define HOLDER_SIGNAL_OFFSET 0x10
#define HOLDER_LAST_USER 1

struct shared_work {
    void (**vtable)(struct shared_work *);
    int32_t references;
    uint8_t unknown_0x0c[0x24];
    int32_t users;
};

struct work_holder {
    void *vtable;
    struct shared_work *work;
};

typedef uint64_t (*holder_signal_set)(void *, _Bool);
typedef void (*holder_fatal_error)(const char *, int32_t, const char *, ...);

/* What the mutant gets wrong. */
#define HOLDER_WORK_ONCE 1  /* does not read the work again after the signal */
#define HOLDER_SIGNAL_ON_ONE 2  /* sets the signal only at exactly one user */
#define HOLDER_KEEPS_WORK 4  /* leaves the work pointer set */

static void work_holder_destroy_with(struct work_holder *holder, int wrong)
{
    holder->vtable = rt_guest(HOLDER_BASE_VTABLE);
    struct shared_work *work = holder->work;
    if (!work)
        return;
    int32_t users = __atomic_fetch_sub(&work->users, 1, __ATOMIC_SEQ_CST);
    if ((wrong & HOLDER_SIGNAL_ON_ONE) ? users == HOLDER_LAST_USER : users <= HOLDER_LAST_USER)
        ((holder_signal_set)rt_guest(HOLDER_SIGNAL_SET))((uint8_t *)work + HOLDER_SIGNAL_OFFSET, 1);
    if (!(wrong & HOLDER_WORK_ONCE))
        work = holder->work;
    if (!work)
        return;
    int32_t references = __atomic_fetch_sub(&work->references, 1, __ATOMIC_SEQ_CST);
    if (references == 1)
        work->vtable[0](work);
    else if (references <= 0)
        ((holder_fatal_error)rt_guest(HOLDER_FATAL_ERROR))(0, HOLDER_INVALID_UNREF_LINE,
                                                          (const char *)rt_guest(HOLDER_INVALID_UNREF));
    if (!(wrong & HOLDER_KEEPS_WORK))
        holder->work = 0;
}

void bb_mutant_holder_of_shared_work_work_once(struct work_holder *holder)
{
    work_holder_destroy_with(holder, HOLDER_WORK_ONCE);
}

void bb_mutant_holder_of_shared_work_signal_on_one(struct work_holder *holder)
{
    work_holder_destroy_with(holder, HOLDER_SIGNAL_ON_ONE);
}

void bb_mutant_holder_of_shared_work_keeps_work(struct work_holder *holder)
{
    work_holder_destroy_with(holder, HOLDER_KEEPS_WORK);
}

/* destroys_owner_of_wide_string_then_base_0x0139b630 and
   deletes_owner_of_wide_string_after_base_0x0139b630 (game/engine/wide_string_owner_family.cpp):
   an owner with a vtable, a wide string object at +0x30 and its owned flag at +0x44; the string's
   text at +0x8, size +0x18, capacity +0x20 and allocator +0x28. */
#define STRING_OWNER_VTABLE 0x056f3b40u
#define STRING_HEAP_OWNING 0x0247b720u
#define STRING_BASE_DESTROY 0x0139b630u
#define STRING_OPERATOR_DELETE 0x02fbe588u
#define STRING_FREE_SLOT 14
#define STRING_INLINE_CAPACITY 8u
#define STRING_EMPTY_CAPACITY 7u

struct string_allocator {
    void (**vtable)(struct string_allocator *, void *);
};

struct owned_wide_string {
    uint64_t unknown_0x00;
    union {
        uint16_t inline_text[STRING_INLINE_CAPACITY];
        void *heap;
    };
    uint64_t size;
    uint64_t capacity;
    struct string_allocator *allocator;
};

struct wide_string_owner {
    void *vtable;
    uint8_t unknown_0x08[0x28];
    struct owned_wide_string *string;
    uint8_t unknown_0x38[0xc];
    uint8_t owns_string;
};

typedef struct string_allocator *(*string_heap_owning)(void *);
typedef void (*string_owner_call)(void *);

/* What the mutant gets wrong. */
#define STRING_IGNORES_FLAG 1  /* releases the string without the owned flag */
#define STRING_CAPACITY_EARLY 2  /* reads the capacity before the heap lookup */
#define STRING_ALLOCATOR_EARLY 4  /* reads the string's allocator before the heap lookup */
#define STRING_FREES_INLINE 8  /* frees the text at capacity 7 too */
#define STRING_KEEPS_POINTER 16  /* leaves the string pointer set */
#define STRING_NO_RESET 32  /* frees the string object without emptying it */
#define STRING_DELETE_FIRST 64  /* deletes the owner before the base destructor */
#define STRING_KEPT 128  /* does not delete the owner */

static void string_owner_destroy_with(struct wide_string_owner *owner, int wrong, int deleting)
{
    owner->vtable = rt_guest(STRING_OWNER_VTABLE);
    struct owned_wide_string *string = owner->string;
    if ((owner->owns_string || (wrong & STRING_IGNORES_FLAG)) && string) {
        uint64_t early_capacity = string->capacity;
        struct string_allocator *early_allocator = string->allocator;
        struct string_allocator *heap = ((string_heap_owning)rt_guest(STRING_HEAP_OWNING))(string);
        uint64_t capacity = (wrong & STRING_CAPACITY_EARLY) ? early_capacity : string->capacity;
        struct string_allocator *allocator = (wrong & STRING_ALLOCATOR_EARLY) ? early_allocator : string->allocator;
        if (capacity >= ((wrong & STRING_FREES_INLINE) ? STRING_EMPTY_CAPACITY : STRING_INLINE_CAPACITY))
            allocator->vtable[STRING_FREE_SLOT](allocator, string->heap);
        if (!(wrong & STRING_NO_RESET)) {
            string->capacity = STRING_EMPTY_CAPACITY;
            string->size = 0;
            string->inline_text[0] = 0;
        }
        heap->vtable[STRING_FREE_SLOT](heap, string);
        if (!(wrong & STRING_KEEPS_POINTER))
            owner->string = 0;
    }
    if (deleting && (wrong & STRING_DELETE_FIRST))
        ((string_owner_call)rt_guest(STRING_OPERATOR_DELETE))(owner);
    ((string_owner_call)rt_guest(STRING_BASE_DESTROY))(owner);
    if (deleting && !(wrong & (STRING_DELETE_FIRST | STRING_KEPT)))
        ((string_owner_call)rt_guest(STRING_OPERATOR_DELETE))(owner);
}

void bb_mutant_string_owner_ignores_flag(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_IGNORES_FLAG, 0);
}

void bb_mutant_string_owner_capacity_early(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_CAPACITY_EARLY, 0);
}

void bb_mutant_string_owner_allocator_early(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_ALLOCATOR_EARLY, 0);
}

void bb_mutant_string_owner_frees_inline(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_FREES_INLINE, 0);
}

void bb_mutant_string_owner_keeps_pointer(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_KEEPS_POINTER, 0);
}

void bb_mutant_string_owner_no_reset(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_NO_RESET, 0);
}

void bb_mutant_string_owner_delete_capacity_early(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_CAPACITY_EARLY, 1);
}

void bb_mutant_string_owner_delete_first(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_DELETE_FIRST, 1);
}

void bb_mutant_string_owner_delete_kept(struct wide_string_owner *owner)
{
    string_owner_destroy_with(owner, STRING_KEPT, 1);
}

/* visits_children_of_list_at_0x40 and secondary_base_visits_children_of_list_at_0x40
   (game/engine/child_list_visit_family.cpp): an object with a vtable (slot 0x28 takes a child)
   and a list at +0x40 holding the children array at +0xa0 and the count at +0xa8. */
#define VISIT_PASS 0x00b69e20u
#define VISIT_SLOT 5
#define VISIT_PART_OFFSET 0x10
#define VISIT_SECONDARY_OFFSET 0x48

struct child_list {
    uint8_t unknown_0x00[0xa0];
    void **children;
    int32_t count;
};

struct child_visitor {
    void (**vtable)(struct child_visitor *, void *);
    uint8_t unknown_0x08[0x38];
    struct child_list *list;
};

typedef void (*visit_pass)(void *, void *);

/* What the mutant gets wrong. */
#define VISIT_RELOADS_COUNT 1  /* reads the count again for every child */
#define VISIT_CACHES_LIST 2  /* reads the list once */
#define VISIT_CACHES_ARRAY 4  /* reads the children array once */
#define VISIT_SLOT_FIRST 8  /* calls the slot before 0x00b69e20 */

static void visit_children_with(struct child_visitor *visitor, int wrong)
{
    struct child_list *list = visitor->list;
    if (!list)
        return;
    int32_t count = list->count;
    void **array = list->children;
    void *part = (uint8_t *)visitor + VISIT_PART_OFFSET;
    for (int32_t index = 0; index < ((wrong & VISIT_RELOADS_COUNT) ? visitor->list->count : count); ++index) {
        struct child_list *now = (wrong & VISIT_CACHES_LIST) ? list : visitor->list;
        void *child = ((wrong & VISIT_CACHES_ARRAY) ? array : now->children)[index];
        if (wrong & VISIT_SLOT_FIRST)
            visitor->vtable[VISIT_SLOT](visitor, child);
        ((visit_pass)rt_guest(VISIT_PASS))(child, part);
        if (!(wrong & VISIT_SLOT_FIRST))
            visitor->vtable[VISIT_SLOT](visitor, child);
    }
}

static struct child_visitor *visitor_of_secondary_base(uint8_t *secondary_base)
{
    return (struct child_visitor *)(secondary_base - VISIT_SECONDARY_OFFSET);
}

void bb_mutant_visit_children_reloads_count(struct child_visitor *visitor)
{
    visit_children_with(visitor, VISIT_RELOADS_COUNT);
}

void bb_mutant_visit_children_caches_list(struct child_visitor *visitor)
{
    visit_children_with(visitor, VISIT_CACHES_LIST);
}

void bb_mutant_visit_children_caches_array(struct child_visitor *visitor)
{
    visit_children_with(visitor, VISIT_CACHES_ARRAY);
}

void bb_mutant_visit_children_slot_first(struct child_visitor *visitor)
{
    visit_children_with(visitor, VISIT_SLOT_FIRST);
}

void bb_mutant_secondary_visit_children_reloads_count(uint8_t *secondary_base)
{
    visit_children_with(visitor_of_secondary_base(secondary_base), VISIT_RELOADS_COUNT);
}

void bb_mutant_secondary_visit_children_caches_list(uint8_t *secondary_base)
{
    visit_children_with(visitor_of_secondary_base(secondary_base), VISIT_CACHES_LIST);
}

void bb_mutant_secondary_visit_children_slot_first(uint8_t *secondary_base)
{
    visit_children_with(visitor_of_secondary_base(secondary_base), VISIT_SLOT_FIRST);
}

/* selects_index_of_changed_id_with_0x01348fe0 (game/engine/changed_id_index_family.cpp): an
   object with its owner at +0x18 (target at +0x110), the seen id at +0x20, the followed id's
   pointer at +0x28 and the table at +0x30 (24-byte entries from +0x18 to +0x20, id at +0x10). */
#define SELECT_APPLY 0x01348fe0u
#define SELECT_NO_INDEX 0xffffffffu

struct id_entry {
    uint8_t unknown_0x00[0x10];
    int32_t id;
    uint8_t unknown_0x14[0x4];
};

struct id_table {
    uint8_t unknown_0x00[0x18];
    struct id_entry *begin;
    struct id_entry *end;
};

struct selection_owner {
    uint8_t unknown_0x000[0x110];
    void *target;
};

struct id_follower {
    uint8_t unknown_0x00[0x18];
    struct selection_owner *owner;
    int32_t seen_id;
    uint8_t unknown_0x24[0x4];
    int32_t *followed_id;
    struct id_table *table;
};

typedef void (*select_apply)(void *, uint32_t, uint32_t);

/* What the mutant gets wrong. */
#define SELECT_KEEPS_SEEN 1  /* does not store the new id */
#define SELECT_FINDS_LAST 2  /* takes the last matching entry */
#define SELECT_ABSENT_AS_ZERO 4  /* passes index 0 when no entry matches */
#define SELECT_UNCHANGED_TOO 8  /* goes on when the id has not changed */

static void select_changed_id_with(struct id_follower *follower, int wrong)
{
    int32_t *followed = follower->followed_id;
    if (!followed)
        return;
    int32_t id = *followed;
    if (id == follower->seen_id && !(wrong & SELECT_UNCHANGED_TOO))
        return;
    if (!(wrong & SELECT_KEEPS_SEEN))
        follower->seen_id = id;
    struct id_table *table = follower->table;
    uint32_t count = (uint32_t)(table->end - table->begin);
    uint32_t index = (wrong & SELECT_ABSENT_AS_ZERO) ? 0 : SELECT_NO_INDEX;
    for (uint32_t i = 0; i < count; ++i) {
        if (table->begin[i].id == id) {
            index = i;
            if (!(wrong & SELECT_FINDS_LAST))
                break;
        }
    }
    ((select_apply)rt_guest(SELECT_APPLY))(follower->owner->target, index, 0);
}

void bb_mutant_select_changed_id_keeps_seen(struct id_follower *follower)
{
    select_changed_id_with(follower, SELECT_KEEPS_SEEN);
}

void bb_mutant_select_changed_id_finds_last(struct id_follower *follower)
{
    select_changed_id_with(follower, SELECT_FINDS_LAST);
}

void bb_mutant_select_changed_id_absent_as_zero(struct id_follower *follower)
{
    select_changed_id_with(follower, SELECT_ABSENT_AS_ZERO);
}

void bb_mutant_select_changed_id_unchanged_too(struct id_follower *follower)
{
    select_changed_id_with(follower, SELECT_UNCHANGED_TOO);
}

/* Mutants from #1180. */

/* The three owner block families of game/engine/block_init_and_owned_release_families.cpp: fixed
   addresses in the block's first qwords, the rest of qwords 0-14 cleared, the owner at +0x78, 0
   returned. */
#define MUTANT_INIT_BLOCK_SIX 0x05ac5cacu
#define MUTANT_INIT_BLOCK_FIRST 0x05acd45cu
#define MUTANT_INIT_BLOCK_SECOND 0x05acd1bcu
#define MUTANT_INIT_BLOCK_ONE 0x05ac74a3u
#define MUTANT_INIT_BLOCK_QWORDS 15
#define MUTANT_INIT_BLOCK_FIVE 5
#define MUTANT_INIT_BLOCK_PAIR 2
/* MUTANT_VTABLE_ADDRESS_POINT: defined above (0x10). */
struct mutant_init_block {
    const void *qwords[MUTANT_INIT_BLOCK_QWORDS];
    void *owner;
};

static int32_t mutant_init_block(void *owner, struct mutant_init_block *block, uint32_t first, uint32_t second,
                                 int pointers, int cleared)
{
    for (int i = 0; i < cleared; ++i)
        block->qwords[i] = i == 0 ? rt_guest(first) : i < pointers ? rt_guest(second) : 0;
    block->owner = owner;
    return 0;
}

/* Stores 0x05ac5cac in qwords 0-4 only (qword 5 cleared): wrong for
   initializes_owner_block_six_pointers_to_0x05ac5cac. */
int32_t bb_mutant_init_block_five_pointers(void *owner, struct mutant_init_block *block)
{
    return mutant_init_block(owner, block, MUTANT_INIT_BLOCK_SIX, MUTANT_INIT_BLOCK_SIX, MUTANT_INIT_BLOCK_FIVE,
                             MUTANT_INIT_BLOCK_QWORDS);
}

/* Stores the two addresses the other way round: wrong for
   initializes_owner_block_pointers_to_0x05acd45c_and_0x05acd1bc. */
int32_t bb_mutant_init_block_pair_swapped(void *owner, struct mutant_init_block *block)
{
    return mutant_init_block(owner, block, MUTANT_INIT_BLOCK_SECOND, MUTANT_INIT_BLOCK_FIRST, MUTANT_INIT_BLOCK_PAIR,
                             MUTANT_INIT_BLOCK_QWORDS);
}

/* Leaves the last cleared qword (+0x70) alone: wrong for
   initializes_owner_block_first_pointer_to_0x05ac74a3. */
int32_t bb_mutant_init_block_one_keeps_0x70(void *owner, struct mutant_init_block *block)
{
    return mutant_init_block(owner, block, MUTANT_INIT_BLOCK_ONE, 0, 1, MUTANT_INIT_BLOCK_QWORDS - 1);
}

/* Fills the block as initializes_owner_block_first_pointer_to_0x05ac74a3 does and returns 1:
   wrong for all three block families, which return 0. */
int32_t bb_mutant_init_block_returns_one(void *owner, struct mutant_init_block *block)
{
    mutant_init_block(owner, block, MUTANT_INIT_BLOCK_ONE, 0, 1, MUTANT_INIT_BLOCK_QWORDS);
    return 1;
}

/* destroys_pair_owner_with_vtable_0x0570fb90: the vtable 0x0570fb90 + 0x10, the object at +0x8
   (then the one at +0x10) released through slot 0x18 and both fields cleared. */
#define MUTANT_PAIR_OWNER_VTABLE 0x0570fb90u
struct mutant_pair_object;
struct mutant_pair_object_vtable {
    void *unknown_slots[3];
    void (*release)(struct mutant_pair_object *);
};
struct mutant_pair_object {
    const struct mutant_pair_object_vtable *vtable;
};
struct mutant_pair_owner {
    const uint8_t *vtable;
    struct mutant_pair_object *first;
    struct mutant_pair_object *second;
};

static void mutant_pair_release(struct mutant_pair_object *object)
{
    object->vtable->release(object);
}

static void mutant_pair_destroy(struct mutant_pair_owner *owner, int second_early, int first_late, int final_clear,
                                int second_alone)
{
    owner->vtable = (const uint8_t *)rt_guest(MUTANT_PAIR_OWNER_VTABLE) + MUTANT_VTABLE_ADDRESS_POINT;
    struct mutant_pair_object *second = owner->second;
    if (!owner->first) {
        if (second_alone && second) {
            mutant_pair_release(second);
            owner->second = 0;
        }
        return;
    }
    mutant_pair_release(owner->first);
    if (!first_late)
        owner->first = 0;
    if (!second_early)
        second = owner->second;
    if (second) {
        mutant_pair_release(second);
        owner->second = 0;
    }
    if (first_late)
        owner->first = 0;
    if (final_clear) {
        owner->second = 0;
        owner->first = 0;
    }
}

/* Reads the second object before the first release: wrong for
   destroys_pair_owner_with_vtable_0x0570fb90, which reads it after. */
void bb_mutant_pair_owner_second_early(struct mutant_pair_owner *owner)
{
    mutant_pair_destroy(owner, 1, 0, 1, 0);
}

/* Clears the first field only after the second release: wrong for
   destroys_pair_owner_with_vtable_0x0570fb90, which clears it before. */
void bb_mutant_pair_owner_first_cleared_late(struct mutant_pair_owner *owner)
{
    mutant_pair_destroy(owner, 0, 1, 1, 0);
}

/* Leaves out the final clear of both fields: wrong for
   destroys_pair_owner_with_vtable_0x0570fb90. */
void bb_mutant_pair_owner_no_final_clear(struct mutant_pair_owner *owner)
{
    mutant_pair_destroy(owner, 0, 0, 0, 0);
}

/* Releases the second object without a first one: wrong for
   destroys_pair_owner_with_vtable_0x0570fb90, which then leaves it alone. */
void bb_mutant_pair_owner_second_alone(struct mutant_pair_owner *owner)
{
    mutant_pair_destroy(owner, 0, 0, 1, 1);
}

/* deletes_pair_owner_with_vtable_0x0570fb90: the same destructor, then the 0x18-byte object to the
   sized free 0x02fa1c20 (alignment 8) of the allocator the global 0x05ac8288 points at. */
#define MUTANT_PAIR_OWNER_SIZED_FREE 0x02fa1c20u
#define MUTANT_PAIR_OWNER_ALLOCATOR 0x05ac8288u
#define MUTANT_PAIR_OWNER_SIZE 0x18u
#define MUTANT_PAIR_OWNER_ALIGNMENT 8u
typedef void mutant_pair_sized_free_fn(void *allocator, void *data, uint64_t size, uint64_t alignment);

static void mutant_pair_delete(struct mutant_pair_owner *owner, int second_early, int first_late, int final_clear,
                               int allocator_early)
{
    void *allocator = *(void *volatile *)rt_guest(MUTANT_PAIR_OWNER_ALLOCATOR);
    mutant_pair_destroy(owner, second_early, first_late, final_clear, 0);
    if (!allocator_early)
        allocator = *(void *volatile *)rt_guest(MUTANT_PAIR_OWNER_ALLOCATOR);
    ((mutant_pair_sized_free_fn *)rt_guest(MUTANT_PAIR_OWNER_SIZED_FREE))(allocator, owner, MUTANT_PAIR_OWNER_SIZE,
                                                                          MUTANT_PAIR_OWNER_ALIGNMENT);
}

/* Reads the second object before the first release. */
void bb_mutant_pair_owner_delete_second_early(struct mutant_pair_owner *owner)
{
    mutant_pair_delete(owner, 1, 0, 1, 0);
}

/* Clears the first field only after the second release. */
void bb_mutant_pair_owner_delete_first_cleared_late(struct mutant_pair_owner *owner)
{
    mutant_pair_delete(owner, 0, 1, 1, 0);
}

/* Reads the allocator before the releases. */
void bb_mutant_pair_owner_delete_allocator_early(struct mutant_pair_owner *owner)
{
    mutant_pair_delete(owner, 0, 0, 1, 1);
}

/* Leaves out the final clear of both fields. */
void bb_mutant_pair_owner_delete_no_final_clear(struct mutant_pair_owner *owner)
{
    mutant_pair_delete(owner, 0, 0, 0, 0);
}

/* destroys_entry_storage_with_vtable_0x057045e0: the vtable 0x057045e0 + 0x10, +0x20 cleared, the
   storage at +0x18 freed (count at +0x24 times 16 bytes, 32 bits) through slot 0x28 of the
   allocator object 0x058018b0 unless the count is negative, then +0x18 cleared and the count
   0x80000000. */
#define MUTANT_ENTRY_STORAGE_VTABLE 0x057045e0u
#define MUTANT_ENTRY_STORAGE_ALLOCATOR 0x058018b0u
#define MUTANT_ENTRY_STORAGE_ENTRY_BYTES 16
#define MUTANT_ENTRY_STORAGE_SHIFT 4
#define MUTANT_ENTRY_STORAGE_RELEASED ((int32_t)0x80000000u)
struct mutant_storage_allocator;
struct mutant_storage_allocator_vtable {
    uint8_t unknown_0x00[0x28];
    void (*free)(struct mutant_storage_allocator *, void *storage, uint64_t bytes);
};
struct mutant_storage_allocator {
    const struct mutant_storage_allocator_vtable *vtable;
};
struct mutant_entry_storage_owner {
    const uint8_t *vtable;
    uint8_t unknown_0x08[0x10];
    void *storage;
    uint32_t value_0x20;
    int32_t count;
};

static void mutant_entry_storage(struct mutant_entry_storage_owner *owner, int skip_zero, int wide, int clear_late,
                                 int set_count)
{
    owner->vtable = (const uint8_t *)rt_guest(MUTANT_ENTRY_STORAGE_VTABLE) + MUTANT_VTABLE_ADDRESS_POINT;
    if (!clear_late)
        owner->value_0x20 = 0;
    if (owner->count > 0 || (owner->count == 0 && !skip_zero)) {
        uint64_t bytes = wide ? (uint64_t)(int64_t)owner->count * MUTANT_ENTRY_STORAGE_ENTRY_BYTES
                              : (uint32_t)owner->count << MUTANT_ENTRY_STORAGE_SHIFT;
        struct mutant_storage_allocator *allocator = rt_guest(MUTANT_ENTRY_STORAGE_ALLOCATOR);
        allocator->vtable->free(allocator, owner->storage, bytes);
    }
    if (clear_late)
        owner->value_0x20 = 0;
    owner->storage = 0;
    if (set_count)
        owner->count = MUTANT_ENTRY_STORAGE_RELEASED;
}

/* Frees nothing for a count of 0: wrong for destroys_entry_storage_with_vtable_0x057045e0, which
   frees with 0 bytes. */
void bb_mutant_entry_storage_skips_zero_count(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 1, 0, 0, 1);
}

/* Passes the byte count in 64 bits: wrong for destroys_entry_storage_with_vtable_0x057045e0, whose
   32-bit count wraps. */
void bb_mutant_entry_storage_wide_bytes(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 0, 1, 0, 1);
}

/* Clears +0x20 after the free: wrong for destroys_entry_storage_with_vtable_0x057045e0, which
   clears it before. */
void bb_mutant_entry_storage_clears_0x20_late(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 0, 0, 1, 1);
}

/* Keeps the count: wrong for destroys_entry_storage_with_vtable_0x057045e0, which sets it to
   0x80000000. */
void bb_mutant_entry_storage_keeps_count(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 0, 0, 0, 0);
}

/* releases_counted_object_at_0x10: the object at +0x10 passed to 0x027286b0, the field read
   again, the object's counts at +0x8 (strong bits 0-14, weak bits 15-29, alive bit 30; destroy
   slot 0x18, free slot 0x20) dropped and the field cleared. */
#define MUTANT_COUNTED_BEFORE 0x027286b0u
#define MUTANT_COUNTED_MASK 0x7fffu
#define MUTANT_COUNTED_WEAK_SHIFT 15
#define MUTANT_COUNTED_ALIVE 0x40000000u
#define MUTANT_COUNTED_KEEP_WITH_WEAK 0xc0007fffu
struct mutant_counted_0x10;
typedef void mutant_counted_0x10_fn(struct mutant_counted_0x10 *counted);
struct mutant_counted_0x10_vtable {
    void *unknown_slots[3];
    mutant_counted_0x10_fn *destroy;
    mutant_counted_0x10_fn *free;
};
struct mutant_counted_0x10 {
    const struct mutant_counted_0x10_vtable *vtable;
    uint32_t counts;
};
struct mutant_counted_0x10_owner {
    uint8_t unknown_0x00[0x10];
    struct mutant_counted_0x10 *counted;
};

static void mutant_counted_0x10(struct mutant_counted_0x10_owner *owner, int field_again, int counts_again,
                                int weak_marked, int clear_field)
{
    struct mutant_counted_0x10 *counted = owner->counted;
    if (!counted)
        return;
    ((mutant_counted_0x10_fn *)rt_guest(MUTANT_COUNTED_BEFORE))(counted);
    if (field_again)
        counted = owner->counted;
    if (!counted)
        return;
    const uint32_t old = counted->counts;
    uint32_t counts = (old & ~MUTANT_COUNTED_MASK) | ((old - 1) & MUTANT_COUNTED_MASK);
    counted->counts = counts;
    if (!(counts & MUTANT_COUNTED_MASK) && (old & MUTANT_COUNTED_ALIVE)) {
        counted->vtable->destroy(counted);
        counts = (counts_again ? counted->counts : counts) & ~MUTANT_COUNTED_ALIVE;
        counted->counts = counts;
    }
    const uint32_t weak = ((counts >> MUTANT_COUNTED_WEAK_SHIFT) - 1) & MUTANT_COUNTED_MASK;
    counted->counts = (counts & MUTANT_COUNTED_KEEP_WITH_WEAK) | (weak << MUTANT_COUNTED_WEAK_SHIFT);
    if (!weak) {
        if (weak_marked)
            counted->counts = counts | (MUTANT_COUNTED_MASK << MUTANT_COUNTED_WEAK_SHIFT);
        counted->vtable->free(counted);
    }
    if (clear_field)
        owner->counted = 0;
}

/* Keeps the object it passed to 0x027286b0: wrong for releases_counted_object_at_0x10, which reads
   the field again after that call. */
void bb_mutant_counted_0x10_field_once(struct mutant_counted_0x10_owner *owner)
{
    mutant_counted_0x10(owner, 0, 1, 1, 1);
}

/* Keeps the counts from before the destroy: wrong for releases_counted_object_at_0x10, which
   reads them again. */
void bb_mutant_counted_0x10_counts_once(struct mutant_counted_0x10_owner *owner)
{
    mutant_counted_0x10(owner, 1, 0, 1, 1);
}

/* Leaves the weak count at zero when freeing: wrong for releases_counted_object_at_0x10, which
   sets every weak bit. */
void bb_mutant_counted_0x10_weak_zero(struct mutant_counted_0x10_owner *owner)
{
    mutant_counted_0x10(owner, 1, 1, 0, 1);
}

/* Keeps the pointer at +0x10: wrong for releases_counted_object_at_0x10. */
void bb_mutant_counted_0x10_keeps_pointer(struct mutant_counted_0x10_owner *owner)
{
    mutant_counted_0x10(owner, 1, 1, 1, 0);
}

/* Mutants from #1181. */

/* The allocator forwarders (game/engine/allocator_forward_and_equality_families.cpp): the sized
   free (0x02fa1c20) and the allocation (0x02fa1b80) of the allocator the global 0x05ac8288 points
   at. Each mutant below gets one argument wrong. */
#define FORWARD_ALLOCATOR_GLOBAL 0x05ac8288u
#define FORWARD_ALLOCATE 0x02fa1b80u
#define FORWARD_SIZED_FREE 0x02fa1c20u
#define FORWARD_ALIGNMENT 8u
#define FORWARD_WRONG_ALIGNMENT 16u
#define FORWARD_SMALL_SIZE 8u
#define FORWARD_WRONG_SIZE 16u
typedef void *forward_allocate_fn(void *allocator, uint64_t size, uint64_t alignment);
typedef void forward_sized_free_fn(void *allocator, void *block, uint64_t size, uint64_t alignment);

static void *forward_allocator(void)
{
    return *(void *volatile *)rt_guest(FORWARD_ALLOCATOR_GLOBAL);
}

static void *forward_allocate(void *allocator, uint64_t size, uint64_t alignment)
{
    return ((forward_allocate_fn *)rt_guest(FORWARD_ALLOCATE))(allocator, size, alignment);
}

static void forward_sized_free(void *allocator, void *block, uint64_t size, uint64_t alignment)
{
    ((forward_sized_free_fn *)rt_guest(FORWARD_SIZED_FREE))(allocator, block, size, alignment);
}

/* Alignment 16: wrong for frees_8_byte_block_through_0x05ac8288. */
void bb_mutant_free_8_bytes_aligned_16(void *block)
{
    forward_sized_free(forward_allocator(), block, FORWARD_SMALL_SIZE, FORWARD_WRONG_ALIGNMENT);
}

/* Size 16: wrong for frees_8_byte_block_through_0x05ac8288. */
void bb_mutant_free_8_bytes_size_16(void *block)
{
    forward_sized_free(forward_allocator(), block, FORWARD_WRONG_SIZE, FORWARD_ALIGNMENT);
}

/* Passes the global's address instead of the allocator it holds: wrong for every forwarder. */
void bb_mutant_free_8_bytes_global_address(void *block)
{
    forward_sized_free(rt_guest(FORWARD_ALLOCATOR_GLOBAL), block, FORWARD_SMALL_SIZE, FORWARD_ALIGNMENT);
}

/* Alignment 16: wrong for frees_sized_block_aligned_8_through_0x05ac8288. */
void bb_mutant_free_sized_aligned_16(void *block, uint64_t size)
{
    forward_sized_free(forward_allocator(), block, size, FORWARD_WRONG_ALIGNMENT);
}

/* Ignores the size and frees 8 bytes: wrong for frees_sized_block_aligned_8_through_0x05ac8288. */
void bb_mutant_free_sized_fixed_size_8(void *block, uint64_t size)
{
    (void)size;
    forward_sized_free(forward_allocator(), block, FORWARD_SMALL_SIZE, FORWARD_ALIGNMENT);
}

/* Swaps the block and the size: wrong for frees_sized_block_aligned_8_through_0x05ac8288. */
void bb_mutant_free_sized_swapped(void *block, uint64_t size)
{
    forward_sized_free(forward_allocator(), (void *)(uintptr_t)size, (uint64_t)(uintptr_t)block, FORWARD_ALIGNMENT);
}

/* Alignment 16: wrong for allocates_aligned_8_through_0x05ac8288. */
void *bb_mutant_allocate_8_aligned_16(uint64_t size)
{
    return forward_allocate(forward_allocator(), size, FORWARD_WRONG_ALIGNMENT);
}

/* Allocates but answers null: wrong for both allocation forwarders. */
void *bb_mutant_allocate_8_result_dropped(uint64_t size)
{
    forward_allocate(forward_allocator(), size, FORWARD_ALIGNMENT);
    return 0;
}

/* Passes the global's address instead of the allocator it holds. */
void *bb_mutant_allocate_8_global_address(uint64_t size)
{
    return forward_allocate(rt_guest(FORWARD_ALLOCATOR_GLOBAL), size, FORWARD_ALIGNMENT);
}

/* Ignores the alignment given and uses 8: wrong for allocates_with_alignment_through_0x05ac8288. */
void *bb_mutant_allocate_fixed_alignment_8(uint64_t size, uint64_t alignment)
{
    (void)alignment;
    return forward_allocate(forward_allocator(), size, FORWARD_ALIGNMENT);
}

/* Swaps the size and the alignment: wrong for allocates_with_alignment_through_0x05ac8288. */
void *bb_mutant_allocate_swapped(uint64_t size, uint64_t alignment)
{
    return forward_allocate(forward_allocator(), alignment, size);
}

/* Allocates but answers null: wrong for allocates_with_alignment_through_0x05ac8288. */
void *bb_mutant_allocate_result_dropped(uint64_t size, uint64_t alignment)
{
    forward_allocate(forward_allocator(), size, alignment);
    return 0;
}

/* resets_with_0x02c375e0_and_returns_object: 0x02c375e0 with the object, then the object. */
#define RESET_OBJECT 0x02c375e0u
typedef void *reset_object_fn(void *object);

/* Answers what 0x02c375e0 left in rax instead of the object. */
void *bb_mutant_reset_returns_callee_result(void *object)
{
    return ((reset_object_fn *)rt_guest(RESET_OBJECT))(object);
}

/* Answers the object without resetting it. */
void *bb_mutant_reset_skipped(void *object)
{
    return object;
}

/* equals_by_kind_and_16_bytes_at_0x10: slot 0 answers a kind (a byte); equal kinds, then memcmp
   of the 16 bytes +0x10 points at, a 32-bit answer. */
#define EQUAL_MEMCMP 0x02fbe638u
#define EQUAL_KEY_SIZE 16u
#define EQUAL_SHORT_KEY 8u
struct equal_object {
    void **vtable;
    void *unknown_0x08;
    const uint8_t *key;
};
typedef uint64_t equal_kind_fn(struct equal_object *);
typedef uint64_t equal_memcmp_fn(const void *, const void *, uint64_t);

/* What the mutant gets wrong. */
#define EQUAL_WHOLE_KIND 1  /* compares the kinds' whole registers */
#define EQUAL_KEYS_FIRST 2  /* reads both keys before the kind calls */
#define EQUAL_TABLE_FIRST 4  /* reads the second table before the first call */
#define EQUAL_WHOLE_ANSWER 8  /* tests memcmp's whole register */
#define EQUAL_SHORT 16  /* compares 8 bytes */
#define EQUAL_ALWAYS 32  /* calls memcmp even when the kinds differ */

static uint8_t equal_with(struct equal_object *object, struct equal_object *other, int wrong)
{
    const uint8_t *object_key = object->key;
    const uint8_t *other_key = other->key;
    void **other_table = other->vtable;
    uint64_t kind = ((equal_kind_fn *)object->vtable[0])(object);
    if (!(wrong & EQUAL_TABLE_FIRST))
        other_table = *(void **volatile *)&other->vtable;
    uint64_t other_kind = ((equal_kind_fn *)other_table[0])(other);
    int same = (wrong & EQUAL_WHOLE_KIND) ? kind == other_kind : (uint8_t)kind == (uint8_t)other_kind;
    if (!same && !(wrong & EQUAL_ALWAYS))
        return 0;
    if (!(wrong & EQUAL_KEYS_FIRST)) {
        object_key = *(const uint8_t *volatile *)&object->key;
        other_key = *(const uint8_t *volatile *)&other->key;
    }
    uint64_t answer = ((equal_memcmp_fn *)rt_guest(EQUAL_MEMCMP))(object_key, other_key,
                                                                 (wrong & EQUAL_SHORT) ? EQUAL_SHORT_KEY : EQUAL_KEY_SIZE);
    if (!same)
        return 0;
    return (wrong & EQUAL_WHOLE_ANSWER) ? answer == 0 : (uint32_t)answer == 0;
}

uint8_t bb_mutant_equal_whole_kind(struct equal_object *object, struct equal_object *other)
{
    return equal_with(object, other, EQUAL_WHOLE_KIND);
}

/* Control: both keys read before the kind calls. */
uint8_t bb_mutant_equal_keys_read_first(struct equal_object *object, struct equal_object *other)
{
    return equal_with(object, other, EQUAL_KEYS_FIRST);
}

/* Control: the second object's table read before the first kind call. */
uint8_t bb_mutant_equal_table_read_first(struct equal_object *object, struct equal_object *other)
{
    return equal_with(object, other, EQUAL_TABLE_FIRST);
}

uint8_t bb_mutant_equal_whole_answer(struct equal_object *object, struct equal_object *other)
{
    return equal_with(object, other, EQUAL_WHOLE_ANSWER);
}

uint8_t bb_mutant_equal_short_key(struct equal_object *object, struct equal_object *other)
{
    return equal_with(object, other, EQUAL_SHORT);
}

uint8_t bb_mutant_equal_always_compares(struct equal_object *object, struct equal_object *other)
{
    return equal_with(object, other, EQUAL_ALWAYS);
}

/* Mutants from #1160. */

/* The resolver families (resolves_kind_and_index_then_calls_slot_*): the object the resolver
   0x02c4f560 finds for the u16 kind at +8 and the s16 index at +0xa, then one of its table's
   slots. These call the right resolver and the wrong slot. */
#define MUTANT_RESOLVE 0x02c4f560u
#define MUTANT_RESOLVED_SLOT_0x38 0x38u
#define MUTANT_RESOLVED_SLOT_0x58 0x58u
#define MUTANT_RESOLVED_SLOT_0x60 0x60u
#define MUTANT_RESOLVED_SLOT_0x68 0x68u
struct mutant_kind_and_index {
    uint8_t unknown_0x0[8];
    uint16_t kind;
    int16_t index;
};
typedef void *(*mutant_resolve_fn)(void *context, uint16_t kind, int16_t index);
typedef uint64_t (*mutant_resolved_slot_fn)(void *resolved, void *context);

static uint64_t mutant_resolve_then_call_slot(const struct mutant_kind_and_index *reference, void *context,
                                              uint32_t slot)
{
    void *resolved = ((mutant_resolve_fn)rt_guest(MUTANT_RESOLVE))(context, reference->kind, reference->index);
    const uint8_t *table = *(const uint8_t *const *)resolved;
    return (*(const mutant_resolved_slot_fn *)(table + slot))(resolved, context);
}

uint64_t bb_mutant_resolves_then_calls_slot_0x38(const struct mutant_kind_and_index *reference, void *context)
{
    return mutant_resolve_then_call_slot(reference, context, MUTANT_RESOLVED_SLOT_0x38);
}

uint64_t bb_mutant_resolves_then_calls_slot_0x58(const struct mutant_kind_and_index *reference, void *context)
{
    return mutant_resolve_then_call_slot(reference, context, MUTANT_RESOLVED_SLOT_0x58);
}

uint64_t bb_mutant_resolves_then_calls_slot_0x60(const struct mutant_kind_and_index *reference, void *context)
{
    return mutant_resolve_then_call_slot(reference, context, MUTANT_RESOLVED_SLOT_0x60);
}

uint64_t bb_mutant_resolves_then_calls_slot_0x68(const struct mutant_kind_and_index *reference, void *context)
{
    return mutant_resolve_then_call_slot(reference, context, MUTANT_RESOLVED_SLOT_0x68);
}

/* The resolver families that pass the caller's arguments on (resolves_kind_and_index_then_calls_slot_*_with_*):
   these pass the reference instead of the pointer argument, or one of the reference's fields instead
   of the dword argument. */
typedef uint64_t (*mutant_pointer_slot_fn)(void *resolved, void *context, const void *argument);
typedef uint64_t (*mutant_dword_slot_fn)(void *resolved, void *context, uint32_t argument);
typedef uint64_t (*mutant_dword_and_pointer_slot_fn)(void *resolved, void *context, uint32_t argument,
                                                     const void *pointer);

static const uint8_t *mutant_resolve_table(const struct mutant_kind_and_index *reference, void *context,
                                           void **resolved)
{
    *resolved = ((mutant_resolve_fn)rt_guest(MUTANT_RESOLVE))(context, reference->kind, reference->index);
    return *(const uint8_t *const *)*resolved;
}

uint64_t bb_mutant_resolves_then_passes_reference_to_slot_0x60(const struct mutant_kind_and_index *reference,
                                                               void *context, void *argument)
{
    void *resolved;
    const uint8_t *table = mutant_resolve_table(reference, context, &resolved);
    (void)argument;
    return (*(const mutant_pointer_slot_fn *)(table + MUTANT_RESOLVED_SLOT_0x60))(resolved, context, reference);
}

uint64_t bb_mutant_resolves_then_passes_index_to_slot_0x60(const struct mutant_kind_and_index *reference,
                                                           void *context, uint32_t argument)
{
    void *resolved;
    const uint8_t *table = mutant_resolve_table(reference, context, &resolved);
    (void)argument;
    return (*(const mutant_dword_slot_fn *)(table + MUTANT_RESOLVED_SLOT_0x60))(resolved, context,
                                                                                (uint32_t)reference->index);
}

uint64_t bb_mutant_resolves_then_passes_reference_to_slot_0x68(const struct mutant_kind_and_index *reference,
                                                               void *context, uint32_t argument, void *pointer)
{
    void *resolved;
    const uint8_t *table = mutant_resolve_table(reference, context, &resolved);
    (void)pointer;
    return (*(const mutant_dword_and_pointer_slot_fn *)(table + MUTANT_RESOLVED_SLOT_0x68))(resolved, context,
                                                                                            argument, reference);
}

uint64_t bb_mutant_resolves_then_passes_kind_to_slot_0x68(const struct mutant_kind_and_index *reference,
                                                          void *context, uint32_t argument, void *pointer)
{
    void *resolved;
    const uint8_t *table = mutant_resolve_table(reference, context, &resolved);
    (void)argument;
    return (*(const mutant_dword_and_pointer_slot_fn *)(table + MUTANT_RESOLVED_SLOT_0x68))(resolved, context,
                                                                                            reference->kind, pointer);
}

/* The hkArray clear (clears_hk_array_of_8_byte_elements): size 0, an owned buffer freed through
   buf_free (slot 0x28) of the Havok heap at 0x058018b0 with capacity times the element size, then
   no buffer and capacity 0x80000000. These free with another element size, or free a buffer the
   array does not own. */
#define MUTANT_HAVOK_HEAP 0x058018b0u
#define MUTANT_HK_ARRAY_DONT_DEALLOCATE 0x80000000u
#define MUTANT_HK_ELEMENT_4 4u
#define MUTANT_HK_ELEMENT_8 8u
#define MUTANT_HK_ELEMENT_16 16u
struct mutant_hk_array {
    void *data;
    int32_t size;
    uint32_t capacity_and_flags;
};
struct mutant_hk_heap;
struct mutant_hk_heap_vtable {
    void *unknown_slots[5];
    void (*buf_free)(struct mutant_hk_heap *heap, void *data, int32_t bytes);
};
struct mutant_hk_heap {
    const struct mutant_hk_heap_vtable *vtable;
};

static void mutant_clear_hk_array(struct mutant_hk_array *array, uint32_t element, int checks_owner)
{
    array->size = 0;
    if (!checks_owner || (int32_t)array->capacity_and_flags >= 0) {
        struct mutant_hk_heap *heap = (struct mutant_hk_heap *)rt_guest(MUTANT_HAVOK_HEAP);
        heap->vtable->buf_free(heap, array->data, (int32_t)(array->capacity_and_flags * element));
    }
    array->data = 0;
    array->capacity_and_flags = MUTANT_HK_ARRAY_DONT_DEALLOCATE;
}

void bb_mutant_hk_array_clear_4(struct mutant_hk_array *array)
{
    mutant_clear_hk_array(array, MUTANT_HK_ELEMENT_4, 1);
}

void bb_mutant_hk_array_clear_16(struct mutant_hk_array *array)
{
    mutant_clear_hk_array(array, MUTANT_HK_ELEMENT_16, 1);
}

void bb_mutant_hk_array_8_frees_unowned(struct mutant_hk_array *array)
{
    mutant_clear_hk_array(array, MUTANT_HK_ELEMENT_8, 0);
}

/* releases_path_entry_then_deletes_it (game/engine/small_relative_families.cpp): release the
   entry from the path table at +0x68 (0x013e6ae0); at its last use a set entry is destroyed
   (table slot 1) and freed to the heap that owns it (0x0247b720, free slot 14). */
#define PATH_TABLE_RELEASE 0x013e6ae0u
#define PATH_HEAP_OWNING 0x0247b720u
#define PATH_TABLE_OFFSET 0x68u
#define PATH_DESTROY_SLOT 1
#define PATH_FREE_SLOT 14

struct path_entry {
    void (**vtable)(struct path_entry *);
};

struct path_heap {
    void (**vtable)(struct path_heap *, void *);
};

typedef int (*path_table_release_call)(void *table, struct path_entry *entry);
typedef struct path_heap *(*path_heap_owning_call)(void *block);

/* What the mutant gets wrong. */
#define PATH_IGNORES_LAST_USE 1  /* destroys and frees a set entry that is still in use */
#define PATH_NO_FREE 2  /* destroys the entry without freeing it */
#define PATH_NO_DESTROY 4  /* frees the entry without destroying it */

static void path_entry_release_with(uint8_t *holder, struct path_entry *entry, int wrong)
{
    int last_use = ((path_table_release_call)rt_guest(PATH_TABLE_RELEASE))(holder + PATH_TABLE_OFFSET, entry);
    if (!entry || (!last_use && !(wrong & PATH_IGNORES_LAST_USE)))
        return;
    struct path_heap *heap = ((path_heap_owning_call)rt_guest(PATH_HEAP_OWNING))(entry);
    if (!(wrong & PATH_NO_DESTROY))
        entry->vtable[PATH_DESTROY_SLOT](entry);
    if (!(wrong & PATH_NO_FREE))
        heap->vtable[PATH_FREE_SLOT](heap, entry);
}

void bb_mutant_path_entry_ignores_last_use(uint8_t *holder, struct path_entry *entry)
{
    path_entry_release_with(holder, entry, PATH_IGNORES_LAST_USE);
}

void bb_mutant_path_entry_not_freed(uint8_t *holder, struct path_entry *entry)
{
    path_entry_release_with(holder, entry, PATH_NO_FREE);
}

void bb_mutant_path_entry_not_destroyed(uint8_t *holder, struct path_entry *entry)
{
    path_entry_release_with(holder, entry, PATH_NO_DESTROY);
}

/* deletes_object calls operator delete and destroys_with_0x024b5a60 the shared destructor, each
   once with the object; each of these calls the other one (both are stubs in the cases). */
#define MUTANT_SHARED_DESTRUCTOR 0x024b5a60u
#define MUTANT_OPERATOR_DELETE 0x02fbe588u
typedef void mutant_object_call(void *object);

void bb_mutant_destroys_instead_of_deleting(void *object)
{
    ((mutant_object_call *)rt_guest(MUTANT_SHARED_DESTRUCTOR))(object);
}

void bb_mutant_deletes_instead_of_destroying(void *object)
{
    ((mutant_object_call *)rt_guest(MUTANT_OPERATOR_DELETE))(object);
}

/* The identity constants of initializes_static_identity_3x4_at_0x05ac5540 and
   initializes_static_identity_rows_at_0x05ac5570: these write the first diagonal one without
   reading the guard, so a set guard's object changes and a clear guard stays clear. */
#define IDENTITY_TRANSFORM 0x05ac5540u
#define IDENTITY_ROWS 0x05ac5570u

void bb_mutant_identity_transform_unguarded(void)
{
    *(volatile float *)rt_guest(IDENTITY_TRANSFORM) = 1.0f;
}

void bb_mutant_identity_rows_unguarded(void)
{
    *(volatile float *)rt_guest(IDENTITY_ROWS) = 1.0f;
}

/* The static instance returns_address_of_static_0x05ac5dfc's members return, and the byte after
   it: an off-by-one address, wrong for every member. */
#define STATIC_INSTANCE 0x05ac5dfcu

void *bb_mutant_returns_next_static(void)
{
    return rt_guest(STATIC_INSTANCE + 1u);
}

/* The byte after each of the other static instances (returns_address_of_static_<address>). */
#define STATIC_INSTANCE_05AC5E6D 0x05ac5e6du
#define STATIC_INSTANCE_0594392B 0x0594392bu
#define STATIC_INSTANCE_05AD30E4 0x05ad30e4u
#define STATIC_INSTANCE_05ACD1BE 0x05acd1beu

void *bb_mutant_returns_byte_after_static_0x05ac5e6d(void)
{
    return rt_guest(STATIC_INSTANCE_05AC5E6D + 1u);
}

void *bb_mutant_returns_byte_after_static_0x05acd1be(void)
{
    return rt_guest(STATIC_INSTANCE_05ACD1BE + 1u);
}

void *bb_mutant_returns_byte_after_static_0x0594392b(void)
{
    return rt_guest(STATIC_INSTANCE_0594392B + 1u);
}

void *bb_mutant_returns_byte_after_static_0x05ad30e4(void)
{
    return rt_guest(STATIC_INSTANCE_05AD30E4 + 1u);
}

/* stores_vtable_0x0566fa90 stores the address past the table's two header entries; this one
   stores the table's start. */
#define DELETING_DESTRUCTOR_BASE_VTABLE 0x0566fa90u

void bb_mutant_stores_base_vtable_without_header(void *object)
{
    *(void **)object = rt_guest(DELETING_DESTRUCTOR_BASE_VTABLE);
}

/* stores_vtable_0x057b93b0_and_clears_bit_30_at_8 does both; each of these does one. */
#define RELEASED_OBJECT_VTABLE 0x057b93b0u
#define FLAG_RELEASED 0x40000000u

struct released_object {
    void *vtable;
    uint32_t flags;
};

void bb_mutant_stores_released_vtable_keeps_flags(struct released_object *object)
{
    object->vtable = rt_guest(RELEASED_OBJECT_VTABLE);
}

void bb_mutant_clears_released_flag_only(struct released_object *object)
{
    object->flags &= ~FLAG_RELEASED;
}

/* The forwards_to_registry_member_with_0x<T> families (game/engine/named_registry.h):
   the registry function T on the member 0x10 or 0x18 bytes into the object, the other arguments
   as they came. Each mutant passes all five on; the stub compares the ones T takes. */
typedef uint64_t mutant_registry_function(void *registry, uint64_t second, uint64_t third,
                                          uint64_t fourth, uint64_t fifth);

static uint64_t mutant_registry_call(uint32_t function, void *registry, uint64_t second,
                                     uint64_t third, uint64_t fourth, uint64_t fifth)
{
    return ((mutant_registry_function *)rt_guest(function))(registry, second, third, fourth, fifth);
}

/* Per target: T on the object itself (no member offset), T on a member 8 bytes in (wrong for
   both offsets), and T's answer inverted (on the member 0x18 bytes in). */
#define MUTANT_REGISTRY_WRONG_OFFSET 8
#define MUTANT_REGISTRY_OFFSET 0x18
#define MUTANT_REGISTRY_0x013878a0 0x013878a0u
uint64_t bb_mutant_registry_0x013878a0_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013878a0, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x013878a0_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013878a0, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x013878a0_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013878a0, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}
#define MUTANT_REGISTRY_0x013878e0 0x013878e0u
uint64_t bb_mutant_registry_0x013878e0_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013878e0, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x013878e0_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013878e0, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x013878e0_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013878e0, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}
#define MUTANT_REGISTRY_0x01387c60 0x01387c60u
uint64_t bb_mutant_registry_0x01387c60_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387c60, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387c60_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387c60, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387c60_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387c60, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}
#define MUTANT_REGISTRY_0x01387ca0 0x01387ca0u
uint64_t bb_mutant_registry_0x01387ca0_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387ca0, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387ca0_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387ca0, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387ca0_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387ca0, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}
#define MUTANT_REGISTRY_0x013880a0 0x013880a0u
uint64_t bb_mutant_registry_0x013880a0_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013880a0, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x013880a0_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013880a0, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x013880a0_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x013880a0, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}
#define MUTANT_REGISTRY_0x01387c10 0x01387c10u
uint64_t bb_mutant_registry_0x01387c10_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387c10, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387c10_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387c10, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387c10_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387c10, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}
#define MUTANT_REGISTRY_0x01387f00 0x01387f00u
uint64_t bb_mutant_registry_0x01387f00_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387f00, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387f00_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387f00, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387f00_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387f00, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}
#define MUTANT_REGISTRY_0x01387f90 0x01387f90u
uint64_t bb_mutant_registry_0x01387f90_unadjusted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387f90, object, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387f90_member_at_8(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                   uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387f90, object + MUTANT_REGISTRY_WRONG_OFFSET, second, third, fourth, fifth);
    return result;
}
uint64_t bb_mutant_registry_0x01387f90_inverted(uint8_t *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth)
{
    uint64_t result = mutant_registry_call(MUTANT_REGISTRY_0x01387f90, object + MUTANT_REGISTRY_OFFSET, second, third, fourth, fifth);
    return !(uint8_t)result;
}

/* -- the vector length error -- */

enum { MUTANT_LENGTH_ERROR = 0x02fbf1b8, MUTANT_LIST_TOO_LONG_MESSAGE = 0x04d40378,
       MUTANT_VECTOR_TOO_LONG_MESSAGE = 0x04d40ada };

typedef void mutant_length_error(const char *message);

/* The length error with the list's message instead of the vector's. */
void bb_mutant_throws_list_too_long(void)
{
    ((mutant_length_error *)rt_guest(MUTANT_LENGTH_ERROR))((const char *)rt_guest(MUTANT_LIST_TOO_LONG_MESSAGE));
}

/* The length error with throws_vector_too_long's copy of the message: wrong for
   throws_vector_too_long_with_message_0x04cd1125, whose copies pass the other copy. */
void bb_mutant_throws_first_vector_message(void)
{
    ((mutant_length_error *)rt_guest(MUTANT_LENGTH_ERROR))((const char *)rt_guest(MUTANT_VECTOR_TOO_LONG_MESSAGE));
}

/* runs_step_table_for_task and runs_step_table (game/engine/step_table.h): wrong runners. */
struct mutant_step_entry {
    uintptr_t function;
    intptr_t adjustment;
};
typedef void mutant_step_fn(void *machine, float frame_time, void *task);

enum { MUTANT_STEP_STATE = 0xc, MUTANT_STEP_ADVANCED = 0x18, MUTANT_STEP_TABLE = 0x20, MUTANT_STEP_STATUS = 0xc };
enum { MUTANT_MAX_STEPS = 128, MUTANT_STATUS_NO_STEP = 3 };

static int32_t mutant_step_state(const uint8_t *machine)
{
    return *(const int32_t *)(machine + MUTANT_STEP_STATE);
}

static int mutant_run_step(uint8_t *machine, float frame_time, void *task)
{
    const struct mutant_step_entry *entry =
        *(const struct mutant_step_entry **)(machine + MUTANT_STEP_TABLE) + mutant_step_state(machine);
    if (entry->function == 0)
        return 0;
    uint8_t *target = machine + entry->adjustment;
    mutant_step_fn *step = (entry->function & 1)
        ? *(mutant_step_fn **)(*(uint8_t **)target + entry->function - 1)
        : (mutant_step_fn *)entry->function;
    step(target, frame_time, task);
    return mutant_step_state(machine) >= 0;
}

/* One step, never a second. */
void bb_mutant_step_table_runs_one_step(uint8_t *machine, float frame_time, uint8_t *task)
{
    if (!mutant_run_step(machine, frame_time, task))
        *(int32_t *)(task + MUTANT_STEP_STATUS) = MUTANT_STATUS_NO_STEP;
}

/* Refuses a negative state before reading the table, as the other runner does. */
void bb_mutant_step_table_checks_state_first(uint8_t *machine, float frame_time, uint8_t *task)
{
    for (int count = 0; count < MUTANT_MAX_STEPS; ++count) {
        if (mutant_step_state(machine) < 0 || !mutant_run_step(machine, frame_time, task)) {
            *(int32_t *)(task + MUTANT_STEP_STATUS) = MUTANT_STATUS_NO_STEP;
            return;
        }
        if (!machine[MUTANT_STEP_ADVANCED])
            return;
        machine[MUTANT_STEP_ADVANCED] = 0;
    }
}

/* Never clears the advanced flag. */
void bb_mutant_step_table_keeps_flag(uint8_t *machine, float frame_time, uint8_t *task)
{
    for (int count = 0; count < MUTANT_MAX_STEPS; ++count) {
        if (!mutant_run_step(machine, frame_time, task)) {
            *(int32_t *)(task + MUTANT_STEP_STATUS) = MUTANT_STATUS_NO_STEP;
            return;
        }
        if (!machine[MUTANT_STEP_ADVANCED])
            return;
    }
}

/* Reads the table at a negative state instead of refusing it. */
_Bool bb_mutant_step_table_skips_state_check(uint8_t *machine, float frame_time)
{
    for (int count = 0; count < MUTANT_MAX_STEPS; ++count) {
        if (!mutant_run_step(machine, frame_time, 0))
            return 0;
        if (!machine[MUTANT_STEP_ADVANCED])
            return 1;
        machine[MUTANT_STEP_ADVANCED] = 0;
    }
    return 1;
}

/* Reports failure when the 128 steps run out. */
_Bool bb_mutant_step_table_limit_fails(uint8_t *machine, float frame_time)
{
    for (int count = 0; count < MUTANT_MAX_STEPS; ++count) {
        if (mutant_step_state(machine) < 0 || !mutant_run_step(machine, frame_time, 0))
            return 0;
        if (!machine[MUTANT_STEP_ADVANCED])
            return 1;
        machine[MUTANT_STEP_ADVANCED] = 0;
    }
    return 0;
}

/* Never clears the advanced flag (the runner without a task). */
_Bool bb_mutant_step_table_keeps_flag_plain(uint8_t *machine, float frame_time)
{
    for (int count = 0; count < MUTANT_MAX_STEPS; ++count) {
        if (mutant_step_state(machine) < 0 || !mutant_run_step(machine, frame_time, 0))
            return 0;
        if (!machine[MUTANT_STEP_ADVANCED])
            return 1;
    }
    return 1;
}

/* A step from TABLE at the machine's state; UNADJUSTED_TABLE reads a virtual step's slot from the
   machine's own virtual table instead of the adjusted object's. */
static int mutant_run_step_from(uint8_t *machine, const struct mutant_step_entry *table, float frame_time,
                                void *task, int unadjusted_table)
{
    const struct mutant_step_entry *entry = table + mutant_step_state(machine);
    if (entry->function == 0)
        return 0;
    uint8_t *target = machine + entry->adjustment;
    uint8_t *table_owner = unadjusted_table ? machine : target;
    mutant_step_fn *step = (entry->function & 1)
        ? *(mutant_step_fn **)(*(uint8_t **)table_owner + entry->function - 1)
        : (mutant_step_fn *)entry->function;
    step(target, frame_time, task);
    return mutant_step_state(machine) >= 0;
}

static const struct mutant_step_entry *mutant_step_table(const uint8_t *machine)
{
    return *(const struct mutant_step_entry *const *)(machine + MUTANT_STEP_TABLE);
}

/* The runner with a task; UNADJUSTED_TABLE as above, READ_ONCE keeps the step table it saw first. */
static void mutant_run_for_task(uint8_t *machine, float frame_time, uint8_t *task, int unadjusted_table,
                                int read_once)
{
    const struct mutant_step_entry *first_table = mutant_step_table(machine);
    for (int count = 0; count < MUTANT_MAX_STEPS; ++count) {
        const struct mutant_step_entry *table = read_once ? first_table : mutant_step_table(machine);
        if (!mutant_run_step_from(machine, table, frame_time, task, unadjusted_table)) {
            *(int32_t *)(task + MUTANT_STEP_STATUS) = MUTANT_STATUS_NO_STEP;
            return;
        }
        if (!machine[MUTANT_STEP_ADVANCED])
            return;
        machine[MUTANT_STEP_ADVANCED] = 0;
    }
}

/* The runner without a task, with the same two faults to choose from. */
static _Bool mutant_run_plain(uint8_t *machine, float frame_time, int unadjusted_table, int read_once)
{
    const struct mutant_step_entry *first_table = mutant_step_table(machine);
    for (int count = 0; count < MUTANT_MAX_STEPS; ++count) {
        const struct mutant_step_entry *table = read_once ? first_table : mutant_step_table(machine);
        if (mutant_step_state(machine) < 0 || !mutant_run_step_from(machine, table, frame_time, 0, unadjusted_table))
            return 0;
        if (!machine[MUTANT_STEP_ADVANCED])
            return 1;
        machine[MUTANT_STEP_ADVANCED] = 0;
    }
    return 1;
}

/* A virtual step's slot read from the machine's own table, not the adjusted object's. */
void bb_mutant_step_table_unadjusted_virtual_table(uint8_t *machine, float frame_time, uint8_t *task)
{
    mutant_run_for_task(machine, frame_time, task, 1, 0);
}

/* The step table pointer read once, before the first step. */
void bb_mutant_step_table_reads_table_once(uint8_t *machine, float frame_time, uint8_t *task)
{
    mutant_run_for_task(machine, frame_time, task, 0, 1);
}

_Bool bb_mutant_step_table_plain_unadjusted_virtual_table(uint8_t *machine, float frame_time)
{
    return mutant_run_plain(machine, frame_time, 1, 0);
}

_Bool bb_mutant_step_table_plain_reads_table_once(uint8_t *machine, float frame_time)
{
    return mutant_run_plain(machine, frame_time, 0, 1);
}

/* destroys_through_slot_8_then_releases_buffer (game/engine/buffer_release.h): wrong deleting
   destructors. */
#define MUTANT_NEW_STATE_OFFSET 0x057e44a8u
#define MUTANT_HEAP_OWNING 0x0247b720u
enum { MUTANT_RELEASE_HEAP = 0x10, MUTANT_HEAP_FREE_SLOT = 0x70, MUTANT_DESTROY_SLOT = 0x8 };

typedef void mutant_object_fn(void *object);
typedef void *mutant_heap_owning_fn(const void *buffer);
typedef void mutant_heap_free_fn(void *heap, void *buffer);

static void **mutant_release_heap_slot(void)
{
    uint8_t *thread;
    __asm__ volatile("movq %%gs:0, %0" : "=r"(thread));
    return (void **)(thread + *(const int64_t *)rt_guest(MUTANT_NEW_STATE_OFFSET) + MUTANT_RELEASE_HEAP);
}

static void mutant_destroy_at(void *object, unsigned slot)
{
    (*(mutant_object_fn **)(*(uint8_t **)object + slot))(object);
}

static void mutant_free_to(void *heap, void *buffer)
{
    (*(mutant_heap_free_fn **)(*(uint8_t **)heap + MUTANT_HEAP_FREE_SLOT))(heap, buffer);
}

static void *mutant_owning_heap(void *buffer)
{
    return ((mutant_heap_owning_fn *)rt_guest(MUTANT_HEAP_OWNING))(buffer);
}

/* Frees to the owning heap even when the thread has a release heap. */
void bb_mutant_release_ignores_thread_heap(void *object)
{
    mutant_destroy_at(object, MUTANT_DESTROY_SLOT);
    mutant_free_to(mutant_owning_heap(object), object);
}

/* Takes the release heap before the destructor runs. */
void bb_mutant_release_before_destroying(void *object)
{
    void **slot = mutant_release_heap_slot();
    void *heap = *slot;
    *slot = 0;
    mutant_destroy_at(object, MUTANT_DESTROY_SLOT);
    mutant_free_to(heap ? heap : mutant_owning_heap(object), object);
}

/* Uses the release heap but leaves it set for the next release. */
void bb_mutant_release_keeps_thread_heap(void *object)
{
    mutant_destroy_at(object, MUTANT_DESTROY_SLOT);
    void *heap = *mutant_release_heap_slot();
    mutant_free_to(heap ? heap : mutant_owning_heap(object), object);
}

/* Calls the first slot of the table instead of the second. */
void bb_mutant_release_destroys_through_slot_0(void *object)
{
    void **slot = mutant_release_heap_slot();
    mutant_destroy_at(object, 0);
    void *heap = *slot;
    *slot = 0;
    mutant_free_to(heap ? heap : mutant_owning_heap(object), object);
}

/* erases_subtree_resetting_callable_at_0x50: wrong tree erases. */
enum { MUTANT_NODE_IS_NIL = 0x19, MUTANT_NODE_RIGHT = 0x10, MUTANT_NODE_SPACE = 0x30, MUTANT_NODE_CALLABLE = 0x50,
       MUTANT_TREE_ALLOCATOR = 0x18, MUTANT_CALLABLE_DELETE_SLOT = 0x20, MUTANT_ALLOCATOR_FREE_SLOT = 0x70 };
enum mutant_tree_fault { MUTANT_TREE_SKIPS_CALLABLES, MUTANT_TREE_ALWAYS_DEALLOCATES, MUTANT_TREE_KEEPS_POINTER,
                         MUTANT_TREE_LEFT_AFTER_FREE, MUTANT_TREE_LEFT_FIRST, MUTANT_TREE_CLEARS_FIRST,
                         MUTANT_TREE_ALLOCATOR_EARLY };

typedef void mutant_delete_fn(void *callable, _Bool deallocate);
typedef void mutant_free_fn(void *allocator, void *block);

static void mutant_tree_free_node(void *allocator, uint8_t *node)
{
    (*(mutant_free_fn **)(*(uint8_t **)allocator + MUTANT_ALLOCATOR_FREE_SLOT))(allocator, node);
}

static void mutant_tree_reset(uint8_t *node, enum mutant_tree_fault fault)
{
    uint8_t **slot = (uint8_t **)(node + MUTANT_NODE_CALLABLE);
    if (!*slot || fault == MUTANT_TREE_SKIPS_CALLABLES)
        return;
    _Bool outside = fault == MUTANT_TREE_ALWAYS_DEALLOCATES || *slot != node + MUTANT_NODE_SPACE;
    uint8_t *callable = *slot;
    if (fault == MUTANT_TREE_CLEARS_FIRST)
        *slot = 0;
    (*(mutant_delete_fn **)(*(uint8_t **)callable + MUTANT_CALLABLE_DELETE_SLOT))(callable, outside);
    if (fault != MUTANT_TREE_KEEPS_POINTER && fault != MUTANT_TREE_CLEARS_FIRST)
        *slot = 0;
}

static void mutant_tree_erase(uint8_t *tree, uint8_t *node, enum mutant_tree_fault fault)
{
    while (!node[MUTANT_NODE_IS_NIL]) {
        uint8_t *left = *(uint8_t **)node;
        if (fault == MUTANT_TREE_LEFT_FIRST) {
            mutant_tree_erase(tree, left, fault);
            left = *(uint8_t **)(node + MUTANT_NODE_RIGHT);
        } else {
            mutant_tree_erase(tree, *(uint8_t **)(node + MUTANT_NODE_RIGHT), fault);
        }
        void *early_allocator = *(void **)(tree + MUTANT_TREE_ALLOCATOR);
        mutant_tree_reset(node, fault);
        void *allocator = fault == MUTANT_TREE_ALLOCATOR_EARLY ? early_allocator : *(void **)(tree + MUTANT_TREE_ALLOCATOR);
        mutant_tree_free_node(allocator, node);
        node = fault == MUTANT_TREE_LEFT_AFTER_FREE ? *(uint8_t **)node : left;
    }
}

/* Frees the nodes without deleting their callables. */
void bb_mutant_callable_tree_skips_callables(uint8_t *tree, uint8_t *node)
{
    mutant_tree_erase(tree, node, MUTANT_TREE_SKIPS_CALLABLES);
}

/* Tells every callable to deallocate, also one in the node's own space. */
void bb_mutant_callable_tree_always_deallocates(uint8_t *tree, uint8_t *node)
{
    mutant_tree_erase(tree, node, MUTANT_TREE_ALWAYS_DEALLOCATES);
}

/* Leaves the callable pointer set after the delete. */
void bb_mutant_callable_tree_keeps_pointer(uint8_t *tree, uint8_t *node)
{
    mutant_tree_erase(tree, node, MUTANT_TREE_KEEPS_POINTER);
}

/* Reads the left child after the node is freed. */
void bb_mutant_callable_tree_reads_left_after_free(uint8_t *tree, uint8_t *node)
{
    mutant_tree_erase(tree, node, MUTANT_TREE_LEFT_AFTER_FREE);
}

/* Erases the left subtree first and goes on along the right. */
void bb_mutant_callable_tree_left_first(uint8_t *tree, uint8_t *node)
{
    mutant_tree_erase(tree, node, MUTANT_TREE_LEFT_FIRST);
}

/* Clears the callable pointer before the delete instead of after it. */
void bb_mutant_callable_tree_clears_first(uint8_t *tree, uint8_t *node)
{
    mutant_tree_erase(tree, node, MUTANT_TREE_CLEARS_FIRST);
}

/* Reads the tree's allocator before the delete instead of after it. */
void bb_mutant_callable_tree_allocator_early(uint8_t *tree, uint8_t *node)
{
    mutant_tree_erase(tree, node, MUTANT_TREE_ALLOCATOR_EARLY);
}


/* Keyed table writers (game/engine/keyed_table_writer.h). */
struct mutant_offset_writer {
    uint8_t swap_bytes;
    uint8_t unknown_0x01[0x7];
    uint8_t *base;
    uint64_t *relocations;
    uint32_t relocation_count;
};

struct mutant_keyed_table {
    uint8_t unknown_0x00[0x8];
    uint8_t *keys;
    uint8_t *values;
    int32_t key_count;
};

struct mutant_keyed_layout {
    int value_words;
    int values_per_key;
    int extra_values;
};

enum mutant_keyed_fault { MUTANT_KEYED_NONE, MUTANT_KEYED_COUNT_ONCE, MUTANT_KEYED_VALUE_COUNT_LATE,
                          MUTANT_KEYED_FLAG_ONCE, MUTANT_KEYED_NO_POINTER_SWAP, MUTANT_KEYED_RELOCATES_TARGET,
                          MUTANT_KEYED_VALUES_EARLY };

enum { MUTANT_KEYED_WORD_BYTES = 4 };

static void mutant_keyed_reverse_word(void *word)
{
    uint32_t value;
    __builtin_memcpy(&value, word, sizeof value);
    value = __builtin_bswap32(value);
    __builtin_memcpy(word, &value, sizeof value);
}

static _Bool mutant_keyed_swapping(const struct mutant_offset_writer *writer, enum mutant_keyed_fault fault,
                                   _Bool swap_at_start)
{
    return fault == MUTANT_KEYED_FLAG_ONCE ? swap_at_start : writer->swap_bytes != 0;
}

static void mutant_keyed_relocate(struct mutant_offset_writer *writer, uint8_t **field, enum mutant_keyed_fault fault,
                                  _Bool swap_at_start)
{
    uint8_t *base = writer->base;
    uint64_t recorded = (uint64_t)((uint8_t *)field - base);
    if (fault == MUTANT_KEYED_RELOCATES_TARGET)
        recorded = (uint64_t)(*field - base);
    *field = (uint8_t *)(uintptr_t)(*field - base);
    writer->relocations[writer->relocation_count++] = recorded;
    if (fault != MUTANT_KEYED_NO_POINTER_SWAP && mutant_keyed_swapping(writer, fault, swap_at_start)) {
        uint64_t value;
        __builtin_memcpy(&value, field, sizeof value);
        value = __builtin_bswap64(value);
        __builtin_memcpy(field, &value, sizeof value);
    }
}

static _Bool mutant_keyed_write(struct mutant_offset_writer *writer, struct mutant_keyed_table *table,
                                struct mutant_keyed_layout layout, enum mutant_keyed_fault fault)
{
    const _Bool swap_at_start = writer->swap_bytes != 0;
    uint8_t *const early_values = table->values;
    uint8_t *keys = table->keys;
    if (keys)
        mutant_keyed_relocate(writer, &table->keys, fault, swap_at_start);
    const int32_t first_count = table->key_count;
    for (int i = 0; i < (fault == MUTANT_KEYED_COUNT_ONCE ? first_count : table->key_count); ++i) {
        if (mutant_keyed_swapping(writer, fault, swap_at_start))
            mutant_keyed_reverse_word(keys + i * MUTANT_KEYED_WORD_BYTES);
    }
    int value_count = (int)((uint32_t)table->key_count * (uint32_t)layout.values_per_key + (uint32_t)layout.extra_values);
    uint8_t *values = fault == MUTANT_KEYED_VALUES_EARLY ? early_values : table->values;
    if (values)
        mutant_keyed_relocate(writer, &table->values, fault, swap_at_start);
    if (fault == MUTANT_KEYED_VALUE_COUNT_LATE) {
        /* Read through memory: the relocation, a uint64_t store, may have written the count. */
        int32_t late_count;
        __builtin_memcpy(&late_count, &table->key_count, sizeof late_count);
        value_count = (int)((uint32_t)late_count * (uint32_t)layout.values_per_key + (uint32_t)layout.extra_values);
    }
    for (int i = 0; i < value_count; ++i) {
        if (!mutant_keyed_swapping(writer, fault, swap_at_start))
            continue;
        for (int word = 0; word < layout.value_words; ++word)
            mutant_keyed_reverse_word(values + (i * layout.value_words + word) * MUTANT_KEYED_WORD_BYTES);
    }
    if (mutant_keyed_swapping(writer, fault, swap_at_start))
        mutant_keyed_reverse_word(&table->key_count);
    return 1;
}

static const struct mutant_keyed_layout MUTANT_KEYED_WORDS = { 1, 1, 0 };

/* Reads the key count once instead of after every key. */
_Bool bb_mutant_keyed_words_count_once(void *unused_self, struct mutant_offset_writer *writer,
                                       struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_WORDS, MUTANT_KEYED_COUNT_ONCE);
}

/* Takes the value count after relocating the values pointer. */
_Bool bb_mutant_keyed_words_value_count_late(void *unused_self, struct mutant_offset_writer *writer,
                                             struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_WORDS, MUTANT_KEYED_VALUE_COUNT_LATE);
}

/* Reads the byte-order flag once, at the start. */
_Bool bb_mutant_keyed_words_flag_once(void *unused_self, struct mutant_offset_writer *writer,
                                      struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_WORDS, MUTANT_KEYED_FLAG_ONCE);
}

/* Leaves the relocated pointers in the native byte order. */
_Bool bb_mutant_keyed_words_no_pointer_swap(void *unused_self, struct mutant_offset_writer *writer,
                                            struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_WORDS, MUTANT_KEYED_NO_POINTER_SWAP);
}

/* Records the pointer target's offset instead of the pointer's own. */
_Bool bb_mutant_keyed_words_relocates_target(void *unused_self, struct mutant_offset_writer *writer,
                                             struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_WORDS, MUTANT_KEYED_RELOCATES_TARGET);
}

static const struct mutant_keyed_layout MUTANT_KEYED_RECORDS = { 1, 1, 0 };

/* Reads the key count once instead of after every key. */
_Bool bb_mutant_keyed_records_count_once(void *unused_self, struct mutant_offset_writer *writer,
                                         struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS, MUTANT_KEYED_COUNT_ONCE);
}

/* Takes the value count after relocating the values pointer. */
_Bool bb_mutant_keyed_records_value_count_late(void *unused_self, struct mutant_offset_writer *writer,
                                               struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS, MUTANT_KEYED_VALUE_COUNT_LATE);
}

/* Reads the byte-order flag once, at the start. */
_Bool bb_mutant_keyed_records_flag_once(void *unused_self, struct mutant_offset_writer *writer,
                                        struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS, MUTANT_KEYED_FLAG_ONCE);
}

/* Leaves the relocated pointers in the native byte order. */
_Bool bb_mutant_keyed_records_no_pointer_swap(void *unused_self, struct mutant_offset_writer *writer,
                                              struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS, MUTANT_KEYED_NO_POINTER_SWAP);
}

/* Records the pointer target's offset instead of the pointer's own. */
_Bool bb_mutant_keyed_records_relocates_target(void *unused_self, struct mutant_offset_writer *writer,
                                               struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS, MUTANT_KEYED_RELOCATES_TARGET);
}

static const struct mutant_keyed_layout MUTANT_KEYED_RECORDS_X3 = { 1, 3, 0 };

/* Reads the key count once instead of after every key. */
_Bool bb_mutant_keyed_records_x3_count_once(void *unused_self, struct mutant_offset_writer *writer,
                                            struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3, MUTANT_KEYED_COUNT_ONCE);
}

/* Takes the value count after relocating the values pointer. */
_Bool bb_mutant_keyed_records_x3_value_count_late(void *unused_self, struct mutant_offset_writer *writer,
                                                  struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3, MUTANT_KEYED_VALUE_COUNT_LATE);
}

/* Reads the byte-order flag once, at the start. */
_Bool bb_mutant_keyed_records_x3_flag_once(void *unused_self, struct mutant_offset_writer *writer,
                                           struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3, MUTANT_KEYED_FLAG_ONCE);
}

/* Leaves the relocated pointers in the native byte order. */
_Bool bb_mutant_keyed_records_x3_no_pointer_swap(void *unused_self, struct mutant_offset_writer *writer,
                                                 struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3, MUTANT_KEYED_NO_POINTER_SWAP);
}

/* Records the pointer target's offset instead of the pointer's own. */
_Bool bb_mutant_keyed_records_x3_relocates_target(void *unused_self, struct mutant_offset_writer *writer,
                                                  struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3, MUTANT_KEYED_RELOCATES_TARGET);
}

static const struct mutant_keyed_layout MUTANT_KEYED_RECORDS_X3_PLUS_2 = { 1, 3, 2 };

/* Reads the key count once instead of after every key. */
_Bool bb_mutant_keyed_records_x3_plus_2_count_once(void *unused_self, struct mutant_offset_writer *writer,
                                                   struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3_PLUS_2, MUTANT_KEYED_COUNT_ONCE);
}

/* Takes the value count after relocating the values pointer. */
_Bool bb_mutant_keyed_records_x3_plus_2_value_count_late(void *unused_self, struct mutant_offset_writer *writer,
                                                         struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3_PLUS_2, MUTANT_KEYED_VALUE_COUNT_LATE);
}

/* Reads the byte-order flag once, at the start. */
_Bool bb_mutant_keyed_records_x3_plus_2_flag_once(void *unused_self, struct mutant_offset_writer *writer,
                                                  struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3_PLUS_2, MUTANT_KEYED_FLAG_ONCE);
}

/* Leaves the relocated pointers in the native byte order. */
_Bool bb_mutant_keyed_records_x3_plus_2_no_pointer_swap(void *unused_self, struct mutant_offset_writer *writer,
                                                        struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3_PLUS_2, MUTANT_KEYED_NO_POINTER_SWAP);
}

/* Records the pointer target's offset instead of the pointer's own. */
_Bool bb_mutant_keyed_records_x3_plus_2_relocates_target(void *unused_self, struct mutant_offset_writer *writer,
                                                         struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3_PLUS_2, MUTANT_KEYED_RELOCATES_TARGET);
}

static const struct mutant_keyed_layout MUTANT_KEYED_QUADS = { 4, 1, 0 };

/* Reads the key count once instead of after every key. */
_Bool bb_mutant_keyed_quads_count_once(void *unused_self, struct mutant_offset_writer *writer,
                                       struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_QUADS, MUTANT_KEYED_COUNT_ONCE);
}

/* Takes the value count after relocating the values pointer. */
_Bool bb_mutant_keyed_quads_value_count_late(void *unused_self, struct mutant_offset_writer *writer,
                                             struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_QUADS, MUTANT_KEYED_VALUE_COUNT_LATE);
}

/* Reads the byte-order flag once, at the start. */
_Bool bb_mutant_keyed_quads_flag_once(void *unused_self, struct mutant_offset_writer *writer,
                                      struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_QUADS, MUTANT_KEYED_FLAG_ONCE);
}

/* Leaves the relocated pointers in the native byte order. */
_Bool bb_mutant_keyed_quads_no_pointer_swap(void *unused_self, struct mutant_offset_writer *writer,
                                            struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_QUADS, MUTANT_KEYED_NO_POINTER_SWAP);
}

/* Records the pointer target's offset instead of the pointer's own. */
_Bool bb_mutant_keyed_quads_relocates_target(void *unused_self, struct mutant_offset_writer *writer,
                                             struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_QUADS, MUTANT_KEYED_RELOCATES_TARGET);
}

static const struct mutant_keyed_layout MUTANT_KEYED_OCTETS = { 8, 1, 0 };

/* Reads the key count once instead of after every key. */
_Bool bb_mutant_keyed_octets_count_once(void *unused_self, struct mutant_offset_writer *writer,
                                        struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_OCTETS, MUTANT_KEYED_COUNT_ONCE);
}

/* Takes the value count after relocating the values pointer. */
_Bool bb_mutant_keyed_octets_value_count_late(void *unused_self, struct mutant_offset_writer *writer,
                                              struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_OCTETS, MUTANT_KEYED_VALUE_COUNT_LATE);
}

/* Reads the byte-order flag once, at the start. */
_Bool bb_mutant_keyed_octets_flag_once(void *unused_self, struct mutant_offset_writer *writer,
                                       struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_OCTETS, MUTANT_KEYED_FLAG_ONCE);
}

/* Leaves the relocated pointers in the native byte order. */
_Bool bb_mutant_keyed_octets_no_pointer_swap(void *unused_self, struct mutant_offset_writer *writer,
                                             struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_OCTETS, MUTANT_KEYED_NO_POINTER_SWAP);
}

/* Records the pointer target's offset instead of the pointer's own. */
_Bool bb_mutant_keyed_octets_relocates_target(void *unused_self, struct mutant_offset_writer *writer,
                                              struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_OCTETS, MUTANT_KEYED_RELOCATES_TARGET);
}

/* One value per key instead of three. */
_Bool bb_mutant_keyed_records_x3_one_per_key(void *unused_self, struct mutant_offset_writer *writer,
                                             struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS, MUTANT_KEYED_NONE);
}

/* Three values per key without the two extra values. */
_Bool bb_mutant_keyed_records_x3_plus_2_no_extra(void *unused_self, struct mutant_offset_writer *writer,
                                                 struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3, MUTANT_KEYED_NONE);
}

/* Reads the values pointer before the keys loop instead of after it. */
_Bool bb_mutant_keyed_words_values_early(void *unused_self, struct mutant_offset_writer *writer,
                                         struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_WORDS, MUTANT_KEYED_VALUES_EARLY);
}

/* Reads the values pointer before the keys loop instead of after it. */
_Bool bb_mutant_keyed_records_values_early(void *unused_self, struct mutant_offset_writer *writer,
                                           struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS, MUTANT_KEYED_VALUES_EARLY);
}

/* Reads the values pointer before the keys loop instead of after it. */
_Bool bb_mutant_keyed_records_x3_values_early(void *unused_self, struct mutant_offset_writer *writer,
                                              struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3, MUTANT_KEYED_VALUES_EARLY);
}

/* Reads the values pointer before the keys loop instead of after it. */
_Bool bb_mutant_keyed_records_x3_plus_2_values_early(void *unused_self, struct mutant_offset_writer *writer,
                                                     struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_RECORDS_X3_PLUS_2, MUTANT_KEYED_VALUES_EARLY);
}

/* Reads the values pointer before the keys loop instead of after it. */
_Bool bb_mutant_keyed_quads_values_early(void *unused_self, struct mutant_offset_writer *writer,
                                         struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_QUADS, MUTANT_KEYED_VALUES_EARLY);
}

/* Reads the values pointer before the keys loop instead of after it. */
_Bool bb_mutant_keyed_octets_values_early(void *unused_self, struct mutant_offset_writer *writer,
                                          struct mutant_keyed_table *table)
{
    (void)unused_self;
    return mutant_keyed_write(writer, table, MUTANT_KEYED_OCTETS, MUTANT_KEYED_VALUES_EARLY);
}


/* Keyed table packers (game/engine/keyed_table_pool.h). */
enum { MUTANT_PACK_SLOTS = 22, MUTANT_PACK_KEY_SLOT = 5, MUTANT_PACK_SECOND_KEY_SLOT = 16,
       MUTANT_PACK_RECORD_SLOT = 11, MUTANT_PACK_RECORD_SLOT_STEP = 9, MUTANT_PACK_KEY_BYTES = 4 };

struct mutant_pack_pool {
    void *map;
    uint8_t *bases[MUTANT_PACK_SLOTS];
    uint32_t used[MUTANT_PACK_SLOTS];
};

struct mutant_pack_layout {
    uint32_t value_bytes_per_key;
    _Bool record_slots;
};

enum mutant_pack_fault { MUTANT_PACK_COUNT_ONCE, MUTANT_PACK_USED_SNAPSHOT, MUTANT_PACK_VALUES_EARLY,
                         MUTANT_PACK_WRONG_VALUE_SLOT, MUTANT_PACK_WIDE_BYTES, MUTANT_PACK_KEYED_BY_COPY,
                         MUTANT_PACK_MAP_EARLY, MUTANT_PACK_BOOLEAN_RECORD_SLOT };

typedef void (*mutant_pack_memcpy_fn)(void *, const void *, int64_t);
typedef uint8_t **(*mutant_pack_map_entry_fn)(void *, const void *const *);

static void mutant_pack_append(struct mutant_pack_pool *pool, uint32_t slot, const void *block, int64_t bytes,
                               enum mutant_pack_fault fault)
{
    const uint32_t before = pool->used[slot];
    uint8_t *destination = pool->bases[slot] + before;
    void *const early_map = pool->map;
    ((mutant_pack_memcpy_fn)rt_guest(VSP_ENGINE_MEMCPY))(destination, block, bytes);
    pool->used[slot] = fault == MUTANT_PACK_USED_SNAPSHOT ? before + (uint32_t)bytes : pool->used[slot] + (uint32_t)bytes;
    const void *key = fault == MUTANT_PACK_KEYED_BY_COPY ? (const void *)destination : block;
    void *const map = fault == MUTANT_PACK_MAP_EARLY ? early_map : pool->map;
    *((mutant_pack_map_entry_fn)rt_guest(VSP_POOL_MAP_ENTRY))(map, &key) = destination;
}

static int64_t mutant_pack_bytes(uint32_t count, uint32_t per_key, enum mutant_pack_fault fault)
{
    return fault == MUTANT_PACK_WIDE_BYTES ? (int64_t)count * per_key : (int64_t)(uint32_t)(count * per_key);
}

static _Bool mutant_pack(struct mutant_pack_pool *pool, const struct mutant_keyed_table *table, uint64_t selector,
                         struct mutant_pack_layout layout, enum mutant_pack_fault fault)
{
    const uint8_t group = (uint8_t)selector;
    const uint32_t key_slot = group ? MUTANT_PACK_SECOND_KEY_SLOT : MUTANT_PACK_KEY_SLOT;
    const uint32_t record_group = fault == MUTANT_PACK_BOOLEAN_RECORD_SLOT ? group != 0 : group;
    const uint32_t record_slot = MUTANT_PACK_RECORD_SLOT + MUTANT_PACK_RECORD_SLOT_STEP * record_group;
    _Bool records = layout.record_slots;
    if (fault == MUTANT_PACK_WRONG_VALUE_SLOT)
        records = !records;
    const uint8_t *const early_values = table->values;
    const uint8_t *keys = table->keys;
    uint32_t count = (uint32_t)table->key_count;
    if (keys) {
        mutant_pack_append(pool, key_slot, keys, mutant_pack_bytes(count, MUTANT_PACK_KEY_BYTES, fault), fault);
        if (fault != MUTANT_PACK_COUNT_ONCE)
            count = (uint32_t)table->key_count;
    }
    const uint8_t *values = fault == MUTANT_PACK_VALUES_EARLY ? early_values : table->values;
    if (values)
        mutant_pack_append(pool, records ? record_slot : key_slot, values,
                           mutant_pack_bytes(count, layout.value_bytes_per_key, fault), fault);
    return 1;
}

static const struct mutant_pack_layout MUTANT_PACK_QUADS = { 16, 1 };

/* Keeps the first count for the values instead of reading it again. */
_Bool bb_mutant_pack_quads_count_once(void *unused_self, struct mutant_pack_pool *pool,
                                      const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_COUNT_ONCE);
}

/* Moves the used size on from the value read before the copy. */
_Bool bb_mutant_pack_quads_used_snapshot(void *unused_self, struct mutant_pack_pool *pool,
                                         const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_USED_SNAPSHOT);
}

/* Reads the values pointer before the keys are recorded. */
_Bool bb_mutant_pack_quads_values_early(void *unused_self, struct mutant_pack_pool *pool,
                                        const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_VALUES_EARLY);
}

/* Copies the values to the other kind of slot. */
_Bool bb_mutant_pack_quads_wrong_value_slot(void *unused_self, struct mutant_pack_pool *pool,
                                            const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_WRONG_VALUE_SLOT);
}

/* Counts the bytes in 64 bits, so they do not wrap. */
_Bool bb_mutant_pack_quads_wide_bytes(void *unused_self, struct mutant_pack_pool *pool,
                                      const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_WIDE_BYTES);
}

/* Keys the map by the copy instead of the block. */
_Bool bb_mutant_pack_quads_keyed_by_copy(void *unused_self, struct mutant_pack_pool *pool,
                                         const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_KEYED_BY_COPY);
}

static const struct mutant_pack_layout MUTANT_PACK_RECORDS_X3 = { 12, 0 };

/* Keeps the first count for the values instead of reading it again. */
_Bool bb_mutant_pack_records_x3_count_once(void *unused_self, struct mutant_pack_pool *pool,
                                           const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_RECORDS_X3, MUTANT_PACK_COUNT_ONCE);
}

/* Moves the used size on from the value read before the copy. */
_Bool bb_mutant_pack_records_x3_used_snapshot(void *unused_self, struct mutant_pack_pool *pool,
                                              const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_RECORDS_X3, MUTANT_PACK_USED_SNAPSHOT);
}

/* Reads the values pointer before the keys are recorded. */
_Bool bb_mutant_pack_records_x3_values_early(void *unused_self, struct mutant_pack_pool *pool,
                                             const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_RECORDS_X3, MUTANT_PACK_VALUES_EARLY);
}

/* Copies the values to the other kind of slot. */
_Bool bb_mutant_pack_records_x3_wrong_value_slot(void *unused_self, struct mutant_pack_pool *pool,
                                                 const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_RECORDS_X3, MUTANT_PACK_WRONG_VALUE_SLOT);
}

/* Counts the bytes in 64 bits, so they do not wrap. */
_Bool bb_mutant_pack_records_x3_wide_bytes(void *unused_self, struct mutant_pack_pool *pool,
                                           const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_RECORDS_X3, MUTANT_PACK_WIDE_BYTES);
}

/* Keys the map by the copy instead of the block. */
_Bool bb_mutant_pack_records_x3_keyed_by_copy(void *unused_self, struct mutant_pack_pool *pool,
                                              const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_RECORDS_X3, MUTANT_PACK_KEYED_BY_COPY);
}

static const struct mutant_pack_layout MUTANT_PACK_QUADS_X3 = { 48, 1 };

/* Keeps the first count for the values instead of reading it again. */
_Bool bb_mutant_pack_quads_x3_count_once(void *unused_self, struct mutant_pack_pool *pool,
                                         const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_COUNT_ONCE);
}

/* Moves the used size on from the value read before the copy. */
_Bool bb_mutant_pack_quads_x3_used_snapshot(void *unused_self, struct mutant_pack_pool *pool,
                                            const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_USED_SNAPSHOT);
}

/* Reads the values pointer before the keys are recorded. */
_Bool bb_mutant_pack_quads_x3_values_early(void *unused_self, struct mutant_pack_pool *pool,
                                           const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_VALUES_EARLY);
}

/* Copies the values to the other kind of slot. */
_Bool bb_mutant_pack_quads_x3_wrong_value_slot(void *unused_self, struct mutant_pack_pool *pool,
                                               const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_WRONG_VALUE_SLOT);
}

/* Counts the bytes in 64 bits, so they do not wrap. */
_Bool bb_mutant_pack_quads_x3_wide_bytes(void *unused_self, struct mutant_pack_pool *pool,
                                         const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_WIDE_BYTES);
}

/* Keys the map by the copy instead of the block. */
_Bool bb_mutant_pack_quads_x3_keyed_by_copy(void *unused_self, struct mutant_pack_pool *pool,
                                            const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_KEYED_BY_COPY);
}

/* The engine list's default constructor (game/engine/constructs_list_on_default_allocator.cpp). */
#define MUTANT_LIST_DEFAULT_ALLOCATOR 0x05940670u
#define MUTANT_LIST_CREATE_ALLOCATOR 0x02fa2b10u
#define MUTANT_LIST_ACTIVE_OFFSET 0x057e4318u
#define MUTANT_LIST_JUMP_OFFSET 0x057e4320u
#define MUTANT_LIST_LONGJMP 0x02fbe978u
#define MUTANT_LIST_INVALID_HEAP_MESSAGE 0x04b37dc0u
#define MUTANT_LIST_FAILED_MESSAGE 0x04b37d80u

enum { MUTANT_LIST_INVALID_HEAP_LINE = 0x3e, MUTANT_LIST_FAILED_LINE = 0x109, MUTANT_LIST_WRONG_FAILED_LINE = 0x10a, MUTANT_LIST_VALID_FLAG = 0x20,
       MUTANT_LIST_NODE_BYTES = 0x18, MUTANT_LIST_NODE_ALIGNMENT = 8, MUTANT_LIST_WRONG_ALIGNMENT = 16,
       MUTANT_LIST_INFO_WORDS = 4 };

enum mutant_list_fault { MUTANT_LIST_SKIPS_HEAP_CHECK, MUTANT_LIST_KEEPS_GLOBAL, MUTANT_LIST_ONE_LINK,
                         MUTANT_LIST_LEAVES_SIZE, MUTANT_LIST_WRONG_ALIGNMENT_FAULT, MUTANT_LIST_ALWAYS_JUMPS,
                         MUTANT_LIST_WRONG_FAILED_LINE_FAULT, MUTANT_LIST_CHECKS_HEAP_FIRST };

struct mutant_list_allocator;
struct mutant_list_allocator_vtable {
    uint8_t unknown_0x00[0x20];
    void (*info)(uint32_t *info, struct mutant_list_allocator *allocator, int32_t unused);
    uint8_t unknown_0x28[0x30];
    void *(*allocate)(struct mutant_list_allocator *allocator, uint64_t size, uint64_t alignment);
};

struct mutant_list_allocator {
    const struct mutant_list_allocator_vtable *vtable;
};

struct mutant_list_node {
    struct mutant_list_node *next;
    struct mutant_list_node *prev;
    uint64_t value;
};

struct mutant_list {
    void *proxy;
    struct mutant_list_node *sentinel;
    uint64_t size;
    struct mutant_list_allocator *allocator;
};

typedef struct mutant_list_allocator *(*mutant_list_create_fn)(void);
typedef void (*mutant_list_fatal_fn)(const char *file, int32_t line, const char *format, ...);
typedef void (*mutant_list_longjmp_fn)(void *buffer, int32_t value);

static uint8_t *mutant_list_thread_pointer(void)
{
    uint8_t *pointer;
    __asm__ volatile("movq %%gs:0, %0" : "=r"(pointer));
    return pointer;
}

static void mutant_list_check_heap(struct mutant_list_allocator *allocator)
{
    uint32_t info[MUTANT_LIST_INFO_WORDS];
    allocator->vtable->info(info, allocator, 0);
    if ((info[0] & MUTANT_LIST_VALID_FLAG) == 0)
        ((mutant_list_fatal_fn)rt_guest(VSP_FATAL_ERROR))(0, MUTANT_LIST_INVALID_HEAP_LINE,
                                                           (const char *)rt_guest(MUTANT_LIST_INVALID_HEAP_MESSAGE));
}

static void mutant_list_construct(struct mutant_list *list, enum mutant_list_fault fault)
{
    struct mutant_list_allocator **global = (struct mutant_list_allocator **)rt_guest(MUTANT_LIST_DEFAULT_ALLOCATOR);
    struct mutant_list_allocator *allocator = *global;
    if (!allocator) {
        allocator = ((mutant_list_create_fn)rt_guest(MUTANT_LIST_CREATE_ALLOCATOR))();
        if (fault == MUTANT_LIST_CHECKS_HEAP_FIRST)
            mutant_list_check_heap(allocator);
        if (fault != MUTANT_LIST_KEEPS_GLOBAL)
            *global = allocator;
    }
    if (fault != MUTANT_LIST_SKIPS_HEAP_CHECK)
        mutant_list_check_heap(allocator);
    if (fault != MUTANT_LIST_LEAVES_SIZE)
        list->size = 0;
    list->sentinel = 0;
    list->allocator = allocator;
    const uint64_t alignment = fault == MUTANT_LIST_WRONG_ALIGNMENT_FAULT ? MUTANT_LIST_WRONG_ALIGNMENT
                                                                          : MUTANT_LIST_NODE_ALIGNMENT;
    struct mutant_list_node *node = allocator->vtable->allocate(allocator, MUTANT_LIST_NODE_BYTES, alignment);
    if (node) {
        node->next = node;
    } else {
        uint8_t *thread = mutant_list_thread_pointer();
        if (fault == MUTANT_LIST_ALWAYS_JUMPS
            || *(int32_t *)(thread + *(const int64_t *)rt_guest(MUTANT_LIST_ACTIVE_OFFSET)) != 0)
            ((mutant_list_longjmp_fn)rt_guest(MUTANT_LIST_LONGJMP))(thread + *(const int64_t *)rt_guest(MUTANT_LIST_JUMP_OFFSET), 1);
        const int32_t line = fault == MUTANT_LIST_WRONG_FAILED_LINE_FAULT ? MUTANT_LIST_WRONG_FAILED_LINE
                                                                          : MUTANT_LIST_FAILED_LINE;
        ((mutant_list_fatal_fn)rt_guest(VSP_FATAL_ERROR))(0, line, (const char *)rt_guest(MUTANT_LIST_FAILED_MESSAGE));
    }
    if (fault != MUTANT_LIST_ONE_LINK)
        node->prev = node;
    list->sentinel = node;
}

/* Builds the list without checking the heap. */
void bb_mutant_list_construct_skips_heap_check(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_SKIPS_HEAP_CHECK);
}

/* Creates the default allocator without keeping it in its global. */
void bb_mutant_list_construct_keeps_global(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_KEEPS_GLOBAL);
}

/* Links the sentinel's next pointer only. */
void bb_mutant_list_construct_one_link(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_ONE_LINK);
}

/* Leaves the size as it was. */
void bb_mutant_list_construct_leaves_size(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_LEAVES_SIZE);
}

/* Asks for the sentinel with 16-byte alignment. */
void bb_mutant_list_construct_wrong_alignment(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_WRONG_ALIGNMENT_FAULT);
}

/* Jumps to the transaction's start on a failed allocation even outside a transaction. */
void bb_mutant_list_construct_always_jumps(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_ALWAYS_JUMPS);
}

/* Reports a failed allocation with the wrong line. */
void bb_mutant_list_construct_wrong_failed_line(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_WRONG_FAILED_LINE_FAULT);
}

/* Checks a newly created allocator's heap before keeping it in its global. */
void bb_mutant_list_construct_checks_heap_first(struct mutant_list *list)
{
    mutant_list_construct(list, MUTANT_LIST_CHECKS_HEAP_FIRST);
}


/* The engine tree's default constructors (game/engine/constructs_tree_on_default_allocator.cpp), on the
   list constructor's allocator and transaction handling above. */
enum { MUTANT_TREE_CONSTRUCT_BLACK = 1, MUTANT_TREE_CONSTRUCT_RED_COLOR = 0, MUTANT_TREE_CONSTRUCT_SMALL_NODE = 0x30, MUTANT_TREE_CONSTRUCT_LARGE_NODE = 0x60 };

enum mutant_tree_construct_fault { MUTANT_TREE_CONSTRUCT_CORRECT, MUTANT_TREE_CONSTRUCT_STORES_LATE, MUTANT_TREE_CONSTRUCT_ONE_LINK, MUTANT_TREE_CONSTRUCT_NOT_NIL, MUTANT_TREE_CONSTRUCT_RED, MUTANT_TREE_CONSTRUCT_WRONG_ALIGNMENT, MUTANT_TREE_CONSTRUCT_KEEPS_GLOBAL, MUTANT_TREE_CONSTRUCT_LEAVES_SIZE, MUTANT_TREE_CONSTRUCT_SKIPS_HEAP_CHECK };

struct mutant_tree_head {
    struct mutant_tree_head *left;
    struct mutant_tree_head *parent;
    struct mutant_tree_head *right;
    uint8_t color;
    uint8_t is_nil;
};

struct mutant_tree_container {
    void *proxy;
    struct mutant_tree_head *head;
    uint64_t size;
    struct mutant_list_allocator *allocator;
};

static void mutant_tree_clear(struct mutant_tree_container *tree, struct mutant_list_allocator *allocator,
                              enum mutant_tree_construct_fault fault)
{
    if (fault != MUTANT_TREE_CONSTRUCT_LEAVES_SIZE)
        tree->size = 0;
    tree->head = 0;
    tree->allocator = allocator;
}

static void mutant_tree_construct(struct mutant_tree_container *tree, uint64_t node_bytes, enum mutant_tree_construct_fault fault)
{
    struct mutant_list_allocator **global = (struct mutant_list_allocator **)rt_guest(MUTANT_LIST_DEFAULT_ALLOCATOR);
    struct mutant_list_allocator *allocator = *global;
    if (!allocator) {
        allocator = ((mutant_list_create_fn)rt_guest(MUTANT_LIST_CREATE_ALLOCATOR))();
        if (fault != MUTANT_TREE_CONSTRUCT_KEEPS_GLOBAL)
            *global = allocator;
    }
    if (fault != MUTANT_TREE_CONSTRUCT_SKIPS_HEAP_CHECK)
        mutant_list_check_heap(allocator);
    if (fault != MUTANT_TREE_CONSTRUCT_STORES_LATE)
        mutant_tree_clear(tree, allocator, fault);
    const uint64_t alignment = fault == MUTANT_TREE_CONSTRUCT_WRONG_ALIGNMENT ? MUTANT_LIST_WRONG_ALIGNMENT
                                                                              : MUTANT_LIST_NODE_ALIGNMENT;
    struct mutant_tree_head *head = allocator->vtable->allocate(allocator, node_bytes, alignment);
    if (fault == MUTANT_TREE_CONSTRUCT_STORES_LATE)
        mutant_tree_clear(tree, allocator, fault);
    if (head) {
        head->left = head;
    } else {
        uint8_t *thread = mutant_list_thread_pointer();
        if (*(int32_t *)(thread + *(const int64_t *)rt_guest(MUTANT_LIST_ACTIVE_OFFSET)) != 0)
            ((mutant_list_longjmp_fn)rt_guest(MUTANT_LIST_LONGJMP))(thread + *(const int64_t *)rt_guest(MUTANT_LIST_JUMP_OFFSET), 1);
        ((mutant_list_fatal_fn)rt_guest(VSP_FATAL_ERROR))(0, MUTANT_LIST_FAILED_LINE,
                                                           (const char *)rt_guest(MUTANT_LIST_FAILED_MESSAGE));
    }
    head->parent = head;
    if (fault != MUTANT_TREE_CONSTRUCT_ONE_LINK)
        head->right = head;
    head->color = fault == MUTANT_TREE_CONSTRUCT_RED ? MUTANT_TREE_CONSTRUCT_RED_COLOR : MUTANT_TREE_CONSTRUCT_BLACK;
    head->is_nil = fault != MUTANT_TREE_CONSTRUCT_NOT_NIL;
    tree->head = head;
}

/* The other family's node size: each tree family's cases must catch it. */
void bb_mutant_tree_construct_node_0x30(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_CORRECT);
}

void bb_mutant_tree_construct_node_0x60(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_CORRECT);
}

/* Links the head's left and parent but not its right. */
void bb_mutant_tree_0x30_construct_one_link(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_ONE_LINK);
}

/* Links the head's left and parent but not its right. */
void bb_mutant_tree_0x60_construct_one_link(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_ONE_LINK);
}

/* Leaves the head unmarked as the nil node. */
void bb_mutant_tree_0x30_construct_not_nil(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_NOT_NIL);
}

/* Leaves the head unmarked as the nil node. */
void bb_mutant_tree_0x60_construct_not_nil(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_NOT_NIL);
}

/* Colours the head red. */
void bb_mutant_tree_0x30_construct_red(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_RED);
}

/* Colours the head red. */
void bb_mutant_tree_0x60_construct_red(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_RED);
}

/* Asks for the head with 16-byte alignment. */
void bb_mutant_tree_0x30_construct_wrong_alignment(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_WRONG_ALIGNMENT);
}

/* Asks for the head with 16-byte alignment. */
void bb_mutant_tree_0x60_construct_wrong_alignment(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_WRONG_ALIGNMENT);
}

/* Creates the default allocator without keeping it in its global. */
void bb_mutant_tree_0x30_construct_keeps_global(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_KEEPS_GLOBAL);
}

/* Creates the default allocator without keeping it in its global. */
void bb_mutant_tree_0x60_construct_keeps_global(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_KEEPS_GLOBAL);
}

/* Leaves the size as it was. */
void bb_mutant_tree_0x30_construct_leaves_size(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_LEAVES_SIZE);
}

/* Leaves the size as it was. */
void bb_mutant_tree_0x60_construct_leaves_size(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_LEAVES_SIZE);
}

/* Builds the tree without checking the heap. */
void bb_mutant_tree_0x30_construct_skips_heap_check(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_SKIPS_HEAP_CHECK);
}

/* Builds the tree without checking the heap. */
void bb_mutant_tree_0x60_construct_skips_heap_check(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_SKIPS_HEAP_CHECK);
}

/* Reads the pool's map pointer before the copy instead of after it. */
_Bool bb_mutant_pack_quads_map_early(void *unused_self, struct mutant_pack_pool *pool,
                                     const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_MAP_EARLY);
}

/* Picks record slot 11 or 20 by whether the low byte is set, not by its value. */
_Bool bb_mutant_pack_quads_boolean_record_slot(void *unused_self, struct mutant_pack_pool *pool,
                                               const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS, MUTANT_PACK_BOOLEAN_RECORD_SLOT);
}

/* Reads the pool's map pointer before the copy instead of after it. */
_Bool bb_mutant_pack_records_x3_map_early(void *unused_self, struct mutant_pack_pool *pool,
                                          const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_RECORDS_X3, MUTANT_PACK_MAP_EARLY);
}

/* Reads the pool's map pointer before the copy instead of after it. */
_Bool bb_mutant_pack_quads_x3_map_early(void *unused_self, struct mutant_pack_pool *pool,
                                        const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_MAP_EARLY);
}

/* Picks record slot 11 or 20 by whether the low byte is set, not by its value. */
_Bool bb_mutant_pack_quads_x3_boolean_record_slot(void *unused_self, struct mutant_pack_pool *pool,
                                                  const struct mutant_keyed_table *table, uint64_t selector)
{
    (void)unused_self;
    return mutant_pack(pool, table, selector, MUTANT_PACK_QUADS_X3, MUTANT_PACK_BOOLEAN_RECORD_SLOT);
}

/* The resource binder's stage binding (game/engine/binds_resource_layout_to_stage.cpp). */
enum { MUTANT_BIND_FIRST, MUTANT_BIND_SECOND, MUTANT_BIND_THIRD, MUTANT_BIND_GROUPS };
enum { MUTANT_BIND_SLOTS = 64, MUTANT_BIND_LAST_SLOTS = 58, MUTANT_BIND_LAST_INDICES = 59,
       MUTANT_BIND_STAGES = 6 };

enum mutant_bind_fault { MUTANT_BIND_SKIPS_THIRD_GROUP, MUTANT_BIND_SECOND_FROM_FIRST_INDICES,
                         MUTANT_BIND_MARKED_BIT_BELOW_63, MUTANT_BIND_NOT_DIRTY, MUTANT_BIND_KEEPS_LAYOUT_WHEN_CLEARED,
                         MUTANT_BIND_CLEAR_KEEPS_DIRTY, MUTANT_BIND_REBINDS_SAME, MUTANT_BIND_SKIPS_SECOND_MARKED_BIT,
                         MUTANT_BIND_THIRD_STOPS_AT_58, MUTANT_BIND_MARKED_BITS_FIRST };

struct mutant_resource_layout {
    uint64_t slot_masks[MUTANT_BIND_GROUPS];
    uint8_t first_indices[MUTANT_BIND_SLOTS];
    uint8_t second_indices[MUTANT_BIND_SLOTS];
    uint8_t third_indices[MUTANT_BIND_LAST_INDICES];
    uint8_t first_marked_slot;
    uint8_t second_marked_slot;
    uint8_t unknown_0xd5[3];
    const uint64_t *resources;
};

struct mutant_stage_bindings {
    uint8_t unknown_0x00[0x18];
    int64_t dirty_mask;
    const struct mutant_resource_layout *layout;
    uint8_t unknown_0x28[0x20];
    uint64_t slot_masks[MUTANT_BIND_GROUPS];
    uint64_t first_resources[MUTANT_BIND_SLOTS];
    uint64_t second_resources[MUTANT_BIND_SLOTS];
    uint64_t third_resources[MUTANT_BIND_LAST_SLOTS];
    uint64_t first_marked_bit;
    uint64_t second_marked_bit;
};

struct mutant_resource_binder {
    uint8_t unknown_0x00[0x18];
    struct mutant_stage_bindings stages[MUTANT_BIND_STAGES];
};

static void mutant_bind_group(uint64_t *out, uint64_t *mask_out, uint64_t mask, const uint8_t *indices,
                              const uint64_t *resources, uint64_t copied)
{
    *mask_out = mask;
    mask &= copied;
    while (mask) {
        const unsigned slot = (unsigned)__builtin_ctzll(mask);
        out[slot] = resources[indices[slot]];
        mask -= (uint64_t)1 << slot;
    }
}

static uint64_t mutant_bind_slot_bit(uint8_t slot, unsigned limit)
{
    return slot < limit ? (uint64_t)1 << slot : 0;
}

static void mutant_bind_marked_bits(struct mutant_stage_bindings *bindings, const struct mutant_resource_layout *layout)
{
    bindings->first_marked_bit = mutant_bind_slot_bit(layout->first_marked_slot, MUTANT_BIND_SLOTS);
    bindings->second_marked_bit = mutant_bind_slot_bit(layout->second_marked_slot, MUTANT_BIND_SLOTS);
}

static _Bool mutant_bind_layout(struct mutant_resource_binder *binder, uint32_t stage,
                                const struct mutant_resource_layout *layout, enum mutant_bind_fault fault)
{
    const uint64_t every_slot = ~(uint64_t)0;
    const uint64_t third_slots = ((uint64_t)1 << MUTANT_BIND_LAST_SLOTS) - 1;
    struct mutant_stage_bindings *bindings = &binder->stages[stage];
    if (bindings->layout == layout && fault != MUTANT_BIND_REBINDS_SAME)
        return 0;
    if (!layout) {
        for (int group = 0; group < MUTANT_BIND_GROUPS; group++)
            bindings->slot_masks[group] = 0;
        if (fault != MUTANT_BIND_CLEAR_KEEPS_DIRTY)
            bindings->dirty_mask = 0;
        if (fault == MUTANT_BIND_KEEPS_LAYOUT_WHEN_CLEARED)
            return 1;
    } else {
        mutant_bind_group(bindings->first_resources, &bindings->slot_masks[MUTANT_BIND_FIRST], layout->slot_masks[MUTANT_BIND_FIRST],
                          layout->first_indices, layout->resources, every_slot);
        mutant_bind_group(bindings->second_resources, &bindings->slot_masks[MUTANT_BIND_SECOND], layout->slot_masks[MUTANT_BIND_SECOND],
                          fault == MUTANT_BIND_SECOND_FROM_FIRST_INDICES ? layout->first_indices
                                                                         : layout->second_indices,
                          layout->resources, every_slot);
        if (fault == MUTANT_BIND_MARKED_BITS_FIRST)
            mutant_bind_marked_bits(bindings, layout);
        if (fault != MUTANT_BIND_SKIPS_THIRD_GROUP)
            mutant_bind_group(bindings->third_resources, &bindings->slot_masks[MUTANT_BIND_THIRD], layout->slot_masks[MUTANT_BIND_THIRD],
                              layout->third_indices, layout->resources,
                              fault == MUTANT_BIND_THIRD_STOPS_AT_58 ? third_slots : every_slot);
        if (fault != MUTANT_BIND_NOT_DIRTY)
            bindings->dirty_mask = -1;
        if (fault != MUTANT_BIND_MARKED_BITS_FIRST) {
            bindings->first_marked_bit = mutant_bind_slot_bit(layout->first_marked_slot,
                                                              fault == MUTANT_BIND_MARKED_BIT_BELOW_63 ? MUTANT_BIND_SLOTS - 1
                                                                                                       : MUTANT_BIND_SLOTS);
            if (fault != MUTANT_BIND_SKIPS_SECOND_MARKED_BIT)
                bindings->second_marked_bit = mutant_bind_slot_bit(layout->second_marked_slot, MUTANT_BIND_SLOTS);
        }
    }
    bindings->layout = layout;
    return 1;
}

/* Leaves the third group's mask and resources as they were. */
_Bool bb_mutant_bind_layout_skips_third_group(struct mutant_resource_binder *binder, uint32_t stage,
                                              const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_SKIPS_THIRD_GROUP);
}

/* Looks the second group's resources up through the first group's indices. */
_Bool bb_mutant_bind_layout_second_from_first_indices(struct mutant_resource_binder *binder, uint32_t stage,
                                                      const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_SECOND_FROM_FIRST_INDICES);
}

/* Gives the first marked slot no bit from 63 up. */
_Bool bb_mutant_bind_layout_marked_bit_below_63(struct mutant_resource_binder *binder, uint32_t stage,
                                                const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_MARKED_BIT_BELOW_63);
}

/* Binds without marking the slots dirty. */
_Bool bb_mutant_bind_layout_not_dirty(struct mutant_resource_binder *binder, uint32_t stage,
                                      const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_NOT_DIRTY);
}

/* Clears the masks but keeps the old layout. */
_Bool bb_mutant_bind_layout_keeps_layout_when_cleared(struct mutant_resource_binder *binder, uint32_t stage,
                                                      const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_KEEPS_LAYOUT_WHEN_CLEARED);
}

/* Clears the masks but leaves the dirty mask. */
_Bool bb_mutant_bind_layout_clear_keeps_dirty(struct mutant_resource_binder *binder, uint32_t stage,
                                              const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_CLEAR_KEEPS_DIRTY);
}

/* Binds the layout again when the stage already has it. */
_Bool bb_mutant_bind_layout_rebinds_same(struct mutant_resource_binder *binder, uint32_t stage,
                                         const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_REBINDS_SAME);
}

/* Leaves the second marked slot's bit as it was. */
_Bool bb_mutant_bind_layout_skips_second_marked_bit(struct mutant_resource_binder *binder, uint32_t stage,
                                                    const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_SKIPS_SECOND_MARKED_BIT);
}

/* Copies only the third group's first 58 slots (the mask is still stored whole). */
_Bool bb_mutant_bind_layout_third_stops_at_58(struct mutant_resource_binder *binder, uint32_t stage,
                                              const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_THIRD_STOPS_AT_58);
}

/* Stores the marked bits before the third group's copy. */
_Bool bb_mutant_bind_layout_marked_bits_first(struct mutant_resource_binder *binder, uint32_t stage,
                                              const struct mutant_resource_layout *layout)
{
    return mutant_bind_layout(binder, stage, layout, MUTANT_BIND_MARKED_BITS_FIRST);
}

/* Clears the tree and stores the allocator only after the head is allocated. */
void bb_mutant_tree_0x30_construct_stores_late(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_SMALL_NODE, MUTANT_TREE_CONSTRUCT_STORES_LATE);
}

/* Clears the tree and stores the allocator only after the head is allocated. */
void bb_mutant_tree_0x60_construct_stores_late(struct mutant_tree_container *tree)
{
    mutant_tree_construct(tree, MUTANT_TREE_CONSTRUCT_LARGE_NODE, MUTANT_TREE_CONSTRUCT_STORES_LATE);
}

/* The step counters of the eight-step machines (game/engine/counts_step_of_8_step_machine.cpp), on the
   list constructor's default heap helpers above. */
#define MUTANT_STEP8_WIDE_FORMAT 0x02a295d0u
#define MUTANT_STEP8_DEBUG_MESSAGE 0x01385b10u
#define MUTANT_STEP8_MESSAGE_FORMAT 0x04dc0d20u

enum { MUTANT_STEP8_STEPS = 8, MUTANT_STEP8_WRONG_STEPS = 9, MUTANT_STEP8_MESSAGE_ID = 0x59682f01,
       MUTANT_STEP8_INLINE_CAPACITY = 8 };

enum mutant_step8_fault { MUTANT_STEP8_LIMIT_9, MUTANT_STEP8_SIGNED_STEP, MUTANT_STEP8_COUNTS_WHEN_QUIET,
                          MUTANT_STEP8_SKIPS_HEAP_CHECK, MUTANT_STEP8_KEEPS_TEXT, MUTANT_STEP8_FREES_WITH_DEFAULT_HEAP,
                          MUTANT_STEP8_NO_FAULT };

struct mutant_step8_heap;
struct mutant_step8_heap_vtable {
    uint8_t unknown_0x00[0x70];
    void (*free)(struct mutant_step8_heap *heap, void *block);
};
struct mutant_step8_heap {
    const struct mutant_step8_heap_vtable *vtable;
};

struct mutant_step8_string {
    uint64_t unknown_0x00;
    union {
        uint16_t inline_text[MUTANT_STEP8_INLINE_CAPACITY];
        uint16_t *heap_text;
    } text;
    uint64_t size;
    uint64_t capacity;
    struct mutant_step8_heap *heap;
    uint8_t owns;
};

struct mutant_step_machine {
    uint8_t unknown_0x00[0x58];
    uint32_t step;
    uint32_t steps_counted;
};

typedef void (*mutant_step8_format_fn)(struct mutant_step8_string *out, const uint16_t *format, ...);
typedef void (*mutant_step8_message_fn)(uint32_t id, const uint16_t *format, ...);

static void mutant_step8_report(enum mutant_step8_fault fault)
{
    struct mutant_list_allocator **global = (struct mutant_list_allocator **)rt_guest(MUTANT_LIST_DEFAULT_ALLOCATOR);
    if (!*global)
        *global = ((mutant_list_create_fn)rt_guest(MUTANT_LIST_CREATE_ALLOCATOR))();
    struct mutant_list_allocator *allocator = *global;
    if (fault != MUTANT_STEP8_SKIPS_HEAP_CHECK)
        mutant_list_check_heap(allocator);
    struct mutant_step8_string message;
    message.unknown_0x00 = 0;
    message.heap = (struct mutant_step8_heap *)allocator;
    message.capacity = MUTANT_STEP8_INLINE_CAPACITY - 1;
    message.size = 0;
    message.text.inline_text[0] = 0;
    message.owns = 1;
    ((mutant_step8_format_fn)rt_guest(MUTANT_STEP8_WIDE_FORMAT))(&message,
                                                                 (const uint16_t *)rt_guest(MUTANT_STEP8_MESSAGE_FORMAT));
    const _Bool on_heap = message.capacity >= MUTANT_STEP8_INLINE_CAPACITY;
    ((mutant_step8_message_fn)rt_guest(MUTANT_STEP8_DEBUG_MESSAGE))(
        MUTANT_STEP8_MESSAGE_ID, on_heap ? message.text.heap_text : message.text.inline_text);
    if (on_heap && fault != MUTANT_STEP8_KEEPS_TEXT) {
        struct mutant_step8_heap *heap = fault == MUTANT_STEP8_FREES_WITH_DEFAULT_HEAP
                                             ? (struct mutant_step8_heap *)allocator : message.heap;
        heap->vtable->free(heap, message.text.heap_text);
    }
}

static void mutant_step8_count(struct mutant_step_machine *machine, enum mutant_step8_fault fault)
{
    _Bool quiet;
    if (fault == MUTANT_STEP8_LIMIT_9)
        quiet = machine->step + 1 < MUTANT_STEP8_WRONG_STEPS;
    else if (fault == MUTANT_STEP8_SIGNED_STEP)
        quiet = (int32_t)machine->step + 1 < MUTANT_STEP8_STEPS;
    else
        quiet = machine->step + 1 < MUTANT_STEP8_STEPS;
    if (fault != MUTANT_STEP8_COUNTS_WHEN_QUIET || quiet)
        ++machine->steps_counted;
    if (!quiet)
        mutant_step8_report(fault);
}

/* Takes nine steps as the limit. */
void bb_mutant_step8_limit_9(struct mutant_step_machine *machine)
{
    mutant_step8_count(machine, MUTANT_STEP8_LIMIT_9);
}

/* Compares the step after the current one as signed. */
void bb_mutant_step8_signed_step(struct mutant_step_machine *machine)
{
    mutant_step8_count(machine, MUTANT_STEP8_SIGNED_STEP);
}

/* Counts the step only when it does not report. */
void bb_mutant_step8_counts_when_quiet(struct mutant_step_machine *machine)
{
    mutant_step8_count(machine, MUTANT_STEP8_COUNTS_WHEN_QUIET);
}

/* Builds the message without checking the heap. */
void bb_mutant_step8_skips_heap_check(struct mutant_step_machine *machine)
{
    mutant_step8_count(machine, MUTANT_STEP8_SKIPS_HEAP_CHECK);
}

/* Leaves a heap text unfreed. */
void bb_mutant_step8_keeps_text(struct mutant_step_machine *machine)
{
    mutant_step8_count(machine, MUTANT_STEP8_KEEPS_TEXT);
}

/* Frees the text with the default heap instead of the string's own allocator. */
void bb_mutant_step8_frees_with_default_heap(struct mutant_step_machine *machine)
{
    mutant_step8_count(machine, MUTANT_STEP8_FREES_WITH_DEFAULT_HEAP);
}

/* The fixed-callable factories (game/engine/makes_ref_object_from_fixed_callable.cpp). */
#define MUTANT_FIXED_CALLABLE_VTABLE 0x05745d50u
#define MUTANT_FIXED_CALLABLE_MAKE 0x01d5db60u

enum { MUTANT_FIXED_CALLABLE_SPACE = 0x20, MUTANT_FIXED_CALLABLE_MODE = 2, MUTANT_FIXED_CALLABLE_WRONG_MODE = 1,
       MUTANT_FIXED_CALLABLE_UNREF_LINE = 0x3e };

enum mutant_fixed_callable_fault { MUTANT_FIXED_CALLABLE_KEEPS_CALLABLE, MUTANT_FIXED_CALLABLE_HEAP_NOT_DEALLOCATED,
                                   MUTANT_FIXED_CALLABLE_NO_REFERENCE_TAKEN, MUTANT_FIXED_CALLABLE_NO_REFERENCE_DROPPED,
                                   MUTANT_FIXED_CALLABLE_MODE_1, MUTANT_FIXED_CALLABLE_DESTROYS_AT_ZERO,
                                   MUTANT_FIXED_CALLABLE_NOT_CONNECTED, MUTANT_FIXED_CALLABLE_DESTROYS_CALLABLE_LATE };

struct mutant_callable_impl;
struct mutant_callable_impl_vtable {
    uint8_t unknown_0x00[0x20];
    void (*delete_this)(struct mutant_callable_impl *impl, _Bool deallocate);
};
struct mutant_callable_impl {
    const struct mutant_callable_impl_vtable *vtable;
};
struct mutant_callable {
    union {
        uint8_t space[MUTANT_FIXED_CALLABLE_SPACE];
        struct mutant_callable_impl inline_impl;
    } storage;
    struct mutant_callable_impl *impl;
};

struct mutant_ref_object;
struct mutant_ref_object_vtable {
    void (*destroy)(struct mutant_ref_object *object);
};
struct mutant_ref_object {
    const struct mutant_ref_object_vtable *vtable;
    int32_t references;
};

typedef void (*mutant_fixed_callable_make_fn)(struct mutant_ref_object **out, struct mutant_callable *callable, int32_t mode);
typedef void (*mutant_fixed_callable_fatal_fn)(const char *file, int32_t line, const char *format, ...);

static void mutant_fixed_callable_destroy(struct mutant_callable *callable, enum mutant_fixed_callable_fault fault)
{
    if (callable->impl && fault != MUTANT_FIXED_CALLABLE_KEEPS_CALLABLE) {
        const _Bool on_heap = (void *)callable->impl != (void *)callable->storage.space;
        callable->impl->vtable->delete_this(callable->impl, on_heap && fault != MUTANT_FIXED_CALLABLE_HEAP_NOT_DEALLOCATED);
        callable->impl = 0;
    }
}

static struct mutant_ref_object **mutant_fixed_callable(struct mutant_ref_object **out,
                                                        enum mutant_fixed_callable_fault fault)
{
    struct mutant_callable callable;
    callable.storage.inline_impl.vtable = (const struct mutant_callable_impl_vtable *)rt_guest(MUTANT_FIXED_CALLABLE_VTABLE);
    callable.impl = fault == MUTANT_FIXED_CALLABLE_NOT_CONNECTED ? 0 : &callable.storage.inline_impl;
    struct mutant_ref_object *made;
    ((mutant_fixed_callable_make_fn)rt_guest(MUTANT_FIXED_CALLABLE_MAKE))(
        &made, &callable, fault == MUTANT_FIXED_CALLABLE_MODE_1 ? MUTANT_FIXED_CALLABLE_WRONG_MODE : MUTANT_FIXED_CALLABLE_MODE);
    if (fault != MUTANT_FIXED_CALLABLE_DESTROYS_CALLABLE_LATE)
        mutant_fixed_callable_destroy(&callable, fault);
    *out = made;
    if (made) {
        if (fault != MUTANT_FIXED_CALLABLE_NO_REFERENCE_TAKEN)
            __atomic_fetch_add(&made->references, 1, __ATOMIC_SEQ_CST);
        if (fault != MUTANT_FIXED_CALLABLE_NO_REFERENCE_DROPPED) {
            const int32_t before = __atomic_fetch_sub(&made->references, 1, __ATOMIC_SEQ_CST);
            const int32_t last = fault == MUTANT_FIXED_CALLABLE_DESTROYS_AT_ZERO ? 0 : 1;
            if (before == last)
                made->vtable->destroy(made);
            else if (before <= 0)
                ((mutant_fixed_callable_fatal_fn)rt_guest(VSP_FATAL_ERROR))(0, MUTANT_FIXED_CALLABLE_UNREF_LINE,
                                                                            (const char *)rt_guest(VSP_INVALID_UNREF_MESSAGE));
        }
    }
    if (fault == MUTANT_FIXED_CALLABLE_DESTROYS_CALLABLE_LATE)
        mutant_fixed_callable_destroy(&callable, fault);
    return out;
}

/* Leaves the callable undestroyed. */
struct mutant_ref_object **bb_mutant_fixed_callable_keeps_callable(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_KEEPS_CALLABLE);
}

/* Destroys a callable on the heap without deallocating it. */
struct mutant_ref_object **bb_mutant_fixed_callable_heap_not_deallocated(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_HEAP_NOT_DEALLOCATED);
}

/* Copies the result out without taking a reference. */
struct mutant_ref_object **bb_mutant_fixed_callable_no_reference_taken(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_NO_REFERENCE_TAKEN);
}

/* Keeps the temporary's reference. */
struct mutant_ref_object **bb_mutant_fixed_callable_no_reference_dropped(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_NO_REFERENCE_DROPPED);
}

/* Passes mode 1 to the maker. */
struct mutant_ref_object **bb_mutant_fixed_callable_mode_1(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_MODE_1);
}

/* Destroys the object when the count was 0 before the drop instead of 1. */
struct mutant_ref_object **bb_mutant_fixed_callable_destroys_at_zero(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_DESTROYS_AT_ZERO);
}

/* Never points the callable at its implementation. */
struct mutant_ref_object **bb_mutant_fixed_callable_not_connected(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_NOT_CONNECTED);
}

/* Destroys the callable after the result's references are settled. */
struct mutant_ref_object **bb_mutant_fixed_callable_destroys_callable_late(struct mutant_ref_object **out)
{
    return mutant_fixed_callable(out, MUTANT_FIXED_CALLABLE_DESTROYS_CALLABLE_LATE);
}

/* The greatest and least vectors of a vector array (game/engine/vector_array_bound_families.cpp). */
enum { MUTANT_BOUND_KIND_SLOT_QUERY = 0, MUTANT_BOUND_STORED_KIND = 6, MUTANT_BOUND_KIND_VARIANT = 1,
       MUTANT_BOUND_PER_ENTRY = 3, MUTANT_BOUND_ALL_LANES = 0xf, MUTANT_BOUND_XYZ_LANES = 0x7 };

enum mutant_bound_fault { MUTANT_BOUND_ANY_LANE, MUTANT_BOUND_OR_EQUAL, MUTANT_BOUND_IGNORES_STORED,
                          MUTANT_BOUND_OTHER_STORED, MUTANT_BOUND_KIND_6_ONLY, MUTANT_BOUND_SKIPS_LAST,
                          MUTANT_BOUND_THREE_LANES, MUTANT_BOUND_UNORDERED_REPLACES, MUTANT_BOUND_AGAINST_FIRST };

struct mutant_bound_object;
struct mutant_bound_object_vtable {
    uint8_t unknown_0x00[0x88];
    int32_t (*kind)(struct mutant_bound_object *object, int32_t query);
};
struct mutant_bound_object {
    const struct mutant_bound_object_vtable *vtable;
    uint8_t unknown_0x08[0x8];
    const __m128 *vectors;
    int32_t count;
};

/* Whether `candidate` replaces `current`: below it (least) or above it (greatest) in all lanes. */
static _Bool mutant_bound_replaces(__m128 current, __m128 candidate, _Bool greatest, enum mutant_bound_fault fault)
{
    const __m128 low = greatest ? current : candidate, high = greatest ? candidate : current;
    __m128 below = _mm_cmplt_ps(low, high);
    if (fault == MUTANT_BOUND_OR_EQUAL)
        below = _mm_cmple_ps(low, high);
    else if (fault == MUTANT_BOUND_UNORDERED_REPLACES)
        below = _mm_cmpnle_ps(high, low);
    const int mask = _mm_movemask_ps(below);
    if (fault == MUTANT_BOUND_ANY_LANE)
        return mask != 0;
    if (fault == MUTANT_BOUND_THREE_LANES)
        return (mask & MUTANT_BOUND_XYZ_LANES) == MUTANT_BOUND_XYZ_LANES;
    return mask == MUTANT_BOUND_ALL_LANES;
}

static __m128 mutant_bound(struct mutant_bound_object *object, _Bool greatest, enum mutant_bound_fault fault)
{
    const uint32_t kind = (uint32_t)object->vtable->kind(object, MUTANT_BOUND_KIND_SLOT_QUERY);
    const _Bool stored = fault == MUTANT_BOUND_KIND_6_ONLY ? kind == MUTANT_BOUND_STORED_KIND
                                                           : (kind & ~(uint32_t)MUTANT_BOUND_KIND_VARIANT) == MUTANT_BOUND_STORED_KIND;
    if (stored && fault != MUTANT_BOUND_IGNORES_STORED) {
        const _Bool upper = greatest != (fault == MUTANT_BOUND_OTHER_STORED);
        return object->vectors[MUTANT_BOUND_PER_ENTRY * object->count + (upper ? 1 : 0)];
    }
    __m128 current = object->vectors[0];
    const int32_t last = fault == MUTANT_BOUND_SKIPS_LAST ? object->count - 1 : object->count;
    for (int32_t i = 1; i < last; ++i)
        if (mutant_bound_replaces(fault == MUTANT_BOUND_AGAINST_FIRST ? object->vectors[0] : current, object->vectors[i],
                                  greatest, fault))
            current = object->vectors[i];
    return current;
}

/* Takes a vector beyond the current one in any lane. */
__m128 bb_mutant_greatest_vector_any_lane(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_ANY_LANE);
}

/* Takes a vector beyond or equal in all lanes. */
__m128 bb_mutant_greatest_vector_or_equal(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_OR_EQUAL);
}

/* Scans even when the object stores its bounds. */
__m128 bb_mutant_greatest_vector_ignores_stored(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_IGNORES_STORED);
}

/* Returns the other stored bound. */
__m128 bb_mutant_greatest_vector_other_stored(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_OTHER_STORED);
}

/* Takes only kind 6 as storing its bounds. */
__m128 bb_mutant_greatest_vector_kind_6_only(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_KIND_6_ONLY);
}

/* Leaves the last vector out of the scan. */
__m128 bb_mutant_greatest_vector_skips_last(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_SKIPS_LAST);
}

/* Takes a vector beyond the current one in any lane. */
__m128 bb_mutant_least_vector_any_lane(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_ANY_LANE);
}

/* Takes a vector beyond or equal in all lanes. */
__m128 bb_mutant_least_vector_or_equal(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_OR_EQUAL);
}

/* Scans even when the object stores its bounds. */
__m128 bb_mutant_least_vector_ignores_stored(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_IGNORES_STORED);
}

/* Returns the other stored bound. */
__m128 bb_mutant_least_vector_other_stored(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_OTHER_STORED);
}

/* Takes only kind 6 as storing its bounds. */
__m128 bb_mutant_least_vector_kind_6_only(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_KIND_6_ONLY);
}

/* Leaves the last vector out of the scan. */
__m128 bb_mutant_least_vector_skips_last(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_SKIPS_LAST);
}

/* Compares only the x, y and z lanes. */
__m128 bb_mutant_greatest_vector_three_lanes(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_THREE_LANES);
}

/* Lets an unordered (NaN) lane count as beyond. */
__m128 bb_mutant_greatest_vector_unordered_replaces(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_UNORDERED_REPLACES);
}

/* Compares each vector with the first instead of the current one. */
__m128 bb_mutant_greatest_vector_against_first(struct mutant_bound_object *object)
{
    return mutant_bound(object, 1, MUTANT_BOUND_AGAINST_FIRST);
}

/* Compares only the x, y and z lanes. */
__m128 bb_mutant_least_vector_three_lanes(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_THREE_LANES);
}

/* Lets an unordered (NaN) lane count as beyond. */
__m128 bb_mutant_least_vector_unordered_replaces(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_UNORDERED_REPLACES);
}

/* Compares each vector with the first instead of the current one. */
__m128 bb_mutant_least_vector_against_first(struct mutant_bound_object *object)
{
    return mutant_bound(object, 0, MUTANT_BOUND_AGAINST_FIRST);
}

/* constructs_array_on_heap_from_0x010886c0 and constructs_array_on_given_heap
   (constructs_array_on_heap.cpp). */
#define MUTANT_ARRAY_HEAP_GETTER 0x010886c0u

enum mutant_heap_array_fault {
    MUTANT_ARRAY_SKIPS_HEAP_CHECK,
    MUTANT_ARRAY_CLEARS_BEFORE_CHECK,
    MUTANT_ARRAY_KEEPS_CAPACITY,
    MUTANT_ARRAY_KEEPS_BEGIN,
    MUTANT_ARRAY_CLEARS_FIRST_WORD,
    MUTANT_ARRAY_NO_ALLOCATOR,
    MUTANT_ARRAY_NO_FAULT,
};

struct mutant_heap_array {
    uint64_t unknown_0x00;
    void *begin;
    void *end;
    void *capacity_end;
    struct mutant_list_allocator *allocator;
};

typedef struct mutant_list_allocator *(*mutant_heap_array_heap_fn)(void);

static void mutant_heap_array_construct(struct mutant_heap_array *array, struct mutant_list_allocator *heap,
                                   enum mutant_heap_array_fault fault)
{
    if (fault == MUTANT_ARRAY_CLEARS_BEFORE_CHECK)
        array->end = 0;
    if (fault != MUTANT_ARRAY_SKIPS_HEAP_CHECK)
        mutant_list_check_heap(heap);
    if (fault != MUTANT_ARRAY_KEEPS_CAPACITY)
        array->capacity_end = 0;
    array->end = 0;
    if (fault != MUTANT_ARRAY_KEEPS_BEGIN)
        array->begin = 0;
    if (fault == MUTANT_ARRAY_CLEARS_FIRST_WORD)
        array->unknown_0x00 = 0;
    array->allocator = fault == MUTANT_ARRAY_NO_ALLOCATOR ? 0 : heap;
}

static struct mutant_list_allocator *mutant_heap_array_getter_heap(void)
{
    return ((mutant_heap_array_heap_fn)rt_guest(MUTANT_ARRAY_HEAP_GETTER))();
}

/* Builds the array on the getter's heap without checking it. */
void bb_mutant_heap_array_from_getter_skips_heap_check(struct mutant_heap_array *array)
{
    mutant_heap_array_construct(array, mutant_heap_array_getter_heap(), MUTANT_ARRAY_SKIPS_HEAP_CHECK);
}

/* Clears the end before the heap check. */
void bb_mutant_heap_array_from_getter_clears_before_check(struct mutant_heap_array *array)
{
    mutant_heap_array_construct(array, mutant_heap_array_getter_heap(), MUTANT_ARRAY_CLEARS_BEFORE_CHECK);
}

/* Leaves the capacity end as it was. */
void bb_mutant_heap_array_from_getter_keeps_capacity(struct mutant_heap_array *array)
{
    mutant_heap_array_construct(array, mutant_heap_array_getter_heap(), MUTANT_ARRAY_KEEPS_CAPACITY);
}

/* Leaves the begin as it was. */
void bb_mutant_heap_array_from_getter_keeps_begin(struct mutant_heap_array *array)
{
    mutant_heap_array_construct(array, mutant_heap_array_getter_heap(), MUTANT_ARRAY_KEEPS_BEGIN);
}

/* Clears the first word too. */
void bb_mutant_heap_array_from_getter_clears_first_word(struct mutant_heap_array *array)
{
    mutant_heap_array_construct(array, mutant_heap_array_getter_heap(), MUTANT_ARRAY_CLEARS_FIRST_WORD);
}

/* Keeps no allocator. */
void bb_mutant_heap_array_from_getter_no_allocator(struct mutant_heap_array *array)
{
    mutant_heap_array_construct(array, mutant_heap_array_getter_heap(), MUTANT_ARRAY_NO_ALLOCATOR);
}

/* Builds the array on the heap in the second argument register instead of the getter's. */
void bb_mutant_heap_array_from_getter_uses_argument(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    mutant_heap_array_construct(array, heap, MUTANT_ARRAY_NO_FAULT);
}

/* Builds the array on the given heap without checking it. */
void bb_mutant_heap_array_given_skips_heap_check(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    mutant_heap_array_construct(array, heap, MUTANT_ARRAY_SKIPS_HEAP_CHECK);
}

/* Clears the end before the heap check. */
void bb_mutant_heap_array_given_clears_before_check(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    mutant_heap_array_construct(array, heap, MUTANT_ARRAY_CLEARS_BEFORE_CHECK);
}

/* Leaves the capacity end as it was. */
void bb_mutant_heap_array_given_keeps_capacity(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    mutant_heap_array_construct(array, heap, MUTANT_ARRAY_KEEPS_CAPACITY);
}

/* Leaves the begin as it was. */
void bb_mutant_heap_array_given_keeps_begin(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    mutant_heap_array_construct(array, heap, MUTANT_ARRAY_KEEPS_BEGIN);
}

/* Clears the first word too. */
void bb_mutant_heap_array_given_clears_first_word(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    mutant_heap_array_construct(array, heap, MUTANT_ARRAY_CLEARS_FIRST_WORD);
}

/* Keeps no allocator. */
void bb_mutant_heap_array_given_no_allocator(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    mutant_heap_array_construct(array, heap, MUTANT_ARRAY_NO_ALLOCATOR);
}

/* Builds the array on the getter's heap instead of the one it is given. */
void bb_mutant_heap_array_given_uses_getter(struct mutant_heap_array *array, struct mutant_list_allocator *heap)
{
    (void)heap;
    mutant_heap_array_construct(array, mutant_heap_array_getter_heap(), MUTANT_ARRAY_NO_FAULT);
}

/* clears_array_of_shared_text_entries (clears_array_of_shared_text_entries.cpp). */
#define MUTANT_SHARED_TEXT_HEAP 0x05940e10u
#define MUTANT_SHARED_TEXT_INLINE_CAPACITY 8u
#define MUTANT_SHARED_TEXT_SLOTS_BEFORE_FREE 14   /* free is slot 0x70 */

enum mutant_shared_text_fault {
    MUTANT_SHARED_TEXT_KEEPS_SECOND_WORD,
    MUTANT_SHARED_TEXT_KEEPS_POINTER,
    MUTANT_SHARED_TEXT_KEEPS_END,
    MUTANT_SHARED_TEXT_FREES_INLINE_TEXT,
    MUTANT_SHARED_TEXT_FREES_AT_TWO,
    MUTANT_SHARED_TEXT_SKIPS_LAST,
    MUTANT_SHARED_TEXT_LEAVES_TEXT_CAPACITY,
    MUTANT_SHARED_TEXT_FREES_TO_STRING_ALLOCATOR,
    MUTANT_SHARED_TEXT_KEEPS_DROPPED_POINTER,
    MUTANT_SHARED_TEXT_SIXTEEN_BIT_COUNT,
    MUTANT_SHARED_TEXT_READS_HEAP_LATE,
    MUTANT_SHARED_TEXT_READS_END_EACH_PASS,
    MUTANT_SHARED_TEXT_KEEPS_FIRST_BEGIN,
    MUTANT_SHARED_TEXT_RESETS_AFTER_FREE,
    MUTANT_SHARED_TEXT_CLEARS_POINTER_FIRST,
    MUTANT_SHARED_TEXT_CLEARS_SECOND_WORD_LATE,
    MUTANT_SHARED_TEXT_SIGNED_CAPACITY,
};

struct mutant_shared_text_allocator;
struct mutant_shared_text_allocator_vtable {
    void *unused[MUTANT_SHARED_TEXT_SLOTS_BEFORE_FREE];
    void (*free)(struct mutant_shared_text_allocator *allocator, void *data);
};

struct mutant_shared_text_allocator {
    const struct mutant_shared_text_allocator_vtable *vtable;
};

struct mutant_shared_text {
    uint64_t unknown_0x00;
    union {
        uint16_t inline_text[MUTANT_SHARED_TEXT_INLINE_CAPACITY];
        void *heap;
    };
    uint64_t size;
    uint64_t capacity;
    struct mutant_shared_text_allocator *allocator;
    uint64_t owns;
    uint32_t references;
};

struct mutant_shared_text_entry {
    struct mutant_shared_text *text;
    uint64_t unknown_0x08;
    uint64_t unknown_0x10;
};

struct mutant_shared_text_owner {
    uint8_t unknown_0x00[0x18];
    struct mutant_shared_text_entry *begin;
    struct mutant_shared_text_entry *end;
};

static int mutant_shared_text_drop(struct mutant_shared_text *text, enum mutant_shared_text_fault fault)
{
    if (fault == MUTANT_SHARED_TEXT_SIXTEEN_BIT_COUNT) {
        uint16_t *low = (uint16_t *)&text->references;
        return --*low == 0;
    }
    --text->references;
    return fault == MUTANT_SHARED_TEXT_FREES_AT_TWO ? text->references <= 1 : text->references == 0;
}

static struct mutant_shared_text_allocator *mutant_shared_text_heap(void)
{
    return *(struct mutant_shared_text_allocator **)rt_guest(MUTANT_SHARED_TEXT_HEAP);
}

static void mutant_shared_text_reset(struct mutant_shared_text *text, enum mutant_shared_text_fault fault)
{
    if (fault != MUTANT_SHARED_TEXT_LEAVES_TEXT_CAPACITY)
        text->capacity = MUTANT_SHARED_TEXT_INLINE_CAPACITY - 1;
    text->size = 0;
    text->inline_text[0] = 0;
}

static void mutant_shared_text_destroy(struct mutant_shared_text *text, enum mutant_shared_text_fault fault)
{
    struct mutant_shared_text_allocator *heap = mutant_shared_text_heap();
    int heap_text = fault == MUTANT_SHARED_TEXT_SIGNED_CAPACITY
                        ? (int64_t)text->capacity >= (int64_t)MUTANT_SHARED_TEXT_INLINE_CAPACITY
                        : text->capacity >= MUTANT_SHARED_TEXT_INLINE_CAPACITY;
    if (heap_text || fault == MUTANT_SHARED_TEXT_FREES_INLINE_TEXT)
        text->allocator->vtable->free(text->allocator, text->heap);
    if (fault == MUTANT_SHARED_TEXT_READS_HEAP_LATE)
        heap = mutant_shared_text_heap();
    if (fault != MUTANT_SHARED_TEXT_RESETS_AFTER_FREE)
        mutant_shared_text_reset(text, fault);
    if (fault == MUTANT_SHARED_TEXT_FREES_TO_STRING_ALLOCATOR)
        heap = text->allocator;
    heap->vtable->free(heap, text);
    if (fault == MUTANT_SHARED_TEXT_RESETS_AFTER_FREE)
        mutant_shared_text_reset(text, fault);
}

static void mutant_shared_text_clear(struct mutant_shared_text_owner *owner, enum mutant_shared_text_fault fault)
{
    struct mutant_shared_text_entry *const begin = owner->begin;
    struct mutant_shared_text_entry *end = owner->end;
    if (fault == MUTANT_SHARED_TEXT_SKIPS_LAST && end != begin)
        --end;
    for (struct mutant_shared_text_entry *entry = begin;
         entry != (fault == MUTANT_SHARED_TEXT_READS_END_EACH_PASS ? owner->end : end); ++entry) {
        if (fault != MUTANT_SHARED_TEXT_KEEPS_SECOND_WORD && fault != MUTANT_SHARED_TEXT_CLEARS_SECOND_WORD_LATE)
            entry->unknown_0x08 = 0;
        struct mutant_shared_text *text = entry->text;
        if (!text) {
            if (fault == MUTANT_SHARED_TEXT_CLEARS_SECOND_WORD_LATE)
                entry->unknown_0x08 = 0;
            continue;
        }
        if (fault == MUTANT_SHARED_TEXT_CLEARS_POINTER_FIRST)
            entry->text = 0;
        int last = mutant_shared_text_drop(text, fault);
        if (last)
            mutant_shared_text_destroy(text, fault);
        if (fault == MUTANT_SHARED_TEXT_CLEARS_SECOND_WORD_LATE)
            entry->unknown_0x08 = 0;
        if (fault == MUTANT_SHARED_TEXT_KEEPS_POINTER || fault == MUTANT_SHARED_TEXT_CLEARS_POINTER_FIRST
            || (fault == MUTANT_SHARED_TEXT_KEEPS_DROPPED_POINTER && !last))
            continue;
        entry->text = 0;
    }
    if (fault != MUTANT_SHARED_TEXT_KEEPS_END)
        owner->end = fault == MUTANT_SHARED_TEXT_KEEPS_FIRST_BEGIN ? begin : owner->begin;
}

/* Leaves each entry's second word as it was. */
void bb_mutant_shared_text_clear_keeps_second_word(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_KEEPS_SECOND_WORD);
}

/* Leaves each entry's text pointer as it was. */
void bb_mutant_shared_text_clear_keeps_pointer(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_KEEPS_POINTER);
}

/* Leaves the array's end as it was. */
void bb_mutant_shared_text_clear_keeps_end(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_KEEPS_END);
}

/* Frees the string's buffer even when its text is inline. */
void bb_mutant_shared_text_clear_frees_inline_text(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_FREES_INLINE_TEXT);
}

/* Destroys a text when one reference is left. */
void bb_mutant_shared_text_clear_frees_at_two(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_FREES_AT_TWO);
}

/* Stops before the last entry. */
void bb_mutant_shared_text_clear_skips_last(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_SKIPS_LAST);
}

/* Leaves a destroyed string's capacity as it was. */
void bb_mutant_shared_text_clear_leaves_text_capacity(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_LEAVES_TEXT_CAPACITY);
}

/* Frees the text to its string's allocator instead of the shared text heap. */
void bb_mutant_shared_text_clear_frees_to_string_allocator(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_FREES_TO_STRING_ALLOCATOR);
}

/* Keeps the pointer of an entry whose text still has references. */
void bb_mutant_shared_text_clear_keeps_dropped_pointer(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_KEEPS_DROPPED_POINTER);
}

/* Counts references in 16 bits. */
void bb_mutant_shared_text_clear_sixteen_bit_count(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_SIXTEEN_BIT_COUNT);
}

/* Reads the shared text heap after freeing the string's buffer. */
void bb_mutant_shared_text_clear_reads_heap_late(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_READS_HEAP_LATE);
}

/* Reads the array's end on every pass. */
void bb_mutant_shared_text_clear_reads_end_each_pass(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_READS_END_EACH_PASS);
}

/* Sets the end to the begin read before the loop. */
void bb_mutant_shared_text_clear_keeps_first_begin(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_KEEPS_FIRST_BEGIN);
}

/* Leaves the string empty only after freeing the text. */
void bb_mutant_shared_text_clear_resets_after_free(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_RESETS_AFTER_FREE);
}

/* Clears the entry's pointer before dropping its reference. */
void bb_mutant_shared_text_clear_clears_pointer_first(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_CLEARS_POINTER_FIRST);
}

/* Clears the entry's second word after dropping its reference. */
void bb_mutant_shared_text_clear_clears_second_word_late(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_CLEARS_SECOND_WORD_LATE);
}

/* Compares the string's capacity as signed. */
void bb_mutant_shared_text_clear_signed_capacity(struct mutant_shared_text_owner *owner)
{
    mutant_shared_text_clear(owner, MUTANT_SHARED_TEXT_SIGNED_CAPACITY);
}

/* destroys_load_request and deletes_load_request (game/loading/load_request_destructors.cpp). */
#define MUTANT_LOAD_REQUEST_BASE_VTABLE 0x056b6d60u
#define MUTANT_LOAD_REQUEST_VTABLE_POINT 0x10u
#define MUTANT_LOAD_REQUEST_OPERATOR_DELETE 0x02fbe588u
#define MUTANT_LOAD_REQUEST_INLINE_CAPACITY 8u

enum mutant_load_request_fault {
    MUTANT_LOAD_REQUEST_NO_FAULT,
    MUTANT_LOAD_REQUEST_KEEPS_VTABLE,
    MUTANT_LOAD_REQUEST_KEEPS_DATA_WORDS,
    MUTANT_LOAD_REQUEST_FREES_NULL_DATA,
    MUTANT_LOAD_REQUEST_RELEASES_IN_ORDER,
    MUTANT_LOAD_REQUEST_LEAVES_CAPACITY,
    MUTANT_LOAD_REQUEST_SIGNED_CAPACITY,
    MUTANT_LOAD_REQUEST_SKIPS_NAME,
    MUTANT_LOAD_REQUEST_EMPTIES_NAME,
    MUTANT_LOAD_REQUEST_WRONG_STRING_ALLOCATOR,
    MUTANT_LOAD_REQUEST_SKIPS_EMPTY_DATA,
};

struct mutant_load_request_string {
    uint64_t unknown_0x00;
    union {
        uint16_t inline_text[MUTANT_LOAD_REQUEST_INLINE_CAPACITY];
        void *heap;
    };
    uint64_t size;
    uint64_t capacity;
    struct mutant_shared_text_allocator *allocator;
    uint64_t owns;
};

struct mutant_load_request {
    uintptr_t vtable;
    uint8_t unknown_0x08[0x40];
    struct mutant_load_request_string name;
    uint8_t unknown_0x80[0x20];
    struct mutant_load_request_string text_0xa0;
    struct mutant_load_request_string text_0xd8;
    uint64_t data_unknown_0x00;
    void *data_begin;
    void *data_end;
    void *data_capacity_end;
    struct mutant_shared_text_allocator *data_allocator;
};

typedef void (*mutant_load_request_delete_fn)(void *);

static void mutant_load_request_release_through(struct mutant_load_request_string *s,
                                                struct mutant_shared_text_allocator *allocator,
                                                enum mutant_load_request_fault fault, int empty)
{
    int heap = fault == MUTANT_LOAD_REQUEST_SIGNED_CAPACITY
                   ? (int64_t)s->capacity >= (int64_t)MUTANT_LOAD_REQUEST_INLINE_CAPACITY
                   : s->capacity >= MUTANT_LOAD_REQUEST_INLINE_CAPACITY;
    if (heap)
        allocator->vtable->free(allocator, s->heap);
    if (!empty)
        return;
    if (fault != MUTANT_LOAD_REQUEST_LEAVES_CAPACITY)
        s->capacity = MUTANT_LOAD_REQUEST_INLINE_CAPACITY - 1;
    s->size = 0;
    s->inline_text[0] = 0;
}

static void mutant_load_request_release(struct mutant_load_request_string *s, enum mutant_load_request_fault fault,
                                        int empty)
{
    mutant_load_request_release_through(s, s->allocator, fault, empty);
}

static void mutant_load_request_destroy(struct mutant_load_request *request, enum mutant_load_request_fault fault,
                                        int deleting)
{
    if (fault != MUTANT_LOAD_REQUEST_KEEPS_VTABLE)
        request->vtable = (uintptr_t)rt_guest(MUTANT_LOAD_REQUEST_BASE_VTABLE) + MUTANT_LOAD_REQUEST_VTABLE_POINT;
    const int has_data = fault == MUTANT_LOAD_REQUEST_SKIPS_EMPTY_DATA
                             ? request->data_begin && request->data_end != request->data_begin
                             : request->data_begin != 0;
    if (has_data || fault == MUTANT_LOAD_REQUEST_FREES_NULL_DATA) {
        request->data_allocator->vtable->free(request->data_allocator, request->data_begin);
        if (fault != MUTANT_LOAD_REQUEST_KEEPS_DATA_WORDS) {
            request->data_capacity_end = 0;
            request->data_end = 0;
            request->data_begin = 0;
        }
    }
    const int empty_name = !deleting || fault == MUTANT_LOAD_REQUEST_EMPTIES_NAME;
    if (fault == MUTANT_LOAD_REQUEST_RELEASES_IN_ORDER) {
        mutant_load_request_release(&request->name, fault, empty_name);
        mutant_load_request_release(&request->text_0xa0, fault, 1);
        mutant_load_request_release(&request->text_0xd8, fault, 1);
        return;
    }
    mutant_load_request_release(&request->text_0xd8, fault, 1);
    mutant_load_request_release(&request->text_0xa0, fault, 1);
    if (fault == MUTANT_LOAD_REQUEST_WRONG_STRING_ALLOCATOR)
        mutant_load_request_release_through(&request->name, request->text_0xd8.allocator, fault, empty_name);
    else if (fault != MUTANT_LOAD_REQUEST_SKIPS_NAME)
        mutant_load_request_release(&request->name, fault, empty_name);
}

static void mutant_load_request_delete(struct mutant_load_request *request, enum mutant_load_request_fault fault)
{
    mutant_load_request_destroy(request, fault, 1);
    ((mutant_load_request_delete_fn)rt_guest(MUTANT_LOAD_REQUEST_OPERATOR_DELETE))(request);
}

/* Destroys the request and frees it too. */
void bb_mutant_load_request_destroy_also_deletes(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_EMPTIES_NAME);
}

/* Destroys the request without freeing it. */
void bb_mutant_load_request_delete_never_deletes(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_NO_FAULT, 1);
}

/* Empties the name string before freeing the request. */
void bb_mutant_load_request_delete_empties_name(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_EMPTIES_NAME);
}

/* Leaves the vtable as it was. */
void bb_mutant_load_request_destroy_keeps_vtable(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_KEEPS_VTABLE, 0);
}

/* Leaves the vtable as it was. */
void bb_mutant_load_request_delete_keeps_vtable(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_KEEPS_VTABLE);
}

/* Frees the data buffer but leaves its pointers. */
void bb_mutant_load_request_destroy_keeps_data_words(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_KEEPS_DATA_WORDS, 0);
}

/* Frees the data buffer but leaves its pointers. */
void bb_mutant_load_request_delete_keeps_data_words(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_KEEPS_DATA_WORDS);
}

/* Frees the data buffer even when there is none. */
void bb_mutant_load_request_destroy_frees_null_data(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_FREES_NULL_DATA, 0);
}

/* Frees the data buffer even when there is none. */
void bb_mutant_load_request_delete_frees_null_data(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_FREES_NULL_DATA);
}

/* Releases the strings first declared first. */
void bb_mutant_load_request_destroy_releases_in_order(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_RELEASES_IN_ORDER, 0);
}

/* Releases the strings first declared first. */
void bb_mutant_load_request_delete_releases_in_order(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_RELEASES_IN_ORDER);
}

/* Leaves each emptied string's capacity as it was. */
void bb_mutant_load_request_destroy_leaves_capacity(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_LEAVES_CAPACITY, 0);
}

/* Leaves each emptied string's capacity as it was. */
void bb_mutant_load_request_delete_leaves_capacity(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_LEAVES_CAPACITY);
}

/* Compares the strings' capacities as signed. */
void bb_mutant_load_request_destroy_signed_capacity(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_SIGNED_CAPACITY, 0);
}

/* Compares the strings' capacities as signed. */
void bb_mutant_load_request_delete_signed_capacity(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_SIGNED_CAPACITY);
}

/* Leaves the name string alone. */
void bb_mutant_load_request_destroy_skips_name(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_SKIPS_NAME, 0);
}

/* Leaves the name string alone. */
void bb_mutant_load_request_delete_skips_name(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_SKIPS_NAME);
}

/* Frees the name's buffer through the last string's allocator. */
void bb_mutant_load_request_destroy_wrong_string_allocator(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_WRONG_STRING_ALLOCATOR, 0);
}

/* Frees the name's buffer through the last string's allocator. */
void bb_mutant_load_request_delete_wrong_string_allocator(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_WRONG_STRING_ALLOCATOR);
}

/* Leaves an allocated but empty data buffer. */
void bb_mutant_load_request_destroy_skips_empty_data(struct mutant_load_request *request)
{
    mutant_load_request_destroy(request, MUTANT_LOAD_REQUEST_SKIPS_EMPTY_DATA, 0);
}

/* Leaves an allocated but empty data buffer. */
void bb_mutant_load_request_delete_skips_empty_data(struct mutant_load_request *request)
{
    mutant_load_request_delete(request, MUTANT_LOAD_REQUEST_SKIPS_EMPTY_DATA);
}

/* erases_node_from_chained_hash_table (hash_table_erase_family.cpp): the table's size (+0x10) and
   node allocator (+0x18, slot 0x70 frees a node) beside the lookup's fields above; a node's
   previous at +0x8. Each mutant gets one rule wrong. */
#define HASH_TABLE_SIZE 0x10u
#define HASH_TABLE_ALLOCATOR 0x18u
#define HASH_NODE_PREVIOUS 0x8u
#define HASH_FREE_NODE_SLOT 14  /* slot 0x70 */

enum mutant_hash_erase_fault {
    MUTANT_HASH_ERASE_KEEPS_BUCKETS,
    MUTANT_HASH_ERASE_EMPTIES_FIRST_ONLY,
    MUTANT_HASH_ERASE_LAST_TO_NEXT,
    MUTANT_HASH_ERASE_FIRST_TO_PREVIOUS,
    MUTANT_HASH_ERASE_UNLINKS_END,
    MUTANT_HASH_ERASE_KEEPS_SIZE,
    MUTANT_HASH_ERASE_DECREMENTS_BEFORE_FREE,
    MUTANT_HASH_ERASE_RETURNS_NODE,
    MUTANT_HASH_ERASE_READS_NEXT_AFTER_FREE,
    MUTANT_HASH_ERASE_WITHOUT_FOLD,
    MUTANT_HASH_ERASE_WITHOUT_SEED,
    MUTANT_HASH_ERASE_CHECKS_FIRST_BEFORE_LAST,
};

typedef void (*hash_free_node)(void *allocator, uint8_t *node);

static uint64_t hash_erase_index(uint8_t *table, uint32_t id, enum mutant_hash_erase_fault fault)
{
    const uint32_t key = fault == MUTANT_HASH_ERASE_WITHOUT_SEED ? id : id ^ HASH_SEED;
    struct hash_quotient q = ((hash_ldiv)rt_guest(HASH_LDIV))((int64_t)key, HASH_DIVISOR);
    uint64_t hash = (uint64_t)q.remainder * HASH_REMAINDER_FACTOR - (uint64_t)q.quotient * HASH_QUOTIENT_FACTOR;
    if ((int64_t)hash < 0)
        hash += HASH_WRAP;
    const uint64_t mask = HASH_FIELD(table, HASH_TABLE_MASK, uint64_t);
    uint64_t index = hash & mask;
    if (fault != MUTANT_HASH_ERASE_WITHOUT_FOLD && HASH_FIELD(table, HASH_TABLE_COUNT, uint64_t) <= index)
        index -= (mask >> 1) + 1;
    return index;
}

static void hash_erase_bucket(uint8_t *table, uint8_t *node, enum mutant_hash_erase_fault fault)
{
    const uint64_t index = hash_erase_index(table, HASH_FIELD(node, HASH_NODE_ID, uint32_t), fault);
    if (fault == MUTANT_HASH_ERASE_KEEPS_BUCKETS)
        return;
    uint8_t *bucket = HASH_FIELD(table, HASH_TABLE_BUCKETS, uint8_t *) + index * HASH_BUCKET_SIZE;
    uint8_t **first = &HASH_FIELD(bucket, HASH_ITERATOR_NODE, uint8_t *);
    uint8_t **last = &HASH_FIELD(bucket, HASH_BUCKET_LAST + HASH_ITERATOR_NODE, uint8_t *);
    uint8_t *const end = HASH_FIELD(table, HASH_TABLE_END, uint8_t *);
    uint8_t *const next = *(uint8_t **)node;
    uint8_t *const previous = HASH_FIELD(node, HASH_NODE_PREVIOUS, uint8_t *);
    if (fault == MUTANT_HASH_ERASE_CHECKS_FIRST_BEFORE_LAST && *first == node) {
        /* Takes a whole-run node for a run's first. */
        *first = next;
        return;
    }
    if (*last == node) {
        if (*first == node) {
            *first = end;
            if (fault != MUTANT_HASH_ERASE_EMPTIES_FIRST_ONLY)
                *last = end;
        } else {
            *last = fault == MUTANT_HASH_ERASE_LAST_TO_NEXT ? next : previous;
        }
    } else if (*first == node) {
        *first = fault == MUTANT_HASH_ERASE_FIRST_TO_PREVIOUS ? previous : next;
    }
}

static uint8_t *hash_erase(uint8_t **out, uint8_t *table, uint8_t *node, enum mutant_hash_erase_fault fault)
{
    hash_erase_bucket(table, node, fault);
    uint8_t *next = *(uint8_t **)node;
    if (HASH_FIELD(table, HASH_TABLE_END, uint8_t *) != node || fault == MUTANT_HASH_ERASE_UNLINKS_END) {
        uint8_t *const previous = HASH_FIELD(node, HASH_NODE_PREVIOUS, uint8_t *);
        *(uint8_t **)previous = next;
        HASH_FIELD(*(uint8_t **)node, HASH_NODE_PREVIOUS, uint8_t *) = previous;
        if (fault == MUTANT_HASH_ERASE_DECREMENTS_BEFORE_FREE)
            --HASH_FIELD(table, HASH_TABLE_SIZE, uint64_t);
        void *const allocator = HASH_FIELD(table, HASH_TABLE_ALLOCATOR, void *);
        ((hash_free_node)(*(void ***)allocator)[HASH_FREE_NODE_SLOT])(allocator, node);
        if (fault != MUTANT_HASH_ERASE_KEEPS_SIZE && fault != MUTANT_HASH_ERASE_DECREMENTS_BEFORE_FREE)
            --HASH_FIELD(table, HASH_TABLE_SIZE, uint64_t);
        if (fault == MUTANT_HASH_ERASE_READS_NEXT_AFTER_FREE)
            next = *(uint8_t **)node;
    }
    out[HASH_ITERATOR_NODE / sizeof *out] = fault == MUTANT_HASH_ERASE_RETURNS_NODE ? node : next;
    return (uint8_t *)out;
}

#define MUTANT_HASH_ERASE(name, fault)                                                                \
    uint8_t *bb_mutant_hash_erase_##name(uint8_t **out, uint8_t *table, uint8_t *node)                \
    {                                                                                                 \
        return hash_erase(out, table, node, fault);                                                   \
    }

MUTANT_HASH_ERASE(keeps_buckets, MUTANT_HASH_ERASE_KEEPS_BUCKETS)
MUTANT_HASH_ERASE(empties_first_only, MUTANT_HASH_ERASE_EMPTIES_FIRST_ONLY)
MUTANT_HASH_ERASE(last_to_next, MUTANT_HASH_ERASE_LAST_TO_NEXT)
MUTANT_HASH_ERASE(first_to_previous, MUTANT_HASH_ERASE_FIRST_TO_PREVIOUS)
MUTANT_HASH_ERASE(unlinks_end, MUTANT_HASH_ERASE_UNLINKS_END)
MUTANT_HASH_ERASE(keeps_size, MUTANT_HASH_ERASE_KEEPS_SIZE)
MUTANT_HASH_ERASE(decrements_before_free, MUTANT_HASH_ERASE_DECREMENTS_BEFORE_FREE)
MUTANT_HASH_ERASE(returns_node, MUTANT_HASH_ERASE_RETURNS_NODE)
MUTANT_HASH_ERASE(reads_next_after_free, MUTANT_HASH_ERASE_READS_NEXT_AFTER_FREE)
MUTANT_HASH_ERASE(without_fold, MUTANT_HASH_ERASE_WITHOUT_FOLD)
MUTANT_HASH_ERASE(without_seed, MUTANT_HASH_ERASE_WITHOUT_SEED)
MUTANT_HASH_ERASE(checks_first_before_last, MUTANT_HASH_ERASE_CHECKS_FIRST_BEFORE_LAST)

/* erases_node_from_chained_hash_table_by_iterator: the same erase with the node in an iterator
   passed by value; each mutant gets the same rule wrong as its twin above. */
struct mutant_hash_iterator {
    uint8_t unknown_0x00[HASH_ITERATOR_NODE];
    uint8_t *node;
};

#define MUTANT_HASH_ERASE_BY_ITERATOR(name, fault)                                                    \
    uint8_t *bb_mutant_hash_erase_by_iterator_##name(uint8_t **out, uint8_t *table,                   \
                                                     struct mutant_hash_iterator where)               \
    {                                                                                                 \
        return hash_erase(out, table, where.node, fault);                                             \
    }

MUTANT_HASH_ERASE_BY_ITERATOR(keeps_buckets, MUTANT_HASH_ERASE_KEEPS_BUCKETS)
MUTANT_HASH_ERASE_BY_ITERATOR(empties_first_only, MUTANT_HASH_ERASE_EMPTIES_FIRST_ONLY)
MUTANT_HASH_ERASE_BY_ITERATOR(last_to_next, MUTANT_HASH_ERASE_LAST_TO_NEXT)
MUTANT_HASH_ERASE_BY_ITERATOR(first_to_previous, MUTANT_HASH_ERASE_FIRST_TO_PREVIOUS)
MUTANT_HASH_ERASE_BY_ITERATOR(unlinks_end, MUTANT_HASH_ERASE_UNLINKS_END)
MUTANT_HASH_ERASE_BY_ITERATOR(keeps_size, MUTANT_HASH_ERASE_KEEPS_SIZE)
MUTANT_HASH_ERASE_BY_ITERATOR(decrements_before_free, MUTANT_HASH_ERASE_DECREMENTS_BEFORE_FREE)
MUTANT_HASH_ERASE_BY_ITERATOR(returns_node, MUTANT_HASH_ERASE_RETURNS_NODE)
MUTANT_HASH_ERASE_BY_ITERATOR(reads_next_after_free, MUTANT_HASH_ERASE_READS_NEXT_AFTER_FREE)
MUTANT_HASH_ERASE_BY_ITERATOR(without_fold, MUTANT_HASH_ERASE_WITHOUT_FOLD)
MUTANT_HASH_ERASE_BY_ITERATOR(without_seed, MUTANT_HASH_ERASE_WITHOUT_SEED)
MUTANT_HASH_ERASE_BY_ITERATOR(checks_first_before_last, MUTANT_HASH_ERASE_CHECKS_FIRST_BEFORE_LAST)

/* finds_wide_string_key_in_tree (wide_key_tree_find_family.cpp): the tree's head at +0x8 (its
   parent the root); a node's left (+0x0), right (+0x10), nil mark (+0x19) and key (+0x20); a wide
   string's text (+0x8, on the heap from capacity 8), size (+0x18) and capacity (+0x20). Keys
   compare through the C library's wmemcmp (0x02fbf268). Each mutant gets one rule wrong. */
#define TREE_WMEMCMP 0x02fbf268u
#define TREE_HEAD 0x8u
#define TREE_NODE_RIGHT 0x10u
#define TREE_NODE_PARENT 0x8u
#define TREE_NODE_NIL 0x19u
#define TREE_NODE_KEY 0x20u
#define TREE_STRING_TEXT 0x8u
#define TREE_STRING_SIZE 0x18u
#define TREE_STRING_CAPACITY 0x20u
#define TREE_INLINE_CAPACITY 8u
#define TREE_WRONG_INLINE_CAPACITY 16u
#define TREE_OUT_NODE 0x10u

enum mutant_tree_find_fault {
    MUTANT_TREE_FIND_LOWER_BOUND_ONLY,
    MUTANT_TREE_FIND_FINAL_CHECK_REVERSED,
    MUTANT_TREE_FIND_IGNORES_LENGTH,
    MUTANT_TREE_FIND_HEAP_FROM_16,
    MUTANT_TREE_FIND_KEEPS_LAST_BELOW,
    MUTANT_TREE_FIND_RETURNS_ROOT_WHEN_MISSING,
    MUTANT_TREE_FIND_COMPARES_WITHOUT_COMMON_LENGTH,
    MUTANT_TREE_FIND_EMPTY_COMPARES_EQUAL,
};

typedef int32_t (*tree_wmemcmp)(const uint16_t *, const uint16_t *, uint64_t);

#define TREE_FIELD(base, offset, type) (*(type *)((uint8_t *)(base) + (offset)))

static const uint16_t *tree_text(const uint8_t *string, enum mutant_tree_find_fault fault)
{
    const uint64_t threshold = fault == MUTANT_TREE_FIND_HEAP_FROM_16 ? TREE_WRONG_INLINE_CAPACITY : TREE_INLINE_CAPACITY;
    return TREE_FIELD(string, TREE_STRING_CAPACITY, uint64_t) >= threshold
               ? TREE_FIELD(string, TREE_STRING_TEXT, const uint16_t *)
               : (const uint16_t *)(string + TREE_STRING_TEXT);
}

static int tree_below(const uint8_t *a, const uint8_t *b, enum mutant_tree_find_fault fault)
{
    const uint64_t a_size = TREE_FIELD(a, TREE_STRING_SIZE, uint64_t);
    const uint64_t b_size = TREE_FIELD(b, TREE_STRING_SIZE, uint64_t);
    uint64_t common = a_size < b_size ? a_size : b_size;
    if (fault == MUTANT_TREE_FIND_COMPARES_WITHOUT_COMMON_LENGTH && common)
        common = b_size;
    if (!common && fault == MUTANT_TREE_FIND_EMPTY_COMPARES_EQUAL)
        return 0;
    const int32_t order = common ? ((tree_wmemcmp)rt_guest(TREE_WMEMCMP))(tree_text(a, fault), tree_text(b, fault), common) : 0;
    if (order != 0)
        return order < 0;
    return fault == MUTANT_TREE_FIND_IGNORES_LENGTH ? 0 : a_size < b_size;
}

static uint8_t **tree_find(uint8_t **out, uint8_t *tree, const uint8_t *key, enum mutant_tree_find_fault fault)
{
    uint8_t *const head = TREE_FIELD(tree, TREE_HEAD, uint8_t *);
    uint8_t *const root = TREE_FIELD(head, TREE_NODE_PARENT, uint8_t *);
    uint8_t *result = head;
    for (uint8_t *node = root; !TREE_FIELD(node, TREE_NODE_NIL, uint8_t);) {
        int below = tree_below(node + TREE_NODE_KEY, key, fault);
        if (fault == MUTANT_TREE_FIND_KEEPS_LAST_BELOW) {
            /* Keeps the last node below the key, and walks the other way. */
            if (below)
                result = node;
            node = below ? TREE_FIELD(node, TREE_NODE_RIGHT, uint8_t *) : *(uint8_t **)node;
            continue;
        }
        if (below) {
            node = TREE_FIELD(node, TREE_NODE_RIGHT, uint8_t *);
        } else {
            result = node;
            node = *(uint8_t **)node;
        }
    }
    if (fault != MUTANT_TREE_FIND_LOWER_BOUND_ONLY && result != TREE_FIELD(tree, TREE_HEAD, uint8_t *)) {
        const int missing = fault == MUTANT_TREE_FIND_FINAL_CHECK_REVERSED ? tree_below(result + TREE_NODE_KEY, key, fault)
                                                                          : tree_below(key, result + TREE_NODE_KEY, fault);
        if (missing)
            result = fault == MUTANT_TREE_FIND_RETURNS_ROOT_WHEN_MISSING ? root : TREE_FIELD(tree, TREE_HEAD, uint8_t *);
    }
    out[TREE_OUT_NODE / sizeof *out] = result;
    return out;
}

#define MUTANT_TREE_FIND(name, fault)                                                                 \
    uint8_t **bb_mutant_tree_find_##name(uint8_t **out, uint8_t *tree, const uint8_t *key)             \
    {                                                                                                 \
        return tree_find(out, tree, key, fault);                                                      \
    }

MUTANT_TREE_FIND(lower_bound_only, MUTANT_TREE_FIND_LOWER_BOUND_ONLY)
MUTANT_TREE_FIND(final_check_reversed, MUTANT_TREE_FIND_FINAL_CHECK_REVERSED)
MUTANT_TREE_FIND(ignores_length, MUTANT_TREE_FIND_IGNORES_LENGTH)
MUTANT_TREE_FIND(heap_from_16, MUTANT_TREE_FIND_HEAP_FROM_16)
MUTANT_TREE_FIND(keeps_last_below, MUTANT_TREE_FIND_KEEPS_LAST_BELOW)
MUTANT_TREE_FIND(returns_root_when_missing, MUTANT_TREE_FIND_RETURNS_ROOT_WHEN_MISSING)
MUTANT_TREE_FIND(compares_without_common_length, MUTANT_TREE_FIND_COMPARES_WITHOUT_COMMON_LENGTH)
MUTANT_TREE_FIND(empty_compares_equal, MUTANT_TREE_FIND_EMPTY_COMPARES_EQUAL)

/* releases_kind_sized_dword_storage_and_attachment (kind_sized_dword_free_family.cpp). */
#define ATTACHMENT_DESTROY_SLOT 2   /* slot 0x10 */
#define ATTACHMENT_STOP_SLOT 4      /* slot 0x20 */

enum mutant_attachment_fault {
    MUTANT_ATTACHMENT_NO_FAULT,
    MUTANT_ATTACHMENT_DESTROYS_WITHOUT_RECHECK,
    MUTANT_ATTACHMENT_STOPS_ONLY,
    MUTANT_ATTACHMENT_KEEPS_ATTACHMENT,
    MUTANT_ATTACHMENT_FREES_FIRST,
    MUTANT_ATTACHMENT_FREES_NULL_STORAGE,
    MUTANT_ATTACHMENT_KEEPS_ELEMENTS,
    MUTANT_ATTACHMENT_KEEPS_STORAGE,
    MUTANT_ATTACHMENT_CLEARS_ONLY_WITH_STORAGE,
    MUTANT_ATTACHMENT_SKIPS_KIND_RECHECK,
    MUTANT_ATTACHMENT_DESTROYS_STALE,
    MUTANT_ATTACHMENT_CACHES_STORAGE,
    MUTANT_ATTACHMENT_CLEARS_BEFORE_FREE,
    MUTANT_ATTACHMENT_READS_ALLOCATOR_EARLY,
    MUTANT_ATTACHMENT_CLEARS_BEFORE_DESTROY,
};

struct mutant_attachment {
    void **vtable;
};

typedef void (*mutant_attachment_call)(struct mutant_attachment *);

struct mutant_attached_storage {
    struct dword_storage storage;
    uint64_t unknown_0x20;
    struct mutant_attachment *volatile attachment;
};

static void mutant_attachment_release(struct mutant_attached_storage *object, enum mutant_attachment_fault fault)
{
    struct mutant_attachment *first = object->attachment;
    if (!first)
        return;
    ((mutant_attachment_call)first->vtable[ATTACHMENT_STOP_SLOT])(first);
    if (fault == MUTANT_ATTACHMENT_STOPS_ONLY)
        return;
    /* The wrong one destroys the attachment read before the stop, without looking again. */
    struct mutant_attachment *attachment = fault == MUTANT_ATTACHMENT_DESTROYS_WITHOUT_RECHECK ? first : object->attachment;
    if (!attachment)
        return;
    /* The stale one checks again but destroys the attachment read before the stop. */
    if (fault == MUTANT_ATTACHMENT_DESTROYS_STALE)
        attachment = first;
    /* The early clearing one drops the pointer before the destroy. */
    if (fault == MUTANT_ATTACHMENT_CLEARS_BEFORE_DESTROY)
        object->attachment = 0;
    ((mutant_attachment_call)attachment->vtable[ATTACHMENT_DESTROY_SLOT])(attachment);
    if (fault != MUTANT_ATTACHMENT_KEEPS_ATTACHMENT && fault != MUTANT_ATTACHMENT_CLEARS_BEFORE_DESTROY)
        object->attachment = 0;
}

static int mutant_attachment_release_storage(struct mutant_attached_storage *object, enum mutant_attachment_fault fault)
{
    /* The caching one tests the buffer pointer before the stop and frees the one read before the kind calls. */
    void *const cached_storage = object->storage.storage;
    /* The early allocator one reads the allocator pointer before the attachment is released. */
    void *const early_allocator = dword_storage_allocator();
    if (fault != MUTANT_ATTACHMENT_FREES_FIRST)
        mutant_attachment_release(object, fault);
    void *storage = fault == MUTANT_ATTACHMENT_CACHES_STORAGE ? cached_storage : object->storage.storage;
    const int has_storage = storage != 0;
    int wrong = 0;
    if (fault == MUTANT_ATTACHMENT_SKIPS_KIND_RECHECK)
        wrong = DWORD_FREE_ASKS_ONCE;
    else if (fault == MUTANT_ATTACHMENT_CACHES_STORAGE)
        wrong = DWORD_FREE_STORAGE_EARLY;
    /* The early clearing one clears both pointers first and frees its copy of the buffer pointer. */
    if (fault == MUTANT_ATTACHMENT_CLEARS_BEFORE_FREE) {
        object->storage.unknown_0x10 = 0;
        object->storage.storage = 0;
        if (has_storage)
            dword_storage_free_from(&object->storage, (void *const *)&storage, 0, 0);
        return 1;
    }
    if (has_storage && fault == MUTANT_ATTACHMENT_READS_ALLOCATOR_EARLY)
        dword_storage_free_from(&object->storage, (void *const *)&object->storage.storage, &early_allocator, 0);
    else if (has_storage || fault == MUTANT_ATTACHMENT_FREES_NULL_STORAGE)
        dword_storage_free_with(&object->storage, wrong);
    if (fault == MUTANT_ATTACHMENT_FREES_FIRST)
        mutant_attachment_release(object, fault);
    if (fault == MUTANT_ATTACHMENT_CLEARS_ONLY_WITH_STORAGE && !has_storage)
        return 1;
    if (fault != MUTANT_ATTACHMENT_KEEPS_ELEMENTS)
        object->storage.unknown_0x10 = 0;
    if (fault != MUTANT_ATTACHMENT_KEEPS_STORAGE)
        object->storage.storage = 0;
    return 1;
}

/* Destroys the attachment read before the stop, even when the stop dropped it. */
uint8_t bb_mutant_attachment_release_destroys_without_recheck(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_DESTROYS_WITHOUT_RECHECK);
}

/* Stops the attachment without destroying it. */
uint8_t bb_mutant_attachment_release_stops_only(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_STOPS_ONLY);
}

/* Destroys the attachment but keeps the pointer. */
uint8_t bb_mutant_attachment_release_keeps_attachment(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_KEEPS_ATTACHMENT);
}

/* Frees the storage before releasing the attachment. */
uint8_t bb_mutant_attachment_release_frees_first(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_FREES_FIRST);
}

/* Frees the storage even when there is none. */
uint8_t bb_mutant_attachment_release_frees_null_storage(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_FREES_NULL_STORAGE);
}

/* Leaves the element pointer as it was. */
uint8_t bb_mutant_attachment_release_keeps_elements(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_KEEPS_ELEMENTS);
}

/* Leaves the storage pointer as it was. */
uint8_t bb_mutant_attachment_release_keeps_storage(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_KEEPS_STORAGE);
}

/* Clears the pointers only when there was storage. */
uint8_t bb_mutant_attachment_release_clears_only_with_storage(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_CLEARS_ONLY_WITH_STORAGE);
}

/* Uses the first kind answer for the kind 6 test too. */
uint8_t bb_mutant_attachment_release_skips_kind_recheck(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_SKIPS_KIND_RECHECK);
}

/* Checks the attachment again after the stop but destroys the one read before it. */
uint8_t bb_mutant_attachment_release_destroys_stale(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_DESTROYS_STALE);
}

/* Reads the buffer pointer before the stop and the kind calls. */
uint8_t bb_mutant_attachment_release_caches_storage(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_CACHES_STORAGE);
}

/* Clears the buffer and element pointers before the free. */
uint8_t bb_mutant_attachment_release_clears_before_free(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_CLEARS_BEFORE_FREE);
}

/* Reads the allocator pointer before releasing the attachment. */
uint8_t bb_mutant_attachment_release_reads_allocator_early(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_READS_ALLOCATOR_EARLY);
}

/* Clears the attachment pointer before the destroy. */
uint8_t bb_mutant_attachment_release_clears_before_destroy(struct mutant_attached_storage *object)
{
    return (uint8_t)mutant_attachment_release_storage(object, MUTANT_ATTACHMENT_CLEARS_BEFORE_DESTROY);
}

/* counts_step_of_10_step_machine and sets_counter_of_step_of_6_step_machine
   (counts_step_of_8_step_machine.cpp), on the step-8 mutants' report. */
#define MUTANT_STEP_SIGNED 1        /* compares the step after the current one as signed */
#define MUTANT_STEP_COUNTS_QUIET 2  /* counts only when it does not report */
#define MUTANT_STEP_NO_HEAP_CHECK 4 /* builds the message without checking the heap */
#define MUTANT_STEP_SET_LATE 8      /* stores the value after the report */
#define MUTANT_STEP_SET_16_BITS 16  /* stores only the value's low 16 bits */
#define MUTANT_STEP_COUNTS 32       /* counts instead of storing the value */
#define MUTANT_STEP_COUNTS_LATE 64  /* counts after the report */
#define MUTANT_STEP10_STEPS 10u
#define MUTANT_STEP10_WRONG_STEPS 11u
#define MUTANT_STEP6_STEPS 6u
#define MUTANT_STEP6_MORE_STEPS 7u
#define MUTANT_STEP6_FEWER_STEPS 5u

struct mutant_step6_machine {
    uint8_t unknown_0x00[0x50];
    uint32_t step;
    uint32_t counter;
};

static _Bool mutant_step_quiet(uint32_t step, uint32_t steps, int faults)
{
    return (faults & MUTANT_STEP_SIGNED) ? (int32_t)step + 1 < (int32_t)steps : step + 1 < steps;
}

static void mutant_step_report(int faults)
{
    mutant_step8_report((faults & MUTANT_STEP_NO_HEAP_CHECK) ? MUTANT_STEP8_SKIPS_HEAP_CHECK : MUTANT_STEP8_NO_FAULT);
}

static void mutant_step10_count(struct mutant_step_machine *machine, uint32_t steps, int faults)
{
    const _Bool quiet = mutant_step_quiet(machine->step, steps, faults);
    const _Bool counts = !(faults & MUTANT_STEP_COUNTS_QUIET) || quiet;
    if (counts && !(faults & MUTANT_STEP_COUNTS_LATE))
        ++machine->steps_counted;
    if (!quiet)
        mutant_step_report(faults);
    if (counts && (faults & MUTANT_STEP_COUNTS_LATE))
        ++machine->steps_counted;
}

/* Counts after the report. */
void bb_mutant_step8_counts_after_report(struct mutant_step_machine *machine)
{
    mutant_step10_count(machine, MUTANT_STEP8_STEPS, MUTANT_STEP_COUNTS_LATE);
}

/* Counts after the report. */
void bb_mutant_step10_counts_after_report(struct mutant_step_machine *machine)
{
    mutant_step10_count(machine, MUTANT_STEP10_STEPS, MUTANT_STEP_COUNTS_LATE);
}

static void mutant_step6_set(struct mutant_step6_machine *machine, uint32_t value, uint32_t steps, int faults)
{
    if (faults & MUTANT_STEP_SET_16_BITS)
        machine->counter = (machine->counter & ~(uint32_t)UINT16_MAX) | (value & UINT16_MAX);
    else if (faults & MUTANT_STEP_COUNTS)
        ++machine->counter;
    else if (!(faults & MUTANT_STEP_SET_LATE))
        machine->counter = value;
    if (!mutant_step_quiet(machine->step, steps, faults))
        mutant_step_report(faults);
    if (faults & MUTANT_STEP_SET_LATE)
        machine->counter = value;
}

/* Takes eleven steps as the limit. */
void bb_mutant_step10_limit_11(struct mutant_step_machine *machine)
{
    mutant_step10_count(machine, MUTANT_STEP10_WRONG_STEPS, 0);
}

/* Compares the step after the current one as signed. */
void bb_mutant_step10_signed_step(struct mutant_step_machine *machine)
{
    mutant_step10_count(machine, MUTANT_STEP10_STEPS, MUTANT_STEP_SIGNED);
}

/* Counts the step only when it does not report. */
void bb_mutant_step10_counts_when_quiet(struct mutant_step_machine *machine)
{
    mutant_step10_count(machine, MUTANT_STEP10_STEPS, MUTANT_STEP_COUNTS_QUIET);
}

/* Builds the message without checking the heap. */
void bb_mutant_step10_skips_heap_check(struct mutant_step_machine *machine)
{
    mutant_step10_count(machine, MUTANT_STEP10_STEPS, MUTANT_STEP_NO_HEAP_CHECK);
}

/* Takes seven steps as the limit. */
void bb_mutant_step6_limit_7(struct mutant_step6_machine *machine, uint32_t value)
{
    mutant_step6_set(machine, value, MUTANT_STEP6_MORE_STEPS, 0);
}

/* Takes five steps as the limit. */
void bb_mutant_step6_limit_5(struct mutant_step6_machine *machine, uint32_t value)
{
    mutant_step6_set(machine, value, MUTANT_STEP6_FEWER_STEPS, 0);
}

/* Compares the step after the current one as signed. */
void bb_mutant_step6_signed_step(struct mutant_step6_machine *machine, uint32_t value)
{
    mutant_step6_set(machine, value, MUTANT_STEP6_STEPS, MUTANT_STEP_SIGNED);
}

/* Counts instead of storing the value. */
void bb_mutant_step6_counts(struct mutant_step6_machine *machine, uint32_t value)
{
    mutant_step6_set(machine, value, MUTANT_STEP6_STEPS, MUTANT_STEP_COUNTS);
}

/* Stores the value after the report. */
void bb_mutant_step6_sets_after_report(struct mutant_step6_machine *machine, uint32_t value)
{
    mutant_step6_set(machine, value, MUTANT_STEP6_STEPS, MUTANT_STEP_SET_LATE);
}

/* Stores only the value's low 16 bits. */
void bb_mutant_step6_sets_16_bits(struct mutant_step6_machine *machine, uint32_t value)
{
    mutant_step6_set(machine, value, MUTANT_STEP6_STEPS, MUTANT_STEP_SET_16_BITS);
}

/* Builds the message without checking the heap. */
void bb_mutant_step6_skips_heap_check(struct mutant_step6_machine *machine, uint32_t value)
{
    mutant_step6_set(machine, value, MUTANT_STEP6_STEPS, MUTANT_STEP_NO_HEAP_CHECK);
}

/* copies_0x90_byte_record_at_0x38_under_lock_at_0x20 (locked_record_copy_family.cpp): the lock at
   +0x20 (slot 0x18 locks with -1, slot 0x28 unlocks), the 0x90-byte record at +0x38. */
#define LOCKED_COPY_LOCK_SLOT 3    /* slot 0x18 */
#define LOCKED_COPY_UNLOCK_SLOT 5  /* slot 0x28 */
#define LOCKED_COPY_RECORD_SIZE 0x90
#define LOCKED_COPY_SHORT_SIZE 0x80
#define LOCKED_COPY_LOCK_ARGUMENT (-1)

enum mutant_locked_copy_fault {
    MUTANT_LOCKED_COPY_BEFORE_LOCK,
    MUTANT_LOCKED_COPY_AFTER_UNLOCK,
    MUTANT_LOCKED_COPY_NEVER_UNLOCKS,
    MUTANT_LOCKED_COPY_UNLOCKS_FIRST_VTABLE,
    MUTANT_LOCKED_COPY_SHORT,
    MUTANT_LOCKED_COPY_LOCK_ARGUMENT_ZERO,
    MUTANT_LOCKED_COPY_READS_SOURCE_EARLY,
};

struct mutant_lock {
    void **vtable;
};

typedef void (*mutant_lock_call)(struct mutant_lock *, int32_t);
typedef void (*mutant_unlock_call)(struct mutant_lock *);

struct mutant_locked_record {
    uint8_t unknown_0x00[0x20];
    struct mutant_lock lock;
    uint8_t unknown_0x28[0x10];
    uint8_t record[LOCKED_COPY_RECORD_SIZE];
};

static void mutant_locked_copy(struct mutant_locked_record *object, const uint8_t *source,
                               enum mutant_locked_copy_fault fault)
{
    uint8_t early[LOCKED_COPY_RECORD_SIZE];
    void **const first_vtable = object->lock.vtable;
    __builtin_memcpy(early, source, sizeof early);
    if (fault == MUTANT_LOCKED_COPY_BEFORE_LOCK)
        __builtin_memcpy(object->record, source, sizeof object->record);
    const int32_t argument = fault == MUTANT_LOCKED_COPY_LOCK_ARGUMENT_ZERO ? 0 : LOCKED_COPY_LOCK_ARGUMENT;
    ((mutant_lock_call)object->lock.vtable[LOCKED_COPY_LOCK_SLOT])(&object->lock, argument);
    if (fault == MUTANT_LOCKED_COPY_SHORT)
        __builtin_memcpy(object->record, source, LOCKED_COPY_SHORT_SIZE);
    else if (fault == MUTANT_LOCKED_COPY_READS_SOURCE_EARLY)
        __builtin_memcpy(object->record, early, sizeof object->record);
    else if (fault != MUTANT_LOCKED_COPY_BEFORE_LOCK && fault != MUTANT_LOCKED_COPY_AFTER_UNLOCK)
        __builtin_memcpy(object->record, source, sizeof object->record);
    if (fault == MUTANT_LOCKED_COPY_NEVER_UNLOCKS)
        return;
    void **const vtable = fault == MUTANT_LOCKED_COPY_UNLOCKS_FIRST_VTABLE ? first_vtable : object->lock.vtable;
    ((mutant_unlock_call)vtable[LOCKED_COPY_UNLOCK_SLOT])(&object->lock);
    if (fault == MUTANT_LOCKED_COPY_AFTER_UNLOCK)
        __builtin_memcpy(object->record, source, sizeof object->record);
}

/* Copies before taking the lock. */
void bb_mutant_locked_copy_before_lock(struct mutant_locked_record *object, const uint8_t *source)
{
    mutant_locked_copy(object, source, MUTANT_LOCKED_COPY_BEFORE_LOCK);
}

/* Copies after the unlock. */
void bb_mutant_locked_copy_after_unlock(struct mutant_locked_record *object, const uint8_t *source)
{
    mutant_locked_copy(object, source, MUTANT_LOCKED_COPY_AFTER_UNLOCK);
}

/* Never unlocks. */
void bb_mutant_locked_copy_never_unlocks(struct mutant_locked_record *object, const uint8_t *source)
{
    mutant_locked_copy(object, source, MUTANT_LOCKED_COPY_NEVER_UNLOCKS);
}

/* Unlocks through the vtable read before the lock. */
void bb_mutant_locked_copy_unlocks_first_vtable(struct mutant_locked_record *object, const uint8_t *source)
{
    mutant_locked_copy(object, source, MUTANT_LOCKED_COPY_UNLOCKS_FIRST_VTABLE);
}

/* Leaves the record's last 16 bytes out. */
void bb_mutant_locked_copy_short(struct mutant_locked_record *object, const uint8_t *source)
{
    mutant_locked_copy(object, source, MUTANT_LOCKED_COPY_SHORT);
}

/* Locks with 0 instead of -1. */
void bb_mutant_locked_copy_lock_argument_zero(struct mutant_locked_record *object, const uint8_t *source)
{
    mutant_locked_copy(object, source, MUTANT_LOCKED_COPY_LOCK_ARGUMENT_ZERO);
}

/* Copies the source as it was before the lock. */
void bb_mutant_locked_copy_reads_source_early(struct mutant_locked_record *object, const uint8_t *source)
{
    mutant_locked_copy(object, source, MUTANT_LOCKED_COPY_READS_SOURCE_EARLY);
}

/* fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20 (locked_record_copy_family.cpp): the same
   lock, and the record as a table of 6 rows of 6 floats. Each mutant gets the order, the vtable,
   the lock argument or the cells wrong. (An index computed in 64 bits faults on the
   rows whose index wraps in 32 bits, so the cases show it without a mutant.) */
#define LOCKED_FILL_COLUMNS 6
#define LOCKED_FILL_SHORT_COLUMNS 5

enum mutant_locked_fill_fault {
    MUTANT_LOCKED_FILL_BEFORE_LOCK,
    MUTANT_LOCKED_FILL_AFTER_UNLOCK,
    MUTANT_LOCKED_FILL_NEVER_UNLOCKS,
    MUTANT_LOCKED_FILL_UNLOCKS_FIRST_VTABLE,
    MUTANT_LOCKED_FILL_LOCK_ARGUMENT_ZERO,
    MUTANT_LOCKED_FILL_FIVE_COLUMNS,
    MUTANT_LOCKED_FILL_COLUMN_MAJOR,
};

struct mutant_locked_table {
    uint8_t unknown_0x00[0x20];
    struct mutant_lock lock;
    uint8_t unknown_0x28[0x10];
    float values[LOCKED_COPY_RECORD_SIZE / sizeof(float)];
};

static void mutant_locked_fill_row(struct mutant_locked_table *object, uint32_t row, float value,
                                   enum mutant_locked_fill_fault fault)
{
    const int columns = fault == MUTANT_LOCKED_FILL_FIVE_COLUMNS ? LOCKED_FILL_SHORT_COLUMNS : LOCKED_FILL_COLUMNS;
    for (int column = 0; column < columns; column++) {
        if (fault == MUTANT_LOCKED_FILL_COLUMN_MAJOR)
            object->values[(uint32_t)column * LOCKED_FILL_COLUMNS + row] = value;
        else
            object->values[row * LOCKED_FILL_COLUMNS + (uint32_t)column] = value;
    }
}

static void mutant_locked_fill(struct mutant_locked_table *object, uint32_t row, float value,
                               enum mutant_locked_fill_fault fault)
{
    void **const first_vtable = object->lock.vtable;
    if (fault == MUTANT_LOCKED_FILL_BEFORE_LOCK)
        mutant_locked_fill_row(object, row, value, fault);
    const int32_t argument = fault == MUTANT_LOCKED_FILL_LOCK_ARGUMENT_ZERO ? 0 : LOCKED_COPY_LOCK_ARGUMENT;
    ((mutant_lock_call)object->lock.vtable[LOCKED_COPY_LOCK_SLOT])(&object->lock, argument);
    if (fault != MUTANT_LOCKED_FILL_BEFORE_LOCK && fault != MUTANT_LOCKED_FILL_AFTER_UNLOCK)
        mutant_locked_fill_row(object, row, value, fault);
    if (fault == MUTANT_LOCKED_FILL_NEVER_UNLOCKS)
        return;
    void **const vtable = fault == MUTANT_LOCKED_FILL_UNLOCKS_FIRST_VTABLE ? first_vtable : object->lock.vtable;
    ((mutant_unlock_call)vtable[LOCKED_COPY_UNLOCK_SLOT])(&object->lock);
    if (fault == MUTANT_LOCKED_FILL_AFTER_UNLOCK)
        mutant_locked_fill_row(object, row, value, fault);
}

/* Fills the row before taking the lock. */
void bb_mutant_locked_fill_before_lock(struct mutant_locked_table *object, uint32_t row, float value)
{
    mutant_locked_fill(object, row, value, MUTANT_LOCKED_FILL_BEFORE_LOCK);
}

/* Fills the row after the unlock. */
void bb_mutant_locked_fill_after_unlock(struct mutant_locked_table *object, uint32_t row, float value)
{
    mutant_locked_fill(object, row, value, MUTANT_LOCKED_FILL_AFTER_UNLOCK);
}

/* Never unlocks. */
void bb_mutant_locked_fill_never_unlocks(struct mutant_locked_table *object, uint32_t row, float value)
{
    mutant_locked_fill(object, row, value, MUTANT_LOCKED_FILL_NEVER_UNLOCKS);
}

/* Unlocks through the vtable read before the lock. */
void bb_mutant_locked_fill_unlocks_first_vtable(struct mutant_locked_table *object, uint32_t row, float value)
{
    mutant_locked_fill(object, row, value, MUTANT_LOCKED_FILL_UNLOCKS_FIRST_VTABLE);
}

/* Locks with 0 instead of -1. */
void bb_mutant_locked_fill_lock_argument_zero(struct mutant_locked_table *object, uint32_t row, float value)
{
    mutant_locked_fill(object, row, value, MUTANT_LOCKED_FILL_LOCK_ARGUMENT_ZERO);
}

/* Leaves the row's last column out. */
void bb_mutant_locked_fill_five_columns(struct mutant_locked_table *object, uint32_t row, float value)
{
    mutant_locked_fill(object, row, value, MUTANT_LOCKED_FILL_FIVE_COLUMNS);
}

/* Fills a column instead of a row. */
void bb_mutant_locked_fill_column_major(struct mutant_locked_table *object, uint32_t row, float value)
{
    mutant_locked_fill(object, row, value, MUTANT_LOCKED_FILL_COLUMN_MAJOR);
}

/* copies_floats_into_row_of_6x6_at_0x38_under_lock_at_0x20: the same table, a count of floats
   copied from the start of one row on. Each mutant gets one rule wrong. (A count read in 64 bits
   runs off the array on the cases' garbage above it, so the cases show it without a mutant.) */
#define LOCKED_ROW_COPY_EARLY 12
#define LOCKED_ROW_COPY_TABLE_CELLS (LOCKED_COPY_RECORD_SIZE / sizeof(float))

enum mutant_locked_row_copy_fault {
    MUTANT_LOCKED_ROW_COPY_BEFORE_LOCK,
    MUTANT_LOCKED_ROW_COPY_AFTER_UNLOCK,
    MUTANT_LOCKED_ROW_COPY_NEVER_UNLOCKS,
    MUTANT_LOCKED_ROW_COPY_UNLOCKS_FIRST_VTABLE,
    MUTANT_LOCKED_ROW_COPY_LOCK_ARGUMENT_ZERO,
    MUTANT_LOCKED_ROW_COPY_ONE_SHORT,
    MUTANT_LOCKED_ROW_COPY_AT_MOST_SIX,
    MUTANT_LOCKED_ROW_COPY_COLUMN_MAJOR,
    MUTANT_LOCKED_ROW_COPY_READS_VALUES_EARLY,
};

static void mutant_locked_row_copy_cells(struct mutant_locked_table *object, uint32_t row, uint64_t count,
                                         const float *values, enum mutant_locked_row_copy_fault fault)
{
    if (fault == MUTANT_LOCKED_ROW_COPY_ONE_SHORT && count)
        count--;
    if (fault == MUTANT_LOCKED_ROW_COPY_AT_MOST_SIX && count > LOCKED_FILL_COLUMNS)
        count = LOCKED_FILL_COLUMNS;
    for (uint32_t column = 0; column < count; column++) {
        const uint32_t cell = fault == MUTANT_LOCKED_ROW_COPY_COLUMN_MAJOR ? column * LOCKED_FILL_COLUMNS + row
                                                                           : row * LOCKED_FILL_COLUMNS + column;
        if (cell < LOCKED_ROW_COPY_TABLE_CELLS)
            object->values[cell] = values[column];
    }
}

static void mutant_locked_row_copy(struct mutant_locked_table *object, uint32_t row, uint64_t count,
                                   const float *values, enum mutant_locked_row_copy_fault fault)
{
    count = (uint32_t)count;
    float early[LOCKED_ROW_COPY_EARLY];
    for (uint32_t i = 0; i < LOCKED_ROW_COPY_EARLY && i < count; i++)
        early[i] = values[i];
    void **const first_vtable = object->lock.vtable;
    if (fault == MUTANT_LOCKED_ROW_COPY_BEFORE_LOCK)
        mutant_locked_row_copy_cells(object, row, count, values, fault);
    const int32_t argument = fault == MUTANT_LOCKED_ROW_COPY_LOCK_ARGUMENT_ZERO ? 0 : LOCKED_COPY_LOCK_ARGUMENT;
    ((mutant_lock_call)object->lock.vtable[LOCKED_COPY_LOCK_SLOT])(&object->lock, argument);
    if (fault == MUTANT_LOCKED_ROW_COPY_READS_VALUES_EARLY)
        mutant_locked_row_copy_cells(object, row, count, early, fault);
    else if (fault != MUTANT_LOCKED_ROW_COPY_BEFORE_LOCK && fault != MUTANT_LOCKED_ROW_COPY_AFTER_UNLOCK)
        mutant_locked_row_copy_cells(object, row, count, values, fault);
    if (fault == MUTANT_LOCKED_ROW_COPY_NEVER_UNLOCKS)
        return;
    void **const vtable = fault == MUTANT_LOCKED_ROW_COPY_UNLOCKS_FIRST_VTABLE ? first_vtable : object->lock.vtable;
    ((mutant_unlock_call)vtable[LOCKED_COPY_UNLOCK_SLOT])(&object->lock);
    if (fault == MUTANT_LOCKED_ROW_COPY_AFTER_UNLOCK)
        mutant_locked_row_copy_cells(object, row, count, values, fault);
}

#define MUTANT_LOCKED_ROW_COPY(name, fault)                                                           \
    void bb_mutant_locked_row_copy_##name(struct mutant_locked_table *object, uint32_t row, uint64_t count, \
                                          const float *values)                                        \
    {                                                                                                 \
        mutant_locked_row_copy(object, row, count, values, fault);                                    \
    }

MUTANT_LOCKED_ROW_COPY(before_lock, MUTANT_LOCKED_ROW_COPY_BEFORE_LOCK)
MUTANT_LOCKED_ROW_COPY(after_unlock, MUTANT_LOCKED_ROW_COPY_AFTER_UNLOCK)
MUTANT_LOCKED_ROW_COPY(never_unlocks, MUTANT_LOCKED_ROW_COPY_NEVER_UNLOCKS)
MUTANT_LOCKED_ROW_COPY(unlocks_first_vtable, MUTANT_LOCKED_ROW_COPY_UNLOCKS_FIRST_VTABLE)
MUTANT_LOCKED_ROW_COPY(lock_argument_zero, MUTANT_LOCKED_ROW_COPY_LOCK_ARGUMENT_ZERO)
MUTANT_LOCKED_ROW_COPY(one_short, MUTANT_LOCKED_ROW_COPY_ONE_SHORT)
MUTANT_LOCKED_ROW_COPY(at_most_six, MUTANT_LOCKED_ROW_COPY_AT_MOST_SIX)
MUTANT_LOCKED_ROW_COPY(column_major, MUTANT_LOCKED_ROW_COPY_COLUMN_MAJOR)
MUTANT_LOCKED_ROW_COPY(reads_values_early, MUTANT_LOCKED_ROW_COPY_READS_VALUES_EARLY)

/* steps_clamped_value_by_input_flags (value_stepper_family.cpp): flags at +0x3c of the input; the
   value pointer, range, step, default and wrap byte at +0x50..+0x68, the label pointer, table and
   index at +0x70..+0x80. Each mutant gets one rule wrong. */
#define STEPPER_INCREASE 0x4u
#define STEPPER_DECREASE 0x8u
#define STEPPER_WRAP_UP 0x40u
#define STEPPER_WRAP_DOWN 0x80u
#define STEPPER_DEFAULT 0x100u
#define STEPPER_TENS 0x200u
#define STEPPER_HUNDREDS 0x400u
#define STEPPER_FAST 0x800u
#define STEPPER_TEN 10u
#define STEPPER_HUNDRED 100u

enum mutant_stepper_fault {
    MUTANT_STEPPER_IGNORES_DEFAULT,
    MUTANT_STEPPER_BOTH_DIRECTIONS_INCREASE,
    MUTANT_STEPPER_IGNORES_WRAP,
    MUTANT_STEPPER_WRAPS_WITHOUT_FLAG,
    MUTANT_STEPPER_WRAPS_WITHOUT_WRAPPING,
    MUTANT_STEPPER_UNSCALED,
    MUTANT_STEPPER_SCALES_SLOW,
    MUTANT_STEPPER_SWAPS_SCALES,
    MUTANT_STEPPER_UNSIGNED_COMPARE,
    MUTANT_STEPPER_IGNORES_NEGATIVE_STEP,
    MUTANT_STEPPER_WRAPS_BESIDE_END,
    MUTANT_STEPPER_CACHES_MAXIMUM,
    MUTANT_STEPPER_UNSIGNED_INDEX,
    MUTANT_STEPPER_LABEL_OFFSET_0,
    MUTANT_STEPPER_DEFAULT_FROM_MINIMUM,
    MUTANT_STEPPER_INCLUSIVE_END,
    MUTANT_STEPPER_WRAPS_PAST_END,
    MUTANT_STEPPER_INDEX_FROM_MINIMUM,
    MUTANT_STEPPER_WRAPS_ON_NEGATIVE_STEP,
};

struct mutant_stepper_input {
    uint8_t unknown_0x00[0x3c];
    uint32_t flags;
};

struct mutant_stepper_entry {
    int32_t unknown_0x00;
    uint32_t unknown_0x04;
    int32_t label;
    uint32_t unknown_0x0c;
};

struct mutant_stepper {
    uint8_t unknown_0x00[0x50];
    int32_t *value;
    int32_t minimum;
    int32_t maximum;
    int32_t step;
    int32_t default_value;
    uint8_t wraps;
    uint8_t unknown_0x69[7];
    int32_t *label;
    const struct mutant_stepper_entry *entries;
    int32_t index;
};

static int32_t mutant_stepper_scaled(int32_t step, uint32_t flags, enum mutant_stepper_fault fault)
{
    const _Bool swap = fault == MUTANT_STEPPER_SWAPS_SCALES;
    const uint32_t hundreds = (flags & STEPPER_HUNDREDS) ? (swap ? STEPPER_TEN : STEPPER_HUNDRED) : 1u;
    const uint32_t tens = (flags & STEPPER_TENS) ? (swap ? STEPPER_HUNDRED : STEPPER_TEN) : 1u;
    return (int32_t)(hundreds * (uint32_t)step * tens);
}

static _Bool mutant_stepper_past(int32_t next, int32_t end, _Bool up, enum mutant_stepper_fault fault)
{
    if (fault == MUTANT_STEPPER_UNSIGNED_COMPARE)
        return up ? (uint32_t)next > (uint32_t)end : (uint32_t)next < (uint32_t)end;
    if (fault == MUTANT_STEPPER_INCLUSIVE_END)
        return up ? next >= end : next <= end;
    return up ? next > end : next < end;
}

static void mutant_stepper_step(struct mutant_stepper *stepper, const struct mutant_stepper_input *input,
                                enum mutant_stepper_fault fault)
{
    const int32_t cached_maximum = stepper->maximum;
    int32_t *value = stepper->value;
    const uint32_t flags = input->flags;
    const _Bool up = (flags & STEPPER_INCREASE) != 0;
    const _Bool down = (flags & STEPPER_DECREASE) != 0;
    if ((flags & STEPPER_DEFAULT) && fault != MUTANT_STEPPER_IGNORES_DEFAULT) {
        *value = fault == MUTANT_STEPPER_DEFAULT_FROM_MINIMUM ? stepper->minimum : stepper->default_value;
    } else if (fault == MUTANT_STEPPER_BOTH_DIRECTIONS_INCREASE ? (up || down) : up != down) {
        const int32_t minimum = stepper->minimum;
        const int32_t maximum = stepper->maximum;
        int32_t step = stepper->step;
        const _Bool fast = (flags & STEPPER_FAST) != 0 || fault == MUTANT_STEPPER_SCALES_SLOW;
        if (fast && fault != MUTANT_STEPPER_UNSCALED)
            step = mutant_stepper_scaled(step, flags, fault);
        const int32_t current = *value;
        const int32_t end = up ? maximum : minimum;
        const int32_t other_end = up ? minimum : maximum;
        _Bool may_wrap = stepper->wraps && (flags & (up ? STEPPER_WRAP_UP : STEPPER_WRAP_DOWN));
        if (fault == MUTANT_STEPPER_IGNORES_WRAP)
            may_wrap = 0;
        else if (fault == MUTANT_STEPPER_WRAPS_WITHOUT_FLAG)
            may_wrap = stepper->wraps != 0;
        else if (fault == MUTANT_STEPPER_WRAPS_WITHOUT_WRAPPING)
            may_wrap = (flags & (up ? STEPPER_WRAP_UP : STEPPER_WRAP_DOWN)) != 0;
        int32_t next = (int32_t)(up ? (uint32_t)current + (uint32_t)step : (uint32_t)current - (uint32_t)step);
        const _Bool negative = step < 0 && fault != MUTANT_STEPPER_IGNORES_NEGATIVE_STEP;
        if (mutant_stepper_past(next, end, up, fault) || negative) {
            _Bool at_end = fault == MUTANT_STEPPER_WRAPS_BESIDE_END || current == end;
            if (fault == MUTANT_STEPPER_WRAPS_PAST_END)
                at_end = up ? current >= end : current <= end;
            else if (fault == MUTANT_STEPPER_WRAPS_ON_NEGATIVE_STEP)
                at_end = at_end || step < 0;
            next = may_wrap && at_end ? other_end : end;
        }
        *value = next;
    }
    const int32_t index = stepper->index;
    const int32_t maximum = fault == MUTANT_STEPPER_CACHES_MAXIMUM ? cached_maximum : stepper->maximum;
    const _Bool in_range = fault == MUTANT_STEPPER_UNSIGNED_INDEX ? (uint32_t)index <= (uint32_t)maximum
                                                                   : index >= (fault == MUTANT_STEPPER_INDEX_FROM_MINIMUM ? stepper->minimum : 0) && index <= maximum;
    if (in_range)
        *stepper->label = fault == MUTANT_STEPPER_LABEL_OFFSET_0 ? stepper->entries[index].unknown_0x00
                                                                 : stepper->entries[index].label;
}

#define MUTANT_STEPPER(name, fault)                                                                           \
    void bb_mutant_value_stepper_##name(struct mutant_stepper *stepper, const struct mutant_stepper_input *input) \
    {                                                                                                         \
        mutant_stepper_step(stepper, input, fault);                                                           \
    }

MUTANT_STEPPER(ignores_default, MUTANT_STEPPER_IGNORES_DEFAULT)
MUTANT_STEPPER(both_directions_increase, MUTANT_STEPPER_BOTH_DIRECTIONS_INCREASE)
MUTANT_STEPPER(ignores_wrap, MUTANT_STEPPER_IGNORES_WRAP)
MUTANT_STEPPER(wraps_without_flag, MUTANT_STEPPER_WRAPS_WITHOUT_FLAG)
MUTANT_STEPPER(wraps_without_wrapping, MUTANT_STEPPER_WRAPS_WITHOUT_WRAPPING)
MUTANT_STEPPER(unscaled, MUTANT_STEPPER_UNSCALED)
MUTANT_STEPPER(scales_slow, MUTANT_STEPPER_SCALES_SLOW)
MUTANT_STEPPER(swaps_scales, MUTANT_STEPPER_SWAPS_SCALES)
MUTANT_STEPPER(unsigned_compare, MUTANT_STEPPER_UNSIGNED_COMPARE)
MUTANT_STEPPER(ignores_negative_step, MUTANT_STEPPER_IGNORES_NEGATIVE_STEP)
MUTANT_STEPPER(wraps_beside_end, MUTANT_STEPPER_WRAPS_BESIDE_END)
MUTANT_STEPPER(caches_maximum, MUTANT_STEPPER_CACHES_MAXIMUM)
MUTANT_STEPPER(unsigned_index, MUTANT_STEPPER_UNSIGNED_INDEX)
MUTANT_STEPPER(label_offset_0, MUTANT_STEPPER_LABEL_OFFSET_0)
MUTANT_STEPPER(default_from_minimum, MUTANT_STEPPER_DEFAULT_FROM_MINIMUM)
MUTANT_STEPPER(inclusive_end, MUTANT_STEPPER_INCLUSIVE_END)
MUTANT_STEPPER(wraps_past_end, MUTANT_STEPPER_WRAPS_PAST_END)
MUTANT_STEPPER(index_from_minimum, MUTANT_STEPPER_INDEX_FROM_MINIMUM)
MUTANT_STEPPER(wraps_on_negative_step, MUTANT_STEPPER_WRAPS_ON_NEGATIVE_STEP)

/* The paired slot family (passes_0x100_and_0x108_to_slot_0x70_of_0x110_and_0x118): each value
   (+0x100, +0x108) to slot +0x70 of its target (+0x110, +0x118), the first first, the second
   call's result returned. These cross the values, swap the order, return the first result,
   skip the first call, or read the second pair before the first call. */
#define MUTANT_TAKE_SLOT 0x70u
struct mutant_values_and_targets {
    uint8_t unknown_0x000[0x100];
    void *first_value;
    void *second_value;
    void *first_target;
    void *second_target;
};
typedef uint64_t (*mutant_take_fn)(void *target, void *value);

static uint64_t mutant_take(void *target, void *value)
{
    const uint8_t *table = *(const uint8_t *const *)target;
    return (*(const mutant_take_fn *)(table + MUTANT_TAKE_SLOT))(target, value);
}

uint64_t bb_mutant_passes_values_crossed_to_slot_0x70(struct mutant_values_and_targets *object)
{
    mutant_take(object->first_target, object->second_value);
    return mutant_take(object->second_target, object->first_value);
}

uint64_t bb_mutant_calls_second_target_first_slot_0x70(struct mutant_values_and_targets *object)
{
    uint64_t result = mutant_take(object->second_target, object->second_value);
    mutant_take(object->first_target, object->first_value);
    return result;
}

uint64_t bb_mutant_returns_first_slot_0x70_result(struct mutant_values_and_targets *object)
{
    uint64_t result = mutant_take(object->first_target, object->first_value);
    mutant_take(object->second_target, object->second_value);
    return result;
}

uint64_t bb_mutant_calls_only_second_target_slot_0x70(struct mutant_values_and_targets *object)
{
    return mutant_take(object->second_target, object->second_value);
}

uint64_t bb_mutant_reads_second_pair_before_first_slot_0x70(struct mutant_values_and_targets *object)
{
    void *second_target = object->second_target;
    void *second_value = object->second_value;
    mutant_take(object->first_target, object->first_value);
    return mutant_take(second_target, second_value);
}

/* returns_largest_of_float_values_at_0x10 and returns_smallest_of_float_values_at_0x10
   (float_values_extremes_family.cpp): count floats at +0x10 (count at +0x18) and a kind from
   vtable slot 0x88 (argument 0); kinds 6 and 7 keep the smallest and largest at index count * 3
   and count * 3 + 1. */
struct mutant_float_values;
struct mutant_float_values_vtable {
    void *unknown_slots[17];
    int32_t (*kind)(struct mutant_float_values *, int32_t);
};
struct mutant_float_values {
    const struct mutant_float_values_vtable *vtable;
    void *unknown_0x08;
    const float *values;
    int32_t count;
};

enum { MUTANT_FLOAT_STRIDE = 3, MUTANT_FLOAT_WRONG_STRIDE = 2 };

enum mutant_float_extreme_error {
    MUTANT_FLOAT_EXTREME_LATER_TIE,       /* a tie or NaN takes the later value */
    MUTANT_FLOAT_EXTREME_LIBRARY,         /* fmaxf/fminf: a NaN loses to a number */
    MUTANT_FLOAT_EXTREME_OTHER_STORED,    /* reads the other stored extreme */
    MUTANT_FLOAT_EXTREME_KIND_6_ONLY,     /* kind 7 scans */
    MUTANT_FLOAT_EXTREME_KIND_ARGUMENT,   /* asks the kind with 1 */
    MUTANT_FLOAT_EXTREME_ZERO_COUNT,      /* a count below 1 gives 0 */
    MUTANT_FLOAT_EXTREME_STRIDE_2,        /* stored extremes at count * 2 */
    MUTANT_FLOAT_EXTREME_MISSES_LAST,     /* stops before the last value */
    MUTANT_FLOAT_EXTREME_COUNT_FIRST,     /* reads the count before the kind call */
    MUTANT_FLOAT_EXTREME_VALUES_FIRST,    /* reads the values pointer before the kind call */
};

static float mutant_float_extreme(struct mutant_float_values *object, int largest, enum mutant_float_extreme_error error)
{
    const int32_t early_count = object->count;
    const float *const early_values = object->values;
    const int32_t kind = object->vtable->kind(object, error == MUTANT_FLOAT_EXTREME_KIND_ARGUMENT ? 1 : 0);
    const int32_t count = error == MUTANT_FLOAT_EXTREME_COUNT_FIRST ? early_count : object->count;
    const float *const values = error == MUTANT_FLOAT_EXTREME_VALUES_FIRST ? early_values : object->values;
    const int stored = error == MUTANT_FLOAT_EXTREME_KIND_6_ONLY ? kind == 6 : (kind & ~1) == 6;
    if (stored) {
        const int which = error == MUTANT_FLOAT_EXTREME_OTHER_STORED ? !largest : largest;
        return values[count * (error == MUTANT_FLOAT_EXTREME_STRIDE_2 ? MUTANT_FLOAT_WRONG_STRIDE : MUTANT_FLOAT_STRIDE) + which];
    }
    if (error == MUTANT_FLOAT_EXTREME_ZERO_COUNT && count < 1)
        return 0.0f;
    float best = values[0];
    const int32_t end = error == MUTANT_FLOAT_EXTREME_MISSES_LAST ? count - 1 : count;
    for (int32_t i = 1; i < end; i++) {
        const float value = values[i];
        if (error == MUTANT_FLOAT_EXTREME_LIBRARY)
            best = largest ? __builtin_fmaxf(value, best) : __builtin_fminf(value, best);
        else if (error == MUTANT_FLOAT_EXTREME_LATER_TIE)
            best = largest ? (value >= best || value != value ? value : best) : (value <= best || value != value ? value : best);
        else
            best = largest ? (value > best ? value : best) : (value < best ? value : best);
    }
    return best;
}

float bb_mutant_largest_keeps_later_tie(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_LATER_TIE); }
float bb_mutant_largest_fmax(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_LIBRARY); }
float bb_mutant_largest_stored_minimum(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_OTHER_STORED); }
float bb_mutant_largest_kind_6_only(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_KIND_6_ONLY); }
float bb_mutant_largest_kind_argument_one(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_KIND_ARGUMENT); }
float bb_mutant_largest_scan_from_zero_count(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_ZERO_COUNT); }
float bb_mutant_largest_stored_stride_2(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_STRIDE_2); }
float bb_mutant_largest_misses_last(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_MISSES_LAST); }
float bb_mutant_smallest_keeps_later_tie(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_LATER_TIE); }
float bb_mutant_smallest_fmin(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_LIBRARY); }
float bb_mutant_smallest_stored_maximum(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_OTHER_STORED); }
float bb_mutant_smallest_kind_6_only(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_KIND_6_ONLY); }
float bb_mutant_smallest_kind_argument_one(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_KIND_ARGUMENT); }
float bb_mutant_smallest_scan_from_zero_count(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_ZERO_COUNT); }
float bb_mutant_smallest_stored_stride_2(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_STRIDE_2); }
float bb_mutant_smallest_misses_last(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_MISSES_LAST); }
float bb_mutant_largest_reads_count_first(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_COUNT_FIRST); }
float bb_mutant_largest_reads_values_first(struct mutant_float_values *o) { return mutant_float_extreme(o, 1, MUTANT_FLOAT_EXTREME_VALUES_FIRST); }
float bb_mutant_smallest_reads_count_first(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_COUNT_FIRST); }
float bb_mutant_smallest_reads_values_first(struct mutant_float_values *o) { return mutant_float_extreme(o, 0, MUTANT_FLOAT_EXTREME_VALUES_FIRST); }

/* resets_attachment_and_allocates_kind_sized_dword_storage (kind_sized_storage.cpp): clears the
   attachment's state (+0x20) and pointer (+0x28), stores the count, then allocates. */
uint8_t bb_mutant_kind_storage_reset_keeps_state(struct kind_storage *object, int32_t count)
{
    object->attachment = 0;
    object->count = count;
    return kind_storage_allocate_with(object, KIND_RIGHT);
}

uint8_t bb_mutant_kind_storage_reset_keeps_attachment(struct kind_storage *object, int32_t count)
{
    object->attachment_state = 0;
    object->count = count;
    return kind_storage_allocate_with(object, KIND_RIGHT);
}

uint8_t bb_mutant_kind_storage_reset_after_allocate(struct kind_storage *object, int32_t count)
{
    object->count = count;
    const uint8_t allocated = kind_storage_allocate_with(object, KIND_RIGHT);
    object->attachment_state = 0;
    object->attachment = 0;
    return allocated;
}

uint8_t bb_mutant_kind_storage_reset_keeps_count(struct kind_storage *object, int32_t count)
{
    (void)count;
    object->attachment_state = 0;
    object->attachment = 0;
    return kind_storage_allocate_with(object, KIND_RIGHT);
}

/* stores_entry_by_key_at_0x28 (keyed_store_and_layout_block.cpp): find the 16-byte key in the tree
   at +0x28 (end node at +0x30) through 0x02e3b0f0, insert an entry with no data through 0x02e3b210
   when absent, then store the data (+0x20) and the size (+0x28) in the node; returns 0. */
#define PLAIN_STORE_FIND 0x02e3b0f0u
#define PLAIN_STORE_INSERT 0x02e3b210u
#define PLAIN_STORE_TREE 0x28
#define PLAIN_STORE_WRONG_TREE 0x30
#define PLAIN_STORE_END_FROM_TREE 0x8
#define PLAIN_STORE_KEY_SIZE 16

struct plain_store_node {
    uint8_t unknown_0x00[0x20];
    const void *data;
    uint32_t size;
};
struct plain_store_iterator {
    uint8_t unknown_0x00[0x10];
    struct plain_store_node *node;
    uint8_t inserted;
};
struct plain_store_entry {
    uint8_t key[PLAIN_STORE_KEY_SIZE];
    const void *data;
    uint32_t size;
};
typedef void (*plain_store_find)(struct plain_store_iterator *, void *, const void *);
typedef void (*plain_store_insert)(struct plain_store_iterator *, void *, const struct plain_store_entry *);

enum plain_store_error {
    PLAIN_STORE_RIGHT, PLAIN_STORE_TREE_AT_0X30, PLAIN_STORE_END_AT_0X38, PLAIN_STORE_ALWAYS_INSERTS,
    PLAIN_STORE_NEVER_INSERTS, PLAIN_STORE_ENTRY_WITH_DATA, PLAIN_STORE_WIDE_SIZE, PLAIN_STORE_RETURNS_ONE,
    PLAIN_STORE_END_FIRST,   /* reads the end node before the lookup */
};

static uint32_t mutant_plain_store(uint8_t *store, const uint8_t *key, uint64_t size, const void *data,
                                   enum plain_store_error error)
{
    uint8_t *tree = store + (error == PLAIN_STORE_TREE_AT_0X30 ? PLAIN_STORE_WRONG_TREE : PLAIN_STORE_TREE);
    const unsigned end_offset = (error == PLAIN_STORE_END_AT_0X38 ? PLAIN_STORE_WRONG_TREE : PLAIN_STORE_TREE) + PLAIN_STORE_END_FROM_TREE;
    struct plain_store_node *end;
    if (error == PLAIN_STORE_END_FIRST)
        __builtin_memcpy(&end, store + end_offset, sizeof end);
    struct plain_store_iterator found;
    ((plain_store_find)rt_guest(PLAIN_STORE_FIND))(&found, tree, key);
    if (error != PLAIN_STORE_END_FIRST)
        __builtin_memcpy(&end, store + end_offset, sizeof end);
    if (error == PLAIN_STORE_ALWAYS_INSERTS || (found.node == end && error != PLAIN_STORE_NEVER_INSERTS)) {
        struct plain_store_entry entry = {{0}, 0, 0};
        __builtin_memcpy(entry.key, key, PLAIN_STORE_KEY_SIZE);
        if (error == PLAIN_STORE_ENTRY_WITH_DATA) {
            entry.data = data;
            entry.size = (uint32_t)size;
        }
        struct plain_store_iterator inserted;
        ((plain_store_insert)rt_guest(PLAIN_STORE_INSERT))(&inserted, tree, &entry);
        found.node = inserted.node;
    }
    found.node->data = data;
    if (error == PLAIN_STORE_WIDE_SIZE)
        __builtin_memcpy(&found.node->size, &size, sizeof size);
    else
        found.node->size = (uint32_t)size;
    return error == PLAIN_STORE_RETURNS_ONE;
}

uint32_t bb_mutant_plain_store_reads_end_first(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_END_FIRST); }
uint32_t bb_mutant_plain_store_tree_at_0x30(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_TREE_AT_0X30); }
uint32_t bb_mutant_plain_store_end_at_0x38(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_END_AT_0X38); }
uint32_t bb_mutant_plain_store_always_inserts(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_ALWAYS_INSERTS); }
uint32_t bb_mutant_plain_store_never_inserts(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_NEVER_INSERTS); }
uint32_t bb_mutant_plain_store_entry_with_data(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_ENTRY_WITH_DATA); }
uint32_t bb_mutant_plain_store_wide_size(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_WIDE_SIZE); }
uint32_t bb_mutant_plain_store_returns_one(uint8_t *s, const uint8_t *k, uint64_t n, const void *d) { return mutant_plain_store(s, k, n, d, PLAIN_STORE_RETURNS_ONE); }

/* deletes_entry_storage_owner_with_vtable_0x057045e0: the destructor above, then the owner handed
   back to the thread's allocator (holder at the thread-local offset 0x057e40f8 holds, allocator at
   +0x58, sized free in slot 0x18) with its allocation size (+0xa) or 0x50 for 0xffff. */
#define MUTANT_ENTRY_OWNER_THREAD_SLOT 0x057e40f8u
#define MUTANT_ENTRY_OWNER_HOLDER_ALLOCATOR 0x58
#define MUTANT_ENTRY_OWNER_FREE_SLOT 3
#define MUTANT_ENTRY_OWNER_SIZE_AT 0xa
#define MUTANT_ENTRY_OWNER_SIZE_DEFAULT 0xffffu
#define MUTANT_ENTRY_OWNER_SIZE 0x50u
#define MUTANT_ENTRY_OWNER_WRONG_SIZE 0x48u

typedef uint64_t (*mutant_entry_owner_free)(void *allocator, void *object, uint64_t size);

static void **mutant_entry_owner_allocator(void)
{
    uint8_t *thread;
    __asm__ volatile("movq %%gs:0, %0" : "=r"(thread));
    int64_t offset;
    __builtin_memcpy(&offset, rt_guest(MUTANT_ENTRY_OWNER_THREAD_SLOT), sizeof offset);
    uint8_t *holder;
    __builtin_memcpy(&holder, thread + offset, sizeof holder);
    void **allocator;
    __builtin_memcpy(&allocator, holder + MUTANT_ENTRY_OWNER_HOLDER_ALLOCATOR, sizeof allocator);
    return allocator;
}

static uint32_t mutant_entry_owner_bytes(const void *object, uint32_t class_size, int ignore_own_size)
{
    uint16_t size;
    __builtin_memcpy(&size, (const uint8_t *)object + MUTANT_ENTRY_OWNER_SIZE_AT, sizeof size);
    return size != MUTANT_ENTRY_OWNER_SIZE_DEFAULT && !ignore_own_size ? size : class_size;
}

static uint64_t mutant_entry_owner_free_with(void **allocator, void *object, uint32_t bytes)
{
    void **vtable = (void **)allocator[0];
    return ((mutant_entry_owner_free)vtable[MUTANT_ENTRY_OWNER_FREE_SLOT])(allocator, object, bytes);
}

static uint64_t mutant_entry_owner_thread_free(void *object, uint32_t class_size, int ignore_own_size)
{
    void **allocator = mutant_entry_owner_allocator();
    return mutant_entry_owner_free_with(allocator, object, mutant_entry_owner_bytes(object, class_size, ignore_own_size));
}

uint64_t bb_mutant_entry_owner_delete_frees_first(struct mutant_entry_storage_owner *owner)
{
    const uint64_t freed = mutant_entry_owner_thread_free(owner, MUTANT_ENTRY_OWNER_SIZE, 0);
    mutant_entry_storage(owner, 0, 0, 0, 1);
    return freed;
}

uint64_t bb_mutant_entry_owner_delete_skips_destroy(struct mutant_entry_storage_owner *owner)
{
    return mutant_entry_owner_thread_free(owner, MUTANT_ENTRY_OWNER_SIZE, 0);
}

uint64_t bb_mutant_entry_owner_delete_skips_free(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 0, 0, 0, 1);
    return 0;
}

uint64_t bb_mutant_entry_owner_delete_class_size_0x48(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 0, 0, 0, 1);
    return mutant_entry_owner_thread_free(owner, MUTANT_ENTRY_OWNER_WRONG_SIZE, 0);
}

uint64_t bb_mutant_entry_owner_delete_ignores_own_size(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 0, 0, 0, 1);
    return mutant_entry_owner_thread_free(owner, MUTANT_ENTRY_OWNER_SIZE, 1);
}

uint64_t bb_mutant_entry_owner_delete_keeps_count(struct mutant_entry_storage_owner *owner)
{
    mutant_entry_storage(owner, 0, 0, 0, 0);
    return mutant_entry_owner_thread_free(owner, MUTANT_ENTRY_OWNER_SIZE, 0);
}

/* These read the allocation size, or the thread allocator, before the destructor runs. */
uint64_t bb_mutant_entry_owner_delete_reads_size_first(struct mutant_entry_storage_owner *owner)
{
    const uint32_t bytes = mutant_entry_owner_bytes(owner, MUTANT_ENTRY_OWNER_SIZE, 0);
    mutant_entry_storage(owner, 0, 0, 0, 1);
    return mutant_entry_owner_free_with(mutant_entry_owner_allocator(), owner, bytes);
}

uint64_t bb_mutant_entry_owner_delete_reads_allocator_first(struct mutant_entry_storage_owner *owner)
{
    void **allocator = mutant_entry_owner_allocator();
    mutant_entry_storage(owner, 0, 0, 0, 1);
    return mutant_entry_owner_free_with(allocator, owner, mutant_entry_owner_bytes(owner, MUTANT_ENTRY_OWNER_SIZE, 0));
}

/* clears_0x28_then_tail_calls_0x027520e0, clears_0x20_then_tail_calls_0x02757b10 and
   clears_0x20_then_tail_calls_0x02757c60 (clear_then_tail_call_families.cpp): clear a qword field,
   then call a fixed function with the object. Each mutant gets the field, the width, the callee
   or the order wrong. */
enum mutant_clear_call_order { MUTANT_CLEAR_FIRST, MUTANT_CALL_FIRST };
enum { MUTANT_FIELD_0X20 = 0x20, MUTANT_FIELD_0X28 = 0x28, MUTANT_QWORD = 8, MUTANT_DWORD = 4 };
enum { MUTANT_CALLEE_0X027520E0 = 0x027520e0, MUTANT_CALLEE_0X02757B10 = 0x02757b10, MUTANT_CALLEE_0X02757C60 = 0x02757c60 };
typedef void mutant_clear_callee(uint8_t *object);

static void mutant_clear_then_call(uint8_t *object, unsigned field, unsigned width, uint32_t callee,
                                   enum mutant_clear_call_order order)
{
    const uint64_t zero = 0;
    if (order == MUTANT_CALL_FIRST)
        ((mutant_clear_callee *)rt_guest(callee))(object);
    __builtin_memcpy(object + field, &zero, width);
    if (order == MUTANT_CLEAR_FIRST)
        ((mutant_clear_callee *)rt_guest(callee))(object);
}

#define MUTANT_CLEAR_CALL(name, field, width, callee, order) \
    void bb_mutant_##name(uint8_t *object) { mutant_clear_then_call(object, field, width, callee, order); }

MUTANT_CLEAR_CALL(clear_0x28_after_calling_0x027520e0, MUTANT_FIELD_0X28, MUTANT_QWORD, MUTANT_CALLEE_0X027520E0, MUTANT_CALL_FIRST)
MUTANT_CLEAR_CALL(clear_0x20_then_call_0x027520e0, MUTANT_FIELD_0X20, MUTANT_QWORD, MUTANT_CALLEE_0X027520E0, MUTANT_CLEAR_FIRST)
MUTANT_CLEAR_CALL(clear_0x28_then_call_0x02757b10, MUTANT_FIELD_0X28, MUTANT_QWORD, MUTANT_CALLEE_0X02757B10, MUTANT_CLEAR_FIRST)
MUTANT_CLEAR_CALL(clear_dword_0x28_then_call_0x027520e0, MUTANT_FIELD_0X28, MUTANT_DWORD, MUTANT_CALLEE_0X027520E0, MUTANT_CLEAR_FIRST)
MUTANT_CLEAR_CALL(clear_0x20_after_calling_0x02757b10, MUTANT_FIELD_0X20, MUTANT_QWORD, MUTANT_CALLEE_0X02757B10, MUTANT_CALL_FIRST)
MUTANT_CLEAR_CALL(clear_0x20_then_call_0x02757c60, MUTANT_FIELD_0X20, MUTANT_QWORD, MUTANT_CALLEE_0X02757C60, MUTANT_CLEAR_FIRST)
MUTANT_CLEAR_CALL(clear_dword_0x20_then_call_0x02757b10, MUTANT_FIELD_0X20, MUTANT_DWORD, MUTANT_CALLEE_0X02757B10, MUTANT_CLEAR_FIRST)
MUTANT_CLEAR_CALL(clear_0x20_after_calling_0x02757c60, MUTANT_FIELD_0X20, MUTANT_QWORD, MUTANT_CALLEE_0X02757C60, MUTANT_CALL_FIRST)
MUTANT_CLEAR_CALL(clear_0x28_then_call_0x02757c60, MUTANT_FIELD_0X28, MUTANT_QWORD, MUTANT_CALLEE_0X02757C60, MUTANT_CLEAR_FIRST)
MUTANT_CLEAR_CALL(clear_0x20_then_call_0x02757b10, MUTANT_FIELD_0X20, MUTANT_QWORD, MUTANT_CALLEE_0X02757B10, MUTANT_CLEAR_FIRST)
MUTANT_CLEAR_CALL(clear_dword_0x20_then_call_0x02757c60, MUTANT_FIELD_0X20, MUTANT_DWORD, MUTANT_CALLEE_0X02757C60, MUTANT_CLEAR_FIRST)

/* contains_key_in_list_at_0x30 (keyed_list_contains_family.cpp): the first node at +0x30, the next
   at +0x10 (previous at +0x8), a 32-bit key at +0x18. */
enum mutant_list_contains_error {
    MUTANT_CONTAINS_SKIPS_HEAD, MUTANT_CONTAINS_SKIPS_TAIL, MUTANT_CONTAINS_WIDE_KEY, MUTANT_CONTAINS_FOLLOWS_PREVIOUS,
    MUTANT_CONTAINS_HEAD_AT_0X38, MUTANT_CONTAINS_KEY_AT_0X1C, MUTANT_CONTAINS_LOW_16_BITS,
};
enum { MUTANT_CONTAINS_HEAD = 0x30, MUTANT_CONTAINS_WRONG_HEAD = 0x38, MUTANT_CONTAINS_NEXT = 0x10,
       MUTANT_CONTAINS_PREVIOUS = 0x8, MUTANT_CONTAINS_KEY = 0x18, MUTANT_CONTAINS_WRONG_KEY = 0x1c,
       MUTANT_CONTAINS_LOW_MASK = 0xffff };

static uint8_t *mutant_contains_link(const uint8_t *node, unsigned offset)
{
    uint8_t *link;
    __builtin_memcpy(&link, node + offset, sizeof link);
    return link;
}

static uint8_t mutant_list_contains(const uint8_t *list, uint64_t key, enum mutant_list_contains_error error)
{
    const unsigned link = error == MUTANT_CONTAINS_FOLLOWS_PREVIOUS ? MUTANT_CONTAINS_PREVIOUS : MUTANT_CONTAINS_NEXT;
    const unsigned key_at = error == MUTANT_CONTAINS_KEY_AT_0X1C ? MUTANT_CONTAINS_WRONG_KEY : MUTANT_CONTAINS_KEY;
    uint8_t *node = mutant_contains_link(list, error == MUTANT_CONTAINS_HEAD_AT_0X38 ? MUTANT_CONTAINS_WRONG_HEAD : MUTANT_CONTAINS_HEAD);
    if (error == MUTANT_CONTAINS_SKIPS_HEAD && node)
        node = mutant_contains_link(node, link);
    for (; node; node = mutant_contains_link(node, link)) {
        if (error == MUTANT_CONTAINS_SKIPS_TAIL && !mutant_contains_link(node, link))
            break;
        uint64_t node_key = 0;
        __builtin_memcpy(&node_key, node + key_at, error == MUTANT_CONTAINS_WIDE_KEY ? sizeof(uint64_t) : sizeof(uint32_t));
        const uint64_t wanted = error == MUTANT_CONTAINS_WIDE_KEY ? key : (uint32_t)key;
        if (error == MUTANT_CONTAINS_LOW_16_BITS ? (node_key & MUTANT_CONTAINS_LOW_MASK) == (wanted & MUTANT_CONTAINS_LOW_MASK)
                                                 : node_key == wanted)
            return 1;
    }
    return 0;
}

uint8_t bb_mutant_list_contains_skips_head(const uint8_t *l, uint64_t k) { return mutant_list_contains(l, k, MUTANT_CONTAINS_SKIPS_HEAD); }
uint8_t bb_mutant_list_contains_skips_tail(const uint8_t *l, uint64_t k) { return mutant_list_contains(l, k, MUTANT_CONTAINS_SKIPS_TAIL); }
uint8_t bb_mutant_list_contains_wide_key(const uint8_t *l, uint64_t k) { return mutant_list_contains(l, k, MUTANT_CONTAINS_WIDE_KEY); }
uint8_t bb_mutant_list_contains_follows_previous(const uint8_t *l, uint64_t k) { return mutant_list_contains(l, k, MUTANT_CONTAINS_FOLLOWS_PREVIOUS); }
uint8_t bb_mutant_list_contains_head_at_0x38(const uint8_t *l, uint64_t k) { return mutant_list_contains(l, k, MUTANT_CONTAINS_HEAD_AT_0X38); }
uint8_t bb_mutant_list_contains_key_at_0x1c(const uint8_t *l, uint64_t k) { return mutant_list_contains(l, k, MUTANT_CONTAINS_KEY_AT_0X1C); }
uint8_t bb_mutant_list_contains_low_16_bits(const uint8_t *l, uint64_t k) { return mutant_list_contains(l, k, MUTANT_CONTAINS_LOW_16_BITS); }

/* rekeys_entry_in_sorted_list_at_0x30: the same lists (head +0x30, previous +0x8, next +0x10, key
   +0x18), kept in unsigned key order with unused nodes (key all ones). Each mutant gets one rule
   wrong. */
struct mutant_keyed_node {
    uint64_t unknown_0x00;
    struct mutant_keyed_node *previous;
    struct mutant_keyed_node *next;
    uint32_t key;
};
struct mutant_keyed_list {
    uint8_t unknown_0x00[MUTANT_CONTAINS_HEAD];
    struct mutant_keyed_node *head;
};
#define MUTANT_REKEY_UNUSED 0xffffffffu
enum mutant_rekey_fault {
    MUTANT_REKEY_IGNORES_NEW_KEY,
    MUTANT_REKEY_FINDS_UNUSED,
    MUTANT_REKEY_INSERTS_BEFORE_UNUSED,
    MUTANT_REKEY_SIGNED_ORDER,
    MUTANT_REKEY_KEEPS_LINKS,
    MUTANT_REKEY_LEAVES_NEXT_PREVIOUS,
    MUTANT_REKEY_INSERTS_AFTER_GREATER,
    MUTANT_REKEY_UPDATES_HEAD,
    MUTANT_REKEY_SKIPS_TAIL_LINK,
    MUTANT_REKEY_APPENDS_AFTER_LAST_USED,
};

static _Bool mutant_rekey_greater(uint32_t key, uint32_t new_key, enum mutant_rekey_fault fault)
{
    if (fault != MUTANT_REKEY_INSERTS_BEFORE_UNUSED && key == MUTANT_REKEY_UNUSED)
        return 0;
    return fault == MUTANT_REKEY_SIGNED_ORDER ? (int32_t)key > (int32_t)new_key : key > new_key;
}

static void mutant_rekey(struct mutant_keyed_list *list, uint32_t old_key, uint32_t new_key, enum mutant_rekey_fault fault)
{
    struct mutant_keyed_node *head = list->head;
    _Bool has_old = 0, has_new = 0;
    for (struct mutant_keyed_node *node = head; node; node = node->next) {
        has_old |= node->key == old_key;
        has_new |= node->key == new_key;
    }
    if ((has_new && fault != MUTANT_REKEY_IGNORES_NEW_KEY) || !has_old)
        return;
    struct mutant_keyed_node *node = head;
    while (node && ((fault != MUTANT_REKEY_FINDS_UNUSED && node->key == MUTANT_REKEY_UNUSED) || node->key != old_key))
        node = node->next;
    if (!node)
        return;
    if (node->previous)
        node->previous->next = node->next;
    else if (fault == MUTANT_REKEY_UPDATES_HEAD)
        list->head = node->next;
    if (node->next && fault != MUTANT_REKEY_LEAVES_NEXT_PREVIOUS)
        node->next->previous = node->previous;
    if (fault != MUTANT_REKEY_KEEPS_LINKS) {
        node->previous = 0;
        node->next = 0;
    }
    node->key = new_key;
    struct mutant_keyed_node *previous = 0;
    for (struct mutant_keyed_node *at = head; at; previous = at, at = at->next) {
        if (mutant_rekey_greater(at->key, new_key, fault)) {
            if (fault == MUTANT_REKEY_INSERTS_AFTER_GREATER) {
                node->next = at->next;
                if (at->next)
                    at->next->previous = node;
                at->next = node;
                node->previous = at;
                return;
            }
            if (previous)
                previous->next = node;
            at->previous = node;
            node->previous = previous;
            node->next = at;
            return;
        }
        if (fault == MUTANT_REKEY_APPENDS_AFTER_LAST_USED && at->key != MUTANT_REKEY_UNUSED && at->next
            && at->next->key == MUTANT_REKEY_UNUSED && !at->next->next) {
            /* Links after the last used node instead of after a trailing unused one. */
            node->next = at->next;
            at->next->previous = node;
            at->next = node;
            node->previous = at;
            return;
        }
        if (!at->next) {
            at->next = node;
            if (fault != MUTANT_REKEY_SKIPS_TAIL_LINK)
                node->previous = at;
            return;
        }
    }
}

#define MUTANT_REKEY(name, fault)                                                                    \
    void bb_mutant_list_rekey_##name(struct mutant_keyed_list *list, uint32_t old_key, uint32_t new_key) \
    {                                                                                                \
        mutant_rekey(list, old_key, new_key, fault);                                                 \
    }

MUTANT_REKEY(ignores_new_key, MUTANT_REKEY_IGNORES_NEW_KEY)
MUTANT_REKEY(finds_unused, MUTANT_REKEY_FINDS_UNUSED)
MUTANT_REKEY(inserts_before_unused, MUTANT_REKEY_INSERTS_BEFORE_UNUSED)
MUTANT_REKEY(signed_order, MUTANT_REKEY_SIGNED_ORDER)
MUTANT_REKEY(keeps_links, MUTANT_REKEY_KEEPS_LINKS)
MUTANT_REKEY(leaves_next_previous, MUTANT_REKEY_LEAVES_NEXT_PREVIOUS)
MUTANT_REKEY(inserts_after_greater, MUTANT_REKEY_INSERTS_AFTER_GREATER)
MUTANT_REKEY(updates_head, MUTANT_REKEY_UPDATES_HEAD)
MUTANT_REKEY(skips_tail_link, MUTANT_REKEY_SKIPS_TAIL_LINK)
MUTANT_REKEY(appends_after_last_used, MUTANT_REKEY_APPENDS_AFTER_LAST_USED)

/* passes_object_at_0x05962fd8_and_zero_to_0x01b74690: 0x01b74690 with the object the global
   0x05962fd8 points at and 0. */
enum { MUTANT_GLOBAL_PASS_SLOT = 0x05962fd8, MUTANT_GLOBAL_PASS_CALLEE = 0x01b74690 };
typedef uint64_t mutant_global_pass_callee(void *object, int32_t argument);

static void *mutant_global_pass_object(void)
{
    void *object;
    __builtin_memcpy(&object, rt_guest(MUTANT_GLOBAL_PASS_SLOT), sizeof object);
    return object;
}

static uint64_t mutant_global_pass(void *object, int32_t argument)
{
    return ((mutant_global_pass_callee *)rt_guest(MUTANT_GLOBAL_PASS_CALLEE))(object, argument);
}

uint64_t bb_mutant_global_pass_first_argument(void *first) { return mutant_global_pass(first, 0); }
uint64_t bb_mutant_global_pass_second_argument(void *first, int32_t second) { (void)first; return mutant_global_pass(mutant_global_pass_object(), second); }
uint64_t bb_mutant_global_pass_one(void) { return mutant_global_pass(mutant_global_pass_object(), 1); }
uint64_t bb_mutant_global_pass_slot_address(void) { return mutant_global_pass(rt_guest(MUTANT_GLOBAL_PASS_SLOT), 0); }

/* copies_tree_nodes_with_8_byte_value_at_0x1c (tree_copy_family.cpp): an MSVC tree's subtree copy,
   0x28-byte nodes from the tree's allocator (+0x18, slot 0x58), the 8-byte value at +0x1c. Each
   mutant gets one read's timing, the new root, the copy order, the color or the parent wrong. */
#define MUTANT_TREE_NODE_SIZE 0x28u
#define MUTANT_TREE_NODE_ALIGNMENT 8u

struct mutant_tree_node {
    struct mutant_tree_node *left;
    struct mutant_tree_node *parent;
    struct mutant_tree_node *right;
    uint8_t color;
    uint8_t is_nil;
    uint8_t unknown_0x1a[2];
    uint64_t value;
} __attribute__((packed, aligned(MUTANT_TREE_NODE_ALIGNMENT)));
struct mutant_tree {
    uint64_t unknown_0x00;
    struct mutant_tree_node *head;
    uint64_t size;
    void *allocator;
};

enum mutant_tree_copy_fault {
    MUTANT_TREE_COPY_ROOT_ALWAYS_NEW,
    MUTANT_TREE_COPY_RIGHT_FIRST,
    MUTANT_TREE_COPY_COLOR_CLEARED,
    MUTANT_TREE_COPY_VALUE_EARLY,
    MUTANT_TREE_COPY_PARENT_IS_HEAD,
    MUTANT_TREE_COPY_LINKS_EARLY,
    MUTANT_TREE_COPY_SKIPS_REPORT,
    MUTANT_TREE_COPY_HEAD_NIL_EARLY,
};

static struct mutant_tree_node *mutant_tree_copy(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                 struct mutant_tree_node *where, enum mutant_tree_copy_fault fault)
{
    struct mutant_tree_node *new_root = tree->head;
    if (root->is_nil)
        return new_root;
    const uint64_t early_value = root->value;
    struct mutant_tree_node *const early_left = root->left;
    struct mutant_tree_node *const early_right = root->right;
    const struct mutant_resize_allocator_vtable *vtable =
        *(const struct mutant_resize_allocator_vtable **)tree->allocator;
    const uint8_t early_head_nil = new_root->is_nil;
    struct mutant_tree_node *node = vtable->allocate(tree->allocator, MUTANT_TREE_NODE_SIZE, MUTANT_TREE_NODE_ALIGNMENT);
    if (!node) {
        if (fault == MUTANT_TREE_COPY_SKIPS_REPORT)
            return new_root;
        uint8_t *thread = mutant_list_thread_pointer();
        if (*(int32_t *)(thread + *(const int64_t *)rt_guest(MUTANT_LIST_ACTIVE_OFFSET)) != 0)
            ((mutant_list_longjmp_fn)rt_guest(MUTANT_LIST_LONGJMP))(thread + *(const int64_t *)rt_guest(MUTANT_LIST_JUMP_OFFSET), 1);
        ((mutant_list_fatal_fn)rt_guest(VSP_FATAL_ERROR))(0, MUTANT_LIST_FAILED_LINE,
                                                           (const char *)rt_guest(MUTANT_LIST_FAILED_MESSAGE));
    }
    node->left = tree->head;
    node->parent = tree->head;
    node->right = tree->head;
    node->color = 0;
    node->is_nil = 0;
    node->value = fault == MUTANT_TREE_COPY_VALUE_EARLY ? early_value : root->value;
    if (fault != MUTANT_TREE_COPY_PARENT_IS_HEAD)
        node->parent = where;
    if (fault != MUTANT_TREE_COPY_COLOR_CLEARED)
        node->color = root->color;
    const uint8_t head_nil = fault == MUTANT_TREE_COPY_HEAD_NIL_EARLY ? early_head_nil : new_root->is_nil;
    if (fault == MUTANT_TREE_COPY_ROOT_ALWAYS_NEW || head_nil)
        new_root = node;
    const int early = fault == MUTANT_TREE_COPY_LINKS_EARLY;
    if (fault == MUTANT_TREE_COPY_RIGHT_FIRST) {
        node->right = mutant_tree_copy(tree, root->right, node, fault);
        node->left = mutant_tree_copy(tree, root->left, node, fault);
    } else {
        node->left = mutant_tree_copy(tree, early ? early_left : root->left, node, fault);
        node->right = mutant_tree_copy(tree, early ? early_right : root->right, node, fault);
    }
    return new_root;
}

/* Makes every copied node the new root, even when the head is not nil. */
struct mutant_tree_node *bb_mutant_tree_copy_root_always_new(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                             struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_ROOT_ALWAYS_NEW);
}

/* Copies the right subtree before the left one. */
struct mutant_tree_node *bb_mutant_tree_copy_right_first(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                         struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_RIGHT_FIRST);
}

/* Leaves the new node's color cleared. */
struct mutant_tree_node *bb_mutant_tree_copy_color_cleared(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                           struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_COLOR_CLEARED);
}

/* Reads the value before the allocation. */
struct mutant_tree_node *bb_mutant_tree_copy_value_early(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                         struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_VALUE_EARLY);
}

/* Leaves the new node's parent at the head. */
struct mutant_tree_node *bb_mutant_tree_copy_parent_is_head(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                            struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_PARENT_IS_HEAD);
}

/* Reads the old node's links before the allocation. */
struct mutant_tree_node *bb_mutant_tree_copy_links_early(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                         struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_LINKS_EARLY);
}

/* Returns the head when the allocation fails, without reporting it. */
struct mutant_tree_node *bb_mutant_tree_copy_skips_report(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                          struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_SKIPS_REPORT);
}

/* Reads whether the head is nil before the allocation. */
struct mutant_tree_node *bb_mutant_tree_copy_head_nil_early(struct mutant_tree *tree, struct mutant_tree_node *root,
                                                            struct mutant_tree_node *where)
{
    return mutant_tree_copy(tree, root, where, MUTANT_TREE_COPY_HEAD_NIL_EARLY);
}
