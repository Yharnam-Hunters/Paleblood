// SPDX-License-Identifier: GPL-2.0-or-later
// Obtain an object, balance the supplied reference and return the final output.
#include "yebis_callback_object.h"
#include "yebis_scalar_state.h"

extern "C" yebis::CallbackObject *bb_render_yebis_read_callback_object()
{
    yebis::CallbackObject *object;
    yebis::ObjectProducer *producer = yebis::scalar_input_state.get()->object_producer;
    producer->vtable->read_object(producer, &object);
    object->vtable->release_reference(object);
    // The producer received this local's address; the second call can change it.
    return object;
}
