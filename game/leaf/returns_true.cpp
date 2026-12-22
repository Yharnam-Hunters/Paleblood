// SPDX-License-Identifier: GPL-2.0-or-later
// True getters: every member of the returns_true family (symbols/families.csv) is
// `mov al, 1; ret`, the compiler's body for a function that returns the bool true. Only al is
// written and the rest of rax keeps what the caller left there, so the replacement returns a
// one-byte bool and the family's cases compare al alone.

extern "C" bool bb_leaf_returns_true(void)
{
    return true;
}
