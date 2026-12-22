// SPDX-License-Identifier: GPL-2.0-or-later
// The families destroys_load_request and deletes_load_request (symbols/families.csv): the load
// request's destructor and deleting destructor (resource_queue.h), each an out-of-line copy in
// several units. The destructor is destroy_request: the base class's vtable back, the data buffer
// freed, the three strings released and emptied, last declared first. The deleting destructor
// does the same and then frees the request, but leaves the name string's fields as they were
// after releasing its buffer: the compiler drops the stores that empty it, since nothing reads the
// request after it is freed.
#include "file_copy_resource.h"
#include "resource_queue.h"

namespace {

using loading::resource_queue::LoadRequest;
namespace queue = loading::resource_queue;

}  // namespace

extern "C" void bb_loading_destroys_load_request(LoadRequest *request)
{
    queue::destroy_request(request);
}

extern "C" void bb_loading_deletes_load_request(LoadRequest *request)
{
    request->vtable = queue::base_request_vtable.address() + engine::vtable_address_point;
    engine::Array<uint8_t> &data = request->data;
    if (data.begin) {
        data.allocator->free(data.begin);
        data.capacity_end = nullptr;
        data.end = nullptr;
        data.begin = nullptr;
    }
    queue::empty_string(&request->text_0xd8);
    queue::empty_string(&request->text_0xa0);
    engine::wide_string_release(&request->name);
    loading::file_copy::operator_delete(request);
}
