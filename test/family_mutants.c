/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Deliberately wrong replacements for the function families (game/leaf/family_cases.py): every
   family's cases must fail on these, which shows the cases can tell a wrong body from a right
   one. Built as libbbfamily_mutants.so for tools/verify.py family; never part of the game
   library. */
#include <stdint.h>

#include "runtime/guest.h"
#include "runtime/host.h"

/* Where the loader mapped the guest image; game-specific mutants (game/<system>/tests/) reach
   guest memory through rt_guest (runtime/guest.h), as replacements do. */
unsigned char *rt_image;

/* The harness runs a replacement library's bbgame_init first: record the image as
   runtime/plugin.c does. The mutants install no hooks. */
int bbgame_init(const rt_host *host)
{
    rt_image = host->image;
    return 0;
}

/* Does nothing: wrong for every family that returns a value (rax keeps its entry value). */
void bb_mutant_does_nothing(void)
{
}

/* Writes through its first argument: wrong for a body that must not touch memory. */
void bb_mutant_writes_first_argument(uint8_t *first)
{
    *first = 0;
}

/* Returns zero: wrong where rax must keep its entry value or hold another value. */
uint64_t bb_mutant_returns_zero(void)
{
    return 0;
}

/* The delegate at +0x18 called on its bound object without the adjustment (and, unset, slot 0x80
 * of the argument given 0 for the address). */
uint64_t bb_mutant_delegate_at_0x18_without_adjustment(uint8_t *owner, uint8_t *argument)
{
    typedef uint64_t (*handler)(void *, void *, uint64_t);
    uintptr_t function = *(uintptr_t *)(owner + 0x30);
    if (function == 0)
        return (*(handler *)(*(uint8_t **)argument + 0x80))(argument, 0, 0);
    uint8_t *object = *(uint8_t **)(owner + 0x18);
    handler call = function & 1 ? *(handler *)(*(uint8_t **)object + function - 1) : (handler)function;
    return call(object, argument, *(uint32_t *)(owner + 0x40));
}

/* Slot 0x28 of the object's table called, but the object never deleted. */
void bb_mutant_virtual_0x28_never_deletes(uint8_t *object)
{
    typedef void (*destructor)(void *);
    (*(destructor *)(*(uint8_t **)object + 0x28))(object);
}

/* Records that call virtual functions (game/leaf/virtual_records.cpp), each missing one rule. */
typedef uint64_t (*bb_mutant_record_slot)(void *, ...);

static bb_mutant_record_slot bb_mutant_slot(const void *object, unsigned offset)
{
    return *(const bb_mutant_record_slot *)(*(const uint8_t *const *)object + offset);
}

/* The sink gets the inline text whatever the capacity. */
uint64_t bb_mutant_sink_gets_inline_text_at_0x28(uint8_t *record, void *sink)
{
    bb_mutant_record_slot write = bb_mutant_slot(sink, 0x90);
    return write(sink, record + 0x28, bb_mutant_slot(record, 0x60)(record));
}

uint64_t bb_mutant_sink_gets_inline_text_through_0x20(uint8_t *record, void *sink)
{
    bb_mutant_record_slot write = bb_mutant_slot(sink, 0x90);
    uint8_t *string = *(uint8_t **)(record + 0x20);
    return write(sink, string + 8, bb_mutant_slot(record, 0x60)(record));
}

/* The sink gets the text but 0 for the value (the record's slot is still called). */
uint64_t bb_mutant_sink_gets_text_without_value(uint8_t *record, void *sink)
{
    bb_mutant_record_slot write = bb_mutant_slot(sink, 0x90);
    bb_mutant_slot(record, 0x60)(record);
    return write(sink, *(void **)(record + 0x20), (uint64_t)0);
}

/* Controls for the value callback: the sink's write function, or the text, read again after the
   record's value is asked for (the originals read both before). */
static const void *bb_mutant_wide_text(const uint8_t *string)
{
    return *(const uint64_t *)(string + 0x18) < 8 ? (const void *)string : *(const void *const *)string;
}

static const void *bb_mutant_text_at_0x28(uint8_t *record)
{
    return bb_mutant_wide_text(record + 0x28);
}

static const void *bb_mutant_text_through_0x20(uint8_t *record)
{
    return bb_mutant_wide_text(*(uint8_t **)(record + 0x20) + 8);
}

static const void *bb_mutant_text_at_0x20(uint8_t *record)
{
    return *(const void **)(record + 0x20);
}

#define BB_MUTANT_SINK_RELOADS(name, text_of) \
    uint64_t name##_write_read_after_value(uint8_t *record, void *sink) \
    { \
        const void *text = text_of(record); \
        uint64_t value = bb_mutant_slot(record, 0x60)(record); \
        return bb_mutant_slot(sink, 0x90)(sink, text, value); \
    } \
    uint64_t name##_text_read_after_value(uint8_t *record, void *sink) \
    { \
        bb_mutant_record_slot write = bb_mutant_slot(sink, 0x90); \
        uint64_t value = bb_mutant_slot(record, 0x60)(record); \
        return write(sink, text_of(record), value); \
    }
BB_MUTANT_SINK_RELOADS(bb_mutant_wide_string_at_0x28, bb_mutant_text_at_0x28)
BB_MUTANT_SINK_RELOADS(bb_mutant_wide_string_through_0x20, bb_mutant_text_through_0x20)
BB_MUTANT_SINK_RELOADS(bb_mutant_text_at_0x20, bb_mutant_text_at_0x20)

/* Switches through slot 0 even when already on. */
#define BB_MUTANT_TOGGLE_IGNORES_STATE(name, state_at) \
    uint64_t name(uint8_t *object, uint64_t on) \
    { \
        uint64_t result = bb_mutant_slot(object, 0)(object, on); \
        if ((uint32_t)result != 0) \
            return result; \
        object[state_at] = on != 0; \
        return 0; \
    }
BB_MUTANT_TOGGLE_IGNORES_STATE(bb_mutant_toggle_at_8_ignores_state, 8)
BB_MUTANT_TOGGLE_IGNORES_STATE(bb_mutant_toggle_at_0x20_ignores_state, 0x20)

/* Empties the wide string without freeing its heap text. */
#define BB_MUTANT_RESET_WITHOUT_FREE(name, string_at) \
    void name(uint8_t *object) \
    { \
        uint64_t *string = (uint64_t *)(object + (string_at)); \
        string[3] = 7; \
        string[2] = 0; \
        *(uint16_t *)string = 0; \
    }
BB_MUTANT_RESET_WITHOUT_FREE(bb_mutant_resets_wide_string_at_8_without_free, 8)
BB_MUTANT_RESET_WITHOUT_FREE(bb_mutant_resets_wide_string_at_0x10_without_free, 0x10)

/* Calls slot 0 of the node after the nth (or returns 0 when there is none). */
uint64_t bb_mutant_calls_node_after_the_nth(uint8_t *object, uint64_t index, uint64_t third, uint64_t fourth,
                                            uint64_t fifth, uint64_t sixth)
{
    uint8_t *node = *(uint8_t **)(object + 0x30);
    for (uint32_t steps = (uint32_t)index + 1; node != 0 && steps != 0; --steps)
        node = *(uint8_t **)(node + 0x10);
    if (node == 0)
        return 0;
    return bb_mutant_slot(node, 0)(node, (uint64_t)0, third, fourth, fifth, sixth);
}

/* Stops and starts without storing the dword at +0x20. */
uint64_t bb_mutant_restarts_without_storing_dword(uint8_t *object, uint64_t setting)
{
    (void)setting;
    bb_mutant_slot(object, 0x78)(object, (uint64_t)0);
    uint64_t result = bb_mutant_slot(object, 0xa8)(object);
    object[8] = 1;
    return result;
}

/* Flushes even while bit 1 (a flush running) is set. */
void bb_mutant_flushes_while_flushing(uint8_t *object, uint64_t argument)
{
    uint8_t **holder = *(uint8_t ***)(object + 0x40);
    uint8_t *pending = holder ? *holder : 0;
    if (pending == 0 || !(pending[0xc] & 1) || *(uint32_t *)(pending + 0x10) == 0)
        return;
    pending[0xc] |= 2;
    bb_mutant_slot(pending, 0x18)(pending, argument);
    bb_mutant_slot(pending, 0x20)(pending, argument);
    pending[0xc] &= 0xfd;
    *(uint32_t *)(pending + 0x10) = 0;
}

/* Controls for the flush callbacks: the flush slot read from the table before prepare runs, or
   the flags cleared from their value before the calls (the original reads both again). */
static uint8_t *bb_mutant_pending_to_flush(uint8_t *object)
{
    uint8_t **holder = *(uint8_t ***)(object + 0x40);
    uint8_t *pending = holder ? *holder : 0;
    if (pending == 0 || !(pending[0xc] & 1) || *(uint32_t *)(pending + 0x10) == 0 || (pending[0xc] & 2))
        return 0;
    return pending;
}

void bb_mutant_flushes_through_table_read_before_prepare(uint8_t *object, uint64_t argument)
{
    uint8_t *pending = bb_mutant_pending_to_flush(object);
    if (pending == 0)
        return;
    pending[0xc] |= 2;
    bb_mutant_record_slot flush = bb_mutant_slot(pending, 0x20);
    bb_mutant_slot(pending, 0x18)(pending, argument);
    flush(pending, argument);
    pending[0xc] &= 0xfd;
    *(uint32_t *)(pending + 0x10) = 0;
}

void bb_mutant_flushes_with_flags_read_before_calls(uint8_t *object, uint64_t argument)
{
    uint8_t *pending = bb_mutant_pending_to_flush(object);
    if (pending == 0)
        return;
    uint8_t flags = pending[0xc] | 2;
    pending[0xc] = flags;
    bb_mutant_slot(pending, 0x18)(pending, argument);
    bb_mutant_slot(pending, 0x20)(pending, argument);
    pending[0xc] = flags & 0xfd;
    *(uint32_t *)(pending + 0x10) = 0;
}

/* Calls slot 0x68 of the object itself, after slot 0x38. */
uint64_t bb_mutant_calls_0x68_of_object_itself(void *object, uint64_t second)
{
    bb_mutant_slot(object, 0x38)(object, second);
    return bb_mutant_slot(object, 0x68)(object, second);
}

/* Frees the node and its left children but never the right subtrees. */
void bb_mutant_erases_left_spine_only(uint8_t *tree, uint8_t *node)
{
    void *allocator = *(void **)(tree + 0x18);
    while (!node[0x19]) {
        uint8_t *left = *(uint8_t **)node;
        bb_mutant_slot(allocator, 0x70)(allocator, node);
        node = left;
    }
}

/* Frees every node (right subtrees first) without resetting its wide string. */
void bb_mutant_erases_nodes_without_their_strings(uint8_t *tree, uint8_t *node)
{
    void *allocator = *(void **)(tree + 0x18);
    while (!node[0x19]) {
        bb_mutant_erases_nodes_without_their_strings(tree, *(uint8_t **)(node + 0x10));
        uint8_t *left = *(uint8_t **)node;
        bb_mutant_slot(allocator, 0x70)(allocator, node);
        node = left;
    }
}

/* Returns one. */
uint64_t bb_mutant_returns_one(void)
{
    return 1;
}

/* Returns its first argument. */
uint64_t bb_mutant_returns_first_argument(uint64_t first)
{
    return first;
}

/* Returns -1 in eax only: the upper half of rax stays clear. */
uint64_t bb_mutant_returns_low_all_bits(void)
{
    return 0xffffffffu;
}

/* The wide string's inline text whatever its capacity (the string pointer at +0x30). */
uint64_t bb_mutant_wide_string_text_inline(const uint8_t *object)
{
    return (uint64_t)(uintptr_t)(*(const uint8_t *const *)(object + 0x30) + 8);
}

/* Reads the first 32 bits of its object: the wrong width for a 64-bit getter. */
uint64_t bb_mutant_reads_first_dword(const uint32_t *object)
{
    return *object;
}

/* Reads the first 64 bits of its object: the wrong width for a 32-bit getter. */
uint64_t bb_mutant_reads_first_qword(const uint64_t *object)
{
    return *object;
}

/* Key matches that skip the size check, or compare the second halves even for a zero first half. */
uint64_t bb_mutant_key_ignores_size(const uint64_t *object, const uint64_t *key, uint32_t size)
{
    (void)size;
    return key[0] == object[3] && (key[0] == 0 || key[1] == object[4]);
}

uint64_t bb_mutant_key_compares_both_halves(const uint64_t *object, const uint64_t *key, uint32_t size)
{
    return size == 16 && key[0] == object[3] && key[1] == object[4];
}

/* List walks one node off (the list at +0x30, next at +0x10, value at +0x18). */
uint64_t bb_mutant_counts_from_second_node(const uint8_t *object)
{
    uint32_t count = 0;
    const uint8_t *node = *(const uint8_t *const *)(object + 0x30);
    if (node != 0)
        node = *(const uint8_t *const *)(node + 0x10);
    for (; node != 0; node = *(const uint8_t *const *)(node + 0x10))
        count++;
    return count;
}

uint64_t bb_mutant_reads_next_list_node(const uint8_t *object, uint32_t index)
{
    const uint8_t *node = *(const uint8_t *const *)(object + 0x30);
    for (; node != 0; node = *(const uint8_t *const *)(node + 0x10), index--) {
        if (index == 0) {
            const uint8_t *next = *(const uint8_t *const *)(node + 0x10);
            return next != 0 ? *(const uint32_t *)(next + 0x18) : 0;
        }
    }
    return 0;
}

/* Returns its second argument. */
uint64_t bb_mutant_returns_second_argument(uint64_t first, uint64_t second)
{
    (void)first;
    return second;
}

/* Record initializers (zeroes_record_and_stores_first_argument): leave the last cleared word,
   store the record's own address as the owner, or return the owner instead of zero. */
uint64_t bb_mutant_record_last_word_left(void *owner, uint64_t *record)
{
    for (int i = 0; i < 14; i++)
        record[i] = 0;
    record[15] = (uint64_t)(uintptr_t)owner;
    return 0;
}

uint64_t bb_mutant_record_owner_is_record(void *owner, uint64_t *record)
{
    (void)owner;
    for (int i = 0; i < 15; i++)
        record[i] = 0;
    record[15] = (uint64_t)(uintptr_t)record;
    return 0;
}

uint64_t bb_mutant_record_returns_owner(void *owner, uint64_t *record)
{
    for (int i = 0; i < 15; i++)
        record[i] = 0;
    record[15] = (uint64_t)(uintptr_t)owner;
    return (uint64_t)(uintptr_t)owner;
}

typedef uint64_t (*bb_mutant_forwarded)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);

/* Tail-calls slot 8 of the object the pointer at +0x20 points at without storing that pointer
 * through the second argument first. */
uint64_t bb_mutant_tail_calls_member_at_0x20_without_export(uint8_t *object, uint64_t second, uint64_t third,
                                                            uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *member = *(void **)(object + 0x20);
    const bb_mutant_forwarded *table = *(const bb_mutant_forwarded *const *)member;
    return table[1](member, second, third, fourth, fifth, sixth);
}

/* Stores the low 32 bits of its second argument at the start of its object: the wrong width for
   a 64-bit setter. */
void bb_mutant_writes_first_dword(uint32_t *object, uint64_t value)
{
    *object = (uint32_t)value;
}

/* Stores all 64 bits of its second argument at the start of its object: the wrong width for a
   32-bit setter. */
void bb_mutant_writes_first_qword(uint64_t *object, uint64_t value)
{
    *object = value;
}

/* Delegates (object pointer at OBJECT, pointer to member function at METHOD) whose method is called
 * as a plain function pointer, whatever the guard, with the arguments as they came. */
typedef uint64_t (*bb_mutant_delegate_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
#define BB_MUTANT_DELEGATE_CALLED_DIRECTLY(name, object_at, method_at) \
    uint64_t name(uint8_t *record, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, \
                  uint64_t sixth) \
    { \
        uint8_t *object = *(uint8_t **)(record + (object_at)); \
        const uint64_t *method = (const uint64_t *)(record + (method_at)); \
        return ((bb_mutant_delegate_function)method[0])(object + method[1], second, third, fourth, fifth, \
                                                        sixth); \
    }
BB_MUTANT_DELEGATE_CALLED_DIRECTLY(bb_mutant_delegate_0x8_0x10_called_directly, 0x8, 0x10)
BB_MUTANT_DELEGATE_CALLED_DIRECTLY(bb_mutant_delegate_0x10_0x18_called_directly, 0x10, 0x18)
BB_MUTANT_DELEGATE_CALLED_DIRECTLY(bb_mutant_delegate_0x10_0x20_called_directly, 0x10, 0x20)
BB_MUTANT_DELEGATE_CALLED_DIRECTLY(bb_mutant_delegate_0x18_0x20_called_directly, 0x18, 0x20)
BB_MUTANT_DELEGATE_CALLED_DIRECTLY(bb_mutant_delegate_0x20_0x28_called_directly, 0x20, 0x28)
BB_MUTANT_DELEGATE_CALLED_DIRECTLY(bb_mutant_delegate_0x50_0x58_called_directly, 0x50, 0x58)

/* Clears its second argument register and returns: wrong for a body that must leave the
   argument registers alone (the cases compare them after the call). */
__attribute__((naked)) void bb_mutant_clobbers_second_argument(void)
{
    __asm__("xorl %esi, %esi\n\tret");
}

/* The count's new value instead of the old one. */
uint64_t bb_mutant_increment_returns_new_count(uint8_t *object)
{
    return __atomic_add_fetch((uint32_t *)(object + 8), 1u, __ATOMIC_SEQ_CST);
}

/* A 64-bit increment at the count: a wrapping count carries into the next four bytes. */
uint64_t bb_mutant_increments_qword_at_8(uint8_t *object)
{
    return (uint32_t)__atomic_fetch_add((uint64_t *)(object + 8), 1u, __ATOMIC_SEQ_CST);
}

/* Clears of the first 8, 16 or 24 bytes: too few or too many for a record clear. */
void bb_mutant_clears_first_8_bytes(uint64_t *object)
{
    object[0] = 0;
}

void bb_mutant_clears_first_16_bytes(uint64_t *object)
{
    object[0] = 0;
    object[1] = 0;
}

void bb_mutant_clears_first_24_bytes(uint64_t *object)
{
    object[0] = 0;
    object[1] = 0;
    object[2] = 0;
}

/* Returns 1.0f: the wrong float. */
float bb_mutant_returns_float_one(void)
{
    return 1.0f;
}

/* Returns zero correctly but also clears its second argument register: caught only by the
   argument-register comparison. */
__attribute__((naked)) void bb_mutant_returns_zero_clobbers_second_argument(void)
{
    __asm__("xorl %eax, %eax\n\txorl %esi, %esi\n\tret");
}

/* Stores its second argument at the start of its object correctly, then clears eax: caught only
   because a setter must leave rax. */
__attribute__((naked)) void bb_mutant_writes_first_qword_clears_eax(void)
{
    __asm__("movq %rsi, (%rdi)\n\txorl %eax, %eax\n\tret");
}

/* Zeroes only the low float of xmm0, keeping its other lanes: caught only because all of xmm0
   must be zero. */
__attribute__((naked)) void bb_mutant_zeroes_low_float_only(void)
{
    __asm__("xorl %eax, %eax\n\tpinsrd $0, %eax, %xmm0\n\tret");
}

/* Zeroes xmm0 correctly and xmm1 as well: caught only because xmm1 is compared. */
__attribute__((naked)) void bb_mutant_zeroes_xmm0_and_xmm1(void)
{
    __asm__("pxor %xmm0, %xmm0\n\tpxor %xmm1, %xmm1\n\tret");
}

/* Constant first-field stores of the wrong value or width, for the constant setter families. */
void bb_mutant_clears_first_qword(uint64_t *object)
{
    *object = 0;
}

void bb_mutant_clears_first_dword(uint32_t *object)
{
    *object = 0;
}

void bb_mutant_clears_first_byte(uint8_t *object)
{
    *object = 0;
}

void bb_mutant_stores_one_in_first_byte(uint8_t *object)
{
    *object = 1;
}

/* The dword 8 bytes into the record at +8 without the byte swap (and 0 for a null record), for
   reads_big_endian_dword_through_member_at_8. */
uint32_t bb_mutant_reads_record_at_8_little_endian(const uint32_t *const *object)
{
    const uint32_t *record = object[1];
    return record ? record[2] : 0;
}

/* resets_pointer_count_and_index with the two dwords swapped: the index first. */
void bb_mutant_resets_with_index_first(uint32_t *record)
{
    record[0] = 0;
    record[1] = 0;
    record[2] = UINT32_MAX;
    record[3] = 0;
}

/* clears_three_qwords one store short. */
void bb_mutant_clears_two_qwords(uint64_t *object)
{
    object[1] = 0;
    object[0] = 0;
}

/* copies_two_vectors_from_pointer_at_0x10 reading both vectors before storing: wrong only when
   the result overlaps the source's second vector. */
uint64_t *bb_mutant_copies_two_vectors_reading_both_first(uint64_t *result, const uint64_t *const *owner)
{
    const uint64_t *pair = owner[2];
    uint64_t copy[4];
    for (int i = 0; i < 4; i++)
        copy[i] = pair[i];
    for (int i = 0; i < 4; i++)
        result[i] = copy[i];
    return result;
}

/* copies_two_vectors_from_pointer_at_0x10 without the second vector. */
uint64_t *bb_mutant_copies_first_vector_only(uint64_t *result, const uint64_t *const *owner)
{
    result[0] = owner[2][0];
    result[1] = owner[2][1];
    return result;
}

/* element_address_in_array_at_first_field with the index zero-extended (8-byte elements). */
uint8_t *bb_mutant_indexes_unsigned_8_byte_elements(uint8_t *const *array, uint32_t index)
{
    return array[0] + (uint64_t)index * 8;
}

/* The dword 8 bytes into the record at +8 byte-swapped (and 0 for a null record), for
   null_checked_dword_through_member_at_8. */
uint32_t bb_mutant_reads_record_at_8_byte_swapped(const uint32_t *const *object)
{
    const uint32_t *record = object[1];
    return record ? __builtin_bswap32(record[2]) : 0;
}

/* Slot 0x28 of the object's own table with rdx as it came (no zero extension of dl). */
__attribute__((naked)) void bb_mutant_passes_whole_third_to_slot_0x28(void)
{
    __asm__("movq (%rdi), %rax\n\tjmpq *0x28(%rax)");
}

/* Slot 0x28 of the object's own table with dl sign-extended instead of zero-extended. */
__attribute__((naked)) void bb_mutant_passes_sign_extended_flag_to_slot_0x28(void)
{
    __asm__("movsbl %dl, %edx\n\tmovq (%rdi), %rax\n\tjmpq *0x28(%rax)");
}

/* Stream reads (reads_*_from_stream_source): one width's read with one rule wrong. The reader
   holds its source at +0x10, its position at +0x18 and its error flag at +0x58. */
typedef uint64_t (*bb_mutant_read_method)(void *source);

static uint64_t bb_mutant_read_slot(void *object, unsigned slot)
{
    bb_mutant_read_method const *table = *(bb_mutant_read_method const *const *)object;
    return table[slot / sizeof(bb_mutant_read_method)](object);
}

/* The byte read without clearing the error flag. */
uint8_t bb_mutant_stream_read_keeps_error_flag(uint8_t *reader, uint8_t *value)
{
    *value = (uint8_t)bb_mutant_read_slot(*(void **)(reader + 0x10), 0x58);
    *(uint32_t *)(reader + 0x18) += 1;
    return 1;
}

/* The word read moving the position on by one. */
uint8_t bb_mutant_stream_read_word_advancing_by_one(uint8_t *reader, uint16_t *value)
{
    reader[0x58] = 0;
    *value = (uint16_t)bb_mutant_read_slot(*(void **)(reader + 0x10), 0x60);
    *(uint32_t *)(reader + 0x18) += 1;
    return 1;
}

/* The dword read storing only two bytes. */
uint8_t bb_mutant_stream_read_dword_storing_a_word(uint8_t *reader, uint16_t *value)
{
    reader[0x58] = 0;
    *value = (uint16_t)bb_mutant_read_slot(*(void **)(reader + 0x10), 0x68);
    *(uint32_t *)(reader + 0x18) += 4;
    return 1;
}

/* The qword read through the reader's own table instead of the source's. */
uint8_t bb_mutant_stream_read_qword_from_reader(uint8_t *reader, uint64_t *value)
{
    reader[0x58] = 0;
    *value = bb_mutant_read_slot(reader, 0x70);
    *(uint32_t *)(reader + 0x18) += 8;
    return 1;
}

/* requests_level_at_most_k_on_flagged_event with K = 3 and a signed level compare. */
void bb_mutant_requests_level_signed(uint8_t *owner, const uint8_t *event, int32_t handled)
{
    if (owner[0x68] && !handled && (event[0x3d] & 0x10) && *(int32_t *)(owner + 0xc4) <= 3)
        owner[0xc0] = 1;
}

/* requests_level_at_most_k_on_flagged_event with K = 3, requesting even when handled. */
void bb_mutant_requests_level_ignoring_handled(uint8_t *owner, const uint8_t *event, int32_t handled)
{
    (void)handled;
    if (owner[0x68] && (event[0x3d] & 0x10) && *(uint32_t *)(owner + 0xc4) <= 3)
        owner[0xc0] = 1;
}

/* A delegate forwarder that dispatches the method as the original does (a virtual method through
   the target's table) but passes 0 instead of its second argument; a method or object not set
   returns 0 without a call. */
#define BB_MUTANT_DELEGATE_WITHOUT_SECOND(name, object_at, method_at) \
    uint64_t name(uint8_t *record, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, \
                  uint64_t sixth) \
    { \
        uint8_t *object = *(uint8_t **)(record + (object_at)); \
        const uint64_t *method = (const uint64_t *)(record + (method_at)); \
        (void)second; \
        if (method[0] == 0 || object == 0) \
            return 0; \
        uint8_t *target = object + method[1]; \
        bb_mutant_delegate_function function = (method[0] & 1) \
            ? *(const bb_mutant_delegate_function *)(*(uint8_t **)target + method[0] - 1) \
            : (bb_mutant_delegate_function)method[0]; \
        return function(target, 0, third, fourth, fifth, sixth); \
    }
BB_MUTANT_DELEGATE_WITHOUT_SECOND(bb_mutant_delegate_0x8_0x10_without_second, 0x8, 0x10)
BB_MUTANT_DELEGATE_WITHOUT_SECOND(bb_mutant_delegate_0x10_0x18_without_second, 0x10, 0x18)

/* Batch 30. stores_pointer_flagged_count_and_last_index: the record at rdi is a pointer, a
   capacity with bit 31 set and the count less one. */
void bb_mutant_stores_capacity_without_flag(uint8_t *record, void *pointer, uint32_t capacity, int32_t count)
{
    *(void **)record = pointer;
    *(uint32_t *)(record + 8) = capacity;
    *(int32_t *)(record + 0xc) = count - 1;
}

void bb_mutant_stores_count_as_last_index(uint8_t *record, void *pointer, uint32_t capacity, int32_t count)
{
    *(void **)record = pointer;
    *(uint32_t *)(record + 8) = capacity | 0x80000000u;
    *(int32_t *)(record + 0xc) = count;
}

/* resets_pending_state_unless_kept: 0x1c cleared; unless kept, the byte at 8 set and 0x20 cleared. */
void bb_mutant_resets_pending_always(uint8_t *state, uint8_t keep)
{
    (void)keep;
    *(uint32_t *)(state + 0x1c) = 0;
    state[8] = 1;
    *(uint32_t *)(state + 0x20) = 0;
}

void bb_mutant_resets_pending_when_kept(uint8_t *state, uint8_t keep)
{
    *(uint32_t *)(state + 0x1c) = 0;
    if (keep) {
        state[8] = 1;
        *(uint32_t *)(state + 0x20) = 0;
    }
}

void bb_mutant_resets_pending_keeping_second(uint8_t *state, uint8_t keep)
{
    *(uint32_t *)(state + 0x1c) = 0;
    if (!keep)
        state[8] = 1;
}

/* masked_dword_through_pointer_at_0x10_or_fallback: one rule wrong each. */
uint32_t bb_mutant_masked_word_unmasked(const uint8_t *owner)
{
    const uint8_t *source = *(const uint8_t *const *)(owner + 0x10);
    return source ? **(const uint32_t *const *)(source + 0x100) : *(const uint32_t *)(owner + 0xc);
}

uint32_t bb_mutant_masked_word_24_bits(const uint8_t *owner)
{
    const uint8_t *source = *(const uint8_t *const *)(owner + 0x10);
    return source ? **(const uint32_t *const *)(source + 0x100) & 0xffffff : *(const uint32_t *)(owner + 0xc);
}

uint32_t bb_mutant_masked_word_fallback_at_8(const uint8_t *owner)
{
    const uint8_t *source = *(const uint8_t *const *)(owner + 0x10);
    return source ? **(const uint32_t *const *)(source + 0x100) & 0x7fffff : *(const uint32_t *)(owner + 8);
}

/* The size_of_*_list_at_0x10 families: entries at +0x10, a signed count at +0x18. */
static int32_t bb_mutant_list_count(const uint8_t *list)
{
    return *(const int32_t *)(list + 0x18);
}

static const uint32_t *bb_mutant_list_entries(const uint8_t *list)
{
    return *(const uint32_t *const *)(list + 0x10);
}

uint32_t bb_mutant_list_size_seven_per_entry(const uint8_t *list)
{
    int32_t count = bb_mutant_list_count(list);
    if (count <= 1)
        return bb_mutant_list_entries(list)[0] == 0 ? 0 : 4;
    return (uint32_t)count * 7 + 4;
}

uint32_t bb_mutant_list_size_single_always_four(const uint8_t *list)
{
    int32_t count = bb_mutant_list_count(list);
    return count <= 1 ? 4 : (uint32_t)count * 8 + 4;
}

uint32_t bb_mutant_list_size_unsigned_count(const uint8_t *list)
{
    uint32_t count = (uint32_t)bb_mutant_list_count(list);
    if (count <= 1)
        return bb_mutant_list_entries(list)[0] == 0 ? 0 : 4;
    return count * 8 + 4;
}

/* The float lists' entry tested as bits (so -0.0 counts as set). */
uint32_t bb_mutant_float_list_size_testing_bits(const uint8_t *list)
{
    int32_t count = bb_mutant_list_count(list);
    if (count <= 1)
        return bb_mutant_list_entries(list)[0] == 0 ? 0 : 4;
    return (uint32_t)count * 8 + 4;
}

/* The float lists with a NaN entry taken as zero. */
static uint32_t bb_mutant_float_size_nan_as_zero(const uint8_t *list, uint32_t index)
{
    int32_t count = bb_mutant_list_count(list);
    if (count <= 1) {
        float entry = (*(const float *const *)(list + 0x10))[index];
        return (entry < 0.0f || entry > 0.0f) ? 4 : 0;
    }
    return (uint32_t)count * 8 + 4;
}

uint32_t bb_mutant_float_list_size_nan_as_zero(const uint8_t *list)
{
    return bb_mutant_float_size_nan_as_zero(list, 0);
}

uint32_t bb_mutant_indexed_list_size_nan_as_zero(const uint8_t *list, uint32_t index)
{
    return bb_mutant_float_size_nan_as_zero(list, index);
}

/* size_from_member_at_0x28_slot_0x48: the object at +0x28, its slot 0x48 called with 0. */
typedef uint32_t (*bb_mutant_size_method)(void *object, uint32_t value);

static uint32_t bb_mutant_member_size(const uint8_t *owner, uint32_t passed, uint32_t without, int add_always)
{
    void *sized = *(void *const *)(owner + 0x28);
    if (!sized)
        return without;
    uint32_t size = (*(bb_mutant_size_method const *const *)sized)[0x48 / sizeof(bb_mutant_size_method)](sized, passed);
    return (size || add_always) ? size + 4 : 0;
}

uint32_t bb_mutant_member_size_zero_without_object(const uint8_t *owner)
{
    return bb_mutant_member_size(owner, 0, 0, 0);
}

uint32_t bb_mutant_member_size_adding_four_always(const uint8_t *owner)
{
    return bb_mutant_member_size(owner, 0, 8, 1);
}

uint32_t bb_mutant_member_size_passing_one(const uint8_t *owner)
{
    return bb_mutant_member_size(owner, 1, 8, 0);
}

/* forwards_to_member_at_0x20_or_returns_error: the first slot of the object at +0x20. */
typedef uint64_t (*bb_mutant_forwarded)(void *object, uint64_t second, uint64_t third, uint64_t fourth,
                                        uint64_t fifth, uint64_t sixth);

static uint64_t bb_mutant_forward_at_0x20(const uint8_t *owner, unsigned slot, uint64_t without, uint64_t second,
                                          uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *target = *(void *const *)(owner + 0x20);
    if (!target)
        return without;
    return (*(bb_mutant_forwarded const *const *)target)[slot](target, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forward_at_0x20_zero_without_target(const uint8_t *owner, uint64_t second, uint64_t third,
                                                       uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x20(owner, 0, 0, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forward_at_0x20_second_slot(const uint8_t *owner, uint64_t second, uint64_t third,
                                               uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x20(owner, 1, 0x80000004u, second, third, fourth, fifth, sixth);
}

/* forwards_dword_to_second_argument_slot_0x48: slot 0x48 of the second argument. */
typedef uint64_t (*bb_mutant_dword_method)(void *object, uint64_t value);

uint64_t bb_mutant_dword_forward_whole_register(void *self, void *target, uint64_t value)
{
    (void)self;
    if (!target)
        return 0;
    return (*(bb_mutant_dword_method const *const *)target)[0x48 / sizeof(bb_mutant_dword_method)](target, value);
}

uint64_t bb_mutant_dword_forward_error_without_target(void *self, void *target, uint32_t value)
{
    (void)self;
    if (!target)
        return 0x80000004u;
    return (*(bb_mutant_dword_method const *const *)target)[0x48 / sizeof(bb_mutant_dword_method)](target, value);
}

/* size_of_indexed_float_list_at_0x10 testing the first entry instead of the indexed one. */
uint32_t bb_mutant_indexed_list_size_testing_first(const uint8_t *list, uint32_t index)
{
    (void)index;
    int32_t count = bb_mutant_list_count(list);
    if (count <= 1)
        return (*(const float *const *)(list + 0x10))[0] == 0.0f ? 0 : 4;
    return (uint32_t)count * 8 + 4;
}

/* Batch 31. marks_hit_when_armed_pair_matches: armed byte 0x19, keys at 0x14 (first) and 0x10
   (second), hit byte 0x18. */
uint8_t bb_mutant_armed_pair_ignoring_armed(uint8_t *pair, int32_t first, int32_t second)
{
    if (*(int32_t *)(pair + 0x14) == first && *(int32_t *)(pair + 0x10) == second) {
        pair[0x18] = 1;
        return 1;
    }
    return 0;
}

uint8_t bb_mutant_armed_pair_keys_swapped(uint8_t *pair, int32_t first, int32_t second)
{
    if (pair[0x19] && *(int32_t *)(pair + 0x10) == first && *(int32_t *)(pair + 0x14) == second) {
        pair[0x18] = 1;
        return 1;
    }
    return 0;
}

uint8_t bb_mutant_armed_pair_without_mark(uint8_t *pair, int32_t first, int32_t second)
{
    return pair[0x19] && *(int32_t *)(pair + 0x14) == first && *(int32_t *)(pair + 0x10) == second;
}

/* advances_state_unless_blocked: blocked byte 0x40, pending pointer 0x28, state 0xc, mark 0x18. */
void bb_mutant_advance_ignoring_pending(uint8_t *state)
{
    if (state[0x40]) {
        *(uint32_t *)(state + 0xc) = 8;
        return;
    }
    *(uint32_t *)(state + 0xc) += 1;
    state[0x18] = 1;
}

void bb_mutant_advance_blocked_counts_up(uint8_t *state)
{
    if (state[0x40] || *(void **)(state + 0x28) == 0) {
        *(uint32_t *)(state + 0xc) += 1;
        state[0x18] = 1;
    }
}

void bb_mutant_advance_without_mark(uint8_t *state)
{
    if (state[0x40]) {
        *(uint32_t *)(state + 0xc) = 8;
        return;
    }
    if (*(void **)(state + 0x28) == 0)
        *(uint32_t *)(state + 0xc) += 1;
}

/* reports_size_or_clears_dword_output: (self, key, kind, output, size). */
uint8_t bb_mutant_size_report_signed_size(void *self, void *key, int32_t kind, uint32_t *output, int64_t *size)
{
    (void)self;
    (void)key;
    if (!output) {
        *size = 4;
        return 1;
    }
    if (kind == 1 && *size >= 4)
        *output = 0;
    return 0;
}

uint8_t bb_mutant_size_report_any_kind(void *self, void *key, int32_t kind, uint32_t *output, uint64_t *size)
{
    (void)self;
    (void)key;
    (void)kind;
    if (!output) {
        *size = 4;
        return 1;
    }
    if (*size >= 4)
        *output = 0;
    return 0;
}

uint8_t bb_mutant_size_report_true_after_clear(void *self, void *key, int32_t kind, uint32_t *output, uint64_t *size)
{
    (void)self;
    (void)key;
    if (!output) {
        *size = 4;
        return 1;
    }
    if (kind == 1 && *size >= 4) {
        *output = 0;
        return 1;
    }
    return 0;
}

/* The versioned reads: context at +8, layout version through its +0x88, data or pair at +0x10. */
static uint32_t bb_mutant_layout_version(const uint8_t *owner)
{
    const uint8_t *context = *(const uint8_t *const *)(owner + 8);
    return **(const uint32_t *const *)(context + 0x88);
}

static uint64_t bb_mutant_versioned_data(const uint8_t *owner, int newer)
{
    const uint8_t *data = *(const uint8_t *const *)(owner + 0x10);
    return *(const uint64_t *)(data + (newer ? 0xb8 : 0x70));
}

uint64_t bb_mutant_versioned_qword_signed_version(const uint8_t *owner)
{
    return bb_mutant_versioned_data(owner, (int32_t)bb_mutant_layout_version(owner) >= 3);
}

uint64_t bb_mutant_versioned_qword_from_version_4(const uint8_t *owner)
{
    return bb_mutant_versioned_data(owner, bb_mutant_layout_version(owner) >= 4);
}

uint64_t bb_mutant_versioned_qword_swapped(const uint8_t *owner)
{
    return bb_mutant_versioned_data(owner, bb_mutant_layout_version(owner) < 3);
}

static uint64_t bb_mutant_versioned_pair(const uint8_t *owner, int (*newer)(uint32_t version))
{
    const uint64_t *pair = *(const uint64_t *const *)(owner + 0x10);
    if (!pair)
        return 0;
    return pair[newer(bb_mutant_layout_version(owner)) ? 1 : 0];
}

static int bb_mutant_signed_from_3(uint32_t version)
{
    return (int32_t)version >= 3;
}

static int bb_mutant_from_4(uint32_t version)
{
    return version >= 4;
}

static int bb_mutant_before_3(uint32_t version)
{
    return version < 3;
}

uint64_t bb_mutant_versioned_pair_signed_version(const uint8_t *owner)
{
    return bb_mutant_versioned_pair(owner, bb_mutant_signed_from_3);
}

uint64_t bb_mutant_versioned_pair_from_version_4(const uint8_t *owner)
{
    return bb_mutant_versioned_pair(owner, bb_mutant_from_4);
}

uint64_t bb_mutant_versioned_pair_swapped(const uint8_t *owner)
{
    return bb_mutant_versioned_pair(owner, bb_mutant_before_3);
}

/* The chained calls: slot 0x38 of the object gives the inner object. */
uint64_t bb_mutant_chained_0x98_on_object_itself(void *object, uint64_t argument)
{
    bb_mutant_slot(object, 0x38)(object);
    return bb_mutant_slot(object, 0x98)(object, argument);
}

uint64_t bb_mutant_chained_0x98_without_argument(void *object, uint64_t argument)
{
    (void)argument;
    void *inner = (void *)bb_mutant_slot(object, 0x38)(object);
    return bb_mutant_slot(inner, 0x98)(inner, (uint64_t)0);
}

uint64_t bb_mutant_chained_0x88_passing_argument(void *object, uint64_t argument)
{
    void *inner = (void *)bb_mutant_slot(object, 0x38)(object);
    return bb_mutant_slot(inner, 0x88)(inner, argument);
}

uint64_t bb_mutant_chained_0x88_on_object_itself(void *object)
{
    bb_mutant_slot(object, 0x38)(object);
    return bb_mutant_slot(object, 0x88)(object, (uint64_t)0);
}

/* Batch 32: small records, flags and indexed pairs, each with one rule wrong. */
uint32_t bb_mutant_sized_list_without_count(const uint8_t *list, uint32_t *calls)
{
    (void)calls;
    return *(const uint32_t *)(list + 0x18) * 8 + 4;
}

uint32_t bb_mutant_sized_list_seven_per_entry(const uint8_t *list, uint32_t *calls)
{
    ++*calls;
    return *(const uint32_t *)(list + 0x18) * 7 + 4;
}

uint8_t bb_mutant_two_words_swapped(uint8_t *record, uint16_t first, uint16_t second, uint32_t third)
{
    *(uint32_t *)(record + 0xc) = third;
    *(uint16_t *)(record + 0x8) = second;
    *(uint16_t *)(record + 0xa) = first;
    return 1;
}

uint8_t bb_mutant_two_words_dword_as_word(uint8_t *record, uint16_t first, uint16_t second, uint32_t third)
{
    *(uint16_t *)(record + 0xc) = (uint16_t)third;
    *(uint16_t *)(record + 0x8) = first;
    *(uint16_t *)(record + 0xa) = second;
    return 1;
}

int32_t bb_mutant_stores_minus_one_at_0x10(uint8_t *record)
{
    *(int32_t *)(record + 0x10) = -1;
    return 0;
}

int32_t bb_mutant_stores_minus_two_at_0x14(uint8_t *record)
{
    *(int32_t *)(record + 0x14) = -2;
    return 0;
}

uint32_t bb_mutant_next_value_unmasked(const uint8_t *record)
{
    return *(const uint32_t *)(record + 0xc) + 1;
}

uint32_t bb_mutant_next_value_masked_before_increment(const uint8_t *record)
{
    return (*(const uint32_t *)(record + 0xc) & 0x7fffffff) + 1;
}

uint8_t bb_mutant_qword_above_one_signed(const uint8_t *record)
{
    return *(const int64_t *)(record + 0x98) > 1;
}

uint8_t bb_mutant_qword_above_zero(const uint8_t *record)
{
    return *(const uint64_t *)(record + 0x98) > 0;
}

uint32_t bb_mutant_dword_at_8_unmasked(const uint8_t *record)
{
    return *(const uint32_t *)(record + 8);
}

uint32_t bb_mutant_low_31_bits_of_dword_at_0xc(const uint8_t *record)
{
    return *(const uint32_t *)(record + 0xc) & 0x7fffffff;
}

uint8_t bb_mutant_qwords_low_halves_differ(const uint8_t *record)
{
    return *(const uint32_t *)(record + 0x18) != *(const uint32_t *)(record + 0x30);
}

uint8_t bb_mutant_qwords_equal(const uint8_t *record)
{
    return *(const uint64_t *)(record + 0x18) == *(const uint64_t *)(record + 0x30);
}

int32_t bb_mutant_power_of_two_excluding_zero(uint32_t value)
{
    return value != 0 && (value & (value - 1)) == 0;
}

int32_t bb_mutant_power_of_two_of_whole_register(uint64_t value)
{
    return (value & (value - 1)) == 0;
}

uint8_t bb_mutant_two_qwords_swapped(uint8_t *record, uint64_t first, uint64_t second)
{
    *(uint64_t *)(record + 8) = second;
    *(uint64_t *)(record + 0x10) = first;
    return 1;
}

uint8_t bb_mutant_two_qwords_first_only(uint8_t *record, uint64_t first, uint64_t second)
{
    (void)second;
    *(uint64_t *)(record + 8) = first;
    return 1;
}

void bb_mutant_clears_two_qword_outputs(void *self, uint64_t *first, uint64_t *second)
{
    (void)self;
    *first = 0;
    *second = 0;
}

void bb_mutant_clears_two_dword_outputs(void *self, uint32_t *first, uint32_t *second)
{
    (void)self;
    *first = 0;
    *second = 0;
}

uint8_t *bb_mutant_stores_two_at_8_returning_self(uint8_t *record)
{
    *(uint32_t *)(record + 8) = 2;
    return record;
}

uint8_t *bb_mutant_stores_two_and_zero_returning_null(uint8_t *record)
{
    *(uint32_t *)(record + 8) = 2;
    *(uint32_t *)record = 0;
    return 0;
}

void bb_mutant_clears_qwords_at_0x28_and_0x30(uint8_t *record)
{
    *(uint64_t *)(record + 0x28) = 0;
    *(uint64_t *)(record + 0x30) = 0;
}

void bb_mutant_clears_dword_at_0x28_only(uint8_t *record)
{
    *(uint32_t *)(record + 0x28) = 0;
}

void bb_mutant_copies_qword_0x30_of_pointer_at_0x50(uint8_t *owner)
{
    *(uint64_t *)(owner + 0xb8) = *(const uint64_t *)(*(const uint8_t *const *)(owner + 0x50) + 0x30);
}

void bb_mutant_copies_dword_0x38_of_pointer_at_0x50(uint8_t *owner)
{
    *(uint32_t *)(owner + 0xb8) = *(const uint32_t *)(*(const uint8_t *const *)(owner + 0x50) + 0x38);
}

uint64_t bb_mutant_first_qword_of_signed_indexed_pair(const uint64_t *const *array, int32_t index)
{
    return (*array)[2 * (int64_t)index];
}

uint64_t bb_mutant_second_qword_at_8_byte_stride(const uint64_t *const *array, int32_t index)
{
    return (*array)[(int64_t)index + 1];
}

void bb_mutant_sets_first_qword_of_signed_indexed_pair(uint64_t *const *array, int32_t index, uint64_t value)
{
    (*array)[2 * (int64_t)index] = value;
}

void bb_mutant_sets_second_qword_at_8_byte_stride(uint64_t *const *array, int32_t index, uint64_t value)
{
    (*array)[(int64_t)index + 1] = value;
}

void bb_mutant_advances_pending_without_mark(uint8_t *state)
{
    if (*(void **)(state + 0x28) == 0)
        *(uint32_t *)(state + 0xc) += 1;
}

void bb_mutant_advances_pending_always(uint8_t *state)
{
    *(uint32_t *)(state + 0xc) += 1;
    state[0x18] = 1;
}

void bb_mutant_copies_entry_backwards(uint8_t *owner, uint32_t to, uint32_t from)
{
    uint32_t *entries = *(uint32_t **)(owner + 0x18);
    if (entries)
        entries[from] = entries[to];
}

void bb_mutant_copies_entry_as_word(uint8_t *owner, uint32_t to, uint32_t from)
{
    uint32_t *entries = *(uint32_t **)(owner + 0x18);
    if (entries)
        *(uint16_t *)&entries[to] = (uint16_t)entries[from];
}

void bb_mutant_copies_entry_to_next(uint8_t *owner, uint32_t to, uint32_t from)
{
    uint32_t *entries = *(uint32_t **)(owner + 0x18);
    if (entries)
        entries[to + 1] = entries[from];
}

uint8_t bb_mutant_dword_pairs_first_equal(const int32_t *left, const int32_t *right)
{
    return left[0] == right[0];
}

uint8_t bb_mutant_dword_pairs_second_equal(const int32_t *left, const int32_t *right)
{
    return left[1] == right[1];
}

/* Batch 33: guarded member calls, nullable reads, a range length and a kind test. */
static uint32_t bb_mutant_member_call(const uint8_t *owner, unsigned member_at, unsigned slot, uint32_t without)
{
    void *member = *(void *const *)(owner + member_at);
    if (!member)
        return without;
    return (uint32_t)bb_mutant_slot(member, slot)(member);
}

uint32_t bb_mutant_member_0x90_zero_without_member(const uint8_t *owner)
{
    return bb_mutant_member_call(owner, 0x90, 0x18, 0);
}

uint32_t bb_mutant_member_0x90_slot_0x20(const uint8_t *owner)
{
    return bb_mutant_member_call(owner, 0x90, 0x20, 0xffffffffu);
}

uint32_t bb_mutant_member_0x18_zero_without_member(const uint8_t *owner)
{
    return bb_mutant_member_call(owner, 0x18, 0x18, 0);
}

uint32_t bb_mutant_member_0x18_slot_0x20(const uint8_t *owner)
{
    return bb_mutant_member_call(owner, 0x18, 0x20, 0xffffffffu);
}

uint32_t bb_mutant_member_0x10_slot_0x18_zero_without_member(const uint8_t *owner)
{
    return bb_mutant_member_call(owner, 0x10, 0x18, 0);
}

uint32_t bb_mutant_member_0x10_slot_0x18_of_owner(uint8_t *owner)
{
    if (!*(void *const *)(owner + 0x10))
        return 0xffffffffu;
    return (uint32_t)bb_mutant_slot(owner, 0x18)(owner);
}

uint64_t bb_mutant_nullable_qword_low_half(const uint8_t *holder)
{
    if (!holder || !*(const uint32_t *const *)(holder + 0x18))
        return 0;
    return **(const uint32_t *const *)(holder + 0x18);
}

uint64_t bb_mutant_nullable_qword_minus_one_when_null(const uint8_t *holder)
{
    if (!holder || !*(const uint64_t *const *)(holder + 0x18))
        return (uint64_t)-1;
    return **(const uint64_t *const *)(holder + 0x18);
}

int32_t bb_mutant_nullable_word_unsigned(const uint8_t *holder)
{
    if (holder && *(const uint8_t *const *)(holder + 0x18))
        return *(const uint16_t *)(*(const uint8_t *const *)(holder + 0x18) + 8);
    return -1;
}

int32_t bb_mutant_nullable_word_zero_when_null(const uint8_t *holder)
{
    if (holder && *(const uint8_t *const *)(holder + 0x18))
        return *(const int16_t *)(*(const uint8_t *const *)(holder + 0x18) + 8);
    return 0;
}

uint64_t bb_mutant_range_length_without_mark(const uint8_t *range)
{
    const uint8_t *begin = *(const uint8_t *const *)(range + 0x10);
    const uint8_t *end = *(const uint8_t *const *)(range + 0x18);
    return (uint64_t)(end - begin);
}

uint64_t bb_mutant_range_length_marked_when_empty(const uint8_t *range)
{
    const uint8_t *begin = *(const uint8_t *const *)(range + 0x10);
    const uint8_t *end = *(const uint8_t *const *)(range + 0x18);
    return (uint64_t)(end - begin) | 1;
}

static uint64_t bb_mutant_chained_value(const uint8_t *chain)
{
    const uint8_t *start = *(const uint8_t *const *)(chain + 0x10);
    const uint8_t *middle = *(const uint8_t *const *)start;
    const uint8_t *end = *(const uint8_t *const *)(middle + 0x10);
    return *(const uint64_t *)(end + 0x18);
}

uint8_t bb_mutant_chained_below_signed(const uint8_t *chain)
{
    return (int64_t)bb_mutant_chained_value(chain) < *(const int64_t *)(chain + 0x58);
}

uint8_t bb_mutant_chained_at_most_limit(const uint8_t *chain)
{
    return bb_mutant_chained_value(chain) <= *(const uint64_t *)(chain + 0x58);
}

uint8_t bb_mutant_kind_outside_0_2(const uint8_t *record)
{
    uint32_t kind = *(const uint32_t *)(record + 0x34);
    return kind != 0 && kind != 2;
}

uint8_t bb_mutant_kind_outside_0_2_4_6(const uint8_t *record)
{
    uint32_t kind = *(const uint32_t *)(record + 0x34);
    return kind != 0 && kind != 2 && kind != 4 && kind != 6;
}

void bb_mutant_forward_at_8_slot_0x18(uint8_t *owner, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth,
                                      uint64_t sixth)
{
    void *member = *(void **)(owner + 8);
    if (member)
        bb_mutant_slot(member, 0x18)(member, second, third, fourth, fifth, sixth);
}

void bb_mutant_forward_at_8_without_second(uint8_t *owner, uint64_t second, uint64_t third, uint64_t fourth,
                                           uint64_t fifth, uint64_t sixth)
{
    void *member = *(void **)(owner + 8);
    (void)second;
    if (member)
        bb_mutant_slot(member, 0x10)(member, (uint64_t)0, third, fourth, fifth, sixth);
}

/* Batch 34: field clears and stores, nullable reads, a bit test, a range count and guarded calls. */
void bb_mutant_clears_fields_second_as_qword(uint8_t *fields)
{
    *(uint64_t *)fields = 0;
    *(uint64_t *)(fields + 8) = 0;
    *(uint64_t *)(fields + 0x10) = 0;
    *(uint32_t *)(fields + 0x18) = 0;
}

void bb_mutant_clears_fields_without_fourth(uint8_t *fields)
{
    *(uint64_t *)fields = 0;
    *(uint32_t *)(fields + 8) = 0;
    *(uint64_t *)(fields + 0x10) = 0;
}

void bb_mutant_clears_bytes_as_word_and_dword(uint8_t *fields)
{
    *(uint16_t *)fields = 0;
    *(uint32_t *)(fields + 8) = 0;
}

void bb_mutant_clears_bytes_without_second(uint8_t *fields)
{
    fields[0] = 0;
    *(uint64_t *)(fields + 8) = 0;
}

void bb_mutant_stores_two_qwords_swapped(uint64_t *pair, uint64_t first, uint64_t second)
{
    pair[0] = second;
    pair[1] = first;
}

void bb_mutant_stores_two_qwords_second_as_dword(uint64_t *pair, uint64_t first, uint64_t second)
{
    pair[0] = first;
    *(uint32_t *)(pair + 1) = (uint32_t)second;
}

void bb_mutant_stores_qword_without_clear(uint64_t *pair, uint64_t first)
{
    pair[0] = first;
}

void bb_mutant_stores_qword_as_dword_and_clears(uint64_t *pair, uint64_t first)
{
    *(uint32_t *)pair = (uint32_t)first;
    pair[1] = 0;
}

static void bb_mutant_flag_bit(uint32_t *bits, uint32_t flag, unsigned bit, int clear, int whole)
{
    uint32_t value = whole ? flag : (uint8_t)flag;
    *bits = (clear ? *bits & ~(1u << bit) : *bits) | value << bit;
}

void bb_mutant_sets_bit_1_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_flag_bit(bits, flag, 1, 0, 0);
}

void bb_mutant_sets_bit_1_from_whole_flag(uint32_t *bits, uint32_t flag)
{
    bb_mutant_flag_bit(bits, flag, 1, 1, 1);
}

void bb_mutant_sets_bit_1_from_flag(uint32_t *bits, uint32_t flag)
{
    bb_mutant_flag_bit(bits, flag, 1, 1, 0);
}

void bb_mutant_sets_bit_0_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_flag_bit(bits, flag, 0, 0, 0);
}

void bb_mutant_sets_bit_0_from_whole_flag(uint32_t *bits, uint32_t flag)
{
    bb_mutant_flag_bit(bits, flag, 0, 1, 1);
}

void bb_mutant_sets_bit_0_from_flag(uint32_t *bits, uint32_t flag)
{
    bb_mutant_flag_bit(bits, flag, 0, 1, 0);
}

uint8_t *bb_mutant_advances_by_one_byte(uint8_t *cursor)
{
    *(uint64_t *)(cursor + 0x18) += 1;
    return cursor;
}

void bb_mutant_advances_without_returning_self(uint8_t *cursor)
{
    *(uint64_t *)(cursor + 0x18) += 8;
}

uint8_t *bb_mutant_copies_pointer_itself(uint8_t *target, const uint8_t *source)
{
    *(uint64_t *)(target + 0x10) = *(const uint64_t *)(source + 0x18);
    return target;
}

uint8_t *bb_mutant_copies_qword_low_half(uint8_t *target, const uint8_t *source)
{
    *(uint32_t *)(target + 0x10) = **(const uint32_t *const *)(source + 0x18);
    return target;
}

uint8_t bb_mutant_claims_testing_low_dword(void **slot, void *pointer)
{
    if (*(const uint32_t *)slot)
        return 0;
    *slot = pointer;
    return 1;
}

uint8_t bb_mutant_claims_storing_always(void **slot, void *pointer)
{
    uint8_t empty = *slot == 0;
    *slot = pointer;
    return empty;
}

uint32_t bb_mutant_nullable_dword_minus_one_when_null(const uint8_t *holder)
{
    const uint32_t *value = *(const uint32_t *const *)(holder + 8);
    return value ? *value : 0xffffffffu;
}

uint32_t bb_mutant_nullable_dword_low_word(const uint8_t *holder)
{
    const uint16_t *value = *(const uint16_t *const *)(holder + 8);
    return value ? *value : 0;
}

uint64_t bb_mutant_nullable_qword_at_8_minus_one_when_null(const uint8_t *holder)
{
    const uint64_t *value = *(const uint64_t *const *)(holder + 8);
    return value ? *value : (uint64_t)-1;
}

uint64_t bb_mutant_nullable_qword_at_8_low_half(const uint8_t *holder)
{
    const uint32_t *value = *(const uint32_t *const *)(holder + 8);
    return value ? *value : 0;
}

uint8_t bb_mutant_missing_or_zero_byte(const uint8_t *holder)
{
    const uint8_t *value = *(const uint8_t *const *)(holder + 8);
    return !value || *value == 0;
}

uint8_t bb_mutant_missing_false_when_null(const uint8_t *holder)
{
    const uint32_t *value = *(const uint32_t *const *)(holder + 8);
    return value && *value == 0;
}

uint64_t bb_mutant_qword_difference_reversed(const uint8_t *holder)
{
    const uint8_t *record = *(const uint8_t *const *)(holder + 8);
    return *(const uint64_t *)(record + 0xc8) - *(const uint64_t *)(record + 0xd0);
}

uint64_t bb_mutant_qword_difference_dwords(const uint8_t *holder)
{
    const uint8_t *record = *(const uint8_t *const *)(holder + 8);
    return (uint32_t)(*(const uint32_t *)(record + 0xd0) - *(const uint32_t *)(record + 0xc8));
}

uint64_t bb_mutant_far_qword_at_0x458(const uint8_t *holder)
{
    return *(const uint64_t *)(*(const uint8_t *const *)(holder + 8) + 0x458);
}

uint64_t bb_mutant_far_qword_low_half(const uint8_t *holder)
{
    return *(const uint32_t *)(*(const uint8_t *const *)(holder + 8) + 0x460);
}

uint8_t bb_mutant_nonzero_first_only(const uint8_t *pair)
{
    return *(const uint64_t *)(pair + 8) != 0;
}

uint8_t bb_mutant_nonzero_low_dwords(const uint8_t *pair)
{
    return *(const uint32_t *)(pair + 8) != 0 || *(const uint32_t *)(pair + 0x10) != 0;
}

uint64_t bb_mutant_qword_count_signed(const uint8_t *range)
{
    int64_t distance = *(const int64_t *)(range + 0x18) - *(const int64_t *)(range + 0x10);
    return (uint64_t)(distance >> 3);
}

uint64_t bb_mutant_qword_count_bytes(const uint8_t *range)
{
    return *(const uint64_t *)(range + 0x18) - *(const uint64_t *)(range + 0x10);
}

uint8_t bb_mutant_bit_in_bytes(const uint8_t *holder, uint32_t index)
{
    const uint8_t *bytes = *(const uint8_t *const *)(holder + 0x58);
    return (bytes[index >> 5] >> (index & 31)) & 1;
}

uint8_t bb_mutant_bit_counted_from_top(const uint8_t *holder, uint32_t index)
{
    const uint32_t *words = *(const uint32_t *const *)(holder + 0x58);
    return (words[index >> 5] >> (31 - (index & 31))) & 1;
}

uint8_t bb_mutant_own_slot_0xa8_returning_true(void *object)
{
    bb_mutant_slot(object, 0xa8)(object);
    return 1;
}

uint8_t bb_mutant_own_slot_0xb0_returning_its_result(void *object)
{
    return (uint8_t)bb_mutant_slot(object, 0xb0)(object);
}

void bb_mutant_held_slot_0x40(void **holder)
{
    if (*holder)
        bb_mutant_slot(*holder, 0x40)(*holder);
}

void bb_mutant_held_slot_0x48_given_holder(void **holder)
{
    if (*holder)
        bb_mutant_slot(*holder, 0x48)(holder);
}

uint64_t bb_mutant_part_at_0(uint8_t *owner, const uint8_t *source)
{
    void *handler = *(void *const *)(source + 0x38);
    return bb_mutant_slot(handler, 0x20)(handler, owner);
}

uint64_t bb_mutant_part_slot_0x28(uint8_t *owner, const uint8_t *source)
{
    void *handler = *(void *const *)(source + 0x38);
    return bb_mutant_slot(handler, 0x28)(handler, owner + 8);
}

/* Batch 35: indexed and nullable reads, vector copies, field copies and stores, and small tests. */
typedef float bb_mutant_vector4 __attribute__((vector_size(16)));

uint64_t bb_mutant_second_qword_of_signed_pair(const uint64_t *const *array, int32_t index)
{
    return (*array)[2 * (int64_t)index + 1];
}

uint64_t bb_mutant_first_qword_at_8_byte_stride(const uint64_t *const *array, int32_t index)
{
    return (*array)[index];
}

bb_mutant_vector4 bb_mutant_vector_at_0x0(const uint8_t *object)
{
    return *(const bb_mutant_vector4 *)object;
}

bb_mutant_vector4 bb_mutant_vector_at_0x10_low_half(const uint8_t *object)
{
    bb_mutant_vector4 value = {0, 0, 0, 0};
    __builtin_memcpy(&value, object + 0x10, 8);
    return value;
}

bb_mutant_vector4 bb_mutant_vector_at_0x20(const uint8_t *object)
{
    return *(const bb_mutant_vector4 *)(object + 0x20);
}

float bb_mutant_float_next_index(const uint8_t *object, int32_t index)
{
    return (*(const float *const *)(object + 0x28))[(int64_t)index + 1];
}

float bb_mutant_float_double_stride(const uint8_t *object, int32_t index)
{
    return (*(const float *const *)(object + 0x28))[2 * (int64_t)index];
}

float bb_mutant_float_first_entry(const uint8_t *object)
{
    return **(const float *const *)(object + 0x28);
}

void bb_mutant_merges_bits_without_mask(uint8_t *object, uint32_t bits)
{
    *(uint32_t *)(object + 8) |= bits;
}

void bb_mutant_merges_bits_replacing(uint8_t *object, uint32_t bits)
{
    *(uint32_t *)(object + 8) = bits;
}

void bb_mutant_merges_bits_under_other_mask(uint8_t *object, uint32_t bits)
{
    *(uint32_t *)(object + 8) = (*(uint32_t *)(object + 8) & 0xfcfffc0fu) | bits;
}

void bb_mutant_copies_dword_as_qword(uint8_t *object, const uint8_t *source)
{
    *(uint64_t *)(object + 0x10) = *(const uint64_t *)(source + 8);
    *(uint64_t *)(object + 8) = *(const uint64_t *)source;
}

void bb_mutant_copies_qword_only(uint8_t *object, const uint8_t *source)
{
    *(uint64_t *)(object + 8) = *(const uint64_t *)source;
}

uint8_t *bb_mutant_copies_vector_low_half(uint8_t *destination, const uint8_t *source)
{
    *(uint64_t *)destination = *(const uint64_t *)source;
    return destination;
}

const uint8_t *bb_mutant_copies_vector_returning_source(uint8_t *destination, const uint8_t *source)
{
    *(bb_mutant_vector4 *)destination = *(const bb_mutant_vector4 *)source;
    return source;
}

uint8_t *bb_mutant_copies_second_qword_at_0x10(uint8_t *object, const uint8_t *source)
{
    *(uint64_t *)(object + 0x10) = *(const uint64_t *)(source + 0x10);
    return object;
}

uint8_t *bb_mutant_copies_second_qword_low_half(uint8_t *object, const uint8_t *source)
{
    *(uint32_t *)(object + 0x10) = *(const uint32_t *)(source + 0x18);
    return object;
}

void bb_mutant_stores_dword_from_second(uint8_t *object, const uint32_t *second)
{
    *(uint32_t *)(object + 8) = *second;
}

void bb_mutant_stores_qword_from_third(uint8_t *object, const void *unused, const uint64_t *value)
{
    (void)unused;
    *(uint64_t *)(object + 8) = *value;
}

int32_t bb_mutant_kind_two_or_zero(const uint8_t *object, int32_t value)
{
    return *(const uint32_t *)(object + 8) == 2 ? value : 0;
}

int32_t bb_mutant_kind_below_two_or_minus_one(const uint8_t *object, int32_t value)
{
    return *(const uint32_t *)(object + 8) < 2 ? value : -1;
}

int32_t bb_mutant_kind_below_two_signed(const uint8_t *object, int32_t value)
{
    return *(const int32_t *)(object + 8) < 2 ? value : -1;
}

int32_t bb_mutant_kind_at_most_two_or_minus_one(const uint8_t *object, int32_t value)
{
    return *(const uint32_t *)(object + 8) <= 2 ? value : -1;
}

void bb_mutant_stores_vector_low_half(const uint8_t *object)
{
    **(uint64_t *const *)(object + 8) = *(const uint64_t *)(object + 0x10);
}

void bb_mutant_stores_vector_from_0x20(const uint8_t *object)
{
    **(bb_mutant_vector4 *const *)(object + 8) = *(const bb_mutant_vector4 *)(object + 0x20);
}

void bb_mutant_stores_word_as_dword(const uint8_t *object)
{
    **(uint32_t *const *)(object + 8) = *(const uint32_t *)(object + 0x10);
}

void bb_mutant_stores_word_as_byte(const uint8_t *object)
{
    **(uint8_t *const *)(object + 8) = object[0x10];
}

uint64_t bb_mutant_returns_pointer_at_0x18(const uint8_t *object)
{
    return *(const uint64_t *)(object + 0x18);
}

uint64_t bb_mutant_reads_low_half_through_0x18(const uint8_t *object)
{
    return **(const uint32_t *const *)(object + 0x18);
}

uint32_t bb_mutant_count_times_16(const uint8_t *object)
{
    return *(const uint32_t *)(object + 0xc) * 16;
}

uint32_t bb_mutant_count_times_8_plus_16(const uint8_t *object)
{
    return *(const uint32_t *)(object + 0xc) * 8 + 16;
}

uint8_t bb_mutant_low_dwords_differ(const uint8_t *object)
{
    return *(const uint32_t *)(object + 0x10) != *(const uint32_t *)(object + 0x18);
}

uint8_t bb_mutant_qwords_at_0x10_equal(const uint8_t *object)
{
    return *(const uint64_t *)(object + 0x10) == *(const uint64_t *)(object + 0x18);
}

uint64_t bb_mutant_calls_held_with_object(const uint8_t *object, void *first, uint64_t second)
{
    typedef uint64_t (*held)(const void *, void *, uint64_t);
    (void)second;
    return (*(const held *)(object + 8))(object, first, second);
}

uint64_t bb_mutant_calls_held_swapped(const uint8_t *object, void *first, uint64_t second)
{
    typedef uint64_t (*held)(uint64_t, void *);
    return (*(const held *)(object + 8))(second, first);
}

void bb_mutant_packs_whole_flag(uint32_t *packed, uint32_t flag, uint32_t high)
{
    *packed = flag | high << 28;
}

void bb_mutant_packs_into_old_bits(uint32_t *packed, uint32_t flag, uint32_t high)
{
    *packed |= (uint8_t)flag | high << 28;
}

void bb_mutant_packs_high_at_24(uint32_t *packed, uint32_t flag, uint32_t high)
{
    *packed = (uint8_t)flag | high << 24;
}

void bb_mutant_stores_minus_one_qword(uint64_t *value)
{
    *value = (uint64_t)-1;
}

void bb_mutant_stores_minus_one_word(uint16_t *value)
{
    *value = 0xffff;
}

uint32_t bb_mutant_nullable_0x2c_minus_one(const uint8_t *object)
{
    return object ? *(const uint32_t *)(object + 0x2c) : 0xffffffffu;
}

uint32_t bb_mutant_nullable_0x2c_word(const uint8_t *object)
{
    return object ? *(const uint16_t *)(object + 0x2c) : 0;
}

/* Batch 36: small stores and clears, comparisons, a small-buffer string and guarded calls. */
uint64_t bb_mutant_qword_count_at_0x18_signed(const uint8_t *range)
{
    return (uint64_t)((*(const int64_t *)(range + 0x20) - *(const int64_t *)(range + 0x18)) / 8);
}

uint64_t bb_mutant_qword_count_at_0x18_bytes(const uint8_t *range)
{
    return *(const uint64_t *)(range + 0x20) - *(const uint64_t *)(range + 0x18);
}

uint8_t bb_mutant_pointer_at_0_low_dword_nonzero(const uint32_t *object)
{
    return *object != 0;
}

uint8_t bb_mutant_pointer_at_0_zero(const uint64_t *object)
{
    return *object == 0;
}

void bb_mutant_clears_qwords_at_0_and_8(uint64_t *object)
{
    object[0] = 0;
    object[1] = 0;
}

void bb_mutant_clears_qword_at_0_only(uint64_t *object)
{
    object[0] = 0;
}

uint64_t *bb_mutant_clears_first_qword_returning_self(uint64_t *pair)
{
    pair[0] = 0;
    return pair;
}

uint32_t *bb_mutant_clears_low_dwords_returning_self(uint32_t *pair)
{
    pair[0] = 0;
    pair[2] = 0;
    return pair;
}

void bb_mutant_sets_bit_27_without_clearing(uint32_t *bits, uint32_t flag)
{
    *bits |= (uint32_t)(uint8_t)flag << 27;
}

void bb_mutant_sets_bit_27_from_nonzero_flag(uint32_t *bits, uint32_t flag)
{
    *bits = (*bits & ~(1u << 27)) | (uint32_t)(flag != 0) << 27;
}

void bb_mutant_sets_bit_27_from_flag(uint32_t *bits, uint32_t flag)
{
    *bits = (*bits & ~(1u << 27)) | (uint32_t)(uint8_t)flag << 27;
}

void bb_mutant_sets_bit_29_without_clearing(uint32_t *bits, uint32_t flag)
{
    *bits |= (uint32_t)(uint8_t)flag << 29;
}

void bb_mutant_sets_bit_29_from_nonzero_flag(uint32_t *bits, uint32_t flag)
{
    *bits = (*bits & ~(1u << 29)) | (uint32_t)(flag != 0) << 29;
}

void bb_mutant_sets_bit_29_from_flag(uint32_t *bits, uint32_t flag)
{
    *bits = (*bits & ~(1u << 29)) | (uint32_t)(uint8_t)flag << 29;
}

const uint8_t *bb_mutant_text_inline_at_capacity_8(const uint8_t *string)
{
    return *(const uint64_t *)(string + 0x30) > 8 ? *(const uint8_t *const *)(string + 0x18) : string + 0x18;
}

const uint8_t *bb_mutant_text_capacity_low_dword(const uint8_t *string)
{
    return *(const uint32_t *)(string + 0x30) >= 8 ? *(const uint8_t *const *)(string + 0x18) : string + 0x18;
}

const uint8_t *bb_mutant_text_signed_capacity(const uint8_t *string)
{
    return *(const int64_t *)(string + 0x30) >= 8 ? *(const uint8_t *const *)(string + 0x18) : string + 0x18;
}

void bb_mutant_copies_qword_at_0x80_to_second(const uint8_t *object, uint64_t *out)
{
    *out = *(const uint64_t *)(object + 0x80);
}

void bb_mutant_copies_dword_at_0x7c_to_second(const uint8_t *object, uint32_t *out)
{
    *out = *(const uint32_t *)(object + 0x7c);
}

void bb_mutant_own_slot_0x10_if_present(void *object)
{
    if (object)
        (*(void (*const *const *)(void *))object)[2](object);
}

void bb_mutant_own_slot_8_without_object(void *object)
{
    if (object)
        (*(void (*const *const *)(void *))object)[1](0);
}

void bb_mutant_stores_qword_and_qword_at_0_and_8(uint64_t *object, uint64_t qword, uint64_t dword)
{
    object[0] = qword;
    object[1] = dword;
}

void bb_mutant_stores_dword_and_dword_at_0_and_8(uint32_t *object, uint64_t qword, uint32_t dword)
{
    object[0] = (uint32_t)qword;
    object[2] = dword;
}

void bb_mutant_stores_byte_at_next_index(uint8_t *object, int32_t index, uint8_t value)
{
    (*(uint8_t **)(object + 0x10))[(int64_t)index + 1] = value;
}

void bb_mutant_stores_word_at_signed_index(uint8_t *object, int32_t index, uint16_t value)
{
    __builtin_memcpy(*(uint8_t **)(object + 0x10) + index, &value, 2);
}

void bb_mutant_counts_up_without_marking(uint8_t *object)
{
    (*(uint32_t *)(object + 0xc))++;
}

void bb_mutant_counts_up_word_and_marks(uint8_t *object)
{
    (*(uint16_t *)(object + 0xc))++;
    object[0x18] = 1;
}

void bb_mutant_marks_without_counting(uint8_t *object)
{
    object[0x18] = 1;
}

uint8_t bb_mutant_first_dword_below_other_unsigned(const uint32_t *first, const uint32_t *second)
{
    return *first < *second;
}

uint8_t bb_mutant_signed_dword_at_most_other(const int32_t *first, const int32_t *second)
{
    return *first <= *second;
}

void bb_mutant_stores_two_dwords_swapped(uint32_t *pair, uint32_t first, uint32_t second)
{
    pair[0] = second;
    pair[1] = first;
}

void bb_mutant_stores_second_dword_as_qword(uint32_t *pair, uint32_t first, uint64_t second)
{
    pair[0] = first;
    __builtin_memcpy(pair + 1, &second, 8);
}

uint32_t bb_mutant_bit_1_of_dword_at_0x100(const void *unused, const uint8_t *object)
{
    (void)unused;
    return *(const uint32_t *)(object + 0x100) >> 1 & 1;
}

uint32_t bb_mutant_low_byte_of_dword_at_0x100(const void *unused, const uint8_t *object)
{
    (void)unused;
    return *(const uint32_t *)(object + 0x100) & 0xff;
}

uint32_t bb_mutant_low_bit_at_0xfc(const void *unused, const uint8_t *object)
{
    (void)unused;
    return *(const uint32_t *)(object + 0xfc) & 1;
}

uint8_t bb_mutant_dword_at_4_below_other_signed(const uint8_t *first, const uint8_t *second)
{
    return *(const int32_t *)(first + 4) < *(const int32_t *)(second + 4);
}

uint8_t bb_mutant_dword_at_4_at_most_other(const uint8_t *first, const uint8_t *second)
{
    return *(const uint32_t *)(first + 4) <= *(const uint32_t *)(second + 4);
}

uint8_t bb_mutant_dword_at_0_below_other_unsigned(const uint32_t *first, const uint32_t *second)
{
    return *first < *second;
}

void bb_mutant_stores_byte_at_0x10_as_word(const uint8_t *object)
{
    __builtin_memcpy(*(uint8_t *const *)(object + 8), object + 0x10, 2);
}

void bb_mutant_stores_byte_at_0x11_through_pointer_at_8(const uint8_t *object)
{
    **(uint8_t *const *)(object + 8) = object[0x11];
}

uint32_t bb_mutant_clears_dword_at_third_returning_zero(const void *first, const void *second, uint32_t *out)
{
    (void)first;
    (void)second;
    *out = 0;
    return 0;
}

uint32_t bb_mutant_clears_qword_at_second_returning_zero(const void *first, uint64_t *second, const void *out)
{
    (void)first;
    (void)out;
    *second = 0;
    return 0;
}

void bb_mutant_copies_pointer_through_third(const void *unused, uint8_t *object, const uint8_t *source)
{
    (void)unused;
    *(uint32_t *)(object + 0x10) = (uint32_t)*(const uint64_t *)(source + 0x18);
}

void bb_mutant_copies_qword_through_third_to_0x10(const void *unused, uint8_t *object, const uint8_t *source)
{
    (void)unused;
    *(uint64_t *)(object + 0x10) = **(const uint64_t *const *)(source + 0x18);
}

uint8_t bb_mutant_low_dwords_at_0_equal(const uint32_t *first, const uint32_t *second)
{
    return *first == *second;
}

uint8_t bb_mutant_qwords_at_0_differ(const uint64_t *first, const uint64_t *second)
{
    return *first != *second;
}

uint8_t *bb_mutant_address_of_byte_at_signed_index(uint8_t *const *array, int32_t index)
{
    return *array + index;
}

uint16_t *bb_mutant_address_of_word_at_next_index(uint16_t *const *array, int32_t index)
{
    return *array + (int64_t)index + 1;
}

uint8_t bb_mutant_clears_dword_at_0x7c_returning_true(uint8_t *object)
{
    *(uint32_t *)(object + 0x7c) = 0;
    return 1;
}

uint8_t bb_mutant_returns_true_only(void)
{
    return 1;
}

void bb_mutant_passes_zero_to_slot_0x10_at_0x100(const uint8_t *owner)
{
    uint8_t *object = *(uint8_t *const *)(owner + 8) + 0x100;
    (*(void (*const *const *)(void *, uint32_t))object)[2](object, 0);
}

void bb_mutant_passes_one_to_slot_8_at_0x100(const uint8_t *owner)
{
    uint8_t *object = *(uint8_t *const *)(owner + 8) + 0x100;
    (*(void (*const *const *)(void *, uint32_t))object)[1](object, 1);
}

/* Batch 37: list searches, table scans, small-buffer strings, swaps, rectangle sizes and own-table calls. */
void bb_mutant_swaps_qword_only(uint64_t *a, uint64_t *b)
{
    uint64_t qword = a[0];
    a[0] = b[0];
    b[0] = qword;
}

void bb_mutant_copies_second_record_into_first(uint64_t *a, const uint64_t *b)
{
    a[0] = b[0];
    a[1] = b[1];
}

void bb_mutant_swaps_without_last_dword(uint32_t *a, uint32_t *b)
{
    for (int i = 0; i < 3; i++) {
        uint32_t held = a[i];
        a[i] = b[i];
        b[i] = held;
    }
}

static const uint8_t *bb_mutant_string_text(const uint8_t *string)
{
    return *(const uint64_t *)(string + 0x18) >= 8 ? *(const uint8_t *const *)string : string;
}

const uint8_t *bb_mutant_text_of_first_string_only(const uint8_t *holder)
{
    return bb_mutant_string_text(*(const uint8_t *const *)(holder + 0x30) + 0x8);
}

const uint8_t *bb_mutant_text_by_size_of_first(const uint8_t *holder)
{
    const uint8_t *strings = *(const uint8_t *const *)(holder + 0x30);
    return bb_mutant_string_text(strings + (*(const uint64_t *)(strings + 0x18) ? 0x40 : 0x8));
}

const uint8_t *bb_mutant_text_of_inline_strings(const uint8_t *holder)
{
    const uint8_t *strings = *(const uint8_t *const *)(holder + 0x30);
    return strings + (*(const uint64_t *)(strings + 0x50) ? 0x40 : 0x8);
}

/* A node: next at 0x10, key at 0x18; the value at VALUE_AT is VALUE_SIZE bytes. */
static uint8_t bb_mutant_find_node(const uint8_t *list, uint64_t key, uint8_t *out, int skip_first, int low_word,
                                   int last_wins, int value_at, int value_size)
{
    const uint8_t *node = *(const uint8_t *const *)(list + 0x30);
    const uint8_t *found = 0;
    if (skip_first && node)
        node = *(const uint8_t *const *)(node + 0x10);
    for (; node; node = *(const uint8_t *const *)(node + 0x10)) {
        uint32_t held = *(const uint32_t *)(node + 0x18);
        int same = low_word ? (uint16_t)held == (uint16_t)key : held == (uint32_t)key;
        if (same) {
            found = node;
            if (!last_wins)
                break;
        }
    }
    if (!found)
        return 0;
    __builtin_memcpy(out, found + value_at, value_size);
    return 1;
}

uint8_t bb_mutant_finds_vector_after_first_node(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 1, 0, 0, 0x20, 16);
}

uint8_t bb_mutant_finds_vector_by_low_word(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 1, 0, 0x20, 16);
}

uint8_t bb_mutant_finds_last_vector_by_key(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 0, 1, 0x20, 16);
}

uint8_t bb_mutant_finds_dword_after_first_node(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 1, 0, 0, 0x1c, 4);
}

uint8_t bb_mutant_finds_dword_by_low_word(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 1, 0, 0x1c, 4);
}

uint8_t bb_mutant_finds_last_dword_by_key(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 0, 1, 0x1c, 4);
}

uint8_t bb_mutant_finds_byte_after_first_node(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 1, 0, 0, 0x1c, 1);
}

uint8_t bb_mutant_finds_byte_by_low_word(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 1, 0, 0x1c, 1);
}

uint8_t bb_mutant_finds_last_byte_by_key(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 0, 1, 0x1c, 1);
}

/* A flag at FLAG_AT; the float at CURRENT_AT goes to CURRENT_AT + 4; VALUE_SIZE bytes from the
   source the pointer at 0x28 points at go to VALUE_AT. */
static void bb_mutant_take_flag(uint8_t *object, uint32_t flag, int flag_at, int current_at, int value_at, int value_size,
                                int always, int keep_previous, int whole_flag)
{
    int changed = whole_flag ? object[flag_at] != flag : object[flag_at] != (uint8_t)flag;
    if (!changed && !always)
        return;
    object[flag_at] = (uint8_t)flag;
    if (!keep_previous)
        __builtin_memcpy(object + current_at + 4, object + current_at, 4);
    __builtin_memcpy(object + value_at, *(const uint8_t *const *)(object + 0x28), value_size);
}

void bb_mutant_takes_flag_at_0x58_always(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x58, 0x48, 0x44, 4, 1, 0, 0);
}

void bb_mutant_takes_flag_at_0x58_keeping_previous(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x58, 0x48, 0x44, 4, 0, 1, 0);
}

void bb_mutant_takes_whole_flag_at_0x58(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x58, 0x48, 0x44, 4, 0, 0, 1);
}

void bb_mutant_takes_flag_at_0x4c_always(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x4c, 0x3c, 0x3b, 1, 1, 0, 0);
}

void bb_mutant_takes_flag_at_0x4c_keeping_previous(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x4c, 0x3c, 0x3b, 1, 0, 1, 0);
}

void bb_mutant_takes_whole_flag_at_0x4c(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x4c, 0x3c, 0x3b, 1, 0, 0, 1);
}

static uint64_t bb_mutant_pack_size(uint32_t width, uint32_t height)
{
    return (uint64_t)height << 32 | width;
}

static uint64_t bb_mutant_rect_size(const uint8_t *holder, uint8_t flag, int swapped)
{
    const uint8_t *record = *(const uint8_t *const *)(holder + 0x10);
    const uint32_t *edges = (const uint32_t *)(record + 0x40);
    if (flag && !(record[0xb] & flag))
        return 0;
    uint32_t width = edges[2] - edges[0], height = edges[3] - edges[1];
    return swapped ? bb_mutant_pack_size(height, width) : bb_mutant_pack_size(width, height);
}

uint64_t bb_mutant_rect_size_ignoring_flag(const uint8_t *holder)
{
    return bb_mutant_rect_size(holder, 0, 0);
}

uint64_t bb_mutant_rect_size_swapped(const uint8_t *holder)
{
    return bb_mutant_rect_size(holder, 0x40, 1);
}

uint64_t bb_mutant_rect_size_under_flag_0x80(const uint8_t *holder)
{
    return bb_mutant_rect_size(holder, 0x80, 0);
}

uint64_t bb_mutant_word_rect_size_unwrapped(const int16_t *object)
{
    return bb_mutant_pack_size((uint32_t)(object[0x16] - object[0x14]), (uint32_t)(object[0x17] - object[0x15]));
}

uint64_t bb_mutant_word_rect_size_zero_extended(const int16_t *object)
{
    return bb_mutant_pack_size((uint16_t)(object[0x16] - object[0x14]), (uint16_t)(object[0x17] - object[0x15]));
}

uint64_t bb_mutant_word_rect_size_swapped(const int16_t *object)
{
    return bb_mutant_pack_size((uint32_t)(int16_t)(object[0x17] - object[0x15]), (uint32_t)(int16_t)(object[0x16] - object[0x14]));
}

void bb_mutant_stores_object_at_0x80_without_call(const uint8_t *holder, uint64_t *out)
{
    *out = *(const uint64_t *)(holder + 0x80);
}

void bb_mutant_calls_slot_0x10_of_object_at_0x80_and_stores_it(const uint8_t *holder, uint64_t *out)
{
    void *held = *(void *const *)(holder + 0x80);
    (*(void (*const *const *)(void *))held)[2](held);
    *out = *(const uint64_t *)(holder + 0x80);
}

void bb_mutant_calls_own_slot_0x28_with_7_only(void *object)
{
    (*(void (*const *const *)(void *, uint32_t))object)[5](object, 7);
}

void bb_mutant_calls_own_slot_0x28_with_8_then_slot_0x38(void *object)
{
    (*(void (*const *const *)(void *, uint32_t))object)[5](object, 8);
    (*(void (*const *const *)(void *))object)[7](object);
}

static void bb_mutant_clear_keys(uint8_t *table, int below_last, uint32_t kept, int stride)
{
    int32_t last = *(const int32_t *)(table + 0xc);
    uint8_t *entries = *(uint8_t *const *)table;
    for (int64_t i = 0; below_last ? i < last : i <= last; i++)
        *(uint64_t *)(entries + stride * i) = ~(uint64_t)0;
    *(uint32_t *)(table + 8) &= kept;
}

void bb_mutant_clears_keys_below_last(uint8_t *table)
{
    bb_mutant_clear_keys(table, 1, 0x80000000u, 0x10);
}

void bb_mutant_clears_keys_and_all_flags(uint8_t *table)
{
    bb_mutant_clear_keys(table, 0, 0, 0x10);
}

void bb_mutant_clears_keys_of_0x18_byte_entries(uint8_t *table)
{
    bb_mutant_clear_keys(table, 0, 0x80000000u, 0x18);
}

void bb_mutant_clears_keys_setting_bit_31(uint8_t *table)
{
    bb_mutant_clear_keys(table, 0, 0x80000000u, 0x10);
    *(uint32_t *)(table + 8) = 0x80000000u;
}

static int64_t bb_mutant_first_used(const uint8_t *table, int stride, int low_dword, int or_last)
{
    int32_t last = *(const int32_t *)(table + 0xc);
    const uint8_t *entries = *(const uint8_t *const *)table;
    int64_t i = 0;
    for (; i <= last; i++) {
        int empty = low_dword ? *(const uint32_t *)(entries + stride * i) == 0xffffffffu
                              : *(const uint64_t *)(entries + stride * i) == ~(uint64_t)0;
        if (!empty)
            return i;
    }
    return or_last ? last : i;
}

int64_t bb_mutant_first_used_0x18_by_low_dword(const uint8_t *table)
{
    return bb_mutant_first_used(table, 0x18, 1, 0);
}

int64_t bb_mutant_first_used_0x18_with_wrong_stride(const uint8_t *table)
{
    return bb_mutant_first_used(table, 0x10, 0, 0);
}

int64_t bb_mutant_first_used_0x18_or_last(const uint8_t *table)
{
    return bb_mutant_first_used(table, 0x18, 0, 1);
}

int64_t bb_mutant_first_used_0x10_by_low_dword(const uint8_t *table)
{
    return bb_mutant_first_used(table, 0x10, 1, 0);
}

int64_t bb_mutant_first_used_0x10_with_wrong_stride(const uint8_t *table)
{
    return bb_mutant_first_used(table, 0x18, 0, 0);
}

int64_t bb_mutant_first_used_0x10_or_last(const uint8_t *table)
{
    return bb_mutant_first_used(table, 0x10, 0, 1);
}

/* Batch 38: one-instruction stores, copies and reads, small tests, an atomic exchange and argument passthroughs. */
void bb_mutant_stores_two_dwords_at_8_swapped(uint32_t *object, uint32_t first, uint32_t second)
{
    object[2] = second;
    object[3] = first;
}

void bb_mutant_stores_third_as_qword_at_0xc(uint32_t *object, uint32_t first, uint64_t second)
{
    object[2] = first;
    __builtin_memcpy(object + 3, &second, 8);
}

void bb_mutant_stores_two_dwords_at_4_and_8(uint32_t *object, uint32_t first, uint32_t second)
{
    object[1] = first;
    object[2] = second;
}

void bb_mutant_copies_vector_low_half_to_first(uint64_t *destination, const uint64_t *source)
{
    destination[0] = source[0];
}

void bb_mutant_copies_vector_from_first_to_second(const uint64_t *destination, uint64_t *source)
{
    source[0] = destination[0];
    source[1] = destination[1];
}

void bb_mutant_stores_three_dwords_without_third(uint32_t *object, uint32_t first, uint32_t second)
{
    object[0] = first;
    object[1] = second;
}

void bb_mutant_stores_three_dwords_rotated(uint32_t *object, uint32_t first, uint32_t second, uint32_t third)
{
    object[0] = second;
    object[1] = third;
    object[2] = first;
}

uint32_t bb_mutant_second_qword_nonzero(const void *unused, uint64_t value)
{
    (void)unused;
    return value != 0;
}

uint32_t bb_mutant_second_argument_low_byte_nonzero(const void *unused, uint32_t value)
{
    (void)unused;
    return (uint8_t)value != 0;
}

uint32_t bb_mutant_kind_at_most_two_or_zero(uint32_t kind)
{
    return kind <= 2 ? kind : 0;
}

uint32_t bb_mutant_kind_below_two_signed_or_zero(int32_t kind)
{
    return kind < 2 ? (uint32_t)kind : 0;
}

void bb_mutant_stores_minus_one_low_dword(uint32_t *value)
{
    *value = 0xffffffffu;
}

uint32_t bb_mutant_passes_first_dword(uint32_t first)
{
    return first;
}

uint32_t bb_mutant_passes_second_dword(uint32_t first, uint32_t second)
{
    (void)first;
    return second;
}

uint32_t bb_mutant_passes_third_dword(uint32_t first, uint32_t second, uint32_t third)
{
    (void)first;
    (void)second;
    return third;
}

uint32_t bb_mutant_passes_first_low_word(uint32_t first)
{
    return (uint16_t)first;
}

uint32_t bb_mutant_passes_second_low_word(uint32_t first, uint32_t second)
{
    (void)first;
    return (uint16_t)second;
}

void bb_mutant_stores_two_in_first_qword(uint64_t *value)
{
    *value = 2;
}

void bb_mutant_stores_one_in_first_dword(uint32_t *value)
{
    *value = 1;
}

uint32_t bb_mutant_dword_at_0x20_times_8(const uint8_t *object)
{
    return *(const uint32_t *)(object + 0x20) * 8;
}

uint32_t bb_mutant_dword_at_0x1c_times_4(const uint8_t *object)
{
    return *(const uint32_t *)(object + 0x1c) * 4;
}

uint32_t bb_mutant_dword_at_0x20_plus_4(const uint8_t *object)
{
    return *(const uint32_t *)(object + 0x20) + 4;
}

uint32_t bb_mutant_exchanges_dword_always(uint32_t *value, uint32_t replacement)
{
    return __sync_lock_test_and_set(value, replacement);
}

uint32_t bb_mutant_compare_exchanges_returning_new(uint32_t *value, uint32_t replacement, uint32_t expected)
{
    __sync_val_compare_and_swap(value, expected, replacement);
    return *value;
}

uint32_t bb_mutant_compare_exchanges_qword_expected(uint32_t *value, uint32_t replacement, uint64_t expected)
{
    uint32_t old = *value;
    if (old == expected)
        *value = replacement;
    return old;
}

uint32_t bb_mutant_pointer_at_8_of_second_low_dword(const void *unused, const uint8_t *object)
{
    (void)unused;
    return (uint32_t)*(const uint64_t *)(object + 8);
}

uint32_t bb_mutant_word_through_pointer_at_8_of_second(const void *unused, const uint8_t *object)
{
    (void)unused;
    return **(const uint16_t *const *)(object + 8);
}

uint32_t bb_mutant_dword_after_pointer_at_8_of_second(const void *unused, const uint8_t *object)
{
    (void)unused;
    return (*(const uint32_t *const *)(object + 8))[1];
}

uint8_t *bb_mutant_address_of_byte_at_unsigned_index(uint8_t *const *array, uint32_t index)
{
    return *array + index;
}

void bb_mutant_stores_flag_as_dword(uint32_t *flag, uint32_t value)
{
    *flag = value;
}

void bb_mutant_stores_nonzero_flag(uint8_t *flag, uint32_t value)
{
    *flag = value != 0;
}

void bb_mutant_copies_qword_from_second_to_first(uint64_t *destination, const uint64_t *source)
{
    *destination = *source;
}

void bb_mutant_copies_word_from_second_to_first(uint16_t *destination, const uint16_t *source)
{
    *destination = *source;
}

typedef float bb_mutant_vector4_b38 __attribute__((vector_size(16)));

bb_mutant_vector4_b38 bb_mutant_vector_at_0x30(const uint8_t *object)
{
    return *(const bb_mutant_vector4_b38 *)(object + 0x30);
}

uint8_t bb_mutant_low_bit_of_byte_at_0x29(const uint8_t *object)
{
    return object[0x29] & 1;
}

uint8_t bb_mutant_bit_7_of_byte_at_0x28(const uint8_t *object)
{
    return object[0x28] >> 7;
}

uint8_t bb_mutant_byte_at_0x28_nonzero(const uint8_t *object)
{
    return object[0x28] != 0;
}

unsigned __int128 bb_mutant_zero_rax_minus_one_rdx(void)
{
    return (unsigned __int128)~(uint64_t)0 << 64;
}

unsigned __int128 bb_mutant_one_sixteen_byte_result(void)
{
    return 1;
}

/* Batch 39: guarded flag calls, list searches, cached-value refreshes, record copies and clears, a three-key match. */
/* The flag slot SLOT of the object held at OBJECT_AT gives, called with it alone; WHEN_MISSING without one. */
static uint8_t bb_mutant_held_flag(const uint8_t *holder, int object_at, int slot, uint8_t when_missing)
{
    void *object = *(void *const *)(holder + object_at);
    if (!object)
        return when_missing;
    return (*(uint8_t (*const *const *)(void *))object)[slot / 8](object);
}

uint8_t bb_mutant_flag_slot_0x40_at_0x10(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x10, 0x40, 0);
}

uint8_t bb_mutant_flag_slot_0x48_at_0x10_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x10, 0x48, 1);
}

uint8_t bb_mutant_flag_slot_0x68_at_0x10(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x10, 0x68, 0);
}

uint8_t bb_mutant_flag_slot_0x70_at_0x10_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x10, 0x70, 1);
}

uint8_t bb_mutant_flag_slot_0xe8_at_0x68(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x68, 0xe8, 0);
}

uint8_t bb_mutant_flag_slot_0xf0_at_0x68_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x68, 0xf0, 1);
}

uint8_t bb_mutant_flag_slot_0x40_at_0x18(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x18, 0x40, 0);
}

uint8_t bb_mutant_flag_slot_0x48_at_0x18_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x18, 0x48, 1);
}

uint8_t bb_mutant_flag_slot_0x38_at_0x18(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x18, 0x38, 0);
}

uint8_t bb_mutant_flag_slot_0x40_at_0x18_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x18, 0x40, 1);
}

uint8_t bb_mutant_flag_slot_0x80_at_0x10(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x10, 0x80, 0);
}

uint8_t bb_mutant_flag_slot_0x88_at_0x10_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x10, 0x88, 1);
}

uint8_t bb_mutant_flag_slot_0x28_at_0x30(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x30, 0x28, 0);
}

uint8_t bb_mutant_flag_slot_0x30_at_0x30_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x30, 0x30, 1);
}

uint8_t bb_mutant_flag_at_0x90_ignoring_busy(const uint8_t *owner)
{
    return bb_mutant_held_flag(owner, 0x90, 0x28, 0);
}

uint8_t bb_mutant_busy_low_dword_at_0xa8(const uint8_t *owner)
{
    if (*(const uint32_t *)(owner + 0xa8))
        return 1;
    return bb_mutant_held_flag(owner, 0x90, 0x28, 0);
}

uint8_t bb_mutant_flag_at_0x88_ignoring_busy(const uint8_t *owner)
{
    return bb_mutant_held_flag(owner, 0x88, 0x28, 0);
}

uint8_t bb_mutant_busy_low_dword_at_0xa0(const uint8_t *owner)
{
    if (*(const uint32_t *)(owner + 0xa0))
        return 1;
    return bb_mutant_held_flag(owner, 0x88, 0x28, 0);
}

static uint64_t bb_mutant_own_slot_0x38(void *object)
{
    return (*(uint64_t (*const *const *)(void *))object)[7](object);
}

uint8_t bb_mutant_own_slot_0x38_low_byte_nonzero(void *object)
{
    if (!*(void *const *)((uint8_t *)object + 0x40))
        return 0;
    return (uint8_t)bb_mutant_own_slot_0x38(object) != 0;
}

uint8_t bb_mutant_own_slot_0x38_ignoring_enabled(void *object)
{
    return (uint32_t)bb_mutant_own_slot_0x38(object) != 0;
}

uint8_t bb_mutant_own_slot_0x38_qword_nonzero(void *object)
{
    if (!*(void *const *)((uint8_t *)object + 0x40))
        return 0;
    return bb_mutant_own_slot_0x38(object) != 0;
}

uint8_t bb_mutant_weighted_flag_when_nonzero(const uint8_t *holder)
{
    if (*(const float *)(holder + 0x10) == 0.0f)
        return 0;
    return bb_mutant_held_flag(holder, 0x8, 0x68, 0);
}

uint8_t bb_mutant_weighted_flag_ignoring_weight(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x8, 0x68, 0);
}

uint8_t bb_mutant_weighted_flag_by_bits(const uint8_t *holder)
{
    if (*(const uint32_t *)(holder + 0x10) != 0)
        return 0;
    return bb_mutant_held_flag(holder, 0x8, 0x68, 0);
}

uint8_t bb_mutant_finds_word_after_first_node(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 1, 0, 0, 0x1c, 2);
}

uint8_t bb_mutant_finds_word_by_low_word(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 1, 0, 0x1c, 2);
}

uint8_t bb_mutant_finds_last_word_by_key(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 0, 1, 0x1c, 2);
}

uint8_t bb_mutant_finds_qword_after_first_node(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 1, 0, 0, 0x20, 8);
}

uint8_t bb_mutant_finds_qword_by_low_word(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 1, 0, 0x20, 8);
}

uint8_t bb_mutant_finds_last_qword_by_key(const uint8_t *list, uint64_t key, uint8_t *out)
{
    return bb_mutant_find_node(list, key, out, 0, 0, 1, 0x20, 8);
}

void bb_mutant_takes_flag_at_0x68_always(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x68, 0x58, 0x50, 8, 1, 0, 0);
}

void bb_mutant_takes_flag_at_0x68_keeping_previous(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x68, 0x58, 0x50, 8, 0, 1, 0);
}

void bb_mutant_takes_whole_flag_at_0x68(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x68, 0x58, 0x50, 8, 0, 0, 1);
}

void bb_mutant_takes_flag_at_0x50_always(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x50, 0x40, 0x3e, 2, 1, 0, 0);
}

void bb_mutant_takes_flag_at_0x50_keeping_previous(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x50, 0x40, 0x3e, 2, 0, 1, 0);
}

void bb_mutant_takes_whole_flag_at_0x50(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag(object, flag, 0x50, 0x40, 0x3e, 2, 0, 0, 1);
}

void bb_mutant_copies_three_vectors(uint8_t *destination, const uint8_t *source)
{
    __builtin_memcpy(destination, source, 0x30);
}

void bb_mutant_copies_four_vectors_reversed(uint8_t *destination, const uint8_t *source)
{
    for (int row = 0; row < 4; row++)
        __builtin_memcpy(destination + 0x10 * row, source + 0x10 * (3 - row), 0x10);
}

void bb_mutant_clears_four_qwords_from_8(uint64_t *object)
{
    for (int i = 1; i < 5; i++)
        object[i] = 0;
}

void bb_mutant_clears_five_dwords(uint32_t *object)
{
    for (int i = 0; i < 5; i++)
        object[i] = 0;
}

/* The three keys at 0x14, 0x10 and THIRD_AT; the armed byte at 0x19, the matched byte at 0x18. */
static uint8_t bb_mutant_claim_match(uint8_t *match, uint32_t first, uint32_t second, uint32_t third, int third_at,
                                     int ignore_armed, int mark, int ignore_third)
{
    if (!ignore_armed && !match[0x19])
        return 0;
    if (*(const uint32_t *)(match + 0x14) != first || *(const uint32_t *)(match + 0x10) != second)
        return 0;
    if (!ignore_third && *(const uint32_t *)(match + third_at) != third)
        return 0;
    if (mark)
        match[0x18] = 1;
    return 1;
}

uint8_t bb_mutant_claims_match_ignoring_armed_at_0x24(uint8_t *match, uint32_t first, uint32_t second, uint32_t third)
{
    return bb_mutant_claim_match(match, first, second, third, 0x24, 1, 1, 0);
}

uint8_t bb_mutant_claims_match_without_marking_at_0x24(uint8_t *match, uint32_t first, uint32_t second, uint32_t third)
{
    return bb_mutant_claim_match(match, first, second, third, 0x24, 0, 0, 0);
}

uint8_t bb_mutant_claims_match_ignoring_third_at_0x24(uint8_t *match, uint32_t first, uint32_t second, uint32_t third)
{
    return bb_mutant_claim_match(match, first, second, third, 0x24, 0, 1, 1);
}

uint8_t bb_mutant_claims_match_ignoring_armed_at_0x20(uint8_t *match, uint32_t first, uint32_t second, uint32_t third)
{
    return bb_mutant_claim_match(match, first, second, third, 0x20, 1, 1, 0);
}

uint8_t bb_mutant_claims_match_without_marking_at_0x20(uint8_t *match, uint32_t first, uint32_t second, uint32_t third)
{
    return bb_mutant_claim_match(match, first, second, third, 0x20, 0, 0, 0);
}

uint8_t bb_mutant_claims_match_ignoring_third_at_0x20(uint8_t *match, uint32_t first, uint32_t second, uint32_t third)
{
    return bb_mutant_claim_match(match, first, second, third, 0x20, 0, 1, 1);
}

void bb_mutant_clears_0x18_keys_keeping_bit_31(uint8_t *table)
{
    bb_mutant_clear_keys(table, 0, 0x80000000u, 0x18);
}

void bb_mutant_clears_0x18_keys_below_last(uint8_t *table)
{
    bb_mutant_clear_keys(table, 1, 0, 0x18);
}

void bb_mutant_clears_0x10_keys_and_flags(uint8_t *table)
{
    bb_mutant_clear_keys(table, 0, 0, 0x10);
}

float *bb_mutant_copies_float_at_0xc_returning_first(float *out, const uint8_t *source)
{
    *out = *(const float *)(source + 0xc);
    return out;
}

const uint8_t *bb_mutant_copies_float_at_8_returning_second(float *out, const uint8_t *source)
{
    *out = *(const float *)(source + 8);
    return source;
}

uint32_t *bb_mutant_copies_dword_at_0x33c_returning_first(uint32_t *out, const uint8_t *source)
{
    *out = *(const uint32_t *)(*(const uint8_t *const *)(source + 8) + 0x33c);
    return out;
}

uint32_t *bb_mutant_copies_pointer_low_dword_returning_first(uint32_t *out, const uint8_t *source)
{
    *out = (uint32_t)*(const uint64_t *)(source + 8);
    return out;
}

/* Batch 40: guarded slot calls, clears and stores of small records, guarded reads, a pending byte, a small-buffer text. */
uint8_t bb_mutant_flag_slot_0x40_at_0x90(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x90, 0x40, 0);
}

uint8_t bb_mutant_flag_slot_0x48_at_0x90_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x90, 0x48, 1);
}

uint8_t bb_mutant_flag_slot_0x40_at_0x88(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x88, 0x40, 0);
}

uint8_t bb_mutant_flag_slot_0x48_at_0x88_true_without_object(const uint8_t *holder)
{
    return bb_mutant_held_flag(holder, 0x88, 0x48, 1);
}

typedef void (*bb_mutant_notify)(void *object);

static void bb_mutant_notify_third(const uint8_t *holder, int slot, int with_holder)
{
    if (!holder)
        return;
    void *object = *(void *const *)(holder + 0x10);
    if (!object)
        return;
    (*(bb_mutant_notify const *const *)object)[slot / 8](with_holder ? (void *)holder : object);
}

void bb_mutant_notifies_slot_0x70_of_third(void *unused_first, void *unused_second, const uint8_t *holder)
{
    (void)unused_first;
    (void)unused_second;
    bb_mutant_notify_third(holder, 0x70, 0);
}

void bb_mutant_notifies_slot_0x78_with_holder(void *unused_first, void *unused_second, const uint8_t *holder)
{
    (void)unused_first;
    (void)unused_second;
    bb_mutant_notify_third(holder, 0x78, 1);
}

void bb_mutant_notifies_slot_0x80_of_third(void *unused_first, void *unused_second, const uint8_t *holder)
{
    (void)unused_first;
    (void)unused_second;
    bb_mutant_notify_third(holder, 0x80, 0);
}

typedef uint64_t (*bb_mutant_result)(void *object);

static uint64_t bb_mutant_held_result(const uint8_t *holder, int object_at, int slot, uint64_t missing)
{
    void *object = *(void *const *)(holder + object_at);
    if (!object)
        return missing;
    return (*(bb_mutant_result const *const *)object)[slot / 8](object);
}

uint64_t bb_mutant_result_slot_0x20_at_0x90_or_zero(const uint8_t *holder)
{
    return bb_mutant_held_result(holder, 0x90, 0x20, 0);
}

uint64_t bb_mutant_result_slot_0x28_at_0x90_or_minus_one(const uint8_t *holder)
{
    return bb_mutant_held_result(holder, 0x90, 0x28, ~(uint64_t)0);
}

uint64_t bb_mutant_result_slot_0x28_at_0x90_low_dword(const uint8_t *holder)
{
    return (uint32_t)bb_mutant_held_result(holder, 0x90, 0x28, 0);
}

int32_t bb_mutant_result_slot_0x10_at_0x88_or_minus_one(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_result(holder, 0x88, 0x10, ~(uint64_t)0);
}

int32_t bb_mutant_result_slot_0x18_at_0x88_or_zero(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_result(holder, 0x88, 0x18, 0);
}

int32_t bb_mutant_result_slot_0x18_at_0x88_low_byte(const uint8_t *holder)
{
    return (uint8_t)bb_mutant_held_result(holder, 0x88, 0x18, ~(uint64_t)0);
}

static void bb_mutant_clear_bytes(uint8_t *record, int at, int size)
{
    __builtin_memset(record + at, 0, size);
}

void bb_mutant_clears_qwords_at_0_and_0x10_only(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0, 8);
    bb_mutant_clear_bytes(record, 0x10, 8);
}

void bb_mutant_clears_three_qwords_at_0_8_0x10(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0, 0x18);
}

void bb_mutant_clears_three_qwords_keeping_byte_at_0x18(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0, 0x18);
}

void bb_mutant_clears_three_qwords_and_dword_at_0x18(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0, 0x1c);
}

void bb_mutant_stores_qword_clearing_qword_at_0x18(uint8_t *record, uint64_t first)
{
    __builtin_memcpy(record, &first, 8);
    bb_mutant_clear_bytes(record, 8, 0x18);
}

void bb_mutant_stores_qword_keeping_qword_at_8(uint8_t *record, uint64_t first)
{
    __builtin_memcpy(record, &first, 8);
    bb_mutant_clear_bytes(record, 0x10, 0xc);
}

void bb_mutant_clears_qwords_at_0_0x10_storing_qword_at_0x18(uint8_t *record, uint64_t fourth)
{
    bb_mutant_clear_bytes(record, 0, 0x18);
    __builtin_memcpy(record + 0x18, &fourth, 8);
}

void bb_mutant_stores_low_dword_at_0x18_clearing_the_rest(uint8_t *record, uint64_t fourth)
{
    uint32_t low = (uint32_t)fourth;
    bb_mutant_clear_bytes(record, 0, 4);
    bb_mutant_clear_bytes(record, 8, 0xc);
    __builtin_memcpy(record + 0x18, &low, 4);
}

void bb_mutant_clears_dwords_at_0_0x10_keeping_qword_at_8(uint8_t *record, uint64_t fourth)
{
    bb_mutant_clear_bytes(record, 0, 4);
    bb_mutant_clear_bytes(record, 0x10, 4);
    __builtin_memcpy(record + 0x18, &fourth, 8);
}

void bb_mutant_stores_qword_and_dword_keeping_dword_at_0x10(uint8_t *record, uint64_t first, uint32_t second)
{
    __builtin_memcpy(record, &first, 8);
    __builtin_memcpy(record + 8, &second, 4);
    bb_mutant_clear_bytes(record, 0xc, 4);
}

void bb_mutant_stores_qword_and_dword_as_qword_at_8(uint8_t *record, uint64_t first, uint64_t second)
{
    __builtin_memcpy(record, &first, 8);
    __builtin_memcpy(record + 8, &second, 8);
    bb_mutant_clear_bytes(record, 0x10, 4);
}

static uint8_t *bb_mutant_copy_vectors(uint8_t *destination, const uint8_t *source, int from, int size, int return_source)
{
    __builtin_memcpy(destination, source + from, size);
    return return_source ? (uint8_t *)source : destination;
}

uint8_t *bb_mutant_copies_vectors_at_0_0x10_returning_first(uint8_t *destination, const uint8_t *source)
{
    return bb_mutant_copy_vectors(destination, source, 0, 0x20, 0);
}

uint8_t *bb_mutant_copies_vector_at_0x10_only_returning_first(uint8_t *destination, const uint8_t *source)
{
    return bb_mutant_copy_vectors(destination, source, 0x10, 0x10, 0);
}

uint8_t *bb_mutant_copies_vectors_at_0x10_0x20_returning_second(uint8_t *destination, const uint8_t *source)
{
    return bb_mutant_copy_vectors(destination, source, 0x10, 0x20, 1);
}

static const uint8_t *bb_mutant_pointer_at(const uint8_t *object, int at)
{
    return *(const uint8_t *const *)(object + at);
}

static uint64_t bb_mutant_qword_at(const uint8_t *object, int at)
{
    uint64_t value;
    __builtin_memcpy(&value, object + at, 8);
    return value;
}

static uint32_t bb_mutant_dword_at(const uint8_t *object, int at)
{
    uint32_t value;
    __builtin_memcpy(&value, object + at, 4);
    return value;
}

uint8_t bb_mutant_low_dwords_of_links_at_0x40_0x10_clear(const uint8_t *holder)
{
    const uint8_t *links = bb_mutant_pointer_at(holder, 8);
    return bb_mutant_dword_at(links, 0x40) == 0 && bb_mutant_dword_at(links, 0x10) == 0;
}

uint8_t bb_mutant_link_at_0x40_of_object_at_8_null(const uint8_t *holder)
{
    return bb_mutant_qword_at(bb_mutant_pointer_at(holder, 8), 0x40) == 0;
}

uint8_t bb_mutant_object_at_0x20_present(const uint8_t *holder)
{
    return bb_mutant_pointer_at(holder, 0x20) != 0;
}

uint8_t bb_mutant_low_dword_of_link_at_0x10_set(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 0x20);
    return object && bb_mutant_dword_at(object, 0x10) != 0;
}

static uint64_t bb_mutant_guarded_read(const uint8_t *holder, int at, int size, uint64_t missing)
{
    if (!holder)
        return missing;
    const uint8_t *target = bb_mutant_pointer_at(holder, 0x10);
    if (!target)
        return missing;
    uint64_t value = 0;
    __builtin_memcpy(&value, target + at, size);
    return value;
}

uint64_t bb_mutant_qword_at_0_of_object_at_0x10_or_zero(const uint8_t *holder)
{
    return bb_mutant_guarded_read(holder, 0, 8, 0);
}

uint64_t bb_mutant_low_dword_at_8_of_object_at_0x10_or_zero(const uint8_t *holder)
{
    return bb_mutant_guarded_read(holder, 8, 4, 0);
}

uint64_t bb_mutant_qword_at_8_of_object_at_0x10_or_minus_one(const uint8_t *holder)
{
    return bb_mutant_guarded_read(holder, 8, 8, ~(uint64_t)0);
}

uint32_t bb_mutant_dword_of_pointer_at_0x10_or_zero(const uint8_t *holder)
{
    return (uint32_t)bb_mutant_guarded_read(holder, 0, 4, 0);
}

uint32_t bb_mutant_dword_at_4_of_pointer_at_0x10_or_minus_one(const uint8_t *holder)
{
    return (uint32_t)bb_mutant_guarded_read(holder, 4, 4, ~(uint64_t)0);
}

uint32_t bb_mutant_word_of_pointer_at_0x10_or_minus_one(const uint8_t *holder)
{
    return (uint32_t)bb_mutant_guarded_read(holder, 0, 2, ~(uint64_t)0);
}

static uint32_t bb_mutant_record_at_0x88(const uint8_t *holder, int at, int size, uint32_t missing)
{
    const uint8_t *record = bb_mutant_pointer_at(bb_mutant_pointer_at(holder, 8), 0x88);
    if (!record)
        return missing;
    uint32_t value = 0;
    __builtin_memcpy(&value, record + at, size);
    return value;
}

uint32_t bb_mutant_dword_of_record_at_0x88_or_zero(const uint8_t *holder)
{
    return bb_mutant_record_at_0x88(holder, 0, 4, 0);
}

uint32_t bb_mutant_dword_at_4_of_record_at_0x88_or_minus_one(const uint8_t *holder)
{
    return bb_mutant_record_at_0x88(holder, 4, 4, 0xffffffffu);
}

uint8_t bb_mutant_byte_at_0x1b_of_record_at_0x88(const uint8_t *holder)
{
    return (uint8_t)bb_mutant_record_at_0x88(holder, 0x1b, 1, 0);
}

uint8_t bb_mutant_byte_at_0x1a_of_record_at_0x88_or_one(const uint8_t *holder)
{
    return (uint8_t)bb_mutant_record_at_0x88(holder, 0x1a, 1, 1);
}

uint8_t bb_mutant_takes_pending_byte_keeping_it(const uint8_t *holder)
{
    return holder[0x10d] != 0;
}

uint8_t bb_mutant_takes_pending_low_bit_at_0x10d(uint8_t *holder)
{
    if (!(holder[0x10d] & 1))
        return 0;
    holder[0x10d] = 0;
    return 1;
}

typedef uint64_t (*bb_mutant_own_method)(void *object);

static uint64_t bb_mutant_own_slot(void *object, int slot)
{
    return (*(bb_mutant_own_method const *const *)object)[slot / 8](object);
}

uint32_t bb_mutant_own_slot_0x80_flag_not_negated(void *object)
{
    return (uint8_t)bb_mutant_own_slot(object, 0x80);
}

uint32_t bb_mutant_own_slot_0x78_negated(void *object)
{
    return !(uint8_t)bb_mutant_own_slot(object, 0x78);
}

uint32_t bb_mutant_own_slot_0x80_whole_result_negated(void *object)
{
    return !bb_mutant_own_slot(object, 0x80);
}

static const uint8_t *bb_mutant_wide_text_at_0x928(const uint8_t *holder, int above, int signed_capacity, int low_dword)
{
    const uint8_t *name = holder + 0x928;
    uint64_t capacity = bb_mutant_qword_at(name, 0x18);
    int heap;
    if (signed_capacity)
        heap = (int64_t)capacity >= 8;
    else if (low_dword)
        heap = (uint32_t)capacity >= 8;
    else
        heap = above ? capacity > 8 : capacity >= 8;
    return heap ? bb_mutant_pointer_at(name, 0) : name;
}

const uint8_t *bb_mutant_wide_heap_when_capacity_above_8(const uint8_t *holder)
{
    return bb_mutant_wide_text_at_0x928(holder, 1, 0, 0);
}

const uint8_t *bb_mutant_wide_text_signed_capacity(const uint8_t *holder)
{
    return bb_mutant_wide_text_at_0x928(holder, 0, 1, 0);
}

const uint8_t *bb_mutant_wide_text_low_dword_capacity(const uint8_t *holder)
{
    return bb_mutant_wide_text_at_0x928(holder, 0, 0, 1);
}

/* Batch 41: flags and small fields stored in a dword's bits, notifications of a held object, a small-buffer text, record copies. */
/* Store the flag's low byte at BIT (AS_BOOL: as 0 or 1), clearing the bit first unless KEEP; INVERT flips the bit after. */
static void bb_mutant_store_bit(uint32_t *bits, uint32_t flag, int bit, int as_bool, int keep, int invert)
{
    uint32_t value = as_bool ? (uint8_t)flag != 0 : (uint8_t)flag;
    uint32_t held = keep ? *bits : *bits & ~(1u << bit);
    *bits = (held | value << bit) ^ (invert ? 1u << bit : 0);
}

void bb_mutant_stores_flag_in_bit_23(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 23, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_24_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 24, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_24_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 24, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_27(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 27, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_28_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 28, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_28_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 28, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_29(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 29, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_30_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 30, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_30_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 30, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_15(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 15, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_16_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 16, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_16_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 16, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_16(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 16, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_17_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 17, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_17_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 17, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_19(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 19, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_20_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 20, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_20_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 20, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_6(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 6, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_7_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 7, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_7_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 7, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_2(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 2, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_3_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 3, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_3_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 3, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_3(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 3, 0, 0, 0);
}

void bb_mutant_stores_flag_bit_4_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 4, 1, 0, 0);
}

void bb_mutant_sets_flag_bit_4_without_clearing(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 4, 0, 1, 0);
}

void bb_mutant_stores_flag_in_bit_20_not_inverted(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 20, 0, 0, 0);
}

void bb_mutant_stores_inverted_flag_in_bit_21(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 21, 0, 0, 1);
}

void bb_mutant_stores_inverted_flag_bit_20_as_bool(uint32_t *bits, uint32_t flag)
{
    bb_mutant_store_bit(bits, flag, 20, 1, 0, 1);
}

static void bb_mutant_store_field(uint32_t *bits, uint32_t value, int shift, uint32_t mask, int keep)
{
    uint32_t held = keep ? *bits : *bits & ~(mask << shift);
    *bits = held | (value & mask) << shift;
}

void bb_mutant_stores_low_two_bits_at_bit_19(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 19, 0x3, 0);
}

void bb_mutant_stores_low_bit_in_bit_20(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 20, 0x1, 0);
}

void bb_mutant_sets_low_bit_in_bit_19_without_clearing(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 19, 0x1, 1);
}

void bb_mutant_stores_low_four_bits_at_bit_8(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 8, 0xf, 0);
}

void bb_mutant_stores_low_three_bits_at_bit_9(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 9, 0x7, 0);
}

void bb_mutant_sets_low_three_bits_at_bit_8_without_clearing(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 8, 0x7, 1);
}

void bb_mutant_stores_low_four_bits_at_bit_12(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 12, 0xf, 0);
}

void bb_mutant_stores_low_three_bits_at_bit_13(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 13, 0x7, 0);
}

void bb_mutant_sets_low_three_bits_at_bit_12_without_clearing(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 12, 0x7, 1);
}

void bb_mutant_notifies_slot_0x70_with_holder(void *unused_first, void *unused_second, const uint8_t *holder)
{
    (void)unused_first;
    (void)unused_second;
    bb_mutant_notify_third(holder, 0x70, 1);
}

void bb_mutant_notifies_slot_0x68_of_third(void *unused_first, void *unused_second, const uint8_t *holder)
{
    (void)unused_first;
    (void)unused_second;
    bb_mutant_notify_third(holder, 0x68, 0);
}

void bb_mutant_notifies_slot_0x68_with_holder(void *unused_first, void *unused_second, const uint8_t *holder)
{
    (void)unused_first;
    (void)unused_second;
    bb_mutant_notify_third(holder, 0x68, 1);
}

void bb_mutant_notifies_slot_0x60_of_third(void *unused_first, void *unused_second, const uint8_t *holder)
{
    (void)unused_first;
    (void)unused_second;
    bb_mutant_notify_third(holder, 0x60, 0);
}

static const uint8_t *bb_mutant_wide_text_at(const uint8_t *holder, int at, int above, int signed_capacity, int low_dword)
{
    const uint8_t *name = holder + at;
    uint64_t capacity = bb_mutant_qword_at(name, 0x18);
    int heap;
    if (signed_capacity)
        heap = (int64_t)capacity >= 8;
    else if (low_dword)
        heap = (uint32_t)capacity >= 8;
    else
        heap = above ? capacity > 8 : capacity >= 8;
    return heap ? bb_mutant_pointer_at(name, 0) : name;
}

const uint8_t *bb_mutant_wide_heap_at_0x508_when_capacity_above_8(const uint8_t *holder)
{
    return bb_mutant_wide_text_at(holder, 0x508, 1, 0, 0);
}

const uint8_t *bb_mutant_wide_text_at_0x508_signed_capacity(const uint8_t *holder)
{
    return bb_mutant_wide_text_at(holder, 0x508, 0, 1, 0);
}

const uint8_t *bb_mutant_wide_text_at_0x508_low_dword_capacity(const uint8_t *holder)
{
    return bb_mutant_wide_text_at(holder, 0x508, 0, 0, 1);
}

/* Copy SIZE bytes of the source to AT, and the dword at 8 to AT + 8 when WITH_DWORD. */
static void bb_mutant_copy_record(uint8_t *destination, const uint8_t *source, int at, int size, int with_dword)
{
    if (with_dword)
        __builtin_memcpy(destination + at + 8, source + 8, 4);
    __builtin_memcpy(destination + at, source, size);
}

void bb_mutant_copies_qword_only_to_0x108(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x108, 8, 0);
}

void bb_mutant_copies_two_qwords_to_0x108(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x108, 16, 0);
}

void bb_mutant_copies_qword_and_dword_to_0x10c(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x10c, 8, 1);
}

void bb_mutant_copies_qword_only_to_0x114(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x114, 8, 0);
}

void bb_mutant_copies_two_qwords_to_0x114(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x114, 16, 0);
}

void bb_mutant_copies_qword_and_dword_to_0x118(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x118, 8, 1);
}

void bb_mutant_copies_qword_only_to_0xfc(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0xfc, 8, 0);
}

void bb_mutant_copies_two_qwords_to_0xfc(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0xfc, 16, 0);
}

void bb_mutant_copies_qword_and_dword_to_0x100(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x100, 8, 1);
}


/* Batch 42: reads, stores and addresses of entries of arrays held at fixed offsets, a two-dword copy. */
/* The address FIELD_AT bytes into entry INDEX (signed or zero-extended) of the STRIDE-byte entries at ARRAY_AT. */
static uint8_t *bb_mutant_indexed(const uint8_t *holder, int array_at, int stride, int field_at, uint32_t index, int is_signed)
{
    uint8_t *entries = *(uint8_t *const *)(holder + array_at);
    int64_t i = is_signed ? (int64_t)(int32_t)index : (int64_t)index;
    return entries + i * stride + field_at;
}

static uint64_t bb_mutant_indexed_read(const uint8_t *holder, int array_at, int stride, int field_at, uint32_t index,
                                       int is_signed, int width)
{
    uint64_t value = 0;
    __builtin_memcpy(&value, bb_mutant_indexed(holder, array_at, stride, field_at, index, is_signed), width);
    return value;
}

static void bb_mutant_indexed_store(uint8_t *holder, int array_at, int stride, int field_at, uint32_t index, int width,
                                    uint64_t value)
{
    __builtin_memcpy(bb_mutant_indexed(holder, array_at, stride, field_at, index, 1), &value, width);
}

uint64_t bb_mutant_qword_at_0x10_signed_in_0x18_array_0_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 24, 16, index + 1, 1, 8);
}

uint64_t bb_mutant_qword_at_0x10_signed_in_0x18_array_0_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 24, 16, index, 1, 4);
}

uint64_t bb_mutant_qword_at_0x10_signed_in_0x18_array_0_stride_0x20(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 32, 16, index, 1, 8);
}

uint64_t bb_mutant_qword_at_8_signed_in_0x18_array_0_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 24, 8, index + 1, 1, 8);
}

uint64_t bb_mutant_qword_at_8_signed_in_0x18_array_0_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 24, 8, index, 1, 4);
}

uint64_t bb_mutant_qword_at_8_signed_in_0x18_array_0_stride_0x20(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 32, 8, index, 1, 8);
}

void bb_mutant_stores_qword_at_0x10_signed_in_0x18_array_0_next_index(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 0, 24, 16, index + 1, 8, value);
}

void bb_mutant_stores_qword_at_0x10_signed_in_0x18_array_0_half_width(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 0, 24, 16, index, 4, value);
}

void bb_mutant_stores_qword_at_0x10_signed_in_0x18_array_0_stride_0x20(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 0, 32, 16, index, 8, value);
}

uint32_t bb_mutant_dword_at_0x10_signed_in_0x18_array_0_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 24, 16, index + 1, 1, 4);
}

uint32_t bb_mutant_dword_at_0x10_signed_in_0x18_array_0_low_word(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 24, 16, index, 1, 2);
}

uint32_t bb_mutant_dword_at_0x10_signed_in_0x18_array_0_stride_0x20(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 0, 32, 16, index, 1, 4);
}

void bb_mutant_stores_dword_at_0x10_signed_in_0x18_array_0_next_index(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 0, 24, 16, index + 1, 4, value);
}

void bb_mutant_stores_dword_at_0x10_signed_in_0x18_array_0_half_width(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 0, 24, 16, index, 2, value);
}

void bb_mutant_stores_dword_at_0x10_signed_in_0x18_array_0_stride_0x20(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 0, 32, 16, index, 4, value);
}

uint64_t bb_mutant_qword_at_8_signed_in_0x18_array_0x10_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 24, 8, index + 1, 1, 8);
}

uint64_t bb_mutant_qword_at_8_signed_in_0x18_array_0x10_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 24, 8, index, 1, 4);
}

uint64_t bb_mutant_qword_at_8_signed_in_0x18_array_0x10_stride_0x20(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 32, 8, index, 1, 8);
}

uint64_t bb_mutant_qword_at_0_signed_in_0x18_array_0x10_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 24, 0, index + 1, 1, 8);
}

uint64_t bb_mutant_qword_at_0_signed_in_0x18_array_0x10_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 24, 0, index, 1, 4);
}

uint64_t bb_mutant_qword_at_0_signed_in_0x18_array_0x10_stride_0x20(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 32, 0, index, 1, 8);
}

uint8_t *bb_mutant_address_signed_in_0x30_array_0_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 0, 48, 0, index + 1, 1);
}

uint8_t *bb_mutant_address_signed_in_0x30_array_0_stride_0x38(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 0, 56, 0, index, 1);
}

uint8_t *bb_mutant_address_signed_in_0x30_array_0_plus_8(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 0, 48, 8, index, 1);
}

uint8_t *bb_mutant_address_signed_in_0x18_array_0_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 0, 24, 0, index + 1, 1);
}

uint8_t *bb_mutant_address_signed_in_0x18_array_0_stride_0x20(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 0, 32, 0, index, 1);
}

uint8_t *bb_mutant_address_signed_in_0x18_array_0_plus_8(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 0, 24, 8, index, 1);
}

uint8_t *bb_mutant_address_signed_in_0x28_array_8_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 8, 40, 0, index + 1, 1);
}

uint8_t *bb_mutant_address_signed_in_0x28_array_8_stride_0x30(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 8, 48, 0, index, 1);
}

uint8_t *bb_mutant_address_signed_in_0x28_array_8_plus_8(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 8, 40, 8, index, 1);
}

void bb_mutant_stores_word_at_signed_array_0x10_next_index(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 16, 2, 0, index + 1, 2, value);
}

void bb_mutant_stores_word_at_signed_array_0x10_half_width(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 16, 2, 0, index, 1, value);
}

void bb_mutant_stores_word_at_signed_array_0x10_stride_4(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 16, 4, 0, index, 2, value);
}

void bb_mutant_stores_dword_at_signed_array_0x10_next_index(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 16, 4, 0, index + 1, 4, value);
}

void bb_mutant_stores_dword_at_signed_array_0x10_half_width(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 16, 4, 0, index, 2, value);
}

void bb_mutant_stores_dword_at_signed_array_0x10_stride_8(uint8_t *holder, uint32_t index, uint64_t value)
{
    bb_mutant_indexed_store(holder, 16, 8, 0, index, 4, value);
}

uint64_t bb_mutant_qword_at_signed_array_0x20_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 32, 8, 0, index + 1, 1, 8);
}

uint64_t bb_mutant_qword_at_signed_array_0x20_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 32, 8, 0, index, 1, 4);
}

uint64_t bb_mutant_qword_at_signed_array_0x20_stride_0x10(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 32, 16, 0, index, 1, 8);
}

uint64_t bb_mutant_qword_at_signed_array_0x18_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 24, 8, 0, index + 1, 1, 8);
}

uint64_t bb_mutant_qword_at_signed_array_0x18_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 24, 8, 0, index, 1, 4);
}

uint64_t bb_mutant_qword_at_signed_array_0x18_stride_0x10(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 24, 16, 0, index, 1, 8);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x40_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 64, 8, 0, index + 1, 0, 8);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x40_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 64, 8, 0, index, 0, 4);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x40_stride_0x10(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 64, 16, 0, index, 0, 8);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x18_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 24, 8, 0, index + 1, 0, 8);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x18_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 24, 8, 0, index, 0, 4);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x18_stride_0x10(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 24, 16, 0, index, 0, 8);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x10_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 8, 0, index + 1, 0, 8);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x10_low_dword(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 8, 0, index, 0, 4);
}

uint64_t bb_mutant_qword_at_unsigned_array_0x10_stride_0x10(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed_read(holder, 16, 16, 0, index, 0, 8);
}

uint8_t *bb_mutant_address_unsigned_in_0x10_array_8_next_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 8, 16, 0, index + 1, 0);
}

uint8_t *bb_mutant_address_unsigned_in_0x10_array_8_stride_0x18(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 8, 24, 0, index, 0);
}

uint8_t *bb_mutant_address_unsigned_in_0x10_array_8_plus_8(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 8, 16, 8, index, 0);
}

void bb_mutant_copies_first_dword_only(uint32_t *destination, const uint32_t *source)
{
    destination[0] = source[0];
}

void bb_mutant_copies_two_dwords_as_one_qword(uint32_t *destination, const uint32_t *source)
{
    uint64_t both;
    __builtin_memcpy(&both, source, 8);
    __builtin_memcpy(destination, &both, 8);
}

void bb_mutant_copies_two_dwords_swapped(uint32_t *destination, const uint32_t *source)
{
    uint32_t first = source[0];
    destination[0] = source[1];
    destination[1] = first;
}

/* Batch 43: record copies, low-bit fields, compares and tests of fields, guarded reads through a held pointer. */
void bb_mutant_copies_qword_only_to_0x14(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x14, 8, 0);
}

void bb_mutant_copies_two_qwords_to_0x14(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x14, 16, 0);
}

void bb_mutant_copies_qword_and_dword_to_0x18(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x18, 8, 1);
}

void bb_mutant_copies_qword_only_to_0x20(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x20, 8, 0);
}

void bb_mutant_copies_two_qwords_to_0x20(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x20, 16, 0);
}

void bb_mutant_copies_qword_and_dword_to_0x24(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x24, 8, 1);
}

void bb_mutant_copies_qword_only_to_0x40(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x40, 8, 0);
}

void bb_mutant_copies_two_qwords_to_0x40(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x40, 16, 0);
}

void bb_mutant_copies_qword_and_dword_to_0x44(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_record(destination, source, 0x44, 8, 1);
}

void bb_mutant_stores_low_three_bits_at_bit_0(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 0, 0x7, 0);
}

void bb_mutant_stores_low_two_bits_at_bit_1(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 1, 0x3, 0);
}

void bb_mutant_sets_low_two_bits_at_bit_0_without_clearing(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 0, 0x3, 1);
}

void bb_mutant_stores_low_four_bits_at_bit_0(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 0, 0xf, 0);
}

void bb_mutant_stores_low_three_bits_at_bit_1(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 1, 0x7, 0);
}

void bb_mutant_sets_low_three_bits_at_bit_0_without_clearing(uint32_t *bits, uint32_t value)
{
    bb_mutant_store_field(bits, value, 0, 0x7, 1);
}

void bb_mutant_stores_lower_half_mask_qword(uint64_t *mask)
{
    *mask = 0x00000000ffffffffull;
}

void bb_mutant_stores_upper_half_mask_dword_at_4(uint8_t *mask)
{
    uint32_t upper = 0xffffffffu;
    __builtin_memcpy(mask + 4, &upper, 4);
}

void bb_mutant_stores_all_bits_qword(uint64_t *mask)
{
    *mask = ~(uint64_t)0;
}

uint8_t bb_mutant_count_at_0x98_at_most_limit(const uint8_t *object)
{
    return bb_mutant_dword_at(object, 0x98) <= bb_mutant_dword_at(object, 0x88);
}

uint8_t bb_mutant_count_at_0x98_below_limit_signed(const uint8_t *object)
{
    return (int32_t)bb_mutant_dword_at(object, 0x98) < (int32_t)bb_mutant_dword_at(object, 0x88);
}

uint8_t bb_mutant_limit_at_0x88_below_count(const uint8_t *object)
{
    return bb_mutant_dword_at(object, 0x88) < bb_mutant_dword_at(object, 0x98);
}

uint8_t bb_mutant_dword_at_0x124_nonzero(const uint8_t *object)
{
    return bb_mutant_dword_at(object, 0x124) != 0;
}

uint8_t bb_mutant_low_byte_at_0x124_is_one(const uint8_t *object)
{
    return object[0x124] == 1;
}

uint32_t bb_mutant_low_dword_at_0x18_set(const uint8_t *object)
{
    return bb_mutant_dword_at(object, 0x18) != 0;
}

uint32_t bb_mutant_pointer_at_0x18_clear(const uint8_t *object)
{
    return bb_mutant_qword_at(object, 0x18) == 0;
}

uint8_t bb_mutant_sets_byte_at_0xc_always(uint8_t *object)
{
    object[0xc] = 1;
    return 0;
}

uint8_t bb_mutant_tests_low_bit_at_0xc(uint8_t *object)
{
    if (object[0xc] & 1)
        return 1;
    object[0xc] = 1;
    return 0;
}

int64_t bb_mutant_unsigned_dword_at_0x24_when_set(const uint8_t *object)
{
    return object[0x20] ? (int64_t)bb_mutant_dword_at(object, 0x24) : 0;
}

int64_t bb_mutant_signed_dword_at_0x24_always(const uint8_t *object)
{
    return (int32_t)bb_mutant_dword_at(object, 0x24);
}

int64_t bb_mutant_signed_dword_at_0x24_when_low_bit_set(const uint8_t *object)
{
    return (object[0x20] & 1) ? (int32_t)bb_mutant_dword_at(object, 0x24) : 0;
}

uint64_t bb_mutant_qword_at_0x60_always(const uint8_t *object)
{
    return bb_mutant_qword_at(object, 0x60);
}

uint64_t bb_mutant_qword_at_0x60_when_low_dword_at_0x40_set(const uint8_t *object)
{
    return bb_mutant_dword_at(object, 0x40) ? bb_mutant_qword_at(object, 0x60) : 0;
}

uint64_t bb_mutant_qword_at_0x58_when_pointer_at_0x40_set(const uint8_t *object)
{
    return bb_mutant_qword_at(object, 0x40) ? bb_mutant_qword_at(object, 0x58) : 0;
}

/* The SIZE-byte field at FIELD_AT of the object the pointer at HOLDER_AT points at, or MISSING. */
static uint64_t bb_mutant_held_field(const uint8_t *holder, int holder_at, int field_at, int size, uint64_t missing)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, holder_at);
    if (!object)
        return missing;
    uint64_t value = 0;
    __builtin_memcpy(&value, object + field_at, size);
    return value;
}

uint32_t bb_mutant_dword_at_0x2c_of_object_at_0x28_or_zero(const uint8_t *holder)
{
    return (uint32_t)bb_mutant_held_field(holder, 0x28, 0x2c, 4, 0);
}

uint32_t bb_mutant_dword_at_0x28_of_object_at_0x28_or_minus_one(const uint8_t *holder)
{
    return (uint32_t)bb_mutant_held_field(holder, 0x28, 0x28, 4, 0xffffffffu);
}

uint64_t bb_mutant_qword_at_0x10_of_object_at_0x70_or_zero(const uint8_t *holder)
{
    return bb_mutant_held_field(holder, 0x70, 0x10, 8, 0);
}

uint64_t bb_mutant_low_dword_at_8_of_object_at_0x70_or_zero(const uint8_t *holder)
{
    return bb_mutant_held_field(holder, 0x70, 0x8, 4, 0);
}

uint64_t bb_mutant_qword_at_0x10_of_object_at_8_or_zero(const uint8_t *holder)
{
    return bb_mutant_held_field(holder, 0x8, 0x10, 8, 0);
}

uint64_t bb_mutant_low_dword_at_8_of_object_at_8_or_zero(const uint8_t *holder)
{
    return bb_mutant_held_field(holder, 0x8, 0x8, 4, 0);
}

int32_t bb_mutant_dword_at_0x10_of_object_at_0_or_minus_one(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x0, 0x10, 4, 0xffffffffu);
}

int32_t bb_mutant_dword_at_0xc_of_object_at_0_or_zero(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x0, 0xc, 4, 0);
}

int32_t bb_mutant_dword_at_0xc_of_object_at_0_or_minus_one(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x0, 0xc, 4, 0xffffffffu);
}

int32_t bb_mutant_dword_at_8_of_object_at_0_or_zero(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x0, 0x8, 4, 0);
}

/* Batch 44: held-object calls, a counter with a reset, guarded tests and reads, record clears, vectors, a float compare. */
static void bb_mutant_notify_at_8(const uint8_t *holder, int slot, int with_holder)
{
    void *object = *(void *const *)(holder + 8);
    if (object)
        (*(bb_mutant_notify const *const *)object)[slot / 8](with_holder ? (void *)holder : object);
}

void bb_mutant_notifies_slot_0x158_of_object_at_8(const uint8_t *holder)
{
    bb_mutant_notify_at_8(holder, 0x158, 0);
}

void bb_mutant_notifies_slot_0x168_of_object_at_8(const uint8_t *holder)
{
    bb_mutant_notify_at_8(holder, 0x168, 0);
}

void bb_mutant_notifies_slot_0x160_with_holder_at_8(const uint8_t *holder)
{
    bb_mutant_notify_at_8(holder, 0x160, 1);
}

uint64_t bb_mutant_result_slot_0x20_at_0x18_or_zero(const uint8_t *holder)
{
    return bb_mutant_held_result(holder, 0x18, 0x20, 0);
}

uint64_t bb_mutant_result_slot_0x28_at_0x18_or_minus_one(const uint8_t *holder)
{
    return bb_mutant_held_result(holder, 0x18, 0x28, ~(uint64_t)0);
}

uint64_t bb_mutant_result_slot_0x28_at_0x18_low_dword(const uint8_t *holder)
{
    return (uint32_t)bb_mutant_held_result(holder, 0x18, 0x28, 0);
}

/* Count the dword at 0xc up and mark the byte at 0x18 (when MARK), or reset it to RESET while the byte at 0x40 is set (when CHECK). */
static void bb_mutant_count(uint8_t *counter, int check, int32_t reset, int mark)
{
    uint32_t count = bb_mutant_dword_at(counter, 0xc);
    if (check && counter[0x40]) {
        __builtin_memcpy(counter + 0xc, &reset, 4);
        return;
    }
    count++;
    __builtin_memcpy(counter + 0xc, &count, 4);
    if (mark)
        counter[0x18] = 1;
}

void bb_mutant_counts_dword_at_0xc_ignoring_reset(uint8_t *counter)
{
    bb_mutant_count(counter, 0, 8, 1);
}

void bb_mutant_counts_dword_at_0xc_or_resets_it_to_7(uint8_t *counter)
{
    bb_mutant_count(counter, 1, 7, 1);
}

void bb_mutant_counts_dword_at_0xc_without_marking(uint8_t *counter)
{
    bb_mutant_count(counter, 1, 8, 0);
}

uint8_t bb_mutant_object_at_0x28_present(const uint8_t *holder)
{
    return bb_mutant_pointer_at(holder, 0x28) != 0;
}

uint8_t bb_mutant_low_bit_of_byte_at_0x20_of_object_at_0x28(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 0x28);
    return object && (object[0x20] & 1);
}

uint8_t bb_mutant_low_dword_at_0_set_and_word_at_0xc_nonzero(const uint8_t *buffer)
{
    uint16_t count;
    __builtin_memcpy(&count, buffer + 0xc, 2);
    return bb_mutant_dword_at(buffer, 0) && count;
}

uint8_t bb_mutant_pointer_at_0_set_and_byte_at_0xc_nonzero(const uint8_t *buffer)
{
    return bb_mutant_qword_at(buffer, 0) && buffer[0xc];
}

const uint8_t *bb_mutant_object_at_0x10_plus_signed_offset(const uint8_t *holder)
{
    const uint8_t *block = bb_mutant_pointer_at(holder, 0x10);
    return block ? block + (int32_t)bb_mutant_dword_at(block, 0xc) : 0;
}

const uint8_t *bb_mutant_object_at_0x10_without_offset(const uint8_t *holder)
{
    return bb_mutant_pointer_at(holder, 0x10);
}

const uint8_t *bb_mutant_object_at_0x10_plus_offset_at_8(const uint8_t *holder)
{
    const uint8_t *block = bb_mutant_pointer_at(holder, 0x10);
    return block ? block + bb_mutant_dword_at(block, 0x8) : 0;
}

int32_t bb_mutant_dword_at_0x20_of_object_at_8_or_minus_one(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x8, 0x20, 4, 0xffffffffu);
}

int32_t bb_mutant_dword_at_0x1c_of_object_at_8_or_zero(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x8, 0x1c, 4, 0);
}

int32_t bb_mutant_dword_at_8_of_object_at_8_or_minus_one(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x8, 0x8, 4, 0xffffffffu);
}

int32_t bb_mutant_dword_at_4_of_object_at_8_or_zero(const uint8_t *holder)
{
    return (int32_t)bb_mutant_held_field(holder, 0x8, 0x4, 4, 0);
}

uint8_t bb_mutant_clears_qword_at_0x10_returning_true(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0x10, 8);
    return 1;
}

uint8_t bb_mutant_clears_three_qwords_returning_true(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0, 0x18);
    return 1;
}

void bb_mutant_clears_qword_and_dword_keeping_byte_at_0xc(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0, 0xc);
}

void bb_mutant_clears_two_qwords_at_0_and_8(uint8_t *record)
{
    bb_mutant_clear_bytes(record, 0, 0x10);
}

void bb_mutant_stores_qword_clearing_only_qword_at_0x10(uint8_t *record, uint64_t first)
{
    __builtin_memcpy(record, &first, 8);
    bb_mutant_clear_bytes(record, 0x10, 8);
}

void bb_mutant_stores_qword_clearing_three_qwords_after(uint8_t *record, uint64_t first)
{
    __builtin_memcpy(record, &first, 8);
    bb_mutant_clear_bytes(record, 8, 0x18);
}

void bb_mutant_copies_vectors_one_at_a_time_to_0x10(uint8_t *record, const uint8_t *source)
{
    __builtin_memmove(record + 0x10, source, 0x10);
    __builtin_memmove(record + 0x20, source + 0x10, 0x10);
}

void bb_mutant_copies_first_vector_only_to_0x10(uint8_t *record, const uint8_t *source)
{
    __builtin_memmove(record + 0x10, source, 0x10);
}

void bb_mutant_copies_vectors_swapped_to_0x10(uint8_t *record, const uint8_t *source)
{
    uint8_t pair[0x20];
    __builtin_memcpy(pair, source, 0x20);
    __builtin_memcpy(record + 0x10, pair + 0x10, 0x10);
    __builtin_memcpy(record + 0x20, pair, 0x10);
}

/* The floats at AT, AT + 4 and AT + 8 (in ORDER) as x, y and z, w zero or the float at AT + 0xc. */
static bb_mutant_vector4 bb_mutant_gather_floats(const uint8_t *object, int at, int swap_y_z, int with_w)
{
    float lanes[4] = {0, 0, 0, 0};
    __builtin_memcpy(&lanes[0], object + at, 4);
    __builtin_memcpy(&lanes[swap_y_z ? 2 : 1], object + at + 4, 4);
    __builtin_memcpy(&lanes[swap_y_z ? 1 : 2], object + at + 8, 4);
    if (with_w)
        __builtin_memcpy(&lanes[3], object + at + 0xc, 4);
    bb_mutant_vector4 vector;
    __builtin_memcpy(&vector, lanes, sizeof vector);
    return vector;
}

bb_mutant_vector4 bb_mutant_vector_of_floats_at_0x10(const uint8_t *object)
{
    return bb_mutant_gather_floats(object, 0x10, 0, 0);
}

bb_mutant_vector4 bb_mutant_vector_of_floats_at_0x14_with_w(const uint8_t *object)
{
    return bb_mutant_gather_floats(object, 0x14, 0, 1);
}

bb_mutant_vector4 bb_mutant_vector_of_floats_at_0x14_x_z_y(const uint8_t *object)
{
    return bb_mutant_gather_floats(object, 0x14, 1, 0);
}

uint8_t bb_mutant_own_slot_0x58_at_least_two(void *object)
{
    return (int32_t)bb_mutant_own_slot(object, 0x58) >= 2;
}

uint8_t bb_mutant_own_slot_0x58_above_two_unsigned(void *object)
{
    return (uint32_t)bb_mutant_own_slot(object, 0x58) > 2;
}

uint8_t bb_mutant_own_slot_0x50_above_two(void *object)
{
    return (int32_t)bb_mutant_own_slot(object, 0x50) > 2;
}

uint32_t bb_mutant_float_bits_at_8_and_0xc_equal(const uint8_t *pair)
{
    return bb_mutant_dword_at(pair, 0x8) == bb_mutant_dword_at(pair, 0xc);
}

uint32_t bb_mutant_floats_at_8_and_0xc_differ(const uint8_t *pair)
{
    float first, second;
    __builtin_memcpy(&first, pair + 0x8, 4);
    __builtin_memcpy(&second, pair + 0xc, 4);
    return first != second;
}

uint32_t bb_mutant_floats_at_8_and_0x10_equal(const uint8_t *pair)
{
    float first, second;
    __builtin_memcpy(&first, pair + 0x8, 4);
    __builtin_memcpy(&second, pair + 0x10, 4);
    return first == second;
}

void bb_mutant_clears_0x18_keys_reading_table_once(uint8_t *table)
{
    bb_mutant_clear_keys(table, 0, 0, 0x18);
}

static void bb_mutant_take_flag_reading_source_first(uint8_t *object, uint32_t flag, int flag_at, int current_at,
                                                     int value_at, int value_size)
{
    uint8_t source[8];
    if (object[flag_at] == (uint8_t)flag)
        return;
    __builtin_memcpy(source, *(const uint8_t *const *)(object + 0x28), value_size);
    object[flag_at] = (uint8_t)flag;
    __builtin_memcpy(object + current_at + 4, object + current_at, 4);
    __builtin_memcpy(object + value_at, source, value_size);
}

void bb_mutant_takes_flag_at_0x68_reading_source_first(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag_reading_source_first(object, flag, 0x68, 0x58, 0x50, 8);
}

void bb_mutant_takes_flag_at_0x50_reading_source_first(uint8_t *object, uint32_t flag)
{
    bb_mutant_take_flag_reading_source_first(object, flag, 0x50, 0x40, 0x3e, 2);
}

uint8_t *bb_mutant_address_signed_in_0x10_array_8(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_indexed(holder, 8, 16, 0, index, 1);
}

/* The qword first, then the dword (the original stores the dword first). */
static void bb_mutant_copy_qword_then_dword(uint8_t *destination, const uint8_t *source, int at)
{
    __builtin_memcpy(destination + at, source, 8);
    __builtin_memcpy(destination + at + 8, source + 8, 4);
}

void bb_mutant_copies_qword_then_dword_to_0x108(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_qword_then_dword(destination, source, 0x108);
}

void bb_mutant_copies_qword_then_dword_to_0x114(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_qword_then_dword(destination, source, 0x114);
}

void bb_mutant_copies_qword_then_dword_to_0xfc(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_qword_then_dword(destination, source, 0xfc);
}

void bb_mutant_copies_qword_then_dword_to_0x14(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_qword_then_dword(destination, source, 0x14);
}

void bb_mutant_copies_qword_then_dword_to_0x20(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_qword_then_dword(destination, source, 0x20);
}

void bb_mutant_copies_qword_then_dword_to_0x40(uint8_t *destination, const uint8_t *source)
{
    bb_mutant_copy_qword_then_dword(destination, source, 0x40);
}

/* Batch 45: values written to a text sink, a release through the owner, a read chosen by a version, a list search, flags of a float or a count, a call through a pointer to member function. */
static const void *bb_mutant_wide_text_at_0x20(const uint8_t *record, uint64_t heap_from)
{
    return bb_mutant_qword_at(record, 0x38) >= heap_from ? *(const void *const *)(record + 0x20) : (const void *)(record + 0x20);
}

uint64_t bb_mutant_writes_qword_through_0x20_with_text_at_0x18(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, *(const void *const *)(record + 0x18), **(const uint64_t *const *)(record + 0x20));
}

uint64_t bb_mutant_writes_signed_dword_through_0x20_with_text_at_0x18(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, *(const void *const *)(record + 0x18), (int64_t)**(const int32_t *const *)(record + 0x20));
}

uint64_t bb_mutant_writes_dword_through_0x20_with_text_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, *(const void *const *)(record + 0x20), **(const uint32_t *const *)(record + 0x20));
}

uint64_t bb_mutant_writes_dword_through_0x50_with_wide_string_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, bb_mutant_wide_text_at_0x20(record, 8), **(const uint32_t *const *)(record + 0x50));
}

uint64_t bb_mutant_writes_qword_through_0x50_with_wide_string_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, bb_mutant_wide_text_at_0x20(record, 8), **(const uint64_t *const *)(record + 0x50));
}

uint64_t bb_mutant_writes_qword_through_0x50_with_inline_text_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, record + 0x20, **(const uint64_t *const *)(record + 0x50));
}

uint64_t bb_mutant_writes_qword_through_0x50_with_heap_text_from_capacity_9(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, bb_mutant_wide_text_at_0x20(record, 9), **(const uint64_t *const *)(record + 0x50));
}

uint64_t bb_mutant_writes_signed_dword_through_0x50_with_wide_string_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, bb_mutant_wide_text_at_0x20(record, 8), (int64_t)**(const int32_t *const *)(record + 0x50));
}

uint64_t bb_mutant_writes_dword_through_0x50_with_inline_text_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, record + 0x20, **(const uint32_t *const *)(record + 0x50));
}

uint64_t bb_mutant_writes_signed_byte_through_0x50_with_wide_string_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, bb_mutant_wide_text_at_0x20(record, 8), (int64_t)**(const int8_t *const *)(record + 0x50));
}

uint64_t bb_mutant_writes_byte_through_0x50_with_inline_text_at_0x20(const uint8_t *record, void *sink)
{
    return bb_mutant_slot(sink, 0x90)(sink, record + 0x20, (uint64_t)**(const uint8_t *const *)(record + 0x50));
}

/* Release the item at 0x10 through slot SLOT of the owner at 8: when CHECK_ITEM only with an item; clear it (when CLEAR) after the call, or before it (when EARLY). */
static void bb_mutant_release_at_0x10(uint8_t *holder, unsigned slot, int check_item, int clear, int early)
{
    void *owner = *(void **)(holder + 8);
    void *item = *(void **)(holder + 0x10);
    if (!owner || (check_item && !item))
        return;
    if (early)
        *(void **)(holder + 0x10) = 0;
    bb_mutant_slot(owner, slot)(owner, item);
    if (clear)
        *(void **)(holder + 0x10) = 0;
}

void bb_mutant_releases_item_at_0x10_whenever_owner_set(uint8_t *holder)
{
    bb_mutant_release_at_0x10(holder, 0x70, 0, 1, 0);
}

void bb_mutant_releases_item_at_0x10_keeping_it(uint8_t *holder)
{
    bb_mutant_release_at_0x10(holder, 0x70, 1, 0, 0);
}

void bb_mutant_releases_item_at_0x10_clearing_it_first(uint8_t *holder)
{
    bb_mutant_release_at_0x10(holder, 0x70, 1, 0, 1);
}

void bb_mutant_releases_item_at_0x10_through_slot_0x68(uint8_t *holder)
{
    bb_mutant_release_at_0x10(holder, 0x68, 1, 1, 0);
}

/* The dword of the record chosen by the version: SIGNED compares it signed, from version FIRST_CURRENT on the current record. */
static int32_t bb_mutant_versioned_dword(const uint8_t *holder, int is_signed, uint32_t first_current, int swapped)
{
    const uint8_t *object = *(const uint8_t *const *)(holder + 0x10);
    if (!object)
        return 0;
    uint32_t version = **(const uint32_t *const *)(*(const uint8_t *const *)(holder + 8) + 0x88);
    int current = is_signed ? (int32_t)version >= (int32_t)first_current : version >= first_current;
    if (swapped)
        current = !current;
    if (current)
        return (int32_t)bb_mutant_dword_at(*(const uint8_t *const *)(object + 0xb8), 0xc);
    return (int32_t)bb_mutant_dword_at(*(const uint8_t *const *)(object + 0x70), 0x28);
}

int32_t bb_mutant_dword_of_record_chosen_by_signed_version(const uint8_t *holder)
{
    return bb_mutant_versioned_dword(holder, 1, 3, 0);
}

int32_t bb_mutant_dword_of_record_chosen_from_version_4(const uint8_t *holder)
{
    return bb_mutant_versioned_dword(holder, 0, 4, 0);
}

int32_t bb_mutant_dword_of_record_chosen_by_version_swapped(const uint8_t *holder)
{
    return bb_mutant_versioned_dword(holder, 0, 3, 1);
}

/* Search the circular list at 0x10 for (first, second): MATCH_SECOND also compares the second dword, ONLY_FIRST_NODE stops after one node, WIDE compares 64-bit arguments with the dwords. */
static uint8_t bb_mutant_list_holds(const uint8_t *holder, uint64_t first, uint64_t second, int match_second, int only_first_node,
                                    int wide)
{
    const uint8_t *head = *(const uint8_t *const *)(holder + 0x10);
    for (const uint8_t *node = *(const uint8_t *const *)head; node != head; node = *(const uint8_t *const *)node) {
        const uint8_t *pair = *(const uint8_t *const *)(node + 0x10);
        uint64_t a = bb_mutant_dword_at(pair, 0), b = bb_mutant_dword_at(pair, 4);
        if (!wide) {
            first = (uint32_t)first;
            second = (uint32_t)second;
        }
        if (a == first && (!match_second || b == second))
            return 1;
        if (only_first_node)
            break;
    }
    return 0;
}

uint8_t bb_mutant_list_at_0x10_holds_first_dword(const uint8_t *holder, uint64_t first, uint64_t second)
{
    return bb_mutant_list_holds(holder, first, second, 0, 0, 0);
}

uint8_t bb_mutant_first_node_of_list_at_0x10_holds_pair(const uint8_t *holder, uint64_t first, uint64_t second)
{
    return bb_mutant_list_holds(holder, first, second, 1, 1, 0);
}

uint8_t bb_mutant_list_at_0x10_holds_qword_arguments(const uint8_t *holder, uint64_t first, uint64_t second)
{
    return bb_mutant_list_holds(holder, first, second, 1, 0, 1);
}

/* Flags of the values: UNSIGNED_COUNT compares the count unsigned, LIMIT is the first count with flags, ORDERED treats NaN as zero, BITS compares the float's bits, ELEMENT is the float read (-1: the index). */
static uint32_t bb_mutant_float_flags(const uint8_t *values, uint32_t index, uint32_t set_bits, int unsigned_count, int32_t limit,
                                      int ordered, int bits, int element)
{
    int32_t count = (int32_t)bb_mutant_dword_at(values, 0x18);
    int many = unsigned_count ? (uint32_t)count >= (uint32_t)limit : count >= limit;
    if (many)
        return ((uint32_t)count << 4) | set_bits;
    const uint8_t *floats = *(const uint8_t *const *)(values + 0x10);
    uint32_t at = element < 0 ? index : (uint32_t)element;
    float value;
    __builtin_memcpy(&value, floats + 4 * at, 4);
    if (bits)
        return bb_mutant_dword_at(floats, 4 * at) != 0 ? 4 : 0;
    if (ordered)
        return value > 0.0f || value < 0.0f ? 4 : 0;
    return value == 0.0f ? 0 : 4;
}

uint32_t bb_mutant_indexed_float_flags_0xc_unsigned_count(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 0xc, 1, 2, 0, 0, -1);
}

uint32_t bb_mutant_indexed_float_flags_0xc_from_count_3(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 0xc, 0, 3, 0, 0, -1);
}

uint32_t bb_mutant_indexed_float_flags_0xc_nan_as_zero(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 0xc, 0, 2, 1, 0, -1);
}

uint32_t bb_mutant_indexed_float_flags_0xc_first_float(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 0xc, 0, 2, 0, 0, 0);
}

uint32_t bb_mutant_indexed_float_flags_with_4(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 4, 0, 2, 0, 0, -1);
}

uint32_t bb_mutant_indexed_float_flags_with_0xc(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 0xc, 0, 2, 0, 0, -1);
}

uint32_t bb_mutant_indexed_float_flags_4_unsigned_count(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 4, 1, 2, 0, 0, -1);
}

uint32_t bb_mutant_indexed_float_flags_4_float_bits(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 4, 0, 2, 0, 1, -1);
}

uint32_t bb_mutant_indexed_float_flags_4_first_float(const uint8_t *values, uint32_t index)
{
    return bb_mutant_float_flags(values, index, 4, 0, 2, 0, 0, 0);
}

uint32_t bb_mutant_first_float_flags_0xc_unsigned_count(const uint8_t *values)
{
    return bb_mutant_float_flags(values, 0, 0xc, 1, 2, 0, 0, 0);
}

uint32_t bb_mutant_first_float_flags_0xc_nan_as_zero(const uint8_t *values)
{
    return bb_mutant_float_flags(values, 0, 0xc, 0, 2, 1, 0, 0);
}

uint32_t bb_mutant_first_float_flags_0xc_second_float(const uint8_t *values)
{
    return bb_mutant_float_flags(values, 0, 0xc, 0, 2, 0, 0, 1);
}

uint32_t bb_mutant_first_float_flags_with_4(const uint8_t *values)
{
    return bb_mutant_float_flags(values, 0, 4, 0, 2, 0, 0, 0);
}

uint32_t bb_mutant_first_float_flags_with_0xc(const uint8_t *values)
{
    return bb_mutant_float_flags(values, 0, 0xc, 0, 2, 0, 0, 0);
}

uint32_t bb_mutant_first_float_flags_4_from_count_3(const uint8_t *values)
{
    return bb_mutant_float_flags(values, 0, 4, 0, 3, 0, 0, 0);
}

uint32_t bb_mutant_first_float_flags_4_float_bits(const uint8_t *values)
{
    return bb_mutant_float_flags(values, 0, 4, 0, 2, 0, 1, 0);
}

/* Call the pointer to member at 8 on the object at 0x20: TABLE_FIRST reads a virtual one's table before adjusting, UNADJUSTED passes the object without the adjustment, NEGATED subtracts the adjustment. */
typedef void (*bb_mutant_method)(void *object);

static void bb_mutant_call_bound_method(const uint8_t *binding, int table_first, int unadjusted, int negated)
{
    uint64_t function = bb_mutant_qword_at(binding, 8);
    int64_t adjustment = (int64_t)bb_mutant_qword_at(binding, 0x10);
    uint8_t *object = *(uint8_t *const *)(binding + 0x20);
    uint8_t *target = negated ? object - adjustment : object + adjustment;
    bb_mutant_method call = (bb_mutant_method)function;
    if (function & 1) {
        const uint8_t *table = *(const uint8_t *const *)(table_first ? object : target);
        call = *(const bb_mutant_method *)(table + function - 1);
    }
    call(unadjusted ? object : target);
}

void bb_mutant_calls_method_reading_table_before_adjusting(const uint8_t *binding)
{
    bb_mutant_call_bound_method(binding, 1, 0, 0);
}

void bb_mutant_calls_method_on_unadjusted_object(const uint8_t *binding)
{
    bb_mutant_call_bound_method(binding, 0, 1, 0);
}

void bb_mutant_calls_method_with_negated_adjustment(const uint8_t *binding)
{
    bb_mutant_call_bound_method(binding, 0, 0, 1);
}

/* Batch 46: a compare, record fills, guarded reads through held objects, entries of arrays by index or key, a fill loop, float flags. */
uint8_t bb_mutant_qword_second_at_most_dword_at_0xc(const uint8_t *object, int64_t value)
{
    return value <= (int32_t)bb_mutant_dword_at(object, 0xc);
}

uint8_t bb_mutant_low_dword_of_second_at_most_dword_at_0xc_unsigned(const uint8_t *object, uint64_t value)
{
    return (uint32_t)value <= bb_mutant_dword_at(object, 0xc);
}

uint8_t bb_mutant_low_dword_of_second_below_dword_at_0xc(const uint8_t *object, uint64_t value)
{
    return (int32_t)value < (int32_t)bb_mutant_dword_at(object, 0xc);
}

/* The minimum record: LOWEST at 0xc and LOWEST_WIDE at 0x18, the qword at 0x10 cleared when CLEAR_THIRD. */
static void bb_mutant_minimum_record(uint8_t *record, int32_t lowest, int64_t lowest_wide, int clear_third)
{
    __builtin_memset(record, 0, 0xc);
    __builtin_memcpy(record + 0xc, &lowest, 4);
    if (clear_third)
        __builtin_memset(record + 0x10, 0, 8);
    __builtin_memcpy(record + 0x18, &lowest_wide, 8);
}

void bb_mutant_clears_record_with_maximums_at_0xc_and_0x18(uint8_t *record)
{
    bb_mutant_minimum_record(record, 0x7fffffff, 0x7fffffffffffffffLL, 1);
}

void bb_mutant_clears_record_with_minimums_keeping_0x10(uint8_t *record)
{
    bb_mutant_minimum_record(record, (int32_t)0x80000000u, (int64_t)0x8000000000000000ull, 0);
}

void bb_mutant_clears_record_with_minimum_dword_only(uint8_t *record)
{
    bb_mutant_minimum_record(record, (int32_t)0x80000000u, (int64_t)0x80000000u, 1);
}

/* Clear the four qwords (from FIRST_CLEARED), store the value at 0x10 and (when TWICE) 8, and the count at 0x18 (whole when WIDE). */
static void bb_mutant_four_qwords(uint8_t *record, uint64_t value, uint64_t count, int first_cleared, int twice, int wide)
{
    __builtin_memset(record + first_cleared, 0, 0x20 - first_cleared);
    __builtin_memcpy(record + 0x10, &value, 8);
    if (twice)
        __builtin_memcpy(record + 8, &value, 8);
    __builtin_memcpy(record + 0x18, &count, wide ? 8 : 4);
}

void bb_mutant_stores_second_twice_and_whole_third(uint8_t *record, uint64_t value, uint64_t count)
{
    bb_mutant_four_qwords(record, value, count, 0, 1, 1);
}

void bb_mutant_clears_three_qwords_then_stores_second_twice_and_third(uint8_t *record, uint64_t value, uint64_t count)
{
    bb_mutant_four_qwords(record, value, count, 8, 1, 0);
}

void bb_mutant_clears_four_qwords_then_stores_second_once_and_third(uint8_t *record, uint64_t value, uint64_t count)
{
    bb_mutant_four_qwords(record, value, count, 0, 0, 0);
}

/* Store the value at 0x14 and the source amount at 0x20, resetting by the test KIND (0: <= 0, 1: < 0, 2: not above 0); EARLY reads the amount first; KEEP leaves the amount. */
static void bb_mutant_float_target(uint8_t *target, float value, const uint8_t *source, int kind, int early, int keep)
{
    float amount;
    if (early)
        __builtin_memcpy(&amount, source + 8, 4);
    __builtin_memcpy(target + 0x14, &value, 4);
    if (!early)
        __builtin_memcpy(&amount, source + 8, 4);
    __builtin_memcpy(target + 0x20, &amount, 4);
    int reset = kind == 0 ? amount <= 0.0f : kind == 1 ? amount < 0.0f : !(amount > 0.0f);
    if (reset) {
        float zero = 0.0f;
        __builtin_memcpy(target + 0x10, &value, 4);
        if (!keep)
            __builtin_memcpy(target + 0x20, &zero, 4);
    }
}

void bb_mutant_stores_float_resetting_when_negative(uint8_t *target, float value, const uint8_t *source)
{
    bb_mutant_float_target(target, value, source, 1, 0, 0);
}

void bb_mutant_stores_float_resetting_unless_above_zero(uint8_t *target, float value, const uint8_t *source)
{
    bb_mutant_float_target(target, value, source, 2, 0, 0);
}

void bb_mutant_stores_float_reading_amount_first(uint8_t *target, float value, const uint8_t *source)
{
    bb_mutant_float_target(target, value, source, 0, 1, 0);
}

void bb_mutant_stores_float_resetting_start_only(uint8_t *target, float value, const uint8_t *source)
{
    bb_mutant_float_target(target, value, source, 0, 0, 1);
}

uint64_t bb_mutant_qword_at_0x108_of_object_at_0x10_else_0x130_of_object_at_8(const uint8_t *object)
{
    const uint8_t *first = *(const uint8_t *const *)(object + 8), *second = *(const uint8_t *const *)(object + 0x10);
    if (second)
        return bb_mutant_qword_at(second, 0x108);
    return first ? bb_mutant_qword_at(first, 0x130) : 0;
}

uint64_t bb_mutant_qword_at_0x128_of_object_at_8_else_0x108_of_object_at_0x10(const uint8_t *object)
{
    const uint8_t *first = *(const uint8_t *const *)(object + 8), *second = *(const uint8_t *const *)(object + 0x10);
    if (first)
        return bb_mutant_qword_at(first, 0x128);
    return second ? bb_mutant_qword_at(second, 0x108) : 0;
}

uint64_t bb_mutant_qword_at_0x130_of_object_at_8_or_zero(const uint8_t *object)
{
    const uint8_t *first = *(const uint8_t *const *)(object + 8);
    return first ? bb_mutant_qword_at(first, 0x130) : 0;
}

/* Summarise the source: the kind (signed when SIGNED_KIND), the mode test (any nonzero when ANY_MODE), flag bit BIT; EARLY reads all before storing. */
static void bb_mutant_mode_summary(uint8_t *summary, const uint8_t *source, int signed_kind, int any_mode, int bit, int early)
{
    uint8_t mode = source[0x13d], kind = source[0x13e];
    uint16_t flags;
    __builtin_memcpy(&flags, source + 0x158, 2);
    uint32_t stored = signed_kind ? (uint32_t)(int32_t)(int8_t)kind : kind;
    __builtin_memcpy(summary, &stored, 4);
    if (!early) {
        mode = source[0x13d];
        __builtin_memcpy(&flags, source + 0x158, 2);
    }
    summary[4] = any_mode ? mode != 0 : mode == 2;
    summary[5] = (flags >> bit) & 1;
}

void bb_mutant_summary_with_signed_kind(uint8_t *summary, const uint8_t *source)
{
    bb_mutant_mode_summary(summary, source, 1, 0, 9, 0);
}

void bb_mutant_summary_with_any_mode(uint8_t *summary, const uint8_t *source)
{
    bb_mutant_mode_summary(summary, source, 0, 1, 9, 0);
}

void bb_mutant_summary_with_flag_bit_8(uint8_t *summary, const uint8_t *source)
{
    bb_mutant_mode_summary(summary, source, 0, 0, 8, 0);
}

void bb_mutant_summary_reading_source_first(uint8_t *summary, const uint8_t *source)
{
    bb_mutant_mode_summary(summary, source, 0, 0, 9, 1);
}

/* Entry INDEX of the array at ARRAY_AT (ENTRY_SIZE bytes) when 0 <= index < count (count at COUNT_AT; <= when INCLUSIVE); the qword at FIELD of it, or (FIELD < 0) its address. */
static uint64_t bb_mutant_indexed_entry(const uint8_t *object, int32_t index, int count_at, int array_at, int entry_size, int field,
                                        int inclusive)
{
    int32_t count = (int32_t)bb_mutant_dword_at(object, count_at);
    if (index < 0 || (inclusive ? index > count : index >= count))
        return 0;
    const uint8_t *entry = *(const uint8_t *const *)(object + array_at) + (int64_t)index * entry_size;
    return field < 0 ? (uint64_t)(uintptr_t)entry : bb_mutant_qword_at(entry, field);
}

uint64_t bb_mutant_qword_at_0xc8_of_entry_up_to_count_at_0x20(const uint8_t *object, int32_t index)
{
    return bb_mutant_indexed_entry(object, index, 0x20, 0x28, 0xd8, 0xc8, 1);
}

uint64_t bb_mutant_qword_at_0xc0_of_entry_in_0xd8_byte_array_at_0x28(const uint8_t *object, int32_t index)
{
    return bb_mutant_indexed_entry(object, index, 0x20, 0x28, 0xd8, 0xc0, 0);
}

uint64_t bb_mutant_qword_at_0xc8_of_entry_in_0xd0_byte_array_at_0x28(const uint8_t *object, int32_t index)
{
    return bb_mutant_indexed_entry(object, index, 0x20, 0x28, 0xd0, 0xc8, 0);
}

uint64_t bb_mutant_address_of_entry_up_to_count_at_0x98(const uint8_t *object, int32_t index)
{
    return bb_mutant_indexed_entry(object, index, 0x98, 0x90, 0x140, -1, 1);
}

uint64_t bb_mutant_address_of_entry_in_0x100_byte_array_at_0x90(const uint8_t *object, int32_t index)
{
    return bb_mutant_indexed_entry(object, index, 0x98, 0x90, 0x100, -1, 0);
}

uint64_t bb_mutant_address_of_entry_in_0x140_byte_array_without_sign_check(const uint8_t *object, int32_t index)
{
    int32_t count = (int32_t)bb_mutant_dword_at(object, 0x98);
    if (index >= count)
        return 0;
    return (uint64_t)(uintptr_t)(*(const uint8_t *const *)(object + 0x90) + (int64_t)index * 0x140);
}

/* Reset COUNT 12-byte entries to IDENTIFIER, FIRST, 0 (one more entry when EXTRA). */
static void bb_mutant_fill_entries(uint8_t *entries, uint32_t count, int32_t identifier, int32_t first, int extra)
{
    for (uint32_t i = 0; i < count + (extra && count ? 1 : 0); ++i) {
        int32_t zero = 0;
        __builtin_memcpy(entries + 12 * i, &identifier, 4);
        __builtin_memcpy(entries + 12 * i + 4, &first, 4);
        __builtin_memcpy(entries + 12 * i + 8, &zero, 4);
    }
}

void bb_mutant_fills_12_byte_entries_with_zero_identifiers(void *unused, uint8_t *entries, uint32_t count)
{
    (void)unused;
    bb_mutant_fill_entries(entries, count, 0, 0, 0);
}

void bb_mutant_fills_12_byte_entries_keeping_first(void *unused, uint8_t *entries, uint32_t count)
{
    (void)unused;
    for (uint32_t i = 0; i < count; ++i) {
        int32_t identifier = -1, zero = 0;
        __builtin_memcpy(entries + 12 * i, &identifier, 4);
        __builtin_memcpy(entries + 12 * i + 8, &zero, 4);
    }
}

void bb_mutant_fills_one_more_12_byte_entry(void *unused, uint8_t *entries, uint32_t count)
{
    (void)unused;
    bb_mutant_fill_entries(entries, count, -1, 0, 1);
}

/* Flags of the float pair at 8: BITS compares the bits, NONZERO_BITS tests the first float's bits (so -0.0 counts), UNEQUAL is what unequal ones give. */
static uint32_t bb_mutant_pair_flags(const uint8_t *pair, int bits, int nonzero_bits, uint32_t unequal)
{
    float first, second;
    __builtin_memcpy(&first, pair + 8, 4);
    __builtin_memcpy(&second, pair + 0xc, 4);
    int equal = bits ? bb_mutant_dword_at(pair, 8) == bb_mutant_dword_at(pair, 0xc) : first == second;
    if (!equal)
        return unequal;
    return (nonzero_bits ? bb_mutant_dword_at(pair, 8) != 0 : first != 0.0f) << 2;
}

uint32_t bb_mutant_flags_of_float_bits_at_8_and_0xc(const uint8_t *pair)
{
    return bb_mutant_pair_flags(pair, 1, 0, 0xc);
}

uint32_t bb_mutant_flags_of_floats_at_8_and_0xc_or_4_when_unequal(const uint8_t *pair)
{
    return bb_mutant_pair_flags(pair, 0, 0, 4);
}

uint32_t bb_mutant_flags_of_float_bits_at_8_nonzero(const uint8_t *pair)
{
    return bb_mutant_pair_flags(pair, 0, 1, 0xc);
}

/* A positive count (or nonnegative when ZERO_TOO) clears 8 bytes (4 when HALF) of FIRST and gives the count read before the clear when EARLY. */
static uint8_t bb_mutant_counted(const uint8_t *object, uint8_t *first, int64_t *count, int zero_too, int half, int early)
{
    int32_t current = (int32_t)bb_mutant_dword_at(object, 0xa8);
    if (zero_too ? current < 0 : current <= 0)
        return 0;
    __builtin_memset(first, 0, half ? 4 : 8);
    if (!early)
        current = (int32_t)bb_mutant_dword_at(object, 0xa8);
    if (count)
        *count = current;
    return 1;
}

uint8_t bb_mutant_count_at_0xa8_nonnegative_giving_count(const uint8_t *object, uint8_t *first, int64_t *count)
{
    return bb_mutant_counted(object, first, count, 1, 0, 0);
}

uint8_t bb_mutant_count_at_0xa8_positive_clearing_half_of_first(const uint8_t *object, uint8_t *first, int64_t *count)
{
    return bb_mutant_counted(object, first, count, 0, 1, 0);
}

uint8_t bb_mutant_count_at_0xa8_positive_giving_count_read_first(const uint8_t *object, uint8_t *first, int64_t *count)
{
    return bb_mutant_counted(object, first, count, 0, 0, 1);
}

/* The first (or LAST) 0x18-byte entry from 0x38 to 0x40 whose key (low MASK bits) matches; AFTER gives the entry after it. */
static uint64_t bb_mutant_keyed_range(const uint8_t *object, uint64_t key, int last, uint32_t mask, int after)
{
    const uint8_t *entry = *(const uint8_t *const *)(object + 0x38), *end = *(const uint8_t *const *)(object + 0x40);
    const uint8_t *found = 0;
    for (; entry != end; entry += 0x18) {
        if ((bb_mutant_dword_at(entry, 0) & mask) == ((uint32_t)key & mask)) {
            found = entry;
            if (!last)
                break;
        }
    }
    return found ? (uint64_t)(uintptr_t)(found + (after ? 0x18 : 0)) : 0;
}

uint64_t bb_mutant_last_entry_with_dword_key_at_0x38(const uint8_t *object, uint64_t key)
{
    return bb_mutant_keyed_range(object, key, 1, 0xffffffffu, 0);
}

uint64_t bb_mutant_entry_with_word_key_at_0x38(const uint8_t *object, uint64_t key)
{
    return bb_mutant_keyed_range(object, key, 0, 0xffffu, 0);
}

uint64_t bb_mutant_entry_after_dword_key_at_0x38(const uint8_t *object, uint64_t key)
{
    return bb_mutant_keyed_range(object, key, 0, 0xffffffffu, 1);
}

/* The first (or LAST) object of the pointers from 0x18 to 0x20 whose key (its low dword when LOW) matches; SLOT gives the pointer's address. */
static uint64_t bb_mutant_keyed_pointers(const uint8_t *object, uint64_t key, int last, int low, int slot)
{
    const uint8_t *const *entry = *(const uint8_t *const *const *)(object + 0x18);
    const uint8_t *const *end = *(const uint8_t *const *const *)(object + 0x20);
    uint64_t found = 0;
    for (; entry != end; ++entry) {
        uint64_t k = bb_mutant_qword_at(*entry, 8);
        if (low ? (uint32_t)k == (uint32_t)key : k == key) {
            found = slot ? (uint64_t)(uintptr_t)entry : (uint64_t)(uintptr_t)*entry;
            if (!last)
                break;
        }
    }
    return found;
}

uint64_t bb_mutant_last_object_with_qword_at_8_in_pointers_at_0x18(const uint8_t *object, uint64_t key)
{
    return bb_mutant_keyed_pointers(object, key, 1, 0, 0);
}

uint64_t bb_mutant_object_with_low_dword_at_8_in_pointers_at_0x18(const uint8_t *object, uint64_t key)
{
    return bb_mutant_keyed_pointers(object, key, 0, 1, 0);
}

uint64_t bb_mutant_pointer_slot_with_qword_at_8_in_pointers_at_0x18(const uint8_t *object, uint64_t key)
{
    return bb_mutant_keyed_pointers(object, key, 0, 0, 1);
}

/* The first of COUNT (one more when EXTRA) entries of SIZE bytes from entry FIRST whose key (low MASK bits) matches. */
static uint64_t bb_mutant_keyed_array(const uint8_t *records, uint64_t count, uint64_t key, int size, uint32_t first, uint32_t mask, int extra)
{
    for (uint32_t i = first; i < count + (extra ? 1 : 0); ++i)
        if ((bb_mutant_dword_at(records, (int)(i * size)) & mask) == ((uint32_t)key & mask))
            return (uint64_t)(uintptr_t)(records + (uint64_t)i * size);
    return 0;
}

#define BB_MUTANT_KEYED_ARRAY(size)                                                                                         \
    uint64_t bb_mutant_entry_with_dword_key_in_##size##_byte_array_from_second(void *unused, const uint8_t *records,         \
                                                                               uint64_t count, uint64_t key)              \
    {                                                                                                                       \
        (void)unused;                                                                                                       \
        return bb_mutant_keyed_array(records, count, key, size, 1, 0xffffffffu, 0);                                         \
    }                                                                                                                       \
    uint64_t bb_mutant_entry_with_byte_key_in_##size##_byte_array(void *unused, const uint8_t *records, uint64_t count,       \
                                                                  uint64_t key)                                           \
    {                                                                                                                       \
        (void)unused;                                                                                                       \
        return bb_mutant_keyed_array(records, count, key, size, 0, 0xffu, 0);                                               \
    }                                                                                                                       \
    uint64_t bb_mutant_entry_with_dword_key_in_##size##_byte_array_past_count(void *unused, const uint8_t *records,          \
                                                                              uint64_t count, uint64_t key)               \
    {                                                                                                                       \
        (void)unused;                                                                                                       \
        return bb_mutant_keyed_array(records, count, key, size, 0, 0xffffffffu, 1);                                         \
    }                                                                                                                       \
    uint64_t bb_mutant_entry_with_dword_key_in_##size##_byte_array_with_32_bit_count(void *unused, const uint8_t *records,   \
                                                                                     uint64_t count, uint64_t key)        \
    {                                                                                                                       \
        (void)unused;                                                                                                       \
        return bb_mutant_keyed_array(records, (uint32_t)count, key, size, 0, 0xffffffffu, 0);                               \
    }

BB_MUTANT_KEYED_ARRAY(0x8)
BB_MUTANT_KEYED_ARRAY(0x18)
BB_MUTANT_KEYED_ARRAY(0x78)

/* The block numbered by the slot (at SLOT_AT, unsigned when UNSIGNED_SLOT) of entry INDEX (0x90 bytes), blocks of BLOCK_SIZE bytes. */
static uint64_t bb_mutant_slotted_block(const uint8_t *holder, int32_t index, int slot_at, int unsigned_slot, int block_size)
{
    const uint8_t *owner = *(const uint8_t *const *)(holder + 8);
    const uint8_t *entry = *(const uint8_t *const *)(owner + 0x20) + (int64_t)index * 0x90;
    uint32_t raw = bb_mutant_dword_at(entry, slot_at);
    int64_t slot = unsigned_slot ? (int64_t)raw : (int64_t)(int32_t)raw;
    return bb_mutant_qword_at(owner, 0xe0) + (uint64_t)(slot * block_size);
}

uint64_t bb_mutant_block_at_unsigned_slot_0x68(const uint8_t *holder, int32_t index)
{
    return bb_mutant_slotted_block(holder, index, 0x68, 1, 0x80);
}

uint64_t bb_mutant_block_at_slot_0x6c(const uint8_t *holder, int32_t index)
{
    return bb_mutant_slotted_block(holder, index, 0x6c, 0, 0x80);
}

uint64_t bb_mutant_block_of_0x40_bytes_at_slot_0x68(const uint8_t *holder, int32_t index)
{
    return bb_mutant_slotted_block(holder, index, 0x68, 0, 0x40);
}


/* Batch 47: calls through virtual tables (guarded, chained, with results stored or compared), readers that
 * advance a position, a bit-field pack, a bound member function, a byte search. */
typedef void (*bb_mutant_procedure)(void *object);

static void *bb_mutant_held_at(const void *object, int at)
{
    return *(void *const *)((const uint8_t *)object + at);
}

/* The function in the slot AT bytes into the object's table. */
static void *bb_mutant_table_slot(const void *object, int at)
{
    return *(void *const *)((const uint8_t *)bb_mutant_held_at(object, 0) + at);
}

static void bb_mutant_call_slot(void *object, int at)
{
    ((bb_mutant_procedure)bb_mutant_table_slot(object, at))(object);
}

/* Notify the object, release the held object (read before the notify when EARLY) through RELEASE, clear the last value when CLEAR. */
static void bb_mutant_notified(uint8_t *object, int early, int release, int clear)
{
    void *held = bb_mutant_held_at(object, 0x10);
    bb_mutant_call_slot(object, 0x10);
    if (!early)
        held = bb_mutant_held_at(object, 0x10);
    if (held)
        bb_mutant_call_slot(held, release);
    if (clear)
        __builtin_memset(object + 0x20, 0, 8);
}

void bb_mutant_releases_held_read_before_notifying(uint8_t *object)
{
    bb_mutant_notified(object, 1, 0x20, 1);
}

void bb_mutant_notifies_and_releases_keeping_last(uint8_t *object)
{
    bb_mutant_notified(object, 0, 0x20, 0);
}

void bb_mutant_notifies_and_releases_through_slot_0x18(uint8_t *object)
{
    bb_mutant_notified(object, 0, 0x18, 1);
}

void bb_mutant_clears_last_then_notifies_and_releases(uint8_t *object)
{
    __builtin_memset(object + 0x20, 0, 8);
    bb_mutant_notified(object, 0, 0x20, 0);
}

/* Fields of WIDTH bits (low ones kept when KEEP), the second and third swapped when SWAP. */
static void bb_mutant_pack(uint8_t *object, uint32_t first, uint32_t second, uint32_t third, uint32_t fourth, int width, int keep,
                           int swap)
{
    uint32_t mask = (1u << width) - 1, bits = bb_mutant_dword_at(object, 0xc);
    uint32_t a = swap ? third : second, b = swap ? second : third;
    uint32_t packed = (keep ? bits & 0xfffff000u : 0) | (first & mask) | (a & mask) << width | (b & mask) << 2 * width
                      | (fourth & mask) << 3 * width;
    __builtin_memcpy(object + 0xc, &packed, 4);
}

void bb_mutant_packs_four_fields_clearing_other_bits(uint8_t *object, uint32_t first, uint32_t second, uint32_t third, uint32_t fourth)
{
    bb_mutant_pack(object, first, second, third, fourth, 3, 0, 0);
}

void bb_mutant_packs_four_4_bit_fields(uint8_t *object, uint32_t first, uint32_t second, uint32_t third, uint32_t fourth)
{
    bb_mutant_pack(object, first, second, third, fourth, 4, 1, 0);
}

void bb_mutant_packs_four_fields_second_and_third_swapped(uint8_t *object, uint32_t first, uint32_t second, uint32_t third,
                                                          uint32_t fourth)
{
    bb_mutant_pack(object, first, second, third, fourth, 3, 1, 1);
}

/* Slot SLOT of the part at PART_AT unless the byte at BUSY_AT is set (whatever it is when ALWAYS); the byte cleared after (before when EARLY, not when KEEP). */
static void bb_mutant_busy(uint8_t *object, int part_at, int busy_at, int slot, int always, int early, int keep)
{
    if (object[busy_at] && !always)
        return;
    if (early)
        object[busy_at] = 0;
    bb_mutant_call_slot(object + part_at, slot);
    if (!keep)
        object[busy_at] = 0;
}

void bb_mutant_calls_slot_0xa8_whatever_byte_at_0x408(uint8_t *object)
{
    bb_mutant_busy(object, 0, 0x408, 0xa8, 1, 0, 0);
}

void bb_mutant_calls_slot_0xa8_unless_busy_keeping_it(uint8_t *object)
{
    bb_mutant_busy(object, 0, 0x408, 0xa8, 0, 0, 1);
}

void bb_mutant_clears_byte_at_0x408_then_calls_slot_0xa8(uint8_t *object)
{
    bb_mutant_busy(object, 0, 0x408, 0xa8, 0, 1, 1);
}

void bb_mutant_calls_slot_0xa0_unless_byte_at_0x408(uint8_t *object)
{
    bb_mutant_busy(object, 0, 0x408, 0xa0, 0, 0, 0);
}

void bb_mutant_calls_slot_0xa8_of_object_unless_byte_at_0x458(uint8_t *object)
{
    bb_mutant_busy(object, 0, 0x458, 0xa8, 0, 0, 0);
}

void bb_mutant_calls_part_slot_0xa8_unless_busy_keeping_it(uint8_t *object)
{
    bb_mutant_busy(object, 0x50, 0x458, 0xa8, 0, 0, 1);
}

void bb_mutant_calls_part_slot_0xa8_whatever_byte_at_0x458(uint8_t *object)
{
    bb_mutant_busy(object, 0x50, 0x458, 0xa8, 1, 0, 0);
}

/* The value AT the object held by what SLOT gives (WIDTH 2 or 4 bytes, unsigned when UNSIGNED_VALUE), as a float. */
static float bb_mutant_measured(void *source, int slot, int at, int width, int unsigned_value)
{
    typedef const uint8_t *(*holder_method)(void *);
    const uint8_t *holder = ((holder_method)bb_mutant_table_slot(source, slot))(source);
    const uint8_t *object = bb_mutant_held_at(holder, 8);
    if (!object)
        return 0.0f;
    if (width == 4)
        return (float)(int32_t)bb_mutant_dword_at(object, at);
    uint16_t word;
    __builtin_memcpy(&word, object + at, 2);
    return unsigned_value ? (float)word : (float)(int16_t)word;
}

float bb_mutant_float_of_unsigned_word_at_0x118(void *source)
{
    return bb_mutant_measured(source, 0x168, 0x118, 2, 1);
}

float bb_mutant_float_of_word_at_0x11a(void *source)
{
    return bb_mutant_measured(source, 0x168, 0x11a, 2, 0);
}

float bb_mutant_float_of_dword_at_0x118(void *source)
{
    return bb_mutant_measured(source, 0x168, 0x118, 4, 0);
}

float bb_mutant_float_of_word_at_0x118_through_slot_0x160(void *source)
{
    return bb_mutant_measured(source, 0x160, 0x118, 2, 0);
}

/* Read through SLOT of the source at 0x10 into VALUE (SIZE bytes, a float when AS_FLOAT, a double
 * otherwise; a bool of the low byte, or of the whole result when WHOLE, for SIZE 1), clearing the failed
 * byte when CLEAR (after the call when LATE_CLEAR); the position (read before the call when
 * EARLY_POSITION) moves on by STEP; the result is RESULT. */
static uint8_t bb_mutant_read_ordered(uint8_t *reader, uint8_t *value, int slot, int size, int as_float, int whole, int clear,
                                      int step, uint8_t result, int late_clear, int early_position)
{
    typedef float (*float_read)(void *);
    typedef double (*double_read)(void *);
    typedef uint64_t (*byte_read)(void *);
    uint32_t position_before = bb_mutant_dword_at(reader, 0x18);
    if (clear && !late_clear)
        reader[0x58] = 0;
    void *source = bb_mutant_held_at(reader, 0x10);
    void *read = bb_mutant_table_slot(source, slot);
    if (size == 1) {
        uint64_t got = ((byte_read)read)(source);
        value[0] = whole ? got != 0 : (uint8_t)got != 0;
    } else if (as_float) {
        float got = ((float_read)read)(source);
        __builtin_memcpy(value, &got, 4);
    } else {
        double got = ((double_read)read)(source);
        __builtin_memcpy(value, &got, 8);
    }
    if (clear && late_clear)
        reader[0x58] = 0;
    uint32_t position = (early_position ? position_before : bb_mutant_dword_at(reader, 0x18)) + step;
    __builtin_memcpy(reader + 0x18, &position, 4);
    return result;
}

static uint8_t bb_mutant_read(uint8_t *reader, uint8_t *value, int slot, int size, int as_float, int whole, int clear, int step,
                              uint8_t result)
{
    return bb_mutant_read_ordered(reader, value, slot, size, as_float, whole, clear, step, result, 0, 0);
}

uint8_t bb_mutant_reads_float_with_position_read_first(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read_ordered(reader, value, 0x78, 4, 1, 0, 1, 4, 1, 0, 1);
}

uint8_t bb_mutant_reads_float_clearing_failed_after(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read_ordered(reader, value, 0x78, 4, 1, 0, 1, 4, 1, 1, 0);
}

uint8_t bb_mutant_reads_double_with_position_read_first(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read_ordered(reader, value, 0x80, 8, 0, 0, 1, 8, 1, 0, 1);
}

uint8_t bb_mutant_reads_double_clearing_failed_after(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read_ordered(reader, value, 0x80, 8, 0, 0, 1, 8, 1, 1, 0);
}

uint8_t bb_mutant_reads_bool_with_position_read_first(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read_ordered(reader, value, 0x58, 1, 0, 0, 0, 1, 1, 0, 1);
}

uint8_t bb_mutant_reads_float_keeping_failed(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x78, 4, 1, 0, 0, 4, 1);
}

uint8_t bb_mutant_reads_float_advancing_by_8(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x78, 4, 1, 0, 1, 8, 1);
}

uint8_t bb_mutant_reads_float_as_false(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x78, 4, 1, 0, 1, 4, 0);
}

uint8_t bb_mutant_reads_float_through_slot_0x80(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x80, 4, 1, 0, 1, 4, 1);
}

uint8_t bb_mutant_reads_double_keeping_failed(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x80, 8, 0, 0, 0, 8, 1);
}

uint8_t bb_mutant_reads_double_advancing_by_4(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x80, 8, 0, 0, 1, 4, 1);
}

uint8_t bb_mutant_reads_double_as_float(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x80, 4, 1, 0, 1, 8, 1);
}

uint8_t bb_mutant_reads_bool_testing_whole_result(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x58, 1, 0, 1, 0, 1, 1);
}

uint8_t bb_mutant_reads_bool_clearing_failed(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x58, 1, 0, 0, 1, 1, 1);
}

uint8_t bb_mutant_reads_bool_advancing_by_4(uint8_t *reader, uint8_t *value)
{
    return bb_mutant_read(reader, value, 0x58, 1, 0, 0, 0, 4, 1);
}

/* Store the count slot 0x20 gives (clamped at zero when CLAMP; the unclamped one stored when STORE_RAW), compared with the third argument (whole when WHOLE). */
static uint8_t bb_mutant_counted_slot(uint8_t *object, uint64_t expected, int clamp, int store_raw, int whole)
{
    typedef int32_t (*count_method)(void *);
    int32_t count = ((count_method)bb_mutant_table_slot(object, 0x20))(object);
    if (store_raw)
        __builtin_memcpy(object + 0xa8, &count, 4);
    if (clamp && count < 0)
        count = 0;
    if (!store_raw)
        __builtin_memcpy(object + 0xa8, &count, 4);
    return whole ? (int64_t)count == (int64_t)expected : count == (int32_t)expected;
}

uint8_t bb_mutant_stores_count_testing_whole_third(uint8_t *object, void *unused, uint64_t expected)
{
    (void)unused;
    return bb_mutant_counted_slot(object, expected, 1, 0, 1);
}

uint8_t bb_mutant_stores_count_unclamped(uint8_t *object, void *unused, uint64_t expected)
{
    (void)unused;
    return bb_mutant_counted_slot(object, expected, 0, 0, 0);
}

uint8_t bb_mutant_stores_unclamped_count_testing_clamped(uint8_t *object, void *unused, uint64_t expected)
{
    (void)unused;
    return bb_mutant_counted_slot(object, expected, 1, 1, 0);
}

/* Mark the object started (when START), set it up with VALUE and run it (run first when RUN_FIRST). */
static void bb_mutant_started(uint8_t *object, int start, int32_t value, int run_first)
{
    typedef void (*set_up_method)(void *, int32_t);
    if (start)
        object[0xf0] = 1;
    if (run_first)
        bb_mutant_call_slot(object, 0x38);
    ((set_up_method)bb_mutant_table_slot(object, 0x28))(object, value);
    if (!run_first)
        bb_mutant_call_slot(object, 0x38);
}

void bb_mutant_runs_then_sets_up_with_42(uint8_t *object)
{
    bb_mutant_started(object, 1, 42, 1);
}

void bb_mutant_sets_up_with_41_and_runs(uint8_t *object)
{
    bb_mutant_started(object, 1, 41, 0);
}

void bb_mutant_sets_up_and_runs_unstarted(uint8_t *object)
{
    bb_mutant_started(object, 0, 42, 0);
}

void bb_mutant_sets_up_and_runs_then_marks_started(uint8_t *object)
{
    bb_mutant_started(object, 0, 42, 0);
    object[0xf0] = 1;
}

/* Slot 8 of the part at PART_AT of the object at 8 with ON, while it is active (always when ALWAYS). */
static void bb_mutant_switch(const uint8_t *holder, int part_at, int on, int always)
{
    typedef void (*switch_method)(void *, int);
    uint8_t *object = bb_mutant_held_at(holder, 8);
    if (!object[0xf20] && !always)
        return;
    ((switch_method)bb_mutant_table_slot(object + part_at, 8))(object + part_at, on);
}

void bb_mutant_switches_part_at_0xd30_with_0(const uint8_t *holder)
{
    bb_mutant_switch(holder, 0xd30, 0, 0);
}

void bb_mutant_switches_part_at_0xd30_with_1(const uint8_t *holder)
{
    bb_mutant_switch(holder, 0xd30, 1, 0);
}

void bb_mutant_switches_object_with_1(const uint8_t *holder)
{
    bb_mutant_switch(holder, 0, 1, 0);
}

void bb_mutant_switches_object_with_0(const uint8_t *holder)
{
    bb_mutant_switch(holder, 0, 0, 0);
}

void bb_mutant_switches_part_at_0xd30_with_1_whatever_active(const uint8_t *holder)
{
    bb_mutant_switch(holder, 0xd30, 1, 1);
}

void bb_mutant_switches_part_at_0xd30_with_0_whatever_active(const uint8_t *holder)
{
    bb_mutant_switch(holder, 0xd30, 0, 1);
}

/* Call slot FIRST, then SECOND of the object at 8 (read again unless ONCE). */
static void bb_mutant_stepped(const uint8_t *holder, int first, int second, int once)
{
    void *object = bb_mutant_held_at(holder, 8);
    bb_mutant_call_slot(object, first);
    if (!once)
        object = bb_mutant_held_at(holder, 8);
    bb_mutant_call_slot(object, second);
}

void bb_mutant_calls_slots_of_object_read_once(const uint8_t *holder)
{
    bb_mutant_stepped(holder, 0x20, 0x18, 1);
}

void bb_mutant_calls_slots_0x18_and_0x20(const uint8_t *holder)
{
    bb_mutant_stepped(holder, 0x18, 0x20, 0);
}

void bb_mutant_calls_slot_0x20_twice(const uint8_t *holder)
{
    bb_mutant_stepped(holder, 0x20, 0x20, 0);
}

/* Clear the byte at 0x1a (when CLEAR), call slot 0x30, copy the byte (before the call when EARLY); give the call's result or the byte (GIVE_BYTE). */
static uint64_t bb_mutant_resulting(uint8_t *object, uint64_t value, uint8_t *result, int clear, int early, int give_byte)
{
    typedef uint64_t (*result_method)(void *, uint64_t);
    if (clear)
        object[0x1a] = 0;
    if (early)
        *result = object[0x1a];
    uint64_t called = ((result_method)bb_mutant_table_slot(object, 0x30))(object, value);
    if (!early)
        *result = object[0x1a];
    return give_byte ? *result : called;
}

uint64_t bb_mutant_calls_slot_0x30_without_clearing(uint8_t *object, uint64_t value, uint8_t *result)
{
    return bb_mutant_resulting(object, value, result, 0, 0, 0);
}

uint64_t bb_mutant_copies_byte_0x1a_before_the_call(uint8_t *object, uint64_t value, uint8_t *result)
{
    return bb_mutant_resulting(object, value, result, 1, 1, 0);
}

uint64_t bb_mutant_calls_slot_0x30_giving_the_byte(uint8_t *object, uint64_t value, uint8_t *result)
{
    return bb_mutant_resulting(object, value, result, 1, 0, 1);
}

/* The bound method at 0x18 (adjustment at 0x20) on the object at 0x10, given the second argument (only its low byte unless WHOLE). */
static void bb_mutant_call_bool_method(const uint8_t *binding, uint64_t value, int unadjusted, int negated, int whole)
{
    typedef void (*bool_method)(void *, uint64_t);
    uint8_t *object = bb_mutant_held_at(binding, 0x10);
    uint64_t function = bb_mutant_qword_at(binding, 0x18);
    int64_t adjustment = (int64_t)bb_mutant_qword_at(binding, 0x20);
    uint8_t *target = unadjusted ? object : object + (negated ? -adjustment : adjustment);
    bool_method call = (bool_method)function;
    if (function & 1)
        call = *(const bool_method *)((const uint8_t *)bb_mutant_held_at(target, 0) + function - 1);
    call(target, whole ? value : (uint8_t)value != 0);
}

void bb_mutant_calls_bool_method_on_unadjusted_object(const uint8_t *binding, uint64_t value)
{
    bb_mutant_call_bool_method(binding, value, 1, 0, 0);
}

void bb_mutant_calls_bool_method_with_whole_second(const uint8_t *binding, uint64_t value)
{
    bb_mutant_call_bool_method(binding, value, 0, 0, 1);
}

void bb_mutant_calls_bool_method_with_negated_adjustment(const uint8_t *binding, uint64_t value)
{
    bb_mutant_call_bool_method(binding, value, 0, 1, 0);
}

/* Slot 0x18 of the stream reads SIZE bytes into BUFFER; true when it read WANT (the whole result compared when WHOLE, any nonzero when ANY). */
static uint8_t bb_mutant_stream_read(void *stream, void *buffer, uint64_t size, int32_t want, int whole, int any)
{
    typedef uint64_t (*read_method)(void *, void *, uint64_t);
    uint64_t got = ((read_method)bb_mutant_table_slot(stream, 0x18))(stream, buffer, size);
    if (any)
        return (int32_t)got != 0;
    return whole ? got == (uint64_t)(int64_t)want : (int32_t)got == want;
}

uint8_t bb_mutant_reads_1_byte_comparing_whole_result(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x10, 1, 1, 1, 0);
}

uint8_t bb_mutant_reads_2_bytes_into_0x10(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x10, 2, 2, 0, 0);
}

uint8_t bb_mutant_reads_1_byte_into_0x18(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x18, 1, 1, 0, 0);
}

uint8_t bb_mutant_reads_0x10_bytes_comparing_whole_result(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 0x10, 0x10, 1, 0);
}

uint8_t bb_mutant_reads_0x10_bytes_into_0x10_itself(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x10, 0x10, 0x10, 0, 0);
}

uint8_t bb_mutant_reads_0x10_bytes_true_when_any(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 0x10, 0x10, 0, 1);
}

/* Without the object at 0x28, ABSENT; else what slot 0x48 gives plus HEADER (zero stays zero unless ALWAYS). */
static int32_t bb_mutant_sized(const uint8_t *holder, int32_t absent, int32_t header, int always)
{
    typedef int32_t (*size_method)(void *);
    void *object = bb_mutant_held_at(holder, 0x28);
    if (!object)
        return absent;
    int32_t size = ((size_method)bb_mutant_table_slot(object, 0x48))(object);
    return size || always ? (int32_t)((uint32_t)size + (uint32_t)header) : 0;
}

int32_t bb_mutant_size_plus_4_even_when_zero(const uint8_t *holder)
{
    return bb_mutant_sized(holder, 8, 4, 1);
}

int32_t bb_mutant_size_plus_4_or_zero_without_object(const uint8_t *holder)
{
    return bb_mutant_sized(holder, 0, 4, 0);
}

int32_t bb_mutant_size_plus_8_unless_zero(const uint8_t *holder)
{
    return bb_mutant_sized(holder, 8, 8, 0);
}

/* The index of WANTED (its low byte, or the whole argument when WHOLE) in the text at 8 from START
 * (0 when FROM_ZERO) to the length at 0x14, stopping at a zero byte when STOP_AT_ZERO; counted from
 * the start when RELATIVE. */
static int32_t bb_mutant_index_of(const uint8_t *text, uint64_t wanted, uint64_t start, int whole, int from_zero, int stop_at_zero,
                                  int relative)
{
    const int8_t *bytes = bb_mutant_held_at(text, 8);
    int64_t length = (int32_t)bb_mutant_dword_at(text, 0x14), first = from_zero ? 0 : (int32_t)start;
    for (int64_t i = first; i != length; ++i) {
        if (stop_at_zero && !bytes[i])
            return -1;
        if (whole ? (uint64_t)(int64_t)bytes[i] == wanted : bytes[i] == (int8_t)wanted)
            return (int32_t)(relative ? i - first : i);
    }
    return -1;
}

int32_t bb_mutant_index_of_byte_stopping_at_zero(const uint8_t *text, uint64_t wanted, uint64_t start)
{
    return bb_mutant_index_of(text, wanted, start, 0, 0, 1, 0);
}

int32_t bb_mutant_index_of_byte_counted_from_start(const uint8_t *text, uint64_t wanted, uint64_t start)
{
    return bb_mutant_index_of(text, wanted, start, 0, 0, 0, 1);
}

int32_t bb_mutant_index_of_byte_from_zero(const uint8_t *text, uint64_t wanted, uint64_t start)
{
    return bb_mutant_index_of(text, wanted, start, 0, 1, 0, 0);
}

int32_t bb_mutant_index_of_byte_comparing_whole_second(const uint8_t *text, uint64_t wanted, uint64_t start)
{
    return bb_mutant_index_of(text, wanted, start, 1, 0, 0, 0);
}

int32_t bb_mutant_index_of_byte_from_negative_start_as_zero(const uint8_t *text, uint64_t wanted, uint64_t start)
{
    return bb_mutant_index_of(text, wanted, (int32_t)start < 0 ? 0 : start, 0, 0, 0, 0);
}


/* Batch 48: reads through chains of held records, small counters and cursors, guarded slot calls (some forwarding
 * their arguments), entries of arrays by index, power-of-two sizes. */
typedef void (*bb_mutant_value_procedure)(void *object, int32_t value);
typedef uint8_t (*bb_mutant_test_method)(void *object);
typedef void (*bb_mutant_visit_method)(void *target, void *value);

static void bb_mutant_store_byte(uint8_t *object, int at, uint8_t value)
{
    object[at] = value;
}

static void bb_mutant_store_dword(uint8_t *object, int at, uint32_t value)
{
    __builtin_memcpy(object + at, &value, 4);
}

static void bb_mutant_store_qword(uint8_t *object, int at, uint64_t value)
{
    __builtin_memcpy(object + at, &value, 8);
}

static void bb_mutant_call_value_slot(void *object, int at, int32_t value)
{
    ((bb_mutant_value_procedure)bb_mutant_table_slot(object, at))(object, value);
}

/* The record AT bytes into the owner's linked records (at 0x3b0). */
static uint8_t *bb_mutant_owner_record(const uint8_t *owner, int at)
{
    return (uint8_t *)bb_mutant_pointer_at(bb_mutant_pointer_at(owner, 0x3b0), at);
}

void bb_mutant_notifies_through_slot_0x168(const uint8_t *owner)
{
    void *object = bb_mutant_held_at(bb_mutant_owner_record(owner, 0x40), 8);
    if (object)
        bb_mutant_call_slot(object, 0x168);
}

void bb_mutant_notifies_object_of_holder_at_0x38(const uint8_t *owner)
{
    void *object = bb_mutant_held_at(bb_mutant_owner_record(owner, 0x38), 8);
    if (object)
        bb_mutant_call_slot(object, 0x160);
}

uint32_t bb_mutant_dword_indexed_from_0x20(const uint8_t *owner, uint32_t index)
{
    return bb_mutant_dword_at(bb_mutant_owner_record(owner, 0x28), 0x20 + 4 * (int)index);
}

uint32_t bb_mutant_dword_indexed_of_record_at_0x30(const uint8_t *owner, uint32_t index)
{
    return bb_mutant_dword_at(bb_mutant_owner_record(owner, 0x30), 0x24 + 4 * (int)index);
}

uint32_t bb_mutant_dword_indexed_plus_one(const uint8_t *owner, uint32_t index)
{
    return bb_mutant_dword_at(bb_mutant_owner_record(owner, 0x28), 0x24 + 4 * (int)index) + 1;
}

void bb_mutant_sets_byte_0x4f_of_indexed_record(const uint8_t *owner)
{
    bb_mutant_store_byte(bb_mutant_owner_record(owner, 0x28), 0x4f, 1);
}

void bb_mutant_sets_byte_0x50_to_0xff(const uint8_t *owner)
{
    bb_mutant_store_byte(bb_mutant_owner_record(owner, 0x28), 0x50, 0xff);
}

void bb_mutant_sets_byte_0x50_of_record_at_0x30(const uint8_t *owner)
{
    bb_mutant_store_byte(bb_mutant_owner_record(owner, 0x30), 0x50, 1);
}

uint32_t bb_mutant_byte_5_unclamped(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 8);
    return object ? object[5] : 1;
}

uint32_t bb_mutant_byte_5_at_least_1_or_0(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 8);
    if (!object)
        return 0;
    return object[5] > 1 ? object[5] : 1;
}

uint32_t bb_mutant_signed_byte_5_at_least_1(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 8);
    if (!object)
        return 1;
    int32_t count = (int8_t)object[5];
    return (uint32_t)(count > 1 ? count : 1);
}

/* The value at INDEX (signed, at 8) from VALUES_AT in the table, or the fallback at 0x48 below FIRST. */
static uint32_t bb_mutant_viewed_value(const uint8_t *view, int through_table, int values_at, int32_t first)
{
    const uint8_t *table = bb_mutant_pointer_at(view, 0);
    if (through_table)
        table = bb_mutant_pointer_at(table, 0);
    int32_t index = (int32_t)bb_mutant_dword_at(view, 8);
    if (index < first)
        return bb_mutant_dword_at(table, 0x48);
    return bb_mutant_dword_at(table, values_at + 4 * index);
}

uint32_t bb_mutant_fallback_unless_index_positive(const uint8_t *view)
{
    return bb_mutant_viewed_value(view, 1, 0x60, 1);
}

uint32_t bb_mutant_dword_indexed_from_0x5c(const uint8_t *view)
{
    return bb_mutant_viewed_value(view, 1, 0x5c, 0);
}

uint32_t bb_mutant_values_of_the_slot_itself(const uint8_t *view)
{
    return bb_mutant_viewed_value(view, 0, 0x60, 0);
}

void bb_mutant_calls_slot_0x150_then_copies(uint8_t *object)
{
    bb_mutant_call_value_slot(object, 0x150, 4);
    bb_mutant_store_dword(object, 0x178, bb_mutant_dword_at(object, 0x174));
}

void bb_mutant_copies_then_calls_slot_0x150_with_5(uint8_t *object)
{
    bb_mutant_store_dword(object, 0x178, bb_mutant_dword_at(object, 0x174));
    bb_mutant_call_value_slot(object, 0x150, 5);
}

void bb_mutant_copies_dword_0x178_to_0x174_then_calls(uint8_t *object)
{
    bb_mutant_store_dword(object, 0x174, bb_mutant_dword_at(object, 0x178));
    bb_mutant_call_value_slot(object, 0x150, 4);
}

/* The word at the cursor while it is below the end (or at it, when TO_END); the cursor moves by STEP bytes. */
static uint32_t bb_mutant_word_cursor(uint8_t *cursor, int to_end, int step, int as_signed)
{
    const uint8_t *at = bb_mutant_pointer_at(cursor, 0), *end = bb_mutant_pointer_at(cursor, 0x10);
    if (to_end ? at > end : at >= end)
        return 0;
    const uint8_t *next = at + step;
    __builtin_memcpy(cursor, &next, 8);
    uint16_t word;
    __builtin_memcpy(&word, at, 2);
    return as_signed ? (uint32_t)(int32_t)(int16_t)word : word;
}

uint32_t bb_mutant_reads_word_at_cursor_up_to_end(uint8_t *cursor)
{
    return bb_mutant_word_cursor(cursor, 1, 2, 0);
}

uint32_t bb_mutant_reads_word_moving_cursor_by_1(uint8_t *cursor)
{
    return bb_mutant_word_cursor(cursor, 0, 1, 0);
}

uint32_t bb_mutant_reads_signed_word_at_cursor(uint8_t *cursor)
{
    return bb_mutant_word_cursor(cursor, 0, 2, 1);
}

static float bb_mutant_word_float(const uint8_t *source, int at, int as_unsigned)
{
    uint16_t word;
    __builtin_memcpy(&word, source + at, 2);
    return as_unsigned ? (float)word : (float)(int16_t)word;
}

static void bb_mutant_store_float(uint8_t *object, int at, float value)
{
    __builtin_memcpy(object + at, &value, 4);
}

uint8_t *bb_mutant_stores_x_before_reading_y(uint8_t *point, void *unused, const uint8_t *source)
{
    (void)unused;
    bb_mutant_store_float(point, 0, bb_mutant_word_float(source, 0x10, 0));
    bb_mutant_store_float(point, 4, bb_mutant_word_float(source, 0x12, 0));
    return point;
}

/* Both words read first, as unsigned when AS_UNSIGNED, stored swapped when SWAP. */
static uint8_t *bb_mutant_word_point(uint8_t *point, const uint8_t *source, int as_unsigned, int swap)
{
    float x = bb_mutant_word_float(source, 0x10, as_unsigned), y = bb_mutant_word_float(source, 0x12, as_unsigned);
    bb_mutant_store_float(point, 0, swap ? y : x);
    bb_mutant_store_float(point, 4, swap ? x : y);
    return point;
}

uint8_t *bb_mutant_stores_floats_of_unsigned_words(uint8_t *point, void *unused, const uint8_t *source)
{
    (void)unused;
    return bb_mutant_word_point(point, source, 1, 0);
}

uint8_t *bb_mutant_stores_floats_swapped(uint8_t *point, void *unused, const uint8_t *source)
{
    (void)unused;
    return bb_mutant_word_point(point, source, 0, 1);
}

/* The smallest power of two from SMALLEST at least WANTED (above it when ABOVE), times ENTRY_SIZE. */
static int32_t bb_mutant_power(uint32_t smallest, int32_t wanted, uint32_t entry_size, int above)
{
    uint32_t size = smallest;
    while (above ? (int32_t)size <= wanted : (int32_t)size < wanted)
        size += size;
    return (int32_t)(size * entry_size);
}

static int32_t bb_mutant_twice(int32_t value)
{
    return (int32_t)((uint32_t)value + (uint32_t)value);
}

int32_t bb_mutant_power_from_4_twice_times_0x10(int32_t value)
{
    return bb_mutant_power(4, bb_mutant_twice(value), 0x10, 0);
}

int32_t bb_mutant_power_from_8_above_twice_times_0x10(int32_t value)
{
    return bb_mutant_power(8, bb_mutant_twice(value), 0x10, 1);
}

int32_t bb_mutant_power_from_8_twice_times_0x18(int32_t value)
{
    return bb_mutant_power(8, bb_mutant_twice(value), 0x18, 0);
}

int32_t bb_mutant_power_from_8_twice_times_0x10(int32_t value)
{
    return bb_mutant_power(8, bb_mutant_twice(value), 0x10, 0);
}

int32_t bb_mutant_power_from_8_above_twice_times_0x18(int32_t value)
{
    return bb_mutant_power(8, bb_mutant_twice(value), 0x18, 1);
}

int32_t bb_mutant_power_from_8_once_times_0x18(int32_t value)
{
    return bb_mutant_power(8, value, 0x18, 0);
}

int32_t bb_mutant_power_from_8_once_times_0x20(int32_t value)
{
    return bb_mutant_power(8, value, 0x20, 0);
}

int32_t bb_mutant_power_from_4_above_once_times_0x20(int32_t value)
{
    return bb_mutant_power(4, value, 0x20, 1);
}

int32_t bb_mutant_power_from_4_twice_times_0x20(int32_t value)
{
    return bb_mutant_power(4, bb_mutant_twice(value), 0x20, 0);
}

/* Counts a tick; past LAST it restarts the ticks (when RESTART) and counts the total (when TOTAL) and a lap. */
static void bb_mutant_tick(uint8_t *counter, int32_t last, int restart, int total)
{
    int32_t ticks = (int32_t)bb_mutant_dword_at(counter, 4);
    bb_mutant_store_dword(counter, 4, (uint32_t)ticks + 1);
    if (ticks < last)
        return;
    if (restart)
        bb_mutant_store_dword(counter, 4, 0);
    if (total)
        bb_mutant_store_qword(counter, 0x10, bb_mutant_qword_at(counter, 0x10) + 1);
    bb_mutant_store_dword(counter, 0, bb_mutant_dword_at(counter, 0) + 1);
}

void bb_mutant_counts_ticks_to_9(uint8_t *counter)
{
    bb_mutant_tick(counter, 8, 1, 1);
}

void bb_mutant_counts_ticks_without_restarting(uint8_t *counter)
{
    bb_mutant_tick(counter, 7, 0, 1);
}

void bb_mutant_counts_ticks_without_total(uint8_t *counter)
{
    bb_mutant_tick(counter, 7, 1, 0);
}

/* What bool slot AT of the object at 0x90 gives (negated when NEGATE), or WITHOUT. */
static uint8_t bb_mutant_tested(const uint8_t *holder, int at, uint8_t without, int negate)
{
    void *object = bb_mutant_held_at(holder, 0x90);
    if (!object)
        return without;
    uint8_t result = ((bb_mutant_test_method)bb_mutant_table_slot(object, at))(object) & 1;
    return negate ? !result : result;
}

uint8_t bb_mutant_result_of_bool_slot_0x48_at_0x90(const uint8_t *holder)
{
    return bb_mutant_tested(holder, 0x48, 0, 0);
}

uint8_t bb_mutant_result_of_bool_slot_0x40_or_true(const uint8_t *holder)
{
    return bb_mutant_tested(holder, 0x40, 1, 0);
}

uint8_t bb_mutant_negated_bool_slot_0x40_at_0x90(const uint8_t *holder)
{
    return bb_mutant_tested(holder, 0x40, 0, 1);
}

/* The slot's whole result tested instead of its low byte. */
uint8_t bb_mutant_result_of_whole_slot_0x40_at_0x90(const uint8_t *holder)
{
    void *object = bb_mutant_held_at(holder, 0x90);
    return object && ((bb_mutant_read_method)bb_mutant_table_slot(object, 0x40))(object) != 0;
}

/* Marks the record at 0 (the second identifier too when BOTH, the byte with MARK), giving RESULT. */
static int32_t bb_mutant_mark(const uint8_t *holder, int both, uint8_t mark, int32_t result)
{
    uint8_t *record = (uint8_t *)bb_mutant_pointer_at(holder, 0);
    if (record) {
        bb_mutant_store_dword(record, 0, 0xffffffffu);
        if (both)
            bb_mutant_store_dword(record, 0x10, 0xffffffffu);
        bb_mutant_store_byte(record, 0x14, mark);
    }
    return result;
}

int32_t bb_mutant_marks_record_first_only(const uint8_t *holder)
{
    return bb_mutant_mark(holder, 0, 1, 0);
}

int32_t bb_mutant_marks_record_with_zero_byte(const uint8_t *holder)
{
    return bb_mutant_mark(holder, 1, 0, 0);
}

int32_t bb_mutant_marks_record_giving_one(const uint8_t *holder)
{
    return bb_mutant_mark(holder, 1, 1, 1);
}

static float bb_mutant_float_at(const uint8_t *object, int at)
{
    float value;
    __builtin_memcpy(&value, object + at, 4);
    return value;
}

int32_t bb_mutant_value_as_int_rounding_floats(const uint8_t *tagged)
{
    int32_t kind = (int32_t)bb_mutant_dword_at(tagged, 0x10);
    if (kind == 2)
        return (int32_t)bb_mutant_dword_at(tagged, 8);
    if (kind == 1)
        return (int32_t)__builtin_rintf(bb_mutant_float_at(tagged, 8));
    return 0;
}

int32_t bb_mutant_value_as_int_float_bits(const uint8_t *tagged)
{
    int32_t kind = (int32_t)bb_mutant_dword_at(tagged, 0x10);
    return kind == 1 || kind == 2 ? (int32_t)bb_mutant_dword_at(tagged, 8) : 0;
}

int32_t bb_mutant_value_as_int_kinds_swapped(const uint8_t *tagged)
{
    int32_t kind = (int32_t)bb_mutant_dword_at(tagged, 0x10);
    if (kind == 1)
        return (int32_t)bb_mutant_dword_at(tagged, 8);
    if (kind == 2)
        return (int32_t)bb_mutant_float_at(tagged, 8);
    return 0;
}

/* The space below the end (less the footer when FOOTER) after the cursor, rounded up (down when DOWN, not at all
 * when not ALIGN) to the alignment. */
static uint64_t bb_mutant_space(const uint8_t *buffer, uint64_t alignment, int footer, int align, int down)
{
    uint64_t cursor = bb_mutant_qword_at(buffer, 0x10);
    if (align)
        cursor = down ? cursor & (0 - alignment) : (cursor + alignment - 1) & (0 - alignment);
    return bb_mutant_qword_at(buffer, 8) - (footer ? 4 : 0) - cursor;
}

uint64_t bb_mutant_space_below_end_without_footer(const uint8_t *buffer, uint64_t alignment)
{
    return bb_mutant_space(buffer, alignment, 0, 1, 0);
}

uint64_t bb_mutant_space_below_end_cursor_rounded_down(const uint8_t *buffer, uint64_t alignment)
{
    return bb_mutant_space(buffer, alignment, 1, 1, 1);
}

uint64_t bb_mutant_space_below_end_unaligned(const uint8_t *buffer, uint64_t alignment)
{
    return bb_mutant_space(buffer, alignment, 1, 0, 0);
}

/* Advances the offset at 0xc by SIZE, restarting past the limit at 8 (at it when AT_LIMIT, never without RESTART);
 * nothing without data unless ANY_DATA. */
static void bb_mutant_ring(uint8_t *ring, const void *data, uint32_t size, int at_limit, int restart, int any_data)
{
    if (!data && !any_data)
        return;
    uint32_t offset = bb_mutant_dword_at(ring, 0xc), limit = bb_mutant_dword_at(ring, 8);
    int past = at_limit ? offset + size >= limit : offset + size > limit;
    bb_mutant_store_dword(ring, 0xc, (restart && past ? 0 : offset) + size);
}

void bb_mutant_advances_offset_restarting_at_limit(uint8_t *ring, const void *data, uint32_t size)
{
    bb_mutant_ring(ring, data, size, 1, 1, 0);
}

void bb_mutant_advances_offset_never_restarting(uint8_t *ring, const void *data, uint32_t size)
{
    bb_mutant_ring(ring, data, size, 0, 0, 0);
}

void bb_mutant_advances_offset_without_data(uint8_t *ring, const void *data, uint32_t size)
{
    bb_mutant_ring(ring, data, size, 0, 1, 1);
}

void bb_mutant_advances_offset_comparing_signed(uint8_t *ring, const void *data, uint32_t size)
{
    if (!data)
        return;
    int32_t offset = (int32_t)bb_mutant_dword_at(ring, 0xc), limit = (int32_t)bb_mutant_dword_at(ring, 8);
    int32_t end = (int32_t)((uint32_t)offset + size);
    bb_mutant_store_dword(ring, 0xc, (uint32_t)(end > limit ? 0 : offset) + size);
}

/* Empties the string with text: the text goes back to the buffer (to null when NULL_TEXT), terminated when
 * TERMINATE, the length cleared unless KEEP_LENGTH. */
static void bb_mutant_clear_string(uint8_t *string, int null_text, int terminate, int keep_length)
{
    if (!bb_mutant_pointer_at(string, 0x10))
        return;
    uint8_t *buffer = (uint8_t *)bb_mutant_pointer_at(string, 8);
    uint8_t *text = null_text ? 0 : buffer;
    __builtin_memcpy(string + 0x10, &text, 8);
    if (terminate)
        *buffer = 0;
    if (!keep_length)
        bb_mutant_store_qword(string, 0, 0);
}

void bb_mutant_clears_string_keeping_length(uint8_t *string)
{
    bb_mutant_clear_string(string, 0, 1, 1);
}

void bb_mutant_clears_string_unterminated(uint8_t *string)
{
    bb_mutant_clear_string(string, 0, 0, 0);
}

void bb_mutant_clears_string_text_to_null(uint8_t *string)
{
    bb_mutant_clear_string(string, 1, 1, 0);
}

/* The entry of ENTRY_SIZE bytes at INDEX from the base plus the record's offset (unsigned when UNSIGNED), or null
 * for no entry (for any negative index when NEGATIVE). */
static const uint8_t *bb_mutant_offset_entry(const uint8_t *base, const uint8_t *record, int32_t index, int entry_size,
                                             int as_unsigned, int negative)
{
    if (negative ? index < 0 : index == -1)
        return 0;
    uint32_t offset = bb_mutant_dword_at(record, 0x54);
    int64_t moved = as_unsigned ? (int64_t)offset : (int64_t)(int32_t)offset;
    return bb_mutant_pointer_at(base, 0) + moved + (int64_t)entry_size * index;
}

const uint8_t *bb_mutant_entry_from_unsigned_offset_0x54(const uint8_t *base, const uint8_t *record, int32_t index)
{
    return bb_mutant_offset_entry(base, record, index, 20, 1, 0);
}

const uint8_t *bb_mutant_24_byte_entry_from_offset_0x54(const uint8_t *base, const uint8_t *record, int32_t index)
{
    return bb_mutant_offset_entry(base, record, index, 24, 0, 0);
}

const uint8_t *bb_mutant_entry_null_for_negative_index(const uint8_t *base, const uint8_t *record, int32_t index)
{
    return bb_mutant_offset_entry(base, record, index, 20, 0, 1);
}

int32_t bb_mutant_four_when_float_ordered_nonzero(const uint8_t *object)
{
    float value = bb_mutant_float_at(object, 8);
    return value < 0.0f || value > 0.0f ? 4 : 0;
}

int32_t bb_mutant_four_when_float_bits_nonzero(const uint8_t *object)
{
    return bb_mutant_dword_at(object, 8) ? 4 : 0;
}

int32_t bb_mutant_one_when_float_nonzero(const uint8_t *object)
{
    return bb_mutant_float_at(object, 8) == 0.0f ? 0 : 1;
}

void bb_mutant_calls_slot_0x28_of_object_with_5(uint8_t *owner)
{
    bb_mutant_call_value_slot(owner, 0x28, 5);
}

void bb_mutant_calls_part_slot_0x28_with_4(uint8_t *owner)
{
    bb_mutant_call_value_slot(owner + 0xc8, 0x28, 4);
}

void bb_mutant_calls_part_slot_0x20_with_5(uint8_t *owner)
{
    bb_mutant_call_value_slot(owner + 0xc8, 0x20, 5);
}

uint64_t bb_mutant_qword_0x60_or_0x58_by_flag(const uint8_t *pair)
{
    return *bb_mutant_pointer_at(pair, 0x18) ? bb_mutant_qword_at(pair, 0x60) : bb_mutant_qword_at(pair, 0x58);
}

uint64_t bb_mutant_qword_0x58_unless_flag_pointer_null(const uint8_t *pair)
{
    return bb_mutant_pointer_at(pair, 0x18) ? bb_mutant_qword_at(pair, 0x58) : bb_mutant_qword_at(pair, 0x60);
}

uint64_t bb_mutant_qword_0x50_or_0x60_by_flag(const uint8_t *pair)
{
    return *bb_mutant_pointer_at(pair, 0x18) ? bb_mutant_qword_at(pair, 0x50) : bb_mutant_qword_at(pair, 0x60);
}

/* Drops a reference of the object (when COUNT) and releases it through slot AT when the count was at most
 * LAST_COUNT before. */
static void bb_mutant_release(uint8_t *object, int at, int32_t last_count, int count)
{
    int32_t references = (int32_t)bb_mutant_dword_at(object, 8);
    if (count)
        bb_mutant_store_dword(object, 8, (uint32_t)references - 1);
    if (references <= last_count)
        bb_mutant_call_slot(object, at);
}

/* The original releases only when the count reaches zero. */
static void bb_mutant_release_at_zero(uint8_t *object, int at, int count)
{
    int32_t references = (int32_t)bb_mutant_dword_at(object, 8);
    if (count)
        bb_mutant_store_dword(object, 8, (uint32_t)references - 1);
    if (references == 1)
        bb_mutant_call_slot(object, at);
}

void bb_mutant_releases_part_when_count_was_1_or_less(uint8_t *owner)
{
    bb_mutant_release(owner + 8, 0x20, 1, 1);
}

void bb_mutant_releases_part_without_counting(uint8_t *owner)
{
    bb_mutant_release_at_zero(owner + 8, 0x20, 0);
}

void bb_mutant_releases_part_through_slot_0x18(uint8_t *owner)
{
    bb_mutant_release_at_zero(owner + 8, 0x18, 1);
}

/* Sets the flags at 0xff (and 0x100 when BOTH) for modes FIRST to LAST. */
static void bb_mutant_mode_flags(uint8_t *object, uint32_t first, uint32_t last, int both)
{
    uint32_t mode = bb_mutant_dword_at(object, 0xd0);
    if (mode < first || mode > last)
        return;
    bb_mutant_store_byte(object, 0xff, 1);
    if (both)
        bb_mutant_store_byte(object, 0x100, 1);
}

void bb_mutant_sets_flags_for_mode_0_to_3(uint8_t *object)
{
    bb_mutant_mode_flags(object, 0, 3, 1);
}

void bb_mutant_sets_first_flag_for_mode_1_to_3(uint8_t *object)
{
    bb_mutant_mode_flags(object, 1, 3, 0);
}

void bb_mutant_sets_flags_for_mode_1_to_2(uint8_t *object)
{
    bb_mutant_mode_flags(object, 1, 2, 1);
}

void bb_mutant_releases_second_when_count_was_below_1(void *unused, uint8_t *object)
{
    (void)unused;
    bb_mutant_release(object, 0, 0, 1);
}

void bb_mutant_releases_second_without_counting(void *unused, uint8_t *object)
{
    (void)unused;
    bb_mutant_release(object, 0, 1, 0);
}

void bb_mutant_releases_second_through_slot_8(void *unused, uint8_t *object)
{
    (void)unused;
    bb_mutant_release(object, 8, 1, 1);
}

void bb_mutant_copies_qword_0x38_without_marking(uint8_t *copy)
{
    bb_mutant_store_qword(copy, 0xb8, bb_mutant_qword_at(bb_mutant_pointer_at(copy, 0x50), 0x38));
}

void bb_mutant_copies_qword_0x30_of_object_at_0x50(uint8_t *copy)
{
    bb_mutant_store_qword(copy, 0xb8, bb_mutant_qword_at(bb_mutant_pointer_at(copy, 0x50), 0x30));
    bb_mutant_store_byte(copy, 0xa9, 1);
}

void bb_mutant_copies_qword_0x38_to_0xb0(uint8_t *copy)
{
    bb_mutant_store_qword(copy, 0xb0, bb_mutant_qword_at(bb_mutant_pointer_at(copy, 0x50), 0x38));
    bb_mutant_store_byte(copy, 0xa9, 1);
}

/* The byte AT of the object at 0x88 of the inner holder (signed when AS_SIGNED), or WITHOUT. */
static int32_t bb_mutant_inner_byte(const uint8_t *holder, int at, int as_signed, int32_t without)
{
    const uint8_t *object = bb_mutant_pointer_at(bb_mutant_pointer_at(holder, 8), 0x88);
    if (!object)
        return without;
    return as_signed ? (int8_t)object[at] : object[at];
}

int32_t bb_mutant_signed_byte_0x1a_of_inner_object(const uint8_t *holder)
{
    return bb_mutant_inner_byte(holder, 0x1a, 1, 0);
}

int32_t bb_mutant_byte_0x1b_of_inner_object(const uint8_t *holder)
{
    return bb_mutant_inner_byte(holder, 0x1b, 0, 0);
}

int32_t bb_mutant_byte_0x1a_of_inner_object_or_one(const uint8_t *holder)
{
    return bb_mutant_inner_byte(holder, 0x1a, 0, 1);
}

int32_t bb_mutant_bytes_plus_bits_rounded_by_shift(const uint8_t *extent)
{
    int32_t rounded = (int32_t)(bb_mutant_dword_at(extent, 4) + 7);
    return (int32_t)(bb_mutant_dword_at(extent, 0) + (uint32_t)(rounded >> 3));
}

int32_t bb_mutant_bytes_plus_unsigned_bits_in_bytes(const uint8_t *extent)
{
    return (int32_t)(bb_mutant_dword_at(extent, 0) + (bb_mutant_dword_at(extent, 4) + 7) / 8);
}

int32_t bb_mutant_bytes_plus_bits_rounded_down(const uint8_t *extent)
{
    return (int32_t)(bb_mutant_dword_at(extent, 0) + (uint32_t)((int32_t)bb_mutant_dword_at(extent, 4) / 8));
}

/* Slot AT of the held object at 0x10 with the arguments (the second and third swapped when SWAP), or WITHOUT. */
static uint64_t bb_mutant_forward_at_0x10(const uint8_t *holder, int at, uint64_t without, int swap, uint64_t second,
                                          uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = bb_mutant_held_at(holder, 0x10);
    if (!object)
        return without;
    bb_mutant_forwarded slot = (bb_mutant_forwarded)bb_mutant_table_slot(object, at);
    return swap ? slot(object, third, second, fourth, fifth, sixth) : slot(object, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x50_at_0x10(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth,
                                                 uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x50, 0, 0, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x58_with_second_and_third_swapped(const uint8_t *holder, uint64_t second, uint64_t third,
                                                                       uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x58, 0, 1, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x58_or_one(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x58, 1, 0, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x58_at_0x10(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth,
                                                 uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x58, 0, 0, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x50_with_second_and_third_swapped(const uint8_t *holder, uint64_t second, uint64_t third,
                                                                       uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x50, 0, 1, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x50_or_one(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x50, 1, 0, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x40_at_0x10(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth,
                                                 uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x40, 0, 0, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x48_with_second_and_third_swapped(const uint8_t *holder, uint64_t second, uint64_t third,
                                                                       uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x48, 0, 1, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x48_or_one(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth,
                                                uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_at_0x10(holder, 0x48, 1, 0, second, third, fourth, fifth, sixth);
}

void bb_mutant_stores_byte_0xb0_ignoring_lock(void *unused, uint8_t *object, uint64_t value)
{
    (void)unused;
    if (object)
        bb_mutant_store_byte(object, 0xb0, (uint8_t)value);
}

void bb_mutant_stores_dword_0xb0_unless_locked(void *unused, uint8_t *object, uint64_t value)
{
    (void)unused;
    if (object && !object[0xc5])
        bb_mutant_store_dword(object, 0xb0, (uint32_t)value);
}

void bb_mutant_stores_byte_0xb0_unless_byte_0xc4(void *unused, uint8_t *object, uint64_t value)
{
    (void)unused;
    if (object && !object[0xc4])
        bb_mutant_store_byte(object, 0xb0, (uint8_t)value);
}

/* The address of entry INDEX (plus STEP entries) of ENTRY_SIZE bytes in the array at 8. */
static uint8_t *bb_mutant_vector_entry(const uint8_t *array, int32_t index, int step, int entry_size)
{
    return (uint8_t *)bb_mutant_pointer_at(array, 8) + (int64_t)entry_size * ((int64_t)index + step);
}

void bb_mutant_stores_vector_in_next_entry(const uint8_t *array, void *unused, int32_t index, const uint8_t *value)
{
    (void)unused;
    __builtin_memcpy(bb_mutant_vector_entry(array, index, 1, 16), value, 16);
}

void bb_mutant_stores_low_half_of_vector(const uint8_t *array, void *unused, int32_t index, const uint8_t *value)
{
    (void)unused;
    __builtin_memcpy(bb_mutant_vector_entry(array, index, 0, 16), value, 8);
}

void bb_mutant_stores_vector_in_32_byte_entry(const uint8_t *array, void *unused, int32_t index, const uint8_t *value)
{
    (void)unused;
    __builtin_memcpy(bb_mutant_vector_entry(array, index, 0, 32), value, 16);
}

static bb_mutant_vector4 bb_mutant_load_vector(const uint8_t *at, int bytes)
{
    bb_mutant_vector4 vector = {0, 0, 0, 0};
    __builtin_memcpy(&vector, at, (unsigned)bytes);
    return vector;
}

bb_mutant_vector4 bb_mutant_vector_of_next_entry(const uint8_t *array, void *unused, int32_t index)
{
    (void)unused;
    return bb_mutant_load_vector(bb_mutant_vector_entry(array, index, 1, 16), 16);
}

bb_mutant_vector4 bb_mutant_vector_of_32_byte_entry(const uint8_t *array, void *unused, int32_t index)
{
    (void)unused;
    return bb_mutant_load_vector(bb_mutant_vector_entry(array, index, 0, 32), 16);
}

bb_mutant_vector4 bb_mutant_vector_of_entry_low_half(const uint8_t *array, void *unused, int32_t index)
{
    (void)unused;
    return bb_mutant_load_vector(bb_mutant_vector_entry(array, index, 0, 16), 8);
}

uint8_t *bb_mutant_address_of_0x10_when_state_2(uint8_t *object)
{
    return bb_mutant_dword_at(object, 0x18) == 2 ? object + 0x10 : 0;
}

uint8_t *bb_mutant_address_of_0x10_when_state_0_to_3(uint8_t *object)
{
    return bb_mutant_dword_at(object, 0x18) <= 3 ? object + 0x10 : 0;
}

uint8_t *bb_mutant_address_of_0x18_when_state_2_or_3(uint8_t *object)
{
    return (bb_mutant_dword_at(object, 0x18) & ~1u) == 2 ? object + 0x18 : 0;
}

enum { bb_mutant_visit_address_of_8, bb_mutant_visit_qword_at_8, bb_mutant_visit_first };

/* Slot AT of the visitor's target (at 0x38) with what VALUE names of the visited object. */
static void bb_mutant_visit(uint8_t *visited, const uint8_t *visitor, int at, int value)
{
    void *target = bb_mutant_held_at(visitor, 0x38);
    void *passed = value == bb_mutant_visit_address_of_8 ? visited + 8
                   : value == bb_mutant_visit_qword_at_8 ? bb_mutant_held_at(visited, 8) : visited;
    ((bb_mutant_visit_method)bb_mutant_table_slot(target, at))(target, passed);
}

void bb_mutant_visits_slot_0x40_with_qword_at_8(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x40, bb_mutant_visit_qword_at_8);
}

void bb_mutant_visits_slot_0x40_with_first(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x40, bb_mutant_visit_first);
}

void bb_mutant_visits_slot_0x48_with_address_of_8(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x48, bb_mutant_visit_address_of_8);
}

void bb_mutant_visits_slot_0x58_with_address_of_8(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x58, bb_mutant_visit_address_of_8);
}

void bb_mutant_visits_slot_0x58_with_first(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x58, bb_mutant_visit_first);
}

void bb_mutant_visits_slot_0x50_with_qword_at_8(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x50, bb_mutant_visit_qword_at_8);
}

void bb_mutant_visits_slot_0x20_with_address_of_8(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x20, bb_mutant_visit_address_of_8);
}

void bb_mutant_visits_slot_0x20_with_first(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x20, bb_mutant_visit_first);
}

void bb_mutant_visits_slot_0x28_with_qword_at_8(uint8_t *visited, const uint8_t *visitor)
{
    bb_mutant_visit(visited, visitor, 0x28, bb_mutant_visit_qword_at_8);
}

/* The entry INDEX (unsigned when AS_UNSIGNED) of ENTRY_SIZE bytes in the array AT bytes into the object at 8. */
static const uint8_t *bb_mutant_large_entry(const uint8_t *holder, int64_t index, int entry_size, int at)
{
    return bb_mutant_pointer_at(bb_mutant_pointer_at(holder, 8), at) + entry_size * index;
}

const uint8_t *bb_mutant_address_of_0x80_byte_entry(const uint8_t *holder, int32_t index)
{
    return bb_mutant_large_entry(holder, index, 0x80, 0x20);
}

const uint8_t *bb_mutant_address_of_0x90_byte_entry_unsigned_index(const uint8_t *holder, uint32_t index)
{
    return bb_mutant_large_entry(holder, index, 0x90, 0x20);
}

const uint8_t *bb_mutant_address_of_0x90_byte_entry_at_0x28(const uint8_t *holder, int32_t index)
{
    return bb_mutant_large_entry(holder, index, 0x90, 0x28);
}

void bb_mutant_copies_qword_0x98_to_0x308(uint8_t *target, const uint8_t *source)
{
    if (source)
        bb_mutant_store_qword(target, 0x308, bb_mutant_qword_at(source, 0x98));
}

void bb_mutant_copies_qword_0x90_to_0x310(uint8_t *target, const uint8_t *source)
{
    if (source)
        bb_mutant_store_qword(target, 0x310, bb_mutant_qword_at(source, 0x90));
}


/* Batch 49: guarded and adjusted slot calls (some forwarding their arguments), entries of arrays by index, inline
 * strings, byte and bit tests, streams that read a fixed size, small stores and copies. */

/* Forward to slot AT of the object held at HOLDER_AT, when there is one; SWAP exchanges the second and third. */
static void bb_mutant_forward_held(const uint8_t *holder, int holder_at, int at, int swap, uint64_t second, uint64_t third,
                                   uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = bb_mutant_held_at(holder, holder_at);
    if (!object)
        return;
    bb_mutant_forwarded slot = (bb_mutant_forwarded)bb_mutant_table_slot(object, at);
    if (swap)
        slot(object, third, second, fourth, fifth, sixth);
    else
        slot(object, second, third, fourth, fifth, sixth);
}

void bb_mutant_forwards_held_at_8_to_slot_0x30(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    bb_mutant_forward_held(holder, 0x8, 0x30, 0, second, third, fourth, fifth, sixth);
}

void bb_mutant_forwards_held_at_8_to_slot_0x28_swapped(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    bb_mutant_forward_held(holder, 0x8, 0x28, 1, second, third, fourth, fifth, sixth);
}

void bb_mutant_forwards_held_at_8_to_slot_0x20(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    bb_mutant_forward_held(holder, 0x8, 0x20, 0, second, third, fourth, fifth, sixth);
}

void bb_mutant_forwards_held_at_8_to_slot_0x18_swapped(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    bb_mutant_forward_held(holder, 0x8, 0x18, 1, second, third, fourth, fifth, sixth);
}

void bb_mutant_forwards_held_at_0_to_slot_0x40(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    bb_mutant_forward_held(holder, 0x0, 0x40, 0, second, third, fourth, fifth, sixth);
}

void bb_mutant_forwards_held_at_0_to_slot_0x38_swapped(const uint8_t *holder, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    bb_mutant_forward_held(holder, 0x0, 0x38, 1, second, third, fourth, fifth, sixth);
}

uint32_t bb_mutant_count_of_16_byte_entries(const uint8_t *range)
{
    return (uint32_t)((bb_mutant_qword_at(range, 0x18) - bb_mutant_qword_at(range, 0x10)) / 16);
}

uint32_t bb_mutant_count_of_24_byte_entries_reversed(const uint8_t *range)
{
    return (uint32_t)((int64_t)(bb_mutant_qword_at(range, 0x10) - bb_mutant_qword_at(range, 0x18)) / 24);
}

uint32_t bb_mutant_count_of_24_byte_entries_plus_one(const uint8_t *range)
{
    return (uint32_t)((int64_t)(bb_mutant_qword_at(range, 0x18) - bb_mutant_qword_at(range, 0x10)) / 24) + 1;
}

/* Narrows the byte difference to 32 bits before dividing. */
uint32_t bb_mutant_count_of_24_byte_entries_narrowed_first(const uint8_t *range)
{
    return (uint32_t)((int32_t)(bb_mutant_qword_at(range, 0x18) - bb_mutant_qword_at(range, 0x10)) / 24);
}

/* The first qword of entry INDEX (SIZE bytes each) of the array at 8, plus PLUS. */
static uint64_t bb_mutant_entry_data(const uint8_t *array, uint32_t index, int size, int plus)
{
    return bb_mutant_qword_at(bb_mutant_pointer_at(array, 8), size * (int)index) + plus;
}

uint64_t bb_mutant_pointer_at_32_byte_entry_plus_8(const uint8_t *array, uint32_t index)
{
    return bb_mutant_entry_data(array, index, 0x20, 8);
}

uint64_t bb_mutant_pointer_at_40_byte_entry(const uint8_t *array, uint32_t index)
{
    return bb_mutant_entry_data(array, index, 0x28, 0);
}

uint64_t bb_mutant_pointer_at_40_byte_entry_plus_16(const uint8_t *array, uint32_t index)
{
    return bb_mutant_entry_data(array, index, 0x28, 0x10);
}

int32_t *bb_mutant_stores_3_when_third_nonzero(int32_t *out, void *unused, int32_t mode)
{
    (void)unused;
    *out = mode ? 3 : 1;
    return out;
}

int32_t *bb_mutant_stores_2_when_third_is_1(int32_t *out, void *unused, int32_t mode)
{
    (void)unused;
    *out = mode == 1 ? 2 : 1;
    return out;
}

int32_t *bb_mutant_stores_3_when_whole_third_is_1(int32_t *out, void *unused, uint64_t mode)
{
    (void)unused;
    *out = mode == 1 ? 3 : 1;
    return out;
}

uint8_t bb_mutant_bit_5_of_byte_8(const uint8_t *object)
{
    return (object[8] >> 5) & 1;
}

uint8_t bb_mutant_bits_5_and_6_of_byte_8(const uint8_t *object)
{
    return (object[8] & 0x60) == 0x60;
}

uint8_t bb_mutant_bit_4_or_5_of_byte_8(const uint8_t *object)
{
    return (object[8] & 0x30) != 0;
}

/* Clear the character at the count (at most capacity - LESS), when the capacity is positive (or, when
 * SKIP_NEGATIVE, unless the count is negative); BYTE writes one byte. */
static uint8_t *bb_mutant_cut_wide_text(uint8_t *text, int32_t count, int32_t less, int skip_negative, int byte)
{
    int32_t capacity = (int32_t)bb_mutant_dword_at(text, 0x10);
    if (capacity <= 0 || (skip_negative && count < 0))
        return text;
    int32_t end = capacity - less;
    if (end > count)
        end = count;
    uint8_t *characters = (uint8_t *)bb_mutant_pointer_at(text, 8);
    characters[2 * (int64_t)end] = 0;
    if (!byte)
        characters[2 * (int64_t)end + 1] = 0;
    return text;
}

uint8_t *bb_mutant_terminates_wide_text_at_capacity(uint8_t *text, int32_t count)
{
    return bb_mutant_cut_wide_text(text, count, 0, 0, 0);
}

uint8_t *bb_mutant_terminates_wide_text_unless_negative(uint8_t *text, int32_t count)
{
    return bb_mutant_cut_wide_text(text, count, 1, 1, 0);
}

uint8_t *bb_mutant_terminates_wide_text_with_byte(uint8_t *text, int32_t count)
{
    return bb_mutant_cut_wide_text(text, count, 1, 0, 1);
}

/* Store the dword at AT of entry INDEX (SIZE bytes each, from 0x30) of the table at 8 of the holder;
 * without a table zero, unless KEEP. */
static uint32_t *bb_mutant_held_table_entry(uint32_t *out, const uint8_t *holder, uint32_t index, int size, int at, int keep)
{
    const uint8_t *table = bb_mutant_pointer_at(holder, 8);
    if (!keep)
        *out = 0;
    if (table)
        *out = bb_mutant_dword_at(table, 0x30 + size * (int)index + at);
    return out;
}

uint32_t *bb_mutant_dword_0x8_of_16_byte_entry(uint32_t *out, const uint8_t *holder, uint32_t index)
{
    return bb_mutant_held_table_entry(out, holder, index, 0x10, 0x8, 0);
}

uint32_t *bb_mutant_dword_0xc_of_8_byte_entry(uint32_t *out, const uint8_t *holder, uint32_t index)
{
    return bb_mutant_held_table_entry(out, holder, index, 0x8, 0xc, 0);
}

uint32_t *bb_mutant_dword_0xc_of_entry_unset_without_table(uint32_t *out, const uint8_t *holder, uint32_t index)
{
    return bb_mutant_held_table_entry(out, holder, index, 0x10, 0xc, 1);
}

uint8_t bb_mutant_idle_comparing_pending_signed(const uint8_t *state)
{
    return (int32_t)bb_mutant_dword_at(state, 0x1c0) <= 1 && !bb_mutant_qword_at(state, 0x40) && !bb_mutant_qword_at(state, 0x10);
}

uint8_t bb_mutant_idle_ignoring_second(const uint8_t *state)
{
    return bb_mutant_dword_at(state, 0x1c0) <= 1 && !bb_mutant_qword_at(state, 0x10);
}

uint8_t bb_mutant_idle_testing_low_half_of_first(const uint8_t *state)
{
    return bb_mutant_dword_at(state, 0x1c0) <= 1 && !bb_mutant_qword_at(state, 0x40) && !bb_mutant_dword_at(state, 0x10);
}

uint8_t bb_mutant_reads_8_bytes_comparing_whole_result(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 8, 8, 1, 0);
}

uint8_t bb_mutant_reads_8_bytes_into_0x10_itself(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x10, 8, 8, 0, 0);
}

uint8_t bb_mutant_reads_4_bytes_comparing_whole_result(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 4, 4, 1, 0);
}

uint8_t bb_mutant_reads_4_bytes_into_0x10_itself(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x10, 4, 4, 0, 0);
}

uint8_t bb_mutant_reads_3_bytes_comparing_whole_result(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 3, 3, 1, 0);
}

uint8_t bb_mutant_reads_3_bytes_into_0x10_itself(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x10, 3, 3, 0, 0);
}

uint8_t bb_mutant_reads_2_bytes_comparing_whole_result(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 2, 2, 1, 0);
}

uint8_t bb_mutant_reads_2_bytes_into_0x10_itself(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, target + 0x10, 2, 2, 0, 0);
}

uint8_t bb_mutant_reads_8_bytes_true_when_any(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 8, 8, 0, 1);
}

uint8_t bb_mutant_reads_5_bytes_into_buffer(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 5, 5, 0, 0);
}

uint8_t bb_mutant_reads_4_bytes_into_buffer(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 4, 4, 0, 0);
}

uint8_t bb_mutant_reads_3_bytes_into_buffer(uint8_t *target, void *stream)
{
    return bb_mutant_stream_read(stream, bb_mutant_held_at(target, 0x10), 3, 3, 0, 0);
}

uint64_t bb_mutant_marked_offset_testing_whole_flag(const uint64_t *base, uint64_t address, uint64_t flag)
{
    uint64_t offset = address - *base;
    return flag ? offset | 0xffffffff80000000ul : offset;
}

uint64_t bb_mutant_marked_offset_with_bit_31_only(const uint64_t *base, uint64_t address, uint8_t flag)
{
    uint64_t offset = address - *base;
    return flag ? offset | 0x80000000ul : offset;
}

uint64_t bb_mutant_marked_offset_reversed(const uint64_t *base, uint64_t address, uint8_t flag)
{
    uint64_t offset = *base - address;
    return flag ? offset | 0xffffffff80000000ul : offset;
}

const uint8_t *bb_mutant_located_with_signed_offset(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 0);
    return object[7] ? object + (int32_t)bb_mutant_dword_at(object, 0x18) : 0;
}

const uint8_t *bb_mutant_located_ignoring_present(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 0);
    return object + bb_mutant_dword_at(object, 0x18);
}

const uint8_t *bb_mutant_located_with_offset_at_0x14(const uint8_t *holder)
{
    const uint8_t *object = bb_mutant_pointer_at(holder, 0);
    return object[7] ? object + bb_mutant_dword_at(object, 0x14) : 0;
}

uint8_t bb_mutant_takes_value_into_0x38(uint8_t *object, void *unused, const uint8_t *source)
{
    (void)unused;
    if (!source)
        return 0;
    bb_mutant_store_qword(object, 0x38, bb_mutant_qword_at(source, 0));
    return 1;
}

uint8_t bb_mutant_takes_value_true_without_source(uint8_t *object, void *unused, const uint8_t *source)
{
    (void)unused;
    if (source)
        bb_mutant_store_qword(object, 0x40, bb_mutant_qword_at(source, 0));
    return 1;
}

uint8_t bb_mutant_takes_low_dword_of_value(uint8_t *object, void *unused, const uint8_t *source)
{
    (void)unused;
    if (!source)
        return 0;
    bb_mutant_store_dword(object, 0x40, bb_mutant_dword_at(source, 0));
    return 1;
}

/* Move the position at 0x10 past HEADER bytes, rounded up to ALIGNMENT. */
static void bb_mutant_align_position(uint8_t *object, uint64_t header, uint64_t alignment)
{
    bb_mutant_store_qword(object, 0x10, (bb_mutant_qword_at(object, 0x10) + header + alignment - 1) & ~(alignment - 1));
}

void bb_mutant_aligns_past_header_to_8(uint8_t *object)
{
    bb_mutant_align_position(object, 0x10, 8);
}

void bb_mutant_aligns_without_header(uint8_t *object)
{
    bb_mutant_align_position(object, 0, 4);
}

void bb_mutant_aligns_past_8_byte_header(uint8_t *object)
{
    bb_mutant_align_position(object, 8, 4);
}

int32_t bb_mutant_clears_byte_0xa1b_of_far_object(void *unused, const uint8_t *holder)
{
    (void)unused;
    bb_mutant_store_byte((uint8_t *)bb_mutant_pointer_at(holder, 8), 0xa1b, 0);
    return 1;
}

int32_t bb_mutant_sets_byte_0xa1c_of_far_object(void *unused, const uint8_t *holder)
{
    (void)unused;
    bb_mutant_store_byte((uint8_t *)bb_mutant_pointer_at(holder, 8), 0xa1c, 1);
    return 1;
}

int32_t bb_mutant_clears_byte_0xa1c_giving_0(void *unused, const uint8_t *holder)
{
    (void)unused;
    bb_mutant_store_byte((uint8_t *)bb_mutant_pointer_at(holder, 8), 0xa1c, 0);
    return 0;
}

void bb_mutant_steps_cursor_back_comparing_signed(int64_t *cursor)
{
    if (cursor[0] > cursor[1])
        cursor[0] -= 2;
}

void bb_mutant_steps_cursor_back_one_byte(uint64_t *cursor)
{
    if (cursor[0] > cursor[1])
        cursor[0] -= 1;
}

void bb_mutant_steps_cursor_back_at_start_too(uint64_t *cursor)
{
    if (cursor[0] >= cursor[1])
        cursor[0] -= 2;
}

/* Call slot AT of the object held at HOLDER_AT, when there is one. */
static void bb_mutant_notify_held(const uint8_t *holder, int holder_at, int at)
{
    void *object = bb_mutant_held_at(holder, holder_at);
    if (object)
        bb_mutant_call_slot(object, at);
}

void bb_mutant_notifies_held_at_0x58_through_slot_0x48(const uint8_t *holder)
{
    bb_mutant_notify_held(holder, 0x58, 0x48);
}

void bb_mutant_notifies_held_at_0x50_through_slot_0x40(const uint8_t *holder)
{
    bb_mutant_notify_held(holder, 0x50, 0x40);
}

void bb_mutant_notifies_held_at_0_through_slot_0x10(const uint8_t *holder)
{
    bb_mutant_notify_held(holder, 0, 0x10);
}

void bb_mutant_notifies_held_at_0_through_slot_0(const uint8_t *holder)
{
    bb_mutant_notify_held(holder, 0, 0);
}

void bb_mutant_sets_state_at_0x1b8_to_3(const uint8_t *holder)
{
    bb_mutant_store_qword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1b8, 3);
}

void bb_mutant_sets_state_to_2(const uint8_t *holder)
{
    bb_mutant_store_qword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1c0, 2);
}

void bb_mutant_sets_low_dword_of_state_to_3(const uint8_t *holder)
{
    bb_mutant_store_dword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1c0, 3);
}

void bb_mutant_sets_state_at_0x1b8_to_2(const uint8_t *holder)
{
    bb_mutant_store_qword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1b8, 2);
}

void bb_mutant_sets_state_to_3(const uint8_t *holder)
{
    bb_mutant_store_qword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1c0, 3);
}

void bb_mutant_sets_low_dword_of_state_to_2(const uint8_t *holder)
{
    bb_mutant_store_dword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1c0, 2);
}

void bb_mutant_copies_state_to_0x1b8(const uint8_t *holder)
{
    bb_mutant_store_qword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1b8, bb_mutant_qword_at(holder, 0x10));
}

void bb_mutant_copies_low_dword_of_state(const uint8_t *holder)
{
    bb_mutant_store_dword((uint8_t *)bb_mutant_pointer_at(holder, 8), 0x1c0, bb_mutant_dword_at(holder, 0x10));
}

/* Copy the referenced pointer, adding STEP to the dword at AT of what it points at. */
static void bb_mutant_share_reference(uint8_t **target, uint8_t *const *source, int at, int32_t step)
{
    uint8_t *object = *source;
    *target = object;
    if (object)
        __atomic_fetch_add((int32_t *)(object + at), step, __ATOMIC_SEQ_CST);
}

void bb_mutant_shares_reference_counting_down(uint8_t **target, uint8_t *const *source)
{
    bb_mutant_share_reference(target, source, 8, -1);
}

void bb_mutant_shares_reference_uncounted(uint8_t **target, uint8_t *const *source)
{
    bb_mutant_share_reference(target, source, 8, 0);
}

void bb_mutant_shares_reference_counting_0xc(uint8_t **target, uint8_t *const *source)
{
    bb_mutant_share_reference(target, source, 0xc, 1);
}

uint8_t bb_mutant_flag_of_32_byte_entry(const uint8_t *object, int32_t index)
{
    return bb_mutant_pointer_at(object, 0x10)[0x20 * (int64_t)index + 0x10];
}

uint8_t bb_mutant_flag_at_0xf_of_24_byte_entry(const uint8_t *object, int32_t index)
{
    return bb_mutant_pointer_at(object, 0x10)[0x18 * (int64_t)index + 0xf];
}

uint8_t bb_mutant_flag_of_entry_negated_index(const uint8_t *object, int32_t index)
{
    return bb_mutant_pointer_at(object, 0x10)[-0x18 * (int64_t)index + 0x10];
}

uint8_t bb_mutant_unmarked_testing_bit_3(void *unused, const uint8_t *object)
{
    (void)unused;
    return !object || !(object[0x18] & 8);
}

uint8_t bb_mutant_unmarked_false_without_object(void *unused, const uint8_t *object)
{
    (void)unused;
    return object && !(object[0x18] & 4);
}

uint8_t bb_mutant_marked_bit_2(void *unused, const uint8_t *object)
{
    (void)unused;
    return !object || (object[0x18] & 4);
}

uint8_t bb_mutant_bit_1_of_byte_8(const uint8_t *object)
{
    return (object[8] >> 1) & 1;
}

uint8_t bb_mutant_bit_0_of_byte_8_unless_bit_1(const uint8_t *object)
{
    return (object[8] & 2) ? 0 : object[8] & 1;
}

uint8_t bb_mutant_bit_1_and_bit_0_of_byte_8(const uint8_t *object)
{
    return (object[8] & 3) == 3;
}

typedef uint64_t (*bb_mutant_whole_method)(void *object);

uint32_t bb_mutant_whole_result_of_slot_0x28(void *object)
{
    return (uint32_t)((bb_mutant_whole_method)bb_mutant_table_slot(object, 0x28))(object);
}

uint32_t bb_mutant_signed_byte_result_of_slot_0x28(void *object)
{
    return (uint32_t)(int32_t)(int8_t)((bb_mutant_whole_method)bb_mutant_table_slot(object, 0x28))(object);
}

uint32_t bb_mutant_byte_result_of_slot_0x30(void *object)
{
    return (uint8_t)((bb_mutant_whole_method)bb_mutant_table_slot(object, 0x30))(object);
}

void bb_mutant_copies_pair_swapped(const uint8_t *object, uint64_t *first, uint64_t *second)
{
    *first = bb_mutant_qword_at(object, 0x50);
    *second = bb_mutant_qword_at(object, 0x40);
}

void bb_mutant_copies_qwords_0x40_and_0x48(const uint8_t *object, uint64_t *first, uint64_t *second)
{
    *first = bb_mutant_qword_at(object, 0x40);
    *second = bb_mutant_qword_at(object, 0x48);
}

void bb_mutant_copies_low_dwords_of_pair(const uint8_t *object, uint8_t *first, uint8_t *second)
{
    bb_mutant_store_dword(first, 0, bb_mutant_dword_at(object, 0x40));
    bb_mutant_store_dword(second, 0, bb_mutant_dword_at(object, 0x50));
}

/* The signed dword at AT of the object at 8 of the holder (the third argument). */
static int32_t bb_mutant_held_count(const uint8_t *holder, int at)
{
    return (int32_t)bb_mutant_dword_at(bb_mutant_pointer_at(holder, 8), at);
}

int32_t bb_mutant_count_at_0x50_negative(void *unused, void *also_unused, const uint8_t *holder)
{
    (void)unused;
    (void)also_unused;
    return bb_mutant_held_count(holder, 0x50) < 0;
}

int32_t bb_mutant_count_at_0x50_zero(void *unused, void *also_unused, const uint8_t *holder)
{
    (void)unused;
    (void)also_unused;
    return bb_mutant_held_count(holder, 0x50) == 0;
}

int32_t bb_mutant_count_at_0x4c_not_positive(void *unused, void *also_unused, const uint8_t *holder)
{
    (void)unused;
    (void)also_unused;
    return bb_mutant_held_count(holder, 0x4c) <= 0;
}

/* Store VALUE at REMEMBER_AT (unless negative), then forward to slot 0x18 with SECOND. */
static uint64_t bb_mutant_remember_and_forward(uint8_t *object, int remember_at, uint64_t value, uint64_t second, uint64_t third,
                                               uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    if (remember_at >= 0)
        bb_mutant_store_qword(object, remember_at, value);
    return ((bb_mutant_forwarded)bb_mutant_table_slot(object, 0x18))(object, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_remembers_and_forwards_value(uint8_t *object, uint64_t value, uint64_t third, uint64_t fourth,
                                                uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_remember_and_forward(object, 0x68, value, value, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x18_with_zero_forgetting(uint8_t *object, uint64_t value, uint64_t third, uint64_t fourth,
                                                              uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_remember_and_forward(object, -1, value, 0, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_remembers_at_0x60_and_forwards(uint8_t *object, uint64_t value, uint64_t third, uint64_t fourth,
                                                  uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_remember_and_forward(object, 0x60, value, 0, third, fourth, fifth, sixth);
}

/* The text of the string at AT: its pointer when the qword at AT + CAPACITY_AT is at least INLINE (more
 * than, when STRICT), else its buffer. */
static const uint8_t *bb_mutant_inline_text(const uint8_t *object, int at, int capacity_at, uint64_t inline_characters, int strict)
{
    uint64_t capacity = bb_mutant_qword_at(object, at + capacity_at);
    int pointed = strict ? capacity > inline_characters : capacity >= inline_characters;
    return pointed ? bb_mutant_pointer_at(object, at) : object + at;
}

const uint8_t *bb_mutant_wide_text_at_0x50_above_8(const uint8_t *object)
{
    return bb_mutant_inline_text(object, 0x50, 0x18, 8, 1);
}

const uint8_t *bb_mutant_wide_text_at_0x50_by_length(const uint8_t *object)
{
    return bb_mutant_inline_text(object, 0x50, 0x10, 8, 0);
}

const uint8_t *bb_mutant_wide_text_at_0x50_buffer(const uint8_t *object)
{
    return object + 0x50;
}

const uint8_t *bb_mutant_wide_text_at_0x38_above_8(const uint8_t *object)
{
    return bb_mutant_inline_text(object, 0x38, 0x18, 8, 1);
}

const uint8_t *bb_mutant_wide_text_at_0x38_by_length(const uint8_t *object)
{
    return bb_mutant_inline_text(object, 0x38, 0x10, 8, 0);
}

const uint8_t *bb_mutant_wide_text_at_0x38_buffer(const uint8_t *object)
{
    return object + 0x38;
}

const uint8_t *bb_mutant_text_at_0x20_above_16(const uint8_t *object)
{
    return bb_mutant_inline_text(object, 0x20, 0x18, 16, 1);
}

const uint8_t *bb_mutant_text_at_0x20_by_8(const uint8_t *object)
{
    return bb_mutant_inline_text(object, 0x20, 0x18, 8, 0);
}

const uint8_t *bb_mutant_text_at_0x20_buffer(const uint8_t *object)
{
    return object + 0x20;
}

void bb_mutant_points_at_signed_offset_0x1e(uint64_t *view, uint64_t base, const uint8_t *header)
{
    int16_t offset;
    __builtin_memcpy(&offset, header + 0x1e, 2);
    view[0] = base + offset;
    view[1] = (uint64_t)header;
}

void bb_mutant_points_at_offset_0x1c(uint64_t *view, uint64_t base, const uint8_t *header)
{
    uint16_t offset;
    __builtin_memcpy(&offset, header + 0x1c, 2);
    view[0] = base + offset;
    view[1] = (uint64_t)header;
}

void bb_mutant_points_at_offset_keeping_base(uint64_t *view, uint64_t base, const uint8_t *header)
{
    uint16_t offset;
    __builtin_memcpy(&offset, header + 0x1e, 2);
    view[0] = base + offset;
    view[1] = base;
}

/* Forward to slot AT of the object with SIZE in argument POSITION (3 or 4). */
static uint64_t bb_mutant_forward_with_size(void *object, int at, int position, uint64_t size, uint64_t second, uint64_t third,
                                            uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    bb_mutant_forwarded slot = (bb_mutant_forwarded)bb_mutant_table_slot(object, at);
    if (position == 3)
        return slot(object, second, size, fourth, fifth, sixth);
    return slot(object, second, third, size, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x68_with_third_0x10(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_with_size(object, 0x68, 3, 0x10, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x68_with_fourth_8(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_with_size(object, 0x68, 4, 0x8, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x70_with_fourth_0x10(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_with_size(object, 0x70, 4, 0x10, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x58_with_fourth_0x10(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_with_size(object, 0x58, 4, 0x10, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x58_with_third_8(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_with_size(object, 0x58, 3, 0x8, second, third, fourth, fifth, sixth);
}

uint64_t bb_mutant_forwards_to_slot_0x60_with_third_0x10(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    return bb_mutant_forward_with_size(object, 0x60, 3, 0x10, second, third, fourth, fifth, sixth);
}

uint8_t bb_mutant_bit_1_of_byte_0x18_of_second(void *unused, const uint8_t *object)
{
    (void)unused;
    return object ? (object[0x18] >> 1) & 1 : 0;
}

uint8_t bb_mutant_bit_0_of_byte_0x18_or_true(void *unused, const uint8_t *object)
{
    (void)unused;
    return object ? object[0x18] & 1 : 1;
}

uint8_t bb_mutant_byte_0x18_of_second_nonzero(void *unused, const uint8_t *object)
{
    (void)unused;
    return object ? object[0x18] != 0 : 0;
}

uint8_t *bb_mutant_copies_vector_at_0x8(uint8_t *out, const uint8_t *object)
{
    __builtin_memcpy(out, object + 0x8, 16);
    return out;
}

uint8_t *bb_mutant_copies_half_vector_at_0x10(uint8_t *out, const uint8_t *object)
{
    __builtin_memcpy(out, object + 0x10, 8);
    return out;
}

uint8_t *bb_mutant_copies_vector_at_0x14(uint8_t *out, const uint8_t *object)
{
    __builtin_memcpy(out, object + 0x14, 16);
    return out;
}
