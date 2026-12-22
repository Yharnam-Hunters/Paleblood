# Function families

The executable holds tens of thousands of tiny functions that the compiler emitted many times
over with the same bytes: an empty virtual method is a lone `ret`, a getter is
`mov rax, [rdi+K]; ret`. A **family** replaces every one of them with one readable body (one per
parameter value, such as the field offset), proved by the same differential test as a
hand-written function, run in batches.

Families make the function count move much faster than the byte count: a family member is one to
a few bytes. `tools/progress.py` reports family members on their own row in both counts and bytes
so the numbers read honestly.

## Tables

| File | Holds |
|---|---|
| `symbols/families.csv` | one row per family: name, system, exact byte shape, return class, the pre-registered member count and bytes, a note |
| `symbols/families/<family>.csv` | one row per member: address, size, extent (the member plus its NOP padding), shape parameter, status |
| `symbols/families/<family>.verification.csv` | one row per member in the `symbols/verification.csv` format: the latest `verify.py family --record` |
| `symbols/families/<family>.matching.csv` | one row per member in the `symbols/matching.csv` format: the latest `match.py family --record` ([MATCHING.md](MATCHING.md), "Families") |
| `symbols/families/<family>.reviews.csv` | one row per reviewed member in the `symbols/reviews.csv` format (a family's rows would overflow `symbols/reviews.csv`); a newer review replaces the member's row (`tools/families.py` `write_reviews`), and git keeps the earlier ones |

Members are not in `symbols/functions.csv` or `game/hooks.csv`, which keeps every table under the
repository's 2 MB file limit. A member is named `<system>_<family>_<address>` (for example
`leaf_returns_nothing_00406600`); its replacement is `bb_<system>_<family>`, or
`bb_<system>_<family>_<value>` for a shape with a parameter. `tools/gen_hooks.py` builds the
family hook table from the member tables, and `tools/validate_functions.py` checks all three
tables (CI).

When a callback table needs the guest address of an already verified member, include
`verified_family_entries.h` from game C++ code. The game build generates an address constant in
`game::family_entry` for each verified member, using its canonical member name. Use that constant
in the named binding for the callback. Members sharing a replacement still have distinct guest
addresses. Removing or demoting a referenced member makes its name unavailable at compile time.

## Who is a member

`tools/family_scan.py write FAMILY` reads your own dump's `eboot.elf` (read only) and the function
extents in `symbols/ghidra_functions.csv`. A function is a member only when:

- its bytes, from its start to its exported size, are exactly the family's shape (a shape is hex
  bytes and at most one parameter field: `{u8}`, `{d8}` a positive displacement, `{u32}`, `{d32}` a positive 32-bit displacement);
- every byte after it up to the next function is the compiler's NOP padding, and that extent is
  at least 14 bytes, so the hook's absolute jump overwrites only padding (QUIRKS.md: a hook is a
  14-byte jump; a member shorter than that is hooked across its own padding, never into the next
  function). The next function is the next one in `symbols/ghidra_functions.csv`, or an earlier
  address after the member that a relative relocation points at: Ghidra misses functions only
  reached through a pointer, such as the `.init_array` entry that often follows a static
  initializer;
- no relocation writes into its extent, no community patch line (`--patches`) does, it has no row
  in `symbols/functions.csv` and no source file under `game/` names its address (a declared
  original or an observe hook).

The scan prints how many functions each rule excluded. The member count and bytes are written
into `symbols/families.csv` before the table is generated: `write` refuses a table whose numbers
differ. `family_scan.py check` re-checks every member against the executable.

Shapes are deliberately narrow. A body that reads memory the case does not control (a global, a
RIP-relative load), calls anything, or writes only part of a register (`mov al, 1` keeps the
caller's upper bytes of `rax`) is not a family: no synthetic case can stand for the value it
depends on.

### Relative shapes

The one exception is a **relative shape**: copies of one larger function that the compiler
emitted at many addresses (an inline function's guarded static initializer, say), which differ
only in their rip-relative and call displacements because they sit at different addresses. A
relative shape is hex bytes, `{rel:TARGET}` fields and at most one parameter field:

- `{rel:0x05acebc8}` is a 4-byte displacement (a rip-relative operand, or a call or jump out of
  the function) that must reach `0x05acebc8` from the end of the field;
- `{rel:0x05acebc8+1}` reaches it from that many bytes after the field, for an instruction that
  ends with an immediate after its displacement (`cmp byte ptr [rip+d], 0`).

A member's bytes outside the fields are exactly the shape's, and every field, at the member's own
address, reaches its target: every member is the same code reaching the same globals and the same
functions. Jumps inside the function stay plain bytes (they are the same wherever the copy is). A
parameter field is read as in any other shape: the copies then differ in that value too
(`frees_object_through_thread_allocator`: the class size), and the replacement is one function
per value, generated by `tools/family_emit.py` like the leaf families'.
The other rules above (padding, extent, relocations, patch lines, named functions) apply
unchanged, and `family_scan.py check` re-checks each field of every member.

`family_scan.py relative-shape ADDRESS` writes the shape of one function from its disassembly
(needs Capstone), and checks that it matches the function itself. The cases of a relative family
control the globals and stub the calls the shape reaches, as a hand replacement's cases do, so
they stand for every member. Its replacement is usually a thin entry point over the hand
replacement of one copy, named so that the family's source hash covers that body
(`bb_<system>_<family>` and the hand replacement `bb_<system>_<family>_<address>` share the
family's name). Its members are as large as that function, so the recorder's hook fits in them:
they reach verified through recordings like a hand replacement, and a relative family has no
matching template in `tools/family_emit.py`.

### Finding families

- `family_scan.py relative-census` groups every function that could still become a member (in no
  family, not named, padded like a member) by its relative shape and lists the groups with the
  largest byte totals: the candidates for new families.
- `family_scan.py growth` scans every family's shape again and lists the members its table lacks.
  A table holds the members of the function list it was written against; when
  `symbols/ghidra_functions.csv` grows, a family can gain members.

Pass `--patches` with the pinned community patch XML to both, as `write` requires.

## Verification

```
tools/verify.py family --family returns_nothing --jobs 10 --out summary.json [--record]
```

Every member runs its edge cases (`game/<system>/family_cases.py`) on the original and on the
replacement, compared exactly as `verify.py run` compares one function. Members are split into
shards; each shard is one harness process per side (`tools/harness.py --plan`) that maps the image
and loads the game library once, and every case still runs in its own fork. The cases seed `rax`
and the argument registers with values no replacement could guess and compare them after the call,
point every argument at a probe buffer, and compare all writable memory.

**Mutants.** On a sample of members (spread over the table, at least one per parameter value)
every mutant the family lists (`test/family_mutants.c`, built as `libbbfamily_mutants.so`; never
in the game library), and for a parameterized family the replacement of a neighbouring value, run
in place of the real body. Each must fail on every sampled member with a clean witness (a case
both sides ran to the end, without a fault or a harness error such as an unscripted call, that
still differs), or the run fails; a mutant that only faults is reported as `faulted`.

`--record` writes the per-member results and moves passing members from `replaced` to
`edge-verified`; a run with any failure or surviving mutant records nothing. `--out` is what
`tools/session_report.py --verify` reads: the report lists each changed family, and CI refuses a
family change without a clean summary.

**Verified** needs what it needs for any function (CONTRIBUTING.md): a current, passing edge
result, current recorded results **or** a current byte-exact match with `targets_checked=yes`, and
an approved independent review. Recordings cannot be made for most members: the recorder's hook
needs room to relocate the function's first instructions, and a member is one to six bytes
followed by padding. So members use the matching path ([MATCHING.md](MATCHING.md), "Families"):
`tools/match.py family FAMILY --record` compares every member with the family's generated
matching source, and the independent review of the family writes one row per member it approves
in `symbols/families/<family>.reviews.csv` (its notes say "family review"). Then

```
tools/promote.py --families
```

moves each `edge-verified` member with all three to `verified`. It runs nothing: it reads the
recorded evidence, and `tools/validate_functions.py` applies the same rule in CI.

## Families

| Family | Shape | What the members are |
|---|---|---|
| `returns_nothing` | `c3` | empty functions: empty virtual methods and callbacks that do nothing |
| `zeroes_record_and_stores_first_argument` | 126 exact bytes (`symbols/families.csv`) | record initializers: clear 15 words at the second argument, store the first after them, return 0 |
| `returns_zero` | `31 c0 c3` | functions that return false, null or 0 (all of rax) |
| `returns_constant` | `b8 {u32} c3` | functions that return a fixed number, zero-extended to rax |
| `matches_sixteen_byte_key` | 45 exact bytes | key matches: the size argument is 16 and the key equals the 16 bytes at +0x18 |
| `counts_list_nodes` | 28 exact bytes | the length of the singly linked list at +0x30 (next pointer at +0x10) |
| `reads_nth_list_node_dword` | 34 exact bytes | the dword at +0x18 of the nth node of the list at +0x30, or 0 |
| `reads_qword_field` | `48 8b 47 {d8} c3` | getters of a 64-bit field (often a pointer) K bytes into the object |
| `reads_far_qword_field` | `48 8b 87 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `reads_dword_field` | `8b 47 {d8} c3` | getters of a 32-bit field, zero-extended |
| `reads_far_dword_field` | `8b 87 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `reads_word_field` | `0f b7 47 {d8} c3` | getters of a 16-bit field, zero-extended |
| `reads_far_word_field` | `0f b7 87 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `reads_byte_field` | `0f b6 47 {d8} c3` | getters of an 8-bit field, zero-extended (`mov al, [rdi+K]` is excluded) |
| `reads_far_byte_field` | `0f b6 87 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `field_address` | `48 8d 47 {d8} c3` | the address of a member or base-class part, K bytes into the object |
| `tail_calls_virtual_function` | `48 8b 07 48 8b 40 {d8} ff e0` | tail-call slot K of the object's virtual table with the same arguments |
| `tail_jumps_through_virtual_slot` | `48 8b 07 ff 60 {d8}` | tail-call slot K of the object's virtual table with the same arguments (`jmp [rax+K]`) |
| `tail_jumps_through_first_virtual_slot` | `48 8b 07 ff 20` | the same for the first slot (`jmp [rax]`) |
| `passes_flag_to_virtual_function` | `48 8b 07 48 8b 40 {d8} ba 01 00 00 00 ff e0` | tail-call slot K of the object's virtual table with the third argument 1 |
| `passes_part_at_0xe8_to_virtual_0x68` | `48 8b 07 48 8b 40 68 48 81 c6 e8 00 00 00 ff e0` | tail-call slot 0x68 with the second argument plus 0xe8 |
| `adjusts_base_and_passes_part_at_0xe8` | `48 8b 47 e0 48 83 c7 e0 48 8b 40 68 48 81 c6 e8 00 00 00 ff e0` | from a base 0x20 into the object: tail-call its slot 0x68 with the second argument plus 0xe8 |
| `tail_calls_member_at_0x10` | `48 8b 7f 10 48 8b 07 48 8b 40 {d8} ff e0` | tail-call slot K of the object the pointer at +0x10 points at, with the same other arguments |
| `passes_dword_argument_to_member_at_8` | `8b 36 48 8b 7f 08 48 8b 07 48 8b 40 {d8} ff e0` | tail-call slot K of the object the pointer at +8 points at, with the dword the second argument points at |
| `calls_member_at_8_with_constant` | `55 48 89 e5 48 8b 7f 08 48 8b 07 be {u32} ff 50 40 5d c3` | call slot 0x40 of the object the pointer at +8 points at with a constant, and return its result |
| `exports_member_at_0x20_and_tail_calls_it` | `48 8b 47 20 48 89 06 48 8b 7f 20 48 8b 07 ff 60 08` | store the pointer at +0x20 through the second argument, then tail-call slot 8 of that object |
| `tail_calls_virtual_unless_null` | `48 85 ff 74 09 48 8b 07 48 8b 40 {d8} ff e0 b8 25 00 00 00 c3` | tail-call slot K of the object's virtual table; a null object returns 0x25 |
| `tail_jumps_through_member_at_8` | `48 8b 7f 08 48 8b 07 ff 60 {d8}` | tail-call slot K of the object the pointer at +8 points at (`jmp [rax+K]`) |
| `tail_jumps_through_member_at_0x10` | `48 8b 7f 10 48 8b 07 ff 60 {d8}` | tail-call slot K of the object the pointer at +0x10 points at (`jmp [rax+K]`) |
| `tail_calls_member_at_8` | `48 8b 7f 08 48 8b 07 48 8b 40 {d8} ff e0` | tail-call slot K of the object the pointer at +8 points at, with the same other arguments |
| `tail_calls_far_virtual_slot` | `48 8b 07 48 8b 80 {u32} ff e0` | tail-call slot K (32-bit offset) of the object's virtual table with the same arguments |
| `tail_jumps_through_far_virtual_slot` | `48 8b 07 ff a0 {u32}` | tail-call slot K (32-bit offset) of the object's virtual table (`jmp [rax+K]`) |
| `tail_jumps_through_table_with_second_argument` | `48 89 f8 48 89 f7 ff 60 {d8}` | tail-call entry K of the function table the first argument points at, with the second argument first |
| `far_field_address` | `48 8d 87 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `reads_first_qword` | `48 8b 07 c3` | getters of the 64-bit field at the start of the object |
| `reads_first_dword` | `8b 07 c3` | getters of the 32-bit field at the start of the object |
| `reads_float_field` | `c5 fa 10 47 {d8} c3` | getters of a float field (all of xmm0: the load clears its upper bits) |
| `writes_float_field` | `c5 fa 11 47 {d8} c3` | setters of a float field from xmm0 |
| `writes_double_field` | `c5 fb 11 47 {d8} c3` | setters of a double field from xmm0 |
| `reads_signed_word_field` | `0f bf 47 {d8} c3` | getters of a signed 16-bit field, sign-extended to 32 bits |
| `reads_signed_byte_field` | `0f be 47 {d8} c3` | getters of a signed 8-bit field, sign-extended to 32 bits |
| `writes_qword_field` | `48 89 77 {d8} c3` | setters of a 64-bit field from the second argument |
| `writes_wide_string_at_0x28_to_sink` | 72 exact bytes | write the text of the wide string at +0x28 and the record's slot 0x60 value through the sink's slot 0x90 |
| `writes_wide_string_through_0x20_to_sink` | 76 exact bytes | the same with the wide string the pointer at +0x20 points at |
| `writes_text_at_0x20_to_sink` | 62 exact bytes | the same with the text pointer at +0x20 |
| `toggles_flag_at_8_through_first_virtual` | 67 exact bytes | switch on (second argument not 0) or off through slot 0 and keep the state in the byte at +8 |
| `toggles_flag_at_0x20_through_first_virtual` | 67 exact bytes | the same with the state in the byte at +0x20 |
| `resets_wide_string_at_8` | 59 exact bytes | free the heap text of the wide string at +8 through its allocator and empty it |
| `resets_wide_string_at_0x10` | 59 exact bytes | the same with the wide string at +0x10 |
| `tail_calls_slot_0_of_nth_node_at_0x30` | 37 exact bytes | tail-call slot 0 of the nth node of the list at +0x30 (next pointers at +0x10), or return 0 |
| `shifts_arguments_into_virtual_0x88` | 32 exact bytes | tail-call slot 0x88 with the second argument dropped, the low byte of the sixth and 0 |
| `calls_0x78_stores_dword_at_0x20_calls_0xa8` | 46 exact bytes | call slot 0x78 with 0, store a dword at +0x20, call slot 0xa8, set the byte at +8 |
| `flushes_pending_through_member_at_0x40` | 92 exact bytes | when the object behind +0x40 has work and is not busy, call its slots 0x18 and 0x20 and clear its count |
| `tail_calls_0x68_of_what_0x38_returns` | 36 exact bytes | call slot 0x38, then tail-call slot 0x68 of the object it returned with the second argument |
| `erases_subtree_with_wide_string_at_0x28` | 124 exact bytes | the same, resetting the wide string at +0x28 of each node first |
| `writes_far_qword_field` | `48 89 b7 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `writes_dword_field` | `89 77 {d8} c3` | setters of a 32-bit field |
| `writes_far_dword_field` | `89 b7 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `writes_word_field` | `66 89 77 {d8} c3` | setters of a 16-bit field |
| `calls_delegate_with_argument_field_0x10` | 50 exact bytes | when set: the delegate at +8 with the qword at +0x10 of the second argument and the dword at +0x28 |
| `calls_delegate_with_argument_field_8` | 50 exact bytes | when set: the delegate at +8 with the qword at +8 of the second argument and the dword at +0x28 |
| `calls_delegate_with_dword_at_0x20` | 46 exact bytes | when set: the delegate at +8 with the dword at +0x20 |
| `calls_delegate_at_0x18_with_dword_at_0x40` | 39 exact bytes | when set: the delegate at +0x18 with the second argument and the dword at +0x40 |
| `calls_flagged_delegate_with_dword_at_0x18` | 40 exact bytes | when the flag 0x40 at +0xb is set: the method at +0x20 on the object at +0x10 with the dword at +0x18 |
| `calls_delegate_with_part_of_argument_target` | 57 exact bytes | when set: the delegate at +8 with the part 0x28 into what the second argument points at, and the dword at +0x20 |
| `forwards_to_delegate_at_0x10` | 30 exact bytes | tail-call the delegate at +0x10 with the same other arguments |
| `forwards_to_delegate_at_0x18` | 30 exact bytes | tail-call the delegate at +0x18 with the same other arguments |
| `forwards_to_delegate_at_0x20` | 30 exact bytes | tail-call the delegate at +0x20 with the same other arguments |
| `calls_delegate_at_0x50_when_argument_flagged` | 40 exact bytes | when the flag 0x10 at +0x3d of the second argument is set: the delegate at +0x50 with the dword at +0x68 |
| `writes_far_word_field` | `66 89 b7 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `writes_byte_field` | `40 88 77 {d8} c3` | setters of an 8-bit field (a bool or small enum) |
| `writes_far_byte_field` | `40 88 b7 {d32} c3` | the same, with the field 0x80 bytes or more into the object |
| `writes_first_qword` | `48 89 37 c3` | setters of the 64-bit field at the start of the object |
| `writes_first_dword` | `89 37 c3` | setters of the 32-bit field at the start of the object |
| `stores_one_in_byte_field` | `c6 47 {d8} 01 c3` | constant setters: the byte field gets 1 (a flag set to true) |
| `clears_byte_field` | `c6 47 {d8} 00 c3` | constant setters: the byte field gets 0 (a flag set to false) |
| `clears_qword_field` | `48 c7 47 {d8} 00 00 00 00 c3` | constant setters: the qword field gets 0 (often a null pointer) |
| `clears_dword_field` | `c7 47 {d8} 00 00 00 00 c3` | constant setters: the dword field gets 0 |
| `stores_one_in_dword_field` | `c7 47 {d8} 01 00 00 00 c3` | constant setters: the dword field gets 1 |
| `stores_all_bits_in_dword_field` | `c7 47 {d8} ff ff ff ff c3` | constant setters: the dword field gets all bits set (-1, often "none") |
| `clears_first_qword` | `48 c7 07 00 00 00 00 c3` | constant setters: the qword field gets 0 |
| `clears_first_dword` | `c7 07 00 00 00 00 c3` | constant setters: the dword field gets 0 |
| `clears_first_byte` | `c6 07 00 c3` | constant setters: the byte field gets 0 |
| `stores_one_in_first_byte` | `c6 07 01 c3` | constant setters: the byte field gets 1 |
| `returns_first_argument` | `48 89 f8 c3` | identity functions: return the first argument |
| `stores_constant_in_first_dword_returning_object` | `c7 07 {u32} 48 89 f8 c3` | store a constant (a type or kind tag) in the first dword and return the object |
| `reads_dword_through_pointer_at_8` | `48 8b 47 08 8b 40 {d8} c3` | the dword K bytes into the object that the pointer at +8 points at |
| `reads_qword_through_pointer_at_8` | `48 8b 47 08 48 8b 40 {d8} c3` | the qword K bytes into the object that the pointer at +8 points at |
| `address_through_pointer_at_8` | `48 8b 47 08 48 83 c0 {d8} c3` | the address K bytes into the object that the pointer at +8 points at |
| `returns_all_bits` | 8 exact bytes | functions that return -1 (all 64 bits set) |
| `resets_first_qword_returning_object` | 11 exact bytes | clear the first qword and return the object |
| `adjusts_pointer_at_8_unless_null` | 22 exact bytes | the pointer at +8 plus 0xd0 (a part of the object it points at), or null |
| `reads_wide_string_text_at_0x30` | 19 exact bytes | the text of the wide string the pointer at +0x30 points at (inline below capacity 8) |
| `writes_top_four_bits_of_first_dword` | 15 exact bytes | set bits 28..31 of the first dword |
| `writes_low_ten_bits_of_first_dword` | 18 exact bytes | set bits 0..9 of the first dword |
| `packs_first_dword_from_two_bit_fields` | 14 exact bytes | set the first dword to two bit fields (bits 0..9 and 28..31), the rest clear |
| `returns_second_argument` | `48 89 f0 c3` | return the second argument |
| `increments_dword_field` | `8b 47 08 ff c0 89 47 08 c3` | increment the DWORD at offset eight modulo 2^32, store it and return the zero-extended result; this family compares the defined machine result, while the original C++ declarations are unknown |
| `counts_up_dword_of_second_argument` | `48 85 f6 74 03 ff 46 {u8} 48 89 f0 c3` | count up (wrapping) the DWORD at offset K of the second argument unless it is null and return the argument: the resource cap holder's add reference (K 0x60) and add hold (K 0x64, and the texture repository's copy); byte-exact with the original compiler |
| `atomically_increments_dword_at_8` | `b8 01 00 00 00 f0 0f c1 47 08 c3` | atomic increments of the 32-bit count 8 bytes into the object, returning the old count |
| `reads_pointer_without_low_bit` | `48 8b 47 {d8} 48 83 e0 fe c3` | getters of a 64-bit field with its low bit (a tag) cleared |
| `clears_first_two_qwords` | 16 exact bytes | clear the first 16 bytes of the object |
| `clears_first_four_qwords` | 32 exact bytes | clear the first 32 bytes of the object |
| `clears_two_qwords_and_a_dword` | 23 exact bytes | clear the first 20 bytes of the object (two qwords and a dword) |
| `returns_float_zero` | `c5 f8 57 c0 c3` | functions that return 0.0f (all of xmm0 zero) |
| `initialize_static_wide_string` | relative, 205 bytes (0x0217ffb0's) | copies of the guarded static initializer of one empty wide string (`engine/static_wide_string_init.cpp`) |
| `frees_object_through_thread_allocator` | 60 bytes, `{rel:0x057e40f8}` and `{u32}` | hand an object back to the thread's allocator with its allocation size, or the class size K when it says 0xffff |
| `posts_event_to_delegate_at_0x50` | 102 bytes, two `{rel:...}` and `{u32}` | post the event {K, a dword, a qword} to the delegate at +0x50 with its context, when it is set |
| `calls_delegate_at_0x18_else_virtual_0x80` | 63 bytes, one `{rel:...}` | call the delegate at +0x18 with the second argument, or else slot 0x80 of the second argument with a fixed address |
| `deleting_destructor_freeing_0x28_bytes` | 66 bytes, two `{rel:...}` | store the base vtable, then free the object's 0x28 bytes through the thread's allocator |
| `posts_text_event_to_delegate_at_0x50` | 150 bytes, five `{rel:...}` | assign the text at +0x48 to a wide string and post it to the delegate at +0x50 |
| `posts_record_event_to_delegate_at_0x8` | 165 bytes, five `{rel:...}` | build an event object from a record and post it to the delegate at +8 |
| `deletes_sized_through_thread_allocator` | 52 bytes, `{rel:0x057e40f8}` and `{u32}` | hand a pointer, unless it is null, to the thread's allocator's sized free with the size K |
| `allocates_from_thread_allocator` | 39 bytes, `{rel:0x057e40f8}` and `{u32}` | allocate K bytes from the thread's allocator |
| `destroys_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with one shared destructor, then delete it |
| `destroys_with_0x024b5a60` | 5 bytes, `{rel:0x024b5a60}` | the non-deleting twin: only the shared destructor |
| `destroys_with_0x01402180` | 5 bytes, `{rel:0x01402180}` | the non-deleting twin of `destroys_with_0x01402180_then_deletes`: only the destructor |
| `destroys_with_0x010e7ca0` | 5 bytes, `{rel:0x010e7ca0}` | the non-deleting twin of `destroys_with_0x010e7ca0_then_deletes`: only the destructor |
| `destroys_with_0x01640e70` | 5 bytes, `{rel:0x01640e70}` | the non-deleting twin of `destroys_with_0x01640e70_then_deletes`: only the destructor |
| `destroys_with_0x01401dc0` | 5 bytes, `{rel:0x01401dc0}` | the non-deleting twin of `destroys_with_0x01401dc0_then_deletes`: only the destructor |
| `destroys_with_0x0139c4f0` | 5 bytes, `{rel:0x0139c4f0}` | the non-deleting twin of `destroys_with_0x0139c4f0_then_deletes`: only the destructor |
| `destroys_with_0x010ee390` | 5 bytes, `{rel:0x010ee390}` | the non-deleting twin of `destroys_with_0x010ee390_then_deletes`: only the destructor |
| `destroys_with_0x016ea820` | 5 bytes, `{rel:0x016ea820}` | the non-deleting twin of `destroys_with_0x016ea820_then_deletes`: only the destructor |
| `destroys_with_0x02afd720` | 5 bytes, `{rel:0x02afd720}` | the non-deleting twin of `destroys_with_0x02afd720_then_deletes`: only the destructor |
| `destroys_with_0x0274a7f0` | 5 bytes, `{rel:0x0274a7f0}` | the non-deleting twin of `destroys_with_0x0274a7f0_then_deletes`: only the destructor |
| `destroys_with_0x0244fb50_then_deletes` | 27 bytes, two `{rel:...}` | destroy the object with 0x0244fb50, then operator delete |
| `destroys_with_0x0244fb50` | 5 bytes, `{rel:0x0244fb50}` | the non-deleting twin of `destroys_with_0x0244fb50_then_deletes`: only the destructor |
| `destroys_with_0x0138cc00_then_deletes` | 27 bytes, two `{rel:...}` | destroy the object with 0x0138cc00, then operator delete |
| `destroys_with_0x0138cc00` | 5 bytes, `{rel:0x0138cc00}` | the non-deleting twin of `destroys_with_0x0138cc00_then_deletes`: only the destructor |
| `destroys_with_0x0137bd50_then_deletes` | 27 bytes, two `{rel:...}` | destroy the object with 0x0137bd50, then operator delete |
| `destroys_with_0x0137bd50` | 5 bytes, `{rel:0x0137bd50}` | the non-deleting twin of `destroys_with_0x0137bd50_then_deletes`: only the destructor |
| `destroys_with_0x013915e0_then_deletes` | 27 bytes, two `{rel:...}` | destroy the object with 0x013915e0, then operator delete |
| `destroys_with_0x013915e0` | 5 bytes, `{rel:0x013915e0}` | the non-deleting twin of `destroys_with_0x013915e0_then_deletes`: only the destructor |
| `destroys_with_0x01885070_then_deletes` | 27 bytes, two `{rel:...}` | destroy the object with 0x01885070, then operator delete |
| `destroys_with_0x01885070` | 5 bytes, `{rel:0x01885070}` | the non-deleting twin of `destroys_with_0x01885070_then_deletes`: only the destructor |
| `destroys_with_0x010f6190` | 5 bytes, `{rel:0x010f6190}` | the non-deleting twin of `destroys_with_0x010f6190_then_deletes`: only the destructor |
| `deletes_object` | 5 bytes, `{rel:0x02fbe588}` | a deleting destructor whose destructor does nothing: only operator delete |
| `initializes_static_identity_3x4_at_0x05ac5540` | 76 bytes, two `{rel:...}` | guarded static initializer: zero the 3x4 transform, then its diagonal ones |
| `initializes_static_identity_rows_at_0x05ac5570` | 70 bytes, two `{rel:...}` | guarded static initializer: the identity rows 1 0 0 0 and 0 1 0 0 |
| `calls_virtual_0x28_then_deletes_if_asked` | 41 bytes, one `{rel:...}` | call the object's virtual 0x28, then delete it when the flag says so |
| `destroys_with_0x01402180_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x01402180, then delete it |
| `forwards_to_registry_member_with_0x013878a0` | `48 83 c7 {d8} e9 {rel:0x013878a0}` | the registry member K bytes in, then 0x013878a0: add an entry under a name (0x013878e0 without the accepted flag) |
| `forwards_to_registry_member_with_0x013878e0` | `48 83 c7 {d8} e9 {rel:0x013878e0}` | the registry member K bytes in, then 0x013878e0: add an entry under a name or keep, replace or update the one there by mode; *accepted is set when the entry was registered, or the existing one was replaced, kept or handed it (modes 0, 1, 2), cleared otherwise |
| `forwards_to_registry_member_with_0x01387c60` | `48 83 c7 {d8} e9 {rel:0x01387c60}` | the registry member K bytes in, then 0x01387c60: add an entry under a name (0x01387ca0 without the accepted flag) |
| `forwards_to_registry_member_with_0x01387ca0` | `48 83 c7 {d8} e9 {rel:0x01387ca0}` | the registry member K bytes in, then 0x01387ca0: the other add under a name (it expects the existing entry in state 1 where 0x013878e0 expects 0; modes 0 and 1); *accepted as for 0x013878e0 |
| `forwards_to_registry_member_with_0x013880a0` | `48 83 c7 {d8} e9 {rel:0x013880a0}` | the registry member K bytes in, then 0x013880a0: whether the entry under a name is ready (its cached flag, or slot 0x18), then slot 0x20 of the entry |
| `forwards_to_registry_member_with_0x01387c10` | `48 83 c7 {d8} e9 {rel:0x01387c10}` | the registry member K bytes in, then 0x01387c10: slot 0x20 of the entry under a name; whether there was one |
| `forwards_to_registry_member_with_0x01387f00` | `48 83 c7 {d8} e9 {rel:0x01387f00}` | the registry member K bytes in, then 0x01387f00: remove the entry under a name and delete it through its allocator |
| `forwards_to_registry_member_with_0x01387f90` | `48 83 c7 {d8} e9 {rel:0x01387f90}` | the registry member K bytes in, then 0x01387f90: remove an entry and delete it through its allocator |
| `destroys_with_0x010e7ca0_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x010e7ca0, then delete it |
| `destroys_with_0x01401dc0_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x01401dc0, then delete it |
| `destroys_with_0x01640e70_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x01640e70, then delete it |
| `destroys_with_0x0139c4f0_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x0139c4f0, then delete it |
| `destroys_with_0x007164e0_then_frees` | 42 bytes, two `{rel:...}` | destroy the object with 0x007164e0, then free it through the allocator |
| `destroys_with_0x005696e0_then_frees` | 42 bytes, two `{rel:...}` | destroy the object with 0x005696e0, then free it through the allocator |
| `destroys_with_0x006fa840_then_frees` | 42 bytes, two `{rel:...}` | destroy the object with 0x006fa840, then free it through the allocator |
| `destroys_with_0x0045a480_then_frees` | 42 bytes, two `{rel:...}` | destroy the object with 0x0045a480, then free it through the allocator |
| `calls_empty_destructor_then_deletes` | 28 bytes, two `{rel:...}` | call an empty destructor, then delete the object |
| `destroys_with_0x010ee390_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x010ee390, then delete it |
| `destroys_with_0x016ea820_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x016ea820, then delete it |
| `destroys_with_0x02afd720_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x02afd720, then delete it |
| `destroys_with_0x0274a7f0_then_deletes` | 28 bytes, two `{rel:...}` | destroy the object with 0x0274a7f0, then delete it |
| `destroys_with_0x006fbd50_then_frees` | 42 bytes, two `{rel:...}` | destroy the object with 0x006fbd50, then free it through the allocator |
| `releases_member_at_0xc0_then_destroys_base` | 87 bytes, three `{rel:...}` | a scaleform destructor: store the vtable, release the member at +0xc0, then destroy the base class |
| `releases_member_at_0xc0_then_destroys_and_frees` | 109 bytes, four `{rel:...}` | the deleting twin: the same, then free the object through the allocator |
| `sets_static_vtable_at_0x05ac59b0` | 41 bytes, three `{rel:...}` | guarded static initializer: store a vtable in the static object at 0x05ac59b0 once |
| `sets_static_vtable_at_0x05ac59c0` | 41 bytes, three `{rel:...}` | guarded static initializer: store a vtable in the static object at 0x05ac59c0 once |
| `sets_static_vtable_at_0x05ac59d0` | 41 bytes, three `{rel:...}` | guarded static initializer: store a vtable in the static object at 0x05ac59d0 once |
| `stores_vtable_0x05541b90_then_releases_member_at_8` | 30 bytes, one `{rel:...}` | store a vtable in the object, then call slot 0x18 of the object at +8 if any |
| `reallocates_array64` | relative, 251 bytes (0x0167e800's) | the copies of the engine array reallocation for 8-byte elements that `engine/array64_reserve.cpp` does not name (`engine/array_reserve.h`) |
| `fills_3_slots_with_05ac5cac` | 121 bytes, 1 `{rel:...}` | fill a 15-entry table with 3 fixed pointers and nulls |
| `fills_1_slot_with_05ac5e6b` | 129 bytes, 1 `{rel:...}` | fill a 15-entry table with 1 fixed pointer and nulls |
| `fills_1_slot_with_05ac5cac` | 129 bytes, 1 `{rel:...}` | fill a 15-entry table with 1 fixed pointer and nulls |
| `fills_4_slots_with_05ac5cac` | 117 bytes, 1 `{rel:...}` | fill a 15-entry table with 4 fixed pointers and nulls |
| `fills_5_slots_with_05ac5cac` | 113 bytes, 1 `{rel:...}` | fill a 15-entry table with 5 fixed pointers and nulls |
| `fills_1_slot_with_05acd45c` | 129 bytes, 1 `{rel:...}` | fill a 15-entry table with 1 fixed pointer and nulls |
| `fills_1_slot_with_05acd1bc` | 129 bytes, 1 `{rel:...}` | fill a 15-entry table with 1 fixed pointer and nulls |
| `fills_2_slots_with_05acd45c` | 125 bytes, 1 `{rel:...}` | fill a 15-entry table with 2 fixed pointers and nulls |
| `fills_2_slots_with_05ac5cac` | 125 bytes, 1 `{rel:...}` | fill a 15-entry table with 2 fixed pointers and nulls |
| `fills_1_slot_with_05acee04` | 129 bytes, 1 `{rel:...}` | fill a 15-entry table with 1 fixed pointer and nulls |
| `fills_1_slot_with_05ac5dfd` | 129 bytes, 1 `{rel:...}` | fill a 15-entry table with 1 fixed pointer and nulls |
| `fills_1_slot_with_05ac5f5b` | 129 bytes, 1 `{rel:...}` | fill a 15-entry table with 1 fixed pointer and nulls |
| `fills_2_slots_05ac74a5_05ac74a3` | 132 bytes, 2 `{rel:...}` | fill a 15-entry table with 2 fixed pointers and nulls |
| `fills_2_slots_05ac74a7_05ac5cac` | 132 bytes, 2 `{rel:...}` | fill a 15-entry table with 2 fixed pointers and nulls |
| `fills_2_slots_05ac74a4_05ac74a3` | 132 bytes, 2 `{rel:...}` | fill a 15-entry table with 2 fixed pointers and nulls |
| `fills_2_slots_05ac74a9_05ac5cac` | 132 bytes, 2 `{rel:...}` | fill a 15-entry table with 2 fixed pointers and nulls |
| `releases_named_resource_held_at_0x70` | 155 bytes, four `{rel:...}` | release a held named resource, the flags at +0x70 (0x0238a210 and its copies) |
| `releases_named_resource_held_at_0x68` | 155 bytes, four `{rel:...}` | release a held named resource, the flags at +0x68 (the same, 8 bytes earlier) |
| `stores_vtable_releases_0x10_then_destroys` | 55 bytes, three `{rel:...}` | store the vtable, release the member at +0x10, then destroy the base |
| `stores_vtable_releases_0x10_destroys_then_deletes` | 63 bytes, four `{rel:...}` | the deleting twin: the same, then delete the object |
| `releases_member_at_0x20_through_0x01401720` | 38 bytes, one `{rel:...}` | release the member at +0x20 and clear it |
| `releases_member_at_0x18_through_0x01401720` | 38 bytes, one `{rel:...}` | release the member at +0x18 and clear it |
| `destroys_then_frees_0x10_bytes_through_0x05ac8288` | 48 bytes, three `{rel:...}` | destroy the object, then free its 0x10 bytes through an allocator |
| `destroys_and_frees_object_through_owning_heap` | 59 bytes, one `{rel:...}` | destroy an object, then free it through the heap that owns it |
| `releases_path_entry_then_deletes_it` | 80 bytes, two `{rel:...}` | release an entry from the path table at +0x68, deleting it when it was the last use |
| `finds_path_entry_by_text` | 72 bytes, three `{rel:...}` | find the entry for a path text in the path table at +0x68 |
| `adds_reference_on_interface_id_0x04b2f320` | 62 bytes, two `{rel:...}` | hand out the object for one interface id (the result is 0x80000004 either way) |
| `reports_fatal_error_line_0xad` | 21 bytes, two `{rel:...}` | report a fatal error (line 0xad, one message) |
| `resolves_kind_and_index_then_calls_slot_0x38` | 46 bytes, one `{rel:...}` | resolve an object by kind and index, then call its slot +0x38 |
| `resolves_kind_and_index_then_calls_slot_0x58` | 46 bytes, one `{rel:...}` | resolve an object by kind and index, then call its slot +0x58 |
| `resolves_kind_and_index_then_calls_slot_0x60` | 46 bytes, one `{rel:...}` | the same with slot +0x60 (carried from #1158) |
| `resolves_kind_and_index_then_calls_slot_0x68` | 46 bytes, one `{rel:...}` | the same with slot +0x68 (carried from #1158) |
| `stores_vtable_releases_tagged_string_0x38_then_destroys` | 46 bytes, three `{rel:...}` | store the vtable, release the tagged string at +0x38, then destroy the base |
| `stores_vtable_calls_slot_0x18_clears_flag_then_destroys` | 44 bytes, two `{rel:...}` | store the vtable, call its slot +0x18, clear a flag, then destroy the base |
| `stores_vtable_calls_slot_0x18_clears_flag_destroys_then_deletes` | 52 bytes, three `{rel:...}` | the deleting twin: the same, then delete the object |
| `clears_hk_array_of_4_byte_elements` | 63 bytes, one `{rel:...}` | clear an hkArray of 4-byte elements and free its buffer |
| `clears_hk_array_of_8_byte_elements` | 63 bytes, one `{rel:...}` | the same with 8-byte elements (carried from #1158) |
| `clears_hk_array_of_16_byte_elements` | 63 bytes, one `{rel:...}` | the same with 16-byte elements (carried from #1158) |
| `clears_hk_array_of_32_byte_elements` | 63 bytes, one `{rel:...}` | the same with 32-byte elements (carried from #1158) |
| `clears_hk_array_of_64_byte_elements` | 63 bytes, one `{rel:...}` | the same with 64-byte elements (carried from #1158) |
| `releases_0x18_byte_elements_at_0x18_then_empties` | 68 bytes, one `{rel:...}` | release every element of the array at +0x18, then empty it |
| `destroys_member_0x68_then_base` | 32 bytes, two `{rel:...}` | destroy the member at +0x68, then the base |
| `destroys_member_0x68_and_base_then_frees` | 54 bytes, three `{rel:...}` | destroy the member at +0x68, then the base, then free the object |
| `adjusts_0x20_destroys_member_0x68_then_base` | 33 bytes, two `{rel:...}` | thunk (this = argument - 0x20): destroy the member at +0x68, then the base |
| `adjusts_0x20_destroys_member_0x68_and_base_then_frees` | 55 bytes, three `{rel:...}` | thunk (this = argument - 0x20): destroy the member at +0x68, then the base, then free the object |
| `adjusts_0x68_destroys_member_0x68_then_base` | 29 bytes, two `{rel:...}` | thunk (this = argument - 0x68): destroy the member at +0x68, then the base |
| `adjusts_0x68_destroys_member_0x68_and_base_then_frees` | 51 bytes, three `{rel:...}` | thunk (this = argument - 0x68): destroy the member at +0x68, then the base, then free the object |
| `destroys_member_0x70_releases_0x68_then_base` | 70 bytes, four `{rel:...}` | destroy the member at +0x70, store the tables, release the member at +0x68, then the base |
| `destroys_member_0x70_releases_0x68_and_base_then_frees` | 92 bytes, five `{rel:...}` | destroy the member at +0x70, store the tables, release the member at +0x68, then the base, then free the object |
| `adjusts_0x20_destroys_member_0x70_releases_0x68_then_base` | 74 bytes, four `{rel:...}` | thunk (this = argument - 0x20): destroy the member at +0x70, store the tables, release the member at +0x68, then the base |
| `adjusts_0x20_destroys_member_0x70_releases_0x68_and_base_then_frees` | 96 bytes, five `{rel:...}` | thunk (this = argument - 0x20): destroy the member at +0x70, store the tables, release the member at +0x68, then the base, then free the object |
| `adjusts_0x70_destroys_member_0x70_releases_0x68_then_base` | 71 bytes, four `{rel:...}` | thunk (this = argument - 0x70): destroy the member at +0x70, store the tables, release the member at +0x68, then the base |
| `adjusts_0x70_destroys_member_0x70_releases_0x68_and_base_then_frees` | 93 bytes, five `{rel:...}` | thunk (this = argument - 0x70): destroy the member at +0x70, store the tables, release the member at +0x68, then the base, then free the object |
| `thunk_minus_0x20_destroys_with_0x005696e0_then_frees` | 43 bytes, two `{rel:...}` | adjusting deleting entry: back 0x20 bytes, destroy, free through an allocator |
| `queries_interface_0x04b2f0f0_or_0x04b2f320` | 101 bytes, four `{rel:...}` | interface query on two 16-byte keys |
| `copies_entry_found_by_key_at_0x30` | 116 bytes, four `{rel:...}` | copy out the entry a 16-byte key finds |
| `stores_entry_by_key_at_0x30` | 205 bytes, seven `{rel:...}` | store an entry under a 16-byte key |
| `frees_layout_block_align_16` | 159 bytes, two `{rel:...}` | free the block sized by the layout kind |
| `frees_layout_block_align_4` | 147 bytes, two `{rel:...}` | the packed variant |
| `allocates_layout_block_for_stored_count` | 150 bytes, two `{rel:...}` | allocate the block sized by the layout kind |
| `allocates_layout_block_for_count` | 154 bytes, two `{rel:...}` | the same, storing a new count first |
| `reallocates_array_of_4_byte_elements` | relative, 218 bytes (0x016da780's), five `{rel:...}` | an engine array's reallocation to a given capacity, 4-byte elements (`engine/array_reserve.h`) |
| `reallocates_array_of_12_byte_elements` | relative, 279 bytes (0x01af3170's), five `{rel:...}` | the same for 12-byte elements |
| `grows_full_array_of_16_byte_elements` | relative, 325 bytes (0x024bbfd0's), five `{rel:...}` | a full engine array of 16-byte elements grown as push_back grows it (`engine/array_push_back.h`); one with room is left alone |
| `takes_and_erases_map_entry_at_0x3b0` | relative, 221 bytes (0x022a54d0's), three `{rel:...}` | take the counted object under an id out of the map at +0x3b0, with a new reference, and erase the entry |
| `releases_slot_blocks_at_0x38` | relative, 331 bytes (0x02af24e0's), two `{rel:...}` | free the blocks of a table of parallel slot arrays, keeping the slots or moving the later ones down |
| `sets_property_0x3ea_or_0x3eb_from_variant` | relative, 161 bytes, two `{rel:...}` | set an int property from a variant, holding an object variant meanwhile (`engine/variant_string_pool_families.cpp`) |
| `copies_wide_string_at_0x28_on_thread_heap` | relative, 192 bytes, seven `{rel:...}` | copy a wide string member on the thread's temporary heap (`engine/variant_string_pool_families.cpp`) |
| `appends_blocks_to_pool_slot_5_or_16` | relative, 248 bytes, seven `{rel:...}` | append two blocks of 4-byte elements to a pool slot and map each block to its copy (`engine/variant_string_pool_families.cpp`) |
| `assigns_created_string_unless_exception` | relative, 207 bytes, seven `{rel:...}` | a scaleform thunk: make a string and assign it to the result unless the VM raised an exception (`engine/variant_string_pool_families.cpp`) |
| `destroys_heap_buffer_owner_directly` | relative, 100 bytes (0x006d0c30's), three `{rel:...}` | a destructor body: store the vtable (0x055b5be0's address point), free the buffer at +0x20 to the heap the global at 0x057e7320 points at (slot 0x68), then drop the handle at +0x8, read after the free (null: nothing; low bit set: step it down by one; otherwise drop the low 22-bit count at +0x20 of the object it points at and call 0x027ee1e0, unless the count is zero) |
| `destroys_heap_buffer_owner_through_base_at_0x38` | relative, 101 bytes (0x006d7f80's), three `{rel:...}` | the same destructor body entered through a pointer to a base 0x38 bytes into the owner |
| `destroys_heap_buffer_owner_through_base_at_0x48` | relative, 101 bytes (0x006d7ff0's), three `{rel:...}` | the same entered through a base 0x48 bytes into the owner |
| `frees_to_global_heap` | relative, 25 bytes (0x0278b7d0's), one `{rel:...}` | free the argument to the heap the global at 0x057e7320 points at (slot 0x68, a tail jump) |
| `destroys_with_0x010f6190_then_deletes` | relative, 28 bytes (0x02bc7e50's), two `{rel:...}` | a deleting destructor: destroy through 0x010f6190, then delete |
| `destroys_with_0x02af2b00_then_deletes` | relative, 28 bytes (0x02af1990's), two `{rel:...}` | a deleting destructor: destroy through 0x02af2b00, then delete |
| `destroys_with_0x02af4240_then_deletes` | relative, 28 bytes (0x02af3290's), two `{rel:...}` | a deleting destructor: destroy through 0x02af4240, then delete |
| `destroys_with_0x02af6d40_then_deletes` | relative, 28 bytes (0x02af5dd0's), two `{rel:...}` | a deleting destructor: destroy through 0x02af6d40, then delete |
| `destroys_with_0x02af8220_then_deletes` | relative, 28 bytes (0x02af74a0's), two `{rel:...}` | a deleting destructor: destroy through 0x02af8220, then delete |
| `destroys_with_0x02af9940_then_deletes` | relative, 28 bytes (0x02af89a0's), two `{rel:...}` | a deleting destructor: destroy through 0x02af9940, then delete |
| `destroys_with_0x02afc240_then_deletes` | relative, 28 bytes (0x02afb2d0's), two `{rel:...}` | a deleting destructor: destroy through 0x02afc240, then delete |
| `destroys_with_0x02afee40_then_deletes` | relative, 28 bytes (0x02afdea0's), two `{rel:...}` | a deleting destructor: destroy through 0x02afee40, then delete |
| `dispatches_on_slot_match_with_member_0x68` | relative, 239 bytes, four `{rel:...}` | match a handle against two slots, then dispatch with the member at +0x68 or without a slot (`engine/scaleform_visit_dispatch.cpp`) |
| `dispatches_on_slot_match_with_member_0x70` | relative, 239 bytes, four `{rel:...}` | the same with the member at +0x70 (`engine/scaleform_visit_dispatch.cpp`) |
| `visits_base_pairs_and_entries_at_0x70` | relative, 225 bytes, three `{rel:...}` | visit the base, two pairs and an array of entries (+0x70, +0x88, +0xa0) (`engine/scaleform_visit_dispatch.cpp`) |
| `visits_base_pairs_and_entries_at_0x78` | relative, 225 bytes, three `{rel:...}` | the same at +0x78, +0x90, +0xa8 (`engine/scaleform_visit_dispatch.cpp`) |
| `stores_vtable_0x0579c8a0_releases_members_then_destroys` | relative, 355 bytes (0x01f75e50's), seven `{rel:...}` | the destructor of the class whose tables start at 0x0579c8a0: its members (a callable, a wide string, two held blocks and two destroyed out of line), then its base |
| `stores_vtable_0x0579c8a0_releases_members_destroys_then_deletes` | relative, 363 bytes (0x01f75fc0's), eight `{rel:...}` | the deleting twin: the same, then delete the object |
| `sorts_16_byte_elements_with_comparator` | relative, 421 bytes (0x0292d520's), three `{rel:...}` | a quicksort of 16-byte elements by a caller's comparator (pivot: a copy of the middle element) |
| `finds_id_pair_in_nested_hash_maps` | relative, 394 bytes (0x01274eb0's), two `{rel:...}` | look a pair of ids up in a hash map of hash maps: true when the first id's map holds the second |
| `reallocates_array_of_8_byte_4_aligned_elements` | relative, 236 bytes (0x016d5570's), five `{rel:...}` | an engine array's reallocation to a given capacity, 8-byte elements with 4-byte alignment (`engine/array_reserve.h`) |
| `reallocates_array_of_16_byte_elements` | relative, 230 bytes (0x017ec240's), five `{rel:...}` | the same for 16-byte elements |
| `reallocates_array_of_24_byte_handle_records` | relative, 320 bytes (0x02d117e0's), seven `{rel:...}` | the same for 24-byte records of a counted handle and a dword, copy-constructed and destroyed |
| `erases_range_of_24_byte_handle_records` | relative, 300 bytes (0x02d116a0's), three `{rel:...}` | erase a range of those records: the later ones assigned down, the rest destroyed; returns the first in the result |
| `resizes_heap_array_of_8_byte_elements` | relative, 303 bytes (0x0279d9f0's), six `{rel:...}` (four to the heap global) | set an array's count, shrinking or growing its buffer from the heap the global at 0x057e7320 points at |
| `frees_kind_sized_vec4_storage_through_0x05ac8288` | 119 bytes, two `{rel:...}` | free a kind-sized buffer of 16-byte elements |
| `allocates_kind_sized_dword_storage_through_0x05ac8288` | 142 bytes, two `{rel:...}` | allocate a kind-sized buffer of four-byte elements |
| `sets_count_and_allocates_kind_sized_dword_storage_through_0x05ac8288` | 142 bytes, two `{rel:...}` | store the count, then allocate the buffer |
| `removes_debug_menu_entry_keyed_by_object` | relative, 120 bytes (0x0184ee00's), seven `{rel:...}` | remove the debug menu entry keyed by the object and an interned name (`engine/debug_menu_entry_family.cpp`) |
| `formats_one_of_three_texts_for_slot_0x80` | relative, 321 bytes (0x01871550's), twelve `{rel:...}` | format one of three texts on the thread heap and hand it to a virtual slot (`engine/text_for_slot_family.cpp`) |
| `releases_counted_member_at_0x30_then_base` | relative, 176 bytes (0x0259c710's), one `{rel:...}` | drop a counted member and clear two members, then run the base release (`engine/counted_member_release_family.cpp`) |
| `forwards_to_referenced_node_slot_0x28` | relative, 68 bytes (0x02efabc0's), one `{rel:...}` | return what the node a (kind, index) reference names returns from its slot 0x28 for the same arguments |
| `posts_event_9_when_accepted` | relative, 88 bytes (0x01622140's), two `{rel:...}` | after the base handler, post event 9 when no stop flag is set and the handler accepts the event |
| `syncs_selected_id_and_index` | relative, 115 bytes (0x02d11b10's), two `{rel:...}` | select the id the id slot holds when it changed, passing on the index of its first entry |
| `selects_entry_id_by_index` | relative, 69 bytes (0x02d11ba0's), one `{rel:...}` | select the id of the list entry at an index, unless locked or out of range |
| `releases_counted_reference_at_0x20` | relative, 176 bytes (0x02d0a9b0's), one `{rel:...}` | drop the strong and weak count of the counted object at +0x20, destroying or freeing it, then the base release |
| `registers_new_entry_at_0x30` | relative, 93 bytes (0x02ae0c00's), four `{rel:...}` | make a 32-byte entry, keep it at +0x30, give it the value and register it with the owner kept at +0x28 |
| `frees_kind_sized_dword_storage_through_0x05ac8288` | relative, 113 bytes (0x02eebf40's), two `{rel:...}` | free a kind-sized buffer of dword entries and elements through the sized free of the allocator 0x05ac8288 points at |
| `deletes_work_holder` | relative, 127 bytes (0x01e640c0's), five `{rel:...}` | deleting destructor of a holder of shared work (the in-place one is in `menu/scaleform_glue.cpp`) |
| `creates_0xe40_byte_object_with_0x020e9820` | relative, 58 bytes (0x020ea250's), one `{rel:...}` | allocate a 0xe40-byte object from the owner's allocator and construct it (0x020e9820) |
| `frees_block_at_0xa0_then_destroys_base_0x00569a90` | relative, 69 bytes (0x02805bc0's), two `{rel:...}` | free the block at +0xa0 and its data through the global allocator, then the base destructor (0x00569a90) |
| `destroys_owner_of_two_objects` | relative, 94 bytes (0x02eecf20's), one `{rel:...}` | destructor of an owner of two objects (+0x8, +0x10) released through their slot 0x18 |
| `deletes_owner_of_two_objects` | relative, 121 bytes (0x02eed080's), three `{rel:...}` | the same, then the owner freed through the sized free of the allocator 0x05ac8288 points at |
| `fills_owner_block_with_two_addresses` | relative, 128 bytes (0x01664680's), two `{rel:...}` | fill an owner's block: two fixed addresses in its first three pointers, the rest cleared, the owner at +0x78 |
| `fills_owner_block_with_one_address` | relative, 121 bytes (0x01666820's), one `{rel:...}` | fill an owner's block: one fixed address in its first three pointers, the rest cleared, the owner at +0x78 |
| `updates_and_calls_slot_0x38_unless_refused` | relative, 67 bytes (0x020c75d0's), two `{rel:...}` | unless the source's target is refused, update the object and call its slot 0x38 |
| `adopts_buffer_at_0x10_after_slot_0x78` | relative, 76 bytes (0x02ae1b50's), one `{rel:...}` | call slot 0x78, then free the old buffer through the global 0x056c45d0's function and keep the new one and its count |
| `destroys_with_0x0139bf90_then_deletes` | relative, 28 bytes (0x018293b0's), two `{rel:...}` | a deleting destructor: destroy through 0x0139bf90, then delete |
| `clears_0x28_and_passes_0x18_to_0x027286b0` | relative, 23 bytes (0x0259c830's), one `{rel:...}` | clear +0x28 and pass the object at +0x18, when there is one, to 0x027286b0 |
| `passes_float_to_0x01b5f7f0_when_0x010edc70_agrees` | relative, 49 bytes (0x01a00c50's), two `{rel:...}` | pass the object and a float to 0x01b5f7f0 when 0x010edc70 agrees |
| `destroys_holder_of_shared_work` | relative, 128 bytes (0x01e64140's), 4 `{rel:...}` | in-place destructor of a holder of shared work (two more are in `menu/scaleform_glue.cpp`) |
| `destroys_owner_of_wide_string_then_base_0x0139b630` | relative, 135 bytes (0x018d7d10's), 3 `{rel:...}` | destructor of an object owning a heap wide string (+0x30, flag +0x44), then the base destructor |
| `deletes_owner_of_wide_string_after_base_0x0139b630` | relative, 143 bytes (0x018d7da0's), 4 `{rel:...}` | the deleting form of the same destructor |
| `visits_children_of_list_at_0x40` | relative, 159 bytes (0x02e12d30's), 2 `{rel:...}` | walk the children of the list at +0x40 through 0x00b69e20 and the own slot 0x28 |
| `secondary_base_visits_children_of_list_at_0x40` | relative, 159 bytes (0x02e13170's), 2 `{rel:...}` | the same walk entered through the secondary base at +0x48 |
| `selects_index_of_changed_id_with_0x01348fe0` | relative, 103 bytes (0x0260f7f0's), one `{rel:...}` | when a followed id changes, pass its table index to 0x01348fe0 with the owner's target |
| `initializes_owner_block_six_pointers_to_0x05ac5cac` | relative, 109 bytes (0x01663160's), one `{rel:...}` | fill an owner's block: one fixed address in its first six pointers, the rest cleared, the owner at +0x78 |
| `initializes_owner_block_pointers_to_0x05acd45c_and_0x05acd1bc` | relative, 132 bytes (0x01667730's), two `{rel:...}` | fill an owner's block: two fixed addresses in its first two pointers, the rest cleared, the owner at +0x78 |
| `initializes_owner_block_first_pointer_to_0x05ac74a3` | relative, 129 bytes (0x0166f510's), one `{rel:...}` | fill an owner's block: one fixed address in its first pointer, the rest cleared, the owner at +0x78 |
| `destroys_pair_owner_with_vtable_0x0570fb90` | relative, 94 bytes (0x02eee0e0's), one `{rel:...}` | destructor of an owner of two objects (+0x8, +0x10) released through their slot 0x18 |
| `destroys_entry_storage_with_vtable_0x057045e0` | relative, 79 bytes (0x02e074a0's), two `{rel:...}` | destructor that frees 16-byte entry storage through the global allocator object 0x058018b0 |
| `releases_counted_object_at_0x10` | relative, 192 bytes (0x02d05810's), two `{rel:...}` | pass the counted object at +0x10 to 0x027286b0, then drop its strong and weak count, destroying or freeing it |
| `frees_8_byte_block_through_0x05ac8288` | relative, 31 bytes (0x02eee000's), two `{rel:...}` | free an 8-byte block through the sized free of the allocator 0x05ac8288 points at |
| `frees_sized_block_aligned_8_through_0x05ac8288` | relative, 32 bytes (0x02c85c20's), two `{rel:...}` | free a block of the size given through the sized free of the allocator 0x05ac8288 points at |
| `allocates_aligned_8_through_0x05ac8288` | relative, 26 bytes (0x02c85bd0's), two `{rel:...}` | allocate the size given, alignment 8, from the allocator 0x05ac8288 points at |
| `allocates_with_alignment_through_0x05ac8288` | relative, 27 bytes (0x02c85bf0's), two `{rel:...}` | allocate the size and alignment given from the allocator 0x05ac8288 points at |
| `resets_with_0x02c375e0_and_returns_object` | relative, 24 bytes (0x02c3c990's), one `{rel:...}` | reset the object through 0x02c375e0 and return it |
| `releases_value_at_0x8_with_0x005c14d0_then_clears_kind` | relative, 28 bytes (0x005a6820's), one `{rel:...}` | release the value at +0x8 through 0x005c14d0, then clear its kind byte |
| `equals_by_kind_and_16_bytes_at_0x10` | relative, 75 bytes (0x02b05be0's), one `{rel:...}` | two objects are equal when their kinds (slot 0) and the 16 bytes at their +0x10 are |
| `destroys_second_argument_then_frees_it_to_owning_heap` | 58 bytes, one `{rel:...}` | destroy the second argument, then free it through the heap that owns it |
| `stores_vtable_0x05541c80_releases_members_0x10_and_0x8` | 80 bytes, two `{rel:...}` | destructor: release the derived and then the base counted member |
| `stores_vtable_0x05541c80_releases_members_then_deletes` | 81 bytes, three `{rel:...}` | the deleting twin |
| `stores_vtable_0x05541b90_releases_member_at_8_then_deletes` | 52 bytes, two `{rel:...}` | the base class's deleting destructor |
| `frees_string_at_0x10_through_allocator_at_0x30_then_deletes` | 44 bytes, one `{rel:...}` | free a string's heap buffer through its allocator, then delete the object |
| `stores_minus_2_at_0x10_through_setter_then_returns_zero` | 18 bytes, one `{rel:...}` | set the dword at +0x10 to -2 through a setter, return 0 |
| `calls_0x022dc040_then_sets_byte_0x60` | 25 bytes, one `{rel:...}` | a call, then a flag |
| `frees_0x10_bytes_through_0x05ac8288` | 31 bytes, two `{rel:...}` | free a 0x10-byte block through the allocator a global points at |
| `allocates_page_into_table_from_0x02795780` | 138 bytes, four `{rel:...}` and `{u32}` | allocate a page of K bytes from the table's arena into its slot, growing the table first |
| `calls_0x005c9770_on_member_unless_self` | 22 bytes, one `{rel:...}` and `{d8}` | true when the sender (the third argument) is the object, else the listener dispatch 0x005c9770 for the member at +K (`engine/member_listener_dispatch.h`, from #1158) |
| `returns_true` | `b0 01 c3` | functions that return the bool true (only al is written) |
| `returns_address_of_static_0x05ac5dfc` | `48 8d 05 {rel:0x05ac5dfc} c3` | getters of one static object |
| `tail_calls_empty_function` | `e9 {rel:0x01401600}` | forwarders to an empty function: they do nothing |
| `tail_calls_empty_function_when_flag_0x0586a48d_set` | `80 3d {rel:0x0586a48d+1} 00 74 05 e9 {rel:0x024e0030} c3` | forwarders to an empty function behind a flag no instruction writes directly: they do nothing |
| `tail_calls_empty_function_0x02c82960` | `e9 {rel:0x02c82960}` | forwarders to another empty function: they do nothing |
| `tail_calls_empty_function_0x00825fd0` | `e9 {rel:0x00825fd0}` | forwarders to another empty function: they do nothing |
| `dword_field_is_all_bits` | `83 7f {d8} ff 0f 94 c0 c3` | whether the 32-bit field at +K is 0xffffffff (a bool) |
| `dword_field_is_one` | `83 7f {d8} 01 0f 94 c0 c3` | whether the 32-bit field at +K is 1 (a bool) |
| `returns_address_of_static_0x05ac5e6d`, `_0x0594392b`, `_0x05ad30e4` | `48 8d 05 {rel:...} c3` | getters of other static objects |
| `stores_vtable_0x0566fa90` | `48 8d 05 {rel:0x0566fa90} 48 83 c0 10 48 89 07 c3` | destructors that only give the object its base class's vtable back |
| `stores_vtable_0x057b93b0_and_clears_bit_30_at_8` | 22 bytes, one `{rel:...}` | destructors that store a vtable and clear the released flag (bit 30 at +8) |

A parameterized family's source is generated by `tools/family_emit.py FAMILY` from its member
table and a template (one named constant and one replacement per value); the validator refuses a
source that differs from the generator's output.
