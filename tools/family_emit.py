#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write the generated sources of a function family (docs/FAMILIES.md).

usage: family_emit.py FAMILY [--root DIR] [--check] [--matching]

A family whose shape has a parameter (a constant, a field offset) gets one replacement per
distinct value, bb_<system>_<family>_<value>. This writes game/<system>/<family>.cpp from the
values in symbols/families/<family>.csv and the family's template below: a header comment, the
shared declarations, and per value a named constant and the exported function. --check exits 1
when the file differs from what would be written (CI-friendly; no executable needed).

--matching writes the family's matching source instead (docs/MATCHING.md, "Families"):
game/matching/<system>/<family>.c, plain C for tools/match.py family, with one function per
value named like the replacement without its bb_ prefix (<system>_<family>[_<value>]). Every
family has one, parameterized or not.
"""
from __future__ import annotations

import argparse
import os
import sys

import families as fam

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Per family: the header (what the members are and why the body is right), the declarations
# every replacement shares, and per value a named constant and the replacement. {name} is the
# value's identifier suffix (0x40), {value} its literal, {symbol} the replacement.
TEMPLATES = {
    'returns_constant': {
        'header': '''\
// Constant getters: every member of the returns_constant family (symbols/families.csv) is
// `mov eax, imm32; ret`, the compiler's body for a function that returns a fixed number (a type
// id, a size, a flag). Writing eax clears the upper half of rax, so each replacement returns its
// constant as a full 64-bit value; the family's cases compare all of rax.
''',
        'shared': '#include <cstdint>\n',
        'per_value': '''\
constexpr uint64_t constant_{name} = {value};
extern "C" uint64_t {symbol}(void)
{{
    return constant_{name};
}}
''',
    },
    'reads_qword_field': {
        'header': '''\
// 64-bit field getters: every member of the reads_qword_field family (symbols/families.csv) is
// `mov rax, [rdi+K]; ret`, a getter that returns the 64-bit field (often a pointer) K bytes into
// its object. One replacement per offset K.
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint64_t>);
extern "C" uint64_t {symbol}(const ObjectWithFieldAt<offset_{name}, uint64_t> *object)
{{
    return object->field;
}}
''',
    },
    'reads_dword_field': {
        'header': '''\
// 32-bit field getters: every member of the reads_dword_field family (symbols/families.csv) is
// `mov eax, [rdi+K]; ret`. The 32-bit load clears the upper half of rax, so each replacement
// returns the field zero-extended to 64 bits; the family's cases compare all of rax.
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint32_t>);
extern "C" uint64_t {symbol}(const ObjectWithFieldAt<offset_{name}, uint32_t> *object)
{{
    return object->field;
}}
''',
    },
    'counts_up_dword_of_second_argument': {
        'header': '''\
// Counters on the second argument: every member of the counts_up_dword_of_second_argument
// family (symbols/families.csv) is `test rsi, rsi; jz; inc dword [rsi+K]; mov rax, rsi; ret`. The
// first argument (the object the method belongs to) is not used. Its members are the resource cap
// holder's add reference (K 0x60) and add hold (K 0x64), and the texture repository's copy of add
// hold (game/loading/resource_cap.h describes the cap and its two counts).
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint32_t>);
extern "C" void *{symbol}(void *, ObjectWithFieldAt<offset_{name}, uint32_t> *object)
{{
    if (object)
        ++object->field;
    return object;
}}
''',
    },
    'reads_word_field': {
        'header': '''\
// 16-bit field getters: every member of the reads_word_field family (symbols/families.csv) is
// `movzx eax, word [rdi+K]; ret`: the field zero-extended to all of rax.
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint16_t>);
extern "C" uint64_t {symbol}(const ObjectWithFieldAt<offset_{name}, uint16_t> *object)
{{
    return object->field;
}}
''',
    },
    'reads_byte_field': {
        'header': '''\
// 8-bit field getters: every member of the reads_byte_field family (symbols/families.csv) is
// `movzx eax, byte [rdi+K]; ret`: the field zero-extended to all of rax. (`mov al, [rdi+K]`
// keeps the caller's upper bytes of rax, so it is not part of this family.)
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint8_t>);
extern "C" uint64_t {symbol}(const ObjectWithFieldAt<offset_{name}, uint8_t> *object)
{{
    return object->field;
}}
''',
    },
    'field_address': {
        'header': '''\
// Member and base addresses: every member of the field_address family (symbols/families.csv) is
// `lea rax, [rdi+K]; ret`, which returns the address K bytes into its object (a member, or a
// base-class part of a derived object) without reading memory.
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint8_t>);
extern "C" uint8_t *{symbol}(ObjectWithFieldAt<offset_{name}, uint8_t> *object)
{{
    return &object->field;
}}
''',
    },
    'writes_qword_field': {
        'header': '''\
// 64-bit field setters: every member of the writes_qword_field family (symbols/families.csv) is
// `mov [rdi+K], rsi; ret`, a setter that stores its second argument in the 64-bit field K bytes
// into its object and returns nothing (rax is left as it was; the family's cases compare it).
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint64_t>);
extern "C" void {symbol}(ObjectWithFieldAt<offset_{name}, uint64_t> *object, uint64_t value)
{{
    object->field = value;
}}
''',
    },
    'writes_dword_field': {
        'header': '''\
// 32-bit field setters: every member of the writes_dword_field family (symbols/families.csv) is
// `mov [rdi+K], esi; ret`: the low 32 bits of the second argument go into the field.
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint32_t>);
extern "C" void {symbol}(ObjectWithFieldAt<offset_{name}, uint32_t> *object, uint32_t value)
{{
    object->field = value;
}}
''',
    },
    'writes_word_field': {
        'header': '''\
// 16-bit field setters: every member of the writes_word_field family (symbols/families.csv) is
// `mov [rdi+K], si; ret`: the low 16 bits of the second argument go into the field.
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint16_t>);
extern "C" void {symbol}(ObjectWithFieldAt<offset_{name}, uint16_t> *object, uint16_t value)
{{
    object->field = value;
}}
''',
    },
    'writes_byte_field': {
        'header': '''\
// 8-bit field setters: every member of the writes_byte_field family (symbols/families.csv) is
// `mov [rdi+K], sil; ret`: the low byte of the second argument goes into the field (a bool or a
// small enum).
''',
        'shared': '#include "object_field.h"\n',
        'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint8_t>);
extern "C" void {symbol}(ObjectWithFieldAt<offset_{name}, uint8_t> *object, uint8_t value)
{{
    object->field = value;
}}
''',
    },
}


# Matching sources (docs/MATCHING.md, "Families"): plain C (gnu99) that clang 3.4.2 with the SDK's
# driver defaults compiles to exactly the members' bytes. Per family: the header, the shared
# declarations, and either one function ('single', {symbol}) or one per value ('per_value', with
# {name}, {value} and {symbol} as above). A field getter or setter declares a packed struct with
# the field at its offset: the only thing the member knows about its object.
MATCHING_HEADER = ('// Matching source (docs/MATCHING.md, "Families"): tools/match.py family compiles it and\n'
                   '// compares each function with every member of the family that has its value.\n')
FIELD_TYPES = {'qword': 'uint64_t', 'dword': 'uint32_t', 'word': 'uint16_t', 'byte': 'uint8_t'}
STDINT = '#include <stdint.h>\n'


def field_struct(width: str) -> str:
    """The packed object of a field getter or setter: unknown bytes, then the field."""
    return ('enum {{ offset_{name} = {value} }};\n'
            'struct object_with_' + width + '_at_{name} {{\n'
            '    uint8_t unknown_before_field[offset_{name}];\n'
            '    ' + FIELD_TYPES[width] + ' field;\n'
            '}} __attribute__((packed));\n')


def field_reader(width: str) -> str:
    return (field_struct(width)
            + FIELD_TYPES[width] + ' {symbol}(const struct object_with_' + width + '_at_{name} *object)\n'
            '{{\n    return object->field;\n}}\n')


def field_writer(width: str) -> str:
    return (field_struct(width)
            + 'void {symbol}(struct object_with_' + width + '_at_{name} *object, '
            + FIELD_TYPES[width] + ' value)\n'
            '{{\n    object->field = value;\n}}\n')


def first_field(width: str) -> str:
    return ('struct object_starting_with_' + width + ' {\n'
            '    ' + FIELD_TYPES[width] + ' first;\n};\n')


def first_reader(width: str) -> str:
    return (FIELD_TYPES[width] + ' {symbol}(const struct object_starting_with_' + width + ' *object)\n'
            '{{\n    return object->first;\n}}\n')


def first_writer(width: str) -> str:
    return ('void {symbol}(struct object_starting_with_' + width + ' *object, ' + FIELD_TYPES[width] + ' value)\n'
            '{{\n    object->first = value;\n}}\n')


OWNED_WIDE_STRING_TYPES = (STDINT + '\nenum { heap_capacity = 8, inline_capacity = 7, free_slot = 0x70 };\n\n'
                           'struct allocator;\ntypedef void (*free_method)(struct allocator *allocator, void *block);\n\n'
                           'struct allocator {\n    const free_method *virtual_table;\n};\n\n'
                           'struct wide_string {\n    union {\n        uint16_t inline_text[heap_capacity];\n        uint16_t *heap_text;\n'
                           '    } text;\n    uint64_t size;\n    uint64_t capacity;\n};\n\n'
                           'struct owned_wide_string {\n    struct wide_string string;\n    struct allocator *allocator;\n};\n')
"""A wide string (UTF-16 text inline up to seven characters, else on the heap) with the allocator that owns
its heap text; free_slot is the allocator's free. WIDE_STRING_READER adds the text accessor and
OWNED_WIDE_STRING the reset, so each source carries only the helper it uses."""
WIDE_STRING_READER = OWNED_WIDE_STRING_TYPES + ('\nstatic const uint16_t *wide_string_text(const struct wide_string *string)\n{\n'
                                                '    if (string->capacity >= heap_capacity)\n        return string->text.heap_text;\n'
                                                '    return string->text.inline_text;\n}\n')
OWNED_WIDE_STRING = OWNED_WIDE_STRING_TYPES + ('\nstatic void owned_wide_string_reset(struct owned_wide_string *owned)\n{\n'
                                               '    if (owned->string.capacity >= heap_capacity)\n'
                                               '        owned->allocator->virtual_table[free_slot / sizeof(free_method)](owned->allocator, owned->string.text.heap_text);\n'
                                               '    owned->string.capacity = inline_capacity;\n    owned->string.size = 0;\n    owned->string.text.inline_text[0] = 0;\n}\n')

TEXT_SINK = ('\nstruct sink;\ntypedef uint64_t (*write_method)(struct sink *sink, const uint16_t *format, ...);\n\n'
             'struct sink {\n    const write_method *virtual_table;\n};\n\n'
             'struct record;\ntypedef uint64_t (*value_method)(struct record *record);\n\n'
             'enum { value_slot = 0x60, write_slot = 0x90 };\n')
"""A text sink's formatted write (slot 0x90; variadic, as the zeroed al before the jump shows) and the record's
value (slot 0x60), for the writes_*_to_sink families."""


MATCHING_TEMPLATES = {
    'increments_dword_field': {
        'header': '// DWORD increments with wrap and a zero-extended machine result. This matching\n'
                  '// view does not assert an original source-level API declaration.\n',
        'shared': STDINT + 'struct dword_counter_storage {\n'
                          '    uint8_t unknown_0x0000[8];\n'
                          '    uint32_t counter;\n};\n',
        'single': 'uint32_t {symbol}(struct dword_counter_storage *object)\n'
                  '{{\n    uint32_t next = object->counter + 1u;\n'
                  '    object->counter = next;\n    return next;\n}}\n',
    },
    'returns_nothing': {
        'header': '// Empty functions: a lone `ret`.\n',
        'shared': '',
        'single': 'void {symbol}(void)\n{{\n}}\n',
    },
    'returns_zero': {
        'header': '// Zero getters: `xor eax, eax; ret`. Clearing eax is how the compiler returns a 32-bit (or\n'
                  '// narrower) false, null or 0, so the C returns an int.\n',
        'shared': '',
        'single': 'int {symbol}(void)\n{{\n    return 0;\n}}\n',
    },
    'returns_constant': {
        'header': '// Constant getters: `mov eax, imm32; ret`, a function returning a fixed 32-bit number.\n',
        'shared': STDINT,
        'per_value': 'static const uint32_t constant_{name} = {value}u;\n'
                     'uint32_t {symbol}(void)\n{{\n    return constant_{name};\n}}\n',
    },
    'reads_qword_field': {
        'header': '// 64-bit field getters: `mov rax, [rdi+K]; ret`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_reader('qword'),
    },
    'reads_dword_field': {
        'header': '// 32-bit field getters: `mov eax, [rdi+K]; ret`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_reader('dword'),
    },
    'reads_word_field': {
        'header': '// 16-bit field getters: `movzx eax, word [rdi+K]; ret`. The zero extension says the field\n'
                  '// is unsigned (a signed one compiles to movsx). One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_reader('word'),
    },
    'reads_byte_field': {
        'header': '// 8-bit field getters: `movzx eax, byte [rdi+K]; ret`. The zero extension says the field\n'
                  '// is unsigned (a bool or an unsigned char). One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_reader('byte'),
    },
    'field_address': {
        'header': '// Member and base addresses: `lea rax, [rdi+K]; ret`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_struct('byte')
                     + 'uint8_t *{symbol}(struct object_with_byte_at_{name} *object)\n'
                       '{{\n    return &object->field;\n}}\n',
    },
    'writes_qword_field': {
        'header': '// 64-bit field setters: `mov [rdi+K], rsi; ret`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_writer('qword'),
    },
    'writes_dword_field': {
        'header': '// 32-bit field setters: `mov [rdi+K], esi; ret`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_writer('dword'),
    },
    'writes_word_field': {
        'header': '// 16-bit field setters: `mov [rdi+K], si; ret`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_writer('word'),
    },
    'writes_byte_field': {
        'header': '// 8-bit field setters: `mov [rdi+K], sil; ret`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': field_writer('byte'),
    },
    'reads_first_qword': {
        'header': '// First-field getters: `mov rax, [rdi]; ret`.\n',
        'shared': STDINT + '\n' + first_field('qword'),
        'single': first_reader('qword'),
    },
    'reads_first_dword': {
        'header': '// First 32-bit field getters: `mov eax, [rdi]; ret`.\n',
        'shared': STDINT + '\n' + first_field('dword'),
        'single': first_reader('dword'),
    },
    'writes_first_qword': {
        'header': '// First-field setters: `mov [rdi], rsi; ret`.\n',
        'shared': STDINT + '\n' + first_field('qword'),
        'single': first_writer('qword'),
    },
    'writes_first_dword': {
        'header': '// First 32-bit field setters: `mov [rdi], esi; ret`.\n',
        'shared': STDINT + '\n' + first_field('dword'),
        'single': first_writer('dword'),
    },
    'returns_first_argument': {
        'header': '// Identity functions: `mov rax, rdi; ret`.\n',
        'shared': STDINT,
        'single': 'uint64_t {symbol}(uint64_t first)\n{{\n    return first;\n}}\n',
    },
    'returns_second_argument': {
        'header': '// Second-argument getters: `mov rax, rsi; ret`.\n',
        'shared': STDINT,
        'single': 'uint64_t {symbol}(uint64_t first, uint64_t second)\n{{\n    (void)first;\n    return second;\n}}\n',
    },
    'zeroes_record_and_stores_first_argument': {
        'header': '// Record initializers: fifteen `mov qword [rsi+K], 0`, `mov [rsi+0x78], rdi`, `xor eax, eax`.\n',
        'shared': STDINT + '\nenum { cleared_words = 15 };\n\nstruct record_with_owner {\n    uint64_t cleared[cleared_words];\n    void *owner;\n};\n',
        'single': 'uint64_t {symbol}(void *owner, struct record_with_owner *record)\n{{\n'
                  '    for (int i = cleared_words - 1; i >= 0; i--)\n        record->cleared[i] = 0;\n'
                  '    record->owner = owner;\n    return 0;\n}}\n',
    },
    'returns_float_zero': {
        'header': '// Float zero getters: `vxorps xmm0, xmm0, xmm0; ret` (the VEX form: the CPU has AVX).\n',
        'shared': '',
        'single': 'float {symbol}(void)\n{{\n    return 0.0f;\n}}\n',
    },
}

# Forwarding thunks (symbols/families.csv; game/leaf/virtual_call.h).
TEMPLATES['tail_calls_virtual_function'] = {
    'header': "// Forwarding thunks: every member of the tail_calls_virtual_function family (symbols/families.csv) is\n// `48 8b 07 48 8b 40 {d8} ff e0`: it tail-calls slot K of its object's virtual table with the arguments it got.\n// One replacement per value of K.\n",
    'shared': '#include "virtual_call.h"\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    BB_TAIL_CALL return virtual_function<slot_{name}>(object)(object, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_calls_virtual_function'] = {
    'header': '// Forwarding thunks: tail_calls_virtual_function.\n',
    'shared': STDINT + '\n' + 'typedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\nstruct object_with_virtual_table {\n    const forwarded_function *virtual_table;\n};\n' + '',
    'per_value': 'enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object_with_virtual_table *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    return object->virtual_table[slot_{name} / sizeof(forwarded_function)](object, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_jumps_through_first_virtual_slot'] = {
    'header': ('// Forwarding thunks: tail_jumps_through_first_virtual_slot, the first slot (tail_jumps_through_virtual_slot\n'
               '// explains why the slot takes no other argument).\n'),
    'shared': STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *);\n\nstruct object {\n    const method *virtual_table;\n};\n',
    'single': 'uint64_t {symbol}(struct object *object)\n{{\n    return object->virtual_table[0](object);\n}}\n',
}
TEMPLATES['tail_jumps_through_virtual_slot'] = {
    'header': "// Forwarding thunks: every member of the tail_jumps_through_virtual_slot family (symbols/families.csv) is\n// `48 8b 07 ff 60 {d8}`: it tail-calls slot K of its object's virtual table with the arguments it got (`jmp [rax+K]`).\n// One replacement per value of K.\n",
    'shared': '#include "virtual_call.h"\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    BB_TAIL_CALL return virtual_function<slot_{name}>(object)(object, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_jumps_through_virtual_slot'] = {
    'header': ('// Forwarding thunks: tail_jumps_through_virtual_slot. The jump goes through the table entry itself, which this\n'
               '// compiler only folds when the call passes nothing but the object, so the slot takes no other argument.\n'),
    'shared': STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *);\n\nstruct object {\n    const method *virtual_table;\n};\n',
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object *object)\n{{\n'
                  '    return object->virtual_table[slot_{name} / sizeof(method)](object);\n}}\n'),
}
TEMPLATES['passes_flag_to_virtual_function'] = {
    'header': "// Forwarding thunks: every member of the passes_flag_to_virtual_function family (symbols/families.csv) is\n// `48 8b 07 48 8b 40 {d8} ba 01 00 00 00 ff e0`: it tail-calls slot K of its object's virtual table with the third argument set to 1.\n// One replacement per value of K.\n",
    'shared': '#include "virtual_call.h"\n\nconstexpr uint64_t flag_argument = 1;\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    (void)third;\n    BB_TAIL_CALL return virtual_function<slot_{name}>(object)(object, second, flag_argument, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['passes_flag_to_virtual_function'] = {
    'header': '// Forwarding thunks: passes_flag_to_virtual_function.\n',
    'shared': STDINT + '\n' + 'typedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\nstruct object_with_virtual_table {\n    const forwarded_function *virtual_table;\n};\n' + '\nenum { flag_argument = 1 };\n',
    'per_value': 'enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object_with_virtual_table *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    (void)third;\n    return object->virtual_table[slot_{name} / sizeof(forwarded_function)](object, second, flag_argument, fourth, fifth, sixth);\n}}\n',
}
TEMPLATES['tail_calls_member_at_0x10'] = {
    'header': '// Forwarding thunks: every member of the tail_calls_member_at_0x10 family (symbols/families.csv) is\n// `48 8b 7f 10 48 8b 07 48 8b 40 {d8} ff e0`: it tail-calls slot K of the object the pointer at +0x10 points at, with the other arguments it got.\n// One replacement per value of K.\n',
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 0x10;\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    void *member = member_at<member_offset>(object);\n    BB_TAIL_CALL return virtual_function<slot_{name}>(member)(member, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_calls_member_at_0x10'] = {
    'header': '// Forwarding thunks: tail_calls_member_at_0x10.\n',
    'shared': STDINT + '\n' + 'typedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\nstruct object_with_virtual_table {\n    const forwarded_function *virtual_table;\n};\n' + '\nenum { member_offset = 0x10 };\n',
    'per_value': 'enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object_with_virtual_table *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    struct object_with_virtual_table *member = *(struct object_with_virtual_table **)((uint8_t *)object + member_offset);\n    return member->virtual_table[slot_{name} / sizeof(forwarded_function)](member, second, third, fourth, fifth, sixth);\n}}\n',
}
TEMPLATES['passes_dword_argument_to_member_at_8'] = {
    'header': '// Forwarding thunks: every member of the passes_dword_argument_to_member_at_8 family (symbols/families.csv) is\n// `8b 36 48 8b 7f 08 48 8b 07 48 8b 40 {d8} ff e0`: it tail-calls slot K of the object the pointer at +8 points at, with the dword its second argument points at.\n// One replacement per value of K.\n',
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 8;\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    void *member = member_at<member_offset>(object);\n    const uint64_t value = *reinterpret_cast<const uint32_t *>(second);\n    BB_TAIL_CALL return virtual_function<slot_{name}>(member)(member, value, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['passes_dword_argument_to_member_at_8'] = {
    'header': '// Forwarding thunks: read the dword the second argument points at, then tail-call slot K of the member at +8 with it.\n',
    'shared': (STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *, uint32_t);\n\nstruct object {\n    const method *virtual_table;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x8];\n    struct object *member;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(const struct owner *owner, const uint32_t *argument)\n{{\n'
                  '    uint32_t value = *argument;\n    struct object *member = owner->member;\n'
                  '    return member->virtual_table[slot_{name} / sizeof(method)](member, value);\n}}\n'),
}
TEMPLATES['calls_member_at_8_with_constant'] = {
    'header': '// Forwarding thunks: every member of the calls_member_at_8_with_constant family (symbols/families.csv) is\n// `55 48 89 e5 48 8b 7f 08 48 8b 07 be {u32} ff 50 40 5d c3`: it calls slot 0x40 of the object the pointer at +8 points at with the constant K and returns its result.\n// One replacement per value of K.\n',
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 8;\nconstexpr std::size_t constant_call_slot = 0x40;\n// The slot takes the object and one 32-bit integer.\nusing MethodTakingConstant = uint64_t (*)(void *object, uint32_t constant);\n',
    'per_value': 'constexpr uint32_t constant_{name} = {value};\nextern "C" uint64_t {symbol}(void *object)\n{{\n    void *member = member_at<member_offset>(object);\n    return virtual_function<constant_call_slot, MethodTakingConstant>(member)(member, constant_{name});\n}}\n',
}
MATCHING_TEMPLATES['calls_member_at_8_with_constant'] = {
    'header': ('// Call slot 0x40 of the member at +8 with the constant K and return its one-byte reply. The\n'
               '// method returns a byte the caller wraps in a one-byte struct: the return types differ, so the\n'
               '// call stays a call followed by the epilogue instead of a tail jump.\n'),
    'shared': (STDINT + '\nstruct member;\ntypedef uint8_t (*constant_method)(struct member *member, int32_t constant);\n\n'
               'struct member_vtable {\n    uint8_t unknown_0x00[0x40];\n    constant_method take_constant;\n};\n\n'
               'struct member {\n    const struct member_vtable *vtable;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x00[0x8];\n    struct member *member;\n};\n\n'
               'struct reply {\n    uint8_t value;\n};\n'),
    'per_value': ('enum {{ constant_{name} = {value} }};\n\nstruct reply {symbol}(struct owner *owner)\n{{\n'
                  '    struct reply reply = {{ owner->member->vtable->take_constant(owner->member, constant_{name}) }};\n'
                  '    return reply;\n}}\n'),
}
MATCHING_TEMPLATES['exports_member_at_0x20_and_tail_calls_it'] = {
    'header': ('// Store the member at +0x20 through the second argument, then tail-call its slot 0x8 with only the member\n'
               '// (the member is read again after the store, which may alias it).\n'),
    'shared': (STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *);\n\nstruct object {\n    const method *virtual_table;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x20];\n    struct object *member;\n};\n\nenum { exported_slot = 0x8 };\n'),
    'single': ('uint64_t {symbol}(const struct owner *owner, struct object **exported)\n{{\n'
               '    *exported = owner->member;\n'
               '    return owner->member->virtual_table[exported_slot / sizeof(method)](owner->member);\n}}\n'),
}

# More forwarding thunks: through members at 8 and 0x10, far slots and a table.
TEMPLATES['tail_jumps_through_member_at_8'] = {
    'header': '// Forwarding thunks: every member of the tail_jumps_through_member_at_8 family (symbols/families.csv) is\n// `48 8b 7f 08 48 8b 07 ff 60 {d8}`: it tail-calls slot K of the object the pointer at +8 points at, with the other arguments it got (`jmp [rax+K]`).\n// One replacement per value of K.\n',
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 8;\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    void *member = member_at<member_offset>(object);\n    BB_TAIL_CALL return virtual_function<slot_{name}>(member)(member, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_jumps_through_member_at_8'] = {
    'header': ('// Forwarding thunks: tail_jumps_through_member_at_8. The jump goes through the table entry itself, which this\n'
               '// compiler only folds when the call passes nothing but the member, so the slot takes no other argument.\n'),
    'shared': (STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *);\n\nstruct object {\n    const method *virtual_table;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x8];\n    struct object *member;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(const struct owner *owner)\n{{\n'
                  '    return owner->member->virtual_table[slot_{name} / sizeof(method)](owner->member);\n}}\n'),
}
TEMPLATES['tail_jumps_through_member_at_0x10'] = {
    'header': '// Forwarding thunks: every member of the tail_jumps_through_member_at_0x10 family (symbols/families.csv) is\n// `48 8b 7f 10 48 8b 07 ff 60 {d8}`: it tail-calls slot K of the object the pointer at +0x10 points at, with the other arguments it got (`jmp [rax+K]`).\n// One replacement per value of K.\n',
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 0x10;\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    void *member = member_at<member_offset>(object);\n    BB_TAIL_CALL return virtual_function<slot_{name}>(member)(member, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_jumps_through_member_at_0x10'] = {
    'header': ('// Forwarding thunks: tail_jumps_through_member_at_0x10. The jump goes through the table entry itself, which this\n'
               '// compiler only folds when the call passes nothing but the member, so the slot takes no other argument.\n'),
    'shared': (STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *);\n\nstruct object {\n    const method *virtual_table;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x10];\n    struct object *member;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(const struct owner *owner)\n{{\n'
                  '    return owner->member->virtual_table[slot_{name} / sizeof(method)](owner->member);\n}}\n'),
}
TEMPLATES['tail_calls_member_at_8'] = {
    'header': '// Forwarding thunks: every member of the tail_calls_member_at_8 family (symbols/families.csv) is\n// `48 8b 7f 08 48 8b 07 48 8b 40 {d8} ff e0`: it tail-calls slot K of the object the pointer at +8 points at, with the other arguments it got.\n// One replacement per value of K.\n',
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 8;\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    void *member = member_at<member_offset>(object);\n    BB_TAIL_CALL return virtual_function<slot_{name}>(member)(member, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_calls_member_at_8'] = {
    'header': '// Forwarding thunks: tail_calls_member_at_8.\n',
    'shared': STDINT + '\n' + 'typedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\nstruct object_with_virtual_table {\n    const forwarded_function *virtual_table;\n};\n' + '\nenum { member_offset = 8 };\n',
    'per_value': 'enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object_with_virtual_table *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    struct object_with_virtual_table *member = *(struct object_with_virtual_table **)((uint8_t *)object + member_offset);\n    return member->virtual_table[slot_{name} / sizeof(forwarded_function)](member, second, third, fourth, fifth, sixth);\n}}\n',
}
TEMPLATES['tail_calls_far_virtual_slot'] = {
    'header': "// Forwarding thunks: every member of the tail_calls_far_virtual_slot family (symbols/families.csv) is\n// `48 8b 07 48 8b 80 {u32} ff e0`: it tail-calls slot K (a 32-bit offset) of its object's virtual table with the arguments it got.\n// One replacement per value of K.\n",
    'shared': '#include "virtual_call.h"\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    BB_TAIL_CALL return virtual_function<slot_{name}>(object)(object, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_calls_far_virtual_slot'] = {
    'header': '// Forwarding thunks: tail_calls_far_virtual_slot.\n',
    'shared': STDINT + '\n' + 'typedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\nstruct object_with_virtual_table {\n    const forwarded_function *virtual_table;\n};\n' + '',
    'per_value': 'enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object_with_virtual_table *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    return object->virtual_table[slot_{name} / sizeof(forwarded_function)](object, second, third, fourth, fifth, sixth);\n}}\n',
}
TEMPLATES['tail_jumps_through_far_virtual_slot'] = {
    'header': "// Forwarding thunks: every member of the tail_jumps_through_far_virtual_slot family (symbols/families.csv) is\n// `48 8b 07 ff a0 {u32}`: it tail-calls slot K (a 32-bit offset) of its object's virtual table with the arguments it got (`jmp [rax+K]`).\n// One replacement per value of K.\n",
    'shared': '#include "virtual_call.h"\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    BB_TAIL_CALL return virtual_function<slot_{name}>(object)(object, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_jumps_through_far_virtual_slot'] = {
    'header': ('// Forwarding thunks: tail_jumps_through_far_virtual_slot. The jump goes through the table entry itself, which this\n'
               '// compiler only folds when the call passes nothing but the object, so the slot takes no other argument.\n'),
    'shared': STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *);\n\nstruct object {\n    const method *virtual_table;\n};\n',
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object *object)\n{{\n'
                  '    return object->virtual_table[slot_{name} / sizeof(method)](object);\n}}\n'),
}
TEMPLATES['tail_jumps_through_table_with_second_argument'] = {
    'header': "// Forwarding thunks: every member of the tail_jumps_through_table_with_second_argument family (symbols/families.csv) is\n// `48 89 f8 48 89 f7 ff 60 {d8}`: it tail-calls entry K of the function table its first argument points at, with its second argument as that function's first and second.\n// One replacement per value of K.\n",
    'shared': '#include "virtual_call.h"\n',
    'per_value': 'constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *table, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n{{\n    void *receiver = reinterpret_cast<void *>(second);\n    BB_TAIL_CALL return table_entry<slot_{name}>(table)(receiver, second, third, fourth, fifth, sixth);\n}}\n',
}
MATCHING_TEMPLATES['tail_jumps_through_table_with_second_argument'] = {
    'header': '// Forwarding thunks: tail-call entry K of the table in the first argument with the second argument alone.\n',
    'shared': STDINT + '\ntypedef uint64_t (*entry)(uint64_t);\n',
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(const entry *table, uint64_t argument)\n{{\n'
                  '    return table[slot_{name} / sizeof(entry)](argument);\n}}\n'),
}


# The engine's deleting functions that hand an object back to the thread's allocator (a relative
# family with the class size as its parameter; game/engine/thread_allocator_free.h).
TEMPLATES['frees_object_through_thread_allocator'] = {
    'header': ('// Every member of frees_object_through_thread_allocator (symbols/families.csv) is a copy\n'
               '// of the same deleting function, reaching the same thread-local offset: it hands its\n'
               '// object to the sized free of the thread\'s allocator with the object\'s allocation size,\n'
               '// or its class size K when the object says size_default. One replacement per K.\n'),
    'shared': '#include "thread_allocator_free.h"\n',
    'per_value': ('constexpr uint32_t class_size_{name} = {value};\n'
                  'extern "C" uint64_t {symbol}(void *object)\n{{\n'
                  '    return engine::thread_allocator_free::free_object(object, class_size_{name});\n}}\n'),
}


# Engine objects that post an event to their delegate (a relative family with the event kind as
# its parameter; game/engine/delegate_event.h).
TEMPLATES['posts_event_to_delegate_at_0x50'] = {
    'header': ('// Every member of posts_event_to_delegate_at_0x50 (symbols/families.csv) is a copy of the\n'
               '// same function reaching the same stack guard: when the delegate at +0x50 is set, it\n'
               '// calls it with the event {K, a dword, a qword} and the delegate\'s context. One\n'
               '// replacement per event kind K.\n'),
    'shared': '#include "delegate_event.h"\n',
    'per_value': ('constexpr uint32_t event_kind_{name} = {value};\n'
                  'extern "C" void {symbol}(void *poster, uint64_t value, uint64_t data)\n{{\n'
                  '    engine::delegate_event::post(poster, event_kind_{name}, value, data);\n}}\n'),
}


# The thread allocator's sized deletes (the size K is the parameter; nothing for a null pointer).
TEMPLATES['deletes_sized_through_thread_allocator'] = {
    'header': ('// Every member of deletes_sized_through_thread_allocator (symbols/families.csv) is a copy\n'
               '// of the same sized delete, reaching the same thread-local offset: unless its pointer is\n'
               '// null, it hands it to the sized free of the thread\'s allocator with the size K. One\n'
               '// replacement per K.\n'),
    'shared': '#include "thread_allocator_free.h"\n',
    'per_value': ('constexpr uint32_t size_{name} = {value};\n'
                  'extern "C" void {symbol}(void *object)\n{{\n'
                  '    engine::thread_allocator_free::delete_sized(object, size_{name});\n}}\n'),
}


# The thread allocator's allocations of a fixed size K.
TEMPLATES['allocates_from_thread_allocator'] = {
    'header': ('// Every member of allocates_from_thread_allocator (symbols/families.csv) is a copy of the\n'
               '// same function, reaching the same thread-local offset: it allocates K bytes from the\n'
               '// thread\'s allocator. One replacement per K.\n'),
    'shared': '#include "thread_allocator_free.h"\n',
    'per_value': ('constexpr uint32_t size_{name} = {value};\n'
                  'extern "C" void *{symbol}()\n{{\n'
                  '    return engine::thread_allocator_free::allocate(size_{name});\n}}\n'),
}


# Constant setters (symbols/families.csv): the field K bytes into the object, or the first field,
# gets a fixed value instead of an argument. family: (width, C constant, instruction, value).
CONSTANT_FIELD_FAMILIES = {
    'stores_one_in_byte_field': ('byte', '1', 'mov byte [rdi+K], 1; ret', '1 (a flag set to true)'),
    'clears_byte_field': ('byte', '0', 'mov byte [rdi+K], 0; ret', '0 (a flag set to false)'),
    'clears_qword_field': ('qword', '0', 'mov qword [rdi+K], 0; ret', '0 (often a null pointer)'),
    'clears_dword_field': ('dword', '0', 'mov dword [rdi+K], 0; ret', '0'),
    'stores_one_in_dword_field': ('dword', '1', 'mov dword [rdi+K], 1; ret', '1'),
    'stores_all_bits_in_dword_field': ('dword', 'UINT32_MAX', 'mov dword [rdi+K], -1; ret', 'all bits set (-1, often "none")'),
    'stores_one_in_far_byte_field': ('byte', '1', 'mov byte [rdi+K], 1; ret', '1 (K: 0x80 or more)'),
    'clears_far_byte_field': ('byte', '0', 'mov byte [rdi+K], 0; ret', '0 (K: 0x80 or more)'),
}
CONSTANT_FIRST_FAMILIES = {
    'clears_first_qword': ('qword', '0', 'mov qword [rdi], 0; ret'),
    'clears_first_dword': ('dword', '0', 'mov dword [rdi], 0; ret'),
    'clears_first_byte': ('byte', '0', 'mov byte [rdi], 0; ret'),
}
for family, (width, constant, instruction, stored) in CONSTANT_FIELD_FAMILIES.items():
    field_type = FIELD_TYPES[width]
    TEMPLATES[family] = {
        'header': (f'// Constant setters: every member of the {family} family (symbols/families.csv)\n'
                   f'// is `{instruction}`: the field K bytes into the object gets {stored}.\n'
                   '// rax is left as it was. One replacement per offset K.\n'),
        'shared': '#include "object_field.h"\n',
        'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                      f'static_assert(field_is_at_offset<offset_{{name}}, {field_type}>);\n'
                      f'extern "C" void {{symbol}}(ObjectWithFieldAt<offset_{{name}}, {field_type}> *object)\n'
                      f'{{{{\n    object->field = {constant};\n}}}}\n'),
    }
    MATCHING_TEMPLATES[family] = {
        'header': f'// Constant setters: `{instruction}`. One function per offset K.\n',
        'shared': STDINT,
        'per_value': (field_struct(width)
                      + f'void {{symbol}}(struct object_with_{width}_at_{{name}} *object)\n'
                      f'{{{{\n    object->field = {constant};\n}}}}\n'),
    }
for family, (width, constant, instruction) in CONSTANT_FIRST_FAMILIES.items():
    MATCHING_TEMPLATES[family] = {
        'header': f'// First-field constant setters: `{instruction}`.\n',
        'shared': STDINT + '\n' + first_field(width),
        'single': (f'void {{symbol}}(struct object_starting_with_{width} *object)\n'
                   f'{{{{\n    object->first = {constant};\n}}}}\n'),
    }

# The far field families (symbols/families.csv, `{d32}`): the field getters and setters whose
# field is 0x80 bytes or more into the object, so the instruction has a 32-bit displacement.
# The bodies are the near family's; only the header differs.
FAR_FIELD_FAMILIES = {
    'reads_far_qword_field': ('reads_qword_field', 'mov rax, [rdi+K]; ret', '64-bit field getters'),
    'reads_far_dword_field': ('reads_dword_field', 'mov eax, [rdi+K]; ret', '32-bit field getters'),
    'reads_far_word_field': ('reads_word_field', 'movzx eax, word [rdi+K]; ret', '16-bit field getters'),
    'reads_far_byte_field': ('reads_byte_field', 'movzx eax, byte [rdi+K]; ret', '8-bit field getters'),
    'far_field_address': ('field_address', 'lea rax, [rdi+K]; ret', 'member and base addresses'),
    'writes_far_qword_field': ('writes_qword_field', 'mov [rdi+K], rsi; ret', '64-bit field setters'),
    'writes_far_dword_field': ('writes_dword_field', 'mov [rdi+K], esi; ret', '32-bit field setters'),
    'writes_far_word_field': ('writes_word_field', 'mov [rdi+K], si; ret', '16-bit field setters'),
    'writes_far_byte_field': ('writes_byte_field', 'mov [rdi+K], sil; ret', '8-bit field setters'),
}
for far, (near, instruction, what) in FAR_FIELD_FAMILIES.items():
    TEMPLATES[far] = {**TEMPLATES[near], 'header': (
        f'// {what[0].upper()}{what[1:]}, 0x80 bytes or more into the object: every member of the\n'
        f'// {far} family (symbols/families.csv) is `{instruction}` with a\n'
        '// 32-bit displacement K. The body is the near family\'s; one replacement per offset K.\n')}
    MATCHING_TEMPLATES[far] = {**MATCHING_TEMPLATES[near], 'header': (
        f'// {what[0].upper()}{what[1:]}, far: `{instruction}` with a 32-bit displacement K.\n'
        '// One function per offset K.\n')}

# Forwarding thunks through the member at +8 whose slot K is 0x80 bytes or more into the virtual
# table (a 32-bit displacement). The bodies are the near family's; only the header differs.
FAR_MEMBER_SLOT_FAMILIES = {
    'tail_calls_far_slot_of_member_at_8': ('tail_calls_member_at_8', '48 8b 7f 08 48 8b 07 48 8b 80 {d32} ff e0'),
    'tail_jumps_through_far_slot_of_member_at_8': ('tail_jumps_through_member_at_8', '48 8b 7f 08 48 8b 07 ff a0 {d32}'),
}
for far, (near, shape) in FAR_MEMBER_SLOT_FAMILIES.items():
    TEMPLATES[far] = {**TEMPLATES[near], 'header': (
        f'// Forwarding thunks: every member of the {far} family (symbols/families.csv) is\n'
        f'// `{shape}`: it tail-calls slot K (0x80 bytes or more into the virtual table, a 32-bit\n'
        '// displacement) of the object the pointer at +8 points at, with the other arguments it got.\n'
        '// The body is the near family\'s; one replacement per value of K.\n')}
    MATCHING_TEMPLATES[far] = {**MATCHING_TEMPLATES[near], 'header': (
        MATCHING_TEMPLATES[near]['header'].replace(near, far, 1))}
MATCHING_TEMPLATES['tail_calls_far_slot_of_member_at_8'] = {
    'header': ('// Forwarding thunks: tail_calls_far_slot_of_member_at_8, `48 8b 7f 08 48 8b 07 48 8b 80 {d32} ff e0`:\n'
               '// slot K (0x80 or more) of the virtual table of the object the pointer at +8 points at.\n'),
    'shared': (STDINT + '\ntypedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\n'
               'struct object_with_virtual_table {\n    const forwarded_function *virtual_table;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x8];\n    struct object_with_virtual_table *member;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\n'
                  'uint64_t {symbol}(const struct owner *owner, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    struct object_with_virtual_table *member = owner->member;\n'
                  '    return member->virtual_table[slot_{name} / sizeof(forwarded_function)](member, second, third, fourth, fifth, sixth);\n}}\n'),
}


# Null-guarded forwarding thunks and the big-endian reads through the member at +8.
TEMPLATES['null_checked_far_virtual_slot_call'] = {
    'header': ('// Forwarding thunks: every member of the null_checked_far_virtual_slot_call family\n'
               '// (symbols/families.csv) is `48 85 ff 74 0c 48 8b 07 48 8b 80 {d32} ff e0 c3`: when the object is\n'
               '// not null it tail-calls slot K (a 32-bit offset) of its virtual table with the arguments it got;\n'
               '// a null object returns at once (rax keeps the caller\'s). One replacement per value of K.\n'),
    'shared': ('#include "virtual_call.h"\n\n'
               'using ForwardedProcedure = void (*)(void *object, uint64_t second, uint64_t third, uint64_t fourth,\n'
               '                                    uint64_t fifth, uint64_t sixth);\n'),
    'per_value': ('constexpr std::size_t slot_{name} = {value};\n'
                  'extern "C" void {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    if (object == nullptr)\n        return;\n'
                  '    BB_TAIL_CALL return virtual_function<slot_{name}, ForwardedProcedure>(object)(object, second, third, fourth, fifth, sixth);\n}}\n'),
}
MATCHING_TEMPLATES['null_checked_far_virtual_slot_call'] = {
    'header': '// Forwarding thunks: null_checked_far_virtual_slot_call, skipped for a null object.\n',
    'shared': (STDINT + '\ntypedef void (*forwarded_procedure)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\n'
               'struct object_with_virtual_table {\n    const forwarded_procedure *virtual_table;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\n'
                  'void {symbol}(struct object_with_virtual_table *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    if (object)\n'
                  '        object->virtual_table[slot_{name} / sizeof(forwarded_procedure)](object, second, third, fourth, fifth, sixth);\n}}\n'),
}
TEMPLATES['null_checked_jump_through_member_at_0x10'] = {
    'header': ('// Forwarding thunks: every member of the null_checked_jump_through_member_at_0x10 family\n'
               '// (symbols/families.csv) is `48 8b 7f 10 48 85 ff 74 06 48 8b 07 ff 60 {d8} 31 c0 c3`: when the\n'
               '// pointer at +0x10 is set it tail-calls slot K of the object it points at (`jmp [rax+K]`), with the\n'
               '// other arguments it got; otherwise it returns 0. One replacement per value of K.\n'),
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 0x10;\n',
    'per_value': ('constexpr std::size_t slot_{name} = {value};\n'
                  'extern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    void *member = member_at<member_offset>(object);\n    if (member == nullptr)\n        return 0;\n'
                  '    BB_TAIL_CALL return virtual_function<slot_{name}>(member)(member, second, third, fourth, fifth, sixth);\n}}\n'),
}
MATCHING_TEMPLATES['null_checked_jump_through_member_at_0x10'] = {
    'header': ('// Forwarding thunks: null_checked_jump_through_member_at_0x10, 0 for a null member. The jump goes\n'
               '// through the table entry itself, which this compiler only folds when the call passes nothing but\n'
               '// the member, so the slot takes no other argument.\n'),
    'shared': (STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *);\n\nstruct object {\n    const method *virtual_table;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x10];\n    struct object *member;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(const struct owner *owner)\n{{\n'
                  '    struct object *member = owner->member;\n'
                  '    return member ? member->virtual_table[slot_{name} / sizeof(method)](member) : 0;\n}}\n'),
}
TEMPLATES['reads_big_endian_dword_through_member_at_8'] = {
    'header': ('// Big-endian reads: every member of the reads_big_endian_dword_through_member_at_8 family\n'
               '// (symbols/families.csv) is `48 8b 47 08 48 85 c0 74 06 0f 38 f0 40 {d8} c3 31 c0 c3`: the 32-bit\n'
               '// field K bytes into the record the pointer at +8 points at, stored big-endian and returned in host\n'
               '// order (`movbe`), or 0 when the pointer is null. One replacement per offset K.\n'),
    'shared': '#include "object_field.h"\n#include "virtual_call.h"\n\nconstexpr std::size_t record_offset = 8;\n',
    'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                  'using RecordWithFieldAt_{name} = ObjectWithFieldAt<offset_{name}, uint32_t>;\n'
                  'static_assert(field_is_at_offset<offset_{name}, uint32_t>);\n'
                  'extern "C" uint32_t {symbol}(const void *object)\n{{\n'
                  '    const auto *record = static_cast<const RecordWithFieldAt_{name} *>(member_at<record_offset>(object));\n'
                  '    return record == nullptr ? 0 : __builtin_bswap32(record->field);\n}}\n'),
}
MATCHING_TEMPLATES['reads_big_endian_dword_through_member_at_8'] = {
    'header': '// Big-endian reads through the record at +8, 0 for a null record. One function per offset K.\n',
    'shared': STDINT,
    'per_value': ('enum {{ offset_{name} = {value} }};\n'
                  'struct record_with_big_endian_dword_at_{name} {{\n    uint8_t unknown_before_field[offset_{name}];\n'
                  '    uint32_t big_endian_value;\n}} __attribute__((packed));\n'
                  'struct owner_of_record_{name} {{\n    uint8_t unknown_0x0[0x8];\n'
                  '    const struct record_with_big_endian_dword_at_{name} *record;\n}};\n'
                  'uint32_t {symbol}(const struct owner_of_record_{name} *owner)\n{{\n'
                  '    return owner->record ? __builtin_bswap32(owner->record->big_endian_value) : 0;\n}}\n'),
}


# Batch 28: holder chains, small record initializers, array element addresses, counters, vector
# copies and thunks that change one argument.
TEMPLATES['null_checked_call_through_holder_at_0x40'] = {
    'header': ('// Forwarding thunks: every member of the null_checked_call_through_holder_at_0x40 family\n'
               '// (symbols/families.csv) reads the holder at +0x40 and the object it holds (its first field),\n'
               '// returns 0 when either is null, and otherwise tail-calls slot K of that object\'s virtual table\n'
               '// with the other arguments it got. One replacement per value of K.\n'),
    'shared': ('#include "virtual_call.h"\n\nconstexpr std::size_t holder_offset = 0x40;\n'
               'constexpr std::size_t held_object_offset = 0;\n'),
    'per_value': ('constexpr std::size_t slot_{name} = {value};\n'
                  'extern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    void *holder = member_at<holder_offset>(object);\n    if (holder == nullptr)\n        return 0;\n'
                  '    void *held = member_at<held_object_offset>(holder);\n    if (held == nullptr)\n        return 0;\n'
                  '    BB_TAIL_CALL return virtual_function<slot_{name}>(held)(held, second, third, fourth, fifth, sixth);\n}}\n'),
}
MATCHING_TEMPLATES['null_checked_call_through_holder_at_0x40'] = {
    'header': '// Forwarding thunks through the object held at +0x40, 0 when the holder or the object is null.\n',
    'shared': (STDINT + '\ntypedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\n'
               'struct object_with_virtual_table {\n    const forwarded_function *virtual_table;\n};\n\n'
               'struct holder {\n    struct object_with_virtual_table *held;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x40];\n    struct holder *holder;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\n'
                  'uint64_t {symbol}(const struct owner *owner, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    struct holder *holder = owner->holder;\n    if (!holder)\n        return 0;\n'
                  '    struct object_with_virtual_table *held = holder->held;\n    if (!held)\n        return 0;\n'
                  '    return held->virtual_table[slot_{name} / sizeof(forwarded_function)](held, second, third, fourth, fifth, sixth);\n}}\n'),
}

MATCHING_TEMPLATES['resets_pointer_count_and_index'] = {
    'header': '// Reset a record to a null pointer, a zero count and no index (all bits set).\n',
    'shared': STDINT + '\nstruct pointer_count_index {\n    void *pointer;\n    uint32_t count;\n    uint32_t index;\n};\n',
    'single': ('void {symbol}(struct pointer_count_index *record)\n{{\n'
               '    record->pointer = 0;\n    record->count = 0;\n    record->index = UINT32_MAX;\n}}\n'),
}

MATCHING_TEMPLATES['clears_three_qwords'] = {
    'header': '// Clear the first three 64-bit fields, last first.\n',
    'shared': STDINT + '\nstruct three_qwords {\n    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n};\n',
    'single': ('void {symbol}(struct three_qwords *object)\n{{\n'
               '    object->third = 0;\n    object->second = 0;\n    object->first = 0;\n}}\n'),
}

MATCHING_TEMPLATES['copies_two_vectors_from_pointer_at_0x10'] = {
    'header': '// Copy the two vectors the pointer at +0x10 points at into the result, one vector at a time.\n',
    'shared': (STDINT + '\n#define VECTOR4_BYTES 16\ntypedef float vector4 __attribute__((vector_size(VECTOR4_BYTES)));\n\n'
               'struct vector_pair {\n    vector4 first;\n    vector4 second;\n};\n\n'
               'struct owner_of_vector_pair {\n    uint8_t unknown_0x0[0x10];\n    const struct vector_pair *pair;\n};\n'),
    'single': ('struct vector_pair *{symbol}(struct vector_pair *result, const struct owner_of_vector_pair *owner)\n{{\n'
               '    const struct vector_pair *pair = owner->pair;\n    result->first = pair->first;\n'
               '    result->second = pair->second;\n    return result;\n}}\n'),
}

TEMPLATES['element_address_in_array_at_first_field'] = {
    'header': ('// Every member of element_address_in_array_at_first_field (symbols/families.csv) is\n'
               '// `movsxd rax, esi; shl rax, K; add rax, [rdi]; ret`: the address of element `index` (signed\n'
               '// 32-bit) of the array the first field points at, elements of 2^K bytes. One replacement per K.\n'),
    'shared': '#include <cstddef>\n#include <cstdint>\n\nstruct ArrayAtFirstField {\n    uint8_t *elements;\n};\n',
    'per_value': ('constexpr std::ptrdiff_t element_size_{name} = std::ptrdiff_t{{1}} << {value};\n'
                  'extern "C" uint8_t *{symbol}(const ArrayAtFirstField *array, int32_t index)\n{{\n'
                  '    return array->elements + index * element_size_{name};\n}}\n'),
}
MATCHING_TEMPLATES['element_address_in_array_at_first_field'] = {
    'header': '// Address of a signed-indexed element of 2^K bytes in the array the first field points at.\n',
    'shared': STDINT,
    'per_value': ('enum {{ element_shift_{name} = {value} }};\n'
                  'struct element_{name} {{\n    uint8_t bytes[1 << element_shift_{name}];\n}};\n'
                  'struct array_of_element_{name} {{\n    struct element_{name} *elements;\n}};\n'
                  'struct element_{name} *{symbol}(const struct array_of_element_{name} *array, int32_t index)\n{{\n'
                  '    return &array->elements[index];\n}}\n'),
}

for family, width_word in (('counts_up_dword_field', 'an 8-bit'), ('counts_up_far_dword_field', 'a 32-bit')):
    TEMPLATES[family] = {
        'header': (f'// Counters: every member of the {family} family (symbols/families.csv) is\n'
                   f'// `inc dword [rdi+K]; ret` with {width_word} displacement K: the 32-bit field K bytes\n'
                   '// into the object counts up by one (wrapping). rax is left as it was. One replacement per K.\n'),
        'shared': '#include "object_field.h"\n',
        'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                      'static_assert(field_is_at_offset<offset_{name}, uint32_t>);\n'
                      'extern "C" void {symbol}(ObjectWithFieldAt<offset_{name}, uint32_t> *object)\n'
                      '{{\n    object->field++;\n}}\n'),
    }
    MATCHING_TEMPLATES[family] = {
        'header': f'// Counters: `inc dword [rdi+K]; ret` ({width_word[width_word.index(" ") + 1:]} K). One function per offset K.\n',
        'shared': STDINT,
        'per_value': (field_struct('dword')
                      + 'void {symbol}(struct object_with_dword_at_{name} *object)\n{{\n    object->field++;\n}}\n'),
    }

TEMPLATES['copies_dword_field_into_result'] = {
    'header': ('// Every member of copies_dword_field_into_result (symbols/families.csv) is\n'
               '// `mov eax, [rsi+K]; mov [rdi], eax; mov rax, rdi; ret`: a 32-bit value returned through the\n'
               '// result pointer (a class the ABI returns in memory), copied from the field K bytes into the\n'
               '// second argument. One replacement per offset K.\n'),
    'shared': '#include "object_field.h"\n',
    'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                  'static_assert(field_is_at_offset<offset_{name}, uint32_t>);\n'
                  'extern "C" uint32_t *{symbol}(uint32_t *result, const ObjectWithFieldAt<offset_{name}, uint32_t> *object)\n'
                  '{{\n    *result = object->field;\n    return result;\n}}\n'),
}
MATCHING_TEMPLATES['copies_dword_field_into_result'] = {
    'header': '// Copy the 32-bit field at K of the second argument into the result and return the result.\n',
    'shared': STDINT,
    'per_value': (field_struct('dword')
                  + 'uint32_t *{symbol}(uint32_t *result, const struct object_with_dword_at_{name} *object)\n'
                    '{{\n    *result = object->field;\n    return result;\n}}\n'),
}

TEMPLATES['null_checked_dword_through_member_at_8'] = {
    'header': ('// Every member of null_checked_dword_through_member_at_8 (symbols/families.csv) returns the\n'
               '// 32-bit field K bytes into the record the pointer at +8 points at, or 0 when that pointer is\n'
               '// null. One replacement per offset K.\n'),
    'shared': '#include "object_field.h"\n#include "virtual_call.h"\n\nconstexpr std::size_t record_offset = 8;\n',
    'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                  'using RecordWithFieldAt_{name} = ObjectWithFieldAt<offset_{name}, uint32_t>;\n'
                  'static_assert(field_is_at_offset<offset_{name}, uint32_t>);\n'
                  'extern "C" uint32_t {symbol}(const void *object)\n{{\n'
                  '    const auto *record = static_cast<const RecordWithFieldAt_{name} *>(member_at<record_offset>(object));\n'
                  '    return record == nullptr ? 0 : record->field;\n}}\n'),
}
MATCHING_TEMPLATES['null_checked_dword_through_member_at_8'] = {
    'header': '// The 32-bit field at K of the record at +8, 0 for a null record. One function per offset K.\n',
    'shared': STDINT,
    'per_value': ('enum {{ offset_{name} = {value} }};\n'
                  'struct record_with_dword_at_{name} {{\n    uint8_t unknown_before_field[offset_{name}];\n'
                  '    uint32_t value;\n}} __attribute__((packed));\n'
                  'struct owner_of_record_{name} {{\n    uint8_t unknown_0x0[0x8];\n'
                  '    const struct record_with_dword_at_{name} *record;\n}};\n'
                  'uint32_t {symbol}(const struct owner_of_record_{name} *owner)\n{{\n'
                  '    return owner->record ? owner->record->value : 0;\n}}\n'),
}

for family, width_word in (('writes_vector_field', 'an 8-bit'), ('writes_far_vector_field', 'a 32-bit')):
    TEMPLATES[family] = {
        'header': (f'// Vector setters: every member of the {family} family (symbols/families.csv) is\n'
                   f'// `vmovaps xmm0, [rsi]; vmovaps [rdi+K], xmm0; ret` with {width_word} displacement K: the\n'
                   '// 16-byte aligned vector K bytes into the object gets the one the second argument points at.\n'
                   '// rax is left as it was. One replacement per offset K.\n'),
        'shared': ('#include <cstddef>\n#include <cstdint>\n\nstruct alignas(16) Vector4 {\n    float lanes[4];\n};\n\n'
                   'template <std::size_t Offset>\nstruct ObjectWithVectorAt {\n'
                   '    static_assert(Offset % alignof(Vector4) == 0, "the vector field is 16-byte aligned");\n'
                   '    uint8_t unknown_before_field[Offset];\n    Vector4 field;\n};\n'),
        'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                      'static_assert(offsetof(ObjectWithVectorAt<offset_{name}>, field) == offset_{name});\n'
                      'extern "C" void {symbol}(ObjectWithVectorAt<offset_{name}> *object, const Vector4 *value)\n'
                      '{{\n    object->field = *value;\n}}\n'),
    }
    MATCHING_TEMPLATES[family] = {
        'header': f'// Vector setters: `vmovaps [rdi+K], xmm0` from [rsi] ({width_word[width_word.index(" ") + 1:]} K). One function per offset K.\n',
        'shared': STDINT + '\n#define VECTOR4_BYTES 16\ntypedef float vector4 __attribute__((vector_size(VECTOR4_BYTES)));\n',
        'per_value': ('enum {{ offset_{name} = {value} }};\n'
                      'struct object_with_vector_at_{name} {{\n    uint8_t unknown_before_field[offset_{name}];\n'
                      '    vector4 field;\n}};\n'
                      'void {symbol}(struct object_with_vector_at_{name} *object, const vector4 *value)\n'
                      '{{\n    object->field = *value;\n}}\n'),
    }

TEMPLATES['passes_zero_to_member_at_8_slot'] = {
    'header': ('// Forwarding thunks: every member of the passes_zero_to_member_at_8_slot family\n'
               '// (symbols/families.csv) is `48 8b 7f 08 48 8b 07 48 8b 40 {d8} 31 f6 ff e0`: it tail-calls slot\n'
               '// K of the object the pointer at +8 points at with 0 as the second argument and the other\n'
               '// arguments it got. One replacement per value of K.\n'),
    'shared': '#include "virtual_call.h"\n\nconstexpr std::size_t member_offset = 8;\n',
    'per_value': ('constexpr std::size_t slot_{name} = {value};\n'
                  'extern "C" uint64_t {symbol}(void *object, uint64_t, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    void *member = member_at<member_offset>(object);\n'
                  '    BB_TAIL_CALL return virtual_function<slot_{name}>(member)(member, 0, third, fourth, fifth, sixth);\n}}\n'),
}
MATCHING_TEMPLATES['passes_zero_to_member_at_8_slot'] = {
    'header': '// Forwarding thunks: slot K of the member at +8, its second argument 0.\n',
    'shared': (STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *, uint64_t);\n\n'
               'struct object {\n    const method *virtual_table;\n};\n\n'
               'struct owner {\n    uint8_t unknown_0x0[0x8];\n    struct object *member;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(const struct owner *owner)\n{{\n'
                  '    return owner->member->virtual_table[slot_{name} / sizeof(method)](owner->member, 0);\n}}\n'),
}

TEMPLATES['passes_bool_to_virtual_slot'] = {
    'header': ('// Forwarding thunks: every member of the passes_bool_to_virtual_slot family (symbols/families.csv)\n'
               '// is `48 8b 07 48 8b 40 {d8} 0f b6 d2 ff e0`: it tail-calls slot K of its object\'s virtual table\n'
               '// with the low byte of its third argument (a bool) zero-extended and the other arguments it got.\n'
               '// One replacement per value of K.\n'),
    'shared': '#include "virtual_call.h"\n',
    'per_value': ('constexpr std::size_t slot_{name} = {value};\n'
                  'extern "C" uint64_t {symbol}(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)\n'
                  '{{\n    const uint64_t flag = static_cast<uint8_t>(third);\n'
                  '    BB_TAIL_CALL return virtual_function<slot_{name}>(object)(object, second, flag, fourth, fifth, sixth);\n}}\n'),
}
MATCHING_TEMPLATES['passes_bool_to_virtual_slot'] = {
    'header': '// Forwarding thunks: slot K of the object\'s own table with a bool third argument.\n',
    'shared': (STDINT + '\nstruct object;\ntypedef uint64_t (*method)(struct object *, uint64_t, _Bool);\n\n'
               'struct object {\n    const method *virtual_table;\n};\n'),
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct object *object, uint64_t second, _Bool flag)\n{{\n'
                  '    return object->virtual_table[slot_{name} / sizeof(method)](object, second, flag);\n}}\n'),
}


# Batch 29: stream readers and the level request.

MATCHING_TEMPLATES['reads_byte_from_stream_source'] = {
    'header': '// Stream read of 1 byte(s): slot 0x58 of the source at +0x10 into the value, position +1.\n',
    'shared': (STDINT + '\nstruct source;\ntypedef uint8_t (*read_method)(struct source *source);\n\n'
               'struct source {\n    const read_method *virtual_table;\n};\n\n'
               'struct stream_reader {\n    uint8_t unknown_0x0[0x10];\n    struct source *source;\n    uint32_t position;\n'
               '    uint8_t unknown_0x1c[0x3c];\n    _Bool failed;\n};\n\nenum { read_slot = 0x58 };\n'),
    'single': ('_Bool {symbol}(struct stream_reader *reader, uint8_t *value)\n{{\n'
               '    reader->failed = 0;\n'
               '    *value = reader->source->virtual_table[read_slot / sizeof(read_method)](reader->source);\n'
               '    reader->position += sizeof *value;\n    return 1;\n}}\n'),
}

MATCHING_TEMPLATES['reads_word_from_stream_source'] = {
    'header': '// Stream read of 2 byte(s): slot 0x60 of the source at +0x10 into the value, position +2.\n',
    'shared': (STDINT + '\nstruct source;\ntypedef uint16_t (*read_method)(struct source *source);\n\n'
               'struct source {\n    const read_method *virtual_table;\n};\n\n'
               'struct stream_reader {\n    uint8_t unknown_0x0[0x10];\n    struct source *source;\n    uint32_t position;\n'
               '    uint8_t unknown_0x1c[0x3c];\n    _Bool failed;\n};\n\nenum { read_slot = 0x60 };\n'),
    'single': ('_Bool {symbol}(struct stream_reader *reader, uint16_t *value)\n{{\n'
               '    reader->failed = 0;\n'
               '    *value = reader->source->virtual_table[read_slot / sizeof(read_method)](reader->source);\n'
               '    reader->position += sizeof *value;\n    return 1;\n}}\n'),
}

MATCHING_TEMPLATES['reads_dword_from_stream_source'] = {
    'header': '// Stream read of 4 byte(s): slot 0x68 of the source at +0x10 into the value, position +4.\n',
    'shared': (STDINT + '\nstruct source;\ntypedef uint32_t (*read_method)(struct source *source);\n\n'
               'struct source {\n    const read_method *virtual_table;\n};\n\n'
               'struct stream_reader {\n    uint8_t unknown_0x0[0x10];\n    struct source *source;\n    uint32_t position;\n'
               '    uint8_t unknown_0x1c[0x3c];\n    _Bool failed;\n};\n\nenum { read_slot = 0x68 };\n'),
    'single': ('_Bool {symbol}(struct stream_reader *reader, uint32_t *value)\n{{\n'
               '    reader->failed = 0;\n'
               '    *value = reader->source->virtual_table[read_slot / sizeof(read_method)](reader->source);\n'
               '    reader->position += sizeof *value;\n    return 1;\n}}\n'),
}

MATCHING_TEMPLATES['reads_qword_from_stream_source'] = {
    'header': '// Stream read of 8 byte(s): slot 0x70 of the source at +0x10 into the value, position +8.\n',
    'shared': (STDINT + '\nstruct source;\ntypedef uint64_t (*read_method)(struct source *source);\n\n'
               'struct source {\n    const read_method *virtual_table;\n};\n\n'
               'struct stream_reader {\n    uint8_t unknown_0x0[0x10];\n    struct source *source;\n    uint32_t position;\n'
               '    uint8_t unknown_0x1c[0x3c];\n    _Bool failed;\n};\n\nenum { read_slot = 0x70 };\n'),
    'single': ('_Bool {symbol}(struct stream_reader *reader, uint64_t *value)\n{{\n'
               '    reader->failed = 0;\n'
               '    *value = reader->source->virtual_table[read_slot / sizeof(read_method)](reader->source);\n'
               '    reader->position += sizeof *value;\n    return 1;\n}}\n'),
}

TEMPLATES['requests_level_at_most_k_on_flagged_event'] = {
    'header': ('// Level requests: every member of the requests_level_at_most_k_on_flagged_event family\n'
               '// (symbols/families.csv) acts only when its owner is enabled (+0x68), the third argument is 0 and\n'
               '// the event (second argument) has flag 0x10 at +0x3d: then a level at +0xc4 of at most K\n'
               '// (unsigned) is requested, which sets the flag at +0xc0 and stores the level again (an inline\n'
               '// setter; the original keeps the store). One replacement per K.\n'),
    'shared': ('#include <cstddef>\n#include <cstdint>\n\nnamespace {\n\n'
               'struct Event {\n    uint8_t unknown_0x0[0x3d];\n    uint8_t flags;\n};\n\n'
               'constexpr uint8_t requesting_event = 0x10;\n\n'
               'struct LevelOwner {\n    uint8_t unknown_0x0[0x68];\n    bool enabled;\n    uint8_t unknown_0x69[0x57];\n'
               '    bool requested;\n    uint8_t unknown_0xc1[0x3];\n    uint32_t level;\n};\n'
               'static_assert(offsetof(LevelOwner, requested) == 0xc0);\nstatic_assert(offsetof(LevelOwner, level) == 0xc4);\n\n'
               'void request_level(LevelOwner *owner, uint32_t level)\n{\n'
               '    owner->requested = true;\n    owner->level = level;\n}\n\n} // namespace\n'),
    'per_value': ('constexpr uint32_t highest_level_{name} = {value};\n'
                  'extern "C" void {symbol}(LevelOwner *owner, const Event *event, int32_t handled)\n{{\n'
                  '    if (!owner->enabled || handled != 0 || (event->flags & requesting_event) == 0)\n        return;\n'
                  '    const uint32_t level = owner->level;\n'
                  '    if (level <= highest_level_{name})\n        request_level(owner, level);\n}}\n'),
}
MATCHING_TEMPLATES['requests_level_at_most_k_on_flagged_event'] = {
    'header': ('// Level requests: when enabled, the third argument is 0 and the event has flag 0x10, a level of at most\n'
               '// K is requested (the flag at +0xc0 set and the level stored again, as an inline setter does).\n'),
    'shared': (STDINT + '\nstruct event {\n    uint8_t unknown_0x0[0x3d];\n    uint8_t flags;\n};\n\nenum { requesting_event = 0x10 };\n\n'
               'struct level_owner {\n    uint8_t unknown_0x0[0x68];\n    _Bool enabled;\n    uint8_t unknown_0x69[0x57];\n'
               '    _Bool requested;\n    uint8_t unknown_0xc1[0x3];\n    uint32_t level;\n};\n\n'
               'static inline void request_level(struct level_owner *owner, uint32_t level)\n{\n'
               '    owner->requested = 1;\n    owner->level = level;\n}\n'),
    'per_value': ('enum {{ highest_level_{name} = {value} }};\n'
                  'void {symbol}(struct level_owner *owner, const struct event *event, int32_t handled)\n{{\n'
                  '    if (owner->enabled && !handled && (event->flags & requesting_event)) {{\n'
                  '        uint32_t level = owner->level;\n'
                  '        if (level <= highest_level_{name})\n            request_level(owner, level);\n    }}\n}}\n'),
}





def matching_suffix(family: str) -> str:
    """A matching source is C unless its template says 'suffix': '.cpp' (C++11, for a family whose
    original uses a C++ construct such as a pointer to member function)."""
    return MATCHING_TEMPLATES.get(family, {}).get('suffix', '.c')


def matching_path(root: str, family: dict) -> str:
    return os.path.join(root, 'game', 'matching', family['system'], family['family'] + matching_suffix(family['family']))


# Tagging constructors and reads through the pointer at +8 (symbols/families.csv); the small exact
# records of the same change are in game/leaf/small_objects.cpp.
TEMPLATES['stores_constant_in_first_dword_returning_object'] = {
    'header': ('// Tagging constructors: every member of the stores_constant_in_first_dword_returning_object\n'
               '// family (symbols/families.csv) is `mov dword [rdi], imm32; mov rax, rdi; ret`: the first\n'
               '// dword (a type or kind tag) gets the constant and the object comes back.\n'),
    'shared': '#include <cstdint>\n\nstruct ObjectStartingWithTag {\n    uint32_t tag;\n};\n',
    'per_value': ('constexpr uint32_t tag_{name} = {value};\n'
                  'extern "C" ObjectStartingWithTag *{symbol}(ObjectStartingWithTag *object)\n'
                  '{{\n    object->tag = tag_{name};\n    return object;\n}}\n'),
}
POINTER_AT_8 = ('#include "object_field.h"\n\n'
                'template <typename Target>\nstruct ObjectPointingAt {\n    uint64_t unknown_before_pointer;\n'
                '    Target *target;\n};\n')
for family, (field_type, returns, body, what) in {
        'reads_dword_through_pointer_at_8': ('uint32_t', 'uint64_t', 'return object->target->field;',
                                             'the dword K bytes into the object that the pointer at +8 points at'),
        'reads_qword_through_pointer_at_8': ('uint64_t', 'uint64_t', 'return object->target->field;',
                                             'the qword K bytes into the object that the pointer at +8 points at'),
        'address_through_pointer_at_8': ('uint8_t', 'uint8_t *', 'return &object->target->field;',
                                         'the address K bytes into the object that the pointer at +8 points at'),
}.items():
    TEMPLATES[family] = {
        'header': (f'// Every member of the {family} family (symbols/families.csv) returns\n'
                   f'// {what}. One replacement per offset K.\n'),
        'shared': POINTER_AT_8,
        'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                      f'static_assert(field_is_at_offset<offset_{{name}}, {field_type}>);\n'
                      f'extern "C" {returns} {{symbol}}(const ObjectPointingAt<ObjectWithFieldAt<offset_{{name}}, {field_type}>> *object)\n'
                      f'{{{{\n    {body}\n}}}}\n'),
    }
    width = {'uint32_t': 'dword', 'uint64_t': 'qword', 'uint8_t': 'byte'}[field_type]
    c_returns = 'uint8_t *' if field_type == 'uint8_t' else field_type
    MATCHING_TEMPLATES[family] = {
        'header': f'// Reads through the pointer at +8: {what}.\n',
        'shared': STDINT,
        'per_value': (field_struct(width)
                      + 'struct object_pointing_at_{name} {{\n    uint64_t unknown_before_pointer;\n'
                      f'    struct object_with_{width}_at_{{name}} *target;\n}}}};\n'
                      f'{c_returns} {{symbol}}(const struct object_pointing_at_{{name}} *object)\n'
                      f'{{{{\n    {body}\n}}}}\n'),
    }
MATCHING_TEMPLATES['counts_up_dword_of_second_argument'] = {
    'header': '// Counters on the second argument: `test rsi, rsi; jz; inc dword [rsi+K]; mov rax, rsi; ret`.\n',
    'shared': STDINT,
    'per_value': (field_struct('dword')
                  + 'void *{symbol}(void *owner, struct object_with_dword_at_{name} *object)\n'
                  '{{\n    (void)owner;\n    if (object)\n        ++object->field;\n    return object;\n}}\n'),
}
MATCHING_TEMPLATES['stores_constant_in_first_dword_returning_object'] = {
    'header': '// Tagging constructors: `mov dword [rdi], imm32; mov rax, rdi; ret`.\n',
    'shared': STDINT + '\nstruct object_starting_with_tag {\n    uint32_t tag;\n};\n',
    'per_value': ('static const uint32_t tag_{name} = {value}u;\n'
                  'struct object_starting_with_tag *{symbol}(struct object_starting_with_tag *object)\n'
                  '{{\n    object->tag = tag_{name};\n    return object;\n}}\n'),
}
MATCHING_TEMPLATES['returns_all_bits'] = {
    'header': '// Functions that return -1: `mov rax, -1; ret`.\n',
    'shared': '',
    'single': 'long long {symbol}(void)\n{{\n    return -1;\n}}\n',
}
MATCHING_TEMPLATES['resets_first_qword_returning_object'] = {
    'header': '// Resetting constructors: `mov qword [rdi], 0; mov rax, rdi; ret`.\n',
    'shared': STDINT + '\nstruct object_starting_with_qword {\n    uint64_t first;\n};\n',
    'single': ('struct object_starting_with_qword *{symbol}(struct object_starting_with_qword *object)\n'
               '{{\n    object->first = 0;\n    return object;\n}}\n'),
}
MATCHING_TEMPLATES['adjusts_pointer_at_8_unless_null'] = {
    'header': '// Null-safe base adjustments: the pointer at +8 plus 0xd0, or null.\n',
    'shared': (STDINT + '\n/* The owner\'s layout is not known, only the offset of its base-class subobject. */\n'
               'struct owner;\n\n#define OWNER_BASE_SUBOBJECT 0xd0\n\n'
               'struct object_pointing_at_owner {\n    uint64_t unknown_before_pointer;\n    struct owner *owner;\n};\n'),
    'single': ('void *{symbol}(const struct object_pointing_at_owner *object)\n'
               '{{\n    return object->owner ? (uint8_t *)object->owner + OWNER_BASE_SUBOBJECT : 0;\n}}\n'),
}
MATCHING_TEMPLATES['reads_wide_string_text_at_0x30'] = {
    'header': '// Return the text of the wide string at +8 of what +0x30 points at.\n',
    'shared': WIDE_STRING_READER + ('\nstruct string_at_8 {\n    uint64_t unknown_0x0;\n    struct wide_string string;\n};\n\n'
                                   'struct object_with_wide_string {\n    uint8_t unknown_0x0[0x30];\n    const struct string_at_8 *string;\n};\n'),
    'single': ('const uint16_t *{symbol}(const struct object_with_wide_string *object)\n{{\n'
               '    return wide_string_text(&object->string->string);\n}}\n'),
}
BIT_FIELDS = (STDINT + '\nenum { low_bits = 10, middle_bits = 18, top_bits = 4 };\n\n'
              'struct packed_bits {\n    uint32_t low : low_bits;\n    uint32_t middle : middle_bits;\n'
              '    uint32_t top : top_bits;\n};\n')
MATCHING_TEMPLATES['writes_top_four_bits_of_first_dword'] = {
    'header': '// Replace the top four bits of the first dword with the value, keeping the low 28.\n',
    'shared': STDINT + '\nenum { top_shift = 28, kept_bits = 0x0fffffff };\n',
    'single': ('void {symbol}(uint32_t *word, uint32_t value)\n{{\n'
               '    *word = (*word & kept_bits) | (value << top_shift);\n}}\n'),
}
MATCHING_TEMPLATES['writes_low_ten_bits_of_first_dword'] = {
    'header': '// Replace the low ten bits of the first dword with those of the value, keeping the rest.\n',
    'shared': STDINT + '\nenum { low_bits = 0x3ff };\n',
    'single': ('void {symbol}(uint32_t *word, uint32_t value)\n{{\n'
               '    *word = (*word & ~(uint32_t)low_bits) | (value & low_bits);\n}}\n'),
}
MATCHING_TEMPLATES['packs_first_dword_from_two_bit_fields'] = {
    'header': '// Bit-field packers: bits 0..9 and 28..31 of the first dword, the middle clear.\n',
    'shared': BIT_FIELDS,
    'single': ('void {symbol}(struct packed_bits *bits, uint32_t low, uint32_t top)\n'
               '{{\n    struct packed_bits packed = {{low, 0, top}};\n    *bits = packed;\n}}\n'),
}


def matching_source(family: dict) -> str:
    """The matching source relative to the repository, as symbols/families/<family>.matching.csv names it."""
    return f"game/matching/{family['system']}/{family['family']}{matching_suffix(family['family'])}"


def matching_flags(family: str, default: str) -> str:
    """The flag set (tools/match.py FLAG_SETS) a family's matching source compiles with: its
    template's 'flags', for a family whose original checks the stack canary (ps4-o2-sspall), else
    DEFAULT."""
    return MATCHING_TEMPLATES.get(family, {}).get('flags', default)


def matching_function(family: str, symbol: str) -> str:
    """The compiled function tools/match.py compares with the members: SYMBOL, unless the family's
    template names the function the compiler emits under its own name ('function'), such as the
    __cxx_global_var_init of a static object's dynamic initialization."""
    return MATCHING_TEMPLATES.get(family, {}).get('function', symbol)


def matching_symbol_names(family: str) -> dict[str, str]:
    """{name in the compiled object: repository name} for the symbols the compiler names itself in a
    family's matching source ('symbol_names'): a static member's mangled object and guard, the
    destructor it registers and __dso_handle. tools/match.py resolves each through the repository
    name, so every reference is still checked against the address the repository gives it."""
    return MATCHING_TEMPLATES.get(family, {}).get('symbol_names', {})

# Delegate calls (symbols/families.csv; replacements in game/leaf/delegates.cpp).
def delegate_call_shared(handler_parameters: str, record_fields: str, argument_fields: str = '',
                         returns: str = 'void') -> str:
    """The C++ declarations of a delegate-call family: a delegate is an object and a pointer to one of its
    member functions (the handler); bound() is the check that both are set. Calling through the pointer to
    member lets the compiler load the handler as one value, as the originals do."""
    text = (STDINT + '\nstruct Listener;\n'
            f'typedef {returns} (Listener::*Handler)({handler_parameters});\n\n'
            'struct Delegate {\n    Listener *object;\n    Handler handler;\n};\n\n'
            'static inline bool bound(const Delegate &delegate)\n{\n'
            '    return delegate.handler != 0 && delegate.object != 0;\n}\n\n'
            f'struct Record {{\n{record_fields}}};\n')
    if argument_fields:
        text += f'\nstruct Argument {{\n{argument_fields}}};\n'
    return text


MATCHING_TEMPLATES['calls_delegate_with_argument_field_0x10'] = {
    'header': '// Delegate calls: when the delegate at +8 is bound, call it with the qword at +0x10 of the second argument and the dword at +0x28.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t value, uint32_t context',
                                   '    char unknown_0x0[0x8];\n    Delegate delegate;\n    char unknown_0x20[0x8];\n    uint32_t context;\n',
                                   '    char unknown_0x0[0x10];\n    uint64_t value;\n'),
    'single': ('extern "C" void {symbol}(const Record *record, const Argument *argument)\n{{\n'
               '    if (bound(record->delegate))\n'
               '        (record->delegate.object->*record->delegate.handler)(argument->value, record->context);\n}}\n'),
}
MATCHING_TEMPLATES['calls_delegate_with_argument_field_8'] = {
    'header': '// Delegate calls: when the delegate at +8 is bound, call it with the qword at +8 of the second argument and the dword at +0x28.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t value, uint32_t context',
                                   '    char unknown_0x0[0x8];\n    Delegate delegate;\n    char unknown_0x20[0x8];\n    uint32_t context;\n',
                                   '    char unknown_0x0[0x8];\n    uint64_t value;\n'),
    'single': ('extern "C" void {symbol}(const Record *record, const Argument *argument)\n{{\n'
               '    if (bound(record->delegate))\n'
               '        (record->delegate.object->*record->delegate.handler)(argument->value, record->context);\n}}\n'),
}
MATCHING_TEMPLATES['calls_delegate_with_dword_at_0x20'] = {
    'header': '// Delegate calls: when the delegate at +8 is bound, call it with the dword at +0x20.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint32_t context',
                                   '    char unknown_0x0[0x8];\n    Delegate delegate;\n    uint32_t context;\n'),
    'single': ('extern "C" void {symbol}(const Record *record)\n{{\n'
               '    if (bound(record->delegate))\n'
               '        (record->delegate.object->*record->delegate.handler)(record->context);\n}}\n'),
}
MATCHING_TEMPLATES['calls_delegate_at_0x18_with_dword_at_0x40'] = {
    'header': '// Delegate calls: when the delegate at +0x18 has a handler, call it with the second argument and the dword at +0x40.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t value, uint32_t context',
                                   '    char unknown_0x0[0x18];\n    Delegate delegate;\n    char unknown_0x30[0x10];\n    uint32_t context;\n'),
    'single': ('extern "C" void {symbol}(const Record *record, uint64_t value)\n{{\n'
               '    if (record->delegate.handler)\n'
               '        (record->delegate.object->*record->delegate.handler)(value, record->context);\n}}\n'),
}
MATCHING_TEMPLATES['calls_flagged_delegate_with_dword_at_0x18'] = {
    'header': '// Delegate calls: when the flag 0x40 at +0xb is set, call the handler at +0x20 on the object at +0x10 with the dword at +0x18.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint32_t context',
                                   '    char unknown_0x0[0xb];\n    uint8_t flags;\n    char unknown_0xc[0x4];\n    Listener *object;\n'
                                   '    uint32_t context;\n    char unknown_0x1c[0x4];\n    Handler handler;\n') + '\nenum { record_call_flag = 0x40 };\n',
    'single': ('extern "C" void {symbol}(const Record *record)\n{{\n'
               '    if (record->flags & record_call_flag)\n'
               '        (record->object->*record->handler)(record->context);\n}}\n'),
}
MATCHING_TEMPLATES['calls_delegate_with_part_of_argument_target'] = {
    'header': ('// Delegate calls: when the second argument and its target are set and the delegate at +8 has an object, call it\n'
               '// with the part 0x28 into the target and the dword at +0x20.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint8_t *part, uint32_t context',
                                   '    char unknown_0x0[0x8];\n    Delegate delegate;\n    uint32_t context;\n',
                                   '    char unknown_0x0[0x8];\n    uint8_t *target;\n') + '\nenum { argument_part_offset = 0x28 };\n',
    'single': ('extern "C" void {symbol}(const Record *record, const Argument *argument)\n{{\n'
               '    if (!argument || !argument->target || !record->delegate.object)\n        return;\n'
               '    (record->delegate.object->*record->delegate.handler)(argument->target + argument_part_offset, record->context);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_to_delegate_at_0x10'] = {
    'header': ('// Delegate calls: tail-call the delegate at +0x10 with the other arguments. The target is held in rcx, so the\n'
               '// handler takes at most two arguments besides its object.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third', '    char unknown_0x0[0x10];\n    Delegate delegate;\n', returns='uint64_t'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, uint64_t second, uint64_t third)\n{{\n'
               '    return (record->delegate.object->*record->delegate.handler)(second, third);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_to_delegate_at_0x18'] = {
    'header': ('// Delegate calls: tail-call the delegate at +0x18 with the other arguments. The target is held in rcx, so the\n'
               '// handler takes at most two arguments besides its object.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third', '    char unknown_0x0[0x18];\n    Delegate delegate;\n', returns='uint64_t'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, uint64_t second, uint64_t third)\n{{\n'
               '    return (record->delegate.object->*record->delegate.handler)(second, third);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_to_delegate_at_0x20'] = {
    'header': ('// Delegate calls: tail-call the delegate at +0x20 with the other arguments. The target is held in rcx, so the\n'
               '// handler takes at most two arguments besides its object.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third', '    char unknown_0x0[0x20];\n    Delegate delegate;\n', returns='uint64_t'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, uint64_t second, uint64_t third)\n{{\n'
               '    return (record->delegate.object->*record->delegate.handler)(second, third);\n}}\n'),
}
MATCHING_TEMPLATES['calls_delegate_at_0x50_when_argument_flagged'] = {
    'header': '// Delegate calls: when the flag 0x10 at +0x3d of the second argument is set, call the delegate at +0x50 with the dword at +0x68.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint32_t context',
                                   '    char unknown_0x0[0x50];\n    Delegate delegate;\n    uint32_t context;\n',
                                   '    char unknown_0x0[0x3d];\n    uint8_t flags;\n') + '\nenum { argument_call_flag = 0x10 };\n',
    'single': ('extern "C" void {symbol}(const Record *record, const Argument *argument)\n{{\n'
               '    if (argument->flags & argument_call_flag)\n'
               '        (record->delegate.object->*record->delegate.handler)(record->context);\n}}\n'),
}


def matching_symbol(family: dict, value: str) -> str:
    """The matching function for one value: the replacement's name without bb_."""
    return fam.replacement(family, value)[len('bb_'):]


# Key match and list walks (symbols/families.csv; replacements in game/leaf/keys_and_lists.cpp).
MATCHING_TEMPLATES['matches_sixteen_byte_key'] = {
    'header': '// Key matches: size 16 and the key equal to the 16 bytes at +0x18 (second halves only for a\n'
              '// non-zero first half).\n',
    'shared': (STDINT + '\nstruct key {\n    uint64_t first;\n    uint64_t second;\n};\n\n'
               'struct object_with_key {\n    uint8_t unknown_before_key[0x18];\n    struct key key;\n};\n'),
    'single': ('int {symbol}(const struct object_with_key *object, const struct key *key, uint32_t size)\n'
               '{{\n    if (size != sizeof(struct key))\n        return 0;\n'
               '    return key->first == object->key.first && (key->first == 0 || key->second == object->key.second);\n}}\n'),
}
LIST_SHARED = (STDINT + '\nstruct list_node {\n    uint8_t unknown_before_next[0x10];\n    struct list_node *next;\n'
               '    uint32_t value;\n};\n\nstruct object_with_list {\n    uint8_t unknown_before_list[0x30];\n'
               '    struct list_node *first;\n};\n')
MATCHING_TEMPLATES['counts_list_nodes'] = {
    'header': '// List lengths: the nodes from +0x30 through each next pointer at +0x10.\n',
    'shared': LIST_SHARED,
    'single': ('uint32_t {symbol}(const struct object_with_list *object)\n'
               '{{\n    uint32_t count = 0;\n'
               '    for (const struct list_node *node = object->first; node; node = node->next)\n'
               '        count++;\n    return count;\n}}\n'),
}


def layout_pins(name: str, pins: list[tuple[str, str, int]]) -> str:
    """Offset checks for a matching source's structs: PINS lists (struct, member, offset). They
    compile to nothing, so the matched bytes stay the same."""
    if matching_suffix(name) == '.cpp':
        # The original compiler's sysroot has C headers only, and its static_assert needs a message.
        lines = ['#include <stddef.h>   // offsetof, for the layout checks']
        lines += [f'static_assert(offsetof({t}, {m}) == {o:#x}, "{t}.{m}");' for t, m, o in pins]
    else:
        lines = ['#include <stddef.h>   /* offsetof */',
                 '/* C11\'s <assert.h> defines static_assert so; the original compiler\'s C headers predate it. */',
                 '#define static_assert _Static_assert']
        lines += [f'static_assert(offsetof(struct {t}, {m}) == {o:#x}, "{t}.{m}");' for t, m, o in pins]
    return '\n'.join(lines)


def render_matching(root: str, name: str) -> str:
    rows = [f for f in fam.families(root) if f['family'] == name]
    if not rows:
        raise SystemExit(f'family_emit: {name} has no row in symbols/families.csv')
    if name not in MATCHING_TEMPLATES:
        raise SystemExit(f'family_emit: no matching template for {name}')
    family, template = rows[0], MATCHING_TEMPLATES[name]
    values = sorted({m['value'] for m in fam.members(root, name)}, key=lambda v: int(v, 16) if v else -1)
    parts = ['// SPDX-License-Identifier: GPL-2.0-or-later',
             '// Generated by tools/family_emit.py --matching from symbols/families/ (do not edit; change the template).',
             MATCHING_HEADER.rstrip('\n'), template['header'].rstrip('\n')]
    if template['shared']:
        parts += ['', template['shared'].rstrip('\n')]
    if template.get('pins'):
        parts += ['', layout_pins(name, template['pins'])]
    if 'single' in template:
        if values != ['']:
            raise SystemExit(f'family_emit: {name} has parameter values but one matching function')
        body = [template['single'].format(symbol=matching_symbol(family, ''))]
    else:
        if not values or '' in values:
            raise SystemExit(f'family_emit: {name} has no parameter values')
        body = [template['per_value'].format(name=v, value=v, symbol=matching_symbol(family, v)) for v in values]
    return '\n'.join(parts) + '\n\n' + '\n'.join(body)


# Small fixed-layout families (symbols/families.csv): the tagged pointer getter is generated per
# offset; the other four have one hand replacement each (game/leaf/small_records.cpp).
TEMPLATES['reads_pointer_without_low_bit'] = {
    'header': ('// Tagged pointer getters: every member of the reads_pointer_without_low_bit family\n'
               '// (symbols/families.csv) is `mov rax, [rdi+K]; and rax, -2; ret`, the 64-bit field K\n'
               '// bytes into the object with bit 0 (a tag kept in the pointer) cleared.\n'),
    'shared': '#include "object_field.h"\n\nconstexpr uint64_t tag_bit = 1;\n',
    'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                  'static_assert(field_is_at_offset<offset_{name}, uint64_t>);\n'
                  'extern "C" uint64_t {symbol}(const ObjectWithFieldAt<offset_{name}, uint64_t> *object)\n'
                  '{{\n    return object->field & ~tag_bit;\n}}\n'),
}
MATCHING_TEMPLATES['reads_pointer_without_low_bit'] = {
    'header': '// Tagged pointer getters: `mov rax, [rdi+K]; and rax, -2; ret`. One function per offset K.\n',
    'shared': STDINT + '\nstatic const uint64_t tag_bit = 1;\n',
    'per_value': (field_struct('qword')
                  + 'uint64_t {symbol}(const struct object_with_qword_at_{name} *object)\n'
                  '{{\n    return object->field & ~tag_bit;\n}}\n'),
}
MATCHING_TEMPLATES['atomically_increments_dword_at_8'] = {
    'header': '// Atomic count increments: `mov eax, 1; lock xadd [rdi+8], eax; ret`.\n',
    'shared': STDINT + '\nstruct object_with_count_at_8 {\n    uint64_t unknown_before_count;\n    uint32_t count;\n};\n',
    'single': ('uint32_t {symbol}(struct object_with_count_at_8 *object)\n'
               '{{\n    return __sync_fetch_and_add(&object->count, 1);\n}}\n'),
}
MATCHING_TEMPLATES['clears_first_two_qwords'] = {
    'header': '// Record clears: `mov qword [rdi+8], 0; mov qword [rdi], 0; ret`.\n',
    'shared': STDINT + '\nstruct two_qwords {\n    uint64_t first;\n    uint64_t second;\n};\n',
    'single': ('void {symbol}(struct two_qwords *object)\n'
               '{{\n    object->second = 0;\n    object->first = 0;\n}}\n'),
}
MATCHING_TEMPLATES['clears_first_four_qwords'] = {
    'header': '// Record clears: four `mov qword [rdi+K], 0` from 0x18 down to 0, `ret`.\n',
    'shared': (STDINT + '\nstruct four_qwords {\n    uint64_t first;\n    uint64_t second;\n'
               '    uint64_t third;\n    uint64_t fourth;\n};\n'),
    'single': ('void {symbol}(struct four_qwords *object)\n'
               '{{\n    object->fourth = 0;\n    object->third = 0;\n    object->second = 0;\n'
               '    object->first = 0;\n}}\n'),
}
MATCHING_TEMPLATES['clears_two_qwords_and_a_dword'] = {
    'header': '// Record clears: `mov dword [rdi+0x10], 0`, then the qwords at 8 and 0, `ret`.\n',
    'shared': (STDINT + '\nstruct two_qwords_and_a_dword {\n    uint64_t first;\n    uint64_t second;\n'
               '    uint32_t third;\n} __attribute__((packed));\n'),
    'single': ('void {symbol}(struct two_qwords_and_a_dword *object)\n'
               '{{\n    object->third = 0;\n    object->second = 0;\n    object->first = 0;\n}}\n'),
}


def render(root: str, name: str) -> str:
    rows = [f for f in fam.families(root) if f['family'] == name]
    if not rows:
        raise SystemExit(f'family_emit: {name} has no row in symbols/families.csv')
    if name not in TEMPLATES:
        raise SystemExit(f'family_emit: no template for {name}')
    family, template = rows[0], TEMPLATES[name]
    values = sorted({m['value'] for m in fam.members(root, name)}, key=lambda v: int(v, 16))
    if not values or '' in values:
        raise SystemExit(f'family_emit: {name} has no parameter values')
    parts = ['// SPDX-License-Identifier: GPL-2.0-or-later',
             '// Generated by tools/family_emit.py from symbols/families/ (do not edit; change the template).',
             template['header'].rstrip('\n'), '', template['shared']]
    body = [template['per_value'].format(name=v, value=f'{v}u', symbol=fam.replacement(family, v)) for v in values]
    return '\n'.join(parts) + '\n' + '\n'.join(body)

# Records that call virtual functions (symbols/families.csv; game/leaf/virtual_records.cpp).
MATCHING_TEMPLATES['writes_wide_string_at_0x28_to_sink'] = {
    'header': '// Write the wide string at +0x28 to the sink (its slot 0x90) with the value of the record\'s slot 0x60.\n',
    'shared': WIDE_STRING_READER + TEXT_SINK + ('\nstruct record {\n    const value_method *virtual_table;\n    uint8_t unknown_0x8[0x20];\n'
                                               '    struct wide_string string;\n};\n'),
    'single': ('uint64_t {symbol}(struct record *record, struct sink *sink)\n{{\n'
               '    write_method write = sink->virtual_table[write_slot / sizeof(write_method)];\n'
               '    const uint16_t *text = wide_string_text(&record->string);\n'
               '    return write(sink, text, record->virtual_table[value_slot / sizeof(value_method)](record));\n}}\n'),
}
MATCHING_TEMPLATES['writes_wide_string_through_0x20_to_sink'] = {
    'header': '// Write the wide string at +8 of what +0x20 points at to the sink (its slot 0x90) with the value of the record\'s slot 0x60.\n',
    'shared': WIDE_STRING_READER + TEXT_SINK + ('\nstruct string_at_8 {\n    uint64_t unknown_0x0;\n    struct wide_string string;\n};\n\n'
                                               'struct record {\n    const value_method *virtual_table;\n    uint8_t unknown_0x8[0x18];\n'
                                               '    struct string_at_8 *string;\n};\n'),
    'single': ('uint64_t {symbol}(struct record *record, struct sink *sink)\n{{\n'
               '    write_method write = sink->virtual_table[write_slot / sizeof(write_method)];\n'
               '    const uint16_t *text = wide_string_text(&record->string->string);\n'
               '    return write(sink, text, record->virtual_table[value_slot / sizeof(value_method)](record));\n}}\n'),
}
MATCHING_TEMPLATES['writes_text_at_0x20_to_sink'] = {
    'header': '// Write the text at +0x20 to the sink (its slot 0x90) with the value of the record\'s slot 0x60.\n',
    'shared': STDINT + TEXT_SINK + ('\nstruct record {\n    const value_method *virtual_table;\n    uint8_t unknown_0x8[0x18];\n'
                                    '    const uint16_t *text;\n};\n'),
    'single': ('uint64_t {symbol}(struct record *record, struct sink *sink)\n{{\n'
               '    write_method write = sink->virtual_table[write_slot / sizeof(write_method)];\n'
               '    const uint16_t *text = record->text;\n'
               '    return write(sink, text, record->virtual_table[value_slot / sizeof(value_method)](record));\n}}\n'),
}
MATCHING_TEMPLATES['toggles_flag_at_8_through_first_virtual'] = {
    'header': ('// Switch on (a nonzero second argument) unless already on, or off, through slot 0; when it returns 0, record\n'
               '// the new state in the byte at +8.\n'),
    'shared': (STDINT + '#include <stdbool.h>\n\nstruct switchable;\ntypedef int (*switch_method)(struct switchable *object, uint64_t on);\n\n'
               'struct switchable {\n    const switch_method *virtual_table;\n    bool active;\n};\n'),
    'single': ('int {symbol}(struct switchable *object, uint64_t on)\n{{\n'
               '    if (on) {{\n        if (object->active)\n            return 0;\n'
               '        int result = object->virtual_table[0](object, on);\n        if (result)\n            return result;\n'
               '        object->active = true;\n    }} else {{\n'
               '        int result = object->virtual_table[0](object, on);\n        if (result)\n            return result;\n'
               '        object->active = false;\n    }}\n    return 0;\n}}\n'),
}
MATCHING_TEMPLATES['toggles_flag_at_0x20_through_first_virtual'] = {
    'header': ('// Switch on (a nonzero second argument) unless already on, or off, through slot 0; when it returns 0, record\n'
               '// the new state in the byte at +0x20.\n'),
    'shared': (STDINT + '#include <stdbool.h>\n\nstruct switchable;\ntypedef int (*switch_method)(struct switchable *object, uint64_t on);\n\n'
               'struct switchable {\n    const switch_method *virtual_table;\n    uint8_t unknown_0x8[0x18];\n    bool active;\n};\n'),
    'single': ('int {symbol}(struct switchable *object, uint64_t on)\n{{\n'
               '    if (on) {{\n        if (object->active)\n            return 0;\n'
               '        int result = object->virtual_table[0](object, on);\n        if (result)\n            return result;\n'
               '        object->active = true;\n    }} else {{\n'
               '        int result = object->virtual_table[0](object, on);\n        if (result)\n            return result;\n'
               '        object->active = false;\n    }}\n    return 0;\n}}\n'),
}
MATCHING_TEMPLATES['resets_wide_string_at_8'] = {
    'header': '// Free the heap text of the owned wide string at +8 and leave it empty.\n',
    'shared': OWNED_WIDE_STRING + '\nstruct object {\n    uint64_t unknown_0x0;\n    struct owned_wide_string string;\n};\n',
    'single': 'void {symbol}(struct object *object)\n{{\n    owned_wide_string_reset(&object->string);\n}}\n',
}
MATCHING_TEMPLATES['resets_wide_string_at_0x10'] = {
    'header': '// Free the heap text of the owned wide string at +0x10 and leave it empty.\n',
    'shared': OWNED_WIDE_STRING + '\nstruct object {\n    uint8_t unknown_0x0[0x10];\n    struct owned_wide_string string;\n};\n',
    'single': 'void {symbol}(struct object *object)\n{{\n    owned_wide_string_reset(&object->string);\n}}\n',
}

# More records that call virtual functions (game/leaf/virtual_records.cpp).
MATCHING_TEMPLATES['calls_0x78_stores_dword_at_0x20_calls_0xa8'] = {
    'header': '// Restart: stop through slot 0x78 (with 0), store the setting at +0x20, start through slot 0xa8, then mark it started.\n',
    'shared': (STDINT + '\nstruct restartable;\ntypedef void (*stop_method)(struct restartable *object, uint32_t argument);\n'
               'typedef void (*start_method)(struct restartable *object);\n\n'
               'struct restartable_table {\n    uint8_t unknown_0x0[0x78];\n    stop_method stop;\n    uint8_t unknown_0x80[0x28];\n    start_method start;\n};\n\n'
               'struct restartable {\n    const struct restartable_table *virtual_table;\n    uint8_t started;\n    uint8_t unknown_0x9[0x17];\n'
               '    uint32_t setting;\n};\n'),
    'single': ('void {symbol}(struct restartable *object, uint32_t setting)\n{{\n'
               '    object->virtual_table->stop(object, 0);\n    object->setting = setting;\n'
               '    object->virtual_table->start(object);\n    object->started = 1;\n}}\n'),
}
MATCHING_TEMPLATES['flushes_pending_through_member_at_0x40'] = {
    'header': ('// When the pending work the member at +0x40 points at has work and a count and is not already flushing: mark it\n'
               '// flushing, call its prepare (slot 0x18) and flush (slot 0x20) with the argument, then clear the mark and the count.\n'),
    'shared': (STDINT + '\nstruct pending;\ntypedef void (*pending_method)(struct pending *pending, uint64_t argument);\n\n'
               'enum { prepare_slot = 0x18, flush_slot = 0x20 };\n\n'
               'struct pending {\n    const pending_method *virtual_table;\n    uint32_t unknown_0x8;\n    uint8_t has_work : 1;\n'
               '    uint8_t flushing : 1;\n    uint8_t unknown_0xd[3];\n    uint32_t count;\n};\n\n'
               'struct holder {\n    uint8_t unknown_0x0[0x40];\n    struct pending **pending;\n};\n'),
    'single': ('void {symbol}(const struct holder *holder, uint64_t argument)\n{{\n'
               '    if (!holder->pending)\n        return;\n    struct pending *pending = *holder->pending;\n'
               '    if (!pending || !pending->has_work || !pending->count || pending->flushing)\n        return;\n'
               '    pending->flushing = 1;\n'
               '    pending->virtual_table[prepare_slot / sizeof(pending_method)](pending, argument);\n'
               '    pending->virtual_table[flush_slot / sizeof(pending_method)](pending, argument);\n'
               '    pending->flushing = 0;\n    pending->count = 0;\n}}\n'),
}
MATCHING_TEMPLATES['tail_calls_0x68_of_what_0x38_returns'] = {
    'header': '// Ask the object (slot 0x38) for an inner object with the argument, then tail-call the inner object\'s slot 0x68 with it.\n',
    'shared': (STDINT + '\nstruct inner;\ntypedef uint64_t (*inner_method)(struct inner *inner, uint64_t argument);\n\n'
               'struct inner {\n    const inner_method *virtual_table;\n};\n\n'
               'struct outer;\ntypedef struct inner *(*outer_method)(struct outer *outer, uint64_t argument);\n\n'
               'struct outer {\n    const outer_method *virtual_table;\n};\n\nenum { inner_slot = 0x38, call_slot = 0x68 };\n'),
    'single': ('uint64_t {symbol}(struct outer *outer, uint64_t argument)\n{{\n'
               '    struct inner *inner = outer->virtual_table[inner_slot / sizeof(outer_method)](outer, argument);\n'
               '    return inner->virtual_table[call_slot / sizeof(inner_method)](inner, argument);\n}}\n'),
}

# Tree erases (game/leaf/virtual_records.cpp).
MATCHING_TEMPLATES['erases_subtree_with_wide_string_at_0x28'] = {
    'header': ('// Tree erase: free every node below this one, right subtree first (recursively), then the node: reset its\n'
               '// owned wide string at +0x28 and give the node back to the tree\'s allocator (slot 0x70).\n'),
    'shared': OWNED_WIDE_STRING + ('\nstruct tree_node {\n    struct tree_node *left;\n    struct tree_node *parent;\n    struct tree_node *right;\n'
                                   '    uint8_t color;\n    uint8_t is_nil;\n    uint8_t unknown_0x1a[0xe];\n    struct owned_wide_string string;\n};\n\n'
                                   'struct tree {\n    uint8_t unknown_0x0[0x18];\n    struct allocator *allocator;\n};\n'),
    'single': ('void {symbol}(struct tree *tree, struct tree_node *node)\n{{\n'
               '    while (!node->is_nil) {{\n        {symbol}(tree, node->right);\n        struct tree_node *left = node->left;\n'
               '        owned_wide_string_reset(&node->string);\n'
               '        tree->allocator->virtual_table[free_slot / sizeof(free_method)](tree->allocator, node);\n'
               '        node = left;\n    }}\n}}\n'),
}


# Float, double and sign-extending field families (symbols/families.csv): the field K bytes into
# the object. family: (C++ field type, C field type, getter or setter, instruction, what).
TYPED_FIELD_FAMILIES = {
    'reads_float_field': ('float', 'float', 'reader', 'vmovss xmm0, [rdi+K]; ret',
                         'Getters of a float field (all of xmm0: the load clears its upper bits)'),
    'writes_float_field': ('float', 'float', 'writer', 'vmovss [rdi+K], xmm0; ret',
                          'Setters of a float field from xmm0'),
    'reads_signed_word_field': ('int16_t', 'int16_t', 'signed', 'movsx eax, word [rdi+K]; ret',
                               'Getters of a signed 16-bit field, sign-extended to 32 bits'),
    'reads_signed_byte_field': ('int8_t', 'int8_t', 'signed', 'movsx eax, byte [rdi+K]; ret',
                               'Getters of a signed 8-bit field, sign-extended to 32 bits'),
    # A load into al alone (no zero extension) is the compiler's body for returning a one-byte
    # field as a one-byte value. The bytes cannot tell bool from an unsigned char; bool is taken
    # from the callers, which mostly test al.
    'reads_bool_field': ('bool', 'bool', 'reader', 'mov al, [rdi+K]; ret',
                         'Getters of a bool field (only al is written; the rest of rax keeps the caller\'s)'),
    'reads_far_bool_field': ('bool', 'bool', 'reader', 'mov al, [rdi+K]; ret',
                             'Getters of a bool field 0x80 bytes or more into the object (a 32-bit displacement K;\n'
                             '// only al is written)'),
    'reads_far_float_field': ('float', 'float', 'reader', 'vmovss xmm0, [rdi+K]; ret',
                              'Getters of a float field 0x80 bytes or more into the object (a 32-bit displacement K;\n'
                              '// the load clears the upper bits of xmm0)'),
    'writes_far_float_field': ('float', 'float', 'writer', 'vmovss [rdi+K], xmm0; ret',
                               'Setters of a float field from xmm0, 0x80 bytes or more into the object (a 32-bit\n'
                               '// displacement K)'),
}
TYPED_BODIES = {
    'reader': ('{type}', 'const ', '', 'return object->field;'),
    'writer': ('void', '', ', {type} value', 'object->field = value;'),
    'signed': ('uint64_t', 'const ', '', 'return static_cast<uint32_t>(static_cast<int32_t>(object->field));'),
}
TYPED_MATCHING_BODIES = {
    'reader': ('{type}', 'const ', '', 'return object->field;'),
    'writer': ('void', '', ', {type} value', 'object->field = value;'),
    'signed': ('int32_t', 'const ', '', 'return object->field;'),
}
for family, (cpp_type, c_type, kind, instruction, what) in TYPED_FIELD_FAMILIES.items():
    returns, const, parameter, statement = (part.format(type=cpp_type) for part in TYPED_BODIES[kind])
    TEMPLATES[family] = {
        'header': (f'// {what}.\n// Every member of the {family} family (symbols/families.csv) is\n'
                   f'// `{instruction}`. One replacement per offset K.\n'),
        'shared': '#include "object_field.h"\n',
        'per_value': ('constexpr std::size_t offset_{name} = {value};\n'
                      f'static_assert(field_is_at_offset<offset_{{name}}, {cpp_type}>);\n'
                      f'extern "C" {returns} {{symbol}}({const}ObjectWithFieldAt<offset_{{name}}, {cpp_type}> *object'
                      f'{parameter})\n{{{{\n    {statement}\n}}}}\n'),
    }
    returns, const, parameter, statement = (part.format(type=c_type) for part in TYPED_MATCHING_BODIES[kind])
    struct = (f'struct object_with_{c_type}_at_{{name}} {{{{\n'
              '    uint8_t unknown_before_field[offset_{name}];\n'
              f'    {c_type} field;\n'
              '}} __attribute__((packed));\n')
    MATCHING_TEMPLATES[family] = {
        'header': f'// {what}: `{instruction}`.\n// One function per offset K.\n',
        'shared': STDINT,
        'per_value': ('enum {{ offset_{name} = {value} }};\n' + struct
                      + f'{returns} {{symbol}}({const}struct object_with_{c_type}_at_{{name}} *object'
                      f'{parameter})\n{{{{\n    {statement}\n}}}}\n'),
    }

for family in ('reads_bool_field', 'reads_far_bool_field'):
    MATCHING_TEMPLATES[family]['shared'] = '#include <stdbool.h>\n' + STDINT

# Deleting destructors (symbols/families.csv; replacements in game/engine/deleting_destructors.cpp).
# Their callees are the names the replacement declares with RT_ORIGINAL; tools/match.py resolves
# each call for every member's own address.
MATCHING_TEMPLATES['destroys_then_deletes'] = {
    'header': '// Deleting destructors: the shared destructor 0x024b5a60, then operator delete.\n',
    'shared': 'void shared_destructor(void *object);\nvoid operator_delete(void *object);\n',
    'single': 'void {symbol}(void *object)\n{{\n    shared_destructor(object);\n    operator_delete(object);\n}}\n',
}
MATCHING_TEMPLATES['deletes_object'] = {
    'header': '// Deleting destructors of classes whose destructor does nothing: only operator delete.\n',
    'shared': 'void operator_delete(void *object);\n',
    'single': 'void {symbol}(void *object)\n{{\n    operator_delete(object);\n}}\n',
}
MATCHING_TEMPLATES['destroys_with_0x024b5a60'] = {
    'header': '// Destructors of classes that add nothing to their base: only the shared destructor 0x024b5a60.\n',
    'shared': 'void shared_destructor(void *object);\n',
    'single': 'void {symbol}(void *object)\n{{\n    shared_destructor(object);\n}}\n',
}
# Guarded static initializers of identity constants (game/engine/static_identity_initializers.cpp).
MATCHING_TEMPLATES['initializes_static_identity_3x4_at_0x05ac5540'] = {
    'header': '// Guarded static initializer: make the 3x4 transform at 0x05ac5540 the identity once.\n',
    'shared': (STDINT + '\nunion static_guard {\n    uint64_t value;\n    uint8_t initialized;\n};\n\nenum { transform_rows = 3, row_floats = 4, transform_alignment = 16 };\n\n'
               'struct transform_3x4 {\n    float row[transform_rows][row_floats];\n} __attribute__((aligned(transform_alignment)));\n\n'
               'extern struct transform_3x4 identity_transform_05ac5540;\n'
               'extern union static_guard identity_transform_05ac5540_guard;\n'),
    'single': ('void {symbol}(void)\n{{\n    if (identity_transform_05ac5540_guard.initialized)\n        return;\n'
               '    __builtin_memset(&identity_transform_05ac5540, 0, sizeof identity_transform_05ac5540);\n'
               '    for (int diagonal = 0; diagonal < transform_rows; diagonal++)\n'
               '        identity_transform_05ac5540.row[diagonal][diagonal] = 1;\n'
               '    identity_transform_05ac5540_guard.value = 1;\n}}\n'),
}
MATCHING_TEMPLATES['initializes_static_identity_rows_at_0x05ac5570'] = {
    'header': '// Guarded static initializer: write the two identity rows at 0x05ac5570 once.\n',
    'shared': (STDINT + '\nunion static_guard {\n    uint64_t value;\n    uint8_t initialized;\n};\n\nenum { identity_row_count = 2, row_floats = 4 };\n\n'
               'struct identity_rows {\n    float row[identity_row_count][row_floats];\n};\n\n'
               'extern struct identity_rows identity_rows_05ac5570;\n'
               'extern union static_guard identity_rows_05ac5570_guard;\n'),
    'single': ('void {symbol}(void)\n{{\n    if (identity_rows_05ac5570_guard.initialized)\n        return;\n'
               '    identity_rows_05ac5570 = (struct identity_rows){{{{{{1, 0, 0, 0}}, {{0, 1, 0, 0}}}}}};\n'
               '    identity_rows_05ac5570_guard.value = 1;\n}}\n'),
}
MATCHING_TEMPLATES['calls_virtual_0x28_then_deletes_if_asked'] = {
    'header': '// Deleting destructors: slot 0x28 of the object\'s table, then operator delete when the low byte\n'
              '// of the second argument is set.\n',
    'shared': (STDINT + '\ntypedef void (*virtual_destructor)(void *);\n\n'
               'struct object_with_virtual_table {\n    const virtual_destructor *virtual_table;\n};\n\n'
               'enum { destructor_slot = 0x28 };\n\nvoid operator_delete(void *object);\n'),
    'single': ('void {symbol}(struct object_with_virtual_table *object, uint8_t delete_object)\n{{\n'
               '    object->virtual_table[destructor_slot / sizeof(virtual_destructor)](object);\n'
               '    if (delete_object)\n        operator_delete(object);\n}}\n'),
}


def destroy_then_delete_template(destructor: str) -> dict:
    """Deleting destructors `55 48 89 e5 53 50 48 89 fb e8 {rel:D} 48 89 df 48 83 c4 08 5b 5d e9
    {rel:0x02fbe588}`: the destructor D, then operator delete."""
    return {
        'header': f'// Deleting destructors: {destructor}, then operator delete.\n',
        'shared': f'void {destructor}(void *object);\nvoid operator_delete(void *object);\n',
        'single': f'void {{symbol}}(void *object)\n{{{{\n    {destructor}(object);\n    operator_delete(object);\n}}}}\n',
    }


DESTROY_THEN_DELETE_FAMILIES = (
        ('calls_empty_destructor_then_deletes', 'leaf_returns_nothing_01401600'),
        ('destroys_with_0x01402180_then_deletes', 'destructor_01402180'),
        ('destroys_with_0x010e7ca0_then_deletes', 'destructor_010e7ca0'),
        ('destroys_with_0x01401dc0_then_deletes', 'destructor_01401dc0'),
        ('destroys_with_0x01640e70_then_deletes', 'destructor_01640e70'),
        ('destroys_with_0x0139c4f0_then_deletes', 'destructor_0139c4f0'),
        ('destroys_with_0x010ee390_then_deletes', 'destructor_010ee390'),
        ('destroys_with_0x016ea820_then_deletes', 'destructor_016ea820'),
        ('destroys_with_0x02afd720_then_deletes', 'destructor_02afd720'),
        ('destroys_with_0x0274a7f0_then_deletes', 'destructor_0274a7f0'),
        ('destroys_with_0x010f6190_then_deletes', 'destroy_0x010f6190'),
        ('destroys_with_0x02afee40_then_deletes', 'destroy_0x02afee40'),
        ('destroys_with_0x02afc240_then_deletes', 'destroy_0x02afc240'),
        ('destroys_with_0x02af9940_then_deletes', 'destroy_0x02af9940'),
        ('destroys_with_0x02af8220_then_deletes', 'destroy_0x02af8220'),
        ('destroys_with_0x02af6d40_then_deletes', 'destroy_0x02af6d40'),
        ('destroys_with_0x02af4240_then_deletes', 'destroy_0x02af4240'),
        ('destroys_with_0x02af2b00_then_deletes', 'destroy_0x02af2b00'),
        ('destroys_with_0x0244fb50_then_deletes', 'destroy_0x0244fb50'),
        ('destroys_with_0x0138cc00_then_deletes', 'destroy_0x0138cc00'),
        ('destroys_with_0x0137bd50_then_deletes', 'destroy_0x0137bd50'),
        ('destroys_with_0x013915e0_then_deletes', 'destroy_0x013915e0'),
        ('destroys_with_0x01885070_then_deletes', 'destroy_0x01885070'))
MATCHING_TEMPLATES.update((family, destroy_then_delete_template(destructor))
                          for family, destructor in DESTROY_THEN_DELETE_FAMILIES)

# The allocator the global 0x057e7320 points at, freeing through its slot 0x68.
GLOBAL_ALLOCATOR_FREE = (STDINT + '\nstruct allocator;\n\n'
                         'typedef uint64_t (*free_function)(struct allocator *, void *);\n\n'
                         'struct allocator {\n    const free_function *virtual_table;\n};\n\n'
                         'enum { free_slot = 0x68 };\n\nextern struct allocator *global_heap;\n')


def destroy_then_free_template(destructor: str) -> dict:
    """`55 48 89 e5 53 50 48 89 fb e8 {rel:D} 48 8d 05 {rel:0x057e7320} 48 8b 38 48 8b 07 48 8b 40 68
    48 89 de 48 83 c4 08 5b 5d ff e0`: the destructor D, then the global allocator's free."""
    return {
        'header': f'// Deleting destructors: {destructor}, then the free (slot 0x68) of the allocator 0x057e7320 points at.\n',
        'shared': GLOBAL_ALLOCATOR_FREE + f'\nvoid {destructor}(void *object);\n',
        'single': (f'uint64_t {{symbol}}(void *object)\n{{{{\n    {destructor}(object);\n'
                   '    struct allocator *allocator = global_heap;\n'
                   '    return allocator->virtual_table[free_slot / sizeof(free_function)](allocator, object);\n}}\n'),
    }


MATCHING_TEMPLATES['destroys_with_0x0045a480_then_frees'] = destroy_then_free_template('destructor_0045a480')


def fill_slots_template(address_name: str, filled: int) -> dict:
    """Slot tables (game/engine/slot_tables.cpp): the first FILLED of 15 entries point at the bytes
    ADDRESS_NAME names, the rest are null (stored from the last down), the first argument goes to
    +0x78, and the function returns 0."""
    return {
        'header': f'// Slot tables: {filled} entr{"y" if filled == 1 else "ies"} at {address_name}, the rest null, the owner at +0x78.\n',
        'shared': (STDINT + f'\nenum {{ table_entries = 15, filled_entries = {filled} }};\n\n'
                   'struct slot_table {\n    const void *entries[table_entries];\n    void *owner;\n};\n\n'
                   f'extern const char {address_name}[];\n'),
        'single': ('uint64_t {symbol}(void *owner, struct slot_table *table)\n{{\n'
                   '    for (int entry = 0; entry < filled_entries; entry++)\n'
                   f'        table->entries[entry] = {address_name};\n'
                   '    for (int entry = table_entries - 1; entry >= filled_entries; entry--)\n'
                   '        table->entries[entry] = 0;\n    table->owner = owner;\n    return 0;\n}}\n'),
    }


FILL_SLOTS_FAMILIES = (
        ('fills_1_slot_with_05ac5cac', 'block_address_six', 1),
        ('fills_2_slots_with_05ac5cac', 'block_address_six', 2),
        ('fills_3_slots_with_05ac5cac', 'block_address_six', 3),
        ('fills_4_slots_with_05ac5cac', 'block_address_six', 4),
        ('fills_5_slots_with_05ac5cac', 'block_address_six', 5),
        ('fills_1_slot_with_05acd45c', 'block_address_a', 1),
        ('fills_2_slots_with_05acd45c', 'block_address_a', 2),
        ('fills_1_slot_with_05acd1bc', 'block_address_b', 1),
        ('fills_1_slot_with_05acd14c', 'slot_bytes_05acd14c', 1),
        ('fills_2_slots_with_05acd29b', 'slot_bytes_05acd29b', 2))
MATCHING_TEMPLATES.update((family, fill_slots_template(name, filled)) for family, name, filled in FILL_SLOTS_FAMILIES)


def fill_distinct_slots_template(first: str, second: str) -> dict:
    """Slot tables whose first two entries point at different bytes: FIRST, then SECOND; the other
    13 are null (stored from the last down), the first argument goes to +0x78, and it returns 0."""
    return {
        'header': f'// Slot tables: {first} and {second}, the rest null, the owner at +0x78.\n',
        'shared': (STDINT + '\nenum { table_entries = 15, filled_entries = 2 };\n\n'
                   'struct slot_table {\n    const void *entries[table_entries];\n    void *owner;\n};\n\n'
                   f'extern const char {first}[];\nextern const char {second}[];\n'),
        'single': ('uint64_t {symbol}(void *owner, struct slot_table *table)\n{{\n'
                   f'    table->entries[0] = {first};\n    table->entries[1] = {second};\n'
                   '    for (int entry = table_entries - 1; entry >= filled_entries; entry--)\n'
                   '        table->entries[entry] = 0;\n    table->owner = owner;\n    return 0;\n}}\n'),
    }


MATCHING_TEMPLATES.update((family, fill_slots_template(name, 1)) for family, name in (
    ('fills_1_slot_with_05ac5f5b', 'slot_bytes_05ac5f5b'),
    ('fills_1_slot_with_05ac5e6b', 'slot_bytes_05ac5e6b'),
    ('fills_1_slot_with_05acee04', 'slot_bytes_05acee04'),
    ('fills_1_slot_with_05ac5dfd', 'slot_bytes_05ac5dfd')))
MATCHING_TEMPLATES.update((family, fill_distinct_slots_template(first, second)) for family, first, second in (
    ('fills_2_slots_05ac74a9_05ac5cac', 'slot_bytes_05ac74a9', 'block_address_six'),
    ('fills_2_slots_05ac74a7_05ac5cac', 'slot_bytes_05ac74a7', 'block_address_six'),
    ('fills_2_slots_05ac74a5_05ac74a3', 'slot_bytes_05ac74a5', 'block_address_one'),
    ('fills_2_slots_05ac74a4_05ac74a3', 'slot_bytes_05ac74a4', 'block_address_one'),
    ('fills_2_slots_05acd45c_05ac5e6b', 'block_address_a', 'slot_bytes_05ac5e6b')))


def release_member_template(offset: int) -> dict:
    """`... mov rdi, [rbx+K]; test; je; call <release>; mov qword [rbx+K], 0`: release the member
    at +K when it is set, then clear it (game/engine/member_release_destructors.cpp)."""
    return {
        'header': f'// Member release: the handle at +{hex(offset)} through release_member_through_0x01401720 when set, then cleared.\n',
        'shared': (f'void release_member_through_0x01401720(void *member);\n\n'
                   f'struct holder {{\n    char unknown_0x0[{hex(offset)}];\n    void *member;\n}};\n'),
        'single': ('void {symbol}(struct holder *holder)\n{{\n    if (holder->member) {{\n'
                   '        release_member_through_0x01401720(holder->member);\n        holder->member = 0;\n    }}\n}}\n'),
    }


MATCHING_TEMPLATES['releases_member_at_0x20_through_0x01401720'] = release_member_template(0x20)
# The length error of vector<T> (replacement in game/engine/throws_vector_too_long.cpp).
MATCHING_TEMPLATES['throws_vector_too_long'] = {
    'header': '// Vector length errors: the C++ library\'s length error 0x02fbf1b8 with "vector<T> too long" (0x04d40ada).\n',
    'shared': ('__attribute__((noreturn)) void throw_length_error(const char *message);\n'
               'extern const char vector_too_long_message[];\n'),
    'single': 'void {symbol}(void)\n{{\n    throw_length_error(vector_too_long_message);\n}}\n',
}
MATCHING_TEMPLATES['throws_vector_too_long_with_message_0x04cd1125'] = {
    'header': '// Vector length errors: the C++ library\'s length error 0x02fbf1b8 with the second copy of "vector<T> too long" (0x04cd1125).\n',
    'shared': ('__attribute__((noreturn)) void throw_length_error(const char *message);\n'
               'extern const char vector_too_long_message_copy[];\n'),
    'single': 'void {symbol}(void)\n{{\n    throw_length_error(vector_too_long_message_copy);\n}}\n',
}
MATCHING_TEMPLATES['reports_fatal_error_line_0xad'] = {
    'header': '// The fatal error report 0x024b55b0 with no file, the line 0xad and the message 0x04b38390.\n',
    'shared': ('void fatal_error(const char *file, int line, const char *message, ...);\n'
               'extern const char fatal_error_message[];\n\nenum { fatal_error_line = 0xad };\n'),
    'single': 'void {symbol}(void)\n{{\n    fatal_error(0, fatal_error_line, fatal_error_message);\n}}\n',
}
CALLBACK_RELEASE_SHARED = ('extern const char callback_base_vtable[];\nvoid callback_release_handle(void *handle);\n'
                           'void leaf_returns_nothing_013e5c40(void *object);\n\n'
                           'struct callback {\n    const void *vtable;\n    void *unknown_0x8;\n    void *handle;\n};\n\n'
                           'static void release_handle_and_destroy(struct callback *callback)\n{\n'
                           '    callback->vtable = callback_base_vtable;\n    if (callback->handle) {\n'
                           '        callback_release_handle(callback->handle);\n        callback->handle = 0;\n    }\n'
                           '    leaf_returns_nothing_013e5c40(callback);\n}\n')
MATCHING_TEMPLATES['stores_vtable_releases_0x10_then_destroys'] = {
    'header': '// Callback destructor: the base table 0x057b1fb0, the handle at +0x10 released (0x02450560) and cleared, then the base destructor.\n',
    'shared': CALLBACK_RELEASE_SHARED,
    'single': 'void {symbol}(struct callback *callback)\n{{\n    release_handle_and_destroy(callback);\n}}\n',
}
MATCHING_TEMPLATES['stores_vtable_releases_0x10_destroys_then_deletes'] = {
    'header': '// Callback deleting destructor: as stores_vtable_releases_0x10_then_destroys, then operator delete.\n',
    'shared': CALLBACK_RELEASE_SHARED + '\nvoid operator_delete(void *object);\n',
    'single': ('void {symbol}(struct callback *callback)\n{{\n    release_handle_and_destroy(callback);\n'
               '    operator_delete(callback);\n}}\n'),
}
MATCHING_TEMPLATES['destroys_then_frees_0x10_bytes_through_0x05ac8288'] = {
    'header': '// Deleting destructor: the empty destructor leaf_returns_nothing_02c82960, then a 0x10-byte, 8-aligned free (0x02fa1c20) to the allocator 0x05ac8288 points at.\n',
    'shared': (STDINT + '\nstruct allocator;\n\nextern struct allocator *block_allocator;\n'
               'void leaf_returns_nothing_02c82960(void *object);\n'
               'uint64_t free_sized(struct allocator *allocator, void *object, uint32_t size, uint32_t alignment);\n\n'
               'enum { object_size = 0x10, object_alignment = 8 };\n'),
    'single': ('uint64_t {symbol}(void *object)\n{{\n    leaf_returns_nothing_02c82960(object);\n'
               '    return free_sized(block_allocator, object, object_size, object_alignment);\n}}\n'),
}
MATCHING_TEMPLATES['releases_member_at_0x18_through_0x01401720'] = release_member_template(0x18)

RESOLVED_SHARED = (STDINT + '\nstruct resolved;\ntypedef uint64_t (*resolved_slot)(struct resolved *resolved, void *context);\n'
                   'struct resolved {\n    const resolved_slot *virtual_table;\n};\n\n'
                   'struct kind_and_index {\n    char unknown_0x0[8];\n    uint16_t kind;\n    int16_t index;\n};\n\n'
                   'struct resolved *resolve(void *context, uint16_t kind, int16_t index);\n')


def resolve_then_call_slot_template(slot: int) -> dict:
    """Resolve an object from the kind (+8) and index (+0xa) the first argument holds, then tail-call
    its table's slot (game/engine/small_relative_families.cpp)."""
    return {
        'header': f'// Resolve by kind and index (0x02c4f560), then the resolved object\'s slot +{hex(slot)}.\n',
        'shared': RESOLVED_SHARED + f'\nenum {{ called_slot = {hex(slot)} }};\n',
        'single': ('uint64_t {symbol}(const struct kind_and_index *reference, void *context)\n{{\n'
                   '    struct resolved *resolved = resolve(context, reference->kind, reference->index);\n'
                   '    return resolved->virtual_table[called_slot / sizeof(resolved_slot)](resolved, context);\n}}\n'),
    }


MATCHING_TEMPLATES.update((f'resolves_kind_and_index_then_calls_slot_{hex(slot)}', resolve_then_call_slot_template(slot))
                          for slot in (0x38, 0x58, 0x60, 0x68))


def resolve_then_pass_arguments_template(slot: int, parameters: str, arguments: str) -> dict:
    """As resolve_then_call_slot_template, the slot also taking the caller's PARAMETERS (a C parameter
    list) as ARGUMENTS."""
    return {
        'header': (f'// Resolve by kind and index (0x02c4f560), then the resolved object\'s slot +{hex(slot)} with the\n'
                   '// context and the caller\'s arguments.\n'),
        'shared': (STDINT + '\nstruct resolved;\n'
                   f'typedef uint64_t (*resolved_slot)(struct resolved *resolved, void *context, {parameters});\n'
                   'struct resolved {\n    const resolved_slot *virtual_table;\n};\n\n'
                   'struct kind_and_index {\n    char unknown_0x0[8];\n    uint16_t kind;\n    int16_t index;\n};\n\n'
                   'struct resolved *resolve(void *context, uint16_t kind, int16_t index);\n'
                   f'\nenum {{ called_slot = {hex(slot)} }};\n'),
        'single': ('uint64_t {symbol}(const struct kind_and_index *reference, void *context, ' + parameters + ')\n{{\n'
                   '    struct resolved *resolved = resolve(context, reference->kind, reference->index);\n'
                   '    return resolved->virtual_table[called_slot / sizeof(resolved_slot)](resolved, context, '
                   + arguments + ');\n}}\n'),
    }


MATCHING_TEMPLATES['resolves_kind_and_index_then_calls_slot_0x60_with_pointer'] = resolve_then_pass_arguments_template(
    0x60, 'void *argument', 'argument')
MATCHING_TEMPLATES['resolves_kind_and_index_then_calls_slot_0x60_with_dword'] = resolve_then_pass_arguments_template(
    0x60, 'uint32_t argument', 'argument')
MATCHING_TEMPLATES['resolves_kind_and_index_then_calls_slot_0x68_with_dword_and_pointer'] = (
    resolve_then_pass_arguments_template(0x68, 'uint32_t argument, void *pointer', 'argument, pointer'))

# Objects freed to the heap that owns their block (heap_owning): the destructor slot, then the
# heap's free slot +0x70 (game/engine/small_relative_families.cpp, release_and_free_thunks.cpp).
OWNING_HEAP_SHARED = ('struct heap;\ntypedef void (*heap_slot)(struct heap *heap, void *block);\n'
                      'struct heap {\n    const heap_slot *virtual_table;\n};\n\n'
                      'struct heap *heap_owning(const void *block);\n\nenum { free_slot = 0x70 };\n\n'
                      'struct object;\ntypedef void (*object_slot)(struct object *object);\n'
                      'struct object {\n    const object_slot *virtual_table;\n};\n')
MATCHING_TEMPLATES['destroys_and_frees_object_through_owning_heap'] = {
    'header': '// Destroy (table slot +0x8) and free a set object to the heap that owns it.\n',
    'shared': OWNING_HEAP_SHARED + '\nenum { destroy_slot = 0x8 };\n',
    'single': ('void {symbol}(struct object *object)\n{{\n    if (!object)\n        return;\n'
               '    struct heap *heap = heap_owning(object);\n'
               '    object->virtual_table[destroy_slot / sizeof(object_slot)](object);\n'
               '    heap->virtual_table[free_slot / sizeof(heap_slot)](heap, object);\n}}\n'),
}
MATCHING_TEMPLATES['destroys_second_argument_then_frees_it_to_owning_heap'] = {
    'header': '// Destroy (table slot +0x0) and free the set second argument to the heap that owns it.\n',
    'shared': OWNING_HEAP_SHARED,
    'single': ('void {symbol}(void *owner, struct object *object)\n{{\n    if (!object)\n        return;\n'
               '    struct heap *heap = heap_owning(object);\n    object->virtual_table[0](object);\n'
               '    heap->virtual_table[free_slot / sizeof(heap_slot)](heap, object);\n}}\n'),
}

HK_ARRAY_SHARED = (STDINT + '\nstruct hk_allocator;\n'
                   'typedef void (*hk_allocator_slot)(struct hk_allocator *allocator, void *data, int32_t bytes);\n'
                   'struct hk_allocator {\n    const hk_allocator_slot *virtual_table;\n};\n\n'
                   'extern struct hk_allocator havok_heap;\n\n'
                   'struct hk_array {\n    void *data;\n    int32_t size;\n    uint32_t capacity_and_flags;\n};\n\n'
                   'enum { buffer_free_slot = 0x28 };\n#define HK_ARRAY_DONT_DEALLOCATE 0x80000000u\n')


def clear_hk_array_template(element_size: int) -> dict:
    """Empty an hkArray, free a buffer it owns (capacity times the element size, as 32 bits) through
    the Havok heap 0x058018b0, then leave no buffer, marked not owned."""
    return {
        'header': f'// hkArray clear for {element_size}-byte elements.\n',
        'shared': HK_ARRAY_SHARED + f'\nenum {{ element_size = {element_size} }};\n',
        'single': ('void {symbol}(struct hk_array *array)\n{{\n    array->size = 0;\n'
                   '    if ((int32_t)array->capacity_and_flags >= 0) {{\n'
                   '        int32_t bytes = (int32_t)(array->capacity_and_flags * element_size);\n'
                   '        void *data = array->data;\n'
                   '        havok_heap.virtual_table[buffer_free_slot / sizeof(hk_allocator_slot)](&havok_heap, data, bytes);\n'
                   '    }}\n'
                   '    array->data = 0;\n    array->capacity_and_flags = HK_ARRAY_DONT_DEALLOCATE;\n}}\n'),
    }


MATCHING_TEMPLATES['clears_hk_array_of_8_byte_elements'] = clear_hk_array_template(8)
MATCHING_TEMPLATES['stores_minus_2_at_0x10_through_setter_then_returns_zero'] = {
    'header': '// The dword setter leaf_writes_dword_field_02a27850 with -2, then 0.\n',
    'shared': STDINT + '\nvoid leaf_writes_dword_field_02a27850(void *object, int32_t value);\n\nenum { stored_value = -2 };\n',
    'single': ('uint32_t {symbol}(void *object)\n{{\n'
               '    leaf_writes_dword_field_02a27850(object, stored_value);\n    return 0;\n}}\n'),
}
MATCHING_TEMPLATES['creates_0xe40_byte_object_with_0x020e9820'] = {
    'header': '// Allocate 0xe40 bytes (16-aligned) from the owner\'s allocator (slot +0x58), then construct (0x020e9820).\n',
    'shared': (STDINT + '\nstruct allocator;\n'
               'typedef void *(*allocate_function)(struct allocator *allocator, uint64_t size, uint64_t alignment);\n'
               'struct allocator {\n    const allocate_function *virtual_table;\n};\n\n'
               'struct owner {\n    struct allocator *allocator;\n};\n\n'
               'void construct_object(void *object, struct owner *owner);\n\n'
               'enum { allocate_slot = 0x58, object_size = 0xe40, object_alignment = 0x10 };\n'),
    'single': ('void *{symbol}(struct owner *owner)\n{{\n    struct allocator *allocator = owner->allocator;\n'
               '    void *object = allocator->virtual_table[allocate_slot / sizeof(allocate_function)](\n'
               '        allocator, object_size, object_alignment);\n    if (!object)\n        return 0;\n'
               '    construct_object(object, owner);\n    return object;\n}}\n'),
}
MATCHING_TEMPLATES['adds_reference_on_interface_id_0x04b2f320'] = {
    'header': '// Interface query: on the 16-byte id 0x04b2f320, add a reference (slot +0x8) and hand the object out; always 0x80000004.\n',
    'shared': (STDINT + '\nstruct interface;\ntypedef void (*interface_slot)(struct interface *object);\n'
               'struct interface {\n    const interface_slot *virtual_table;\n};\n\n'
               'extern const uint8_t handed_out_interface_id[];\n'
               'int32_t compare_memory(const void *left, const void *right, uint64_t size);\n\n'
               'enum { interface_id_size = 0x10, add_reference_slot = 0x8 };\n'
               '#define NO_INTERFACE 0x80000004u\n'),
    'single': ('uint32_t {symbol}(struct interface *object, const void *id, struct interface **out)\n{{\n'
               '    if (compare_memory(id, handed_out_interface_id, interface_id_size) == 0) {{\n'
               '        object->virtual_table[add_reference_slot / sizeof(interface_slot)](object);\n'
               '        *out = object;\n    }}\n    return NO_INTERFACE;\n}}\n'),
}
MATCHING_TEMPLATES['frees_string_at_0x10_through_allocator_at_0x30_then_deletes'] = {
    'header': '// Deleting destructor: a heap string buffer (+0x10, capacity +0x28 of 8 or more) freed through the allocator at +0x30 (slot +0x70), then operator delete.\n',
    'shared': (STDINT + '\nstruct heap;\ntypedef void (*heap_slot)(struct heap *heap, void *block);\n'
               'struct heap {\n    const heap_slot *virtual_table;\n};\n\n'
               'struct string_owner {\n    char unknown_0x0[0x10];\n    void *buffer;\n    char unknown_0x18[0x10];\n'
               '    uint64_t capacity;\n    struct heap *allocator;\n};\n\n'
               'void operator_delete(void *object);\n\nenum { free_slot = 0x70, heap_buffer_capacity = 8 };\n'),
    'single': ('void {symbol}(struct string_owner *object)\n{{\n    if (object->capacity >= heap_buffer_capacity)\n'
               '        object->allocator->virtual_table[free_slot / sizeof(heap_slot)](object->allocator, object->buffer);\n'
               '    operator_delete(object);\n}}\n'),
}

NAMED_RESOURCE_SHARED = (STDINT + '\nstruct registry;\nextern struct registry *named_resource_registry;\n'
                         'void *registry_find(struct registry *registry, const uint16_t *name);\n'
                         'void registry_release(struct registry *registry, void *entry, int32_t a, int32_t b);\n'
                         'void handle_release(void *handle);\n\n'
                         'enum { inline_capacity = 8 };\n\n'
                         'struct wide_string {\n    uint64_t unknown_0x0;\n'
                         '    union {\n        uint16_t inline_text[inline_capacity];\n        uint16_t *heap;\n    } text;\n'
                         '    uint64_t size;\n    uint64_t capacity;\n};\n\n'
                         'static uint16_t *wide_text(struct wide_string *name)\n{\n'
                         '    return name->capacity >= inline_capacity ? name->text.heap : name->text.inline_text;\n}\n')


def named_resource_template(held_offset: int) -> dict:
    """Copies of the menu's named resource release (game/menu/named_resource_release.cpp): when held,
    release the handle; while the registry exists, release its entry for the name and empty the
    name; then mark it not loaded."""
    pad = hex(held_offset)
    return {
        'header': f'// Named resource release: held flag at +{pad}, handle +{hex(held_offset + 8)}, name +{hex(held_offset + 0x10)}.\n',
        'shared': NAMED_RESOURCE_SHARED + (
            f'\nstruct named_resource {{\n    char unknown_0x0[{pad}];\n    uint8_t held;\n    uint8_t loaded;\n'
            f'    char unknown_{hex(held_offset + 2)}[6];\n    void *handle;\n    struct wide_string name;\n}};\n'),
        'single': ('void {symbol}(struct named_resource *resource)\n{{\n    if (!resource->held)\n        return;\n'
                   '    if (resource->handle) {{\n        handle_release(resource->handle);\n        resource->handle = 0;\n    }}\n'
                   '    if (named_resource_registry) {{\n'
                   '        void *entry = registry_find(named_resource_registry, wide_text(&resource->name));\n'
                   '        if (named_resource_registry && entry)\n'
                   '            registry_release(named_resource_registry, entry, 1, 1);\n'
                   '        resource->name.size = 0;\n        wide_text(&resource->name)[0] = 0;\n    }}\n'
                   '    resource->loaded = 0;\n}}\n'),
    }


MATCHING_TEMPLATES['releases_named_resource_held_at_0x70'] = named_resource_template(0x70)
MATCHING_TEMPLATES['releases_named_resource_held_at_0x68'] = named_resource_template(0x68)
# Delegate events (game/engine/delegate_event.h): the poster holds at +0x50 an Itanium pointer to
# member function bound to an object (+0x50 the object, +0x58/+0x60 the pointer to member, +0x68 a
# context dword). C++: clang loads the pointer to member as one value, which is why the originals
# read its function word again after the null check. The event is built on the stack, whose
# address the originals pass, so they check the stack canary.
DELEGATE_EVENT_SHARED = (STDINT + '\nstruct Event {\n    uint32_t kind;\n    uint32_t value;\n    uint64_t data;\n};\n\n'
                         'struct Listener;\ntypedef void (Listener::*Handler)(const Event *event, uint32_t context);\n\n'
                         'struct Delegate {\n    Listener *object;\n    Handler handler;\n    uint32_t context;\n};\n\n'
                         'struct Poster {\n    char unknown_0x0[0x50];\n    Delegate delegate;\n};\n')
MATCHING_TEMPLATES['posts_event_to_delegate_at_0x50'] = {
    'header': '// Delegate event: when the delegate at +0x50 is set, call it with {K, a dword, a qword} and its context. The originals check the stack canary.\n',
    'flags': 'ps4-o2-sspall',
    'suffix': '.cpp',
    'shared': DELEGATE_EVENT_SHARED,
    'per_value': ('enum {{ event_kind_{name} = {value} }};\n'
                  'extern "C" void {symbol}(Poster *poster, uint32_t value, uint64_t data)\n{{\n'
                  '    const Delegate &delegate = poster->delegate;\n    if (!delegate.handler)\n        return;\n'
                  '    const Event event = {{ event_kind_{name}, value, data }};\n'
                  '    (delegate.object->*delegate.handler)(&event, delegate.context);\n}}\n'),
}
MATCHING_TEMPLATES['posts_text_event_to_delegate_at_0x50'] = {
    'header': ('// Text event: assign the text at +0x48 to the wide string (wide_string_assign), then post {2, unset, the string}\n'
               '// to the delegate at +0x50 when it is set. The originals check the stack canary.\n'),
    'flags': 'ps4-o2-sspall',
    'suffix': '.cpp',
    'shared': (DELEGATE_EVENT_SHARED.replace('    char unknown_0x0[0x50];\n', '    char unknown_0x0[0x48];\n    const uint16_t *text;\n')
               + '\nextern "C" uint64_t c_wcslen(const uint16_t *text);\n'
               'extern "C" void wide_string_assign(void *string, const uint16_t *text, uint64_t length);\n\n'
               'enum { text_event_kind = 2 };\n'),
    'single': ('extern "C" void {symbol}(Poster *poster, void *string)\n{{\n'
               '    const uint16_t *text = poster->text;\n'
               '    uint64_t length = text[0] != 0 ? c_wcslen(text) : 0;\n'
               '    wide_string_assign(string, text, length);\n'
               '    const Delegate &delegate = poster->delegate;\n    if (!delegate.handler)\n        return;\n'
               '    Event event;\n    event.kind = text_event_kind;\n    event.data = (uint64_t)string;\n'
               '    (delegate.object->*delegate.handler)(&event, delegate.context);\n}}\n'),
}
MATCHING_TEMPLATES['removes_debug_menu_entry_keyed_by_object'] = {
    'header': ('// Debug menu entry removal: when the manager (0x058b3570) exists, the key {the object, the interned name\n'
               '// 0x04dd85f0} is removed (0x013a33a0, flags 1 and 1) and the name destroyed. The originals check the stack canary.\n'),
    'flags': 'ps4-o2-sspall',
    'shared': (STDINT + '\nstruct debug_menu_manager;\n\nstruct interned_name {\n    void *handle;\n};\n\n'
               'struct menu_key {\n    const void *owner;\n    struct interned_name name;\n};\n\n'
               'extern struct debug_menu_manager *debug_menu_manager_instance;\nextern const uint16_t entry_key_name[];\n'
               'void debug_menu_remove(struct debug_menu_manager *menu, struct menu_key *key, int32_t a, int32_t b);\n'
               'void interned_name_construct(struct interned_name *name, const uint16_t *text);\n'
               'void interned_name_destroy(struct interned_name *name);\n\n'
               'enum { menu_remove_flag_a = 1, menu_remove_flag_b = 1 };\n'),
    'single': ('void {symbol}(const void *object)\n{{\n'
               '    struct debug_menu_manager *menu = debug_menu_manager_instance;\n    if (!menu)\n        return;\n'
               '    struct menu_key key;\n    key.owner = object;\n'
               '    interned_name_construct(&key.name, entry_key_name);\n'
               '    debug_menu_remove(menu, &key, menu_remove_flag_a, menu_remove_flag_b);\n'
               '    interned_name_destroy(&key.name);\n}}\n'),
}
MATCHING_TEMPLATES['finds_path_entry_by_text'] = {
    'header': ('// Path entry lookup: the key {the text, hash 0, marked stale} in the table at +0x68 (path_table_find).\n'
               '// The originals check the stack canary.\n'),
    'flags': 'ps4-o2-sspall',
    'shared': (STDINT + '\nstruct path_key {\n    const uint16_t *text;\n    uint32_t hash;\n    uint8_t hash_stale;\n};\n\n'
               'struct path_table_holder {\n    char unknown_0x0[0x68];\n    char table[1];\n};\n\n'
               'void *path_table_find(void *table, struct path_key *key);\n\nenum { hash_stale = 1 };\n'),
    'single': ('void *{symbol}(struct path_table_holder *holder, const uint16_t *text)\n{{\n'
               '    void *table = holder->table;\n'
               '    struct path_key key;\n    key.text = text;\n    key.hash = 0;\n    key.hash_stale = hash_stale;\n'
               '    return path_table_find(table, &key);\n}}\n'),
}
MATCHING_TEMPLATES['copies_entry_found_by_key_at_0x30'] = {
    'header': ('// Keyed store read: 1 when the key is absent from the tree at +0x30 or *size is too small (then *size\n'
               '// becomes the entry\'s size); else the entry\'s data is copied and 0. The originals check the stack canary.\n'),
    'flags': 'ps4-o2-sspall',
    'shared': (STDINT + '\nstruct node {\n    char unknown_0x0[0x20];\n    const void *data;\n    uint32_t size;\n};\n\n'
               'struct tree {\n    char unknown_0x0[8];\n    struct node *end;\n};\n\n'
               'struct keyed_store {\n    char unknown_0x0[0x30];\n    struct tree tree;\n};\n\n'
               'struct iterator {\n    char unknown_0x0[0x10];\n    struct node *node;\n};\n\n'
               'void find_entry(struct iterator *found, struct tree *tree, const void *key);\n'
               'void *copy_bytes(void *destination, const void *source, uint64_t count);\n'),
    'single': ('uint32_t {symbol}(struct keyed_store *store, const void *key, uint32_t *size, void *data)\n{{\n'
               '    struct iterator found;\n    find_entry(&found, &store->tree, key);\n'
               '    struct node *node = found.node;\n    if (node == store->tree.end)\n        return 1;\n'
               '    uint32_t entry_size = node->size;\n'
               '    if (*size < entry_size) {{\n        *size = entry_size;\n        return 1;\n    }}\n'
               '    copy_bytes(data, node->data, entry_size);\n    return 0;\n}}\n'),
}
# Layout-sized blocks (game/engine/keyed_store_and_layout_block.cpp, game/engine/kind_sized_storage.cpp):
# 4-byte indices, then 4-byte or 16-byte elements; the element count is three per count, three per
# count plus two, or the count, as the layout kind (table slot +0x88, its low bit ignored) asks.
# Blocks come from and go back to the allocator at 0x05ac8288. The 16-byte sizes sign-extend both
# counts before scaling either, as the originals do (vector_block_size).
LAYOUT_BLOCK_SHARED = (STDINT + '\nstruct layout_object;\n'
                       'typedef int32_t (*layout_kind_function)(struct layout_object *object, uint32_t part);\n\n'
                       'enum { layout_kind_slot = 0x88 };\n\n'
                       'struct layout_object {\n    const layout_kind_function *virtual_table;\n    uint8_t *block;\n'
                       '    uint8_t *elements;\n    int32_t count;\n};\n\n'
                       'extern void *block_allocator;\n'
                                              'uint64_t free_sized(void *allocator, void *block, uint64_t size, uint64_t alignment);\n\n'
                       'enum {\n    kind_mask = ~1,\n    kind_triples = 4,\n    kind_triples_plus_two = 6,\n'
                       '    elements_per_count = 3,\n    extra_elements = 2,\n    whole_object = 0,\n'
                       '    index_bytes = 4,\n    packed_alignment = 4\n};\n\n'
                       'static int32_t layout_kind(struct layout_object *object)\n{\n'
                       '    return object->virtual_table[layout_kind_slot / sizeof(layout_kind_function)](object, whole_object) & kind_mask;\n}\n\n'
                       'static int32_t element_count(struct layout_object *object)\n{\n'
                       '    if (layout_kind(object) == kind_triples)\n'
                       '        return (int32_t)(elements_per_count * (uint32_t)object->count);\n'
                       '    int32_t kind = layout_kind(object);\n    uint32_t count = (uint32_t)object->count;\n'
                       '    if (kind == kind_triples_plus_two)\n'
                       '        return (int32_t)(elements_per_count * count + extra_elements);\n'
                       '    return (int32_t)count;\n}\n')
MATCHING_TEMPLATES['frees_layout_block_align_4'] = {
    'header': '// Packed layout block free: 4-byte indices and elements, 4-aligned; then no block.\n',
    'shared': LAYOUT_BLOCK_SHARED,
    'single': ('_Bool {symbol}(struct layout_object *object)\n{{\n    if (object->block) {{\n'
               '        void *allocator = block_allocator;\n        int32_t elements = element_count(object);\n'
               '        uint64_t size = ((uint64_t)(int64_t)elements + (uint64_t)(int64_t)object->count) * index_bytes;\n'
               '        free_sized(allocator, object->block, size, packed_alignment);\n'
               '    }}\n    object->elements = 0;\n    object->block = 0;\n    return 1;\n}}\n'),
}
MATCHING_TEMPLATES['forwards_to_referenced_node_slot_0x28'] = {
    'header': '// Resolve the node by kind and index (0x02c4f560), then its slot +0x28 with the context, the argument and the\n'
              '// flag (the low byte of the fourth argument, as the originals pass it).\n',
    'shared': (STDINT + '\nstruct node;\ntypedef void *(*node_method)(struct node *node, void *context, void *argument, uint8_t flag);\n'
               'struct node {\n    const node_method *virtual_table;\n};\n\n'
               'struct node_reference {\n    char unknown_0x0[8];\n    uint16_t kind;\n    int16_t index;\n};\n\n'
               'struct node *resolve(void *context, uint16_t kind, int16_t index);\n\nenum { forwarded_slot = 0x28 };\n'),
    'single': ('void *{symbol}(const struct node_reference *reference, void *context, void *argument, uint32_t flag)\n{{\n'
               '    struct node *node = resolve(context, reference->kind, reference->index);\n'
               '    return node->virtual_table[forwarded_slot / sizeof(node_method)](node, context, argument, (uint8_t)flag);\n}}\n'),
}


MATCHING_TEMPLATES['posts_event_9_when_accepted'] = {
    'header': ('// Event handling: the base handler (0x0139c240); unless the event\'s stop bits (0x90 in the byte at +0x1b)\n'
               '// are set and when the handler accepts it (slot +0x78), post event 9 (0x0139bc30).\n'),
    'shared': (STDINT + '\nstruct handler;\nstruct event_info {\n    char unknown_0x0[0x1b];\n    uint8_t flags_high_byte;\n};\n\n'
               'typedef uint8_t (*accepts_event)(struct handler *handler, struct event_info *event);\n'
               'struct handler {\n    const accepts_event *virtual_table;\n};\n\n'
               'void handle_event_base(struct handler *handler, void *source, struct event_info *event);\n'
               'void post_handler_event(struct handler *handler, int32_t kind, void *source, uint64_t value, struct event_info *event);\n\n'
               'enum { accepts_slot = 0x78, event_stop_bits = 0x90, accepted_event_kind = 9, accepted_event_value = 0 };\n'),
    'single': ('void {symbol}(struct handler *handler, void *source, struct event_info *event)\n{{\n'
               '    handle_event_base(handler, source, event);\n'
               '    if (event->flags_high_byte & event_stop_bits)\n        return;\n'
               '    if (handler->virtual_table[accepts_slot / sizeof(accepts_event)](handler, event) == 0)\n        return;\n'
               '    post_handler_event(handler, accepted_event_kind, source, accepted_event_value, event);\n}}\n'),
}
MATCHING_TEMPLATES['releases_0x18_byte_elements_at_0x18_then_empties'] = {
    'header': '// Release every 0x18-byte element of the array at +0x18 (0x02fa7940), then empty it.\n',
    'shared': ('struct element {\n    char unknown_bytes[0x18];\n};\n\n'
               'struct element_array {\n    char unknown_0x0[0x18];\n    struct element *begin;\n    struct element *end;\n};\n\n'
               'void release_element(struct element *element);\n'),
    'single': ('void {symbol}(struct element_array *array)\n{{\n    struct element *element = array->begin;\n'
               '    struct element *end = array->end;\n'
               '    for (; element != end; ++element)\n'
               '        release_element(element);\n    array->end = array->begin;\n}}\n'),
}
# Id selectors (game/engine/virtual_method_families.cpp): a selected id (+0x20), the slot it is
# mirrored to (+0x28), a list of 0x18-byte entries with their id at +0x10 (+0x30), a locked flag.
ID_SELECTOR_SHARED = (STDINT + '\nstruct id_entry {\n    char unknown_0x0[0x10];\n    uint32_t id;\n    char unknown_0x14[4];\n};\n\n'
                      'struct id_list {\n    char unknown_0x0[0x18];\n    struct id_entry *begin;\n    struct id_entry *end;\n};\n\n'
                      'struct id_selector {\n    char unknown_0x0[0xc];\n    uint8_t flags;\n    char unknown_0xd[0x13];\n'
                      '    uint32_t id;\n    uint32_t *id_slot;\n    struct id_list *list;\n};\n\n'
                      'enum { selector_locked = 1, no_index = -1 };\n')
MATCHING_TEMPLATES['selects_entry_id_by_index'] = {
    'header': '// Id selector: unless locked, select the id of the entry at the index (when in range), mirror it and apply it (0x02762360).\n',
    'shared': ID_SELECTOR_SHARED + '\nvoid apply_selected_id(struct id_selector *selector);\n',
    'single': ('void {symbol}(struct id_selector *selector, uint32_t index)\n{{\n'
               '    if (selector->flags & selector_locked)\n        return;\n    uint64_t position = index;\n'
               '    const struct id_list *list = selector->list;\n'
               '    if (position >= (uint64_t)(list->end - list->begin))\n        return;\n'
               '    uint32_t id = list->begin[position].id;\n    selector->id = id;\n    *selector->id_slot = id;\n'
               '    apply_selected_id(selector);\n}}\n'),
}


def static_vtable_setter_template(object_name: str) -> dict:
    """The guarded initialization the compiler emits for one static object of a class with virtual
    functions: unless the guard's first byte says it is done, store the vtable past its header (offset
    to top and type info) and set the guard. The object, its guard and its vtable are external, so
    each address comes from the global offset table (relaxed to lea by the linker)."""
    return {
        'header': f'// Guarded static initializer: give {object_name} its vtable once.\n',
        'shared': (STDINT + '\nunion static_guard {\n    uint64_t value;\n    uint8_t initialized;\n};\n\n'
                   'struct static_object {\n    const void *const *vtable;\n};\n\n'
                   'enum { vtable_header_entries = 2 };\n\n'
                   f'extern struct static_object {object_name};\n'
                   f'extern union static_guard {object_name}_guard;\n'
                   f'extern const void *const {object_name}_vtable[];\n'),
        'single': ('void {symbol}(void)\n{{\n'
                   f'    if ({object_name}_guard.initialized)\n        return;\n'
                   f'    {object_name}.vtable = {object_name}_vtable + vtable_header_entries;\n'
                   f'    {object_name}_guard.value = 1;\n}}}}\n'),
    }


MATCHING_TEMPLATES['sets_static_vtable_at_0x05ac59b0'] = static_vtable_setter_template('static_object_05ac59b0')
MATCHING_TEMPLATES['sets_static_vtable_at_0x05ac59c0'] = static_vtable_setter_template('static_object_05ac59c0')
MATCHING_TEMPLATES['sets_static_vtable_at_0x05ac59d0'] = static_vtable_setter_template('static_object_05ac59d0')


MATCHING_TEMPLATES['calls_delegate_at_0x18_else_virtual_0x80'] = {
    'header': ('// Delegate call with a fallback: when the handler at +0x30 is set, tail-call it on the object at +0x18 with the\n'
               '// second argument and the dword at +0x40; else tail-call slot 0x80 of the second argument with the text "(none)".\n'),
    'suffix': '.cpp',
    'shared': (STDINT + '\nstruct Target;\ntypedef uint64_t (*describe_method)(Target *target, const char16_t *text);\n\n'
               'struct Target {\n    const describe_method *virtual_table;\n};\n\n'
               'struct Listener;\ntypedef uint64_t (Listener::*Handler)(Target *target, uint32_t context);\n\n'
               'struct Record {\n    char unknown_0x0[0x18];\n    Listener *object;\n    char unknown_0x20[0x10];\n'
               '    Handler handler;\n    uint32_t context;\n};\n\n'
               'extern const char16_t none_text[];\nenum { describe_slot = 0x80 };\n'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, Target *target)\n{{\n'
               '    if (record->handler)\n        return (record->object->*record->handler)(target, record->context);\n'
               '    return target->virtual_table[describe_slot / sizeof(describe_method)](target, none_text);\n}}\n'),
}


MATCHING_TEMPLATES['posts_record_event_to_delegate_at_0x8'] = {
    'header': ('// Record event: when the record and its two pointers are set and the delegate at +8 has an object, build an\n'
               '// event on the stack (base constructor, then its vtable and the pointers), pass it to the delegate with its\n'
               '// context, and destroy it. The originals check the stack canary.\n'),
    'flags': 'ps4-o2-sspall',
    'suffix': '.cpp',
    'shared': (STDINT + '\nstruct Record {\n    void *first;\n    char unknown_0x8[0x8];\n    void *second;\n};\n\n'
               'struct RecordEvent {\n    const uint8_t *vtable;\n    char unknown_0x8[0x18];\n    void *second;\n    void *first;\n};\n\n'
               'struct Listener;\ntypedef void (Listener::*Handler)(RecordEvent *event, uint32_t context);\n\n'
               'struct Delegate {\n    Listener *object;\n    Handler handler;\n    uint32_t context;\n};\n\n'
               'struct Poster {\n    char unknown_0x0[0x8];\n    Delegate delegate;\n};\n\n'
               'extern "C" void construct_event_base(RecordEvent *event);\nextern "C" void destroy_event(RecordEvent *event);\n'
               'extern "C" const uint8_t record_event_vtable[];\nenum { vtable_address_point = 0x10 };\n'),
    'single': ('extern "C" void {symbol}(const Poster *poster, const Record *record)\n{{\n'
               '    if (!record)\n        return;\n    void *second = record->second;\n    if (!second)\n        return;\n'
               '    void *first = record->first;\n    if (!first || !poster->delegate.object)\n        return;\n'
               '    const Delegate &delegate = poster->delegate;\n    RecordEvent event;\n    construct_event_base(&event);\n'
               '    event.vtable = record_event_vtable + vtable_address_point;\n'
               '    event.second = second;\n    event.first = first;\n'
               '    (delegate.object->*delegate.handler)(&event, delegate.context);\n    destroy_event(&event);\n}}\n'),
}


# The empty static wide string every translation unit that includes its header initializes (symbols/families.csv;
# replacement in game/engine/static_wide_string_family.cpp). The string is a class template's static member, so
# each unit emits its own guarded dynamic initialization under the compiler's name, without a frame pointer.
MATCHING_TEMPLATES['initialize_static_wide_string'] = {
    'header': ('// Static empty wide string: unless its guard is set, construct the class template\'s static member\n'
               '// (take the default heap, creating it once; check the heap\'s info; empty inline text), register\n'
               '// its destructor and set the guard. Every member is one unit\'s copy of this initializer.\n'),
    'flags': 'ps4-o2-sspall',
    'suffix': '.cpp',
    'function': '__cxx_global_var_init',
    'symbol_names': {
        '_ZN16StaticWideStringI9EmptyTextE8instanceE': 'instance',
        '_ZGVN16StaticWideStringI9EmptyTextE8instanceE': 'initialization_guard',
        '_ZN10WideStringD1Ev': 'destroy_instance',
        '__dso_handle': 'destructor_dso',
    },
    'shared': (STDINT + '\nstruct HeapInfo {\n    uint8_t flags;\n    uint8_t unknown_0x1[7];\n};\n\n'
               'struct Heap;\ntypedef void (*info_method)(HeapInfo *info, Heap *heap, int32_t query);\n\n'
               'struct Heap {\n    const info_method *virtual_table;\n};\n\n'
               'enum { info_slot = 0x20, heap_info_valid = 0x20, invalid_heap_line = 0x3e, inline_capacity = 8 };\n\n'
               'extern "C" Heap *default_heap;\nextern "C" Heap *acquire_default_allocator();\n'
               'extern "C" void fatal_error(void *context, int32_t line, const char *message, ...);\n'
               'extern "C" const char invalid_heap_message[];\n\n'
               'struct WideString {\n    uint64_t unknown_0x00;\n    union {\n        char16_t inline_text[inline_capacity];\n'
               '        char16_t *heap_text;\n    };\n    uint64_t size;\n    uint64_t capacity;\n    Heap *heap;\n    uint8_t owns;\n\n'
               '    WideString()\n    {\n        Heap *default_one = default_heap;\n        if (!default_one) {\n'
               '            default_one = acquire_default_allocator();\n            default_heap = default_one;\n        }\n'
               '        HeapInfo info;\n        default_one->virtual_table[info_slot / sizeof(info_method)](&info, default_one, 0);\n'
               '        if ((info.flags & heap_info_valid) == 0)\n            fatal_error(0, invalid_heap_line, invalid_heap_message);\n'
               '        heap = default_one;\n        capacity = inline_capacity - 1;\n        size = 0;\n        inline_text[0] = u\'\\0\';\n'
               '        owns = 1;\n    }\n    ~WideString();\n};\n\n'
               'template <typename Text>\nstruct StaticWideString {\n    static WideString instance;\n};\n\n'
               'template <typename Text>\nWideString StaticWideString<Text>::instance;\n'),
    'single': 'struct EmptyText;\ntemplate struct StaticWideString<EmptyText>;\n',
}

# The thread's allocator (symbols/families.csv; replacements in game/engine/thread_allocator_free.h): a thread-local
# holder's allocator (+0x58) allocates through slot 0x10 and frees a sized block through slot 0x18. The originals
# reach the thread-local through __tls_get_addr, which the linker relaxed (tools/match.py, TLS_GENERAL_DYNAMIC).
THREAD_ALLOCATOR_SHARED = (STDINT + '\nstruct thread_allocator;\n'
                           'typedef void *(*allocate_method)(struct thread_allocator *allocator, uint64_t size);\n'
                           'typedef uint64_t (*free_sized_method)(struct thread_allocator *allocator, void *object, uint32_t size);\n\n'
                           'struct thread_allocator_vtable {\n    uint8_t unknown_0x0[0x10];\n    allocate_method allocate;\n'
                           '    free_sized_method free_sized;\n};\n\n'
                           'struct thread_allocator {\n    const struct thread_allocator_vtable *vtable;\n};\n\n'
                           'struct thread_allocator_holder {\n    uint8_t unknown_0x0[0x58];\n    struct thread_allocator *allocator;\n};\n\n'
                           'extern __thread struct thread_allocator_holder *thread_allocator_holder;\n\n'
                           'static struct thread_allocator *thread_allocator(void)\n{\n'
                           '    return thread_allocator_holder->allocator;\n}\n\n'
                           'static uint64_t free_sized(void *object, uint32_t size)\n{\n'
                           '    struct thread_allocator *allocator = thread_allocator();\n'
                           '    return allocator->vtable->free_sized(allocator, object, size);\n}\n')
THREAD_ALLOCATOR_NAMES = {'thread_allocator_holder': 'thread_allocator_offset'}
"""The thread-local holder is named by the GOT slot that holds its offset from the thread pointer."""

MATCHING_TEMPLATES['frees_object_through_thread_allocator'] = {
    'header': ('// Deleting free: hand the object back to the thread\'s allocator with its allocation size (the upper half of\n'
               '// the header after the vtable), or the class size when that says size_default.\n'),
    'symbol_names': THREAD_ALLOCATOR_NAMES,
    'shared': (THREAD_ALLOCATOR_SHARED + '\nenum { size_default = 0xffff, half_bits = 16 };\n\n'
               'struct object_header {\n    uint32_t count : half_bits;\n    uint32_t allocation_size : half_bits;\n};\n\n'
               'struct headed_object {\n    const void *vtable;\n    struct object_header header;\n};\n\n'
               'static uint32_t allocation_size(const struct headed_object *object, uint32_t class_size)\n{\n'
               '    uint32_t size = object->header.allocation_size;\n'
               '    return size != size_default ? size : class_size;\n}\n\n'
               'static uint64_t free_object(struct headed_object *object, uint32_t class_size)\n{\n'
               '    struct thread_allocator *allocator = thread_allocator();\n'
               '    return allocator->vtable->free_sized(allocator, object, allocation_size(object, class_size));\n}\n'),
    'per_value': ('enum {{ class_size_{name} = {value} }};\nuint64_t {symbol}(struct headed_object *object)\n{{\n'
                  '    return free_object(object, class_size_{name});\n}}\n'),
}

MATCHING_TEMPLATES['deletes_sized_through_thread_allocator'] = {
    'header': '// Sized delete: nothing for a null pointer, else free the object through the thread\'s allocator.\n',
    'symbol_names': THREAD_ALLOCATOR_NAMES,
    'shared': THREAD_ALLOCATOR_SHARED,
    'per_value': ('enum {{ size_{name} = {value} }};\nvoid {symbol}(void *object)\n{{\n'
                  '    if (object)\n        free_sized(object, size_{name});\n}}\n'),
}

MATCHING_TEMPLATES['allocates_from_thread_allocator'] = {
    'header': '// Allocation of a fixed size from the thread\'s allocator.\n',
    'symbol_names': THREAD_ALLOCATOR_NAMES,
    'shared': THREAD_ALLOCATOR_SHARED,
    'per_value': ('enum {{ size_{name} = {value} }};\nvoid *{symbol}(void)\n{{\n'
                  '    struct thread_allocator *allocator = thread_allocator();\n'
                  '    return allocator->vtable->allocate(allocator, size_{name});\n}}\n'),
}

MATCHING_TEMPLATES['deleting_destructor_freeing_0x28_bytes'] = {
    'header': ('// Deleting destructor: the base class destructor stores its vtable (past the two header entries), then the\n'
               '// sized delete hands the 0x28-byte object to the thread\'s allocator unless it is null.\n'),
    'symbol_names': THREAD_ALLOCATOR_NAMES,
    'shared': (THREAD_ALLOCATOR_SHARED + '\nenum { vtable_header_entries = 2, object_size = 0x28 };\n\n'
               'struct object {\n    const void *const *vtable;\n};\n\n'
               'extern const void *const deleting_destructor_base_vtable[];\n\n'
               'static void delete_sized(void *object, uint32_t size)\n{\n    if (object)\n        free_sized(object, size);\n}\n'),
    'single': ('void {symbol}(struct object *object)\n{{\n'
               '    object->vtable = deleting_destructor_base_vtable + vtable_header_entries;\n'
               '    delete_sized(object, object_size);\n}}\n'),
}

# Engine arrays (symbols/families.csv; replacements in game/engine/array_reserve.h). A failed allocation inside a
# transaction (thread-local flag) long-jumps to the thread's transaction buffer, else it is a fatal error.
TRANSACTION_SHARED = ('\nextern __thread int32_t transaction_active;\nextern __thread uint8_t transaction_jump_buffer[];\n'
                      'extern void c_longjmp(void *buffer, int32_t value) __attribute__((noreturn));\n'
                      'extern void fatal_error(void *context, int32_t line, const char *message, ...);\n'
                      'extern const char transaction_failed_message[];\n\nenum { transaction_failed_line = 0x109 };\n\n'
                      'static void report_failed_allocation(void)\n{\n    if (transaction_active)\n'
                      '        c_longjmp(transaction_jump_buffer, 1);\n'
                      '    fatal_error(0, transaction_failed_line, transaction_failed_message);\n}\n')
TRANSACTION_NAMES = {'transaction_active': 'transaction_active_offset',
                     'transaction_jump_buffer': 'transaction_jump_buffer_offset'}
"""The thread-locals are named by the GOT slots holding their offsets from the thread pointer."""

ARRAY_ALLOCATOR_SHARED = ('\nstruct allocator;\n'
                          'typedef void *(*allocate_method)(struct allocator *allocator, uint64_t size, uint64_t alignment);\n'
                          'typedef void (*free_method)(struct allocator *allocator, void *block);\n\n'
                          'struct allocator_vtable {\n    uint8_t unknown_0x0[0x58];\n    allocate_method allocate;\n'
                          '    uint8_t unknown_0x60[0x10];\n    free_method free;\n};\n\n'
                          'struct allocator {\n    const struct allocator_vtable *vtable;\n};\n')


def array_reserve_template(element_declaration: str, element: str, description: str, alignment: int = 8) -> dict:
    """Array reserve for one element type: allocate room for the capacity (aligned to 8), copy the elements over
    (each placement checks its address), free the old block and set begin, end and the capacity end. The
    copy takes the bounds by value, so begin and end are read again after it, as in the originals. ALIGNMENT is the
    allocation's alignment."""
    pointer = element + '*' if element.endswith('*') else element + ' *'
    pointer_to_const = element + ' const *'
    return {
        'header': f'// Array reserve of {description}.\n',
        'symbol_names': TRANSACTION_NAMES,
        'shared': (STDINT + ARRAY_ALLOCATOR_SHARED + TRANSACTION_SHARED + element_declaration +
                   f'\nenum {{ element_alignment = {alignment} }};\n\n'
                   f'struct element_array {{\n    uint64_t unknown_0x0;\n    {pointer}begin;\n    {pointer}end;\n'
                   f'    {pointer}capacity_end;\n    struct allocator *allocator;\n}};\n\n'
                   f'static void copy_elements({pointer_to_const}from, {pointer_to_const}last, {pointer}to)\n{{\n'
                   '    for (; from != last; ++to, ++from)\n        if (to)\n            *to = *from;\n}\n'),
        'single': ('void {symbol}(struct element_array *array, uint64_t capacity)\n{{\n'
                   f'    {pointer}buffer = array->allocator->vtable->allocate(array->allocator, capacity * sizeof({element}), element_alignment);\n'
                   '    if (!buffer)\n        report_failed_allocation();\n'
                   '    copy_elements(array->begin, array->end, buffer);\n'
                   f'    {pointer}begin = array->begin;\n    uint64_t count = array->end - begin;\n'
                   '    if (begin)\n        array->allocator->vtable->free(array->allocator, begin);\n'
                   '    array->capacity_end = buffer + capacity;\n    array->end = buffer + count;\n    array->begin = buffer;\n}}\n'),
    }


MATCHING_TEMPLATES['reallocates_array64'] = array_reserve_template('', 'void *', 'pointers')
MATCHING_TEMPLATES['reallocates_array_of_16_byte_elements'] = array_reserve_template(
    '\nstruct element {\n    uint64_t first;\n    uint64_t second;\n};\n', 'struct element', '16-byte elements')

MATCHING_TEMPLATES['reallocates_array_of_24_byte_handle_records'] = {
    'header': ('// Array reserve of handle records: copy-construct each handle into the new block (each placement checks\n'
               '// its address), destroy the old handles, free the old block and set begin, end and the capacity end.\n'),
    'symbol_names': TRANSACTION_NAMES,
    'shared': STDINT + ARRAY_ALLOCATOR_SHARED + TRANSACTION_SHARED + '\nstruct handle {\n    uint64_t unknown_0x0;\n    uint64_t unknown_0x8;\n};\n\nstruct handle_record {\n    struct handle handle;\n    uint32_t value;\n};\n\nextern void handle_copy_construct(struct handle *handle, const struct handle *from);\nextern void handle_destroy(struct handle *handle);\n\nenum { element_alignment = 8 };\n\nstruct record_array {\n    uint64_t unknown_0x0;\n    struct handle_record *begin;\n    struct handle_record *end;\n    struct handle_record *capacity_end;\n    struct allocator *allocator;\n};\n\nstatic void copy_records(const struct handle_record *from, const struct handle_record *last, struct handle_record *to)\n{\n    for (; from != last; ++to, ++from)\n        if (to) {\n            handle_copy_construct(&to->handle, &from->handle);\n            to->value = from->value;\n        }\n}\n\nstatic void destroy_records(struct handle_record *from, struct handle_record *last)\n{\n    for (; from != last; ++from)\n        handle_destroy(&from->handle);\n}\n\n',
    'single': 'void {symbol}(struct record_array *array, uint64_t capacity)\n{{\n    struct handle_record *buffer = array->allocator->vtable->allocate(array->allocator, capacity * sizeof(struct handle_record), element_alignment);\n    if (!buffer)\n        report_failed_allocation();\n    copy_records(array->begin, array->end, buffer);\n    uint64_t count = array->end - array->begin;\n    if (array->begin) {{\n        destroy_records(array->begin, array->end);\n        array->allocator->vtable->free(array->allocator, array->begin);\n    }}\n    array->capacity_end = buffer + capacity;\n    array->end = buffer + count;\n    array->begin = buffer;\n}}\n',
}

# Array reserve of counted references (game/engine/counted_reference_array_family.cpp): each reference is
# copied with a reference taken; the old ones are dropped (the last deletes its object through the heap that
# owns it) and cleared.
MATCHING_TEMPLATES['reallocates_array_of_counted_references'] = {
    'header': ('// Array reserve of counted references: copy each reference into the new block (each placement checks\n'
               '// its address) taking a reference, drop and clear the old ones, free the old block and set begin,\n'
               '// end and the capacity end.\n'),
    'symbol_names': TRANSACTION_NAMES,
    'shared': (STDINT + ARRAY_ALLOCATOR_SHARED + TRANSACTION_SHARED + '\n' + OWNING_HEAP_SHARED +
               '\nstruct counted {\n    const object_slot *virtual_table;\n    int32_t references;\n};\n\n'
               'struct reference {\n    struct counted *object;\n};\n\nenum { element_alignment = 8 };\n\n'
               'struct reference_array {\n    uint64_t unknown_0x0;\n    struct reference *begin;\n    struct reference *end;\n'
               '    struct reference *capacity_end;\n    struct allocator *allocator;\n};\n\n'
               'static void copy_references(const struct reference *from, const struct reference *last, struct reference *to)\n{\n'
               '    for (; from != last; ++to, ++from)\n        if (to) {\n            struct counted *object = from->object;\n'
               '            to->object = object;\n            if (object)\n                ++object->references;\n        }\n}\n\n'
               'static void drop_reference(struct reference *reference)\n{\n    struct counted *object = reference->object;\n'
               '    if (!object)\n        return;\n    if (--object->references == 0) {\n'
               '        struct heap *heap = heap_owning(object);\n        object->virtual_table[0]((struct object *)object);\n'
               '        heap->virtual_table[free_slot / sizeof(heap_slot)](heap, object);\n    }\n    reference->object = 0;\n}\n\n'
               'static void drop_references(struct reference *from, struct reference *last)\n{\n'
               '    for (; from != last; ++from)\n        drop_reference(from);\n}\n\n'),
    'single': ('void {symbol}(struct reference_array *array, uint64_t capacity)\n{{\n'
               '    struct reference *buffer = array->allocator->vtable->allocate(array->allocator, capacity * sizeof(struct reference), element_alignment);\n'
               '    if (!buffer)\n        report_failed_allocation();\n    copy_references(array->begin, array->end, buffer);\n'
               '    uint64_t count = array->end - array->begin;\n    if (array->begin) {{\n'
               '        drop_references(array->begin, array->end);\n        array->allocator->vtable->free(array->allocator, array->begin);\n    }}\n'
               '    array->capacity_end = buffer + capacity;\n    array->end = buffer + count;\n    array->begin = buffer;\n}}\n'),
}

# The same reserve over references to DLReferenceCountObject objects (game/engine/ref_object.h): the count is
# atomic and the last release destroys through the first slot; a count already at 0 or below is reported.
MATCHING_TEMPLATES['reallocates_array_of_ref_object_references'] = {
    'header': ('// Array reserve of reference-counted object references: copy each reference into the new block (each\n'
               '// placement checks its address) taking a reference, release and clear the old ones, free the old\n'
               '// block and set begin, end and the capacity end.\n'),
    'symbol_names': TRANSACTION_NAMES,
    'shared': (STDINT + ARRAY_ALLOCATOR_SHARED + TRANSACTION_SHARED +
               '\nstruct ref_object;\ntypedef void (*destroy_method)(struct ref_object *object);\n\n'
               'struct ref_object {\n    const destroy_method *virtual_table;\n    int32_t references;\n};\n\n'
               'struct reference {\n    struct ref_object *object;\n};\n\n'
               'extern const char message_invalid_unref[];\n\nenum { element_alignment = 8, line_invalid_unref = 0x3e };\n\n'
               'struct reference_array {\n    uint64_t unknown_0x0;\n    struct reference *begin;\n    struct reference *end;\n'
               '    struct reference *capacity_end;\n    struct allocator *allocator;\n};\n\n'
               'static void copy_references(const struct reference *from, const struct reference *last, struct reference *to)\n{\n'
               '    for (; from != last; ++to, ++from)\n        if (to) {\n            struct ref_object *object = from->object;\n'
               '            to->object = object;\n            if (object)\n'
               '                __atomic_fetch_add(&object->references, 1, __ATOMIC_SEQ_CST);\n        }\n}\n\n'
               'static void release_reference(struct reference *reference)\n{\n    struct ref_object *object = reference->object;\n'
               '    if (!object)\n        return;\n    int32_t before = __atomic_fetch_sub(&object->references, 1, __ATOMIC_SEQ_CST);\n'
               '    if (before == 1)\n        object->virtual_table[0](object);\n    else if (before <= 0)\n'
               '        fatal_error(0, line_invalid_unref, message_invalid_unref);\n    reference->object = 0;\n}\n\n'
               'static void release_references(struct reference *from, struct reference *last)\n{\n'
               '    for (; from != last; ++from)\n        release_reference(from);\n}\n\n'),
    'single': ('void {symbol}(struct reference_array *array, uint64_t capacity)\n{{\n'
               '    struct reference *buffer = array->allocator->vtable->allocate(array->allocator, capacity * sizeof(struct reference), element_alignment);\n'
               '    if (!buffer)\n        report_failed_allocation();\n    copy_references(array->begin, array->end, buffer);\n'
               '    uint64_t count = array->end - array->begin;\n    if (array->begin) {{\n'
               '        release_references(array->begin, array->end);\n        array->allocator->vtable->free(array->allocator, array->begin);\n    }}\n'
               '    array->capacity_end = buffer + capacity;\n    array->end = buffer + count;\n    array->begin = buffer;\n}}\n'),
}

# MSVC tree subtree copy (game/engine/tree_copy_family.cpp): each node bought from the tree's allocator with
# its links placed from the head (each read again: a link store may alias it), the value copied, then the
# parent and color set and both subtrees copied below it.
MATCHING_TEMPLATES['copies_tree_nodes_with_8_byte_value_at_0x1c'] = {
    'header': ('// Tree subtree copy: buy a node for every node of the subtree (links to the head, the value copied),\n'
               '// hang it under its new parent with the old color, and copy both subtrees below it; returns the new\n'
               '// root (the head for an empty subtree).\n'),
    'symbol_names': TRANSACTION_NAMES,
    'shared': (STDINT + ARRAY_ALLOCATOR_SHARED + TRANSACTION_SHARED +
               '\nstruct pair_value {\n    uint32_t first;\n    uint32_t second;\n};\n\n'
               'struct tree_node {\n    struct tree_node *left;\n    struct tree_node *parent;\n    struct tree_node *right;\n'
               '    uint8_t color;\n    uint8_t is_nil;\n    uint8_t unknown_0x1a[2];\n    struct pair_value value;\n};\n\n'
               'struct tree {\n    uint64_t unknown_0x0;\n    struct tree_node *head;\n    uint64_t size;\n'
               '    struct allocator *allocator;\n};\n\nenum { node_alignment = 8 };\n\n'
               '// Placement construction: a null place is skipped.\n'
               'static void construct_link(struct tree_node **link, struct tree_node *const *value)\n{\n'
               '    if (link)\n        *link = *value;\n}\n\n'
               'static struct tree_node *buy_node(struct tree *tree, const struct pair_value *value)\n{\n'
               '    struct tree_node *node = tree->allocator->vtable->allocate(tree->allocator, sizeof(struct tree_node), node_alignment);\n'
               '    if (!node)\n        report_failed_allocation();\n'
               '    construct_link(&node->left, &tree->head);\n    construct_link(&node->parent, &tree->head);\n'
               '    construct_link(&node->right, &tree->head);\n    node->color = 0;\n    node->is_nil = 0;\n'
               '    node->value = *value;\n    return node;\n}\n\n'),
    'single': ('struct tree_node *{symbol}(struct tree *tree, struct tree_node *root, struct tree_node *where)\n{{\n'
               '    struct tree_node *new_root = tree->head;\n    if (!root->is_nil) {{\n'
               '        struct tree_node *node = buy_node(tree, &root->value);\n        node->parent = where;\n'
               '        node->color = root->color;\n        if (new_root->is_nil)\n            new_root = node;\n'
               '        node->left = {symbol}(tree, root->left, node);\n        node->right = {symbol}(tree, root->right, node);\n'
               '    }}\n    return new_root;\n}}\n'),
}

# Interface query (symbols/families.csv; replacement in game/engine/keyed_store_and_layout_block.cpp, keys in
# game/engine/interface_keys.h): hand the object out for the first interface key (0) or for the handed-out id
# (no_interface all the same); any other key answers no_interface without a reference.
MATCHING_TEMPLATES['queries_interface_0x04b2f0f0_or_0x04b2f320'] = {
    'header': '// Interface query: hand the object out for either of two 16-byte keys, answering 0 only for the first.\n',
    'shared': (STDINT + '\nstruct interface;\ntypedef void (*add_reference_method)(struct interface *object);\n\n'
               'struct interface_vtable {\n    void *unknown_0x0;\n    add_reference_method add_reference;\n};\n\n'
               'struct interface {\n    const struct interface_vtable *vtable;\n};\n\n'
               'extern int compare_bytes(const void *left, const void *right, uint64_t count);\n'
               'extern const uint8_t first_interface_key[];\nextern const uint8_t handed_out_interface_id[];\n\n'
               'enum { key_size = 0x10, no_interface = 0x80000004 };\n\n'
               'static void hand_out(struct interface *object, struct interface **out)\n{\n'
               '    object->vtable->add_reference(object);\n    *out = object;\n}\n'),
    'single': ('uint32_t {symbol}(struct interface *object, const void *key, struct interface **out)\n{{\n'
               '    if (compare_bytes(key, first_interface_key, key_size) == 0) {{\n        hand_out(object, out);\n        return 0;\n    }}\n'
               '    if (compare_bytes(key, handed_out_interface_id, key_size) == 0)\n        hand_out(object, out);\n'
               '    return no_interface;\n}}\n'),
}

# Destructors in game/engine/small_relative_families.cpp: the class's table is stored past its two header entries.
FLAGGED_OBJECT_SHARED = (STDINT + '\nstruct flagged_object;\ntypedef void (*release_method)(struct flagged_object *object);\n\n'
                         'struct flagged_object {\n    const release_method *vtable;\n    uint8_t unknown_0x8[0x3];\n    uint8_t flags;\n};\n\n'
                         'extern const release_method flagged_object_vtable[];\n'
                         'void destroy_flagged_object_base(struct flagged_object *object);\nvoid operator_delete(void *object);\n\n'
                         'enum { vtable_header_entries = 2, release_slot = 0x18, flag_released = 0x40 };\n\n'
                         'static void destroy_flagged_object(struct flagged_object *object)\n{\n'
                         '    const release_method *table = flagged_object_vtable + vtable_header_entries;\n'
                         '    object->vtable = table;\n    table[release_slot / sizeof(release_method)](object);\n'
                         '    object->flags &= ~flag_released;\n    destroy_flagged_object_base(object);\n}\n')
MATCHING_TEMPLATES['stores_vtable_calls_slot_0x18_clears_flag_then_destroys'] = {
    'header': '// Destructor: store the class\'s table, call its own slot 0x18, clear the released flag, destroy the base.\n',
    'shared': FLAGGED_OBJECT_SHARED,
    'single': 'void {symbol}(struct flagged_object *object)\n{{\n    destroy_flagged_object(object);\n}}\n',
}
MATCHING_TEMPLATES['stores_vtable_calls_slot_0x18_clears_flag_destroys_then_deletes'] = {
    'header': '// Deleting destructor: the destructor above, then operator delete.\n',
    'shared': FLAGGED_OBJECT_SHARED,
    'single': 'void {symbol}(struct flagged_object *object)\n{{\n    destroy_flagged_object(object);\n    operator_delete(object);\n}}\n',
}
MATCHING_TEMPLATES['stores_vtable_releases_tagged_string_0x38_then_destroys'] = {
    'header': '// Destructor: store the class\'s table, release the tagged string at +0x38, destroy the base.\n',
    'shared': (STDINT + '\nstruct tagged_string_owner {\n    const void *const *vtable;\n    uint8_t unknown_0x8[0x30];\n'
               '    uintptr_t name;\n};\n\nextern const void *const tagged_string_owner_vtable[];\n'
               'void tagged_string_release(uintptr_t *name);\n'
               'void destroy_tagged_string_owner_base(struct tagged_string_owner *object);\n\n'
               'enum { vtable_header_entries = 2 };\n'),
    'single': ('void {symbol}(struct tagged_string_owner *object)\n{{\n'
               '    object->vtable = tagged_string_owner_vtable + vtable_header_entries;\n'
               '    tagged_string_release(&object->name);\n    destroy_tagged_string_owner_base(object);\n}}\n'),
}

# The text formatter (symbols/families.csv; replacement in game/engine/text_for_slot_family.cpp).
MATCHING_TEMPLATES['formats_one_of_three_texts_for_slot_0x80'] = {
    'header': ('// When enabled, format one of three texts into a wide string on the thread\'s heap, hand its text to the\n'
               '// target\'s slot 0x80 and free the heap text.\n'),
    'flags': 'ps4-o2-sspall',
    'symbol_names': {'thread_heap': 'thread_heap_offset'},
    'shared': '#include <stdint.h>\n\nstruct heap_info {\n    uint8_t flags;\n    uint8_t unknown_0x1[7];\n};\nstruct heap;\ntypedef void (*info_method)(struct heap_info *info, struct heap *heap, int32_t query);\ntypedef void (*free_method)(struct heap *heap, void *block);\n\nstruct heap_vtable {\n    uint8_t unknown_0x0[0x20];\n    info_method info;\n    uint8_t unknown_0x28[0x48];\n    free_method free;\n};\n\nstruct heap {\n    const struct heap_vtable *vtable;\n};\n\nstruct thread_heap {\n    uint8_t unknown_0x0[0x28];\n    struct heap allocator;\n};\nextern __thread struct thread_heap *thread_heap;\nextern void create_for_thread(void);\nextern void fatal_error(void *context, int32_t line, const char *message, ...);\nextern const char invalid_heap_message[];\nenum { heap_info_valid = 0x20, invalid_heap_line = 0x3e, inline_capacity = 8 };\n\nstruct wide_string {\n    uint64_t unknown_0x00;\n    union {\n        uint16_t inline_text[inline_capacity];\n        uint16_t *heap_text;\n    } text;\n    uint64_t size;\n    uint64_t capacity;\n    struct heap *heap;\n    uint8_t owns;\n};\nextern void wide_string_format(struct wide_string *out, const uint16_t *format, ...);\n// The unit\'s own texts: the originals address them directly, not through the global offset table.\n#define UNIT_TEXT extern const uint16_t __attribute__((visibility("hidden")))\nUNIT_TEXT flagged_text[];\nUNIT_TEXT queried_text[];\nUNIT_TEXT default_text[];\nstruct text_source;\ntypedef _Bool (*query_method)(struct text_source *source);\n\nstruct text_source_vtable {\n    uint8_t unknown_0x0[0x20];\n    query_method query;\n};\n\nstruct text_source {\n    const struct text_source_vtable *vtable;\n    uint8_t unknown_0x8[0x60];\n    uint8_t enabled;\n};\nstruct text_target;\ntypedef void (*take_text_method)(struct text_target *target, const uint16_t *text);\n\nstruct text_target_vtable {\n    uint8_t unknown_0x0[0x80];\n    take_text_method take_text;\n};\n\nstruct text_target {\n    const struct text_target_vtable *vtable;\n};\n\nstatic struct heap *thread_allocator(void)\n{\n    if (!thread_heap)\n        create_for_thread();\n    return &thread_heap->allocator;\n}\n\nstatic void format_text(struct wide_string *text, struct text_source *source, int32_t flagged)\n{\n    if (flagged)\n        wide_string_format(text, flagged_text);\n    else if (source->vtable->query(source))\n        wide_string_format(text, queried_text);\n    else\n        wide_string_format(text, default_text);\n}\n\nstatic const uint16_t *wide_string_text(const struct wide_string *string)\n{\n    return string->capacity >= inline_capacity ? string->text.heap_text : string->text.inline_text;\n}\n',
    'single': 'void {symbol}(struct text_source *source, struct text_target *target, int32_t flagged)\n{{\n    if (!source->enabled)\n        return;\n    struct heap *heap = thread_allocator();\n    struct wide_string text;\n    struct heap_info info;\n    heap->vtable->info(&info, heap, 0);\n    if ((info.flags & heap_info_valid) == 0)\n        fatal_error(0, invalid_heap_line, invalid_heap_message);\n    text.heap = heap;\n    text.capacity = inline_capacity - 1;\n    text.size = 0;\n    text.text.inline_text[0] = 0;\n    text.owns = 1;\n    format_text(&text, source, flagged);\n    target->vtable->take_text(target, wide_string_text(&text));\n    if (text.capacity >= inline_capacity)\n        text.heap->vtable->free(text.heap, text.text.heap_text);\n}}\n',
}

# Keyed store (symbols/families.csv; replacement in game/engine/keyed_store_and_layout_block.cpp, keys in
# game/engine/interface_keys.h): a tree of 16-byte keys at +0x30 whose nodes hold a data pointer and a size.
MATCHING_TEMPLATES['stores_entry_by_key_at_0x30'] = {
    'header': ('// Keyed store: find the key\'s node, inserting an empty entry when it is absent, store the data and its\n'
               '// size there, and keep the data at +0x18 as well for the default key.\n'),
    'flags': 'ps4-o2-sspall',
    'shared': (STDINT + '\nstruct key {\n    uint64_t first;\n    uint64_t second;\n};\n\n'
               'struct node {\n    uint8_t unknown_0x0[0x20];\n    const void *data;\n    uint32_t size;\n};\n\n'
               'struct tree {\n    uint8_t unknown_0x0[0x8];\n    struct node *end;\n};\n\n'
               'struct keyed_store {\n    uint8_t unknown_0x0[0x18];\n    const void *default_data;\n'
               '    uint8_t unknown_0x20[0x10];\n    struct tree tree;\n};\n\n'
               'struct iterator {\n    uint8_t unknown_0x0[0x10];\n    struct node *node;\n};\n\n'
               'struct entry {\n    struct key key;\n    const void *data;\n    uint32_t size;\n};\n\n'
               'extern void find_entry(struct iterator *found, struct tree *tree, const void *key);\n'
               'struct insert_result {\n    struct iterator position;\n    uint8_t inserted;\n};\n\n'
               'extern void insert_entry(struct insert_result *result, struct tree *tree, const struct entry *entry);\n'
               'extern int compare_bytes(const void *left, const void *right, uint64_t count);\n'
               'extern const uint8_t default_entry_key[];\n\nenum { key_size = sizeof(struct key) };\n\n'
               'static void insert_empty_entry(struct iterator *found, struct tree *tree, const void *key)\n{\n'
               '    struct entry entry = { *(const struct key *)key, 0, 0 };\n'
               '    struct insert_result result;\n    insert_entry(&result, tree, &entry);\n'
               '    *found = result.position;\n}\n'),
    'single': ('uint32_t {symbol}(struct keyed_store *store, const void *key, uint32_t size, const void *data)\n{{\n'
               '    struct iterator found;\n    find_entry(&found, &store->tree, key);\n'
               '    if (found.node == store->tree.end)\n        insert_empty_entry(&found, &store->tree, key);\n'
               '    found.node->data = data;\n    found.node->size = size;\n'
               '    if (compare_bytes(key, default_entry_key, key_size) == 0)\n        store->default_data = data;\n'
               '    return 0;\n}}\n'),
}

# The same keyed store into a tree at +0x28, without a default entry.
MATCHING_TEMPLATES['stores_entry_by_key_at_0x28'] = {
    'header': ('// Keyed store: find the key\'s node in the tree at +0x28, inserting an empty entry when it is\n'
               '// absent, and store the data and its size there.\n'),
    'flags': 'ps4-o2-sspall',
    'shared': MATCHING_TEMPLATES['stores_entry_by_key_at_0x30']['shared'].replace(
        'struct keyed_store {\n    uint8_t unknown_0x0[0x18];\n    const void *default_data;\n'
        '    uint8_t unknown_0x20[0x10];\n    struct tree tree;\n};\n',
        'struct keyed_store {\n    uint8_t unknown_0x0[0x28];\n    struct tree tree;\n};\n').replace(
        'extern int compare_bytes(const void *left, const void *right, uint64_t count);\n'
        'extern const uint8_t default_entry_key[];\n', ''),
    'single': ('uint32_t {symbol}(struct keyed_store *store, const void *key, uint32_t size, const void *data)\n{{\n'
               '    struct iterator found;\n    find_entry(&found, &store->tree, key);\n'
               '    if (found.node == store->tree.end)\n        insert_empty_entry(&found, &store->tree, key);\n'
               '    found.node->data = data;\n    found.node->size = size;\n    return 0;\n}}\n'),
}

MATCHING_TEMPLATES['calls_0x022dc040_then_sets_byte_0x60'] = {
    'header': '// Call 0x022dc040 with the object, then set the flag byte at +0x60.\n',
    'shared': STDINT + 'struct flagged_object {\n'
                      '    uint8_t unknown_0x0[0x60];\n'
                      '    uint8_t flag;\n};\n'
                      'extern void call_0x022dc040(struct flagged_object *object);\n'
                      'enum { flag_set = 1 };\n',
    'single': 'void {symbol}(struct flagged_object *object)\n'
              '{{\n    call_0x022dc040(object);\n    object->flag = flag_set;\n}}\n',
}


MATCHING_TEMPLATES['frees_kind_sized_dword_storage_through_0x05ac8288'] = {
    'header': '// Packed layout block free with no block check: 4-byte indices and elements, 4-aligned.\n',
    'shared': LAYOUT_BLOCK_SHARED,
    'single': ('void {symbol}(struct layout_object *object)\n{{\n'
               '    void *allocator = block_allocator;\n    int32_t elements = element_count(object);\n'
               '    uint64_t size = ((uint64_t)(int64_t)elements + (uint64_t)(int64_t)object->count) * index_bytes;\n'
               '    free_sized(allocator, object->block, size, packed_alignment);\n}}\n'),
}


VECTOR_LAYOUT_TYPES = LAYOUT_BLOCK_SHARED + '\nenum { vector_bytes = 16, vector_alignment = 16 };\n'
VECTOR_LAYOUT_SHARED = (VECTOR_LAYOUT_TYPES + '\n'
                        '// 4-byte indices rounded up to 16 bytes, then 16-byte elements.\n'
                        'static uint64_t vector_block_size(int64_t elements, int64_t count)\n{\n'
                        '    uint64_t element_bytes = (uint64_t)elements * vector_bytes;\n'
                        '    uint64_t indices = ((uint64_t)count * index_bytes + vector_alignment - 1)'
                        ' & ~(uint64_t)(vector_alignment - 1);\n'
                        '    return indices + element_bytes;\n}\n')
MATCHING_TEMPLATES['frees_kind_sized_vec4_storage_through_0x05ac8288'] = {
    'header': '// Layout block free with no block check: 16-byte elements, 16-aligned.\n',
    'shared': VECTOR_LAYOUT_SHARED,
    'single': ('void {symbol}(struct layout_object *object)\n{{\n'
               '    void *allocator = block_allocator;\n    int32_t elements = element_count(object);\n'
               '    uint64_t size = vector_block_size(elements, object->count);\n'
               '    free_sized(allocator, object->block, size, vector_alignment);\n}}\n'),
}
MATCHING_TEMPLATES['frees_layout_block_align_16'] = {
    'header': '// Layout block free: 16-byte elements, 16-aligned; then no block.\n',
    'shared': VECTOR_LAYOUT_SHARED,
    'single': ('_Bool {symbol}(struct layout_object *object)\n{{\n    if (object->block) {{\n'
               '        void *allocator = block_allocator;\n        int32_t elements = element_count(object);\n'
               '        uint64_t size = vector_block_size(elements, object->count);\n'
               '        free_sized(allocator, object->block, size, vector_alignment);\n'
               '    }}\n    object->elements = 0;\n    object->block = 0;\n    return 1;\n}}\n'),
}


LAYOUT_ALLOCATE_SHARED = 'extern void *allocate_from(void *allocator, uint64_t size, uint64_t alignment);\n'


def allocate_layout_template(vector: bool, stores_count: bool) -> dict:
    """Layout block allocations: the indices, then the elements (16-byte vectors after the indices
    rounded up to 16 bytes, or packed 4-byte elements), from the allocator 0x05ac8288 points at;
    the element pointer goes past the indices. False when the allocation fails. The packed variant
    that stores a new count first (sets_count_and_allocates_kind_sized_dword_storage_through_0x05ac8288)
    keeps the scaled count across the call in its original and has no template yet."""
    if vector:
        sizes = ('    uint64_t element_bytes = (uint64_t)wide_elements * vector_bytes;\n'
                 '    uint64_t indices = ((uint64_t)wide_count * index_bytes + vector_alignment - 1)'
                 ' & ~(uint64_t)(vector_alignment - 1);\n'
                 '    uint8_t *block = allocate_from(allocator, element_bytes + indices, vector_alignment);\n')
    else:
        sizes = ('    uint64_t indices = (uint64_t)wide_count * index_bytes;\n'
                 '    uint8_t *block = allocate_from(allocator, (uint64_t)wide_elements * index_bytes + indices,'
                 ' packed_alignment);\n')
    parameters = 'struct layout_object *object, int32_t count' if stores_count else 'struct layout_object *object'
    return {
        'header': ('// Layout block allocation' + (' for a new count' if stores_count else '') + ': '
                   + ('16-byte elements, 16-aligned' if vector else '4-byte elements, 4-aligned') + '.\n'),
        'shared': (VECTOR_LAYOUT_TYPES if vector else LAYOUT_BLOCK_SHARED) + LAYOUT_ALLOCATE_SHARED,
        'single': ('_Bool {symbol}(' + parameters + ')\n{{\n'
                   + ('    object->count = count;\n' if stores_count else '')
                   + '    void *allocator = block_allocator;\n    int32_t elements = element_count(object);\n'
                   '    int64_t wide_elements = elements;\n    int64_t wide_count = object->count;\n'
                   + sizes.replace('{', '{{').replace('}', '}}') +
                   '    if (!block)\n        return 0;\n'
                   '    object->block = block;\n    object->elements = block + indices;\n    return 1;\n}}\n'),
    }


MATCHING_TEMPLATES['allocates_layout_block_for_count'] = allocate_layout_template(True, True)
MATCHING_TEMPLATES['allocates_layout_block_for_stored_count'] = allocate_layout_template(True, False)
MATCHING_TEMPLATES['allocates_kind_sized_dword_storage_through_0x05ac8288'] = allocate_layout_template(False, False)


# Two 15-bit reference counts and a flag in one word at +8 (game/engine/counted_member_release_family.cpp,
# game/engine/virtual_method_families.cpp): a strong count whose end destroys the object (slot 0x18)
# while the flag is set, and a weak count whose end restarts it at 0x7fff and frees the object (slot 0x20).
COUNTED_SHARED = (STDINT + '\nenum { count_bits = 15 };\n\nstruct counted_object;\n'
                  'typedef void (*count_ended_method)(struct counted_object *object);\n\n'
                  'struct counted_vtable {\n    void *unknown_slots[3];\n'
                  '    count_ended_method destroy;\n    count_ended_method free;\n};\n\n'
                  'struct counted_object {\n    const struct counted_vtable *vtable;\n'
                  '    uint32_t strong_count : count_bits;\n    uint32_t weak_count : count_bits;\n    uint32_t destroy_pending : 1;\n};\n\n'
                  'enum { count_restart = 0x7fff };\n\n'
                  'static void release_counted(struct counted_object *object)\n{\n'
                  '    if (--object->strong_count == 0 && object->destroy_pending) {\n'
                  '        object->vtable->destroy(object);\n'
                  '        object->destroy_pending = 0;\n    }\n'
                  '    if (--object->weak_count == 0) {\n'
                  '        object->weak_count = count_restart;\n'
                  '        object->vtable->free(object);\n    }\n}\n')


def release_counted_member_template(member_offset: int, base: str, base_address: str) -> dict:
    """Release the counted object at member_offset, clear it and the qword at +0x28, then tail-call
    the base release (base, at base_address)."""
    if member_offset == 0x30:
        members = '    uint8_t unknown_0x00[0x28];\n    uint64_t unknown_0x28;\n    struct counted_object *counted;\n'
    else:
        members = (f'    uint8_t unknown_0x00[{member_offset:#x}];\n    struct counted_object *counted;\n'
                   '    uint64_t unknown_0x28;\n')
    return {
        'header': (f'// Release the counted object at {member_offset:#x}, clear it and +0x28, then release the base '
                   f'({base_address}).\n'),
        'shared': (COUNTED_SHARED + '\nstruct counted_owner {\n' + members + '};\n'
                   f'extern void {base}(struct counted_owner *owner);\n'),
        'single': ('void {symbol}(struct counted_owner *owner)\n{{\n'
                   '    if (owner->counted) {{\n        release_counted(owner->counted);\n        owner->counted = 0;\n    }}\n'
                   f'    owner->unknown_0x28 = 0;\n    {base}(owner);\n}}}}\n'.replace('}}}}', '}}')),
    }


MATCHING_TEMPLATES['releases_counted_member_at_0x30_then_base'] = release_counted_member_template(
    0x30, 'release_base_members', '0x02751f90')
MATCHING_TEMPLATES['releases_counted_reference_at_0x20'] = release_counted_member_template(
    0x20, 'release_base', '0x02759cc0')


# Reference-counted objects (game/engine/ref_object.h, DLReferenceCountObject): the last reference
# destroys the object through its first slot; a count already at 0 or below is reported.
REF_OBJECT_SHARED = ('struct ref_object;\ntypedef void (*destroy_method)(struct ref_object *object);\n\n'
                     'struct ref_object {\n    const destroy_method *vtable;\n    int32_t references;\n};\n\n'
                     'extern void fatal_error(const char *file, int32_t line, const char *format, ...);\n'
                     '// The unit\'s own data: the originals address it directly, not through the global offset table.\n'
                     '#define UNIT_DATA extern const __attribute__((visibility("hidden")))\n'
                     'UNIT_DATA char message_invalid_unref[];\n'
                     'enum { line_invalid_unref = 0x3e };\n\n'
                     'static void release(struct ref_object *object)\n{\n'
                     '    int32_t before = __atomic_fetch_sub(&object->references, 1, __ATOMIC_SEQ_CST);\n'
                     '    if (before == 1)\n        object->vtable[0](object);\n'
                     '    else if (before <= 0)\n        fatal_error(0, line_invalid_unref, message_invalid_unref);\n}\n')
# Holders of one reference to shared work (game/engine/shared_work_holder_family.cpp,
# game/engine/work_holder_delete_family.cpp): one user less (the last sets the work's signal), then
# one reference less, with the work read again.
WORK_HOLDER_SHARED = (STDINT + '\n' + REF_OBJECT_SHARED +
                      '\nstruct condition_signal {\n    uint8_t unknown_0x00[0x20];\n};\n'
                      'extern uint64_t condition_signal_set(struct condition_signal *signal, _Bool signalled);\n\n'
                      'struct shared_work {\n    struct ref_object base;\n    struct condition_signal done;\n'
                      '    int32_t users;\n};\n\n'
                      'struct work_holder {\n    const void *vtable;\n    struct shared_work *work;\n};\n'
                      'UNIT_DATA uint8_t work_holder_base_vtable[];\n'
                      'enum { last_user = 1 };\n')
LET_GO_OF_WORK = ('\nstatic void let_go_of_work(struct work_holder *holder, struct shared_work *work)\n{\n'
                  '    if (__atomic_fetch_sub(&work->users, 1, __ATOMIC_SEQ_CST) <= last_user)\n'
                  '        condition_signal_set(&work->done, 1);\n'
                  '    if ((work = holder->work))\n        release(&work->base);\n}\n')
MATCHING_TEMPLATES['destroys_holder_of_shared_work'] = {
    'header': '// Destroy a work holder in place: the base vtable, then let go of the work; the pointer is cleared\n// once its reference is released.\n',
    'shared': WORK_HOLDER_SHARED,
    'single': ('void {symbol}(struct work_holder *holder)\n{{\n'
               '    holder->vtable = work_holder_base_vtable;\n'
               '    struct shared_work *work = holder->work;\n'
               '    if (work) {{\n'
               '        if (__atomic_fetch_sub(&work->users, 1, __ATOMIC_SEQ_CST) <= last_user)\n'
               '            condition_signal_set(&work->done, 1);\n'
               '        if ((work = holder->work)) {{\n            release(&work->base);\n            holder->work = 0;\n        }}\n'
               '    }}\n}}\n'),
}
MATCHING_TEMPLATES['deletes_work_holder'] = {
    'header': '// Delete a work holder: the base vtable, let go of the work, then operator delete.\n',
    'shared': WORK_HOLDER_SHARED + '\nextern void operator_delete(void *block);\n' + LET_GO_OF_WORK,
    'single': ('void {symbol}(struct work_holder *holder)\n{{\n'
               '    holder->vtable = work_holder_base_vtable;\n'
               '    if (holder->work)\n        let_go_of_work(holder, holder->work);\n    operator_delete(holder);\n}}\n'),
}


# Thin wrappers over the allocator the global 0x05ac8288 points at: its sized free (0x02fa1c20) and
# its aligned allocation (0x02fa1b80).
BLOCK_ALLOCATOR_SHARED = (STDINT + '\nextern void *block_allocator;\n'
                          'extern uint64_t free_sized(void *allocator, void *block, uint64_t size, uint64_t alignment);\n'
                          'extern void *allocate_from(void *allocator, uint64_t size, uint64_t alignment);\n\n'
                          'enum { block_alignment = 8 };\n')


def free_fixed_block_template(size: int) -> dict:
    return {
        'header': f'// Free a {size:#x}-byte block, 8-aligned, to the allocator 0x05ac8288 points at.\n',
        'shared': BLOCK_ALLOCATOR_SHARED + f'enum {{ fixed_block_size = {size:#x} }};\n',
        'single': ('uint64_t {symbol}(void *block)\n{{\n'
                   '    return free_sized(block_allocator, block, fixed_block_size, block_alignment);\n}}\n'),
    }


MATCHING_TEMPLATES['frees_0x10_bytes_through_0x05ac8288'] = free_fixed_block_template(0x10)
MATCHING_TEMPLATES['frees_8_byte_block_through_0x05ac8288'] = free_fixed_block_template(8)
MATCHING_TEMPLATES['frees_sized_block_aligned_8_through_0x05ac8288'] = {
    'header': '// Free a block of the given size, 8-aligned, to the allocator 0x05ac8288 points at.\n',
    'shared': BLOCK_ALLOCATOR_SHARED,
    'single': ('uint64_t {symbol}(void *block, uint64_t size)\n{{\n'
               '    return free_sized(block_allocator, block, size, block_alignment);\n}}\n'),
}
MATCHING_TEMPLATES['allocates_with_alignment_through_0x05ac8288'] = {
    'header': '// Allocate size bytes with the given alignment from the allocator 0x05ac8288 points at.\n',
    'shared': BLOCK_ALLOCATOR_SHARED,
    'single': ('void *{symbol}(uint64_t size, uint64_t alignment)\n{{\n'
               '    return allocate_from(block_allocator, size, alignment);\n}}\n'),
}
MATCHING_TEMPLATES['allocates_aligned_8_through_0x05ac8288'] = {
    'header': '// Allocate size bytes, 8-aligned, from the allocator 0x05ac8288 points at.\n',
    'shared': BLOCK_ALLOCATOR_SHARED,
    'single': ('void *{symbol}(uint64_t size)\n{{\n'
               '    return allocate_from(block_allocator, size, block_alignment);\n}}\n'),
}
MATCHING_TEMPLATES['frees_to_global_heap'] = {
    'header': '// Free a block through slot 0x68 of the allocator 0x057e7320 points at.\n',
    'shared': GLOBAL_ALLOCATOR_FREE,
    'single': ('uint64_t {symbol}(void *block)\n{{\n'
               '    struct allocator *allocator = global_heap;\n'
               '    return allocator->virtual_table[free_slot / sizeof(free_function)](allocator, block);\n}}\n'),
}
MATCHING_TEMPLATES['destroys_with_0x0139bf90_then_deletes'] = destroy_then_delete_template('destroy_0x0139bf90')


MATCHING_TEMPLATES['releases_counted_object_at_0x10'] = {
    'header': '// Pass the counted object at +0x10 to 0x027286b0, release it (read again) and clear the pointer, then\n'
              '// run the empty base destructor leaf_returns_nothing_0276b0a0.\n',
    'shared': (COUNTED_SHARED + '\nstruct counted_holder {\n    uint8_t unknown_0x00[0x10];\n'
               '    struct counted_object *counted;\n};\n'
               'extern void before_counted_release(struct counted_object *counted);\n'
               'extern void leaf_returns_nothing_0276b0a0(struct counted_holder *holder);\n'),
    'single': ('void {symbol}(struct counted_holder *holder)\n{{\n'
               '    if (holder->counted) {{\n        before_counted_release(holder->counted);\n'
               '        if (holder->counted) {{\n            release_counted(holder->counted);\n'
               '            holder->counted = 0;\n        }}\n    }}\n'
               '    leaf_returns_nothing_0276b0a0(holder);\n}}\n'),
}


# Owner blocks (game/engine/block_init_and_owned_release_families.cpp) are the same slot tables.
MATCHING_TEMPLATES.update((family, fill_slots_template(name, filled)) for family, name, filled in (
    ('initializes_owner_block_first_pointer_to_0x05ac74a3', 'block_address_one', 1),
    ('initializes_owner_block_six_pointers_to_0x05ac5cac', 'block_address_six', 6),
    ('fills_owner_block_with_one_address', 'block_address_a', 3)))
MATCHING_TEMPLATES['initializes_owner_block_pointers_to_0x05acd45c_and_0x05acd1bc'] = fill_distinct_slots_template(
    'block_address_a', 'block_address_b')


def fill_listed_slots_template(names: tuple) -> dict:
    """Slot tables whose first entries point at the listed bytes in order; the rest are null (stored
    from the last down), the first argument goes to +0x78, and it returns 0."""
    externs = ''.join(f'extern const char {name}[];\n' for name in dict.fromkeys(names))
    ordinals = ('first', 'second', 'third', 'fourth', 'fifth', 'sixth')[:len(names)]
    stores = ''.join(f'    table->entries[{ordinal}_entry] = {name};\n' for ordinal, name in zip(ordinals, names))
    return {
        'header': f'// Slot tables: {", ".join(names)}, the rest null, the owner at +0x78.\n',
        'shared': (STDINT + f'\nenum {{ {", ".join(o + "_entry" for o in ordinals)}, filled_entries }};\n'
                   'enum { table_entries = 15 };\n\n'
                   'struct slot_table {\n    const void *entries[table_entries];\n    void *owner;\n};\n\n' + externs),
        'single': ('uint64_t {symbol}(void *owner, struct slot_table *table)\n{{\n' + stores +
                   '    for (int entry = table_entries - 1; entry >= filled_entries; entry--)\n'
                   '        table->entries[entry] = 0;\n    table->owner = owner;\n    return 0;\n}}\n'),
    }


MATCHING_TEMPLATES['fills_owner_block_with_two_addresses'] = fill_listed_slots_template(
    ('block_address_a', 'block_address_a', 'block_address_b'))


MATCHING_TEMPLATES['reallocates_array_of_8_byte_4_aligned_elements'] = array_reserve_template(
    '\nstruct dword_pair {\n    uint32_t first;\n    uint32_t second;\n};\n', 'struct dword_pair',
    '8-byte elements, 4-aligned', alignment=4)
MATCHING_TEMPLATES['reallocates_array_of_12_byte_elements'] = array_reserve_template(
    '\nstruct dword_triple {\n    uint32_t first;\n    uint32_t second;\n    uint32_t third;\n};\n',
    'struct dword_triple', '12-byte elements', alignment=4)


# Short forwarding methods (game/engine/forwarding_method_families.cpp).
MATCHING_TEMPLATES['clears_0x28_and_passes_0x18_to_0x027286b0'] = {
    'header': '// Clear +0x28, then pass the object at +0x18, when there is one, to 0x027286b0.\n',
    'shared': (STDINT + '\nstruct cleared_holder {\n    uint8_t unknown_0x00[0x18];\n    void *target;\n'
               '    uint64_t unknown_0x20;\n    uint64_t cleared;\n};\n'
               'extern void pass_target(void *target);\n'),
    'single': ('void {symbol}(struct cleared_holder *holder)\n{{\n    holder->cleared = 0;\n'
               '    if (holder->target)\n        pass_target(holder->target);\n}}\n'),
}
MATCHING_TEMPLATES['passes_float_to_0x01b5f7f0_when_0x010edc70_agrees'] = {
    'header': '// When 0x010edc70 agrees, pass the object and the float to 0x01b5f7f0.\n',
    'shared': 'extern _Bool agrees(void *object);\nextern void take_float(void *object, float value);\n',
    'single': ('void {symbol}(void *object, float value)\n{{\n'
               '    if (agrees(object))\n        take_float(object, value);\n}}\n'),
}
MATCHING_TEMPLATES['updates_and_calls_slot_0x38_unless_refused'] = {
    'header': '// Unless 0x01c3f3b0 refuses the source\'s target, update (0x020ce2f0) and call slot 0x38.\n',
    'shared': (STDINT + '\nstruct update_source {\n    uint8_t unknown_0x00[0x18];\n    void *target;\n'
               '    uint32_t unknown_0x20;\n    uint32_t value;\n};\n\n'
               'struct updated;\ntypedef void (*update_method)(struct updated *object);\n\n'
               'struct updated_vtable {\n    uint8_t unknown_0x00[0x38];\n    update_method method_0x38;\n};\n\n'
               'struct updated {\n    const struct updated_vtable *vtable;\n    uint8_t unknown_0x08[0xd8];\n'
               '    struct update_source *source;\n};\n\n'
               'extern int32_t check_update_target(void *target, uint32_t value);\n'
               'extern void update_object(struct updated *object);\n'),
    'single': ('void {symbol}(struct updated *object)\n{{\n'
               '    struct update_source *source = object->source;\n'
               '    if (source->target && check_update_target(source->target, source->value) == 0)\n        return;\n'
               '    update_object(object);\n    object->vtable->method_0x38(object);\n}}\n'),
}
MATCHING_TEMPLATES['adopts_buffer_at_0x10_after_slot_0x78'] = {
    'header': '// Call slot 0x78 with 0, then free the old buffer (from its 8-byte header) through the function the\n'
              '// global 0x056c45d0 points at and keep the new buffer and its count.\n',
    'shared': (STDINT + '\nstruct buffer_holder;\ntypedef void (*method_0x78_function)(struct buffer_holder *holder, uint32_t argument);\n\n'
               'struct buffer_holder_vtable {\n    uint8_t unknown_0x00[0x78];\n    method_0x78_function method_0x78;\n};\n\n'
               'struct buffer_holder {\n    const struct buffer_holder_vtable *vtable;\n    uint64_t unknown_0x08;\n'
               '    uint8_t *buffer;\n    uint32_t count_0x18;\n    uint32_t count_0x1c;\n    uint32_t count_0x20;\n};\n\n'
               'extern void (*free_block)(void *block);\n'
               'enum { buffer_header_size = 8 };\n\n'
               '// The buffer starts buffer_header_size bytes into its block.\n'
               'static void free_buffer(uint8_t *buffer)\n{\n'
               '    uint8_t *block = buffer - buffer_header_size;\n    free_block(block);\n}\n'),
    'single': ('void {symbol}(struct buffer_holder *holder, uint8_t *buffer, uint32_t count)\n{{\n'
               '    holder->vtable->method_0x78(holder, 0);\n    holder->count_0x20 = count;\n'
               '    if (holder->buffer)\n        free_buffer(holder->buffer);\n'
               '    holder->buffer = buffer;\n    holder->count_0x18 = count;\n    holder->count_0x1c = count;\n}}\n'),
}


# Destructors in game/engine/block_init_and_owned_release_families.cpp: the class's table is stored past its two
# header entries.
def pair_owner_template(vtable: str, deletes: bool = False) -> dict:
    """Destructor of a class owning two objects at +0x8 and +0x10: store the class's table; when there is
    a first object, release it and the second one (each through its slot 0x18) and clear both pointers.
    The deleting one then frees the 0x18-byte object, 8-aligned, to the allocator 0x05ac8288 points at."""
    free = ('    free_sized(block_allocator, owner, sizeof(struct pair_owner), block_alignment);\n' if deletes else '')
    return {
        'header': ('// Destructor: store the class\'s table; when there is a first object, release it and the second one\n'
                   '// (each through its slot 0x18) and clear both pointers' +
                   (';\n// then free the 0x18-byte object to the allocator 0x05ac8288 points at.\n' if deletes else '.\n')),
        'shared': ((BLOCK_ALLOCATOR_SHARED if deletes else STDINT) +
                   '\nstruct owned_object;\ntypedef void (*release_method)(struct owned_object *object);\n\n'
                   'struct owned_object_vtable {\n    void *unknown_slots[3];\n    release_method release;\n};\n\n'
                   'struct owned_object {\n    const struct owned_object_vtable *vtable;\n};\n\n'
                   'struct pair_owner {\n    const void *const *vtable;\n    struct owned_object *first;\n'
                   f'    struct owned_object *second;\n}};\n\nextern const void *const {vtable}[];\n\n'
                   'enum { vtable_header_entries = 2 };\n\n'
                   'static void release(struct owned_object *object)\n{\n    object->vtable->release(object);\n}\n\n'
                   'static void destroy_pair_owner(struct pair_owner *owner)\n{\n'
                   f'    owner->vtable = {vtable} + vtable_header_entries;\n'
                   '    if (!owner->first)\n        return;\n    release(owner->first);\n    owner->first = 0;\n'
                   '    struct owned_object *second = owner->second;\n    if (second) {\n        release(second);\n'
                   '        owner->second = 0;\n    }\n    owner->second = 0;\n    owner->first = 0;\n}\n'),
        'single': ('void {symbol}(struct pair_owner *owner)\n{{\n    destroy_pair_owner(owner);\n' + free + '}}\n'),
    }


MATCHING_TEMPLATES['destroys_pair_owner_with_vtable_0x0570fb90'] = pair_owner_template('pair_owner_vtable')
MATCHING_TEMPLATES['deletes_pair_owner_with_vtable_0x0570fb90'] = pair_owner_template('pair_owner_vtable', deletes=True)
MATCHING_TEMPLATES['destroys_owner_of_two_objects'] = pair_owner_template('owner_of_two_vtable')
MATCHING_TEMPLATES['deletes_owner_of_two_objects'] = pair_owner_template('owner_of_two_vtable', deletes=True)
MATCHING_TEMPLATES['destroys_entry_storage_with_vtable_0x057045e0'] = {
    'header': ('// Destructor: store the class\'s table, clear the dword at +0x20, free the 16-byte entries through the\n'
               '// storage allocator unless the count is negative, then clear the storage and mark it released.\n'),
    'shared': (STDINT + '\nstruct storage_allocator;\n'
               'typedef void (*free_method)(struct storage_allocator *allocator, void *storage, uint64_t bytes);\n\n'
               'struct storage_allocator_vtable {\n    uint8_t unknown_0x0[0x28];\n    free_method free;\n};\n\n'
               'struct storage_allocator {\n    const struct storage_allocator_vtable *vtable;\n};\n\n'
               'struct entry_storage_owner {\n    const void *const *vtable;\n    uint8_t unknown_0x8[0x10];\n'
               '    void *storage;\n    uint32_t value_0x20;\n    int32_t count;\n};\n\n'
               'extern const void *const entry_storage_owner_vtable[];\n'
               'extern struct storage_allocator entry_storage_allocator;\n\n'
               'enum { vtable_header_entries = 2, entry_bytes_shift = 4 };\n'
               '#define storage_released ((int32_t)0x80000000)\n\n'
               'static void free_storage(void *storage, uint64_t bytes)\n{\n'
               '    entry_storage_allocator.vtable->free(&entry_storage_allocator, storage, bytes);\n}\n'),
    'single': ('void {symbol}(struct entry_storage_owner *owner)\n{{\n'
               '    owner->vtable = entry_storage_owner_vtable + vtable_header_entries;\n    owner->value_0x20 = 0;\n'
               '    if (owner->count >= 0) {{\n        uint32_t bytes = (uint32_t)owner->count << entry_bytes_shift;\n'
               '        free_storage(owner->storage, bytes);\n    }}\n'
               '    owner->storage = 0;\n    owner->count = storage_released;\n}}\n'),
}


# Short engine functions in game/engine/allocator_forward_and_equality_families.cpp.
MATCHING_TEMPLATES['resets_with_0x02c375e0_and_returns_object'] = {
    'header': '// Reset the object with 0x02c375e0, then return it.\n',
    'shared': STDINT + '\nextern void reset_object(void *object);\n',
    'single': 'void *{symbol}(void *object)\n{{\n    reset_object(object);\n    return object;\n}}\n',
}
MATCHING_TEMPLATES['equals_by_kind_and_16_bytes_at_0x10'] = {
    'header': ('// Two objects are equal when their slot 0 answers the same kind and the 16 bytes their +0x10 points at\n'
               '// compare equal.\n'),
    'shared': (STDINT + '\nstruct keyed_object;\n\nstruct keyed_object_vtable {\n'
               '    uint8_t (*kind)(struct keyed_object *object);\n};\n\n'
               'struct keyed_object {\n    const struct keyed_object_vtable *vtable;\n    uint8_t unknown_0x08[0x8];\n'
               '    const uint8_t *key;\n};\n\n'
               'extern int32_t c_memcmp(const void *left, const void *right, uint64_t count);\n\nenum { key_size = 16 };\n'),
    'single': ('_Bool {symbol}(struct keyed_object *object, struct keyed_object *other)\n{{\n'
               '    uint8_t kind = object->vtable->kind(object);\n    if (kind != other->vtable->kind(other))\n'
               '        return 0;\n    return c_memcmp(object->key, other->key, key_size) == 0;\n}}\n'),
}


# Destructors of an object that may own a heap wide string (game/engine/wide_string_owner_family.cpp).
WIDE_STRING_OWNER_SHARED = (STDINT + '\nstruct heap;\ntypedef void (*heap_free_method)(struct heap *heap, void *block);\n\n'
                            'struct heap_vtable {\n    uint8_t unknown_0x0[0x70];\n    heap_free_method free;\n};\n\n'
                            'struct heap {\n    const struct heap_vtable *vtable;\n};\n\n'
                            'enum { inline_capacity = 8, empty_capacity = inline_capacity - 1 };\n\n'
                            'struct wide_string {\n    uint64_t unknown_0x00;\n    union {\n'
                            '        uint16_t inline_text[inline_capacity];\n        uint16_t *heap_text;\n    } text;\n'
                            '    uint64_t size;\n    uint64_t capacity;\n    struct heap *allocator;\n};\n\n'
                            'struct wide_string_owner {\n    const void *const *vtable;\n    uint8_t unknown_0x08[0x28];\n'
                            '    struct wide_string *string;\n    uint8_t unknown_0x38[0xc];\n    uint8_t owns_string;\n};\n\n'
                            'extern const void *const wide_string_owner_vtable_block[];\n'
                            'extern struct heap *heap_owning(const void *block);\n'
                            'extern void destructor_0139b630(struct wide_string_owner *owner);\n'
                            'extern void operator_delete(void *object);\n\n'
                            'enum { vtable_header_entries = 2 };\n\n'
                            'static void wide_string_release(struct wide_string *string)\n{\n'
                            '    if (string->capacity >= inline_capacity)\n'
                            '        string->allocator->vtable->free(string->allocator, string->text.heap_text);\n}\n\n'
                            'static void release_owned_string(struct wide_string_owner *owner)\n{\n'
                            '    owner->vtable = wide_string_owner_vtable_block + vtable_header_entries;\n'
                            '    if (!owner->owns_string)\n        return;\n    struct wide_string *string = owner->string;\n'
                            '    if (!string)\n        return;\n    struct heap *heap = heap_owning(string);\n'
                            '    wide_string_release(string);\n    string->capacity = empty_capacity;\n    string->size = 0;\n'
                            '    string->text.inline_text[0] = 0;\n    heap->vtable->free(heap, string);\n    owner->string = 0;\n}\n')
MATCHING_TEMPLATES['destroys_owner_of_wide_string_then_base_0x0139b630'] = {
    'header': ('// Destructor: store the class\'s table; when the object owns a string, free its text, empty it and\n'
               '// return it to the heap owning it; then the base destructor 0x0139b630.\n'),
    'shared': WIDE_STRING_OWNER_SHARED,
    'single': ('void {symbol}(struct wide_string_owner *owner)\n{{\n    release_owned_string(owner);\n'
               '    destructor_0139b630(owner);\n}}\n'),
}
MATCHING_TEMPLATES['deletes_owner_of_wide_string_after_base_0x0139b630'] = {
    'header': '// Deleting destructor: the destructor above, then operator delete.\n',
    'shared': WIDE_STRING_OWNER_SHARED,
    'single': ('void {symbol}(struct wide_string_owner *owner)\n{{\n    release_owned_string(owner);\n'
               '    destructor_0139b630(owner);\n    operator_delete(owner);\n}}\n'),
}


# Destructors of the class whose tables start at 0x0579c8a0 (game/engine/vtable_0x0579c8a0_destructor_family.cpp).
LARGE_OBJECT_SHARED = (STDINT + '\nstruct callable;\n\nstruct callable_vtable {\n    void *unknown_slots[4];\n'
                       '    void (*destroy)(struct callable *callable, _Bool outside_storage);\n};\n\n'
                       'struct callable {\n    const struct callable_vtable *vtable;\n};\n\n'
                       'enum { callable_storage_size = 0x20, held_area_size = 0x10, held_block_set = 0x40 };\n\n'
                       'struct callable_slot {\n    uint8_t storage[callable_storage_size];\n    struct callable *callable;\n};\n\n'
                       'struct releaser;\n\nstruct releaser_vtable {\n    void *unknown_slots[3];\n'
                       '    void (*release)(struct releaser *releaser, void *area, uint64_t value);\n};\n\n'
                       'struct releaser {\n    const struct releaser_vtable *vtable;\n};\n\n'
                       'struct held_block {\n    const void *const *vtable;\n    uint8_t unknown_0x08[0x28];\n'
                       '    uint8_t area[held_area_size];\n    struct releaser *releaser;\n    uint32_t flags;\n'
                       '    uint8_t unknown_0x4c[0x4];\n    uint64_t value;\n};\n\n'
                       'struct heap;\n\nstruct heap_vtable {\n    uint8_t unknown_0x0[0x70];\n'
                       '    void (*free)(struct heap *heap, void *block);\n};\n\n'
                       'struct heap {\n    const struct heap_vtable *vtable;\n};\n\n'
                       'enum { inline_capacity = 8 };\n\n'
                       'struct wide_string {\n    uint64_t unknown_0x00;\n    union {\n'
                       '        uint16_t inline_text[inline_capacity];\n        uint16_t *heap_text;\n    } text;\n'
                       '    uint64_t size;\n    uint64_t capacity;\n    struct heap *allocator;\n};\n\n'
                       'struct member {\n    const void *const *vtable;\n    uint8_t unknown_0x08[0x8];\n'
                       '    struct held_block held;\n    uint8_t unknown_0x68[0x28];\n    struct wide_string text;\n'
                       '    uint8_t unknown_0xc0[0x10];\n    struct callable_slot callable;\n};\n\n'
                       'struct large_object {\n    const void *const *vtable;\n    uint8_t unknown_0x08[0x40];\n'
                       '    const void *const *second_vtable;\n    uint8_t unknown_0x50[0xa20];\n'
                       '    uint8_t unknown_0xa70[0x2c0];\n    struct held_block base_held;\n    uint8_t unknown_0xd88[0x8];\n'
                       '    uint8_t unknown_0xd90[0x1190];\n    struct member second_member;\n};\n\n'
                       'extern const void *const object_tables[];\nextern const void *const base_tables[];\n'
                       'extern const void *const member_tables[];\nextern const void *const held_block_tables[];\n\n'
                       '// Table offsets in pointers: the start (0x10), the object\'s second table (0x90), the base\'s (0x78).\n'
                       'enum { table_start = 2, object_second_table = 0x12, base_second_table = 0xf };\n\n'
                       'extern void destroy_first_member(void *member);\nextern void destroy_base_member(void *member);\n'
                       'extern void destructor_01ed5390(struct large_object *object);\nextern void operator_delete(void *object);\n\n'
                       'static void release_held_block(struct held_block *held)\n{\n'
                       '    held->vtable = held_block_tables + table_start;\n    if (held->flags & held_block_set) {\n'
                       '        void *area = held->area;\n        held->releaser->vtable->release(held->releaser, area, held->value);\n'
                       '        held->releaser = 0;\n    }\n    held->flags = 0;\n}\n\n'
                       'static void wide_string_release(struct wide_string *string)\n{\n'
                       '    if (string->capacity >= inline_capacity)\n'
                       '        string->allocator->vtable->free(string->allocator, string->text.heap_text);\n}\n\n'
                       'static void destroy_member(struct member *member)\n{\n'
                       '    member->vtable = member_tables + table_start;\n    struct callable *callable = member->callable.callable;\n'
                       '    if (callable) {\n'
                       '        callable->vtable->destroy(callable, callable != (struct callable *)member->callable.storage);\n'
                       '        member->callable.callable = 0;\n    }\n    wide_string_release(&member->text);\n'
                       '    member->text.capacity = inline_capacity - 1;\n    member->text.size = 0;\n'
                       '    member->text.text.inline_text[0] = 0;\n    release_held_block(&member->held);\n}\n\n'
                       'static void destroy_large_object(struct large_object *object)\n{\n'
                       '    object->vtable = object_tables + table_start;\n'
                       '    object->second_vtable = object_tables + object_second_table;\n'
                       '    destroy_member(&object->second_member);\n    destroy_first_member(object->unknown_0xd90);\n'
                       '    object->vtable = base_tables + table_start;\n    object->second_vtable = base_tables + base_second_table;\n'
                       '    release_held_block(&object->base_held);\n    destroy_base_member(object->unknown_0xa70);\n'
                       '    destructor_01ed5390(object);\n}\n')
MATCHING_TEMPLATES['stores_vtable_0x0579c8a0_releases_members_then_destroys'] = {
    'header': ('// Destructor: tear down the member at +0x1f20 (callable, wide string, held block), the member at +0xd90,\n'
               '// then the base (its held block, its member at +0xa70, the base destructor 0x01ed5390).\n'),
    'shared': LARGE_OBJECT_SHARED,
    'single': 'void {symbol}(struct large_object *object)\n{{\n    destroy_large_object(object);\n}}\n',
}
MATCHING_TEMPLATES['stores_vtable_0x0579c8a0_releases_members_destroys_then_deletes'] = {
    'header': '// Deleting destructor: the destructor above, then operator delete.\n',
    'shared': LARGE_OBJECT_SHARED,
    'single': 'void {symbol}(struct large_object *object)\n{{\n    destroy_large_object(object);\n    operator_delete(object);\n}}\n',
}


# Id selector (game/engine/virtual_method_families.cpp).
MATCHING_TEMPLATES['syncs_selected_id_and_index'] = {
    'header': ('// After the empty base handler: when the id slot holds an id other than the selected one, select it and\n'
               '// pass on the index of the first list entry with that id (-1 when none has it).\n'),
    'shared': (STDINT + '\nstruct id_entry {\n    uint8_t unknown_0x00[0x10];\n    uint32_t id;\n    uint8_t unknown_0x14[0x4];\n};\n\n'
               'struct id_list {\n    uint8_t unknown_0x00[0x18];\n    struct id_entry *begin;\n    struct id_entry *end;\n};\n\n'
               'struct id_selector {\n    uint8_t unknown_0x00[0x20];\n    uint32_t id;\n    uint32_t *id_slot;\n'
               '    struct id_list *list;\n};\n\nenum { no_index = -1 };\n\n'
               'extern void leaf_returns_nothing_027520f0(struct id_selector *selector);\n'
               'extern void apply_selected_index(struct id_selector *selector, int32_t index);\n'),
    'single': ('void {symbol}(struct id_selector *selector)\n{{\n    leaf_returns_nothing_027520f0(selector);\n'
               '    const uint32_t *slot = selector->id_slot;\n    if (!slot || *slot == selector->id)\n        return;\n'
               '    uint32_t id = *slot;\n    selector->id = id;\n    const struct id_entry *begin = selector->list->begin;\n'
               '    uint32_t count = (uint32_t)(selector->list->end - begin);\n'
               '    uint32_t index = (uint32_t)no_index;\n    while (++index < count)\n'
               '        if (begin[index].id == id)\n            break;\n'
               '    if (index >= count)\n        index = (uint32_t)no_index;\n'
               '    apply_selected_index(selector, (int32_t)index);\n}}\n'),
}


# Id follower (game/engine/changed_id_index_family.cpp): the same search as syncs_selected_id_and_index.
MATCHING_TEMPLATES['selects_index_of_changed_id_with_0x01348fe0'] = {
    'header': ('// When the followed id differs from the one last seen, keep it and hand the index of the first table entry\n'
               '// with that id (-1 when none has it) to 0x01348fe0 with the owner\'s target at +0x110 and 0.\n'),
    'shared': (STDINT + '\nstruct id_entry {\n    uint8_t unknown_0x00[0x10];\n    int32_t id;\n    uint8_t unknown_0x14[0x4];\n};\n\n'
               'struct id_table {\n    uint8_t unknown_0x00[0x18];\n    struct id_entry *begin;\n    struct id_entry *end;\n};\n\n'
               'struct selection_target;\n\nstruct selection_owner {\n    uint8_t unknown_0x000[0x110];\n'
               '    struct selection_target *target;\n};\n\n'
               'struct id_follower {\n    uint8_t unknown_0x00[0x18];\n    struct selection_owner *owner;\n    int32_t seen_id;\n'
               '    uint8_t unknown_0x24[0x4];\n    const int32_t *followed_id;\n    struct id_table *table;\n};\n\n'
               'extern void apply_index(struct selection_target *target, uint32_t index, uint32_t option);\n\n'
               'enum { no_index = -1 };\n'),
    'single': ('void {symbol}(struct id_follower *follower)\n{{\n    const int32_t *followed = follower->followed_id;\n'
               '    if (!followed || *followed == follower->seen_id)\n        return;\n    int32_t id = *followed;\n'
               '    follower->seen_id = id;\n    const struct id_table *table = follower->table;\n'
               '    uint32_t count = (uint32_t)(table->end - table->begin);\n'
               '    uint32_t index = (uint32_t)no_index;\n    while (++index < count)\n'
               '        if (table->begin[index].id == id)\n            break;\n'
               '    if (index >= count)\n        index = (uint32_t)no_index;\n'
               '    apply_index(follower->owner->target, index, 0);\n}}\n'),
}


# Child list visits (game/engine/child_list_visit_family.cpp).
CHILD_VISIT_SHARED = (STDINT + '\nstruct child;\n\nstruct child_list {\n    uint8_t unknown_0x00[0xa0];\n    struct child **children;\n'
                      '    int32_t count;\n};\n\nstruct visitor;\n\nstruct visitor_part {\n    uint8_t unknown_0x00[0x30];\n};\n\n'
                      'struct visitor_vtable {\n    uint8_t unknown_0x00[0x28];\n'
                      '    void (*visit_child)(struct visitor *visitor, struct child *child);\n};\n\n'
                      'struct visitor {\n    const struct visitor_vtable *vtable;\n    uint8_t unknown_0x08[0x8];\n    struct visitor_part part;\n'
                      '    struct child_list *list;\n};\n\n'
                      
                      'extern void pass_child(struct child *child, struct visitor_part *part);\n\n'
                      'static void visit_children(struct visitor *visitor)\n{\n    const struct child_list *list = visitor->list;\n'
                      '    if (!list)\n        return;\n    int32_t count = list->count;\n'
                      '    struct visitor_part *part = &visitor->part;\n'
                      '    for (int32_t index = 0; index < count; ++index) {\n'
                      '        struct child *child = visitor->list->children[index];\n        pass_child(child, part);\n'
                      '        visitor->vtable->visit_child(visitor, child);\n    }\n}\n')
MATCHING_TEMPLATES['visits_children_of_list_at_0x40'] = {
    'header': ('// Pass each child of the list at +0x40 to 0x00b69e20 with the part at +0x10, then to slot 0x28; the list is\n'
               '// read again for every child.\n'),
    'shared': CHILD_VISIT_SHARED,
    'single': 'void {symbol}(struct visitor *visitor)\n{{\n    visit_children(visitor);\n}}\n',
}
MATCHING_TEMPLATES['secondary_base_visits_children_of_list_at_0x40'] = {
    'header': '// The visit above, entered through the secondary base 0x48 bytes into the object (an integer adjustment,\n// as a this-adjusting thunk makes).\n',
    'shared': CHILD_VISIT_SHARED + '\nenum { secondary_base_offset = 0x48 };\n',
    'single': ('void {symbol}(uint8_t *secondary_base)\n{{\n'
               '    visit_children((struct visitor *)((uintptr_t)secondary_base - secondary_base_offset));\n}}\n'),
}


# Release an entry from the path table at +0x68 (loading/path_hash_table.cpp); on its last use free it
# (game/engine/small_relative_families.cpp). The destroy-and-free helper checks the entry itself.
MATCHING_TEMPLATES['releases_path_entry_then_deletes_it'] = {
    'header': ('// Release the entry from the path table at +0x68 (path_table_release); when that was its last use and the\n'
               '// entry is set, destroy it (table slot +0x8) and free it to the heap that owns it.\n'),
    'shared': (STDINT + '\n' + OWNING_HEAP_SHARED + '\nenum { destroy_slot = 0x8 };\n\n'
               'struct path_table {\n    uint8_t unknown_0x00[0x28];\n};\n\n'
               'struct path_table_holder {\n    uint8_t unknown_0x00[0x68];\n    struct path_table table;\n};\n\n'
               '// Drops a use of an entry; true when the entry was the last use and has left the table.\n'
               '_Bool path_table_release(struct path_table *table, struct object *entry);\n\n'
               'static void destroy_and_free(struct object *object)\n{\n    if (!object)\n        return;\n'
               '    struct heap *heap = heap_owning(object);\n'
               '    object->virtual_table[destroy_slot / sizeof(object_slot)](object);\n'
               '    heap->virtual_table[free_slot / sizeof(heap_slot)](heap, object);\n}\n'),
    'single': ('void {symbol}(struct path_table_holder *holder, struct object *entry)\n{{\n'
               '    _Bool last_use = path_table_release(&holder->table, entry);\n'
               '    if (last_use && entry)\n        destroy_and_free(entry);\n}}\n'),
}

# Keep the registry, make and register a new entry (game/engine/virtual_method_families.cpp).
MATCHING_TEMPLATES['registers_new_entry_at_0x30'] = {
    'header': ('// Keep the registry at +0x28, keep a new 32-byte entry (from the function allocate_entry points at,\n'
               '// constructed when there is one) at +0x30, give it the value and register it (both fields reloaded).\n'),
    'shared': (STDINT + '\nstruct entry;\nstruct registry;\nstruct registrant;\n\n'
               'typedef struct entry *(*allocate_entry_function)(uint64_t bytes);\n'
               'extern allocate_entry_function const allocate_entry;\n'
               'void construct_entry(struct entry *entry);\n'
               'void set_entry_value(struct entry *entry, void *value);\n'
               'void register_entry(struct registry *registry, struct registrant *registrant, struct entry *entry);\n\n'
               'enum { entry_bytes = 0x20 };\n\n'
               'struct registrant {\n    uint8_t unknown_0x00[0x28];\n    struct registry *registry;\n    struct entry *entry;\n};\n\n'
               '// A new expression: the constructed entry, or none when the allocation failed.\n'
               'static struct entry *new_entry(void)\n{\n    struct entry *block = allocate_entry(entry_bytes);\n'
               '    if (!block)\n        return 0;\n    construct_entry(block);\n    return block;\n}\n'),
    'single': ('void {symbol}(struct registrant *self, void *value, struct registry *registry)\n{{\n'
               '    self->registry = registry;\n    self->entry = new_entry();\n'
               '    set_entry_value(self->entry, value);\n'
               '    register_entry(self->registry, self, self->entry);\n}}\n'),
}

# Lists whose first node is at +0x30 and whose nodes link through +0x10 (game/leaf/keys_and_lists.cpp,
# game/leaf/virtual_records.cpp): walk to the node with the given index.
LIST_AT_0x30_SHARED = (STDINT + '\nstruct list_node;\ntypedef uint64_t (*list_node_slot)(struct list_node *node);\n\n'
                       'struct list_node {\n    const list_node_slot *virtual_table;\n    uint8_t unknown_0x08[0x8];\n'
                       '    struct list_node *next;\n    uint32_t value;\n};\n\n'
                       'struct object_with_list {\n    uint8_t unknown_0x00[0x30];\n    struct list_node *first;\n};\n')
MATCHING_TEMPLATES['reads_nth_list_node_dword'] = {
    'header': '// The 32-bit value (+0x18) of node index of the list at +0x30 (next at +0x10); 0 past its end.\n',
    'shared': LIST_AT_0x30_SHARED,
    'single': ('uint32_t {symbol}(const struct object_with_list *object, int32_t index)\n{{\n'
               '    const struct list_node *node = object->first;\n'
               '    for (int32_t position = 0; node; ++position, node = node->next)\n'
               '        if (position == index)\n            return node->value;\n    return 0;\n}}\n'),
}
MATCHING_TEMPLATES['tail_calls_slot_0_of_nth_node_at_0x30'] = {
    'header': ('// Call table slot 0 of node index of the list at +0x30 (next at +0x10); 0 past its end. The slot\n'
               '// takes the node only: the second argument register holds the spent index (0) at the call.\n'),
    'shared': LIST_AT_0x30_SHARED,
    'single': ('uint64_t {symbol}(const struct object_with_list *object, int32_t index)\n{{\n'
               '    struct list_node *node = object->first;\n'
               '    for (int32_t position = 0; node; ++position, node = node->next)\n'
               '        if (position == index)\n            return node->virtual_table[0](node);\n    return 0;\n}}\n'),
}

# Copy a holder's wide string on the thread's heap (game/engine/variant_string_pool_families.cpp).
MATCHING_TEMPLATES['copies_wide_string_at_0x28_on_thread_heap'] = {
    'header': ('// Copy-construct the source\'s wide string at +0x28 on the thread\'s heap (checked), assign its text\n'
               '// (taken before the heap is fetched) and copy the owns flag; return the copy. The originals check the\n'
               '// stack canary.\n'),
    'flags': 'ps4-o2-sspall',
    'shared': STDINT + '\n' + 'struct heap_info {\n    uint8_t flags;\n    uint8_t unknown_0x1[7];\n};\nstruct heap;\ntypedef void (*info_method)(struct heap_info *info, struct heap *heap, int32_t query);\nstruct heap_vtable {\n    uint8_t unknown_0x0[0x20];\n    info_method info;\n};\nstruct heap {\n    const struct heap_vtable *vtable;\n};\nextern struct heap *thread_heap_allocator(void);\nextern void fatal_error(const char *file, int32_t line, const char *format, ...);\nextern const char invalid_heap_message[];\nenum { heap_info_valid = 0x20, invalid_heap_line = 0x3e, inline_capacity = 8 };\nstruct wide_string {\n    uint64_t unknown_0x00;\n    union {\n        uint16_t inline_text[inline_capacity];\n        uint16_t *heap_text;\n    } text;\n    uint64_t size;\n    uint64_t capacity;\n    struct heap *heap;\n    uint8_t owns;\n};\nextern void wide_string_assign(struct wide_string *string, const uint16_t *text, uint64_t length);\nstruct wide_string_holder {\n    uint8_t unknown_0x00[0x28];\n    struct wide_string text;\n};\nstatic const uint16_t *wide_string_text(const struct wide_string *string)\n{\n    return string->capacity >= inline_capacity ? string->text.heap_text : string->text.inline_text;\n}\nstatic void check_heap(struct heap *heap)\n{\n    struct heap_info info;\n    heap->vtable->info(&info, heap, 0);\n    if ((info.flags & heap_info_valid) == 0)\n        fatal_error(0, invalid_heap_line, invalid_heap_message);\n}\n',
    'single': 'struct wide_string *{symbol}(struct wide_string *copy, const struct wide_string_holder *source)\n{{\n    const uint16_t *characters = wide_string_text(&source->text);\n    uint64_t size = source->text.size;\n    struct heap *heap = thread_heap_allocator();\n    check_heap(heap);\n    copy->heap = heap;\n    copy->capacity = inline_capacity - 1;\n    copy->size = 0;\n    copy->text.inline_text[0] = 0;\n    wide_string_assign(copy, characters, size);\n    copy->owns = source->text.owns;\n    return copy;\n}}\n',
}

MATCHING_TEMPLATES['returns_true'] = {
    'header': '// True getters: `mov al, 1; ret`, the compiler\'s body for a function returning the bool true.\n',
    'shared': '',
    'single': '_Bool {symbol}(void)\n{{\n    return 1;\n}}\n',
}

def static_instance_getter_template(address: str) -> dict:
    """Getters `48 8d 05 {rel:ADDRESS} c3` of one static object (ADDRESS like 05ac5dfc)."""
    return {
        'header': '// Static object getters: return the address of one external object. The address comes from\n'
                  '// the global offset table, relaxed to lea by the linker.\n',
        'shared': STDINT + f'\nextern uint8_t static_instance_{address};\n',
        'single': f'uint8_t *{{symbol}}(void)\n{{{{\n    return &static_instance_{address};\n}}}}\n',
    }


for static_instance in ('05ac5dfc', '05ac5e6d', '0594392b', '05ad30e4', '05acd1be'):
    MATCHING_TEMPLATES[f'returns_address_of_static_0x{static_instance}'] = static_instance_getter_template(static_instance)

MATCHING_TEMPLATES['tail_calls_empty_function'] = {
    'header': '// Empty forwarders: one tail call to an empty function (a returns_nothing member).\n',
    'shared': 'void leaf_returns_nothing_01401600(void);\n',
    'single': 'void {symbol}(void)\n{{\n    leaf_returns_nothing_01401600();\n}}\n',
}


def dword_field_test(constant: str) -> str:
    """`cmp dword [rdi+K], CONSTANT; sete al; ret`: whether the 32-bit field at K equals CONSTANT."""
    return (field_struct('dword')
            + '_Bool {symbol}(const struct object_with_dword_at_{name} *object)\n'
              '{{\n    return object->field == ' + constant + ';\n}}\n')


MATCHING_TEMPLATES['dword_field_is_all_bits'] = {
    'header': '// All-bits tests: `cmp dword [rdi+K], -1; sete al; ret`, whether the 32-bit field at K is\n'
              '// 0xffffffff. One function per offset K.\n',
    'shared': STDINT,
    'per_value': dword_field_test('UINT32_MAX'),
}
MATCHING_TEMPLATES['qword_field_is_set'] = {
    'header': '// Nonzero tests: `cmp qword [rdi+K], 0; setne al; ret`, whether the 64-bit field at K is set\n'
              '// (not zero, often a non-null pointer). One function per offset K.\n',
    'shared': STDINT,
    'per_value': (field_struct('qword')
                  + '_Bool {symbol}(const struct object_with_qword_at_{name} *object)\n'
                    '{{\n    return object->field != 0;\n}}\n'),
}
TEMPLATES['qword_field_is_set'] = {
    'header': '''\
// Nonzero tests: every member of the qword_field_is_set family (symbols/families.csv) is
// `cmp qword [rdi+K], 0; setne al; ret`, whether the 64-bit field K bytes into the object is set
// (not zero; often a pointer that is not null). The result is a bool in al; the family's cases
// compare al alone. One replacement per offset K.
''',
    'shared': '#include "object_field.h"\n',
    'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint64_t>);
extern "C" bool {symbol}(const ObjectWithFieldAt<offset_{name}, uint64_t> *object)
{{
    return object->field != 0;
}}
''',
}
MATCHING_TEMPLATES['dword_field_is_one'] = {
    'header': '// Equals-one tests: `cmp dword [rdi+K], 1; sete al; ret`. One function per offset K.\n',
    'shared': STDINT,
    'per_value': dword_field_test('1u'),
}

TEMPLATES['dword_field_is_all_bits'] = {
    'header': '''\
// All-bits tests: every member of the dword_field_is_all_bits family (symbols/families.csv) is
// `cmp dword [rdi+K], -1; sete al; ret`, whether the 32-bit field K bytes into the object is
// 0xffffffff (all bits set). The result is a bool in al; the family's cases compare al alone. One
// replacement per offset K.
''',
    'shared': '#include "object_field.h"\n',
    'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint32_t>);
extern "C" bool {symbol}(const ObjectWithFieldAt<offset_{name}, uint32_t> *object)
{{
    return object->field == UINT32_MAX;
}}
''',
}
TEMPLATES['dword_field_is_one'] = {
    'header': '''\
// Equals-one tests: every member of the dword_field_is_one family (symbols/families.csv) is
// `cmp dword [rdi+K], 1; sete al; ret`, whether the 32-bit field K bytes into the object is 1.
// The result is a bool in al; the family's cases compare al alone. One replacement per offset K.
''',
    'shared': '#include "object_field.h"\n',
    'per_value': '''\
constexpr std::size_t offset_{name} = {value};
static_assert(field_is_at_offset<offset_{name}, uint32_t>);
extern "C" bool {symbol}(const ObjectWithFieldAt<offset_{name}, uint32_t> *object)
{{
    return object->field == 1;
}}
''',
}

MATCHING_TEMPLATES['stores_vtable_0x0566fa90'] = {
    'header': '// Destructors that only give the object its class\'s vtable back (the address past the table\'s\n'
              '// two header entries); the vtable comes from the global offset table.\n',
    'shared': (STDINT + '\nstruct object_with_vtable {\n    const void *const *vtable;\n};\n\n'
               'enum { vtable_header_entries = 2 };\n\nextern const void *const deleting_destructor_base_vtable[];\n'),
    'single': ('void {symbol}(struct object_with_vtable *object)\n{{\n'
               '    object->vtable = deleting_destructor_base_vtable + vtable_header_entries;\n}}\n'),
}
MATCHING_TEMPLATES['stores_vtable_0x057b93b0_and_clears_bit_30_at_8'] = {
    'header': '// Destructors that store the vtable address 0x057b93b0 and clear the released flag (bit 30 at +8).\n',
    'shared': (STDINT + '\nstruct flagged_object {\n    const void *vtable;\n    uint32_t flags;\n};\n\n'
               'enum { flag_released = 0x40000000 };\n\nextern const uint8_t released_object_vtable[];\n'),
    'single': ('void {symbol}(struct flagged_object *object)\n{{\n'
               '    uint32_t flags = object->flags & ~(uint32_t)flag_released;\n'
               '    object->vtable = released_object_vtable;\n    object->flags = flags;\n}}\n'),
}


MATCHING_TEMPLATES['tail_calls_empty_function_when_flag_0x0586a48d_set'] = {
    'header': '// Flag-gated empty forwarders: when the byte 0x0586a48d is set, one tail call to an empty\n'
              '// function (a returns_nothing member).\n',
    'shared': '// The originals read the flag directly, not through the global offset table.\n'
              'extern unsigned char __attribute__((visibility("hidden"))) empty_forward_flag;\n'
              'void leaf_returns_nothing_024e0030(void);\n',
    'single': 'void {symbol}(void)\n{{\n    if (empty_forward_flag)\n        leaf_returns_nothing_024e0030();\n}}\n',
}


# Non-deleting twins of the destroys_with_<D>_then_* families: one tail call of the destructor D.
for destructor in ('01402180', '010e7ca0', '01640e70', '01401dc0', '0139c4f0', '010ee390', '016ea820',
                   '02afd720', '0274a7f0'):
    MATCHING_TEMPLATES[f'destroys_with_0x{destructor}'] = {
        'header': f'// Destructors of classes that add nothing to their base: only the destructor 0x{destructor}.\n',
        'shared': f'void destructor_{destructor}(void *object);\n',
        'single': f'void {{symbol}}(void *object)\n{{{{\n    destructor_{destructor}(object);\n}}}}\n',
    }


# Non-deleting twins of the destroy_then_delete_families.cpp families: one tail call of the destructor.
for destructor in ('0244fb50', '0138cc00', '0137bd50', '013915e0', '01885070', '010f6190'):
    MATCHING_TEMPLATES[f'destroys_with_0x{destructor}'] = {
        'header': f'// Destructors of classes that add nothing to their base: only the destructor 0x{destructor}.\n',
        'shared': f'void destroy_0x{destructor}(void *object);\n',
        'single': f'void {{symbol}}(void *object)\n{{{{\n    destroy_0x{destructor}(object);\n}}}}\n',
    }


# Forwarders to other empty functions (returns_nothing members), like tail_calls_empty_function.
for empty in ('02c82960', '00825fd0'):
    MATCHING_TEMPLATES[f'tail_calls_empty_function_0x{empty}'] = {
        'header': '// Empty forwarders: one tail call to an empty function (a returns_nothing member).\n',
        'shared': f'void leaf_returns_nothing_{empty}(void);\n',
        'single': f'void {{symbol}}(void)\n{{{{\n    leaf_returns_nothing_{empty}();\n}}}}\n',
    }


# Forwarders to a registry member 0x10 or 0x18 bytes in (game/engine/named_registry.h).
REGISTRY_MEMBER_TARGETS = (
    ('013878a0', 'named_registry_add_0x013878a0', 'const uint16_t *name, void *entry, int32_t mode', 'name, entry, mode'),
    ('013878e0', 'named_registry_add_reporting_0x013878e0', 'const uint16_t *name, void *entry, _Bool *accepted, int32_t mode', 'name, entry, accepted, mode'),
    ('01387c60', 'named_registry_add_0x01387c60', 'const uint16_t *name, void *entry, int32_t mode', 'name, entry, mode'),
    ('01387ca0', 'named_registry_add_reporting_0x01387ca0', 'const uint16_t *name, void *entry, _Bool *accepted, int32_t mode', 'name, entry, accepted, mode'),
    ('013880a0', 'named_registry_entry_ready_0x013880a0', 'const uint16_t *name', 'name'),
    ('01387c10', 'named_registry_call_entry_0x01387c10', 'const uint16_t *name', 'name'),
    ('01387f00', 'named_registry_remove_0x01387f00', 'const uint16_t *name', 'name'),
    ('01387f90', 'named_registry_remove_entry_0x01387f90', 'void *entry', 'entry'),
)
# Their replacements: the same call on the member, through game/engine/named_registry.h.
REGISTRY_MEMBER_REPLACEMENTS = (
    ('013878a0', 'named_registry_add_0x013878a0', 'const char16_t *name, void *entry, int32_t mode', 'name, entry, mode', 'add an entry under a name (0x013878e0 without the accepted flag)'),
    ('013878e0', 'named_registry_add_reporting_0x013878e0', 'const char16_t *name, void *entry, bool *accepted, int32_t mode', 'name, entry, accepted, mode', 'add an entry under a name or keep, replace or update the one there by mode; *accepted is set when the entry was registered, or the existing one was replaced, kept or handed it (modes 0, 1, 2), cleared otherwise'),
    ('01387c60', 'named_registry_add_0x01387c60', 'const char16_t *name, void *entry, int32_t mode', 'name, entry, mode', 'add an entry under a name (0x01387ca0 without the accepted flag)'),
    ('01387ca0', 'named_registry_add_reporting_0x01387ca0', 'const char16_t *name, void *entry, bool *accepted, int32_t mode', 'name, entry, accepted, mode', 'the other add under a name (it expects the existing entry in state 1 where 0x013878e0 expects 0; modes 0 and 1); *accepted as for 0x013878e0'),
    ('013880a0', 'named_registry_entry_ready_0x013880a0', 'const char16_t *name', 'name', 'whether the entry under a name is ready (its cached flag, or slot 0x18), then slot 0x20 of the entry'),
    ('01387c10', 'named_registry_call_entry_0x01387c10', 'const char16_t *name', 'name', 'slot 0x20 of the entry under a name; whether there was one'),
    ('01387f00', 'named_registry_remove_0x01387f00', 'const char16_t *name', 'name', 'remove the entry under a name and delete it through its allocator'),
    ('01387f90', 'named_registry_remove_entry_0x01387f90', 'void *entry', 'entry', 'remove an entry and delete it through its allocator'),
)
for target, original, parameters, arguments, what in REGISTRY_MEMBER_REPLACEMENTS:
    TEMPLATES[f'forwards_to_registry_member_with_0x{target}'] = {
        'header': (f'// Every member of forwards_to_registry_member_with_0x{target} (symbols/families.csv) is\n'
                   f'// `add rdi, K; jmp 0x{target}`: the registry K bytes into the object, then {original}\n'
                   f'// on it ({what}), with the other arguments as they came. One replacement per K.\n'),
        'shared': '#include "named_registry.h"\n',
        'per_value': ('constexpr std::size_t registry_offset_{name} = {value};\n'
                      f'extern "C" bool {{symbol}}(void *object, {parameters})\n'
                      f'{{{{\n    return {original}(named_registry_member<registry_offset_{{name}}>(object), {arguments});\n}}}}\n'),
    }

for target, original, parameters, arguments in REGISTRY_MEMBER_TARGETS:
    MATCHING_TEMPLATES[f'forwards_to_registry_member_with_0x{target}'] = {
        'header': f'// Forwarders to the registry member K bytes into the object: 0x{target} on it.\n',
        'shared': STDINT + f'\n_Bool {original}(void *registry, {parameters});\n',
        'per_value': ('enum {{ registry_offset_{name} = {value} }};\n'
                      f'_Bool {{symbol}}(uint8_t *object, {parameters})\n'
                      f'{{{{\n    return {original}(object + registry_offset_{{name}}, {arguments});\n}}}}\n'),
    }

# Step machine runners (symbols/families.csv; replacements in game/engine/step_table.h).
STEP_TABLE_SHARED = (STDINT + '\nstruct StepTask {\n    char unknown_0x00[0xc];\n    int32_t status;\n};\n\n'
                     'struct StepMachine;\ntypedef void (StepMachine::*Step)(float frame_time, StepTask *task);\n\n'
                     'struct StepMachine {\n    const void *vtable;\n    char unknown_0x08[0x4];\n    int32_t state;\n'
                     '    char unknown_0x10[0x8];\n    bool advanced;\n    Step *steps;\n};\n\n'
                     'enum { max_steps_per_run = 128, status_no_step = 3 };\n\n'
                     'static inline bool run_step(StepMachine *machine, float frame_time, StepTask *task)\n{\n'
                     '    Step step = machine->steps[machine->state];\n    if (!step)\n        return false;\n'
                     '    (machine->*step)(frame_time, task);\n    return machine->state >= 0;\n}\n')
MATCHING_TEMPLATES['runs_step_table_for_task'] = {
    'header': '// Step machine runner with a task: up to 128 steps while each sets the advanced flag; status 3 when none can run.\n',
    'suffix': '.cpp',
    'shared': STEP_TABLE_SHARED,
    'single': ('extern "C" void {symbol}(StepMachine *machine, float frame_time, StepTask *task)\n{{\n'
               '    for (int count = 0; count < max_steps_per_run; ++count) {{\n'
               '        if (!run_step(machine, frame_time, task)) {{\n'
               '            task->status = status_no_step;\n            return;\n        }}\n'
               '        if (!machine->advanced)\n            return;\n        machine->advanced = false;\n    }}\n}}\n'),
}
MATCHING_TEMPLATES['runs_step_table'] = {
    'header': '// Step machine runner without a task: up to 128 steps while each sets the advanced flag; false when none can run.\n',
    'suffix': '.cpp',
    'shared': STEP_TABLE_SHARED,
    'single': ('extern "C" bool {symbol}(StepMachine *machine, float frame_time)\n{{\n'
               '    for (int count = 0; count < max_steps_per_run; ++count) {{\n'
               '        if (machine->state < 0 || !run_step(machine, frame_time, 0))\n            return false;\n'
               '        if (!machine->advanced)\n            return true;\n        machine->advanced = false;\n    }}\n'
               '    return true;\n}}\n'),
}


# Deleting destructors through DLNew's release (game/engine/buffer_release.h).
MATCHING_TEMPLATES['destroys_through_slot_8_then_releases_buffer'] = {
    'header': ("// Deleting destructors: the destructor in table slot +8, then DLNew's operator delete: the thread's\n"
               '// one-time release heap, else the heap that owns the object, else the fatal error.\n'),
    'symbol_names': {'new_thread_state': 'new_thread_state_offset'},
    'shared': (STDINT + '\nstruct heap;\ntypedef void (*free_method)(struct heap *heap, void *buffer);\n\n'
               'struct heap_vtable {\n    uint8_t unknown_0x0[0x70];\n    free_method free;\n};\n\n'
               'struct heap {\n    const struct heap_vtable *vtable;\n};\n\n'
               'struct new_thread_state {\n    uint8_t unknown_0x00[0x10];\n    struct heap *release_heap;\n};\n\n'
               'extern __thread struct new_thread_state new_thread_state;\n'
               'struct heap *heap_owning(const void *buffer);\n'
               'void fatal_error(const char *file, int32_t line, const char *format, ...);\n'
               'extern const char new_source_file[];\nextern const char heap_not_found_message[];\n\n'
               'enum { heap_not_found_line = 100 };\n\n'
               'struct object;\n\nstruct object_vtable {\n    void (*unknown_slot_0)(struct object *object);\n'
               '    void (*destroy)(struct object *object);\n};\n\n'
               'struct object {\n    const struct object_vtable *vtable;\n};\n\n'
               'static void release_buffer(void *buffer)\n{\n'
               '    struct heap *heap = new_thread_state.release_heap;\n    new_thread_state.release_heap = 0;\n'
               '    if (!heap) {\n        heap = heap_owning(buffer);\n        if (!heap)\n'
               '            fatal_error(new_source_file, heap_not_found_line, heap_not_found_message);\n    }\n'
               '    heap->vtable->free(heap, buffer);\n}\n\n'
               'static void operator_delete(void *buffer)\n{\n    if (buffer)\n        release_buffer(buffer);\n}\n'),
    'single': ('void {symbol}(struct object *object)\n{{\n    object->vtable->destroy(object);\n'
               '    operator_delete(object);\n}}\n'),
}


# Tree erases whose nodes hold a callable (game/engine/erases_subtree_resetting_callable_at_0x50.cpp).
MATCHING_TEMPLATES['erases_subtree_resetting_callable_at_0x50'] = {
    'header': ('// Tree erase: free every node below this one, right subtree first (recursively), then the node: delete\n'
               '// the callable at +0x50 (slot 0x20, told whether it lies outside the space at +0x30), clear it, and give\n'
               '// the node back to the tree\'s allocator (slot 0x70).\n'),
    'shared': (STDINT + '\nstruct callable;\ntypedef void (*delete_method)(struct callable *callable, _Bool deallocate);\n\n'
               'struct callable_vtable {\n    uint8_t unknown_0x0[0x20];\n    delete_method delete_this;\n};\n\n'
               'struct callable {\n    const struct callable_vtable *vtable;\n};\n\n'
               'struct allocator;\ntypedef void (*free_method)(struct allocator *allocator, void *block);\n\n'
               'struct allocator_vtable {\n    uint8_t unknown_0x0[0x70];\n    free_method free;\n};\n\n'
               'struct allocator {\n    const struct allocator_vtable *vtable;\n};\n\n'
               'enum { callable_space_size = 0x20 };\n\n'
               'struct tree_node {\n    struct tree_node *left;\n    struct tree_node *parent;\n    struct tree_node *right;\n'
               '    uint8_t color;\n    uint8_t is_nil;\n    uint8_t unknown_0x1a[0x16];\n'
               '    uint8_t callable_space[callable_space_size];\n    struct callable *callable;\n};\n\n'
               'struct tree {\n    uint8_t unknown_0x0[0x18];\n    struct allocator *allocator;\n};\n\n'
               'static void callable_reset(struct tree_node *node)\n{\n    if (node->callable) {\n'
               '        node->callable->vtable->delete_this(node->callable, (void *)node->callable != (void *)node->callable_space);\n'
               '        node->callable = 0;\n    }\n}\n'),
    'single': ('void {symbol}(struct tree *tree, struct tree_node *node)\n{{\n'
               '    while (!node->is_nil) {{\n        {symbol}(tree, node->right);\n        struct tree_node *left = node->left;\n'
               '        callable_reset(node);\n        tree->allocator->vtable->free(tree->allocator, node);\n'
               '        node = left;\n    }}\n}}\n'),
}


# Keyed table writers (game/engine/keyed_table_writer.h): pointers to offsets, optional byte swap.
KEYED_TABLE_SHARED = STDINT + '\nstruct OffsetWriter {\n    bool swap_bytes;\n    char *base;\n    uint64_t *relocations;\n    uint32_t relocation_count;\n};\n\nstatic inline void reverse_word(void *word)\n{\n    uint32_t value;\n    __builtin_memcpy(&value, word, sizeof value);\n    value = __builtin_bswap32(value);\n    __builtin_memcpy(word, &value, sizeof value);\n}\n\nenum { bits_per_word = 32 };\n\nstatic inline uint64_t reverse_quad_word(uint64_t value)\n{\n    return __builtin_bswap32(static_cast<uint32_t>(value >> bits_per_word)) | static_cast<uint64_t>(__builtin_bswap32(static_cast<uint32_t>(value))) << bits_per_word;\n}\n\nstatic inline void swap_word(OffsetWriter *writer, void *word)\n{\n    if (writer->swap_bytes)\n        reverse_word(word);\n}\n\ntemplate <class T> static inline void relocate(OffsetWriter *writer, T **field)\n{\n    char *const base = writer->base;\n    const uint64_t field_offset = reinterpret_cast<char *>(field) - base;\n    *field = reinterpret_cast<T *>(reinterpret_cast<char *>(*field) - base);\n    writer->relocations[writer->relocation_count++] = field_offset;\n    if (writer->swap_bytes) {\n        uint64_t value;\n        __builtin_memcpy(&value, field, sizeof value);\n        value = reverse_quad_word(value);\n        __builtin_memcpy(field, &value, sizeof value);\n    }\n}\n\nenum { quad_record_words = 4, octet_record_words = 8 };\n\nstruct WordRecord { uint32_t word; };\nstruct QuadRecord { uint32_t words[quad_record_words]; };\nstruct OctetRecord { uint32_t words[octet_record_words]; };\n\nstatic inline void swap_value(OffsetWriter *writer, uint32_t *value) { swap_word(writer, value); }\n\ntemplate <class Record> static inline void swap_value(OffsetWriter *writer, Record *record)\n{\n    if (!writer->swap_bytes)\n        return;\n    for (uint32_t &word : record->words)\n        reverse_word(&word);\n}\n\nstatic inline void swap_value(OffsetWriter *writer, WordRecord *record)\n{\n    if (writer->swap_bytes)\n        reverse_word(&record->word);\n}\n\ntemplate <class Value> struct KeyedTable {\n    char unknown_0x00[0x8];\n    uint32_t *keys;\n    Value *values;\n    int32_t key_count;\n};\n\ntemplate <class Value>\nstatic inline bool write_keyed_table(OffsetWriter *writer, KeyedTable<Value> *table, int values_per_key, int extra_values)\n{\n    uint32_t *keys = table->keys;\n    if (keys)\n        relocate(writer, &table->keys);\n    for (int i = 0; i < table->key_count; ++i)\n        swap_word(writer, &keys[i]);\n    const int value_count = table->key_count * values_per_key + extra_values;\n    Value *values = table->values;\n    if (values)\n        relocate(writer, &table->values);\n    for (int i = 0; i < value_count; ++i)\n        swap_value(writer, &values[i]);\n    swap_word(writer, &table->key_count);\n    return true;\n}\n'
KEYED_TABLE_VALUES = (
    ('serializes_keyed_table_of_words', 'uint32_t', 1, 0, 'words, one per key'),
    ('serializes_keyed_table_of_word_records', 'WordRecord', 1, 0, 'one-word records, one per key'),
    ('serializes_keyed_table_of_word_records_x3', 'WordRecord', 3, 0, 'one-word records, three per key'),
    ('serializes_keyed_table_of_word_records_x3_plus_2', 'WordRecord', 3, 2, 'one-word records, three per key and two more'),
    ('serializes_keyed_table_of_16_byte_records', 'QuadRecord', 1, 0, 'records of four words, one per key'),
    ('serializes_keyed_table_of_32_byte_records', 'OctetRecord', 1, 0, 'records of eight words, one per key'),
)
for family, value, per_key, extra, what in KEYED_TABLE_VALUES:
    MATCHING_TEMPLATES[family] = {
        'header': ('// Keyed table writer: the keys and values pointers become offsets from the writer\'s base (each\n'
                   f'// recorded as a relocation) and every word is byte-swapped when the writer asks; values are {what}.\n'),
        'suffix': '.cpp',
        'shared': KEYED_TABLE_SHARED,
        'single': (f'enum {{{{ values_per_key = {per_key}, extra_values = {extra} }}}};\n\n'
                   'extern "C" bool {symbol}(void *unused_self, OffsetWriter *writer, '
                   f'KeyedTable<{value}> *table)\n{{{{\n'
                   '    return write_keyed_table(writer, table, values_per_key, extra_values);\n}}\n'),
    }

# Resource layout binding per pipeline stage (game/engine/binds_resource_layout_to_stage.cpp).
MATCHING_TEMPLATES['binds_resource_layout_to_stage'] = {
    'header': ('// Resource binder: a stage takes a new resource layout (or none). The layout\'s three slot masks are\n'
               '// copied with the resources their set slots select, every slot becomes dirty, and two marked slots\n'
               '// become bits (none when the slot is past the group). False when the stage already has the layout.\n'),
    'shared': (STDINT + '\nenum slot_group { first_group, second_group, third_group, slot_group_count };\nenum { slots_per_group = 64, last_group_slots = 58, last_group_indices = 59, stage_count = 6 };\nstruct resource_layout {\n    uint64_t slot_masks[slot_group_count];\n    uint8_t first_indices[slots_per_group];\n    uint8_t second_indices[slots_per_group];\n    uint8_t third_indices[last_group_indices];\n    uint8_t first_marked_slot;\n    uint8_t second_marked_slot;\n    uint8_t unknown_0xd5[3];\n    const uint64_t *resources;\n};\nstruct stage_bindings {\n    uint8_t unknown_0x00[0x18];\n    int64_t dirty_mask;\n    const struct resource_layout *layout;\n    uint8_t unknown_0x28[0x20];\n    uint64_t slot_masks[slot_group_count];\n    uint64_t first_resources[slots_per_group];\n    uint64_t second_resources[slots_per_group];\n    uint64_t third_resources[last_group_slots];\n    uint64_t first_marked_bit;\n    uint64_t second_marked_bit;\n};\nstruct resource_binder {\n    uint8_t unknown_0x00[0x18];\n    struct stage_bindings stages[stage_count];\n};\nstatic inline void copy_slots(uint64_t *out, uint64_t *mask_out, uint64_t mask, const uint8_t *indices, const uint64_t *resources)\n{\n    *mask_out = mask;\n    while (mask) {\n        const unsigned slot = __builtin_ctzll(mask);\n        out[slot] = resources[indices[slot]];\n        mask -= (uint64_t)1 << slot;\n    }\n}\n'),
    'single': '_Bool {symbol}(struct resource_binder *binder, uint32_t stage, const struct resource_layout *layout)\n{{\n    struct stage_bindings *bindings = &binder->stages[stage];\n    if (bindings->layout == layout)\n        return 0;\n    if (!layout) {{\n        for (int group = 0; group < slot_group_count; group++)\n            bindings->slot_masks[group] = 0;\n        bindings->dirty_mask = 0;\n    }} else {{\n        const uint64_t *resources = layout->resources;\n        copy_slots(bindings->first_resources, &bindings->slot_masks[first_group], layout->slot_masks[first_group], layout->first_indices, resources);\n        copy_slots(bindings->second_resources, &bindings->slot_masks[second_group], layout->slot_masks[second_group], layout->second_indices, resources);\n        copy_slots(bindings->third_resources, &bindings->slot_masks[third_group], layout->slot_masks[third_group], layout->third_indices, resources);\n        bindings->dirty_mask = -1;\n        if (layout->first_marked_slot & ~(slots_per_group - 1))\n            bindings->first_marked_bit = 0;\n        else\n            bindings->first_marked_bit = (uint64_t)1 << layout->first_marked_slot;\n        if (layout->second_marked_slot < slots_per_group)\n            bindings->second_marked_bit = (uint64_t)1 << layout->second_marked_slot;\n        else\n            bindings->second_marked_bit = 0;\n    }}\n    bindings->layout = layout;\n    return 1;\n}}\n',
}

MATCHING_TEMPLATES['copies_0x90_byte_record_at_0x38_under_lock_at_0x20'] = {
    'header': ('// Record copy under a lock: call the object at +0x20 through slot 0x18 with -1, copy the 0x90-byte\n'
               '// record the argument points at to +0x38, then tail call the same object\'s slot 0x28. The slots\n'
               '// are named lock and unlock from this use only.\n'),
    'shared': (STDINT + '\nstruct lock;\ntypedef void (*lock_function)(struct lock *lock, int32_t argument);\n'
               'typedef void (*unlock_function)(struct lock *lock);\n\n'
               'struct lock_vtable {\n    void *unknown_0x00[3];\n    lock_function lock;\n    void *unknown_0x20;\n'
               '    unlock_function unlock;\n};\n\n'
               'struct lock {\n    const struct lock_vtable *vtable;\n};\n\n'
               '// The record is a 6x6 float table (fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20 stores its\n'
               '// rows). The copy moves it 16 bytes at a time, four reads before four writes, twice, then one:\n'
               '// written here as two 64-byte blocks and a vector, a grouping of the copy, not of the table.\n'
               '#define VECTOR4_BYTES 16\n#define FLOAT_ALIGNMENT 4\n'
               'typedef float vector4 __attribute__((vector_size(VECTOR4_BYTES), aligned(FLOAT_ALIGNMENT)));\n\n'
               'struct block64 {\n    vector4 part0;\n    vector4 part1;\n    vector4 part2;\n    vector4 part3;\n};\n\n'
               'struct record_0x90 {\n    struct block64 first;\n    struct block64 second;\n    vector4 third;\n};\n\n'
               '// The vectors of a block are all read before any is written.\n'
               'static void copy_block(struct block64 *to, const struct block64 *from)\n{\n'
               '    const vector4 part0 = from->part0;\n    const vector4 part1 = from->part1;\n'
               '    const vector4 part2 = from->part2;\n    const vector4 part3 = from->part3;\n'
               '    to->part0 = part0;\n    to->part1 = part1;\n    to->part2 = part2;\n    to->part3 = part3;\n}\n\n'
               'struct locked_record {\n    uint8_t unknown_0x00[0x20];\n    struct lock lock;\n    uint8_t unknown_0x28[0x10];\n'
               '    struct record_0x90 record;\n};\n\n'
               'enum { lock_argument = -1 };\n'),
    'single': ('void {symbol}(struct locked_record *object, const struct record_0x90 *source)\n{{\n'
               '    object->lock.vtable->lock(&object->lock, lock_argument);\n    copy_block(&object->record.first, &source->first);\n'
               '    copy_block(&object->record.second, &source->second);\n    object->record.third = source->third;\n'
               '    object->lock.vtable->unlock(&object->lock);\n}}\n'),
}

MATCHING_TEMPLATES['fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20'] = {
    'header': ('// Row fill under a lock: call the object at +0x20 through slot 0x18 with -1, store the float\n'
               '// argument in every column of one row of the 6x6 float table at +0x38, then tail call the same\n'
               '// object\'s slot 0x28. The slots are named lock and unlock from this use only.\n'),
    'shared': (STDINT + '\nstruct lock;\ntypedef void (*lock_function)(struct lock *lock, int32_t argument);\n'
               'typedef void (*unlock_function)(struct lock *lock);\n\n'
               'struct lock_vtable {\n    void *unknown_0x00[3];\n    lock_function lock;\n    void *unknown_0x20;\n'
               '    unlock_function unlock;\n};\n\n'
               'struct lock {\n    const struct lock_vtable *vtable;\n};\n\n'
               'enum { table_rows = 6, table_columns = 6, lock_argument = -1 };\n\n'
               'struct locked_table {\n    uint8_t unknown_0x00[0x20];\n    struct lock lock;\n    uint8_t unknown_0x28[0x10];\n'
               '    float values[table_rows * table_columns];\n};\n'),
    'single': ('void {symbol}(struct locked_table *object, uint32_t row, float value)\n{{\n'
               '    object->lock.vtable->lock(&object->lock, lock_argument);\n'
               '    const uint32_t first = row * table_columns;\n'
               '    for (uint32_t column = 0; column < table_columns; column++)\n'
               '        object->values[first + column] = value;\n'
               '    object->lock.vtable->unlock(&object->lock);\n}}\n'),
}

MATCHING_TEMPLATES['copies_floats_into_row_of_6x6_at_0x38_under_lock_at_0x20'] = {
    'header': ('// Row copy under a lock: call the object at +0x20 through slot 0x18 with -1, copy a count of\n'
               '// floats from an array into the 6x6 float table at +0x38 from the start of one row on, then tail\n'
               '// call the same object\'s slot 0x28. The slots are named lock and unlock from this use only.\n'),
    'shared': MATCHING_TEMPLATES['fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20']['shared'],
    'single': ('void {symbol}(struct locked_table *object, uint32_t row, uint32_t count, const float *values)\n{{\n'
               '    object->lock.vtable->lock(&object->lock, lock_argument);\n'
               '    const uint32_t first = row * table_columns;\n'
               '    for (uint32_t column = 0; column < count; column++)\n'
               '        object->values[first + column] = values[column];\n'
               '    object->lock.vtable->unlock(&object->lock);\n}}\n'),
}

MATCHING_TEMPLATES['steps_clamped_value_by_input_flags'] = {
    'header': ('// Value stepper: from an input\'s flags (+0x3c), restore the value its pointer (+0x50) points at to\n'
               '// the default, or step it up or down by the step (times 100 and 10 when the fast flags say so),\n'
               '// clamping it to the range or, when wrapping is on and the flag allows it, wrapping from one end\n'
               '// to the other. Then, when the index (+0x80) is in the range, store the indexed entry\'s label\n'
               '// where the pointer at +0x70 points. Not byte-exact yet: the members multiply hundreds by the step\n'
               '// first, this compiles to hundreds times tens first.\n'),
    'shared': (STDINT + '\nenum { flag_bits = 12, word_bits = 32 };\n\nstruct input_flags {\n    uint8_t unknown_0x00[0x3c];\n    uint32_t unknown_bit_0 : 1;\n    uint32_t unknown_bit_1 : 1;\n'
               '    uint32_t increase : 1;\n    uint32_t decrease : 1;\n    uint32_t unknown_bit_4 : 1;\n    uint32_t unknown_bit_5 : 1;\n'
               '    uint32_t wrap_up : 1;\n    uint32_t wrap_down : 1;\n    uint32_t restore_default : 1;\n'
               '    uint32_t tens : 1;\n    uint32_t hundreds : 1;\n    uint32_t fast : 1;\n'
               '    uint32_t unknown_bits_12 : word_bits - flag_bits;\n};\n\n'
               'struct label_entry {\n    uint64_t unknown_0x00;\n    int32_t label;\n    uint32_t unknown_0x0c;\n};\n\n'
               'struct value_stepper {\n    uint8_t unknown_0x00[0x50];\n    int32_t *value;\n    int32_t minimum;\n'
               '    int32_t maximum;\n    int32_t step;\n    int32_t default_value;\n    uint8_t wraps;\n'
               '    uint8_t unknown_0x69[7];\n    int32_t *label;\n    const struct label_entry *entries;\n    int32_t index;\n};\n\n'
               'enum { tens = 10, hundreds = 100 };\n'),
    'single': ('void {symbol}(struct value_stepper *stepper, const struct input_flags *input)\n{{\n'
               '    int32_t *value = stepper->value;\n'
               '    if (input->restore_default) {{\n        *value = stepper->default_value;\n'
               '    }} else if (input->increase != input->decrease) {{\n'
               '        int32_t minimum = stepper->minimum;\n        int32_t maximum = stepper->maximum;\n'
               '        int32_t step = stepper->step;\n        _Bool wraps = stepper->wraps;\n'
               '        if (input->fast) {{\n            int32_t tens_factor = input->tens ? tens : 1;\n'
               '            step = (input->hundreds ? hundreds : 1) * step;\n            step *= tens_factor;\n        }}\n'
               '        if (input->increase) {{\n'
               '            _Bool may_wrap = wraps ? input->wrap_up : 0;\n'
               '            int32_t current = *value;\n            int32_t next = current + step;\n'
               '            if (next > maximum || step < 0)\n'
               '                next = ((current == maximum) & may_wrap) ? minimum : maximum;\n'
               '            *value = next;\n'
               '        }} else {{\n'
               '            _Bool may_wrap = wraps ? input->wrap_down : 0;\n'
               '            int32_t current = *value;\n            int32_t next = current - step;\n'
               '            if (next < minimum || step < 0)\n'
               '                next = ((current == minimum) & may_wrap) ? maximum : minimum;\n'
               '            *value = next;\n'
               '        }}\n    }}\n'
               '    int64_t index = stepper->index;\n'
               '    if (index >= 0 && index <= stepper->maximum)\n'
               '        *stepper->label = stepper->entries[index].label;\n}}\n'),
}

MATCHING_TEMPLATES['passes_0x100_and_0x108_to_slot_0x70_of_0x110_and_0x118'] = {
    'header': '// Each value (+0x100, +0x108) to slot +0x70 of its target (+0x110, +0x118), the second as a tail call.\n',
    'shared': (STDINT + '\nstruct target;\ntypedef uint64_t (*target_slot)(struct target *target, void *value);\n'
               'struct target {\n    const target_slot *virtual_table;\n};\n\n'
               'struct values_and_targets {\n    uint8_t unknown_0x000[0x100];\n    void *first_value;\n'
               '    void *second_value;\n    struct target *first_target;\n    struct target *second_target;\n};\n\n'
               'enum { take_slot = 0x70 };\n'),
    'single': ('uint64_t {symbol}(struct values_and_targets *object)\n{{\n'
               '    object->first_target->virtual_table[take_slot / sizeof(target_slot)](object->first_target, object->first_value);\n'
               '    return object->second_target->virtual_table[take_slot / sizeof(target_slot)](object->second_target,\n'
               '                                                                               object->second_value);\n}}\n'),
}

# The largest and smallest of an object's floats (game/engine/float_values_extremes_family.cpp).
FLOAT_VALUES_SHARED = (STDINT + '\nstruct float_values;\nstruct float_values_vtable {\n    void *unknown_slots[17];\n'
                       '    int32_t (*kind)(struct float_values *, int32_t);\n};\nstruct float_values {\n'
                       '    const struct float_values_vtable *vtable;\n    void *unknown_0x08;\n    const float *values;\n'
                       '    int32_t count;\n};\nenum { kind_argument = 0, kind_pair_mask = ~1, kind_with_stored_extremes = 6,\n'
                       '       values_per_entry = 3, stored_minimum = 0, stored_maximum = 1 };\n')
for family, which, comparison, what in (('returns_largest_of_float_values_at_0x10', 'stored_maximum', '>', 'largest'),
                                        ('returns_smallest_of_float_values_at_0x10', 'stored_minimum', '<', 'smallest')):
    MATCHING_TEMPLATES[family] = {
        'header': (f'// The {what} of an object\'s floats: kinds 6 and 7 keep it after the values, any other kind scans\n'
                   '// them (a tie or a NaN keeps the earlier value).\n'),
        'shared': FLOAT_VALUES_SHARED,
        'single': ('float {symbol}(struct float_values *object)\n{{\n'
                   '    if ((object->vtable->kind(object, kind_argument) & kind_pair_mask) == kind_with_stored_extremes)\n'
                   f'        return object->values[object->count * values_per_entry + {which}];\n'
                   f'    float {what} = object->values[0];\n'
                   '    for (int32_t i = 1; i < object->count; i++)\n'
                   f'        {what} = object->values[i] {comparison} {what} ? object->values[i] : {what};\n'
                   f'    return {what};\n}}}}\n'),
    }


# The deleting destructor beside destroys_entry_storage_with_vtable_0x057045e0
# (game/engine/block_init_and_owned_release_families.cpp).
MATCHING_TEMPLATES['deletes_entry_storage_owner_with_vtable_0x057045e0'] = {
    'header': ('// Deleting destructor: the entry storage owner\'s destructor, then the owner handed back to the\n'
               '// thread\'s allocator with its allocation size, or the class size when that says size_default.\n'),
    'symbol_names': THREAD_ALLOCATOR_NAMES,
    'shared': (THREAD_ALLOCATOR_SHARED + '\nstruct storage_allocator;\n'
               'typedef void (*free_method)(struct storage_allocator *allocator, void *storage, uint64_t bytes);\n\n'
               'struct storage_allocator_vtable {\n    uint8_t unknown_0x0[0x28];\n    free_method free;\n};\n\n'
               'struct storage_allocator {\n    const struct storage_allocator_vtable *vtable;\n};\n\n'
               'enum { size_default = 0xffff, half_bits = 16, vtable_header_entries = 2, entry_bytes_shift = 4,\n'
               '       entry_storage_owner_size = 0x50 };\n'
               '#define storage_released ((int32_t)0x80000000)\n\n'
               'struct object_header {\n    uint32_t count : half_bits;\n    uint32_t allocation_size : half_bits;\n};\n\n'
               'struct entry_storage_owner {\n    const void *const *vtable;\n    struct object_header header;\n'
               '    uint8_t unknown_0xc[0xc];\n    void *storage;\n    uint32_t value_0x20;\n    int32_t count;\n};\n\n'
               'extern const void *const entry_storage_owner_vtable[];\n'
               'extern struct storage_allocator entry_storage_allocator;\n\n'
               'static void free_storage(void *storage, uint64_t bytes)\n{\n'
               '    entry_storage_allocator.vtable->free(&entry_storage_allocator, storage, bytes);\n}\n'),
    'single': ('uint64_t {symbol}(struct entry_storage_owner *owner)\n{{\n'
               '    owner->vtable = entry_storage_owner_vtable + vtable_header_entries;\n    owner->value_0x20 = 0;\n'
               '    if (owner->count >= 0) {{\n        uint32_t bytes = (uint32_t)owner->count << entry_bytes_shift;\n'
               '        free_storage(owner->storage, bytes);\n    }}\n'
               '    owner->storage = 0;\n    owner->count = storage_released;\n'
               '    struct thread_allocator *allocator = thread_allocator();\n'
               '    free_sized_method free_owner = allocator->vtable->free_sized;\n'
               '    uint32_t size = owner->header.allocation_size;\n'
               '    return free_owner(allocator, owner, size != size_default ? size : entry_storage_owner_size);\n}}\n'),
}

# Clear a qword field, then tail-call a fixed function (game/engine/clear_then_tail_call_families.cpp).
for family, offset, callee in (('clears_0x28_then_tail_calls_0x027520e0', 0x28, 'pass_0x18_to_0x027286b0'),
                               ('clears_0x20_then_tail_calls_0x02757b10', 0x20, 'release_counted_0x18_0x02757b10'),
                               ('clears_0x20_then_tail_calls_0x02757c60', 0x20, 'release_counted_0x18_0x02757c60')):
    MATCHING_TEMPLATES[family] = {
        'header': f'// Clear the qword at +{offset:#x}, then tail call {callee} with the object.\n',
        'shared': (STDINT + f'\nstruct object {{\n    uint8_t unknown_0x00[{offset:#x}];\n    uint64_t field_{offset:#x};\n}};\n'
                   f'extern void {callee}(struct object *object);\n'),
        'single': (f'void {{symbol}}(struct object *object)\n{{{{\n    object->field_{offset:#x} = 0;\n'
                   f'    {callee}(object);\n}}}}\n'),
    }
MATCHING_TEMPLATES['passes_object_at_0x05962fd8_and_zero_to_0x01b74690'] = {
    'header': '// Tail call 0x01b74690 with the object the global 0x05962fd8 points at and 0.\n',
    'shared': (STDINT + '\nstruct global_object;\n// The members read the global directly, not through the global offset table.\n'
               'extern struct global_object *const global_object_0x05962fd8 __attribute__((visibility("hidden")));\n'
               'extern uint64_t call_0x01b74690(struct global_object *object, int32_t argument);\n'
               'enum { zero_argument = 0 };\n'),
    'single': 'uint64_t {symbol}(void)\n{{\n    return call_0x01b74690(global_object_0x05962fd8, zero_argument);\n}}\n',
}

MATCHING_TEMPLATES['contains_key_in_list_at_0x30'] = {
    'header': '// Key lookups: whether a node from +0x30 through each next pointer at +0x10 holds the key at +0x18.\n',
    'shared': (STDINT + '\nstruct keyed_node {\n    void *unknown_0x00;\n    struct keyed_node *previous;\n'
               '    struct keyed_node *next;\n    uint32_t key;\n};\n\n'
               'struct keyed_list {\n    uint8_t unknown_0x00[0x30];\n    const struct keyed_node *head;\n};\n'),
    'single': ('_Bool {symbol}(const struct keyed_list *list, uint32_t key)\n{{\n'
               '    for (const struct keyed_node *node = list->head; node; node = node->next)\n'
               '        if (node->key == key)\n            return 1;\n    return 0;\n}}\n'),
}


MATCHING_TEMPLATES['rekeys_entry_in_sorted_list_at_0x30'] = {
    'header': ('// Re-key in the same lists: when the new key is absent and the old one present, unlink the\n'
               '// first used node with the old key, clear its links, give it the new key and link it back in\n'
               '// before the first used node with a greater key (after the last when there is none).\n'
               '// Not byte-matched: the originals clear both links with one 16-byte store and test the node\n'
               '// again after it; this compiler emits two stores and drops the test.\n'),
    'shared': (STDINT + '\nstruct keyed_node {\n    void *unknown_0x00;\n    struct keyed_node *previous;\n'
               '    struct keyed_node *next;\n    uint32_t key;\n};\n\n'
               'struct keyed_list {\n    uint8_t unknown_0x00[0x30];\n    struct keyed_node *head;\n};\n\n'
               '#define unused_key 0xffffffffu\n'),
    'single': ('void {symbol}(struct keyed_list *list, uint32_t old_key, uint32_t new_key)\n{{\n'
               '    struct keyed_node *head = list->head;\n'
               '    _Bool has_old = 0, has_new = 0;\n'
               '    for (struct keyed_node *node = head; node; node = node->next) {{\n'
               '        if (node->key == old_key)\n            has_old = 1;\n'
               '        if (node->key == new_key)\n            has_new = 1;\n    }}\n'
               '    if (has_new || !has_old)\n        return;\n'
               '    struct keyed_node *node = head;\n'
               '    while (node && (node->key == unused_key || node->key != old_key))\n        node = node->next;\n'
               '    if (!node)\n        return;\n'
               '    if (node->previous)\n        node->previous->next = node->next;\n'
               '    if (node->next)\n        node->next->previous = node->previous;\n'
               '    node->next = 0;\n    node->previous = 0;\n'
               '    node->key = new_key;\n'
               '    struct keyed_node *previous = 0;\n'
               '    for (struct keyed_node *at = head; at; previous = at, at = at->next) {{\n'
               '        if (at->key != unused_key && at->key > new_key) {{\n'
               '            if (previous)\n                previous->next = node;\n'
               '            at->previous = node;\n            node->previous = previous;\n            node->next = at;\n'
               '            return;\n        }}\n'
               '        if (!at->next) {{\n            at->next = node;\n            node->previous = at;\n            return;\n        }}\n'
               '    }}\n}}\n'),
}


# Batch 29: more delegate calls (game/leaf/delegate_calls.cpp).
MATCHING_TEMPLATES['calls_delegate_with_qword_at_0x20'] = {
    'header': '// Delegate calls: when the delegate at +8 is bound, call it with the qword at +0x20.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t context',
                                   '    char unknown_0x0[0x8];\n    Delegate delegate;\n    uint64_t context;\n'),
    'single': ('extern "C" void {symbol}(const Record *record)\n{{\n'
               '    if (bound(record->delegate))\n'
               '        (record->delegate.object->*record->delegate.handler)(record->context);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_to_bound_delegate_at_8'] = {
    'header': '// Delegate calls: when the delegate at +8 is bound, tail-call it with the other arguments.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third', '    char unknown_0x0[0x8];\n    Delegate delegate;\n'),
    'single': ('extern "C" void {symbol}(const Record *record, uint64_t second, uint64_t third)\n{{\n'
               '    if (bound(record->delegate))\n'
               '        (record->delegate.object->*record->delegate.handler)(second, third);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_to_flagged_delegate_at_0x10'] = {
    'header': '// Delegate calls: when the flag 0x40 at +0xb is set, tail-call the delegate at +0x10 with the other arguments.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third',
                                   '    char unknown_0x0[0xb];\n    uint8_t flags;\n    char unknown_0xc[0x4];\n    Delegate delegate;\n')
              + '\nenum { record_call_flag = 0x40 };\n',
    'single': ('extern "C" void {symbol}(const Record *record, uint64_t second, uint64_t third)\n{{\n'
               '    if (record->flags & record_call_flag)\n'
               '        (record->delegate.object->*record->delegate.handler)(second, third);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_to_delegate_at_8'] = {
    'header': ('// Delegate calls: tail-call the delegate at +8 with the other arguments. The target is held in rcx, so the\n'
               '// handler takes at most two arguments besides its object.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third', '    char unknown_0x0[0x8];\n    Delegate delegate;\n', returns='uint64_t'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, uint64_t second, uint64_t third)\n{{\n'
               '    return (record->delegate.object->*record->delegate.handler)(second, third);\n}}\n'),
}
MATCHING_TEMPLATES['returns_delegate_at_0x18_with_dword_at_0x40_or_zero'] = {
    'header': ('// Delegate calls: when the delegate at +0x18 has a handler, return what it gives for the second argument and\n'
               '// the dword at +0x40; 0 without a handler.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t value, uint32_t context',
                                   '    char unknown_0x0[0x18];\n    Delegate delegate;\n    char unknown_0x30[0x10];\n    uint32_t context;\n',
                                   returns='uint64_t'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, uint64_t value)\n{{\n'
               '    if (!record->delegate.handler)\n        return 0;\n'
               '    return (record->delegate.object->*record->delegate.handler)(value, record->context);\n}}\n'),
}
MATCHING_TEMPLATES['calls_delegate_at_0x18_with_qword_at_0x40'] = {
    'header': '// Delegate calls: when the delegate at +0x18 has a handler, call it with the second argument and the qword at +0x40.\n',
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t value, uint64_t context',
                                   '    char unknown_0x0[0x18];\n    Delegate delegate;\n    char unknown_0x30[0x10];\n    uint64_t context;\n'),
    'single': ('extern "C" void {symbol}(const Record *record, uint64_t value)\n{{\n'
               '    if (record->delegate.handler)\n'
               '        (record->delegate.object->*record->delegate.handler)(value, record->context);\n}}\n'),
}
MATCHING_TEMPLATES['calls_delegate_at_0x18_with_dwords_at_0x40_and_0x44'] = {
    'header': ('// Delegate calls: when the delegate at +0x18 has a handler, call it with the second argument and the dwords\n'
               '// at +0x40 and +0x44.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t value, uint32_t first, uint32_t second',
                                   '    char unknown_0x0[0x18];\n    Delegate delegate;\n    char unknown_0x30[0x10];\n'
                                   '    uint32_t first;\n    uint32_t second;\n'),
    'single': ('extern "C" void {symbol}(const Record *record, uint64_t value)\n{{\n'
               '    if (record->delegate.handler)\n'
               '        (record->delegate.object->*record->delegate.handler)(value, record->first, record->second);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_bool_fourth_to_delegate_at_0x10'] = {
    'header': ('// Delegate calls: tail-call the delegate at +0x10 with the other arguments, the fourth a bool. The target is\n'
               '// held in r8, so the handler takes three arguments besides its object.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third, bool fourth', '    char unknown_0x0[0x10];\n    Delegate delegate;\n',
                                   returns='uint64_t'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, uint64_t second, uint64_t third, bool fourth)\n{{\n'
               '    return (record->delegate.object->*record->delegate.handler)(second, third, fourth);\n}}\n'),
}
MATCHING_TEMPLATES['forwards_three_arguments_to_delegate_at_0x10'] = {
    'header': ('// Delegate calls: tail-call the delegate at +0x10 with the other arguments. The target is held in r8, so the\n'
               '// handler takes three arguments besides its object.\n'),
    'suffix': '.cpp',
    'shared': delegate_call_shared('uint64_t second, uint64_t third, uint64_t fourth', '    char unknown_0x0[0x10];\n    Delegate delegate;\n',
                                   returns='uint64_t'),
    'single': ('extern "C" uint64_t {symbol}(const Record *record, uint64_t second, uint64_t third, uint64_t fourth)\n{{\n'
               '    return (record->delegate.object->*record->delegate.handler)(second, third, fourth);\n}}\n'),
}

# Batch 30: records, list sizes and guarded calls.

MATCHING_TEMPLATES['stores_pointer_flagged_count_and_last_index'] = {
    'header': '// Store a pointer, the third argument with bit 31 set and the fourth less one.\n',
    'shared': (STDINT + '\n#define CAPACITY_FLAG 0x80000000u\n\nstruct pointer_flagged_count {\n    void *pointer;\n'
               '    uint32_t flagged_capacity;\n    int32_t last_index;\n};\n'),
    'single': ('void {symbol}(struct pointer_flagged_count *record, void *pointer, uint32_t capacity, int32_t count)\n{{\n'
               '    record->pointer = pointer;\n    record->flagged_capacity = capacity | CAPACITY_FLAG;\n'
               '    record->last_index = count - 1;\n}}\n'),
}

MATCHING_TEMPLATES['forwards_to_member_at_0x20_or_returns_error'] = {
    'header': '// Tail-call the first slot of the object at +0x20, or return 0x80000004 without one.\n',
    'shared': (STDINT + '\n#define ERROR_NO_TARGET 0x80000004u\n\n'
               'typedef uint64_t (*forwarded_function)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\n'
               'struct forward_target {\n    const forwarded_function *virtual_table;\n};\n\n'
               'struct owner_of_forward_target {\n    uint8_t unknown_0x0[0x20];\n    struct forward_target *target;\n};\n'),
    'single': ('uint64_t {symbol}(struct owner_of_forward_target *owner, uint64_t second, uint64_t third, uint64_t fourth,\n'
               '    uint64_t fifth, uint64_t sixth)\n{{\n    struct forward_target *target = owner->target;\n'
               '    if (!target)\n        return ERROR_NO_TARGET;\n'
               '    return target->virtual_table[0](target, second, third, fourth, fifth, sixth);\n}}\n'),
}

MATCHING_TEMPLATES['forwards_dword_to_second_argument_slot_0x48'] = {
    'header': '// Tail-call slot 0x48 of the second argument with the 32-bit third, or return 0 without one.\n',
    'shared': (STDINT + '\nenum { dword_method_slot = 0x48 };\n\nstruct target;\n'
               'typedef uint64_t (*dword_method)(struct target *, uint32_t);\n\n'
               'struct target {\n    const dword_method *virtual_table;\n};\n'),
    'single': ('uint64_t {symbol}(void *self, struct target *target, uint32_t value)\n{{\n    (void)self;\n'
               '    if (!target)\n        return 0;\n'
               '    return target->virtual_table[dword_method_slot / sizeof(dword_method)](target, value);\n}}\n'),
}

MATCHING_TEMPLATES['resets_pending_state_unless_kept'] = {
    'header': '// Clear the field at 0x1c; unless kept, raise the flag at 8 and clear the field at 0x20.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\nstruct pending_state {\n    uint8_t unknown_0x0[0x8];\n'
               '    bool pending;\n    uint8_t unknown_0x9[0x13];\n    uint32_t first_value;\n    uint32_t second_value;\n};\n'),
    'single': ('void {symbol}(struct pending_state *state, bool keep)\n{{\n    state->first_value = 0;\n'
               '    if (!keep) {{\n        state->pending = true;\n        state->second_value = 0;\n    }}\n}}\n'),
}

MATCHING_TEMPLATES['masked_dword_through_pointer_at_0x10_or_fallback'] = {
    'header': '// The low 23 bits of the word the object at +0x10 points at, or the fallback at 0xc.\n',
    'shared': (STDINT + '\n#define LOW_23_BITS 0x7fffff\n\nstruct masked_word_source {\n    uint8_t unknown_0x0[0x100];\n'
               '    const uint32_t *word;\n};\n\nstruct masked_word_owner {\n    uint8_t unknown_0x0[0xc];\n'
               '    uint32_t fallback;\n    const struct masked_word_source *source;\n};\n'),
    'single': ('uint32_t {symbol}(const struct masked_word_owner *owner)\n{{\n    if (owner->source)\n'
               '        return *owner->source->word & LOW_23_BITS;\n    return owner->fallback;\n}}\n'),
}

LIST_SIZE_SHARED = (STDINT + '\n#define LIST_HEADER_BYTES 4\n#define BYTES_PER_ENTRY 8\n\n'
                    'struct {entry}_list {{\n    uint8_t unknown_0x0[0x10];\n    const {entry_type} *entries;\n    int32_t count;\n}};\n')
for family, entry, entry_type, index_parameter, index in (
        ('size_of_dword_list_at_0x10', 'dword', 'uint32_t', '', '0'),
        ('size_of_float_list_at_0x10', 'float', 'float', '', '0'),
        ('size_of_indexed_float_list_at_0x10', 'float', 'float', ', uint32_t index', 'index')):
    MATCHING_TEMPLATES[family] = {
        'header': '// 8 bytes per entry plus 4, or for one entry or none 0 when the tested entry is zero, else 4.\n',
        'shared': LIST_SIZE_SHARED.format(entry=entry, entry_type=entry_type),
        'single': (f'uint32_t {{symbol}}(const struct {entry}_list *list{index_parameter})\n{{{{\n'
                   '    if (list->count <= 1) {{\n'
                   f'        const {entry_type} *entries = list->entries;\n'
                   f'        return entries[{index}] == 0 ? 0 : LIST_HEADER_BYTES;\n    }}}}\n'
                   '    return list->count * BYTES_PER_ENTRY + LIST_HEADER_BYTES;\n}}\n'),
    }

MATCHING_TEMPLATES['size_from_member_at_0x28_slot_0x48'] = {
    'header': '// 8 without the object at +0x28; else its slot 0x48 with 0, plus 4 unless that is 0.\n',
    'shared': (STDINT + '\n#define SIZE_WITHOUT_OBJECT 8\n#define ANSWER_EXTRA_BYTES 4\nenum { size_slot = 0x48 };\n\n'
               'struct sized;\ntypedef uint32_t (*size_method)(struct sized *, uint32_t);\n\n'
               'struct sized {\n    const size_method *virtual_table;\n};\n\n'
               'struct owner_of_sized {\n    uint8_t unknown_0x0[0x28];\n    struct sized *sized;\n};\n'),
    'single': ('uint32_t {symbol}(const struct owner_of_sized *owner)\n{{\n    struct sized *sized = owner->sized;\n'
               '    if (!sized)\n        return SIZE_WITHOUT_OBJECT;\n'
               '    uint32_t size = sized->virtual_table[size_slot / sizeof(size_method)](sized, 0);\n'
               '    return size ? size + ANSWER_EXTRA_BYTES : 0;\n}}\n'),
}


# Batch 31: armed pair, state advance, size report, versioned reads and chained virtual calls.

MATCHING_TEMPLATES['marks_hit_when_armed_pair_matches'] = {
    'header': '// When armed and both keys match, mark the hit and return true.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\nstruct armed_pair {\n    uint8_t unknown_0x0[0x10];\n'
               '    int32_t second_key;\n    int32_t first_key;\n    bool hit;\n    uint8_t armed;\n};\n'),
    'single': ('bool {symbol}(struct armed_pair *pair, int32_t first_key, int32_t second_key)\n{{\n'
               '    if (pair->armed != 0 && pair->first_key == first_key && pair->second_key == second_key) {{\n'
               '        pair->hit = true;\n        return true;\n    }}\n    return false;\n}}\n'),
}

MATCHING_TEMPLATES['advances_state_unless_blocked'] = {
    'header': '// Blocked: the state becomes 8; else, with nothing pending at 0x28, the state counts up and is marked.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\n#define BLOCKED_STATE 8\n\nstruct advancing_state {\n'
               '    uint8_t unknown_0x0[0xc];\n    uint32_t state;\n    uint8_t unknown_0x10[0x8];\n    bool advanced;\n'
               '    uint8_t unknown_0x19[0xf];\n    void *pending;\n    uint8_t unknown_0x30[0x10];\n    uint8_t blocked;\n};\n'),
    'single': ('void {symbol}(struct advancing_state *state)\n{{\n    if (state->blocked != 0) {{\n'
               '        state->state = BLOCKED_STATE;\n        return;\n    }}\n    if (!state->pending) {{\n'
               '        state->state++;\n        state->advanced = true;\n    }}\n}}\n'),
}

MATCHING_TEMPLATES['reports_size_or_clears_dword_output'] = {
    'header': '// No output: report its size (4) and return true. Kind 1 with room: clear the output dword. Else false.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\n#define DWORD_OUTPUT_SIZE 4\nenum { dword_output_kind = 1 };\n'),
    'single': ('bool {symbol}(void *self, const void *key, int32_t kind, uint32_t *output, uint64_t *size)\n{{\n'
               '    (void)self;\n    (void)key;\n    if (output) {{\n        if (kind != dword_output_kind)\n            return false;\n'
               '        if (*size < DWORD_OUTPUT_SIZE)\n            return false;\n        *output = 0;\n        return false;\n    }}\n'
               '    *size = DWORD_OUTPUT_SIZE;\n    return true;\n}}\n'),
}

VERSIONED_SHARED = (STDINT + '\nenum { layout_version_3 = 3 };\n\nstruct layout_version {\n    uint32_t version;\n};\n\n'
                    'struct versioned_context {\n    uint8_t unknown_0x0[0x88];\n    const struct layout_version *layout;\n};\n')

MATCHING_TEMPLATES['versioned_qword_at_0x70_or_0xb8'] = {
    'header': ('// The qword of the data at +0x10 in its version 3 layout (0xb8) or its earlier one (0x70).\n'
               '// The owner holds the data pointer as either layout (a union): it is read in the layout of the\n'
               '// version, after the version test.\n'),
    'shared': (VERSIONED_SHARED + '\nstruct data_before_version_3 {\n    uint8_t unknown_0x0[0x70];\n    uint64_t value;\n};\n\n'
               'struct data_from_version_3 {\n    uint8_t unknown_0x0[0xb8];\n    uint64_t value;\n};\n\n'
               'struct versioned_data_owner {\n    uint8_t unknown_0x0[0x8];\n    const struct versioned_context *context;\n'
               '    union {\n        const struct data_before_version_3 *data_before_version_3;\n'
               '        const struct data_from_version_3 *data_from_version_3;\n    };\n};\n'),
    'single': ('uint64_t {symbol}(const struct versioned_data_owner *owner)\n{{\n'
               '    if (owner->context->layout->version >= layout_version_3)\n'
               '        return owner->data_from_version_3->value;\n    return owner->data_before_version_3->value;\n}}\n'),
}

MATCHING_TEMPLATES['versioned_qword_from_pair_at_0x10'] = {
    'header': '// 0 without the pair at +0x10; else its second qword from version 3 on, its first before.\n',
    'shared': (VERSIONED_SHARED + '\nstruct versioned_pair {\n    uint64_t before_version_3;\n    uint64_t from_version_3;\n};\n\n'
               'struct versioned_pair_owner {\n    uint8_t unknown_0x0[0x8];\n    const struct versioned_context *context;\n'
               '    const struct versioned_pair *pair;\n};\n'),
    'single': ('uint64_t {symbol}(const struct versioned_pair_owner *owner)\n{{\n'
               '    const struct versioned_pair *pair = owner->pair;\n    if (!pair)\n        return 0;\n'
               '    if (owner->context->layout->version >= layout_version_3)\n        return pair->from_version_3;\n'
               '    return pair->before_version_3;\n}}\n'),
}

CHAINED_SHARED = (STDINT + '\nstruct inner;\ntypedef uint64_t (*inner_method)(struct inner *inner, uint64_t argument);\n\n'
                  'struct inner {\n    const inner_method *virtual_table;\n};\n\n'
                  'struct outer;\ntypedef struct inner *(*outer_method)(struct outer *outer);\n\n'
                  'struct outer {\n    const outer_method *virtual_table;\n};\n\nenum { inner_slot = 0x38 };\n')

MATCHING_TEMPLATES['tail_calls_far_slot_of_what_0x38_returns'] = {
    'header': '// Ask the object (slot 0x38) for an inner object, then tail-call the inner object\'s slot K with the argument.\n',
    'shared': CHAINED_SHARED,
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint64_t {symbol}(struct outer *outer, uint64_t argument)\n{{\n'
                  '    struct inner *inner = outer->virtual_table[inner_slot / sizeof(outer_method)](outer);\n'
                  '    return inner->virtual_table[slot_{name} / sizeof(inner_method)](inner, argument);\n}}\n'),
}
TEMPLATES['tail_calls_far_slot_of_what_0x38_returns'] = {
    'header': ('// Chained virtual calls: every member of the tail_calls_far_slot_of_what_0x38_returns family\n'
               '// (symbols/families.csv) asks its object (slot 0x38, no other argument) for an inner object and\n'
               '// tail-calls slot K (a 32-bit offset) of that object with its second argument. One replacement per K.\n'),
    'shared': ('#include "virtual_call.h"\n\nnamespace {\nconstexpr std::size_t inner_slot = 0x38;\n'
               'using InnerQuery = void *(*)(void *object);\nusing InnerMethod = uint64_t (*)(void *inner, uint64_t argument);\n}\n'),
    'per_value': ('constexpr std::size_t slot_{name} = {value};\nextern "C" uint64_t {symbol}(void *object, uint64_t argument)\n{{\n'
                  '    void *inner = virtual_function<inner_slot, InnerQuery>(object)(object);\n'
                  '    return virtual_function<slot_{name}, InnerMethod>(inner)(inner, argument);\n}}\n'),
}

MATCHING_TEMPLATES['passes_zero_to_0x88_of_what_0x38_returns'] = {
    'header': '// Ask the object (slot 0x38) for an inner object, then tail-call the inner object\'s slot 0x88 with 0.\n',
    'shared': CHAINED_SHARED + '\nenum { call_slot = 0x88 };\n',
    'single': ('uint64_t {symbol}(struct outer *outer)\n{{\n'
               '    struct inner *inner = outer->virtual_table[inner_slot / sizeof(outer_method)](outer);\n'
               '    return inner->virtual_table[call_slot / sizeof(inner_method)](inner, 0);\n}}\n'),
}


# Batch 32: small records, flags and indexed pairs.

def _batch_32_template(header, shared, single, booleans=False):
    return {'header': header + '\n', 'shared': ('#include <stdbool.h>\n' if booleans else '') + STDINT + shared,
            'single': single}


MATCHING_TEMPLATES['sizes_list_at_0x18_counting_calls'] = _batch_32_template(
    '// Count the call, then give the list size: 8 bytes per entry plus 4.',
    '\n#define LIST_HEADER_BYTES 4u\n#define BYTES_PER_ENTRY 8u\n\nstruct counted_list {\n    uint8_t unknown_0x0[0x18];\n'
    '    int32_t count;\n};\n',
    'uint32_t {symbol}(const struct counted_list *list, uint32_t *calls)\n{{\n    ++*calls;\n'
    '    return list->count * BYTES_PER_ENTRY + LIST_HEADER_BYTES;\n}}\n')

MATCHING_TEMPLATES['stores_two_words_and_dword_returning_true'] = _batch_32_template(
    '// Store two 16-bit values and a 32-bit value, the 32-bit one first; report success.',
    '\nstruct two_words_and_dword {\n    uint8_t unknown_0x0[0x8];\n    uint16_t first;\n    uint16_t second;\n'
    '    uint32_t third;\n};\n',
    'bool {symbol}(struct two_words_and_dword *record, uint16_t first, uint16_t second, uint32_t third)\n{{\n'
    '    record->third = third;\n    record->first = first;\n    record->second = second;\n    return true;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['stores_minus_two_at_0x10_returning_zero'] = _batch_32_template(
    '// Store -2 in the field at 0x10 and return 0.',
    '\n#define STORED_VALUE (-2)\n\nstruct minus_two_record {\n    uint8_t unknown_0x0[0x10];\n    int32_t value;\n};\n',
    'int32_t {symbol}(struct minus_two_record *record)\n{{\n    record->value = STORED_VALUE;\n    return 0;\n}}\n')

MATCHING_TEMPLATES['next_31_bit_value_after_dword_at_0xc'] = _batch_32_template(
    '// The field at 0xc plus one, kept to its low 31 bits.',
    '\n#define LOW_31_BITS 0x7fffffffu\n\nstruct value_at_0xc {\n    uint8_t unknown_0x0[0xc];\n    uint32_t value;\n};\n',
    'uint32_t {symbol}(const struct value_at_0xc *record)\n{{\n    return (record->value + 1) & LOW_31_BITS;\n}}\n')

MATCHING_TEMPLATES['qword_at_0x98_above_one'] = _batch_32_template(
    '// Whether the 64-bit field at 0x98 is above 1.',
    '\nstruct qword_at_0x98 {\n    uint8_t unknown_0x0[0x98];\n    uint64_t value;\n};\n',
    'bool {symbol}(const struct qword_at_0x98 *record)\n{{\n    return record->value > 1;\n}}\n', booleans=True)

MATCHING_TEMPLATES['low_31_bits_of_dword_at_8'] = _batch_32_template(
    '// The field at 8 without its top bit.',
    '\n#define LOW_31_BITS 0x7fffffffu\n\nstruct dword_at_8 {\n    uint8_t unknown_0x0[0x8];\n    uint32_t value;\n};\n',
    'uint32_t {symbol}(const struct dword_at_8 *record)\n{{\n    return record->value & LOW_31_BITS;\n}}\n')

MATCHING_TEMPLATES['qwords_at_0x18_and_0x30_differ'] = _batch_32_template(
    '// Whether the 64-bit fields at 0x18 and 0x30 differ.',
    '\nstruct two_qwords {\n    uint8_t unknown_0x0[0x18];\n    uint64_t first;\n    uint8_t unknown_0x20[0x10];\n'
    '    uint64_t second;\n};\n',
    'bool {symbol}(const struct two_qwords *record)\n{{\n    return record->first != record->second;\n}}\n', booleans=True)

MATCHING_TEMPLATES['is_zero_or_power_of_two'] = _batch_32_template(
    '// 1 when the value has at most one bit set (clearing its lowest set bit leaves nothing).',
    '\n',
    'int {symbol}(uint32_t value)\n{{\n    return (value & (value - 1)) == 0;\n}}\n')

MATCHING_TEMPLATES['stores_qwords_at_8_and_0x10_returning_true'] = _batch_32_template(
    '// Store two 64-bit values at 8 and 0x10; report success.',
    '\nstruct two_stored_qwords {\n    uint8_t unknown_0x0[0x8];\n    uint64_t first;\n    uint64_t second;\n};\n',
    'bool {symbol}(struct two_stored_qwords *record, uint64_t first, uint64_t second)\n{{\n'
    '    record->first = first;\n    record->second = second;\n    return true;\n}}\n', booleans=True)

MATCHING_TEMPLATES['clears_qword_and_dword_outputs'] = _batch_32_template(
    '// Clear a 64-bit and a 32-bit output.',
    '\n',
    'void {symbol}(const void *self, uint64_t *first, uint32_t *second)\n{{\n    (void)self;\n'
    '    *first = 0;\n    *second = 0;\n}}\n')

MATCHING_TEMPLATES['stores_two_at_8_and_clears_first_returning_self'] = _batch_32_template(
    '// Store 2 in the field at 8 and 0 in the first; return the record.',
    '\n#define STORED_AT_8 2\n\nstruct two_and_zero {\n    uint32_t first;\n    uint8_t unknown_0x4[0x4];\n'
    '    uint32_t at_8;\n};\n',
    'struct two_and_zero *{symbol}(struct two_and_zero *record)\n{{\n    record->at_8 = STORED_AT_8;\n'
    '    record->first = 0;\n    return record;\n}}\n')

MATCHING_TEMPLATES['clears_dword_at_0x28_and_qword_at_0x30'] = _batch_32_template(
    '// Clear the 32-bit field at 0x28 and the 64-bit field at 0x30.',
    '\nstruct dword_and_qword {\n    uint8_t unknown_0x0[0x28];\n    uint32_t dword;\n    uint8_t unknown_0x2c[0x4];\n'
    '    uint64_t qword;\n};\n',
    'void {symbol}(struct dword_and_qword *record)\n{{\n    record->dword = 0;\n    record->qword = 0;\n}}\n')

MATCHING_TEMPLATES['copies_qword_0x38_of_pointer_at_0x50_to_0xb8'] = _batch_32_template(
    '// Copy the 64-bit field at 0x38 of the object at 0x50 into the field at 0xb8.',
    '\nstruct copy_source {\n    uint8_t unknown_0x0[0x38];\n    uint64_t value;\n};\n\nstruct copy_owner {\n'
    '    uint8_t unknown_0x0[0x50];\n    const struct copy_source *source;\n    uint8_t unknown_0x58[0x60];\n'
    '    uint64_t value;\n};\n',
    'void {symbol}(struct copy_owner *owner)\n{{\n    owner->value = owner->source->value;\n}}\n')

INDEXED_PAIR_SHARED = ('\nstruct qword_pair {\n    uint64_t first;\n    uint64_t second;\n};\n\n'
                       'struct array_of_pairs {\n    struct qword_pair *pairs;\n};\n')
MATCHING_TEMPLATES['second_qword_of_signed_indexed_pair'] = _batch_32_template(
    '// The second half of the pair at a signed index.',
    INDEXED_PAIR_SHARED,
    'uint64_t {symbol}(const struct array_of_pairs *array, int32_t index)\n{{\n    return array->pairs[index].second;\n}}\n')
MATCHING_TEMPLATES['sets_second_qword_of_signed_indexed_pair'] = _batch_32_template(
    '// Set the second half of the pair at a signed index.',
    INDEXED_PAIR_SHARED,
    'void {symbol}(struct array_of_pairs *array, int32_t index, uint64_t value)\n{{\n'
    '    array->pairs[index].second = value;\n}}\n')

MATCHING_TEMPLATES['advances_state_when_nothing_pending'] = _batch_32_template(
    '// With nothing pending at 0x28, count the state up and mark it.',
    '\nstruct pending_advance {\n    uint8_t unknown_0x0[0xc];\n    uint32_t state;\n    uint8_t unknown_0x10[0x8];\n'
    '    bool advanced;\n    uint8_t unknown_0x19[0xf];\n    void *pending;\n};\n',
    'void {symbol}(struct pending_advance *state)\n{{\n    if (!state->pending) {{\n        state->state++;\n'
    '        state->advanced = true;\n    }}\n}}\n', booleans=True)

MATCHING_TEMPLATES['copies_entry_in_dword_array_at_0x18'] = _batch_32_template(
    '// With an array at 0x18, copy one 32-bit entry over another.',
    '\nstruct owner_of_dword_array {\n    uint8_t unknown_0x0[0x18];\n    uint32_t *entries;\n};\n',
    'void {symbol}(struct owner_of_dword_array *owner, uint32_t to, uint32_t from)\n{{\n'
    '    uint32_t *entries = owner->entries;\n    if (entries)\n        entries[to] = entries[from];\n}}\n')

MATCHING_TEMPLATES['dword_pairs_equal'] = _batch_32_template(
    '// Whether two pairs of 32-bit values are equal.',
    '\nstruct dword_pair {\n    int32_t first;\n    int32_t second;\n};\n',
    'bool {symbol}(const struct dword_pair *left, const struct dword_pair *right)\n{{\n'
    '    return left->first == right->first && left->second == right->second;\n}}\n', booleans=True)


# Batch 33: guarded member calls, nullable reads, a range length and a kind test.

MEMBER_OR_MINUS_ONE_SHARED = (STDINT + '\n#define NO_MEMBER 0xffffffffu\n\nstruct member;\n'
                              'typedef uint32_t (*member_method)(struct member *member);\n\n'
                              'struct member {{\n    const member_method *virtual_table;\n}};\n\n'
                              'struct owner_of_member {{\n    uint8_t unknown_0x0[{offset}];\n    struct member *member;\n}};\n')
MEMBER_OR_MINUS_ONE_BODY = ('    struct member *member = owner->member;\n    if (!member)\n        return NO_MEMBER;\n'
                            '    return member->virtual_table[{slot} / sizeof(member_method)](member);\n}}\n')
for family, offset in (('forwards_to_member_at_0x90_slot_0x18_or_minus_one', '0x90'),
                       ('forwards_to_member_at_0x18_slot_0x18_or_minus_one', '0x18')):
    MATCHING_TEMPLATES[family] = {
        'header': f'// Tail-call slot 0x18 of the object at +{offset} with it alone, or return -1 without one.\n',
        'shared': (MEMBER_OR_MINUS_ONE_SHARED.format(offset=offset).replace('{{', '{').replace('}}', '}')
                   + '\nenum { member_slot = 0x18 };\n'),
        'single': ('uint32_t {symbol}(const struct owner_of_member *owner)\n{{\n'
                   + MEMBER_OR_MINUS_ONE_BODY.replace('{slot}', 'member_slot')),
    }
MATCHING_TEMPLATES['forwards_to_member_at_0x10_slot_or_minus_one'] = {
    'header': '// Tail-call slot K of the object at +0x10 with it alone, or return -1 without one.\n',
    'shared': MEMBER_OR_MINUS_ONE_SHARED.format(offset='0x10').replace('{{', '{').replace('}}', '}'),
    'per_value': ('enum {{ slot_{name} = {value} }};\nuint32_t {symbol}(const struct owner_of_member *owner)\n{{\n'
                  + MEMBER_OR_MINUS_ONE_BODY.replace('{slot}', 'slot_{name}')),
}
TEMPLATES['forwards_to_member_at_0x10_slot_or_minus_one'] = {
    'header': ('// Guarded member calls: every member of the forwards_to_member_at_0x10_slot_or_minus_one family\n'
               '// (symbols/families.csv) tail-calls slot K of the object at +0x10 with that object alone, and\n'
               '// returns 0xffffffff (-1) when there is none. One replacement per K.\n'),
    'shared': ('#include "virtual_call.h"\n\nnamespace {\nconstexpr uint32_t no_member = 0xffffffffu;\n'
               'constexpr std::size_t member_offset = 0x10;\nusing MemberMethod = uint32_t (*)(void *member);\n}\n'),
    'per_value': ('constexpr std::size_t slot_{name} = {value};\nextern "C" uint32_t {symbol}(const void *owner)\n{{\n'
                  '    void *member = member_at<member_offset>(owner);\n    if (!member)\n        return no_member;\n'
                  '    return virtual_function<slot_{name}, MemberMethod>(member)(member);\n}}\n'),
}

MATCHING_TEMPLATES['qword_through_pointer_at_0x18_of_nullable_object'] = {
    'header': '// 0 without the object or its pointer at +0x18; else the qword that pointer points at.\n',
    'shared': STDINT + '\nstruct qword_holder {\n    uint8_t unknown_0x0[0x18];\n    const uint64_t *value;\n};\n',
    'single': ('uint64_t {symbol}(const struct qword_holder *holder)\n{{\n    if (!holder || !holder->value)\n'
               '        return 0;\n    return *holder->value;\n}}\n'),
}

MATCHING_TEMPLATES['signed_word_through_pointer_at_0x18_or_minus_one'] = {
    'header': '// -1 without the object or its pointer at +0x18; else the signed 16-bit value at 8 of what it points at.\n',
    'shared': (STDINT + '\nstruct signed_word_record {\n    uint8_t unknown_0x0[0x8];\n    int16_t value;\n};\n\n'
               'struct signed_word_holder {\n    uint8_t unknown_0x0[0x18];\n    const struct signed_word_record *record;\n};\n'),
    'single': ('int32_t {symbol}(const struct signed_word_holder *holder)\n{{\n    if (holder && holder->record)\n'
               '        return holder->record->value;\n    return -1;\n}}\n'),
}

MATCHING_TEMPLATES['range_length_at_0x10_with_low_bit_or_zero'] = {
    'header': '// 0 for an empty range; else its length in bytes with bit 0 set.\n',
    'shared': (STDINT + '\n#define LENGTH_MARK 1\n\nstruct byte_range {\n    uint8_t unknown_0x0[0x10];\n    const uint8_t *begin;\n'
               '    const uint8_t *end;\n};\n'),
    'single': ('uint64_t {symbol}(const struct byte_range *range)\n{{\n    if (range->begin == range->end)\n        return 0;\n'
               '    return (uint64_t)(range->end - range->begin) | LENGTH_MARK;\n}}\n'),
}

MATCHING_TEMPLATES['chained_qword_below_limit_at_0x58'] = {
    'header': '// Whether the value three pointers away is below the limit at 0x58.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\nstruct chain_end {\n    uint8_t unknown_0x0[0x18];\n    uint64_t value;\n};\n\n'
               'struct chain_middle {\n    uint8_t unknown_0x0[0x10];\n    const struct chain_end *end;\n};\n\n'
               'struct chain_start {\n    const struct chain_middle *middle;\n};\n\n'
               'struct limited_chain {\n    uint8_t unknown_0x0[0x10];\n    const struct chain_start *start;\n'
               '    uint8_t unknown_0x18[0x40];\n    uint64_t limit;\n};\n'),
    'single': ('bool {symbol}(const struct limited_chain *chain)\n{{\n'
               '    return chain->start->middle->end->value < chain->limit;\n}}\n'),
}

MATCHING_TEMPLATES['kind_at_0x34_outside_0_2_4'] = {
    'header': '// False for kinds 0, 2 and 4; true for every other kind.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\n#define EXCLUDED_KINDS 0x15u /* kinds 0, 2 and 4 */\n'
               '#define LAST_EXCLUDED_KIND 4u\n\nstruct kind_record {\n    uint8_t unknown_0x0[0x34];\n    uint32_t kind;\n};\n'),
    'single': ('bool {symbol}(const struct kind_record *record)\n{{\n    uint32_t kind = record->kind;\n'
               '    if (kind <= LAST_EXCLUDED_KIND && ((EXCLUDED_KINDS >> kind) & 1))\n        return false;\n    return true;\n}}\n'),
}

MATCHING_TEMPLATES['forwards_to_member_at_8_slot_0x10_if_present'] = {
    'header': '// Tail-call slot 0x10 of the object at +8 with the other arguments, if there is one.\n',
    'shared': (STDINT + '\ntypedef void (*forwarded_method)(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);\n\n'
               'struct forward_member {\n    const forwarded_method *virtual_table;\n};\n\n'
               'struct owner_of_forward_member {\n    uint8_t unknown_0x0[0x8];\n    struct forward_member *member;\n};\n\n'
               'enum { forwarded_slot = 0x10 };\n'),
    'single': ('void {symbol}(struct owner_of_forward_member *owner, uint64_t second, uint64_t third, uint64_t fourth,\n'
               '    uint64_t fifth, uint64_t sixth)\n{{\n    struct forward_member *member = owner->member;\n    if (member)\n'
               '        member->virtual_table[forwarded_slot / sizeof(forwarded_method)](member, second, third, fourth, fifth, sixth);\n}}\n'),
}

# Batch 34: field clears and stores, nullable reads, a bit test, a range count and guarded calls.

MATCHING_TEMPLATES['clears_fields_at_0_8_0x10_and_0x18'] = {
    'header': '// Clear the qwords at 0 and 0x10 and the dwords at 8 and 0x18.\n',
    'shared': (STDINT + '\nstruct four_cleared_fields {\n    uint64_t first;\n    uint32_t second;\n    uint32_t unknown_0xc;\n'
               '    uint64_t third;\n    uint32_t fourth;\n};\n'),
    'single': ('void {symbol}(struct four_cleared_fields *fields)\n{{\n    fields->first = 0;\n    fields->second = 0;\n'
               '    fields->third = 0;\n    fields->fourth = 0;\n}}\n'),
}

MATCHING_TEMPLATES['forwards_part_at_8_to_slot_0x20_of_object_at_0x38_of_second'] = {
    'header': '// Tail-call slot 0x20 of the second argument\'s object at +0x38 with that object and the part 8 bytes into the first.\n',
    'shared': (STDINT + '\nstruct part_handler;\ntypedef uint64_t (*part_method)(struct part_handler *handler, void *part);\n\n'
               'struct part_handler {\n    const part_method *virtual_table;\n};\n\n'
               'struct handler_source {\n    uint8_t unknown_0x0[0x38];\n    struct part_handler *handler;\n};\n\n'
               'struct part_owner {\n    uint8_t unknown_0x0[0x8];\n    uint64_t part; /* only its address is used */\n};\n\n'
               'enum { part_slot = 0x20 };\n'),
    'single': ('uint64_t {symbol}(struct part_owner *owner, const struct handler_source *source)\n{{\n'
               '    void *part = &owner->part;\n    struct part_handler *handler = source->handler;\n'
               '    return handler->virtual_table[part_slot / sizeof(part_method)](handler, part);\n}}\n'),
}

MATCHING_TEMPLATES['tests_bit_in_dword_array_at_0x58'] = {
    'header': '// Bit INDEX of the bit array the pointer at 0x58 points at (32 bits a dword).\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\n#define BITS_PER_WORD 32u\n#define WORD_INDEX_SHIFT 5\n\n'
               'struct bit_array_holder {\n    uint8_t unknown_0x0[0x58];\n    const uint32_t *words;\n};\n'),
    'single': ('bool {symbol}(const struct bit_array_holder *holder, uint32_t index)\n{{\n'
               '    return (holder->words[index >> WORD_INDEX_SHIFT] >> (index % BITS_PER_WORD)) & 1;\n}}\n'),
}

MATCHING_TEMPLATES['difference_of_qwords_at_0xd0_and_0xc8_through_pointer_at_8'] = {
    'header': '// The qword at 0xd0 minus the one at 0xc8 of what the pointer at 8 points at.\n',
    'shared': (STDINT + '\nstruct qword_pair_record {\n    uint8_t unknown_0x0[0xc8];\n    uint64_t start;\n    uint64_t end;\n};\n\n'
               'struct qword_pair_holder {\n    uint8_t unknown_0x0[0x8];\n    const struct qword_pair_record *record;\n};\n'),
    'single': ('uint64_t {symbol}(const struct qword_pair_holder *holder)\n{{\n'
               '    return holder->record->end - holder->record->start;\n}}\n'),
}

MATCHING_TEMPLATES['dword_through_pointer_at_8_or_zero'] = {
    'header': '// The dword the pointer at 8 points at, or 0 without one.\n',
    'shared': STDINT + '\nstruct dword_pointer_holder {\n    uint8_t unknown_0x0[0x8];\n    const uint32_t *value;\n};\n',
    'single': ('uint32_t {symbol}(const struct dword_pointer_holder *holder)\n{{\n    if (holder->value)\n'
               '        return *holder->value;\n    return 0;\n}}\n'),
}

MATCHING_TEMPLATES['missing_or_zero_dword_through_pointer_at_8'] = {
    'header': '// True without a pointer at 8 or when the dword it points at is 0.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT
               + '\nstruct dword_pointer_holder {\n    uint8_t unknown_0x0[0x8];\n    const uint32_t *value;\n};\n'),
    'single': ('bool {symbol}(const struct dword_pointer_holder *holder)\n{{\n'
               '    return !holder->value || *holder->value == 0;\n}}\n'),
}

MATCHING_TEMPLATES['qword_at_8_or_0x10_nonzero'] = {
    'header': '// Whether the qword at 8 or the one at 0x10 is not zero.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT
               + '\nstruct two_qwords_at_8 {\n    uint8_t unknown_0x0[0x8];\n    uint64_t first;\n    uint64_t second;\n};\n'),
    'single': ('bool {symbol}(const struct two_qwords_at_8 *pair)\n{{\n'
               '    return pair->first != 0 || pair->second != 0;\n}}\n'),
}

MATCHING_TEMPLATES['qword_count_of_range_at_0x10'] = {
    'header': '// The number of qwords between the begin pointer at 0x10 and the end pointer at 0x18.\n',
    'shared': (STDINT + '\nstruct qword_range {\n    uint8_t unknown_0x0[0x10];\n    const uint64_t *begin;\n'
               '    const uint64_t *end;\n};\n'),
    'single': ('uint64_t {symbol}(const struct qword_range *range)\n{{\n'
               '    return (uint64_t)((const uint8_t *)range->end - (const uint8_t *)range->begin) / sizeof(uint64_t);\n}}\n'),
}

MATCHING_TEMPLATES['calls_own_slot_0xb0_returning_true'] = {
    'header': '// Call slot 0xb0 of the object\'s own table with the object, then return true.\n',
    'shared': ('#include <stdbool.h>\n' + STDINT + '\nstruct self_called;\ntypedef void (*self_method)(struct self_called *object);\n\n'
               'struct self_called {\n    const self_method *virtual_table;\n};\n\nenum { called_slot = 0xb0 };\n'),
    'single': ('bool {symbol}(struct self_called *object)\n{{\n'
               '    object->virtual_table[called_slot / sizeof(self_method)](object);\n    return true;\n}}\n'),
}

MATCHING_TEMPLATES['stores_two_qwords_at_0_and_8'] = {
    'header': '// Store the second argument at 0 and the third at 8.\n',
    'shared': STDINT + '\nstruct qword_pair {\n    uint64_t first;\n    uint64_t second;\n};\n',
    'single': ('void {symbol}(struct qword_pair *pair, uint64_t first, uint64_t second)\n{{\n'
               '    pair->first = first;\n    pair->second = second;\n}}\n'),
}

MATCHING_TEMPLATES['qword_at_0x460_through_pointer_at_8'] = {
    'header': '// The qword at 0x460 of what the pointer at 8 points at.\n',
    'shared': (STDINT + '\nstruct far_qword_record {\n    uint8_t unknown_0x0[0x460];\n    uint64_t value;\n};\n\n'
               'struct far_qword_holder {\n    uint8_t unknown_0x0[0x8];\n    const struct far_qword_record *record;\n};\n'),
    'single': ('uint64_t {symbol}(const struct far_qword_holder *holder)\n{{\n    return holder->record->value;\n}}\n'),
}

MATCHING_TEMPLATES['stores_qword_at_0_and_clears_qword_at_8'] = {
    'header': '// Store the second argument at 0 and clear the qword at 8.\n',
    'shared': STDINT + '\nstruct qword_pair {\n    uint64_t first;\n    uint64_t second;\n};\n',
    'single': ('void {symbol}(struct qword_pair *pair, uint64_t first)\n{{\n'
               '    pair->first = first;\n    pair->second = 0;\n}}\n'),
}

MATCHING_TEMPLATES['clears_bytes_at_0_and_1_and_qword_at_8'] = {
    'header': '// Clear the bytes at 0 and 1 and the qword at 8.\n',
    'shared': (STDINT + '\nstruct two_bytes_and_qword {\n    uint8_t first;\n    uint8_t second;\n    uint8_t unknown_0x2[0x6];\n'
               '    uint64_t value;\n};\n'),
    'single': ('void {symbol}(struct two_bytes_and_qword *fields)\n{{\n    fields->first = 0;\n    fields->second = 0;\n'
               '    fields->value = 0;\n}}\n'),
}

for family, bit in (('sets_bit_1_of_dword_from_flag', '1'), ('sets_bit_0_of_dword_from_flag', '0')):
    MATCHING_TEMPLATES[family] = {
        'header': f'// Set bit {bit} of the dword to the flag, keeping the other bits.\n',
        'shared': ('#include <stdbool.h>\n' + STDINT + f'\n#define FLAG_BIT {bit}\n'),
        'single': ('void {symbol}(uint32_t *bits, bool flag)\n{{\n'
                   '    *bits = (*bits & ~(1u << FLAG_BIT)) | ((uint32_t)flag << FLAG_BIT);\n}}\n'),
    }

MATCHING_TEMPLATES['advances_qword_pointer_at_0x18_returning_self'] = {
    'header': '// Move the pointer at 0x18 on by one qword and return the object.\n',
    'shared': STDINT + '\nstruct qword_cursor {\n    uint8_t unknown_0x0[0x18];\n    uint64_t *position;\n};\n',
    'single': ('struct qword_cursor *{symbol}(struct qword_cursor *cursor)\n{{\n    ++cursor->position;\n    return cursor;\n}}\n'),
}

MATCHING_TEMPLATES['qword_through_pointer_at_8_or_zero'] = {
    'header': '// The qword the pointer at 8 points at, or 0 without one.\n',
    'shared': STDINT + '\nstruct qword_pointer_holder {\n    uint8_t unknown_0x0[0x8];\n    const uint64_t *value;\n};\n',
    'single': ('uint64_t {symbol}(const struct qword_pointer_holder *holder)\n{{\n'
               '    const uint64_t *value = holder->value;\n    return value ? *value : 0;\n}}\n'),
}

MATCHING_TEMPLATES['copies_qword_through_pointer_at_0x18_of_second_to_0x10'] = {
    'header': '// Store the qword the second argument\'s pointer at 0x18 points at, at 0x10; return the object.\n',
    'shared': (STDINT + '\nstruct copied_qword_source {\n    uint8_t unknown_0x0[0x18];\n    const uint64_t *value;\n};\n\n'
               'struct copied_qword_target {\n    uint8_t unknown_0x0[0x10];\n    uint64_t value;\n};\n'),
    'single': ('struct copied_qword_target *{symbol}(struct copied_qword_target *target,\n'
               '    const struct copied_qword_source *source)\n{{\n    target->value = *source->value;\n    return target;\n}}\n'),
}

MATCHING_TEMPLATES['calls_slot_0x48_of_object_at_0_if_present'] = {
    'header': '// Tail-call slot 0x48 of the object the pointer at 0 points at with it alone, if there is one.\n',
    'shared': (STDINT + '\nstruct held_object;\ntypedef void (*held_method)(struct held_object *object);\n\n'
               'struct held_object {\n    const held_method *virtual_table;\n};\n\n'
               'struct object_holder {\n    struct held_object *object;\n};\n\nenum { held_slot = 0x48 };\n'),
    'single': ('void {symbol}(struct object_holder *holder)\n{{\n    if (holder->object)\n'
               '        holder->object->virtual_table[held_slot / sizeof(held_method)](holder->object);\n}}\n'),
}

MATCHING_TEMPLATES['claims_empty_pointer_slot'] = {
    'header': '// Store the pointer when the slot is empty and return true; else return false.\n',
    'shared': '#include <stdbool.h>\n\nstruct pointer_slot {\n    void *pointer;\n};\n',
    'single': ('bool {symbol}(struct pointer_slot *slot, void *pointer)\n{{\n    if (slot->pointer)\n        return false;\n'
               '    slot->pointer = pointer;\n    return true;\n}}\n'),
}

# Batch 35: indexed and nullable reads, vector copies, field copies and stores, and small tests.

MATCHING_TEMPLATES['first_qword_of_signed_indexed_pair'] = _batch_32_template(
    '// The first half of the pair at a signed index.',
    INDEXED_PAIR_SHARED,
    'uint64_t {symbol}(const struct array_of_pairs *array, int32_t index)\n{{\n    return array->pairs[index].first;\n}}\n')

VECTOR4_SHARED = '\n#define VECTOR4_BYTES 16\ntypedef float vector4 __attribute__((vector_size(VECTOR4_BYTES)));\n'

MATCHING_TEMPLATES['returns_vector_at_0x10'] = _batch_32_template(
    '// The vector at 0x10.',
    VECTOR4_SHARED + '\nstruct vector_at_0x10 {\n    uint8_t unknown_0x0[0x10];\n    vector4 value;\n};\n',
    'vector4 {symbol}(const struct vector_at_0x10 *object)\n{{\n    return object->value;\n}}\n')

MATCHING_TEMPLATES['stores_vector_at_0x10_through_pointer_at_8'] = _batch_32_template(
    '// Store the vector at 0x10 where the pointer at 8 points.',
    VECTOR4_SHARED + '\nstruct vector_and_destination {\n    uint8_t unknown_0x0[0x8];\n    vector4 *destination;\n'
    '    vector4 value;\n};\n',
    'void {symbol}(const struct vector_and_destination *object)\n{{\n    vector4 *destination = object->destination;\n'
    '    *destination = object->value;\n}}\n')

MATCHING_TEMPLATES['copies_vector_returning_destination'] = _batch_32_template(
    '// Copy the vector at the second argument to the first; return the first.',
    VECTOR4_SHARED,
    'vector4 *{symbol}(vector4 *destination, const vector4 *source)\n{{\n    *destination = *source;\n    return destination;\n}}\n')

MATCHING_TEMPLATES['merges_bits_into_dword_at_8_under_mask'] = _batch_32_template(
    '// Keep the bits of the dword at 8 under the mask and or the new bits in.',
    '\n#define KEPT_BITS 0xfcfffc3fu\n\nstruct merged_bits {\n    uint8_t unknown_0x0[0x8];\n    uint32_t bits;\n};\n',
    'void {symbol}(struct merged_bits *object, uint32_t bits)\n{{\n    object->bits = (object->bits & KEPT_BITS) | bits;\n}}\n')

MATCHING_TEMPLATES['copies_qword_and_dword_to_8_and_0x10'] = _batch_32_template(
    '// Copy a qword and the dword after it into the object at 8 and 0x10.',
    '\nstruct qword_and_dword {\n    uint64_t qword;\n    uint32_t dword;\n};\n\n'
    'struct copied_qword_and_dword {\n    uint8_t unknown_0x0[0x8];\n    uint64_t qword;\n    uint32_t dword;\n};\n',
    'void {symbol}(struct copied_qword_and_dword *object, const struct qword_and_dword *source)\n{{\n'
    '    object->dword = source->dword;\n    object->qword = source->qword;\n}}\n')

KIND_AT_8_SHARED = ('\n#define NO_VALUE (-1)\n#define CHOSEN_KIND 2u\n\nstruct kind_at_8 {\n    uint8_t unknown_0x0[0x8];\n'
                    '    uint32_t kind;\n};\n')
MATCHING_TEMPLATES['second_argument_when_kind_at_8_is_two_or_minus_one'] = _batch_32_template(
    '// The value when the kind at 8 is 2; else -1.',
    KIND_AT_8_SHARED,
    'int32_t {symbol}(const struct kind_at_8 *object, int32_t value)\n{{\n'
    '    return object->kind == CHOSEN_KIND ? value : NO_VALUE;\n}}\n')
MATCHING_TEMPLATES['second_argument_when_kind_at_8_below_two_or_minus_one'] = _batch_32_template(
    '// The value when the kind at 8 is below 2; else -1.',
    KIND_AT_8_SHARED,
    'int32_t {symbol}(const struct kind_at_8 *object, int32_t value)\n{{\n'
    '    return object->kind < CHOSEN_KIND ? value : NO_VALUE;\n}}\n')

MATCHING_TEMPLATES['reads_qword_through_pointer_at_0x18'] = _batch_32_template(
    '// The qword the pointer at 0x18 points at.',
    '\nstruct qword_pointer_at_0x18 {\n    uint8_t unknown_0x0[0x18];\n    const uint64_t *value;\n};\n',
    'uint64_t {symbol}(const struct qword_pointer_at_0x18 *object)\n{{\n    return *object->value;\n}}\n')

MATCHING_TEMPLATES['count_at_0xc_times_16_plus_16'] = _batch_32_template(
    '// 16 bytes per counted entry plus 16 (a guess: a header and its entries).',
    '\n#define ENTRY_BYTES 16u\n#define HEADER_BYTES 16u\n\nstruct counted_entries {\n    uint8_t unknown_0x0[0xc];\n'
    '    uint32_t count;\n};\n',
    'uint32_t {symbol}(const struct counted_entries *object)\n{{\n    return object->count * ENTRY_BYTES + HEADER_BYTES;\n}}\n')

MATCHING_TEMPLATES['float_at_signed_index_of_array_at_0x28'] = _batch_32_template(
    '// The float at a signed index of the array the pointer at 0x28 points at.',
    '\nstruct float_array_at_0x28 {\n    uint8_t unknown_0x0[0x28];\n    const float *values;\n};\n',
    'float {symbol}(const struct float_array_at_0x28 *object, int32_t index)\n{{\n    return object->values[index];\n}}\n')

MATCHING_TEMPLATES['stores_dword_from_third_argument_at_8'] = _batch_32_template(
    '// Store the dword the third argument points at, at 8; the second argument is unused.',
    '\nstruct dword_at_8 {\n    uint8_t unknown_0x0[0x8];\n    uint32_t value;\n};\n',
    'void {symbol}(struct dword_at_8 *object, const void *unused, const uint32_t *value)\n{{\n'
    '    (void)unused;\n    object->value = *value;\n}}\n')

MATCHING_TEMPLATES['stores_word_at_0x10_through_pointer_at_8'] = _batch_32_template(
    '// Store the 16-bit value at 0x10 where the pointer at 8 points.',
    '\nstruct word_and_destination {\n    uint8_t unknown_0x0[0x8];\n    uint16_t *destination;\n    uint16_t value;\n};\n',
    'void {symbol}(const struct word_and_destination *object)\n{{\n    *object->destination = object->value;\n}}\n')

MATCHING_TEMPLATES['qwords_at_0x10_and_0x18_differ'] = _batch_32_template(
    '// Whether the qwords at 0x10 and 0x18 differ.',
    '\nstruct two_qwords_at_0x10 {\n    uint8_t unknown_0x0[0x10];\n    uint64_t first;\n    uint64_t second;\n};\n',
    'bool {symbol}(const struct two_qwords_at_0x10 *object)\n{{\n    return object->first != object->second;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['tail_calls_function_at_8_with_second_and_third'] = _batch_32_template(
    '// Tail-call the function held at 8 with the second and third arguments.',
    '\ntypedef uint64_t (*held_function)(void *first, uint64_t second);\n\n'
    'struct function_at_8 {\n    uint8_t unknown_0x0[0x8];\n    held_function function;\n};\n',
    'uint64_t {symbol}(const struct function_at_8 *object, void *first, uint64_t second)\n{{\n'
    '    return object->function(first, second);\n}}\n')

MATCHING_TEMPLATES['copies_qword_at_0x18_of_second_to_0x10_returning_self'] = _batch_32_template(
    '// Copy the second argument\'s qword at 0x18 to 0x10; return the object.',
    '\nstruct qword_at_0x18 {\n    uint8_t unknown_0x0[0x18];\n    uint64_t value;\n};\n\n'
    'struct qword_at_0x10 {\n    uint8_t unknown_0x0[0x10];\n    uint64_t value;\n};\n',
    'struct qword_at_0x10 *{symbol}(struct qword_at_0x10 *object, const struct qword_at_0x18 *source)\n{{\n'
    '    object->value = source->value;\n    return object;\n}}\n')

MATCHING_TEMPLATES['packs_flag_and_high_nibble_into_dword'] = _batch_32_template(
    '// Store the flag in bit 0 and the high value from bit 28 up.',
    '\n#define HIGH_SHIFT 28\n',
    'void {symbol}(uint32_t *packed, bool flag, uint32_t high)\n{{\n    *packed = flag | (high << HIGH_SHIFT);\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['stores_minus_one_in_first_dword'] = _batch_32_template(
    '// Store -1 in the dword at 0.',
    '\n#define ALL_BITS (-1)\n',
    'void {symbol}(int32_t *value)\n{{\n    *value = ALL_BITS;\n}}\n')

MATCHING_TEMPLATES['dword_at_0x2c_of_nullable_object'] = _batch_32_template(
    '// The dword at 0x2c, or 0 without an object.',
    '\nstruct dword_at_0x2c {\n    uint8_t unknown_0x0[0x2c];\n    uint32_t value;\n};\n',
    'uint32_t {symbol}(const struct dword_at_0x2c *object)\n{{\n    return object ? object->value : 0;\n}}\n')

# Batch 36: small stores and clears, comparisons, a small-buffer string and guarded calls.

MATCHING_TEMPLATES['qword_count_of_range_at_0x18'] = _batch_32_template(
    '// The number of qwords between the begin pointer at 0x18 and the end pointer at 0x20.',
    '\nstruct qword_range_at_0x18 {\n    uint8_t unknown_0x0[0x18];\n    const uint64_t *begin;\n    const uint64_t *end;\n};\n',
    'uint64_t {symbol}(const struct qword_range_at_0x18 *range)\n{{\n'
    '    return (uint64_t)((const uint8_t *)range->end - (const uint8_t *)range->begin) / sizeof(uint64_t);\n}}\n')

MATCHING_TEMPLATES['qword_at_0_nonzero'] = _batch_32_template(
    '// Whether the pointer at 0 is set.',
    '\nstruct pointer_at_0 {\n    const void *pointer;\n};\n',
    'bool {symbol}(const struct pointer_at_0 *object)\n{{\n    return object->pointer != 0;\n}}\n', booleans=True)

MATCHING_TEMPLATES['clears_qword_at_0_and_dword_at_8'] = _batch_32_template(
    '// Clear the qword at 0 and the dword at 8.',
    '\nstruct qword_and_dword {\n    uint64_t qword;\n    uint32_t dword;\n};\n',
    'void {symbol}(struct qword_and_dword *object)\n{{\n    object->qword = 0;\n    object->dword = 0;\n}}\n')

MATCHING_TEMPLATES['clears_qwords_at_8_and_0_returning_self'] = _batch_32_template(
    '// Clear the qwords at 8 and 0; return the object.',
    '\nstruct qword_pair {\n    uint64_t first;\n    uint64_t second;\n};\n',
    'struct qword_pair *{symbol}(struct qword_pair *pair)\n{{\n    pair->second = 0;\n    pair->first = 0;\n    return pair;\n}}\n')

for family, bit in (('sets_bit_27_of_dword_from_flag', '27'), ('sets_bit_29_of_dword_from_flag', '29')):
    MATCHING_TEMPLATES[family] = {
        'header': f'// Set bit {bit} of the dword to the flag, keeping the other bits.\n',
        'shared': ('#include <stdbool.h>\n' + STDINT + f'\n#define FLAG_BIT {bit}\n'),
        'single': ('void {symbol}(uint32_t *bits, bool flag)\n{{\n'
                   '    *bits = (*bits & ~(1u << FLAG_BIT)) | ((uint32_t)flag << FLAG_BIT);\n}}\n'),
    }

MATCHING_TEMPLATES['text_at_0x18_inline_below_capacity_8'] = _batch_32_template(
    '// The text of a small-buffer string at 0x18: kept inline below a capacity of 8, else on the heap.',
    '\n#define INLINE_CAPACITY 8u\n\nstruct small_buffer_text {\n    uint8_t unknown_0x0[0x18];\n'
    '    union {\n        uint16_t text[INLINE_CAPACITY];\n        uint16_t *heap;\n    } storage;\n    uint64_t size;\n'
    '    uint64_t capacity;\n};\n',
    'const uint16_t *{symbol}(const struct small_buffer_text *string)\n{{\n'
    '    return string->capacity >= INLINE_CAPACITY ? string->storage.heap : string->storage.text;\n}}\n')

MATCHING_TEMPLATES['copies_dword_at_0x80_to_second'] = _batch_32_template(
    '// Store the dword at 0x80 where the second argument points.',
    '\nstruct dword_at_0x80 {\n    uint8_t unknown_0x0[0x80];\n    uint32_t value;\n};\n',
    'void {symbol}(const struct dword_at_0x80 *object, uint32_t *out)\n{{\n    *out = object->value;\n}}\n')

MATCHING_TEMPLATES['calls_own_slot_8_if_present'] = _batch_32_template(
    '// Tail-call slot 8 of the object\'s own table with it alone, if there is an object.',
    '\nstruct own_slot_object;\ntypedef void (*own_slot_method)(struct own_slot_object *object);\n\n'
    'struct own_slot_object {\n    const own_slot_method *virtual_table;\n};\n\nenum { called_slot = 0x8 };\n',
    'void {symbol}(struct own_slot_object *object)\n{{\n    if (object)\n'
    '        object->virtual_table[called_slot / sizeof(own_slot_method)](object);\n}}\n')

MATCHING_TEMPLATES['stores_qword_and_dword_at_0_and_8'] = _batch_32_template(
    '// Store a qword at 0 and a dword at 8.',
    '\nstruct qword_and_dword {\n    uint64_t qword;\n    uint32_t dword;\n};\n',
    'void {symbol}(struct qword_and_dword *object, uint64_t qword, uint32_t dword)\n{{\n'
    '    object->qword = qword;\n    object->dword = dword;\n}}\n')

MATCHING_TEMPLATES['stores_byte_at_signed_index_of_array_at_0x10'] = _batch_32_template(
    '// Store a byte at a signed index of the byte array the pointer at 0x10 points at.',
    '\nstruct byte_array_at_0x10 {\n    uint8_t unknown_0x0[0x10];\n    uint8_t *bytes;\n};\n',
    'void {symbol}(struct byte_array_at_0x10 *object, int32_t index, uint8_t value)\n{{\n'
    '    object->bytes[index] = value;\n}}\n')

MATCHING_TEMPLATES['counts_up_dword_at_0xc_and_sets_byte_at_0x18'] = _batch_32_template(
    '// Count the dword at 0xc up and mark the byte at 0x18.',
    '\nstruct counted_and_marked {\n    uint8_t unknown_0x0[0xc];\n    uint32_t count;\n    uint8_t unknown_0x10[0x8];\n'
    '    uint8_t marked;\n};\n',
    'void {symbol}(struct counted_and_marked *object)\n{{\n    object->count++;\n    object->marked = 1;\n}}\n')

MATCHING_TEMPLATES['signed_dword_below_other'] = _batch_32_template(
    '// Whether the first signed dword is below the second.',
    '',
    'bool {symbol}(const int32_t *first, const int32_t *second)\n{{\n    return *first < *second;\n}}\n', booleans=True)

MATCHING_TEMPLATES['stores_two_dwords_at_0_and_4'] = _batch_32_template(
    '// Store two dwords at 0 and 4.',
    '\nstruct dword_pair {\n    uint32_t first;\n    uint32_t second;\n};\n',
    'void {symbol}(struct dword_pair *pair, uint32_t first, uint32_t second)\n{{\n'
    '    pair->first = first;\n    pair->second = second;\n}}\n')

MATCHING_TEMPLATES['low_bit_of_dword_at_0x100_of_second'] = _batch_32_template(
    '// Bit 0 of the dword at 0x100 of the second argument; the first is unused.',
    '\n#define LOW_BIT 1u\n\nstruct dword_at_0x100 {\n    uint8_t unknown_0x0[0x100];\n    uint32_t bits;\n};\n',
    'uint32_t {symbol}(const void *unused, const struct dword_at_0x100 *object)\n{{\n'
    '    (void)unused;\n    return object->bits & LOW_BIT;\n}}\n')

MATCHING_TEMPLATES['dword_at_4_below_other_unsigned'] = _batch_32_template(
    '// Whether the dword at 4 of the first is below that of the second (unsigned).',
    '\nstruct dword_at_4 {\n    uint32_t unknown_0x0;\n    uint32_t value;\n};\n',
    'bool {symbol}(const struct dword_at_4 *first, const struct dword_at_4 *second)\n{{\n'
    '    return first->value < second->value;\n}}\n', booleans=True)

MATCHING_TEMPLATES['stores_byte_at_0x10_through_pointer_at_8'] = _batch_32_template(
    '// Store the byte at 0x10 where the pointer at 8 points.',
    '\nstruct byte_and_destination {\n    uint8_t unknown_0x0[0x8];\n    uint8_t *destination;\n    uint8_t value;\n};\n',
    'void {symbol}(const struct byte_and_destination *object)\n{{\n    *object->destination = object->value;\n}}\n')

MATCHING_TEMPLATES['clears_qword_at_third_returning_zero'] = _batch_32_template(
    '// Clear the qword the third argument points at and return 0; the first two are unused.',
    '',
    'uint32_t {symbol}(const void *first, const void *second, uint64_t *out)\n{{\n'
    '    (void)first;\n    (void)second;\n    *out = 0;\n    return 0;\n}}\n')

MATCHING_TEMPLATES['copies_dword_through_third_to_0x10_of_second'] = _batch_32_template(
    '// Store the dword the third argument\'s pointer at 0x18 points at, at 0x10 of the second.',
    '\nstruct dword_pointer_at_0x18 {\n    uint8_t unknown_0x0[0x18];\n    const uint32_t *value;\n};\n\n'
    'struct dword_at_0x10 {\n    uint8_t unknown_0x0[0x10];\n    uint32_t value;\n};\n',
    'void {symbol}(const void *unused, struct dword_at_0x10 *object, const struct dword_pointer_at_0x18 *source)\n{{\n'
    '    (void)unused;\n    object->value = *source->value;\n}}\n')

MATCHING_TEMPLATES['qwords_at_0_equal'] = _batch_32_template(
    '// Whether the two qwords are equal.',
    '',
    'bool {symbol}(const uint64_t *first, const uint64_t *second)\n{{\n    return *first == *second;\n}}\n', booleans=True)

MATCHING_TEMPLATES['address_of_word_at_signed_index'] = _batch_32_template(
    '// The address of the 16-bit entry at a signed index of the array the pointer at 0 points at.',
    '\nstruct word_array {\n    uint16_t *words;\n};\n',
    'uint16_t *{symbol}(const struct word_array *array, int32_t index)\n{{\n    return &array->words[index];\n}}\n')

MATCHING_TEMPLATES['clears_byte_at_0x7c_returning_true'] = _batch_32_template(
    '// Clear the byte at 0x7c and return true.',
    '\nstruct byte_at_0x7c {\n    uint8_t unknown_0x0[0x7c];\n    uint8_t flag;\n};\n',
    'bool {symbol}(struct byte_at_0x7c *object)\n{{\n    object->flag = 0;\n    return true;\n}}\n', booleans=True)

MATCHING_TEMPLATES['passes_zero_to_slot_8_of_object_at_0x100_of_pointer_at_8'] = _batch_32_template(
    '// Tail-call slot 8 of the object kept at 0x100 of the record the pointer at 8 points at, with 0.',
    '\nstruct embedded_object;\ntypedef void (*embedded_method)(struct embedded_object *object, uint32_t value);\n\n'
    'struct embedded_object {\n    const embedded_method *virtual_table;\n};\n\n'
    'struct record_with_object {\n    uint8_t unknown_0x0[0x100];\n    struct embedded_object object;\n};\n\n'
    'struct owner_of_record {\n    uint8_t unknown_0x0[0x8];\n    struct record_with_object *record;\n};\n\n'
    'enum { embedded_slot = 0x8 };\n',
    'void {symbol}(struct owner_of_record *owner)\n{{\n    struct embedded_object *object = &owner->record->object;\n'
    '    object->virtual_table[embedded_slot / sizeof(embedded_method)](object, 0);\n}}\n')


# Batch 37: list searches, table scans, small-buffer strings, swaps, rectangle sizes and own-table calls.

MATCHING_TEMPLATES['swaps_qword_and_two_dwords'] = _batch_32_template(
    '// Swap two records of a qword and two dwords, field by field.',
    '\nstruct qword_and_two_dwords {\n    uint64_t qword;\n    uint32_t first;\n    uint32_t second;\n};\n',
    'void {symbol}(struct qword_and_two_dwords *a, struct qword_and_two_dwords *b)\n{{\n'
    '    uint64_t qword = a->qword;\n    uint32_t first = a->first, second = a->second;\n'
    '    a->qword = b->qword;\n    a->first = b->first;\n    a->second = b->second;\n'
    '    b->qword = qword;\n    b->first = first;\n    b->second = second;\n}}\n')

SMALL_BUFFER_STRING = ('\n#define INLINE_CAPACITY 8u\n\nstruct small_buffer_string {\n'
                       '    union {\n        uint16_t text[INLINE_CAPACITY];\n        uint16_t *heap;\n    } storage;\n'
                       '    uint64_t size;\n    uint64_t capacity;\n};\n\n'
                       'static inline const uint16_t *string_text(const struct small_buffer_string *string)\n{\n'
                       '    return string->capacity >= INLINE_CAPACITY ? string->storage.heap : string->storage.text;\n}\n')

MATCHING_TEMPLATES['text_of_nonempty_second_string_or_first_at_0x30'] = _batch_32_template(
    '// The text of the second string of the record at 0x30 if it is not empty, else that of the first.',
    SMALL_BUFFER_STRING + '\nstruct two_strings {\n    uint8_t unknown_0x0[0x8];\n    struct small_buffer_string first;\n'
    '    uint8_t unknown_0x28[0x18];\n    struct small_buffer_string second;\n};\n\n'
    'struct holder_of_strings {\n    uint8_t unknown_0x0[0x30];\n    const struct two_strings *strings;\n};\n',
    'const uint16_t *{symbol}(const struct holder_of_strings *holder)\n{{\n'
    '    const struct two_strings *strings = holder->strings;\n'
    '    if (strings->second.size == 0)\n        return string_text(&strings->first);\n'
    '    return string_text(&strings->second);\n}}\n')

def _keyed_list_template(kind, value_type, shared, value_field):
    return _batch_32_template(
        f'// Find the node whose key is KEY in the list at 0x30 and copy its {kind} out.',
        shared + f'\nstruct keyed_{kind}_node {{\n    uint8_t unknown_0x0[0x10];\n    const struct keyed_{kind}_node *next;\n'
        f'    uint32_t key;\n{value_field}}};\n\n'
        f'struct keyed_{kind}_list {{\n    uint8_t unknown_0x0[0x30];\n    const struct keyed_{kind}_node *first;\n}};\n',
        f'bool {{symbol}}(const struct keyed_{kind}_list *list, uint32_t key, {value_type} *out)\n{{{{\n'
        f'    const struct keyed_{kind}_node *node = list->first;\n    if (!node)\n        return false;\n'
        '    do {{\n        if (node->key == key) {{\n            *out = node->value;\n            return true;\n        }}\n'
        '        node = node->next;\n    }} while (node);\n    return false;\n}}\n', booleans=True)

MATCHING_TEMPLATES['finds_vector_by_key_in_list_at_0x30'] = _keyed_list_template(
    'vector', 'vector4', VECTOR4_SHARED, '    uint32_t unknown_0x1c;\n    vector4 value;\n')
MATCHING_TEMPLATES['finds_dword_by_key_in_list_at_0x30'] = _keyed_list_template('dword', 'uint32_t', '', '    uint32_t value;\n')
MATCHING_TEMPLATES['finds_byte_by_key_in_list_at_0x30'] = _keyed_list_template('byte', 'uint8_t', '', '    uint8_t value;\n')

MATCHING_TEMPLATES['takes_flag_at_0x58_refreshing_dword_and_float_on_change'] = _batch_32_template(
    '// Take a new flag; when it changes, keep the current float as the previous one and re-read the source dword.',
    '\nstruct flagged_dword {\n    uint8_t unknown_0x0[0x28];\n    const uint32_t *source;\n    uint8_t unknown_0x30[0x14];\n'
    '    uint32_t value;\n    float current;\n    float previous;\n    uint8_t unknown_0x50[0x8];\n    bool flag;\n};\n',
    'void {symbol}(struct flagged_dword *object, bool flag)\n{{\n    if (object->flag != flag) {{\n        object->flag = flag;\n'
    '        object->previous = object->current;\n        object->value = *object->source;\n    }}\n}}\n', booleans=True)

MATCHING_TEMPLATES['takes_flag_at_0x4c_refreshing_byte_and_float_on_change'] = _batch_32_template(
    '// Take a new flag; when it changes, keep the current float as the previous one and re-read the source byte.',
    '\nstruct flagged_byte {\n    uint8_t unknown_0x0[0x28];\n    const uint8_t *source;\n    uint8_t unknown_0x30[0xb];\n'
    '    uint8_t value;\n    float current;\n    float previous;\n    uint8_t unknown_0x44[0x8];\n    bool flag;\n};\n',
    'void {symbol}(struct flagged_byte *object, bool flag)\n{{\n    if (object->flag != flag) {{\n        object->flag = flag;\n'
    '        object->previous = object->current;\n        object->value = *object->source;\n    }}\n}}\n', booleans=True)

MATCHING_TEMPLATES['rect_size_through_pointer_at_0x10_when_flag_0x40_set'] = _batch_32_template(
    '// The size of the rectangle of the record at 0x10 when it has the flag, else zero.',
    '\n#define HAS_RECTANGLE 0x40u\n\nstruct rectangle_record {\n    uint8_t unknown_0x0[0xb];\n    uint8_t flags;\n'
    '    uint8_t unknown_0xc[0x34];\n    int32_t left;\n    int32_t top;\n    int32_t right;\n    int32_t bottom;\n};\n\n'
    'struct rectangle_holder {\n    uint8_t unknown_0x0[0x10];\n    const struct rectangle_record *record;\n};\n\n'
    'struct size {\n    int32_t width;\n    int32_t height;\n};\n',
    'struct size {symbol}(const struct rectangle_holder *holder)\n{{\n    const struct rectangle_record *record = holder->record;\n'
    '    int32_t width = 0, height = 0;\n    if (record->flags & HAS_RECTANGLE) {{\n'
    '        width = record->right - record->left;\n        height = record->bottom - record->top;\n    }}\n'
    '    struct size size = {{ width, height }};\n    return size;\n}}\n')

MATCHING_TEMPLATES['size_of_word_rect_at_0x28'] = _batch_32_template(
    '// The size of a rectangle of 16-bit edges, each difference kept to 16 bits.',
    '\nstruct word_rectangle {\n    uint8_t unknown_0x0[0x28];\n    int16_t left;\n    int16_t top;\n    int16_t right;\n'
    '    int16_t bottom;\n};\n\nstruct size {\n    int32_t width;\n    int32_t height;\n};\n',
    'struct size {symbol}(const struct word_rectangle *rectangle)\n{{\n'
    '    struct size size = {{ (int16_t)(rectangle->right - rectangle->left), (int16_t)(rectangle->bottom - rectangle->top) }};\n'
    '    return size;\n}}\n')

MATCHING_TEMPLATES['calls_slot_8_of_object_at_0x80_and_stores_it'] = _batch_32_template(
    '// Call slot 8 of the object at 0x80, then store the pointer to it where the second argument points.',
    '\nstruct held_object;\ntypedef void (*held_method)(struct held_object *object);\n\n'
    'struct held_object {\n    const held_method *virtual_table;\n};\n\n'
    'struct holder_at_0x80 {\n    uint8_t unknown_0x0[0x80];\n    struct held_object *held;\n};\n\nenum { called_slot = 0x8 };\n',
    'void {symbol}(struct holder_at_0x80 *holder, struct held_object **out)\n{{\n'
    '    holder->held->virtual_table[called_slot / sizeof(held_method)](holder->held);\n    *out = holder->held;\n}}\n')

MATCHING_TEMPLATES['calls_own_slot_0x28_with_7_then_slot_0x38'] = _batch_32_template(
    '// Call slot 0x28 of the object\'s own table with 7, then slot 0x38 with the object alone.',
    '\n#define PASSED_VALUE 7u\n\nstruct self_called;\ntypedef void (*valued_method)(struct self_called *object, uint32_t value);\n'
    'typedef void (*plain_method)(struct self_called *object);\n\n'
    'struct self_called {\n    const void *const *virtual_table;\n};\n\nenum { valued_slot = 0x28, plain_slot = 0x38 };\n',
    'void {symbol}(struct self_called *object)\n{{\n'
    '    ((valued_method)object->virtual_table[valued_slot / sizeof(void *)])(object, PASSED_VALUE);\n'
    '    ((plain_method)object->virtual_table[plain_slot / sizeof(void *)])(object);\n}}\n')

KEYED_TABLE = ('\n#define EMPTY_KEY ((void *)-1)\n\nstruct keyed_table {\n    struct table_entry *entries;\n    uint32_t flags;\n'
               '    int32_t last;\n};\n')

MATCHING_TEMPLATES['clears_keys_of_table_keeping_bit_31_of_flags'] = _batch_32_template(
    '// Mark every entry of the table empty and clear its flags but bit 31.',
    '\n#define KEPT_FLAGS 0x80000000u\n\nstruct table_entry {\n    void *key;\n    void *value;\n};\n' + KEYED_TABLE +
    '\n/* A key is written through a plain pointer to it. */\nstatic inline void mark_empty(void **key)\n{\n    *key = EMPTY_KEY;\n}\n',
    'void {symbol}(struct keyed_table *table)\n{{\n    int32_t last = table->last;\n    for (int32_t i = 0; i <= last; i++)\n'
    '        mark_empty(&table->entries[i].key);\n    table->flags &= KEPT_FLAGS;\n}}\n')

def _first_used_template(entry_fields):
    return _batch_32_template(
        '// The index of the first entry whose key is not empty, or one past the last index.',
        f'\nstruct table_entry {{\n    void *key;\n{entry_fields}}};\n' + KEYED_TABLE,
        'int64_t {symbol}(const struct keyed_table *table)\n{{\n    int64_t index = 0;\n    for (;;) {{\n'
        '        if ((int32_t)index > table->last)\n            return index;\n'
        '        const struct table_entry *entries = table->entries;\n        int64_t current = index++;\n'
        '        if (entries[current].key != EMPTY_KEY)\n            return current;\n    }}\n}}\n')

MATCHING_TEMPLATES['first_used_slot_of_table_of_0x18_byte_entries'] = _first_used_template('    uint64_t first;\n    uint64_t second;\n')
MATCHING_TEMPLATES['first_used_slot_of_table_of_0x10_byte_entries'] = _first_used_template('    uint64_t value;\n')

# Batch 38: one-instruction stores, copies and reads, small tests, an atomic exchange and argument passthroughs.

MATCHING_TEMPLATES['stores_two_dwords_at_8_and_0xc'] = _batch_32_template(
    '// Store two dwords at 8 and 0xc.',
    '\nstruct dword_pair_at_8 {\n    uint8_t unknown_0x0[0x8];\n    uint32_t first;\n    uint32_t second;\n};\n',
    'void {symbol}(struct dword_pair_at_8 *object, uint32_t first, uint32_t second)\n{{\n'
    '    object->first = first;\n    object->second = second;\n}}\n')

MATCHING_TEMPLATES['copies_vector_from_second_to_first'] = _batch_32_template(
    '// Copy the vector the second argument points at to the first.',
    VECTOR4_SHARED,
    'void {symbol}(vector4 *destination, const vector4 *source)\n{{\n    *destination = *source;\n}}\n')

MATCHING_TEMPLATES['stores_three_dwords_at_0_4_and_8'] = _batch_32_template(
    '// Store three dwords at 0, 4 and 8.',
    '\nstruct three_dwords {\n    uint32_t first;\n    uint32_t second;\n    uint32_t third;\n};\n',
    'void {symbol}(struct three_dwords *object, uint32_t first, uint32_t second, uint32_t third)\n{{\n'
    '    object->first = first;\n    object->second = second;\n    object->third = third;\n}}\n')

MATCHING_TEMPLATES['second_argument_nonzero_as_dword'] = _batch_32_template(
    '// 1 when the second argument is not zero, else 0; the first is unused.',
    '',
    'uint32_t {symbol}(const void *unused, uint32_t value)\n{{\n    (void)unused;\n    return value != 0;\n}}\n')

MATCHING_TEMPLATES['kind_below_two_or_zero'] = _batch_32_template(
    '// The kind when it is below 2, else 0.',
    '\n#define KIND_LIMIT 2u\n',
    'uint32_t {symbol}(uint32_t kind)\n{{\n    return kind < KIND_LIMIT ? kind : 0;\n}}\n')

MATCHING_TEMPLATES['dwords_at_0_differ'] = _batch_32_template(
    '// Whether the two dwords differ.',
    '',
    'bool {symbol}(const uint32_t *first, const uint32_t *second)\n{{\n    return *first != *second;\n}}\n', booleans=True)

MATCHING_TEMPLATES['stores_minus_one_qword'] = _batch_32_template(
    '// Store all bits set in the qword.',
    '',
    'void {symbol}(int64_t *value)\n{{\n    *value = -1;\n}}\n')

MATCHING_TEMPLATES['second_argument_as_dword'] = _batch_32_template(
    '// The second argument; the first is unused.',
    '',
    'uint32_t {symbol}(uint32_t unused, uint32_t value)\n{{\n    (void)unused;\n    return value;\n}}\n')

MATCHING_TEMPLATES['stores_two_in_first_dword'] = _batch_32_template(
    '// Store 2 in the dword.',
    '\n#define STORED_VALUE 2u\n',
    'void {symbol}(uint32_t *value)\n{{\n    *value = STORED_VALUE;\n}}\n')

MATCHING_TEMPLATES['dword_at_0x20_times_4'] = _batch_32_template(
    '// Four bytes per counted entry: the count at 0x20 times 4.',
    '\n#define ENTRY_BYTES 4u\n\nstruct count_at_0x20 {\n    uint8_t unknown_0x0[0x20];\n    uint32_t count;\n};\n',
    'uint32_t {symbol}(const struct count_at_0x20 *object)\n{{\n    return object->count * ENTRY_BYTES;\n}}\n')

MATCHING_TEMPLATES['compare_exchanges_dword_returning_old'] = _batch_32_template(
    '// Replace the dword by the new value when it holds the expected one; give the old dword.',
    '',
    'uint32_t {symbol}(uint32_t *value, uint32_t replacement, uint32_t expected)\n{{\n'
    '    return __sync_val_compare_and_swap(value, expected, replacement);\n}}\n')

MATCHING_TEMPLATES['dword_through_pointer_at_8_of_second'] = _batch_32_template(
    '// The dword the pointer at 8 of the second argument points at; the first is unused.',
    '\nstruct dword_pointer_at_8 {\n    uint8_t unknown_0x0[0x8];\n    const uint32_t *value;\n};\n',
    'uint32_t {symbol}(const void *unused, const struct dword_pointer_at_8 *object)\n{{\n    (void)unused;\n'
    '    return *object->value;\n}}\n')

MATCHING_TEMPLATES['address_of_byte_at_signed_index'] = _batch_32_template(
    '// The address of the byte at a signed index of the array the pointer at 0 points at.',
    '\nstruct byte_array {\n    uint8_t *bytes;\n};\n',
    'uint8_t *{symbol}(const struct byte_array *array, int32_t index)\n{{\n    return &array->bytes[index];\n}}\n')

MATCHING_TEMPLATES['stores_flag_in_first_byte'] = _batch_32_template(
    '// Store the flag in the byte.',
    '',
    'void {symbol}(bool *flag, bool value)\n{{\n    *flag = value;\n}}\n', booleans=True)

MATCHING_TEMPLATES['copies_dword_from_second_to_first'] = _batch_32_template(
    '// Copy the dword the second argument points at to the first.',
    '',
    'void {symbol}(uint32_t *destination, const uint32_t *source)\n{{\n    *destination = *source;\n}}\n')

MATCHING_TEMPLATES['returns_vector_at_0x20'] = _batch_32_template(
    '// The vector at 0x20.',
    VECTOR4_SHARED + '\nstruct vector_at_0x20 {\n    uint8_t unknown_0x0[0x20];\n    vector4 value;\n};\n',
    'vector4 {symbol}(const struct vector_at_0x20 *object)\n{{\n    return object->value;\n}}\n')

MATCHING_TEMPLATES['low_bit_of_byte_at_0x28'] = _batch_32_template(
    '// Bit 0 of the byte at 0x28.',
    '\n#define LOW_BIT 1u\n\nstruct byte_at_0x28 {\n    uint8_t unknown_0x0[0x28];\n    uint8_t bits;\n};\n',
    'bool {symbol}(const struct byte_at_0x28 *object)\n{{\n    return object->bits & LOW_BIT;\n}}\n', booleans=True)

MATCHING_TEMPLATES['zero_sixteen_byte_result'] = _batch_32_template(
    '// A 16-byte zero, given back in two registers.',
    '\nstruct qword_pair {\n    uint64_t first;\n    uint64_t second;\n};\n',
    'struct qword_pair {symbol}(void)\n{{\n    struct qword_pair zero = {{ 0, 0 }};\n    return zero;\n}}\n')

MATCHING_TEMPLATES['first_argument_as_dword'] = _batch_32_template(
    '// The first argument.',
    '',
    'uint32_t {symbol}(uint32_t value)\n{{\n    return value;\n}}\n')

MATCHING_TEMPLATES['third_argument_as_dword'] = _batch_32_template(
    '// The third argument; the first two are unused.',
    '',
    'uint32_t {symbol}(uint32_t first, uint32_t second, uint32_t value)\n{{\n    (void)first;\n    (void)second;\n'
    '    return value;\n}}\n')

# Batch 39: guarded flag calls, list searches, cached-value refreshes, record copies and clears, a three-key match.

FLAG_OBJECT = ('\nstruct flag_object;\ntypedef bool (*flag_method)(struct flag_object *object);\n\n'
               'struct flag_object {\n    const flag_method *virtual_table;\n};\n')


def _flag_call_template(holder_at, slot):
    return _batch_32_template(
        f'// The flag slot 0x{slot:x} of the object at 0x{holder_at:x} gives, or false when there is none.',
        FLAG_OBJECT + f'\nstruct flag_holder {{\n    uint8_t unknown_0x0[0x{holder_at:x}];\n    struct flag_object *object;\n}};\n\n'
        f'enum {{ flag_slot = 0x{slot:x} }};\n',
        'bool {symbol}(const struct flag_holder *holder)\n{{\n    struct flag_object *object = holder->object;\n'
        '    if (!object)\n        return false;\n    return object->virtual_table[flag_slot / sizeof(flag_method)](object);\n}}\n',
        booleans=True)


for _holder_at, _slot in ((0x10, 0x48), (0x10, 0x70), (0x68, 0xf0), (0x18, 0x48), (0x18, 0x40), (0x10, 0x88), (0x30, 0x30)):
    MATCHING_TEMPLATES[f'flag_from_slot_0x{_slot:x}_of_object_at_0x{_holder_at:x}_or_false'] = _flag_call_template(_holder_at, _slot)


def _busy_or_flag_template(object_at, busy_at):
    return _batch_32_template(
        f'// True while the pointer at 0x{busy_at:x} is set; else the flag slot 0x28 of the object at 0x{object_at:x} gives.',
        FLAG_OBJECT + f'\nstruct busy_or_flagged {{\n    uint8_t unknown_0x0[0x{object_at:x}];\n    struct flag_object *object;\n'
        f'    uint8_t unknown_0x{object_at + 8:x}[0x{busy_at - object_at - 8:x}];\n    const void *busy;\n}};\n\n'
        'enum { flag_slot = 0x28 };\n',
        'bool {symbol}(const struct busy_or_flagged *owner)\n{{\n    if (owner->busy)\n        return true;\n'
        '    struct flag_object *object = owner->object;\n    if (!object)\n        return false;\n'
        '    return object->virtual_table[flag_slot / sizeof(flag_method)](object);\n}}\n', booleans=True)


MATCHING_TEMPLATES['true_when_pointer_at_0xa8_set_else_flag_from_slot_0x28_at_0x90'] = _busy_or_flag_template(0x90, 0xa8)
MATCHING_TEMPLATES['true_when_pointer_at_0xa0_set_else_flag_from_slot_0x28_at_0x88'] = _busy_or_flag_template(0x88, 0xa0)

MATCHING_TEMPLATES['nonzero_result_of_own_slot_0x38_when_pointer_at_0x40_set'] = _batch_32_template(
    '// Whether slot 0x38 of the object\'s own table gives a nonzero result, when the pointer at 0x40 is set.',
    '\nstruct self_tested;\ntypedef int32_t (*tested_method)(struct self_tested *object);\n\n'
    'struct self_tested {\n    const tested_method *virtual_table;\n    uint8_t unknown_0x8[0x38];\n    const void *enabled;\n};\n\n'
    'enum { tested_slot = 0x38 };\n',
    'bool {symbol}(struct self_tested *object)\n{{\n    if (object->enabled)\n'
    '        return object->virtual_table[tested_slot / sizeof(tested_method)](object) != 0;\n    return false;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['flag_from_slot_0x68_of_object_at_8_when_float_at_0x10_is_zero'] = _batch_32_template(
    '// The flag slot 0x68 of the object at 8 gives while the float at 0x10 is zero, else false.',
    FLAG_OBJECT + '\nstruct weighted_holder {\n    uint8_t unknown_0x0[0x8];\n    struct flag_object *object;\n    float weight;\n};\n\n'
    'enum { flag_slot = 0x68 };\n',
    'bool {symbol}(const struct weighted_holder *holder)\n{{\n    if (holder->weight == 0.0f)\n'
    '        return holder->object->virtual_table[flag_slot / sizeof(flag_method)](holder->object);\n    return false;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['finds_word_by_key_in_list_at_0x30'] = _keyed_list_template('word', 'uint16_t', '', '    uint16_t value;\n')
MATCHING_TEMPLATES['finds_qword_by_key_in_list_at_0x30'] = _keyed_list_template(
    'qword', 'uint64_t', '', '    uint32_t unknown_0x1c;\n    uint64_t value;\n')


def _flag_refresh_template(kind, value_type, layout):
    return _batch_32_template(
        f'// Take a new flag; when it changes, keep the current float as the previous one and re-read the source {kind}.',
        f'\nstruct flagged_{kind} {{\n    uint8_t unknown_0x0[0x28];\n    const {value_type} *source;\n{layout}}};\n',
        f'void {{symbol}}(struct flagged_{kind} *object, bool flag)\n{{{{\n    if (object->flag != flag) {{{{\n'
        '        object->flag = flag;\n        object->previous = object->current;\n        object->value = *object->source;\n'
        '    }}\n}}\n', booleans=True)


MATCHING_TEMPLATES['takes_flag_at_0x68_refreshing_qword_and_float_on_change'] = _flag_refresh_template(
    'qword', 'uint64_t', '    uint8_t unknown_0x30[0x20];\n    uint64_t value;\n    float current;\n    float previous;\n'
    '    uint8_t unknown_0x60[0x8];\n    bool flag;\n')
MATCHING_TEMPLATES['takes_flag_at_0x50_refreshing_word_and_float_on_change'] = _flag_refresh_template(
    'word', 'uint16_t', '    uint8_t unknown_0x30[0xe];\n    uint16_t value;\n    float current;\n    float previous;\n'
    '    uint8_t unknown_0x48[0x8];\n    bool flag;\n')

MATCHING_TEMPLATES['copies_four_vectors_from_second_to_first'] = _batch_32_template(
    '// Copy a matrix of four vectors, row by row.',
    VECTOR4_SHARED + '\nstruct matrix4 {\n    vector4 x;\n    vector4 y;\n    vector4 z;\n    vector4 w;\n};\n',
    'void {symbol}(struct matrix4 *destination, const struct matrix4 *source)\n{{\n'
    '    destination->x = source->x;\n    destination->y = source->y;\n    destination->z = source->z;\n'
    '    destination->w = source->w;\n}}\n')

MATCHING_TEMPLATES['clears_first_five_qwords'] = _batch_32_template(
    '// Clear five qwords, the last first.',
    '\nstruct five_qwords {\n    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n    uint64_t fourth;\n'
    '    uint64_t fifth;\n};\n',
    'void {symbol}(struct five_qwords *object)\n{{\n    object->fifth = 0;\n    object->fourth = 0;\n    object->third = 0;\n'
    '    object->second = 0;\n    object->first = 0;\n}}\n')


def _three_key_match_template(third_at):
    return _batch_32_template(
        '// When armed and the three keys match, mark the match and report it.',
        f'\nstruct armed_match {{\n    uint8_t unknown_0x0[0x10];\n    uint32_t second;\n    uint32_t first;\n    bool matched;\n'
        f'    uint8_t armed;\n    uint8_t unknown_0x1a[0x{third_at - 0x1a:x}];\n    uint32_t third;\n}};\n',
        'bool {symbol}(struct armed_match *match, uint32_t first, uint32_t second, uint32_t third)\n{{\n'
        '    if (match->armed == 0 || match->first != first || match->second != second || match->third != third)\n'
        '        return false;\n    match->matched = true;\n    return true;\n}}\n', booleans=True)


MATCHING_TEMPLATES['claims_match_of_dwords_at_0x14_0x10_and_0x24_when_armed'] = _three_key_match_template(0x24)
MATCHING_TEMPLATES['claims_match_of_dwords_at_0x14_0x10_and_0x20_when_armed'] = _three_key_match_template(0x20)

MATCHING_TEMPLATES['clears_keys_of_table_of_0x18_byte_entries_and_flags'] = _batch_32_template(
    '// Mark every entry of the table empty (a key of all bits set) and clear its flags.',
    '\n#define EMPTY_KEY_BYTE 0xff\n\nstruct keyed_triple {\n    int64_t key;\n    uint64_t first;\n    uint64_t second;\n};\n\n'
    'struct triple_table {\n    struct keyed_triple *entries;\n    uint32_t flags;\n    int32_t last;\n};\n',
    'void {symbol}(struct triple_table *table)\n{{\n    for (int32_t i = 0; i <= table->last; i++)\n'
    '        __builtin_memset(&table->entries[i].key, EMPTY_KEY_BYTE, sizeof(table->entries[i].key));\n'
    '    table->flags = 0;\n}}\n')

MATCHING_TEMPLATES['copies_float_at_8_of_second_returning_first'] = _batch_32_template(
    '// Store the float at 8 of the source where the first argument points; return the first.',
    '\nstruct float_at_8 {\n    uint8_t unknown_0x0[0x8];\n    float value;\n};\n',
    'float *{symbol}(float *out, const struct float_at_8 *source)\n{{\n    *out = source->value;\n    return out;\n}}\n')

MATCHING_TEMPLATES['copies_dword_at_0x340_of_pointer_at_8_of_second_returning_first'] = _batch_32_template(
    '// Store the dword at 0x340 of the record the source holds at 8 where the first argument points; return the first.',
    '\nstruct dword_at_0x340 {\n    uint8_t unknown_0x0[0x340];\n    uint32_t value;\n};\n\n'
    'struct record_holder {\n    uint8_t unknown_0x0[0x8];\n    const struct dword_at_0x340 *record;\n};\n',
    'uint32_t *{symbol}(uint32_t *out, const struct record_holder *source)\n{{\n    *out = source->record->value;\n'
    '    return out;\n}}\n')

# Batch 40: guarded slot calls, clears and stores of small records, guarded reads, a pending byte, a small-buffer text.

for _holder_at in (0x90, 0x88):
    MATCHING_TEMPLATES[f'flag_from_slot_0x48_of_object_at_0x{_holder_at:x}_or_false'] = _flag_call_template(_holder_at, 0x48)

MATCHING_TEMPLATES['calls_slot_0x78_of_object_at_0x10_of_third_when_both_set'] = _batch_32_template(
    '// When the third argument holds an object at 0x10, call its slot 0x78.',
    '\nstruct notified;\ntypedef void (*notify_method)(struct notified *object);\n\n'
    'struct notified {\n    const notify_method *virtual_table;\n};\n\n'
    'struct notified_holder {\n    uint8_t unknown_0x0[0x10];\n    struct notified *object;\n};\n\n'
    'enum { notify_slot = 0x78 };\n',
    'void {symbol}(void *first, void *second, const struct notified_holder *holder)\n{{\n'
    '    if (holder && holder->object)\n'
    '        holder->object->virtual_table[notify_slot / sizeof(notify_method)](holder->object);\n}}\n')


def _held_result_template(holder_at, slot, result_type, missing):
    return _batch_32_template(
        f'// What slot 0x{slot:x} of the object at 0x{holder_at:x} gives, or {missing} when there is none.',
        f'\nstruct result_object;\ntypedef {result_type} (*result_method)(struct result_object *object);\n\n'
        'struct result_object {\n    const result_method *virtual_table;\n};\n\n'
        f'struct result_holder {{\n    uint8_t unknown_0x0[0x{holder_at:x}];\n    struct result_object *object;\n}};\n\n'
        f'enum {{ result_slot = 0x{slot:x} }};\n',
        f'{result_type} {{symbol}}(const struct result_holder *holder)\n{{{{\n    struct result_object *object = holder->object;\n'
        '    if (object)\n        return object->virtual_table[result_slot / sizeof(result_method)](object);\n'
        f'    return {missing};\n}}}}\n')


MATCHING_TEMPLATES['result_of_slot_0x28_of_object_at_0x90_or_zero'] = _held_result_template(0x90, 0x28, 'uint64_t', '0')
MATCHING_TEMPLATES['result_of_slot_0x18_of_object_at_0x88_or_minus_one'] = _held_result_template(0x88, 0x18, 'int32_t', '-1')

MATCHING_TEMPLATES['clears_qword_at_0_dword_at_8_and_qword_at_0x10'] = _batch_32_template(
    '// Clear a qword, a dword and a qword, in order.',
    '\nstruct qword_dword_qword {\n    uint64_t first;\n    uint32_t second;\n    uint32_t unknown_0xc;\n    uint64_t third;\n};\n',
    'void {symbol}(struct qword_dword_qword *object)\n{{\n    object->first = 0;\n    object->second = 0;\n'
    '    object->third = 0;\n}}\n')

MATCHING_TEMPLATES['clears_byte_at_0x18_then_qwords_at_0x10_8_and_0'] = _batch_32_template(
    '// Clear the byte after three qwords, then the qwords from the last.',
    '\nstruct three_qwords_and_byte {\n    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n    uint8_t fourth;\n};\n',
    'void {symbol}(struct three_qwords_and_byte *object)\n{{\n    object->fourth = 0;\n    object->third = 0;\n'
    '    object->second = 0;\n    object->first = 0;\n}}\n')

MATCHING_TEMPLATES['stores_qword_then_clears_dword_at_0x18_and_qwords_at_0x10_8'] = _batch_32_template(
    '// Store the first qword, then clear the dword after three qwords and the two qwords before it.',
    '\nstruct three_qwords_and_dword {\n    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n    uint32_t fourth;\n};\n',
    'void {symbol}(struct three_qwords_and_dword *object, uint64_t first)\n{{\n    object->first = first;\n'
    '    object->fourth = 0;\n    object->third = 0;\n    object->second = 0;\n}}\n')

MATCHING_TEMPLATES['clears_dwords_at_0_0x10_stores_qword_at_0x18_clears_qword_at_8'] = _batch_32_template(
    '// Clear two dwords, store the last qword, then clear the qword between.',
    '\nstruct dword_qword_dword_qword {\n    uint32_t first;\n    uint32_t unknown_0x4;\n    uint64_t second;\n'
    '    uint32_t third;\n    uint32_t unknown_0x14;\n    uint64_t fourth;\n};\n',
    'void {symbol}(struct dword_qword_dword_qword *object, uint64_t fourth)\n{{\n    object->first = 0;\n'
    '    object->third = 0;\n    object->fourth = fourth;\n    object->second = 0;\n}}\n')

MATCHING_TEMPLATES['stores_qword_and_dword_then_clears_dwords_at_0xc_0x10'] = _batch_32_template(
    '// Store a qword and a dword, then clear the two dwords after them.',
    '\nstruct qword_and_three_dwords {\n    uint64_t first;\n    uint32_t second;\n    uint32_t third;\n    uint32_t fourth;\n};\n',
    'void {symbol}(struct qword_and_three_dwords *object, uint64_t first, uint32_t second)\n{{\n'
    '    object->first = first;\n    object->second = second;\n    object->third = 0;\n    object->fourth = 0;\n}}\n')

MATCHING_TEMPLATES['copies_vectors_at_0x10_0x20_of_second_returning_first'] = _batch_32_template(
    '// Copy the two vectors after the first 16 bytes of the source; return the destination.',
    VECTOR4_SHARED + '\nstruct vector_pair {\n    vector4 first;\n    vector4 second;\n};\n\n'
    'struct vector_pair_source {\n    uint8_t unknown_0x0[0x10];\n    struct vector_pair pair;\n};\n',
    'struct vector_pair *{symbol}(struct vector_pair *destination, const struct vector_pair_source *source)\n{{\n'
    '    destination->first = source->pair.first;\n    destination->second = source->pair.second;\n'
    '    return destination;\n}}\n')

MATCHING_TEMPLATES['true_when_pointers_at_0x40_and_0x10_of_object_at_8_are_null'] = _batch_32_template(
    '// True when the object at 8 holds neither pointer.',
    '\nstruct two_links {\n    uint8_t unknown_0x0[0x10];\n    const void *first;\n    uint8_t unknown_0x18[0x28];\n'
    '    const void *second;\n};\n\nstruct two_links_holder {\n    uint8_t unknown_0x0[0x8];\n    const struct two_links *links;\n};\n',
    'bool {symbol}(const struct two_links_holder *holder)\n{{\n'
    '    return holder->links->second == 0 && holder->links->first == 0;\n}}\n', booleans=True)

MATCHING_TEMPLATES['true_when_object_at_0x20_has_pointer_at_0x10'] = _batch_32_template(
    '// True when the object at 0x20 exists and holds a pointer at 0x10.',
    '\nstruct linked {\n    uint8_t unknown_0x0[0x10];\n    const void *link;\n};\n\n'
    'struct linked_holder {\n    uint8_t unknown_0x0[0x20];\n    const struct linked *object;\n};\n',
    'bool {symbol}(const struct linked_holder *holder)\n{{\n    const struct linked *object = holder->object;\n'
    '    return object && object->link;\n}}\n', booleans=True)

MATCHING_TEMPLATES['qword_at_8_of_object_at_0x10_or_zero'] = _batch_32_template(
    '// The qword at 8 of the object at 0x10, or zero when the holder or the object is missing.',
    '\nstruct qword_record {\n    uint8_t unknown_0x0[0x8];\n    uint64_t value;\n};\n\n'
    'struct qword_record_holder {\n    uint8_t unknown_0x0[0x10];\n    const struct qword_record *record;\n};\n',
    'uint64_t {symbol}(const struct qword_record_holder *holder)\n{{\n    if (holder) {{\n'
    '        const struct qword_record *record = holder->record;\n        if (record)\n            return record->value;\n'
    '    }}\n    return 0;\n}}\n')

MATCHING_TEMPLATES['dword_of_pointer_at_0x10_or_minus_one'] = _batch_32_template(
    '// The dword the pointer at 0x10 points at, or -1 when the holder or the pointer is missing.',
    '\nstruct dword_pointer_holder {\n    uint8_t unknown_0x0[0x10];\n    const uint32_t *value;\n};\n',
    'uint32_t {symbol}(const struct dword_pointer_holder *holder)\n{{\n    if (holder && holder->value)\n'
    '        return *holder->value;\n    return -1;\n}}\n')


def _record_at_0x88_template(kind, result_type, layout, field, missing):
    return _batch_32_template(
        f'// The {kind} of the record at 0x88 of the object at 8, or {missing} without a record.',
        f'\nstruct record_0x88 {{\n{layout}}};\n\nstruct record_0x88_owner {{\n    uint8_t unknown_0x0[0x88];\n'
        '    const struct record_0x88 *record;\n};\n\n'
        'struct record_0x88_holder {\n    uint8_t unknown_0x0[0x8];\n    const struct record_0x88_owner *owner;\n};\n',
        f'{result_type} {{symbol}}(const struct record_0x88_holder *holder)\n{{{{\n'
        '    const struct record_0x88 *record = holder->owner->record;\n'
        f'    return record ? record->{field} : {missing};\n}}}}\n', booleans=result_type == 'uint8_t')


MATCHING_TEMPLATES['dword_of_record_at_0x88_of_object_at_8_or_minus_one'] = _record_at_0x88_template(
    'first dword', 'uint32_t', '    uint32_t first;\n', 'first', '(uint32_t)-1')
MATCHING_TEMPLATES['byte_at_0x1a_of_record_at_0x88_of_object_at_8_or_zero'] = _record_at_0x88_template(
    'byte at 0x1a', 'uint8_t', '    uint8_t unknown_0x0[0x1a];\n    uint8_t value;\n', 'value', '0')

MATCHING_TEMPLATES['takes_pending_byte_at_0x10d'] = _batch_32_template(
    '// Take the pending byte at 0x10d: clear it and report whether it was set.',
    '\nstruct pending_holder {\n    uint8_t unknown_0x0[0x10d];\n    bool pending;\n};\n',
    'bool {symbol}(struct pending_holder *holder)\n{{\n    if (!holder->pending)\n        return false;\n'
    '    holder->pending = false;\n    return true;\n}}\n', booleans=True)

MATCHING_TEMPLATES['negated_flag_from_own_slot_0x80_as_dword'] = _batch_32_template(
    '// One when the flag slot 0x80 of the object\'s own table gives is false, as a dword.',
    FLAG_OBJECT + '\nenum { flag_slot = 0x80 };\n',
    'uint32_t {symbol}(struct flag_object *object)\n{{\n'
    '    return !object->virtual_table[flag_slot / sizeof(flag_method)](object);\n}}\n', booleans=True)

MATCHING_TEMPLATES['wide_text_of_small_buffer_at_0x928'] = _batch_32_template(
    '// The text of the 16-bit string at 0x928: inline while its capacity is under eight, else on the heap.',
    '\nenum { inline_capacity = 8 };\n\nstruct wide_string {\n    union {\n        uint16_t text[inline_capacity];\n'
    '        uint16_t *heap;\n    } buffer;\n    uint64_t size;\n    uint64_t capacity;\n};\n\n'
    'struct wide_string_holder {\n    uint8_t unknown_0x0[0x928];\n    struct wide_string name;\n};\n',
    'const uint16_t *{symbol}(const struct wide_string_holder *holder)\n{{\n'
    '    return holder->name.capacity >= inline_capacity ? holder->name.buffer.heap : holder->name.buffer.text;\n}}\n')

# Batch 41: flags and small fields stored in a dword's bits, notifications of a held object, a small-buffer text, record copies.


def _flag_bit_template(bit, inverted=False):
    flip = ' ^ (1u << flag_bit)' if inverted else ''
    return _batch_32_template(
        f'// Store the flag in bit {bit} of the dword, keeping the other bits' + (', then invert that bit.' if inverted else '.'),
        f'\nenum {{ flag_bit = {bit} }};\n',
        'void {symbol}(uint32_t *bits, bool flag)\n{{\n'
        f'    *bits = ((*bits & ~(1u << flag_bit)) | ((uint32_t)flag << flag_bit)){flip};\n' '}}\n',
        booleans=True)


for _bit in (24, 28, 30, 16, 17, 20, 7, 3, 4):
    MATCHING_TEMPLATES[f'stores_flag_in_bit_{_bit}_of_first_dword'] = _flag_bit_template(_bit)
MATCHING_TEMPLATES['stores_inverted_flag_in_bit_20_of_first_dword'] = _flag_bit_template(20, inverted=True)


def _field_bits_template(shift, width):
    return _batch_32_template(
        f'// Store the low {width} bit(s) of the value at bit {shift} of the dword, keeping the other bits.',
        f'\nenum {{ field_shift = {shift}, field_mask = 0x{(1 << width) - 1:x} }};\n',
        'void {symbol}(uint32_t *bits, uint32_t value)\n{{\n'
        '    *bits = (*bits & ~((uint32_t)field_mask << field_shift)) | ((value & field_mask) << field_shift);\n}}\n')


MATCHING_TEMPLATES['stores_low_bit_in_bit_19_of_first_dword'] = _field_bits_template(19, 1)
MATCHING_TEMPLATES['stores_low_three_bits_at_bit_8_of_first_dword'] = _field_bits_template(8, 3)
MATCHING_TEMPLATES['stores_low_three_bits_at_bit_12_of_first_dword'] = _field_bits_template(12, 3)


def _notify_third_template(slot):
    return _batch_32_template(
        f'// When the third argument holds an object at 0x10, call its slot 0x{slot:x}.',
        '\nstruct notified;\ntypedef void (*notify_method)(struct notified *object);\n\n'
        'struct notified {\n    const notify_method *virtual_table;\n};\n\n'
        'struct notified_holder {\n    uint8_t unknown_0x0[0x10];\n    struct notified *object;\n};\n\n'
        f'enum {{ notify_slot = 0x{slot:x} }};\n',
        'void {symbol}(void *first, void *second, const struct notified_holder *holder)\n{{\n'
        '    if (holder && holder->object)\n'
        '        holder->object->virtual_table[notify_slot / sizeof(notify_method)](holder->object);\n}}\n')


MATCHING_TEMPLATES['calls_slot_0x70_of_object_at_0x10_of_third_when_both_set'] = _notify_third_template(0x70)
MATCHING_TEMPLATES['calls_slot_0x68_of_object_at_0x10_of_third_when_both_set'] = _notify_third_template(0x68)

MATCHING_TEMPLATES['wide_text_of_small_buffer_at_0x508'] = _batch_32_template(
    '// The text of the 16-bit string at 0x508: inline while its capacity is under eight, else on the heap.',
    '\nenum { inline_capacity = 8 };\n\nstruct wide_string {\n    union {\n        uint16_t text[inline_capacity];\n'
    '        uint16_t *heap;\n    } buffer;\n    uint64_t size;\n    uint64_t capacity;\n};\n\n'
    'struct wide_string_holder {\n    uint8_t unknown_0x0[0x508];\n    struct wide_string name;\n};\n',
    'const uint16_t *{symbol}(const struct wide_string_holder *holder)\n{{\n'
    '    return holder->name.capacity >= inline_capacity ? holder->name.buffer.heap : holder->name.buffer.text;\n}}\n')


def _qword_dword_copy_template(at):
    packed = ' __attribute__((packed))' if at % 8 else ''
    return _batch_32_template(
        f'// Copy a qword and the dword after it into the record at 0x{at:x} (the dword first).',
        '\nstruct qword_and_dword {\n    uint64_t qword;\n    uint32_t dword;\n};\n\n'
        f'struct copied_at_0x{at:x} {{\n    uint8_t unknown_0x0[0x{at:x}];\n    uint64_t qword;\n    uint32_t dword;\n}}{packed};\n',
        f'void {{symbol}}(struct copied_at_0x{at:x} *destination, const struct qword_and_dword *source)\n{{{{\n'
        '    destination->dword = source->dword;\n    destination->qword = source->qword;\n}}\n')


for _at in (0x108, 0x114, 0xfc):
    MATCHING_TEMPLATES[f'copies_qword_and_dword_of_second_to_0x{_at:x}'] = _qword_dword_copy_template(_at)

# Batch 42: reads, stores and addresses of entries of arrays held at fixed offsets, a two-dword copy.


def _array_holder(array_at, element):
    padding = f'    uint8_t unknown_0x0[0x{array_at:x}];\n' if array_at else ''
    return f'\nstruct array_holder {{\n{padding}    {element} *entries;\n}};\n'


def _entry_struct(layout):
    return f'\nstruct entry {{\n{layout}}};\n'


QWORD_ENTRY_0x18 = '    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n'
DWORD_ENTRY_0x18 = '    uint64_t first;\n    uint64_t second;\n    uint32_t third;\n    uint32_t fourth;\n'


def _entry_read_template(array_at, layout, field, result_type, index_type='int32_t'):
    return _batch_32_template(
        f'// The {field} field of entry INDEX of the array at 0x{array_at:x}.',
        _entry_struct(layout) + _array_holder(array_at, 'struct entry'),
        f'{result_type} {{symbol}}(const struct array_holder *holder, {index_type} index)\n{{{{\n'
        f'    return holder->entries[index].{field};\n}}}}\n')


def _entry_store_template(array_at, layout, field, value_type):
    return _batch_32_template(
        f'// Store the value as the {field} field of entry INDEX of the array at 0x{array_at:x}.',
        _entry_struct(layout) + _array_holder(array_at, 'struct entry'),
        f'void {{symbol}}(struct array_holder *holder, int32_t index, {value_type} value)\n{{{{\n'
        f'    holder->entries[index].{field} = value;\n}}}}\n')


def _entry_address_template(array_at, entry_bytes, index_type='int32_t'):
    return _batch_32_template(
        f'// The address of entry INDEX of the array of 0x{entry_bytes:x}-byte entries at 0x{array_at:x}.',
        f'\nstruct entry {{\n    uint8_t unknown_0x0[0x{entry_bytes:x}];\n}};\n' + _array_holder(array_at, 'struct entry'),
        f'struct entry *{{symbol}}(const struct array_holder *holder, {index_type} index)\n{{{{\n'
        '    return &holder->entries[index];\n}}\n')


def _element_template(array_at, element, index_type):
    return _batch_32_template(
        f'// Element INDEX of the array at 0x{array_at:x}.',
        _array_holder(array_at, element),
        f'{element} {{symbol}}(const struct array_holder *holder, {index_type} index)\n{{{{\n'
        '    return holder->entries[index];\n}}\n')


def _element_store_template(array_at, element):
    return _batch_32_template(
        f'// Store the value as element INDEX of the array at 0x{array_at:x}.',
        _array_holder(array_at, element),
        f'void {{symbol}}(struct array_holder *holder, int32_t index, {element} value)\n{{{{\n'
        '    holder->entries[index] = value;\n}}\n')


MATCHING_TEMPLATES.update({
    'qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': _entry_read_template(0, QWORD_ENTRY_0x18, 'third', 'uint64_t'),
    'qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0': _entry_read_template(0, QWORD_ENTRY_0x18, 'second', 'uint64_t'),
    'stores_qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': _entry_store_template(0, QWORD_ENTRY_0x18, 'third', 'uint64_t'),
    'dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': _entry_read_template(0, DWORD_ENTRY_0x18, 'third', 'uint32_t'),
    'stores_dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': _entry_store_template(0, DWORD_ENTRY_0x18, 'third', 'uint32_t'),
    'qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0x10': _entry_read_template(0x10, QWORD_ENTRY_0x18, 'second', 'uint64_t'),
    'qword_at_0_of_entry_at_signed_index_in_0x18_byte_array_at_0x10': _entry_read_template(0x10, QWORD_ENTRY_0x18, 'first', 'uint64_t'),
    'address_of_entry_at_signed_index_in_0x30_byte_array_at_0': _entry_address_template(0, 0x30),
    'address_of_entry_at_signed_index_in_0x18_byte_array_at_0': _entry_address_template(0, 0x18),
    'address_of_entry_at_signed_index_in_0x28_byte_array_at_8': _entry_address_template(0x8, 0x28),
    'stores_word_at_signed_index_in_array_at_0x10': _element_store_template(0x10, 'uint16_t'),
    'stores_dword_at_signed_index_in_array_at_0x10': _element_store_template(0x10, 'uint32_t'),
    'qword_at_signed_index_in_array_at_0x20': _element_template(0x20, 'uint64_t', 'int32_t'),
    'qword_at_signed_index_in_array_at_0x18': _element_template(0x18, 'uint64_t', 'int32_t'),
    'qword_at_unsigned_index_in_array_at_0x40': _element_template(0x40, 'uint64_t', 'uint32_t'),
    'qword_at_unsigned_index_in_array_at_0x18': _element_template(0x18, 'uint64_t', 'uint32_t'),
    'qword_at_unsigned_index_in_array_at_0x10': _element_template(0x10, 'uint64_t', 'uint32_t'),
    'address_of_entry_at_unsigned_index_in_0x10_byte_array_at_8': _entry_address_template(0x8, 0x10, 'uint32_t'),
})

MATCHING_TEMPLATES['copies_two_dwords_from_second_to_first'] = _batch_32_template(
    '// Copy two dwords, one at a time.',
    '\nstruct two_dwords {\n    uint32_t first;\n    uint32_t second;\n};\n',
    'void {symbol}(struct two_dwords *destination, const struct two_dwords *source)\n{{\n'
    '    destination->first = source->first;\n    destination->second = source->second;\n}}\n')

# Batch 43: record copies, low-bit fields, compares and tests of fields, guarded reads through a held pointer.

for _at in (0x14, 0x20, 0x40):
    MATCHING_TEMPLATES[f'copies_qword_and_dword_of_second_to_0x{_at:x}'] = _qword_dword_copy_template(_at)

MATCHING_TEMPLATES['stores_low_two_bits_at_bit_0_of_first_dword'] = _field_bits_template(0, 2)
MATCHING_TEMPLATES['stores_low_three_bits_at_bit_0_of_first_dword'] = _field_bits_template(0, 3)

MATCHING_TEMPLATES['stores_upper_half_mask_qword'] = _batch_32_template(
    '// Store the mask of the upper 32 bits of a qword.',
    '\n#define UPPER_HALF_MASK 0xffffffff00000000ull\n',
    'void {symbol}(uint64_t *mask)\n{{\n    *mask = UPPER_HALF_MASK;\n}}\n')

MATCHING_TEMPLATES['dword_at_0x98_below_dword_at_0x88'] = _batch_32_template(
    '// Whether the count at 0x98 is still below the limit at 0x88.',
    '\nstruct counted {\n    uint8_t unknown_0x0[0x88];\n    uint32_t limit;\n    uint8_t unknown_0x8c[0xc];\n    uint32_t count;\n};\n',
    'bool {symbol}(const struct counted *object)\n{{\n    return object->count < object->limit;\n}}\n', booleans=True)

MATCHING_TEMPLATES['dword_at_0x124_is_one'] = _batch_32_template(
    '// Whether the dword at 0x124 is one.',
    '\nstruct state_at_0x124 {\n    uint8_t unknown_0x0[0x124];\n    int32_t state;\n};\n',
    'bool {symbol}(const struct state_at_0x124 *object)\n{{\n    return object->state == 1;\n}}\n', booleans=True)

MATCHING_TEMPLATES['pointer_at_0x18_set_as_dword'] = _batch_32_template(
    '// One when the pointer at 0x18 is set, as a dword.',
    '\nstruct link_at_0x18 {\n    uint8_t unknown_0x0[0x18];\n    const void *link;\n};\n',
    'uint32_t {symbol}(const struct link_at_0x18 *object)\n{{\n    return object->link != 0;\n}}\n')

MATCHING_TEMPLATES['sets_byte_at_0xc_returning_whether_it_was_set'] = _batch_32_template(
    '// Set the byte at 0xc once: true when it was already set.',
    '\nstruct once {\n    uint8_t unknown_0x0[0xc];\n    bool done;\n};\n',
    'bool {symbol}(struct once *object)\n{{\n    if (object->done)\n        return true;\n    object->done = true;\n'
    '    return false;\n}}\n', booleans=True)

MATCHING_TEMPLATES['signed_dword_at_0x24_when_byte_at_0x20_set_else_zero'] = _batch_32_template(
    '// The dword at 0x24, sign-extended, while the byte at 0x20 is set; else zero.',
    '\nstruct optional_dword {\n    uint8_t unknown_0x0[0x20];\n    bool present;\n    uint8_t unknown_0x21[0x3];\n    int32_t value;\n};\n',
    'int64_t {symbol}(const struct optional_dword *object)\n{{\n    return object->present ? object->value : 0;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['qword_at_0x60_when_pointer_at_0x40_set_else_zero'] = _batch_32_template(
    '// The qword at 0x60 while the pointer at 0x40 is set; else zero.',
    '\nstruct optional_qword {\n    uint8_t unknown_0x0[0x40];\n    const void *present;\n    uint8_t unknown_0x48[0x18];\n'
    '    uint64_t value;\n};\n',
    'uint64_t {symbol}(const struct optional_qword *object)\n{{\n    return object->present ? object->value : 0;\n}}\n')


def _guarded_field_template(holder_at, field_at, field_type, missing):
    padding = f'    uint8_t unknown_0x0[0x{holder_at:x}];\n' if holder_at else ''
    field_padding = f'    uint8_t unknown_0x0[0x{field_at:x}];\n' if field_at else ''
    return _batch_32_template(
        f'// The {field_type} at 0x{field_at:x} of the object at 0x{holder_at:x}, or {missing} without one.',
        f'\nstruct guarded_target {{\n{field_padding}    {field_type} value;\n}};\n\n'
        f'struct guarded_holder {{\n{padding}    const struct guarded_target *target;\n}};\n',
        f'{field_type} {{symbol}}(const struct guarded_holder *holder)\n{{{{\n'
        f'    return holder->target ? holder->target->value : {missing};\n}}}}\n')


MATCHING_TEMPLATES['dword_at_0x28_of_object_at_0x28_or_zero'] = _guarded_field_template(0x28, 0x28, 'uint32_t', '0')
MATCHING_TEMPLATES['qword_at_8_of_object_at_0x70_or_zero'] = _guarded_field_template(0x70, 0x8, 'uint64_t', '0')
MATCHING_TEMPLATES['qword_at_8_of_object_at_8_or_zero'] = _guarded_field_template(0x8, 0x8, 'uint64_t', '0')
MATCHING_TEMPLATES['dword_at_0xc_of_object_at_0_or_minus_one'] = _guarded_field_template(0, 0xc, 'int32_t', '-1')
MATCHING_TEMPLATES['dword_at_8_of_object_at_0_or_minus_one'] = _guarded_field_template(0, 0x8, 'int32_t', '-1')

# Batch 44: held-object calls, a counter with a reset, guarded tests and reads, record clears, vectors, a float compare.

MATCHING_TEMPLATES['calls_slot_0x160_of_object_at_8_when_set'] = _batch_32_template(
    '// Call slot 0x160 of the object at 8 when there is one.',
    '\nstruct notified;\ntypedef void (*notify_method)(struct notified *object);\n\n'
    'struct notified {\n    const notify_method *virtual_table;\n};\n\n'
    'struct notified_holder {\n    uint8_t unknown_0x0[0x8];\n    struct notified *object;\n};\n\n'
    'enum { notify_slot = 0x160 };\n',
    'void {symbol}(const struct notified_holder *holder)\n{{\n    struct notified *object = holder->object;\n'
    '    if (object)\n        object->virtual_table[notify_slot / sizeof(notify_method)](object);\n}}\n')

MATCHING_TEMPLATES['result_of_slot_0x28_of_object_at_0x18_or_zero'] = _held_result_template(0x18, 0x28, 'uint64_t', '0')

MATCHING_TEMPLATES['counts_dword_at_0xc_or_resets_it_to_8'] = _batch_32_template(
    '// Reset the count to eight while the reset byte is set; else count up and mark it counted.',
    '\nenum { reset_count = 8 };\n\nstruct counter {\n    uint8_t unknown_0x0[0xc];\n    int32_t count;\n'
    '    uint8_t unknown_0x10[0x8];\n    bool counted;\n    uint8_t unknown_0x19[0x27];\n    bool reset;\n};\n',
    'void {symbol}(struct counter *object)\n{{\n    if (object->reset) {{\n        object->count = reset_count;\n'
    '        return;\n    }}\n    object->count++;\n    object->counted = true;\n}}\n', booleans=True)

MATCHING_TEMPLATES['true_when_object_at_0x28_has_byte_at_0x20_set'] = _batch_32_template(
    '// True when the object at 0x28 exists and its byte at 0x20 is set.',
    '\nstruct flagged {\n    uint8_t unknown_0x0[0x20];\n    uint8_t flag;\n};\n\n'
    'struct flagged_holder {\n    uint8_t unknown_0x0[0x28];\n    const struct flagged *object;\n};\n',
    'bool {symbol}(const struct flagged_holder *holder)\n{{\n    return holder->object && holder->object->flag;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['true_when_pointer_at_0_set_and_word_at_0xc_nonzero'] = _batch_32_template(
    '// True when the pointer at 0 is set and the count at 0xc is nonzero.',
    '\nstruct counted_buffer {\n    const void *data;\n    uint32_t unknown_0x8;\n    uint16_t count;\n};\n',
    'bool {symbol}(const struct counted_buffer *buffer)\n{{\n    return buffer->data && buffer->count;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['address_at_dword_offset_0xc_of_object_at_0x10_or_null'] = _batch_32_template(
    '// The object at 0x10 plus the byte offset it stores at 0xc, or null without an object.',
    '\nstruct offset_block {\n    uint8_t unknown_0x0[0xc];\n    uint32_t offset;\n};\n\n'
    'struct offset_block_holder {\n    uint8_t unknown_0x0[0x10];\n    const struct offset_block *block;\n};\n',
    'const uint8_t *{symbol}(const struct offset_block_holder *holder)\n{{\n    const struct offset_block *block = holder->block;\n'
    '    return block ? (const uint8_t *)block + block->offset : 0;\n}}\n')

MATCHING_TEMPLATES['dword_at_0x1c_of_object_at_8_or_minus_one'] = _guarded_field_template(0x8, 0x1c, 'int32_t', '-1')
MATCHING_TEMPLATES['dword_at_4_of_object_at_8_or_minus_one'] = _guarded_field_template(0x8, 0x4, 'int32_t', '-1')

MATCHING_TEMPLATES['clears_qwords_at_0x10_and_8_returning_true'] = _batch_32_template(
    '// Clear the qwords at 0x10 and 8; report success.',
    '\nstruct three_qwords {\n    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n};\n',
    'bool {symbol}(struct three_qwords *object)\n{{\n    object->third = 0;\n    object->second = 0;\n    return true;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['clears_qword_at_0_dword_at_8_and_byte_at_0xc'] = _batch_32_template(
    '// Clear a qword, a dword and a byte, in order.',
    '\nstruct qword_dword_byte {\n    uint64_t first;\n    uint32_t second;\n    uint8_t third;\n};\n',
    'void {symbol}(struct qword_dword_byte *object)\n{{\n    object->first = 0;\n    object->second = 0;\n'
    '    object->third = 0;\n}}\n')

MATCHING_TEMPLATES['stores_qword_then_clears_qwords_at_0x10_and_8'] = _batch_32_template(
    '// Store the first qword, then clear the third and the second.',
    '\nstruct three_qwords {\n    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n};\n',
    'void {symbol}(struct three_qwords *object, uint64_t first)\n{{\n    object->first = first;\n    object->third = 0;\n'
    '    object->second = 0;\n}}\n')

MATCHING_TEMPLATES['copies_two_vectors_of_second_to_0x10_and_0x20'] = _batch_32_template(
    '// Copy a pair of vectors into the record at 0x10 (both read before either is stored).',
    VECTOR4_SHARED + '\nstruct vector_pair {\n    vector4 first;\n    vector4 second;\n};\n\n'
    'struct vector_pair_record {\n    uint8_t unknown_0x0[0x10];\n    struct vector_pair pair;\n};\n',
    'void {symbol}(struct vector_pair_record *record, const struct vector_pair *source)\n{{\n'
    '    vector4 first = source->first;\n    vector4 second = source->second;\n    record->pair.second = second;\n'
    '    record->pair.first = first;\n}}\n')

MATCHING_TEMPLATES['vector_of_floats_at_0x14_0x18_and_0x1c'] = _batch_32_template(
    '// The three floats at 0x14 as a vector, w zero.',
    VECTOR4_SHARED + '\nstruct three_floats {\n    uint8_t unknown_0x0[0x14];\n    float x;\n    float y;\n    float z;\n};\n',
    'vector4 {symbol}(const struct three_floats *object)\n{{\n    return (vector4){{object->x, object->y, object->z, 0}};\n}}\n')

MATCHING_TEMPLATES['result_of_own_slot_0x58_above_two'] = _batch_32_template(
    '// Whether slot 0x58 of the object\'s own table gives more than two.',
    '\nstruct counted_object;\ntypedef int32_t (*count_method)(struct counted_object *object);\n\n'
    'struct counted_object {\n    const count_method *virtual_table;\n};\n\nenum { count_slot = 0x58, count_limit = 2 };\n',
    'bool {symbol}(struct counted_object *object)\n{{\n'
    '    return object->virtual_table[count_slot / sizeof(count_method)](object) > count_limit;\n}}\n', booleans=True)

MATCHING_TEMPLATES['floats_at_8_and_0xc_equal_as_dword'] = _batch_32_template(
    '// One when the floats at 8 and 0xc compare equal, as a dword.',
    '\nstruct float_pair {\n    uint8_t unknown_0x0[0x8];\n    float first;\n    float second;\n};\n',
    'uint32_t {symbol}(const struct float_pair *pair)\n{{\n    return pair->first == pair->second;\n}}\n')

# Batch 45: values written to a text sink, a release through the owner, a read chosen by a version, a list search,
# flags of a float or a count, a call through a pointer to member function.

def _sink_value_template(header, record_fields, value_type, text_expression, argument_expression, wide):
    """A text-sink write (TEXT_SINK): load the sink's write slot first, then the text and the value
    the record points at, and pass both to the variadic write."""
    shared = (WIDE_STRING_READER if wide else STDINT) + TEXT_SINK + (
        '\nstruct record {\n' + record_fields + f'    const {value_type} *value;\n}};\n')
    text = ('    const uint16_t *text = wide_string_text(&record->string);\n' if wide
            else '    const uint16_t *text = record->text;\n')
    return {'header': header + '\n', 'shared': shared,
            'single': ('uint64_t {symbol}(const struct record *record, struct sink *sink)\n{{\n'
                       '    write_method write = sink->virtual_table[write_slot / sizeof(write_method)];\n'
                       + text + f'    return write(sink, text, {argument_expression});\n}}}}\n')}


_NARROW_SINK_FIELDS = '    uint8_t unknown_0x0[0x18];\n    const uint16_t *text;\n'
_WIDE_SINK_FIELDS = '    uint8_t unknown_0x0[0x20];\n    struct wide_string string;\n    uint8_t unknown_0x40[0x10];\n'

MATCHING_TEMPLATES['writes_dword_through_0x20_with_text_at_0x18_to_sink'] = _sink_value_template(
    '// Write the text at 0x18 and the dword at 0x20 points at to the sink (its slot 0x90).',
    _NARROW_SINK_FIELDS, 'int32_t', 'record->text', '*record->value', False)
MATCHING_TEMPLATES['writes_qword_through_0x50_with_wide_string_at_0x20_to_sink'] = _sink_value_template(
    '// Write the wide string at 0x20 and the qword at 0x50 points at to the sink (its slot 0x90).',
    _WIDE_SINK_FIELDS, 'uint64_t', '', '*record->value', True)
MATCHING_TEMPLATES['writes_dword_through_0x50_with_wide_string_at_0x20_to_sink'] = _sink_value_template(
    '// Write the wide string at 0x20 and the dword at 0x50 points at to the sink (its slot 0x90).',
    _WIDE_SINK_FIELDS, 'int32_t', '', '*record->value', True)
MATCHING_TEMPLATES['writes_byte_through_0x50_with_wide_string_at_0x20_to_sink'] = _sink_value_template(
    '// Write the wide string at 0x20 and the byte at 0x50 points at to the sink (its slot 0x90).',
    _WIDE_SINK_FIELDS, 'uint8_t', '', '*record->value', True)

MATCHING_TEMPLATES['releases_item_at_0x10_through_slot_0x70_of_owner_at_8'] = _batch_32_template(
    '// With both an owner and an item, give the item back to the owner (its slot 0x70) and forget it.',
    '\nstruct owner;\ntypedef void (*release_method)(struct owner *owner, void *item);\n\n'
    'struct owner {\n    const release_method *virtual_table;\n};\n\n'
    'struct owned_item {\n    uint8_t unknown_0x0[0x8];\n    struct owner *owner;\n    void *item;\n};\n\n'
    'enum { release_slot = 0x70 };\n',
    'void {symbol}(struct owned_item *held)\n{{\n    struct owner *owner = held->owner;\n'
    '    if (owner && held->item) {{\n'
    '        owner->virtual_table[release_slot / sizeof(release_method)](owner, held->item);\n'
    '        held->item = 0;\n    }}\n}}\n')

MATCHING_TEMPLATES['dword_of_record_chosen_by_version_or_zero'] = _batch_32_template(
    '// From version 3 on the value is in the current record (its dword at 0xc); before, in the old one (at 0x28).',
    '\nenum { current_records_version = 3 };\n\n'
    'struct current_record {\n    uint8_t unknown_0x0[0xc];\n    int32_t value;\n};\n\n'
    'struct old_record {\n    uint8_t unknown_0x0[0x28];\n    int32_t value;\n};\n\n'
    'struct versioned_object {\n    uint8_t unknown_0x0[0x70];\n    const struct old_record *old_record;\n'
    '    uint8_t unknown_0x78[0x40];\n    const struct current_record *current_record;\n};\n\n'
    'struct version_context {\n    uint8_t unknown_0x0[0x88];\n    const uint32_t *version;\n};\n\n'
    'struct versioned_holder {\n    uint8_t unknown_0x0[0x8];\n    const struct version_context *context;\n'
    '    const struct versioned_object *object;\n};\n',
    'int32_t {symbol}(const struct versioned_holder *holder)\n{{\n'
    '    const struct versioned_object *object = holder->object;\n    if (!object)\n        return 0;\n'
    '    if (*holder->context->version >= current_records_version)\n        return object->current_record->value;\n'
    '    return object->old_record->value;\n}}\n')

MATCHING_TEMPLATES['true_when_list_at_0x10_holds_dword_pair'] = _batch_32_template(
    '// Walk the circular list from its head; true when an entry points at the pair (first, second).',
    '\nstruct dword_pair {\n    int32_t first;\n    int32_t second;\n};\n\n'
    'struct pair_node {\n    struct pair_node *next;\n    struct pair_node *previous;\n    const struct dword_pair *pair;\n};\n\n'
    'struct pair_list_holder {\n    uint8_t unknown_0x0[0x10];\n    struct pair_node *head;\n};\n',
    'bool {symbol}(const struct pair_list_holder *holder, int32_t first, int32_t second)\n{{\n'
    '    struct pair_node *head = holder->head;\n'
    '    for (struct pair_node *node = head->next; node != head; node = node->next)\n'
    '        if (node->pair->first == first && node->pair->second == second)\n            return true;\n'
    '    return false;\n}}\n', booleans=True)


def _float_flags_template(set_bits, indexed):
    """Flags of a value set: above one entry, the count shifted left by four with SET_BITS set; else
    4 when its float (at the index, or the first) is nonzero or NaN, else 0."""
    parameters = ', uint32_t index' if indexed else ''
    element = 'floats[index]' if indexed else 'floats[0]'
    return _batch_32_template(
        f'// Above one entry: the count with flags {set_bits}; else whether the float is nonzero.',
        f'\nenum {{ count_shift = 4, many_values = 2, many_flags = {set_bits}, nonzero_flag = 4 }};\n\n'
        'struct float_values {\n    uint8_t unknown_0x0[0x10];\n    const float *floats;\n    int32_t count;\n};\n',
        'uint32_t {symbol}(const struct float_values *values' + parameters + ')\n{{\n'
        '    if (values->count < many_values) {{\n        const float *floats = values->floats;\n'
        f'        return {element} == 0.0f ? 0 : nonzero_flag;\n    }}}}\n'
        '    return (values->count << count_shift) | many_flags;\n}}\n')


MATCHING_TEMPLATES['flags_of_indexed_float_at_0x10_or_count_at_0x18_with_0xc'] = _float_flags_template('0xc', True)
MATCHING_TEMPLATES['flags_of_indexed_float_at_0x10_or_count_at_0x18_with_4'] = _float_flags_template('0x4', True)
MATCHING_TEMPLATES['flags_of_first_float_at_0x10_or_count_at_0x18_with_0xc'] = _float_flags_template('0xc', False)
MATCHING_TEMPLATES['flags_of_first_float_at_0x10_or_count_at_0x18_with_4'] = _float_flags_template('0x4', False)

MATCHING_TEMPLATES['calls_method_at_8_on_object_at_0x20'] = {
    'header': '// Call the bound member function (pointer to member at 8) on the bound object (at 0x20).\n',
    'suffix': '.cpp',
    'shared': (STDINT + '\nstruct Target;\ntypedef void (Target::*Method)();\n\n'
               'struct MethodBinding {\n    uint64_t unknown_0x0;\n    Method method;\n    uint64_t unknown_0x18;\n'
               '    Target *target;\n};\n'),
    'single': ('extern "C" void {symbol}(const MethodBinding *binding)\n{{\n'
               '    (binding->target->*binding->method)();\n}}\n'),
}

# Batch 46: a compare, record fills, guarded reads through held objects, entries of arrays by index or key,
# a fill loop, float flags.

MATCHING_TEMPLATES['low_dword_of_second_at_most_dword_at_0xc'] = _batch_32_template(
    '// Whether the value (its low 32 bits, signed) is at most the limit at 0xc.',
    '\nstruct signed_limit {\n    uint8_t unknown_0x0[0xc];\n    int32_t limit;\n};\n',
    'bool {symbol}(const struct signed_limit *object, int64_t value)\n{{\n    return (int32_t)value <= object->limit;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['clears_record_with_minimums_at_0xc_and_0x18'] = _batch_32_template(
    '// Clear the record, its two lowest-so-far values set to the smallest int32 and int64.',
    '\n#define SMALLEST_INT32 (-0x7fffffff - 1)\n#define SMALLEST_INT64 (-0x7fffffffffffffffLL - 1)\n\n'
    'struct minimum_record {\n    uint64_t first;\n    uint32_t second;\n    int32_t lowest;\n    uint64_t third;\n'
    '    int64_t lowest_wide;\n};\n',
    'void {symbol}(struct minimum_record *record)\n{{\n    record->first = 0;\n    record->second = 0;\n'
    '    record->lowest = SMALLEST_INT32;\n    record->third = 0;\n    record->lowest_wide = SMALLEST_INT64;\n}}\n')

MATCHING_TEMPLATES['clears_four_qwords_then_stores_second_twice_and_third'] = _batch_32_template(
    '// Clear the four qwords, then store the value in the second and third and the count in the fourth.',
    '\nstruct four_qwords {\n    uint64_t first;\n    uint64_t second;\n    uint64_t third;\n    union {\n'
    '        uint64_t whole;\n        uint32_t count;\n    } fourth;\n};\n',
    'void {symbol}(struct four_qwords *record, uint64_t value, uint32_t count)\n{{\n    record->fourth.whole = 0;\n'
    '    record->third = 0;\n    record->second = 0;\n    record->first = 0;\n    record->third = value;\n'
    '    record->second = value;\n    record->fourth.count = count;\n}}\n')

MATCHING_TEMPLATES['stores_float_at_0x14_and_source_float_at_0x20_resetting_unless_positive'] = _batch_32_template(
    '// Store the value and the source\'s amount; an amount that is not positive also resets the start and the amount.',
    '\nstruct float_source {\n    uint8_t unknown_0x0[0x8];\n    float amount;\n};\n\n'
    'struct float_target {\n    uint8_t unknown_0x0[0x10];\n    float start;\n    float value;\n    uint8_t unknown_0x18[0x8];\n'
    '    float amount;\n};\n',
    'void {symbol}(struct float_target *target, float value, const struct float_source *source)\n{{\n'
    '    target->value = value;\n    float amount = source->amount;\n    target->amount = amount;\n'
    '    if (amount <= 0.0f) {{\n        target->start = value;\n        target->amount = 0;\n    }}\n}}\n')

MATCHING_TEMPLATES['qword_at_0x130_of_object_at_8_else_0x108_of_object_at_0x10'] = _batch_32_template(
    '// The first object\'s value when there is one, else the second\'s, else zero.',
    '\nstruct first_source {\n    uint8_t unknown_0x0[0x130];\n    uint64_t value;\n};\n\n'
    'struct second_source {\n    uint8_t unknown_0x0[0x108];\n    uint64_t value;\n};\n\n'
    'struct two_sources {\n    uint8_t unknown_0x0[0x8];\n    const struct first_source *first;\n'
    '    const struct second_source *second;\n};\n',
    'uint64_t {symbol}(const struct two_sources *sources)\n{{\n    if (sources->first)\n        return sources->first->value;\n'
    '    if (sources->second)\n        return sources->second->value;\n    return 0;\n}}\n')

MATCHING_TEMPLATES['stores_byte_0x13e_and_tests_of_byte_0x13d_and_bit_9_of_word_0x158'] = _batch_32_template(
    '// Copy the kind, whether the mode is two, and flag bit 9.',
    '\nenum { wanted_mode = 2, flag_bit = 9 };\n\n'
    'struct mode_source {\n    uint8_t unknown_0x0[0x13d];\n    uint8_t mode;\n    uint8_t kind;\n'
    '    uint8_t unknown_0x13f[0x19];\n    uint16_t flags;\n};\n\n'
    'struct mode_summary {\n    uint32_t kind;\n    bool mode_two;\n    uint8_t flag;\n};\n',
    'void {symbol}(struct mode_summary *summary, const struct mode_source *source)\n{{\n    summary->kind = source->kind;\n'
    '    summary->mode_two = source->mode == wanted_mode;\n    summary->flag = (source->flags >> flag_bit) & 1;\n}}\n',
    booleans=True)

MATCHING_TEMPLATES['qword_at_0xc8_of_entry_in_0xd8_byte_array_at_0x28_or_zero'] = _batch_32_template(
    '// The value of entry INDEX when the index is in range, else zero.',
    '\nstruct valued_entry {\n    uint8_t unknown_0x0[0xc8];\n    uint64_t value;\n    uint8_t unknown_0xd0[0x8];\n};\n\n'
    'struct valued_entries {\n    uint8_t unknown_0x0[0x20];\n    int32_t count;\n    uint32_t unknown_0x24;\n'
    '    const struct valued_entry *entries;\n};\n',
    'uint64_t {symbol}(const struct valued_entries *array, int32_t index)\n{{\n    if (index < 0)\n        return 0;\n'
    '    if (index >= array->count)\n        return 0;\n    return array->entries[index].value;\n}}\n')

MATCHING_TEMPLATES['address_of_entry_in_0x140_byte_array_at_0x90_or_null'] = _batch_32_template(
    '// Entry INDEX when the index is in range, else null.',
    '\nstruct large_entry {\n    uint8_t unknown_0x0[0x140];\n};\n\n'
    'struct large_entries {\n    uint8_t unknown_0x0[0x90];\n    struct large_entry *entries;\n    int32_t count;\n};\n',
    'struct large_entry *{symbol}(struct large_entries *array, int32_t index)\n{{\n    if (index < 0)\n        return 0;\n'
    '    if (index >= array->count)\n        return 0;\n    return &array->entries[index];\n}}\n')

MATCHING_TEMPLATES['fills_12_byte_entries_with_minus_one_and_two_zeros'] = _batch_32_template(
    '// Reset COUNT entries: no identifier, nothing in either field.',
    '\nenum { no_identifier = -1 };\n\nstruct identified_entry {\n    int32_t identifier;\n    int32_t first;\n'
    '    int32_t second;\n};\n',
    'void {symbol}(void *unused, struct identified_entry *entries, uint32_t count)\n{{\n'
    '    for (uint32_t index = 0; index < count; ++index) {{\n        entries[index].identifier = no_identifier;\n'
    '        entries[index].first = 0;\n        entries[index].second = 0;\n    }}\n}}\n')

MATCHING_TEMPLATES['flags_of_floats_at_8_and_0xc_or_0xc_when_unequal'] = _batch_32_template(
    '// Unequal values: both flags; equal ones: the nonzero flag when they are not zero.',
    '\nenum { unequal_flags = 0xc, nonzero_shift = 2 };\n\nstruct float_pair {\n    uint8_t unknown_0x0[0x8];\n'
    '    float first;\n    float second;\n};\n',
    'uint32_t {symbol}(const struct float_pair *pair)\n{{\n    if (pair->first == pair->second)\n'
    '        return (pair->first != 0.0f) << nonzero_shift;\n    return unequal_flags;\n}}\n')

MATCHING_TEMPLATES['count_at_0xa8_positive_clearing_first_and_giving_count'] = _batch_32_template(
    '// With a positive count: clear the first output (it may be the object), give the count, succeed.',
    '\nstruct counted_object {\n    uint8_t unknown_0x0[0xa8];\n    int32_t count;\n};\n',
    'bool {symbol}(const struct counted_object *object, void *first, int64_t *count)\n{{\n    if (object->count <= 0)\n'
    '        return false;\n    __builtin_memset(first, 0, sizeof(uint64_t));\n    if (count)\n        *count = object->count;\n'
    '    return true;\n}}\n', booleans=True)

MATCHING_TEMPLATES['entry_with_dword_key_in_0x18_byte_entries_at_0x38_or_null'] = _batch_32_template(
    '// The first entry with the key, or null.',
    '\nstruct keyed_entry {\n    int32_t key;\n    uint8_t unknown_0x4[0x14];\n};\n\n'
    'struct keyed_entries {\n    uint8_t unknown_0x0[0x38];\n    struct keyed_entry *begin;\n    struct keyed_entry *end;\n};\n',
    'struct keyed_entry *{symbol}(struct keyed_entries *entries, int32_t key)\n{{\n    struct keyed_entry *entry = entries->begin;\n'
    '    while (entry != entries->end)\n        if ((entry++)->key == key)\n            return entry - 1;\n    return 0;\n}}\n')

MATCHING_TEMPLATES['entry_with_qword_at_8_matching_in_pointers_at_0x18_or_null'] = _batch_32_template(
    '// The first entry whose key matches, or null.',
    '\nstruct keyed_object {\n    uint64_t unknown_0x0;\n    uint64_t key;\n};\n\n'
    'struct keyed_objects {\n    uint8_t unknown_0x0[0x18];\n    struct keyed_object **begin;\n    struct keyed_object **end;\n};\n',
    'struct keyed_object *{symbol}(struct keyed_objects *objects, uint64_t key)\n{{\n'
    '    struct keyed_object **entry = objects->begin;\n    for (;;) {{\n        if (entry == objects->end)\n            return 0;\n'
    '        struct keyed_object *object = *entry++;\n        if (object->key == key)\n            return object;\n    }}\n}}\n')


def _keyed_array_template(entry_size):
    """The first of COUNT entries (32-bit index) of ENTRY_SIZE bytes whose first dword is the key."""
    padding = f'    uint8_t unknown_0x4[0x{entry_size - 4:x}];\n'
    return _batch_32_template(
        '// The first of the entries with the key, or null.',
        '\nstruct keyed_record {\n    int32_t key;\n' + padding + '};\n',
        'struct keyed_record *{symbol}(void *unused, struct keyed_record *records, uint64_t count, int32_t key)\n{{\n'
        '    for (uint32_t index = 0; index < count;) {{\n        struct keyed_record *record = &records[index];\n'
        '        ++index;\n        if (record->key == key)\n            return record;\n    }}\n    return 0;\n}}\n')


MATCHING_TEMPLATES['entry_with_dword_key_in_8_byte_array_or_null'] = _keyed_array_template(0x8)
MATCHING_TEMPLATES['entry_with_dword_key_in_0x18_byte_array_or_null'] = _keyed_array_template(0x18)
MATCHING_TEMPLATES['entry_with_dword_key_in_0x78_byte_array_or_null'] = _keyed_array_template(0x78)

MATCHING_TEMPLATES['block_at_slot_0x68_of_entry_in_object_at_8'] = _batch_32_template(
    '// The block an entry\'s slot names.',
    '\nstruct block {\n    uint8_t unknown_0x0[0x80];\n};\n\n'
    'struct slotted_entry {\n    uint8_t unknown_0x0[0x68];\n    int32_t slot;\n    uint8_t unknown_0x6c[0x24];\n};\n\n'
    'struct block_owner {\n    uint8_t unknown_0x0[0x20];\n    const struct slotted_entry *entries;\n'
    '    uint8_t unknown_0x28[0xb8];\n    struct block *blocks;\n};\n\n'
    'struct block_owner_holder {\n    uint8_t unknown_0x0[0x8];\n    const struct block_owner *owner;\n};\n',
    'struct block *{symbol}(const struct block_owner_holder *holder, int32_t index)\n{{\n'
    '    const struct block_owner *owner = holder->owner;\n    return owner->blocks + owner->entries[index].slot;\n}}\n')


# Batch 47: calls through virtual tables (guarded, chained, with results stored or compared), readers that
# advance a position, a bit-field pack, a bound member function, a byte search.


def _plain_template(header, shared, single, booleans=False):
    """A _batch_32_template whose function is written with plain braces; {symbol} names it."""
    escaped = single.replace('{', '{{').replace('}', '}}').replace('{{symbol}}', '{symbol}')
    return _batch_32_template(header, shared, escaped, booleans)


MATCHING_TEMPLATES['calls_slot_0x10_then_slot_0x20_of_object_at_0x10_and_clears_0x20'] = _plain_template(
    '// Notify the object, then release the held object if there is one, and forget the last value.',
    '''
struct held;
typedef void (*held_method)(struct held *held);

struct held {
    const held_method *virtual_table;
};

struct holder;
typedef void (*holder_method)(struct holder *object);

struct holder {
    const holder_method *virtual_table;
    uint8_t unknown_0x8[0x8];
    struct held *held;
    uint8_t unknown_0x18[0x8];
    void *last;
};

enum { notify_slot = 0x10, release_slot = 0x20 };
''',
    '''void {symbol}(struct holder *object)
{
    object->virtual_table[notify_slot / sizeof(holder_method)](object);
    struct held *held = object->held;
    if (held)
        held->virtual_table[release_slot / sizeof(held_method)](held);
    object->last = 0;
}
''')

MATCHING_TEMPLATES['packs_four_3_bit_fields_into_low_12_bits_of_dword_at_0xc'] = _plain_template(
    '// Store four 3-bit fields in the low 12 bits of the dword at 0xc, keeping its other bits.',
    '''
#define KEPT_BITS 0xfffff000u

enum { field_mask = 7, second_shift = 3, third_shift = 6, fourth_shift = 9 };

struct packed_fields {
    uint8_t unknown_0x0[0xc];
    uint32_t bits;
};
''',
    '''void {symbol}(struct packed_fields *object, uint32_t first, uint32_t second, uint32_t third, uint32_t fourth)
{
    object->bits = (object->bits & KEPT_BITS) | (first & field_mask) | (second & field_mask) << second_shift
                   | (third & field_mask) << third_shift | (fourth & field_mask) << fourth_shift;
}
''')

MATCHING_TEMPLATES['calls_slot_0xa8_unless_byte_at_0x408_then_clears_it'] = _plain_template(
    '// Unless the object is busy, call slot 0xa8 and mark it not busy.',
    '''
struct busy_object;
typedef void (*busy_method)(struct busy_object *object);

struct busy_object {
    const busy_method *virtual_table;
    uint8_t unknown_0x8[0x400];
    uint8_t busy;   /* a byte flag: any nonzero value is busy */
};

enum { run_slot = 0xa8 };
''',
    '''void {symbol}(struct busy_object *object)
{
    if (object->busy != 0)
        return;
    object->virtual_table[run_slot / sizeof(busy_method)](object);
    object->busy = 0;
}
''', booleans=True)

MATCHING_TEMPLATES['calls_slot_0xa8_of_part_at_0x50_unless_byte_at_0x458_then_clears_it'] = _plain_template(
    '// Unless the object is busy, call slot 0xa8 of its part at 0x50 and mark it not busy.',
    '''
struct part;
typedef void (*part_method)(struct part *part);

struct part {
    const part_method *virtual_table;
};

struct busy_owner {
    uint8_t unknown_0x0[0x50];
    struct part part;
    uint8_t unknown_0x58[0x400];
    uint8_t busy;   /* a byte flag: any nonzero value is busy */
};

enum { run_slot = 0xa8 };
''',
    '''void {symbol}(struct busy_owner *object)
{
    if (object->busy != 0)
        return;
    object->part.virtual_table[run_slot / sizeof(part_method)](&object->part);
    object->busy = 0;
}
''', booleans=True)

MATCHING_TEMPLATES['float_of_word_at_0x118_of_object_at_8_of_slot_0x168_result_or_zero'] = _plain_template(
    '// The signed word at 0x118 of the object held by what slot 0x168 gives, as a float; zero without one.',
    '''
struct measured {
    uint8_t unknown_0x0[0x118];
    int16_t value;
};

struct measured_holder {
    uint8_t unknown_0x0[0x8];
    const struct measured *object;
};

struct measure_source;
typedef const struct measured_holder *(*holder_method)(struct measure_source *source);

struct measure_source {
    const holder_method *virtual_table;
};

enum { holder_slot = 0x168 };
''',
    '''float {symbol}(struct measure_source *source)
{
    const struct measured *object = source->virtual_table[holder_slot / sizeof(holder_method)](source)->object;
    if (object)
        return object->value;
    return 0.0f;
}
''')


def _reader_template(header, value_type, read_type, slot, value_size, body):
    """A reader whose source (at 0x10) gives a value through SLOT; the position at 0x18 moves on by
    VALUE_SIZE. BODY reads it into *value."""
    return _plain_template(
        header,
        f'''
struct value_source;
typedef {read_type} (*read_method)(struct value_source *source);

struct value_source {{
    const read_method *virtual_table;
}};

struct value_reader {{
    uint8_t unknown_0x0[0x10];
    struct value_source *source;
    uint32_t position;
    uint8_t unknown_0x1c[0x3c];
    bool failed;
}};

enum {{ read_slot = {slot:#x}, value_size = {value_size} }};
''',
        f'''bool {{symbol}}(struct value_reader *reader, {value_type} *value)
{{
{body}    reader->position += value_size;
    return true;
}}
''', booleans=True)


_READ_THROUGH_SOURCE = ('    /* Cleared before the read, as the original does (its byte store comes before the call), so a\n       read that sets it leaves it set. */\n    reader->failed = false;\n    struct value_source *source = reader->source;\n'
                        '    *value = source->virtual_table[read_slot / sizeof(read_method)](source);\n')

MATCHING_TEMPLATES['reads_float_through_slot_0x78_of_source_at_0x10_advancing_0x18_by_4'] = _reader_template(
    '// Read a float from the source and move the position past it.', 'float', 'float', 0x78, 4, _READ_THROUGH_SOURCE)

MATCHING_TEMPLATES['reads_double_through_slot_0x80_of_source_at_0x10_advancing_0x18_by_8'] = _reader_template(
    '// Read a double from the source and move the position past it.', 'double', 'double', 0x80, 8, _READ_THROUGH_SOURCE)

MATCHING_TEMPLATES['reads_bool_through_slot_0x58_of_source_at_0x10_advancing_0x18_by_1'] = _reader_template(
    '// Read a byte from the source as a bool and move the position past it.', 'bool', 'uint8_t', 0x58, 1,
    '    struct value_source *source = reader->source;\n'
    '    *value = source->virtual_table[read_slot / sizeof(read_method)](source) != 0;\n')

MATCHING_TEMPLATES['stores_slot_0x20_result_at_least_zero_at_0xa8_and_tests_third'] = _plain_template(
    '// Store the count slot 0x20 gives (at least zero); whether it is the expected one.',
    '''
struct counting_object;
typedef int32_t (*count_method)(struct counting_object *object);

struct counting_object {
    const count_method *virtual_table;
    uint8_t unknown_0x8[0xa0];
    int32_t count;
};

enum { count_slot = 0x20 };
''',
    '''/* The original's form: it takes three arguments, never reads the second (rsi), and compares the
   count with the low 32 bits of the third (cmp ecx, r14d). So the third is 64 bits wide, as its
   callers pass it, and the comparison narrows it. (An int32_t parameter gives other bytes in
   94.4% of the members.) */
bool {symbol}(struct counting_object *object, void *unused_second, int64_t expected)
{
    int32_t count = object->virtual_table[count_slot / sizeof(count_method)](object);
    if (count < 0)
        count = 0;
    object->count = count;
    return count == (int32_t)expected;
}
''', booleans=True)

MATCHING_TEMPLATES['sets_byte_0xf0_then_calls_slot_0x28_with_42_and_slot_0x38'] = _plain_template(
    '// Mark the object started, set it up with 42, then run it.',
    '''
struct started_object;

struct started_table {
    void *unknown_0x0[5];
    void (*set_up)(struct started_object *object, int32_t value);
    void *unknown_0x30;
    void (*run)(struct started_object *object);
};

struct started_object {
    const struct started_table *virtual_table;
    uint8_t unknown_0x8[0xe8];
    bool started;
};

enum { set_up_value = 42 };
''',
    '''void {symbol}(struct started_object *object)
{
    object->started = true;
    object->virtual_table->set_up(object, set_up_value);
    object->virtual_table->run(object);
}
''', booleans=True)


def _switch_part_template(on):
    """Call slot 8 of the part at 0xd30 of the object at 8 with ON while the object is active."""
    state = 'true' if on else 'false'
    return _plain_template(
        f'// While the object is active, call slot 8 of its part at 0xd30 with {state}.',
        '''
struct switched_part;
typedef void (*switch_method)(struct switched_part *part, bool on);

struct switched_part {
    const switch_method *virtual_table;
};

struct switched_object {
    uint8_t unknown_0x0[0xd30];
    struct switched_part part;
    uint8_t unknown_0xd38[0x1e8];
    uint8_t active;   /* a byte flag: any nonzero value is active */
};

struct switched_holder {
    uint8_t unknown_0x0[0x8];
    struct switched_object *object;
};

enum { switch_slot = 8 };
''',
        f'''void {{symbol}}(const struct switched_holder *holder)
{{
    struct switched_object *object = holder->object;
    if (object->active != 0)
        object->part.virtual_table[switch_slot / sizeof(switch_method)](&object->part, {state});
}}
''', booleans=True)


MATCHING_TEMPLATES['calls_slot_8_of_part_at_0xd30_with_1_when_byte_0xf20_set'] = _switch_part_template(True)
MATCHING_TEMPLATES['calls_slot_8_of_part_at_0xd30_with_0_when_byte_0xf20_set'] = _switch_part_template(False)

MATCHING_TEMPLATES['calls_slots_0x20_and_0x18_of_object_at_8'] = _plain_template(
    '// Call slot 0x20, then slot 0x18 of the held object (read again after the first call).',
    '''
struct stepped;
typedef void (*step_method)(struct stepped *object);

struct stepped {
    const step_method *virtual_table;
};

struct stepped_holder {
    uint8_t unknown_0x0[0x8];
    struct stepped *object;
};

enum { prepare_slot = 0x20, finish_slot = 0x18 };
''',
    '''void {symbol}(const struct stepped_holder *holder)
{
    holder->object->virtual_table[prepare_slot / sizeof(step_method)](holder->object);
    holder->object->virtual_table[finish_slot / sizeof(step_method)](holder->object);
}
''')

MATCHING_TEMPLATES['clears_byte_0x1a_calls_slot_0x30_and_copies_the_byte'] = _plain_template(
    '// Clear the result byte, call slot 0x30 with the value, copy the result byte out and give what the call gave.',
    '''
struct resulting;
typedef uint64_t (*result_method)(struct resulting *object, uint64_t value);

struct resulting {
    const result_method *virtual_table;
    uint8_t unknown_0x8[0x12];
    uint8_t result;
};

enum { result_slot = 0x30 };
''',
    '''uint64_t {symbol}(struct resulting *object, uint64_t value, uint8_t *result)
{
    object->result = 0;
    /* The call sets the byte, so its result is kept while the byte is copied out. */
    uint64_t returned = object->virtual_table[result_slot / sizeof(result_method)](object, value);
    *result = object->result;
    return returned;
}
''')

MATCHING_TEMPLATES['calls_method_at_0x18_on_object_at_0x10_with_bool'] = {
    'header': '// Call the bound member function (pointer to member at 0x18) on the bound object (at 0x10) with a bool.\n',
    'suffix': '.cpp',
    'shared': (STDINT + '\nstruct Target;\ntypedef void (Target::*Method)(bool);\n\n'
               'struct MethodBinding {\n    uint8_t unknown_0x0[0x10];\n    Target *target;\n    Method method;\n};\n'),
    'single': ('extern "C" void {symbol}(const MethodBinding *binding, bool value)\n{{\n'
               '    (binding->target->*binding->method)(value);\n}}\n'),
}


def _read_into_template(header, buffer_member, buffer_expression, size):
    """Whether slot 0x18 of the stream reads SIZE bytes into the object's buffer."""
    return _plain_template(
        header,
        f'''
struct byte_stream;
typedef int32_t (*read_method)(struct byte_stream *stream, void *buffer, uint64_t size);

struct byte_stream {{
    const read_method *virtual_table;
}};

struct read_target {{
    uint8_t unknown_0x0[0x10];
    {buffer_member};
}};

enum {{ read_slot = 0x18, read_size = {size:#x} }};
''',
        f'''bool {{symbol}}(struct read_target *target, struct byte_stream *stream)
{{
    /* The original's order: it gets the buffer's address from the target (at +0x10) before it
       loads the method, so the buffer is named first. Passing it inline matches 91.7%. */
    void *buffer = {buffer_expression};
    return stream->virtual_table[read_slot / sizeof(read_method)](stream, buffer, read_size) == read_size;
}}
''', booleans=True)


MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_1_byte_into_0x10'] = _read_into_template(
    '// Whether the stream reads the one byte at 0x10.', 'uint8_t value', '&target->value', 1)

MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_0x10_bytes_into_buffer_at_0x10'] = _read_into_template(
    '// Whether the stream reads 0x10 bytes into the buffer at 0x10.', 'void *buffer', 'target->buffer', 0x10)

MATCHING_TEMPLATES['slot_0x48_of_object_at_0x28_plus_4_unless_zero_or_8_without_object'] = _plain_template(
    '// Eight without the object at 0x28; else its size from slot 0x48, plus a 4-byte header unless it is empty.',
    '''
struct sized;
typedef int32_t (*size_method)(struct sized *object);

struct sized {
    const size_method *virtual_table;
};

struct sized_holder {
    uint8_t unknown_0x0[0x28];
    struct sized *object;
};

enum { size_slot = 0x48, header_size = 4, absent_size = 8 };
''',
    '''int32_t {symbol}(const struct sized_holder *holder)
{
    struct sized *object = holder->object;
    if (!object)
        return absent_size;
    int32_t size = object->virtual_table[size_slot / sizeof(size_method)](object);
    return size ? size + header_size : 0;
}
''')

MATCHING_TEMPLATES['index_of_byte_from_start_in_text_at_8_or_minus_one'] = _plain_template(
    '// The index of the first byte equal to the wanted one from the start to the length, or -1.',
    '''
struct counted_text {
    uint8_t unknown_0x0[0x8];
    const char *bytes;
    uint32_t unknown_0x10;
    int32_t length;
};

enum { not_found = -1 };
''',
    '''int32_t {symbol}(const struct counted_text *text, char wanted, int32_t start)
{
    /* The original's form: it walks a pointer to the end and compares pointers, then gets the
       index back from the pointer past the match (lea eax, [rcx+rdx-1]; sub eax, ecx). (An
       index loop gives other bytes in 13.3% of the members.) */
    const char *bytes = text->bytes;
    const char *at = &bytes[start];
    const char *end = &bytes[text->length];
    while (at != end)
        if (*at++ == wanted)
            return (int32_t)(at - 1 - bytes);
    return not_found;
}
''')

# Layout checks for batch 47's matching sources (struct, member, offset), from the structs' layouts.
MATCHING_TEMPLATES['calls_slot_0x10_then_slot_0x20_of_object_at_0x10_and_clears_0x20']['pins'] = [
    ('holder', 'held', 0x10),
    ('holder', 'last', 0x20),
]
MATCHING_TEMPLATES['packs_four_3_bit_fields_into_low_12_bits_of_dword_at_0xc']['pins'] = [
    ('packed_fields', 'bits', 0xc),
]
MATCHING_TEMPLATES['calls_slot_0xa8_unless_byte_at_0x408_then_clears_it']['pins'] = [
    ('busy_object', 'busy', 0x408),
]
MATCHING_TEMPLATES['calls_slot_0xa8_of_part_at_0x50_unless_byte_at_0x458_then_clears_it']['pins'] = [
    ('busy_owner', 'part', 0x50),
    ('busy_owner', 'busy', 0x458),
]
MATCHING_TEMPLATES['float_of_word_at_0x118_of_object_at_8_of_slot_0x168_result_or_zero']['pins'] = [
    ('measured', 'value', 0x118),
    ('measured_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['reads_float_through_slot_0x78_of_source_at_0x10_advancing_0x18_by_4']['pins'] = [
    ('value_reader', 'source', 0x10),
    ('value_reader', 'position', 0x18),
    ('value_reader', 'failed', 0x58),
]
MATCHING_TEMPLATES['reads_double_through_slot_0x80_of_source_at_0x10_advancing_0x18_by_8']['pins'] = [
    ('value_reader', 'source', 0x10),
    ('value_reader', 'position', 0x18),
    ('value_reader', 'failed', 0x58),
]
MATCHING_TEMPLATES['stores_slot_0x20_result_at_least_zero_at_0xa8_and_tests_third']['pins'] = [
    ('counting_object', 'count', 0xa8),
]
MATCHING_TEMPLATES['sets_byte_0xf0_then_calls_slot_0x28_with_42_and_slot_0x38']['pins'] = [
    ('started_table', 'set_up', 0x28),
    ('started_table', 'run', 0x38),
    ('started_object', 'started', 0xf0),
]
MATCHING_TEMPLATES['reads_bool_through_slot_0x58_of_source_at_0x10_advancing_0x18_by_1']['pins'] = [
    ('value_reader', 'source', 0x10),
    ('value_reader', 'position', 0x18),
    ('value_reader', 'failed', 0x58),
]
MATCHING_TEMPLATES['calls_slot_8_of_part_at_0xd30_with_1_when_byte_0xf20_set']['pins'] = [
    ('switched_object', 'part', 0xd30),
    ('switched_object', 'active', 0xf20),
    ('switched_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['calls_slot_8_of_part_at_0xd30_with_0_when_byte_0xf20_set']['pins'] = [
    ('switched_object', 'part', 0xd30),
    ('switched_object', 'active', 0xf20),
    ('switched_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['calls_slots_0x20_and_0x18_of_object_at_8']['pins'] = [
    ('stepped_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['clears_byte_0x1a_calls_slot_0x30_and_copies_the_byte']['pins'] = [
    ('resulting', 'result', 0x1a),
]
MATCHING_TEMPLATES['calls_method_at_0x18_on_object_at_0x10_with_bool']['pins'] = [
    ('MethodBinding', 'target', 0x10),
    ('MethodBinding', 'method', 0x18),
]
MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_1_byte_into_0x10']['pins'] = [
    ('read_target', 'value', 0x10),
]
MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_0x10_bytes_into_buffer_at_0x10']['pins'] = [
    ('read_target', 'buffer', 0x10),
]
MATCHING_TEMPLATES['slot_0x48_of_object_at_0x28_plus_4_unless_zero_or_8_without_object']['pins'] = [
    ('sized_holder', 'object', 0x28),
]
MATCHING_TEMPLATES['index_of_byte_from_start_in_text_at_8_or_minus_one']['pins'] = [
    ('counted_text', 'bytes', 0x8),
    ('counted_text', 'length', 0x14),
]


# Batch 48: reads through chains of held records, small counters and cursors, guarded slot calls (some forwarding
# their arguments), entries of arrays by index, power-of-two sizes.

_OWNER_0X3B0 = '''
enum { indexed_values = 8 };

struct indexed_record {
    uint8_t unknown_0x0[0x24];
    uint32_t values[indexed_values];
    uint8_t unknown_0x44[0xc];
    uint8_t flag;
};

struct notified;
typedef void (*notify_method)(struct notified *object);

struct notified {
    const notify_method *virtual_table;
};

struct notified_holder {
    uint8_t unknown_0x0[0x8];
    struct notified *object;
};

struct linked_records {
    uint8_t unknown_0x0[0x28];
    struct indexed_record *indexed;
    uint8_t unknown_0x30[0x10];
    struct notified_holder *holder;
};

struct records_owner {
    uint8_t unknown_0x0[0x3b0];
    struct linked_records *records;
};
'''

MATCHING_TEMPLATES['calls_slot_0x160_of_object_at_8_of_0x40_of_0x3b0'] = _plain_template(
    '// Notify the object held through the owner\'s linked records, when there is one.',
    _OWNER_0X3B0 + '\nenum { notify_slot = 0x160 };\n',
    '''void {symbol}(const struct records_owner *owner)
{
    struct notified *object = owner->records->holder->object;
    if (object)
        object->virtual_table[notify_slot / sizeof(notify_method)](object);
}
''')

MATCHING_TEMPLATES['dword_indexed_from_0x24_of_record_at_0x28_of_0x3b0'] = _plain_template(
    '// Value INDEX of the owner\'s indexed record.',
    _OWNER_0X3B0,
    '''uint32_t {symbol}(const struct records_owner *owner, uint32_t index)
{
    /* The original loads the record before it widens the index (mov ecx, esi follows both loads);
       the chained spelling matches 20.0%. */
    const struct indexed_record *record = owner->records->indexed;
    return record->values[index];
}
''')

MATCHING_TEMPLATES['sets_byte_0x50_of_record_at_0x28_of_0x3b0'] = _plain_template(
    '// Set the flag of the owner\'s indexed record.',
    _OWNER_0X3B0,
    '''void {symbol}(const struct records_owner *owner)
{
    owner->records->indexed->flag = 1;
}
''')

MATCHING_TEMPLATES['byte_5_of_object_at_8_at_least_1_or_1'] = _plain_template(
    '// The held object\'s count, at least one; one without an object.',
    '''
struct counted_byte {
    uint8_t unknown_0x0[0x5];
    uint8_t count;
};

struct counted_holder {
    uint8_t unknown_0x0[0x8];
    const struct counted_byte *object;
};
''',
    '''uint32_t {symbol}(const struct counted_holder *holder)
{
    const struct counted_byte *object = holder->object;
    if (!object)
        return 1;
    uint32_t count = object->count;
    return count > 1 ? count : 1;
}
''')

MATCHING_TEMPLATES['dword_indexed_from_0x60_or_dword_0x48_of_record_by_signed_index_at_8'] = _plain_template(
    '// Value INDEX of the shared record, or its fallback value for a negative index.',
    '''
struct value_table {
    uint8_t unknown_0x0[0x48];
    uint32_t fallback;
    uint8_t unknown_0x4c[0x14];
    uint32_t values[1];
};

struct value_view {
    struct value_table **table;
    int32_t index;
};
''',
    '''uint32_t {symbol}(const struct value_view *view)
{
    /* The original reads the index (movsxd) before it loads the table; reading view->index where
       it is used matches 90.9%. */
    int32_t index = view->index;
    const struct value_table *table = *view->table;
    if (index < 0)
        return table->fallback;
    return table->values[index];
}
''')

MATCHING_TEMPLATES['copies_dword_0x174_to_0x178_then_calls_slot_0x150_with_4'] = _plain_template(
    '// Remember the current value as the previous one, then call slot 0x150 with four.',
    '''
struct remembering;
typedef void (*change_method)(struct remembering *object, int32_t value);

struct remembering {
    const change_method *virtual_table;
    uint8_t unknown_0x8[0x16c];
    uint32_t current;
    uint32_t previous;
};

enum { change_slot = 0x150, change_value = 4 };
''',
    '''void {symbol}(struct remembering *object)
{
    object->previous = object->current;
    object->virtual_table[change_slot / sizeof(change_method)](object, change_value);
}
''')

MATCHING_TEMPLATES['reads_word_at_cursor_below_end_at_0x10_or_zero'] = _plain_template(
    '// Read the next 16-bit word while the cursor is below the end; zero at the end.',
    '''
struct word_cursor {
    const uint16_t *at;
    uint64_t unknown_0x8;
    const uint16_t *end;
};
''',
    '''uint16_t {symbol}(struct word_cursor *cursor)
{
    if (cursor->at < cursor->end)
        return *cursor->at++;
    return 0;
}
''')

MATCHING_TEMPLATES['stores_floats_of_words_at_0x10_and_0x12_of_third'] = _plain_template(
    '// The source\'s two 16-bit coordinates as floats.',
    '''
struct word_point {
    uint8_t unknown_0x0[0x10];
    int16_t x;
    int16_t y;
};

struct float_point {
    float x;
    float y;
};
''',
    '''struct float_point *{symbol}(struct float_point *point, void *unused, const struct word_point *source)
{
    /* Both words are read before either float is stored, as the original does (the point may
       overlap the source); storing each straight from the source matches 58.8%. */
    float x = source->x, y = source->y;
    point->x = x;
    point->y = y;
    return point;
}
''')


def _power_of_two_template(start, doubled, scale):
    """The smallest power of two from START at least the value (twice it when DOUBLED), times SCALE."""
    wanted = 'value + value' if doubled else 'value'
    return _plain_template(
        f'// The smallest power of two from {start} that is at least {"twice the value" if doubled else "the value"}, '
        f'times {scale:#x}.',
        f'\nenum {{ smallest_size = {start}, size_scale = {scale:#x} }};\n',
        f'''int32_t {{symbol}}(int32_t value)
{{
    int32_t size = smallest_size;
    while (size < {wanted})
        size += size;
    return size * size_scale;
}}
''')


MATCHING_TEMPLATES['power_of_two_from_8_at_least_twice_value_times_0x10'] = _power_of_two_template(8, True, 0x10)
MATCHING_TEMPLATES['power_of_two_from_8_at_least_twice_value_times_0x18'] = _power_of_two_template(8, True, 0x18)
MATCHING_TEMPLATES['power_of_two_from_4_at_least_value_times_0x20'] = _power_of_two_template(4, False, 0x20)

MATCHING_TEMPLATES['counts_dword_at_4_to_8_then_counts_qword_0x10_and_dword_0'] = _plain_template(
    '// Count a tick; every eighth one restarts the ticks and counts a lap and the total.',
    '''
enum { last_tick = 7 };

struct tick_counter {
    int32_t laps;
    int32_t ticks;
    uint64_t unknown_0x8;
    uint64_t total;
};
''',
    '''void {symbol}(struct tick_counter *counter)
{
    int32_t ticks = counter->ticks;
    counter->ticks = ticks + 1;
    if (ticks < last_tick)
        return;
    counter->ticks = 0;
    counter->total++;
    counter->laps++;
}
''')

MATCHING_TEMPLATES['result_of_bool_slot_0x40_of_object_at_0x90_or_false'] = _plain_template(
    '// What bool slot 0x40 of the object at 0x90 gives, or false without one.',
    '''
struct tested;
typedef bool (*test_method)(struct tested *object);

struct tested {
    const test_method *virtual_table;
};

struct tested_holder {
    uint8_t unknown_0x0[0x90];
    struct tested *object;
};

enum { test_slot = 0x40 };
''',
    '''bool {symbol}(const struct tested_holder *holder)
{
    struct tested *object = holder->object;
    return object ? object->virtual_table[test_slot / sizeof(test_method)](object) : false;
}
''', booleans=True)

MATCHING_TEMPLATES['marks_record_at_0_with_minus_ones_and_byte_0x14'] = _plain_template(
    '// Reset the held record to "none" (two -1 identifiers) and mark it; always succeeds.',
    '''
struct marked_record {
    int32_t first;
    uint8_t unknown_0x4[0xc];
    int32_t second;
    bool marked;
};
''',
    '''int32_t {symbol}(struct marked_record **holder)
{
    struct marked_record *record = *holder;
    if (record) {
        record->first = -1;
        record->second = -1;
        record->marked = true;
    }
    return 0;
}
''', booleans=True)

MATCHING_TEMPLATES['value_at_8_as_int_by_kind_at_0x10'] = _plain_template(
    '// The value as an int: an int as it is, a float truncated, anything else zero.',
    '''
enum { float_kind = 1, int_kind = 2 };

struct tagged_value {
    uint8_t unknown_0x0[0x8];
    union {
        float as_float;
        int32_t as_int;
    } value;
    uint32_t unknown_0xc;
    int32_t kind;
};
''',
    '''int32_t {symbol}(const struct tagged_value *tagged)
{
    if (tagged->kind == int_kind)
        return tagged->value.as_int;
    if (tagged->kind == float_kind)
        return (int32_t)tagged->value.as_float;
    return 0;
}
''')

MATCHING_TEMPLATES['space_below_end_at_8_after_cursor_at_0x10_aligned'] = _plain_template(
    '// The room left below the end (less a 4-byte footer) after aligning the cursor.',
    '''
enum { footer_size = 4 };

struct aligned_buffer {
    uint8_t unknown_0x0[0x8];
    uint64_t end;
    uint64_t cursor;
};
''',
    '''uint64_t {symbol}(const struct aligned_buffer *buffer, uint64_t alignment)
{
    uint64_t aligned = (buffer->cursor + alignment - 1) & ~(alignment - 1);
    return buffer->end - footer_size - aligned;
}
''')

MATCHING_TEMPLATES['advances_dword_0xc_by_size_restarting_past_limit_at_8'] = _plain_template(
    '// Reserve SIZE bytes of a ring: from the start again when they would pass the limit.',
    '''
struct ring_offsets {
    uint8_t unknown_0x0[0x8];
    uint32_t limit;
    uint32_t offset;
};
''',
    '''void {symbol}(struct ring_offsets *ring, const void *data, uint32_t size)
{
    if (!data)
        return;
    uint32_t offset = ring->offset;
    ring->offset = (offset + size > ring->limit ? 0 : offset) + size;
}
''')

MATCHING_TEMPLATES['clears_string_with_text_at_0x10_back_to_buffer_at_8'] = _plain_template(
    '// Empty a string that has text: back to its own buffer, terminated, length zero.',
    '''
struct buffered_string {
    uint64_t length;
    char *buffer;
    char *text;
};
''',
    '''void {symbol}(struct buffered_string *string)
{
    if (string->text) {
        string->text = string->buffer;
        *string->text = 0;
        string->length = 0;
    }
}
''')

MATCHING_TEMPLATES['address_of_20_byte_entry_from_base_plus_offset_0x54_or_null'] = _plain_template(
    '// Entry INDEX of the entries at the table\'s base plus the record\'s offset; null for index -1.',
    '''
struct twenty_byte_entry {
    uint8_t unknown_0x0[20];
};

struct entry_base {
    uint8_t *base;
};

struct entry_offset {
    uint8_t unknown_0x0[0x54];
    int32_t offset;
};

enum { no_entry = -1 };
''',
    '''struct twenty_byte_entry *{symbol}(const struct entry_base *table, const struct entry_offset *record, int32_t index)
{
    if (index == no_entry)
        return 0;
    /* The record stores the entries' distance from the base in bytes. */
    struct twenty_byte_entry *entries = (struct twenty_byte_entry *)(table->base + record->offset);
    return &entries[index];
}
''')

MATCHING_TEMPLATES['four_when_float_at_8_nonzero_or_nan'] = _plain_template(
    '// Flag 4 when the float is not zero (NaN included).',
    '''
enum { nonzero_flag = 4 };

struct float_at_8 {
    uint8_t unknown_0x0[0x8];
    float value;
};
''',
    '''int32_t {symbol}(const struct float_at_8 *object)
{
    return object->value == 0.0f ? 0 : nonzero_flag;
}
''')

MATCHING_TEMPLATES['calls_slot_0x28_of_part_at_0xc8_with_5'] = _plain_template(
    '// Call slot 0x28 of the part at 0xc8 with five.',
    '''
struct notified_part;
typedef void (*part_method)(struct notified_part *part, int32_t value);

struct notified_part {
    const part_method *virtual_table;
};

struct part_owner {
    uint8_t unknown_0x0[0xc8];
    struct notified_part part;
};

enum { part_slot = 0x28, part_value = 5 };
''',
    '''void {symbol}(struct part_owner *owner)
{
    owner->part.virtual_table[part_slot / sizeof(part_method)](&owner->part, part_value);
}
''')

MATCHING_TEMPLATES['qword_0x58_or_0x60_by_byte_at_pointer_0x18'] = _plain_template(
    '// The first value when the pointed-at flag is set, else the second.',
    '''
struct flagged_pair {
    uint8_t unknown_0x0[0x18];
    const uint8_t *flag;
    uint8_t unknown_0x20[0x38];
    uint64_t first;
    uint64_t second;
};
''',
    '''uint64_t {symbol}(const struct flagged_pair *pair)
{
    return *pair->flag ? pair->first : pair->second;
}
''')

MATCHING_TEMPLATES['releases_part_at_8_through_slot_0x20_when_count_at_0x10_ends'] = _plain_template(
    '// Drop a reference to the part at 8; the last one releases it through slot 0x20.',
    '''
struct counted_part;
typedef void (*release_method)(struct counted_part *part);

struct counted_part {
    const release_method *virtual_table;
    int32_t references;
};

struct counted_owner {
    uint8_t unknown_0x0[0x8];
    struct counted_part part;
};

enum { release_slot = 0x20 };
''',
    '''void {symbol}(struct counted_owner *owner)
{
    struct counted_part *part = &owner->part;
    if (--part->references == 0)
        part->virtual_table[release_slot / sizeof(release_method)](part);
}
''')

MATCHING_TEMPLATES['sets_bytes_0xff_and_0x100_for_mode_1_to_3_at_0xd0'] = _plain_template(
    '// In modes 1 to 3, set the two flags at 0xff and 0x100.',
    '''
enum { first_mode = 1, last_mode = 3 };

struct moded {
    uint8_t unknown_0x0[0xd0];
    uint32_t mode;
    uint8_t unknown_0xd4[0x2b];
    uint8_t first_flag;
    uint8_t second_flag;
};
''',
    '''void {symbol}(struct moded *object)
{
    /* The original tests the range as one unsigned compare of the mode less 1 against 2 (dec, cmp,
       ja); the two-sided test matches 46.2%. */
    if (object->mode - first_mode <= last_mode - first_mode) {
        object->first_flag = 1;
        object->second_flag = 1;
    }
}
''')

MATCHING_TEMPLATES['releases_second_through_slot_0_when_count_at_8_ends'] = _plain_template(
    '// Drop a reference to the object; the last one releases it through slot 0.',
    '''
struct referenced;
typedef void (*release_method)(struct referenced *object);

struct referenced {
    const release_method *virtual_table;
    int32_t references;
};
''',
    '''void {symbol}(void *unused, struct referenced *object)
{
    if (--object->references <= 0)
        object->virtual_table[0](object);
}
''')

MATCHING_TEMPLATES['copies_qword_0x38_of_object_at_0x50_to_0xb8_and_marks_0xa9'] = _plain_template(
    '// Take the source\'s value and mark it taken.',
    '''
struct value_source {
    uint8_t unknown_0x0[0x38];
    uint64_t value;
};

struct value_copy {
    uint8_t unknown_0x0[0x50];
    const struct value_source *source;
    uint8_t unknown_0x58[0x51];
    uint8_t taken;
    uint8_t unknown_0xaa[0xe];
    uint64_t value;
};
''',
    '''void {symbol}(struct value_copy *copy)
{
    copy->value = copy->source->value;
    copy->taken = 1;
}
''')

MATCHING_TEMPLATES['byte_0x1a_of_object_at_0x88_of_object_at_8_or_zero'] = _plain_template(
    '// The byte at 0x1a of the object two holders away, or zero without it.',
    '''
struct byte_object {
    uint8_t unknown_0x0[0x1a];
    uint8_t value;
};

struct inner_holder {
    uint8_t unknown_0x0[0x88];
    const struct byte_object *object;
};

struct outer_holder {
    uint8_t unknown_0x0[0x8];
    const struct inner_holder *inner;
};
''',
    '''int32_t {symbol}(const struct outer_holder *holder)
{
    const struct byte_object *object = holder->inner->object;
    return object ? object->value : 0;
}
''')

MATCHING_TEMPLATES['dword_0_plus_bits_at_4_in_bytes'] = _plain_template(
    '// The byte offset plus the bit count rounded up to whole bytes.',
    '''
enum { bits_per_byte = 8 };

struct bit_extent {
    int32_t bytes;
    int32_t bits;
};
''',
    '''int32_t {symbol}(const struct bit_extent *extent)
{
    return extent->bytes + (extent->bits + bits_per_byte - 1) / bits_per_byte;
}
''')


def _forwarding_template(slot):
    """Forward the call to SLOT of the held object, arguments unchanged; zero without one."""
    return _plain_template(
        f'// Forward the call to slot {slot:#x} of the object at 0x10 with its arguments; zero without one.',
        f'''
struct forwarded;
typedef uint64_t (*forwarded_method)(struct forwarded *object, uint64_t second, uint64_t third, uint64_t fourth,
                                     uint64_t fifth, uint64_t sixth);

struct forwarded {{
    const forwarded_method *virtual_table;
}};

struct forwarding_holder {{
    uint8_t unknown_0x0[0x10];
    struct forwarded *object;
}};

enum {{ forwarded_slot = {slot:#x} }};
''',
        '''uint64_t {symbol}(const struct forwarding_holder *holder, uint64_t second, uint64_t third, uint64_t fourth,
                 uint64_t fifth, uint64_t sixth)
{
    struct forwarded *object = holder->object;
    if (object)
        return object->virtual_table[forwarded_slot / sizeof(forwarded_method)](object, second, third, fourth, fifth,
                                                                                  sixth);
    return 0;
}
''')


MATCHING_TEMPLATES['forwards_to_slot_0x58_of_object_at_0x10_or_zero'] = _forwarding_template(0x58)
MATCHING_TEMPLATES['forwards_to_slot_0x50_of_object_at_0x10_or_zero'] = _forwarding_template(0x50)
MATCHING_TEMPLATES['forwards_to_slot_0x48_of_object_at_0x10_or_zero'] = _forwarding_template(0x48)

MATCHING_TEMPLATES['stores_byte_0xb0_of_second_unless_byte_0xc5_set'] = _plain_template(
    '// Store the value in an unlocked object.',
    '''
struct lockable {
    uint8_t unknown_0x0[0xb0];
    uint8_t value;
    uint8_t unknown_0xb1[0x14];
    uint8_t locked;
};
''',
    '''void {symbol}(void *unused, struct lockable *object, uint8_t value)
{
    if (object && !object->locked)
        object->value = value;
}
''')

_VECTOR_ARRAY = VECTOR4_SHARED + '''
struct vector_array {
    uint8_t unknown_0x0[0x8];
    vector4 *vectors;
};
'''

MATCHING_TEMPLATES['stores_vector_in_entry_of_16_byte_array_at_8'] = _plain_template(
    '// Store a vector in entry INDEX.',
    _VECTOR_ARRAY,
    '''void {symbol}(struct vector_array *array, void *unused, int32_t index, const vector4 *value)
{
    /* The original forms the entry's address (it widens the index before loading the array) and then
       copies the vector; the direct store matches 50.0%. */
    vector4 *entry = &array->vectors[index];
    *entry = *value;
}
''')

MATCHING_TEMPLATES['vector_of_entry_in_16_byte_array_at_8'] = _plain_template(
    '// The vector in entry INDEX.',
    _VECTOR_ARRAY,
    '''vector4 {symbol}(const struct vector_array *array, void *unused, int32_t index)
{
    return array->vectors[index];
}
''')

MATCHING_TEMPLATES['address_of_0x10_when_dword_0x18_is_2_or_3'] = _plain_template(
    '// The payload at 0x10 in states 2 and 3 (bit 0 ignored), else null.',
    '''
enum { ready_state = 2, state_detail_bit = 1 };

struct stated_payload {
    uint8_t unknown_0x0[0x10];
    uint64_t payload;
    uint32_t state;
};
''',
    '''uint64_t *{symbol}(struct stated_payload *object)
{
    uint32_t state = object->state;
    return state == ready_state || state == (ready_state | state_detail_bit) ? &object->payload : 0;
}
''')


def _visit_template(slot, by_address):
    """Call SLOT of the object at 0x38 of the visitor with the first argument's member at 8 (its address when BY_ADDRESS)."""
    member = 'uint64_t value' if by_address else 'void *value'
    what = 'the address of the value at 8' if by_address else 'the pointer at 8'
    return _plain_template(
        f'// Call slot {slot:#x} of the visitor\'s target with {what}.',
        f'''
struct visit_target;
typedef void (*visit_method)(struct visit_target *target, void *value);

struct visit_target {{
    const visit_method *virtual_table;
}};

struct visitor {{
    uint8_t unknown_0x0[0x38];
    struct visit_target *target;
}};

struct visited {{
    uint8_t unknown_0x0[0x8];
    {member};
}};

enum {{ visit_slot = {slot:#x} }};
''',
        f'''void {{symbol}}(struct visited *visited, const struct visitor *visitor)
{{
    /* The original reads the value at 8 (or takes its address) before it loads the target at
       0x38; passing it straight in the call matches 33.3%. */
    void *value = {'&visited->value' if by_address else 'visited->value'};
    struct visit_target *target = visitor->target;
    target->virtual_table[visit_slot / sizeof(visit_method)](target, value);
}}
''')


MATCHING_TEMPLATES['calls_slot_0x40_of_object_at_0x38_of_second_with_address_of_8'] = _visit_template(0x40, True)
MATCHING_TEMPLATES['calls_slot_0x58_of_object_at_0x38_of_second_with_qword_at_8'] = _visit_template(0x58, False)
MATCHING_TEMPLATES['calls_slot_0x20_of_object_at_0x38_of_second_with_qword_at_8'] = _visit_template(0x20, False)

MATCHING_TEMPLATES['address_of_0x90_byte_entry_at_0x20_of_object_at_8'] = _plain_template(
    '// Entry INDEX of the held object\'s 0x90-byte entries.',
    '''
struct large_entry {
    uint8_t unknown_0x0[0x90];
};

struct large_entries {
    uint8_t unknown_0x0[0x20];
    struct large_entry *entries;
};

struct large_entries_holder {
    uint8_t unknown_0x0[0x8];
    const struct large_entries *object;
};
''',
    '''struct large_entry *{symbol}(const struct large_entries_holder *holder, int32_t index)
{
    /* The original scales the index first and adds the entries pointer last (add rax, [rcx+0x20]);
       &holder->object->entries[index] matches 83.3%. */
    const struct large_entries *object = holder->object;
    return object->entries + index;
}
''')

MATCHING_TEMPLATES['copies_qword_0x98_of_second_to_0x310_when_set'] = _plain_template(
    '// Take the source\'s value when there is a source.',
    '''
struct far_source {
    uint8_t unknown_0x0[0x98];
    uint64_t value;
};

struct far_target {
    uint8_t unknown_0x0[0x310];
    uint64_t value;
};
''',
    '''void {symbol}(struct far_target *target, const struct far_source *source)
{
    if (source)
        target->value = source->value;
}
''')


# Batch 49: guarded and adjusted slot calls (some forwarding their arguments), entries of arrays by index, inline
# strings, byte and bit tests, streams that read a fixed size, small stores and copies.


def _forward_when_set_template(slot, holder_offset):
    """Forward the call to SLOT of the object held at HOLDER_OFFSET, arguments unchanged, when there is one."""
    padding = f'    uint8_t unknown_0x0[{holder_offset:#x}];\n' if holder_offset else ''
    return _plain_template(
        f'// Forward the call to slot {slot:#x} of the object at {holder_offset:#x} with its arguments, when there is one.',
        f'''
struct forwarded;
typedef void (*forwarded_method)(struct forwarded *object, uint64_t second, uint64_t third, uint64_t fourth,
                                 uint64_t fifth, uint64_t sixth);

struct forwarded {{
    const forwarded_method *virtual_table;
}};

struct forwarding_holder {{
{padding}    struct forwarded *object;
}};

enum {{ forwarded_slot = {slot:#x} }};
''',
        '''void {symbol}(const struct forwarding_holder *holder, uint64_t second, uint64_t third, uint64_t fourth,
             uint64_t fifth, uint64_t sixth)
{
    struct forwarded *object = holder->object;
    if (object)
        object->virtual_table[forwarded_slot / sizeof(forwarded_method)](object, second, third, fourth, fifth, sixth);
}
''')


MATCHING_TEMPLATES['forwards_to_slot_0x28_of_object_at_8_when_set'] = _forward_when_set_template(0x28, 8)
MATCHING_TEMPLATES['forwards_to_slot_0x18_of_object_at_8_when_set'] = _forward_when_set_template(0x18, 8)
MATCHING_TEMPLATES['forwards_to_slot_0x38_of_object_at_0_when_set'] = _forward_when_set_template(0x38, 0)

MATCHING_TEMPLATES['count_of_24_byte_entries_from_0x10_to_0x18'] = _plain_template(
    '// How many 24-byte entries lie between the start at 0x10 and the end at 0x18.',
    '''
struct entry_24 {
    uint8_t unknown_0x0[0x18];
};

struct entry_range {
    uint8_t unknown_0x0[0x10];
    const struct entry_24 *begin;
    const struct entry_24 *end;
};
''',
    '''uint32_t {symbol}(const struct entry_range *range)
{
    return range->end - range->begin;
}
''')

MATCHING_TEMPLATES['pointer_at_40_byte_entry_of_array_at_8_plus_8'] = _plain_template(
    '// The data of entry INDEX, eight bytes past the pointer it starts with.',
    '''
#define DATA_OFFSET 8

struct entry_40 {
    uint8_t *data;
    uint8_t unknown_0x8[0x20];
};

struct entry_40_array {
    uint8_t unknown_0x0[0x8];
    const struct entry_40 *entries;
};
''',
    '''uint8_t *{symbol}(const struct entry_40_array *array, uint32_t index)
{
    return array->entries[index].data + DATA_OFFSET;
}
''')

MATCHING_TEMPLATES['stores_3_when_third_is_1_else_1'] = _plain_template(
    '// Store 3 for mode 1, else 1, and give where it was stored.',
    '\nenum { special_mode = 1, special_value = 3, usual_value = 1 };\n',
    '''int32_t *{symbol}(int32_t *out, void *unused, int32_t mode)
{
    *out = mode == special_mode ? special_value : usual_value;
    return out;
}
''')

_FLAG_BITS_8 = '''
enum { low_bits = 5 };

struct flag_bits_8 {
    uint8_t unknown_0x0[0x8];
    uint8_t low : low_bits;
    uint8_t first : 1;
    uint8_t second : 1;
};
'''

MATCHING_TEMPLATES['bit_5_or_6_of_byte_8'] = _plain_template(
    '// Whether either flag is set.',
    _FLAG_BITS_8,
    '''bool {symbol}(const struct flag_bits_8 *object)
{
    return object->first || object->second;
}
''', booleans=True)

MATCHING_TEMPLATES['terminates_wide_text_at_8_at_count_below_capacity_at_0x10'] = _plain_template(
    '// Cut the text to COUNT characters, at most one less than its capacity, when it has room.',
    '''
struct wide_text {
    uint8_t unknown_0x0[0x8];
    uint16_t *characters;
    int32_t capacity;
};
''',
    '''struct wide_text *{symbol}(struct wide_text *text, int32_t count)
{
    if (text->capacity > 0) {
        int32_t end = text->capacity - 1;
        if (end > count)
            end = count;
        text->characters[end] = 0;
    }
    return text;
}
''')

MATCHING_TEMPLATES['dword_0xc_of_16_byte_entry_at_0x30_of_object_at_8_or_zero'] = _plain_template(
    '// Store the value of entry INDEX of the held table, or zero without one.',
    '''
struct entry_16 {
    uint8_t unknown_0x0[0xc];
    uint32_t value;
};

struct entry_16_table {
    uint8_t unknown_0x0[0x30];
    struct entry_16 entries[1];
};

struct entry_16_holder {
    uint8_t unknown_0x0[0x8];
    const struct entry_16_table *table;
};
''',
    '''uint32_t *{symbol}(uint32_t *out, const struct entry_16_holder *holder, uint32_t index)
{
    /* The original stores zero first and overwrites it when there is a table; a ternary matches
       60.0%. */
    *out = 0;
    if (holder->table)
        *out = holder->table->entries[index].value;
    return out;
}
''')

MATCHING_TEMPLATES['true_when_dword_0x1c0_at_most_1_and_qwords_0x40_and_0x10_clear'] = _plain_template(
    '// Whether the object is idle: at most one pending and nothing held in either place.',
    '''
enum { most_pending = 1 };

struct idle_state {
    uint8_t unknown_0x0[0x10];
    void *first;
    uint8_t unknown_0x18[0x28];
    void *second;
    uint8_t unknown_0x48[0x178];
    uint32_t pending;
};
''',
    '''bool {symbol}(const struct idle_state *state)
{
    /* The original tests each condition in turn and gives false at the first that fails; one &&
       expression matches 72.7%. */
    if (state->pending > most_pending)
        return false;
    if (state->second)
        return false;
    return state->first == 0;
}
''', booleans=True)

for _size in (8, 4, 3, 2):
    MATCHING_TEMPLATES[f'true_when_slot_0x18_of_second_reads_{_size}_bytes_into_buffer_at_0x10'] = _read_into_template(
        f'// Whether the stream reads {_size} bytes into the buffer at 0x10.', 'void *buffer', 'target->buffer', _size)

MATCHING_TEMPLATES['offset_from_base_at_0_with_high_bits_set_when_flag'] = _plain_template(
    '// The offset of the address from the base, marked in its high bits when FLAG is set.',
    '\n#define MARK_BITS 0xffffffff80000000ul\n',
    '''uint64_t {symbol}(const uint64_t *base, uint64_t address, uint8_t flag)
{
    uint64_t offset = address - *base;
    return flag ? offset | MARK_BITS : offset;
}
''')

MATCHING_TEMPLATES['address_at_offset_0x18_of_object_at_0_when_byte_7_set'] = _plain_template(
    '// The part the held object locates at its offset, when it has one.',
    '''
struct located {
    uint8_t unknown_0x0[0x7];
    uint8_t present;
    uint8_t unknown_0x8[0x10];
    uint32_t offset;
};
''',
    '''uint8_t *{symbol}(struct located *const *holder)
{
    if (!(*holder)->present)
        return 0;
    /* The object stores the distance from its own start in bytes. */
    return (uint8_t *)*holder + (*holder)->offset;
}
''')

MATCHING_TEMPLATES['copies_qword_of_third_to_0x40_when_set'] = _plain_template(
    '// Take the value from SOURCE when there is one.',
    '''
struct taken_value {
    uint8_t unknown_0x0[0x40];
    uint64_t value;
};
''',
    '''bool {symbol}(struct taken_value *object, void *unused, const uint64_t *source)
{
    if (!source)
        return false;
    object->value = *source;
    return true;
}
''', booleans=True)

MATCHING_TEMPLATES['aligns_qword_0x10_past_16_byte_header_to_4'] = _plain_template(
    '// Move the position past a 16-byte header, rounded up to 4 bytes.',
    '''
#define HEADER_BYTES 0x10ul
#define ALIGNMENT 4ul

struct aligned_position {
    uint8_t unknown_0x0[0x10];
    uint64_t position;
};
''',
    '''void {symbol}(struct aligned_position *object)
{
    object->position = (object->position + HEADER_BYTES + ALIGNMENT - 1) & ~(ALIGNMENT - 1);
}
''')

MATCHING_TEMPLATES['clears_byte_0xa1c_of_object_at_8_of_second_and_gives_1'] = _plain_template(
    '// Clear the held object\'s flag and report success.',
    '''
struct far_flag {
    uint8_t unknown_0x0[0xa1c];
    uint8_t flag;
};

struct far_flag_holder {
    uint8_t unknown_0x0[0x8];
    struct far_flag *object;
};
''',
    '''int32_t {symbol}(void *unused, const struct far_flag_holder *holder)
{
    holder->object->flag = 0;
    return 1;
}
''')

MATCHING_TEMPLATES['steps_word_cursor_at_0_back_when_above_start_at_8'] = _plain_template(
    '// Step the cursor back one character unless it is at the start.',
    '''
struct word_cursor {
    uint16_t *at;
    uint16_t *start;
};
''',
    '''void {symbol}(struct word_cursor *cursor)
{
    if (cursor->at > cursor->start)
        cursor->at -= 1;
}
''')

_NOTIFIED_AT_0X58 = '''
struct notified;
typedef void (*notify_method)(struct notified *object);

struct notified {
    const notify_method *virtual_table;
};

struct notified_holder {
    uint8_t unknown_0x0[0x58];
    struct notified *object;
};

enum { notify_slot = 0x40 };
'''

MATCHING_TEMPLATES['calls_slot_0x40_of_object_at_0x58_when_set'] = _plain_template(
    '// Notify the held object, when there is one.',
    _NOTIFIED_AT_0X58,
    '''void {symbol}(const struct notified_holder *holder)
{
    struct notified *object = holder->object;
    if (object)
        object->virtual_table[notify_slot / sizeof(notify_method)](object);
}
''')

_STATE_AT_0X1C0 = '''
struct state_record {
    uint8_t unknown_0x0[0x1c0];
    uint64_t state;
};

struct state_holder {
    uint8_t unknown_0x0[0x8];
    struct state_record *record;
    uint64_t state;
};
'''

for _state in (3, 2):
    MATCHING_TEMPLATES[f'sets_qword_0x1c0_of_object_at_8_to_{_state}'] = _plain_template(
        f'// Put the held record in state {_state}.',
        _STATE_AT_0X1C0 + f'\nenum {{ new_state = {_state} }};\n',
        '''void {symbol}(const struct state_holder *holder)
{
    holder->record->state = new_state;
}
''')

MATCHING_TEMPLATES['copies_qword_0x10_to_0x1c0_of_object_at_8'] = _plain_template(
    '// Put the held record in the holder\'s state.',
    _STATE_AT_0X1C0,
    '''void {symbol}(const struct state_holder *holder)
{
    holder->record->state = holder->state;
}
''')

MATCHING_TEMPLATES['copies_referenced_pointer_counting_reference_at_8'] = _plain_template(
    '// Share the referenced object: copy the pointer and count one more reference.',
    '''
struct referenced {
    uint8_t unknown_0x0[0x8];
    int32_t references;
};
''',
    '''void {symbol}(struct referenced **target, struct referenced *const *source)
{
    struct referenced *object = *source;
    *target = object;
    if (object)
        __sync_fetch_and_add(&object->references, 1);
}
''')

MATCHING_TEMPLATES['bool_at_0x10_of_24_byte_entry_at_0x10_by_signed_index'] = _plain_template(
    '// The flag of entry INDEX.',
    '''
struct flagged_entry {
    uint8_t unknown_0x0[0x10];
    bool flag;
    uint8_t unknown_0x11[0x7];
};

struct flagged_entries {
    uint8_t unknown_0x0[0x10];
    const struct flagged_entry *entries;
};
''',
    '''bool {symbol}(const struct flagged_entries *object, int32_t index)
{
    return object->entries[index].flag;
}
''', booleans=True)

MATCHING_TEMPLATES['true_without_second_or_without_bit_2_of_byte_0x18'] = _plain_template(
    '// Whether there is no object, or it is not marked.',
    '''
enum { low_bits = 2 };

struct marked_0x18 {
    uint8_t unknown_0x0[0x18];
    uint8_t low : low_bits;
    uint8_t marked : 1;
};
''',
    '''bool {symbol}(void *unused, const struct marked_0x18 *object)
{
    return !object || !object->marked;
}
''', booleans=True)

MATCHING_TEMPLATES['bit_1_of_byte_8_unless_bit_0'] = _plain_template(
    '// The second flag, unless the first is set.',
    '''
struct two_flags_8 {
    uint8_t unknown_0x0[0x8];
    uint8_t first : 1;
    uint8_t second : 1;
};
''',
    '''bool {symbol}(const struct two_flags_8 *object)
{
    if (object->first)
        return false;
    return object->second;
}
''', booleans=True)

MATCHING_TEMPLATES['byte_result_of_slot_0x28'] = _plain_template(
    '// What slot 0x28 of the object gives, widened.',
    '''
struct byte_source;
typedef uint8_t (*byte_method)(struct byte_source *object);

struct byte_source {
    const byte_method *virtual_table;
};

enum { byte_slot = 0x28 };
''',
    '''uint32_t {symbol}(struct byte_source *object)
{
    return object->virtual_table[byte_slot / sizeof(byte_method)](object);
}
''')

MATCHING_TEMPLATES['copies_qwords_0x40_and_0x50_to_second_and_third'] = _plain_template(
    '// Give both values.',
    '''
struct value_pair {
    uint8_t unknown_0x0[0x40];
    uint64_t first;
    uint8_t unknown_0x48[0x8];
    uint64_t second;
};
''',
    '''void {symbol}(const struct value_pair *object, uint64_t *first, uint64_t *second)
{
    *first = object->first;
    *second = object->second;
}
''')

MATCHING_TEMPLATES['true_when_dword_0x50_of_object_at_8_of_third_not_positive'] = _plain_template(
    '// Whether the held object\'s count has run out.',
    '''
struct counted_0x50 {
    uint8_t unknown_0x0[0x50];
    int32_t count;
};

struct counted_0x50_holder {
    uint8_t unknown_0x0[0x8];
    const struct counted_0x50 *object;
};
''',
    '''int32_t {symbol}(void *unused, void *also_unused, const struct counted_0x50_holder *holder)
{
    /* The original gives the test as a whole 32-bit 0 or 1 (setle, then movzx eax). */
    return holder->object->count <= 0;
}
''')

MATCHING_TEMPLATES['calls_slot_8_of_object_at_0_when_set'] = _plain_template(
    '// Notify the held object, when there is one.',
    '''
struct notified;
typedef void (*notify_method)(struct notified *object);

struct notified {
    const notify_method *virtual_table;
};

enum { notify_slot = 8 };
''',
    '''void {symbol}(struct notified *const *holder)
{
    struct notified *object = *holder;
    if (object)
        object->virtual_table[notify_slot / sizeof(notify_method)](object);
}
''')

MATCHING_TEMPLATES['sets_qword_0x68_then_forwards_to_slot_0x18_with_zero'] = _plain_template(
    '// Remember the value, then forward the call to slot 0x18 with zero in its place.',
    '''
struct remembering;
typedef uint64_t (*forwarded_method)(struct remembering *object, uint64_t second, uint64_t third, uint64_t fourth,
                                     uint64_t fifth, uint64_t sixth);

struct remembering {
    const forwarded_method *virtual_table;
    uint8_t unknown_0x8[0x60];
    uint64_t value;
};

enum { forwarded_slot = 0x18 };
''',
    '''uint64_t {symbol}(struct remembering *object, uint64_t value, uint64_t third, uint64_t fourth, uint64_t fifth,
                 uint64_t sixth)
{
    object->value = value;
    return object->virtual_table[forwarded_slot / sizeof(forwarded_method)](object, 0, third, fourth, fifth, sixth);
}
''')


def _inline_text_template(header, character, string_offset, inline):
    """The text of a string with an INLINE-character buffer at STRING_OFFSET, its capacity 0x18 further on."""
    return _plain_template(
        header,
        f'''
enum {{ inline_characters = {inline} }};

struct inline_string {{
    uint8_t unknown_0x0[{string_offset:#x}];
    union {{
        {character} buffer[inline_characters];
        {character} *pointer;
    }} text;
    uint64_t length;
    uint64_t capacity;
}};
''',
        f'''{character} *{{symbol}}(struct inline_string *string)
{{
    return string->capacity >= inline_characters ? string->text.pointer : string->text.buffer;
}}
''')


MATCHING_TEMPLATES['wide_text_of_string_at_0x50_by_capacity_at_0x68'] = _inline_text_template(
    '// The string\'s characters: in its own buffer while they fit, else where the pointer points.', 'uint16_t', 0x50, 8)
MATCHING_TEMPLATES['wide_text_of_string_at_0x38_by_capacity_at_0x50'] = _inline_text_template(
    '// The string\'s characters: in its own buffer while they fit, else where the pointer points.', 'uint16_t', 0x38, 8)
MATCHING_TEMPLATES['text_of_string_at_0x20_by_capacity_at_0x38'] = _inline_text_template(
    '// The string\'s characters: in its own buffer while they fit, else where the pointer points.', 'char', 0x20, 16)

MATCHING_TEMPLATES['points_at_offset_0x1e_of_third_from_second'] = _plain_template(
    '// Point at the part of BASE the header locates, and remember the header.',
    '''
struct part_header {
    uint8_t unknown_0x0[0x1e];
    uint16_t offset;
};

struct part_view {
    uint8_t *at;
    const struct part_header *header;
};
''',
    '''void {symbol}(struct part_view *view, uint8_t *base, const struct part_header *header)
{
    view->at = base + header->offset;
    view->header = header;
}
''')


def _forward_with_size_template(slot, kept):
    """Forward the call to SLOT with a size of 0x10 in argument POSITION; KEPT names the arguments passed on."""
    return _plain_template(
        f'// Forward the call to slot {slot:#x} with a size of 0x10.',
        f'''
#define FORWARDED_SIZE 0x10

struct forwarded;
typedef uint64_t (*forwarded_method)(struct forwarded *object, uint64_t second, uint64_t third, uint64_t fourth,
                                     uint64_t fifth, uint64_t sixth);

struct forwarded {{
    const forwarded_method *virtual_table;
}};

enum {{ forwarded_slot = {slot:#x} }};
''',
        f'''uint64_t {{symbol}}(struct forwarded *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth,
                 uint64_t sixth)
{{
    return object->virtual_table[forwarded_slot / sizeof(forwarded_method)]({kept});
}}
''')


MATCHING_TEMPLATES['forwards_to_slot_0x68_with_fourth_0x10'] = _forward_with_size_template(
    0x68, 'object, second, third, FORWARDED_SIZE, fifth, sixth')
MATCHING_TEMPLATES['forwards_to_slot_0x58_with_third_0x10'] = _forward_with_size_template(
    0x58, 'object, second, FORWARDED_SIZE, fourth, fifth, sixth')

MATCHING_TEMPLATES['bit_0_of_byte_0x18_of_second_or_false'] = _plain_template(
    '// The object\'s flag, false without an object.',
    '''
struct flag_0x18 {
    uint8_t unknown_0x0[0x18];
    uint8_t flag : 1;
};
''',
    '''bool {symbol}(void *unused, const struct flag_0x18 *object)
{
    return object ? object->flag : 0;
}
''', booleans=True)

MATCHING_TEMPLATES['copies_vector_at_0x10_of_second_to_first'] = _plain_template(
    '// Give a copy of the object\'s vector.',
    '''
#define VECTOR4_BYTES 16
#define FLOAT_ALIGNMENT 4
/* The original copies with unaligned 16-byte moves (vmovups), so the vector type is only 4-aligned;
   a struct of four floats matches 40.0%. */
typedef float unaligned_vector4 __attribute__((vector_size(VECTOR4_BYTES), aligned(FLOAT_ALIGNMENT)));

struct vector_source {
    uint8_t unknown_0x0[0x10];
    unaligned_vector4 value;
};
''',
    '''unaligned_vector4 *{symbol}(unaligned_vector4 *out, const struct vector_source *object)
{
    *out = object->value;
    return out;
}
''')

# Layout checks for batch 49's matching sources (struct, member, offset), from the structs' layouts.
MATCHING_TEMPLATES['forwards_to_slot_0x28_of_object_at_8_when_set']['pins'] = [
    ('forwarding_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['forwards_to_slot_0x18_of_object_at_8_when_set']['pins'] = [
    ('forwarding_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['count_of_24_byte_entries_from_0x10_to_0x18']['pins'] = [
    ('entry_range', 'begin', 0x10),
    ('entry_range', 'end', 0x18),
]
MATCHING_TEMPLATES['pointer_at_40_byte_entry_of_array_at_8_plus_8']['pins'] = [
    ('entry_40_array', 'entries', 0x8),
]
MATCHING_TEMPLATES['terminates_wide_text_at_8_at_count_below_capacity_at_0x10']['pins'] = [
    ('wide_text', 'characters', 0x8),
    ('wide_text', 'capacity', 0x10),
]
MATCHING_TEMPLATES['dword_0xc_of_16_byte_entry_at_0x30_of_object_at_8_or_zero']['pins'] = [
    ('entry_16', 'value', 0xc),
    ('entry_16_table', 'entries', 0x30),
    ('entry_16_holder', 'table', 0x8),
]
MATCHING_TEMPLATES['true_when_dword_0x1c0_at_most_1_and_qwords_0x40_and_0x10_clear']['pins'] = [
    ('idle_state', 'first', 0x10),
    ('idle_state', 'second', 0x40),
    ('idle_state', 'pending', 0x1c0),
]
MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_8_bytes_into_buffer_at_0x10']['pins'] = [
    ('read_target', 'buffer', 0x10),
]
MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_4_bytes_into_buffer_at_0x10']['pins'] = [
    ('read_target', 'buffer', 0x10),
]
MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_3_bytes_into_buffer_at_0x10']['pins'] = [
    ('read_target', 'buffer', 0x10),
]
MATCHING_TEMPLATES['true_when_slot_0x18_of_second_reads_2_bytes_into_buffer_at_0x10']['pins'] = [
    ('read_target', 'buffer', 0x10),
]
MATCHING_TEMPLATES['address_at_offset_0x18_of_object_at_0_when_byte_7_set']['pins'] = [
    ('located', 'present', 0x7),
    ('located', 'offset', 0x18),
]
MATCHING_TEMPLATES['copies_qword_of_third_to_0x40_when_set']['pins'] = [
    ('taken_value', 'value', 0x40),
]
MATCHING_TEMPLATES['aligns_qword_0x10_past_16_byte_header_to_4']['pins'] = [
    ('aligned_position', 'position', 0x10),
]
MATCHING_TEMPLATES['clears_byte_0xa1c_of_object_at_8_of_second_and_gives_1']['pins'] = [
    ('far_flag', 'flag', 0xa1c),
    ('far_flag_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['steps_word_cursor_at_0_back_when_above_start_at_8']['pins'] = [
    ('word_cursor', 'start', 0x8),
]
MATCHING_TEMPLATES['calls_slot_0x40_of_object_at_0x58_when_set']['pins'] = [
    ('notified_holder', 'object', 0x58),
]
MATCHING_TEMPLATES['sets_qword_0x1c0_of_object_at_8_to_3']['pins'] = [
    ('state_record', 'state', 0x1c0),
    ('state_holder', 'record', 0x8),
    ('state_holder', 'state', 0x10),
]
MATCHING_TEMPLATES['sets_qword_0x1c0_of_object_at_8_to_2']['pins'] = [
    ('state_record', 'state', 0x1c0),
    ('state_holder', 'record', 0x8),
    ('state_holder', 'state', 0x10),
]
MATCHING_TEMPLATES['copies_qword_0x10_to_0x1c0_of_object_at_8']['pins'] = [
    ('state_record', 'state', 0x1c0),
    ('state_holder', 'record', 0x8),
    ('state_holder', 'state', 0x10),
]
MATCHING_TEMPLATES['copies_referenced_pointer_counting_reference_at_8']['pins'] = [
    ('referenced', 'references', 0x8),
]
MATCHING_TEMPLATES['bool_at_0x10_of_24_byte_entry_at_0x10_by_signed_index']['pins'] = [
    ('flagged_entry', 'flag', 0x10),
    ('flagged_entries', 'entries', 0x10),
]
MATCHING_TEMPLATES['copies_qwords_0x40_and_0x50_to_second_and_third']['pins'] = [
    ('value_pair', 'first', 0x40),
    ('value_pair', 'second', 0x50),
]
MATCHING_TEMPLATES['true_when_dword_0x50_of_object_at_8_of_third_not_positive']['pins'] = [
    ('counted_0x50', 'count', 0x50),
    ('counted_0x50_holder', 'object', 0x8),
]
MATCHING_TEMPLATES['sets_qword_0x68_then_forwards_to_slot_0x18_with_zero']['pins'] = [
    ('remembering', 'value', 0x68),
]
MATCHING_TEMPLATES['wide_text_of_string_at_0x50_by_capacity_at_0x68']['pins'] = [
    ('inline_string', 'text', 0x50),
    ('inline_string', 'length', 0x60),
    ('inline_string', 'capacity', 0x68),
]
MATCHING_TEMPLATES['wide_text_of_string_at_0x38_by_capacity_at_0x50']['pins'] = [
    ('inline_string', 'text', 0x38),
    ('inline_string', 'length', 0x48),
    ('inline_string', 'capacity', 0x50),
]
MATCHING_TEMPLATES['text_of_string_at_0x20_by_capacity_at_0x38']['pins'] = [
    ('inline_string', 'text', 0x20),
    ('inline_string', 'length', 0x30),
    ('inline_string', 'capacity', 0x38),
]
MATCHING_TEMPLATES['points_at_offset_0x1e_of_third_from_second']['pins'] = [
    ('part_header', 'offset', 0x1e),
    ('part_view', 'header', 0x8),
]
MATCHING_TEMPLATES['copies_vector_at_0x10_of_second_to_first']['pins'] = [
    ('vector_source', 'value', 0x10),
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('family')
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--matching', action='store_true', help='write the matching source instead of the replacement')
    a = ap.parse_args()
    rows = [f for f in fam.families(a.root) if f['family'] == a.family]
    if not rows:
        print(f'family_emit: {a.family} has no row in symbols/families.csv', file=sys.stderr)
        return 1
    if a.matching:
        path, text = matching_path(a.root, rows[0]), render_matching(a.root, a.family)
    else:
        path = os.path.join(a.root, 'game', rows[0]['system'], f'{a.family}.cpp')
        text = render(a.root, a.family)
    if a.check:
        current = None
        if os.path.isfile(path):
            with open(path) as f:
                current = f.read()
        if current != text:
            flag = ' --matching' if a.matching else ''
            print(f'family_emit: {os.path.relpath(path, a.root)} is stale; run tools/family_emit.py {a.family}{flag}',
                  file=sys.stderr)
            return 1
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    print(f'family_emit: wrote {os.path.relpath(path, a.root)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
