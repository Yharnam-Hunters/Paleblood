// SPDX-License-Identifier: GPL-2.0-or-later
// More leaf families of delegate calls (symbols/families.csv; the first ones are in delegates.cpp):
// every member of each is the same bytes. A record holds an object pointer and a pointer to member
// function (game/leaf/member_function.h); the function calls that method on that object with values
// from the record or the caller, passing on the arguments it does not set as they came
// (game/leaf/forwarding.h). The guarded void ones return without a call when the method or the
// object is not set or a flag is clear, leaving rax as it was (their methods return nothing).
// returns_delegate_at_0x18_with_dword_at_0x40_or_zero returns 0 without a handler instead.
//
// The structs below are only what each family reads; what the records are is not traced here.
#include "member_function.h"

namespace {

struct DelegateAt8 {
    uint8_t unknown_0x0[0x8];
    void *object;
    MemberFunctionPointer method;
};
static_assert(offsetof(DelegateAt8, object) == 0x8);
static_assert(offsetof(DelegateAt8, method) == 0x10);

struct DelegateAt8WithQwordAt0x20 {
    uint8_t unknown_0x0[0x8];
    void *object;
    MemberFunctionPointer method;
    uint64_t value;
};
static_assert(offsetof(DelegateAt8WithQwordAt0x20, value) == 0x20);

struct FlaggedDelegateAt0x10 {
    uint8_t unknown_0x0[0xb];
    uint8_t flags;
    uint8_t unknown_0xc[0x4];
    void *object;
    MemberFunctionPointer method;
};
static_assert(offsetof(FlaggedDelegateAt0x10, flags) == 0xb);
static_assert(offsetof(FlaggedDelegateAt0x10, object) == 0x10);
static_assert(offsetof(FlaggedDelegateAt0x10, method) == 0x18);

constexpr uint8_t record_call_flag = 0x40;

struct DelegateAt0x10 {
    uint8_t unknown_0x0[0x10];
    void *object;
    MemberFunctionPointer method;
};
static_assert(offsetof(DelegateAt0x10, object) == 0x10);
static_assert(offsetof(DelegateAt0x10, method) == 0x18);

struct DelegateAt0x18WithValuesAt0x40 {
    uint8_t unknown_0x0[0x18];
    void *object;
    MemberFunctionPointer method;
    uint8_t unknown_0x30[0x10];
    uint32_t first_value;
    uint32_t second_value;
};
static_assert(offsetof(DelegateAt0x18WithValuesAt0x40, object) == 0x18);
static_assert(offsetof(DelegateAt0x18WithValuesAt0x40, method) == 0x20);
static_assert(offsetof(DelegateAt0x18WithValuesAt0x40, first_value) == 0x40);
static_assert(offsetof(DelegateAt0x18WithValuesAt0x40, second_value) == 0x44);

struct DelegateAt0x18WithQwordAt0x40 {
    uint8_t unknown_0x0[0x18];
    void *object;
    MemberFunctionPointer method;
    uint8_t unknown_0x30[0x10];
    uint64_t value;
};
static_assert(offsetof(DelegateAt0x18WithQwordAt0x40, value) == 0x40);

bool bound(const void *object, const MemberFunctionPointer &method)
{
    return method.function != 0 && object != nullptr;
}

} // namespace

extern "C" void bb_leaf_calls_delegate_with_qword_at_0x20(void *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                          uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt8WithQwordAt0x20 *>(object);
    (void)second;
    if (!bound(record->object, record->method))
        return;  // the original returns with rax as it was: no result
    const Bound<ForwardedProcedure> method = bind<ForwardedProcedure>(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, record->value, third, fourth, fifth, sixth);
}

extern "C" void bb_leaf_forwards_to_bound_delegate_at_8(void *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                        uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt8 *>(object);
    if (!bound(record->object, record->method))
        return;  // the original returns with rax as it was: no result
    const Bound<ForwardedProcedure> method = bind<ForwardedProcedure>(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, third, fourth, fifth, sixth);
}

extern "C" void bb_leaf_forwards_to_flagged_delegate_at_0x10(void *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                             uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const FlaggedDelegateAt0x10 *>(object);
    if ((record->flags & record_call_flag) == 0)
        return;  // the original returns with rax as it was: no result
    const Bound<ForwardedProcedure> method = bind<ForwardedProcedure>(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, third, fourth, fifth, sixth);
}

extern "C" uint64_t bb_leaf_forwards_to_delegate_at_8(void *object, uint64_t second, uint64_t third, uint64_t fourth,
                                                      uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt8 *>(object);
    const BoundMethod method = bind(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, third, fourth, fifth, sixth);
}

extern "C" uint64_t bb_leaf_returns_delegate_at_0x18_with_dword_at_0x40_or_zero(void *object, uint64_t second, uint64_t third,
                                                                                uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt0x18WithValuesAt0x40 *>(object);
    (void)third;
    if (record->method.function == 0)
        return 0;
    const BoundMethod method = bind(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, record->first_value, fourth, fifth, sixth);
}

extern "C" void bb_leaf_calls_delegate_at_0x18_with_qword_at_0x40(void *object, uint64_t second, uint64_t third,
                                                                  uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt0x18WithQwordAt0x40 *>(object);
    (void)third;
    if (record->method.function == 0)
        return;  // the original returns with rax as it was: no result
    const Bound<ForwardedProcedure> method = bind<ForwardedProcedure>(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, record->value, fourth, fifth, sixth);
}

extern "C" void bb_leaf_calls_delegate_at_0x18_with_dwords_at_0x40_and_0x44(void *object, uint64_t second, uint64_t third,
                                                                            uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt0x18WithValuesAt0x40 *>(object);
    (void)third;
    (void)fourth;
    if (record->method.function == 0)
        return;  // the original returns with rax as it was: no result
    const Bound<ForwardedProcedure> method = bind<ForwardedProcedure>(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, record->first_value, record->second_value, fifth, sixth);
}

extern "C" uint64_t bb_leaf_forwards_bool_fourth_to_delegate_at_0x10(void *object, uint64_t second, uint64_t third,
                                                                     uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt0x10 *>(object);
    const uint64_t flag = static_cast<uint8_t>(fourth);
    const BoundMethod method = bind(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, third, flag, fifth, sixth);
}

extern "C" uint64_t bb_leaf_forwards_three_arguments_to_delegate_at_0x10(void *object, uint64_t second, uint64_t third,
                                                                         uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    const auto *record = static_cast<const DelegateAt0x10 *>(object);
    const BoundMethod method = bind(record->object, record->method);
    BB_TAIL_CALL return method.function(method.target, second, third, fourth, fifth, sixth);
}
