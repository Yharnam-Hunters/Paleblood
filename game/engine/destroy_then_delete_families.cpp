// SPDX-License-Identifier: GPL-2.0-or-later
// Engine families (symbols/families.csv, docs/FAMILIES.md), each the copies of one destructor
// function. A deleting destructor, destroys_with_<D>_then_deletes, runs the class's destructor D
// on the object, then operator delete (0x02fbe588) frees it; a non-deleting one,
// destroys_with_<D>, is only the tail call of D (a class that adds nothing to its base). The
// copies of one family call the same destructor; the families differ only in which:
// - with a deleting and a non-deleting family: 0x010f6190, 0x0244fb50,
//   0x0138cc00, 0x0137bd50, 0x013915e0, 0x01885070;
// - deleting only: 0x02af2b00, 0x02af4240, 0x02af6d40, 0x02af8220, 0x02af9940, 0x02afc240,
//   0x02afee40.
// Nothing is read from the object; the destructor's result is not used.
#include "runtime/original.h"

namespace {

RT_ORIGINAL(0x02fbe588, operator_delete, void(void *));

RT_ORIGINAL(0x010f6190, destroy_0x010f6190, void(void *));
RT_ORIGINAL(0x02af2b00, destroy_0x02af2b00, void(void *));
RT_ORIGINAL(0x02af4240, destroy_0x02af4240, void(void *));
RT_ORIGINAL(0x02af6d40, destroy_0x02af6d40, void(void *));
RT_ORIGINAL(0x02af8220, destroy_0x02af8220, void(void *));
RT_ORIGINAL(0x02af9940, destroy_0x02af9940, void(void *));
RT_ORIGINAL(0x02afc240, destroy_0x02afc240, void(void *));
RT_ORIGINAL(0x02afee40, destroy_0x02afee40, void(void *));
RT_ORIGINAL(0x0244fb50, destroy_0x0244fb50, void(void *));
RT_ORIGINAL(0x0138cc00, destroy_0x0138cc00, void(void *));
RT_ORIGINAL(0x0137bd50, destroy_0x0137bd50, void(void *));
RT_ORIGINAL(0x013915e0, destroy_0x013915e0, void(void *));
RT_ORIGINAL(0x01885070, destroy_0x01885070, void(void *));

template <typename Destroy> void destroy_then_delete(const Destroy &destroy, void *object)
{
    destroy(object);
    operator_delete(object);
}

}  // namespace

extern "C" void bb_engine_destroys_with_0x010f6190_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x010f6190, object);
}

extern "C" void bb_engine_destroys_with_0x02af2b00_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x02af2b00, object);
}

extern "C" void bb_engine_destroys_with_0x02af4240_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x02af4240, object);
}

extern "C" void bb_engine_destroys_with_0x02af6d40_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x02af6d40, object);
}

extern "C" void bb_engine_destroys_with_0x02af8220_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x02af8220, object);
}

extern "C" void bb_engine_destroys_with_0x02af9940_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x02af9940, object);
}

extern "C" void bb_engine_destroys_with_0x02afc240_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x02afc240, object);
}

extern "C" void bb_engine_destroys_with_0x02afee40_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x02afee40, object);
}

extern "C" void bb_engine_destroys_with_0x0244fb50_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x0244fb50, object);
}

extern "C" void bb_engine_destroys_with_0x0244fb50(void *object)
{
    destroy_0x0244fb50(object);
}

extern "C" void bb_engine_destroys_with_0x0138cc00_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x0138cc00, object);
}

extern "C" void bb_engine_destroys_with_0x0138cc00(void *object)
{
    destroy_0x0138cc00(object);
}

extern "C" void bb_engine_destroys_with_0x0137bd50_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x0137bd50, object);
}

extern "C" void bb_engine_destroys_with_0x0137bd50(void *object)
{
    destroy_0x0137bd50(object);
}

extern "C" void bb_engine_destroys_with_0x013915e0_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x013915e0, object);
}

extern "C" void bb_engine_destroys_with_0x013915e0(void *object)
{
    destroy_0x013915e0(object);
}

extern "C" void bb_engine_destroys_with_0x01885070_then_deletes(void *object)
{
    destroy_then_delete(destroy_0x01885070, object);
}

extern "C" void bb_engine_destroys_with_0x01885070(void *object)
{
    destroy_0x01885070(object);
}

extern "C" void bb_engine_destroys_with_0x010f6190(void *object)
{
    destroy_0x010f6190(object);
}
