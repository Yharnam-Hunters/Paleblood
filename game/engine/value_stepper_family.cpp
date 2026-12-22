// SPDX-License-Identifier: GPL-2.0-or-later
// steps_clamped_value_by_input_flags (symbols/families.csv): the copies of one value stepper. From
// an input's flags (+0x3c) it either restores the value its pointer (+0x50) points at to the
// default, or, when exactly one of the increase and decrease flags is set, steps the value by the
// step (times 100 and times 10 when the fast flag is set with those flags). A step that would leave
// the range, or a negative step, ends at the range's end instead; when wrapping is on and the
// input's wrap flag for that direction is set, a value already at that end goes to the other end.
// Then, when the index (+0x80) is in 0..maximum, the indexed entry's label is stored where the
// pointer at +0x70 points. Fields are re-read where the members re-read them: the value may point
// into the stepper. What the stepper serves is not traced here.
#include <cstddef>
#include <cstdint>

namespace {

struct InputFlags {
    uint8_t unknown_0x00[0x3c];
    uint32_t flags;
};
static_assert(offsetof(InputFlags, flags) == 0x3c);

struct LabelEntry {
    uint64_t unknown_0x00;
    int32_t label;
    uint32_t unknown_0x0c;
};
static_assert(sizeof(LabelEntry) == 0x10 && offsetof(LabelEntry, label) == 0x8);

struct ValueStepper {
    uint8_t unknown_0x00[0x50];
    int32_t *value;
    int32_t minimum;
    int32_t maximum;
    int32_t step;
    int32_t default_value;
    uint8_t wraps;
    uint8_t unknown_0x69[7];
    int32_t *label;
    const LabelEntry *entries;
    int32_t index;
};
static_assert(offsetof(ValueStepper, value) == 0x50 && offsetof(ValueStepper, default_value) == 0x64);
static_assert(offsetof(ValueStepper, wraps) == 0x68 && offsetof(ValueStepper, label) == 0x70);
static_assert(offsetof(ValueStepper, entries) == 0x78 && offsetof(ValueStepper, index) == 0x80);

constexpr uint32_t flag_increase = 0x4;
constexpr uint32_t flag_decrease = 0x8;
constexpr uint32_t flag_wrap_up = 0x40;
constexpr uint32_t flag_wrap_down = 0x80;
constexpr uint32_t flag_default = 0x100;
constexpr uint32_t flag_tens = 0x200;
constexpr uint32_t flag_hundreds = 0x400;
constexpr uint32_t flag_fast = 0x800;
constexpr uint32_t tens = 10;
constexpr uint32_t hundreds = 100;

bool has(uint32_t flags, uint32_t flag)
{
    return (flags & flag) != 0;
}

// The arithmetic wraps at 32 bits, as the members' does.
int32_t wrapping(uint32_t value)
{
    return static_cast<int32_t>(value);
}

int32_t scaled_step(int32_t step, uint32_t flags)
{
    const uint32_t hundreds_factor = has(flags, flag_hundreds) ? hundreds : 1;
    const uint32_t tens_factor = has(flags, flag_tens) ? tens : 1;
    return wrapping(hundreds_factor * static_cast<uint32_t>(step) * tens_factor);
}

}  // namespace

extern "C" void bb_engine_steps_clamped_value_by_input_flags(ValueStepper *stepper, const InputFlags *input)
{
    int32_t *value = stepper->value;
    const uint32_t flags = input->flags;
    if (has(flags, flag_default)) {
        *value = stepper->default_value;
    } else if (has(flags, flag_increase) != has(flags, flag_decrease)) {
        const int32_t minimum = stepper->minimum;
        const int32_t maximum = stepper->maximum;
        int32_t step = stepper->step;
        const bool wraps = stepper->wraps != 0;
        if (has(flags, flag_fast))
            step = scaled_step(step, flags);
        const int32_t current = *value;
        if (has(flags, flag_increase)) {
            const bool may_wrap = wraps && has(flags, flag_wrap_up);
            int32_t next = wrapping(static_cast<uint32_t>(current) + static_cast<uint32_t>(step));
            if (next > maximum || step < 0)
                next = may_wrap && current == maximum ? minimum : maximum;
            *value = next;
        } else {
            const bool may_wrap = wraps && has(flags, flag_wrap_down);
            int32_t next = wrapping(static_cast<uint32_t>(current) - static_cast<uint32_t>(step));
            if (next < minimum || step < 0)
                next = may_wrap && current == minimum ? maximum : minimum;
            *value = next;
        }
    }
    const int32_t index = stepper->index;
    if (index >= 0 && index <= stepper->maximum)
        *stepper->label = stepper->entries[index].label;
}
