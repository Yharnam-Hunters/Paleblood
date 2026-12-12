/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef RUNTIME_RENDER_EXECUTOR_H
#define RUNTIME_RENDER_EXECUTOR_H

/* The draw executor (docs/RENDERER.md, phase 3): runs a submitted command buffer's recorded calls
   (runtime/render_calls.h) on the selected Vulkan or Metal backend.

   The guest's GPU-visible memory is one host memory file (the direct-memory pool,
   runtime/gpu_memory.h). The executor maps it a second time and gives that mapping to the GPU as
   one buffer, so a guest address A is at A - guest_base + the buffer's GPU address; the
   translated shaders add that distance to every address they form. Shader code is read from the
   backend's CPU mapping of those guest bytes.

   At each draw the executor translates the vertex and pixel shaders from their register blocks
   (cached), and draws into an image that stands for the render target, found by its address.
   rt_executor_read_target gives that image's pixels, for video out to show at a flip.

   Supported profiles differ: docs/RENDERER.md describes Vulkan, docs/macos-metal.md Metal.
   A recorded state or operation outside the selected backend's profile stops with a reason. */

#include "runtime/render_calls.h"
#include "runtime/table_snapshot.h"

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct rt_executor rt_executor;

/* The guest memory the GPU reaches: the pool's file, its size, and the guest address of its offset 0.
   collect_cpu_writes reports the pool bytes inside the given ranges (pool offset and length,
   ascending) that the CPU wrote since they were last collected (rt_write_watch_collect,
   runtime/write_watch.h); without it, or when it answers -1, the executor takes all memory as
   changed at each buffer. guard keeps the CPU from `length` bytes at guest address `address` until
   unguard lifts it, and answers 0, or -1 when it cannot (rt_write_watch_guard): a render target drawn
   into is guarded until it is written back and the CPU touches it (rt_executor_resolve). Without
   them every drawn target is written back at each recorded buffer's end. gds is the GPU's global data
   share (runtime/gpu_memory.h), gds_bytes of host memory aligned to its size, which the executor gives the
   GPU too: compute shaders' ds_append and ds_consume reach it (runtime/gcn_spirv.h); NULL leaves them
   stopping. */
typedef struct {
    int fd;
    uint64_t size;
    uint64_t guest_base;
    int (*collect_cpu_writes)(const uint64_t (*ranges)[2], size_t count, void (*written)(void *context, uint64_t pool_offset, uint64_t length),
                              void *context);
    int (*guard)(uint64_t address, uint64_t length);
    void (*unguard)(uint64_t address, uint64_t length);
    void *gds;
    uint32_t gds_bytes;
    /* Whether collect_cpu_writes may report anything now; NULL: always. The executor asks it first, so
       that it builds and sorts the ranges only for a collect that happens. */
    int (*cpu_writes_due)(void);
    /* Whether worker threads make the pipelines draws meet for the first time, the draw skipped while its
       pipeline is being made (for at most a second), instead of the recording thread waiting for the
       driver's compiler. Off: every pipeline is made at its first draw. */
    int async_pipelines;
    /* Called as the shaders compiled at launch get done (rt_executor_launch_compiles): done of count,
       first with none done, last with done == count. It runs on the compiling threads. NULL: not told. */
    void (*launch_progress)(size_t done, size_t count);
    /* copies_bytes of guest addresses from copies_base on that no guest memory ever has (the caller
       keeps them so: rt_gpu_copies_window, runtime/gpu_memory.h), outside [guest_base, guest_base + size)
       and below 2^40. The executor gives them to its copies of vertex buffers (runtime/gcn_spirv.h's
       gcn_guest_copies), whose vertex shaders' loads at those addresses then read the copies. 0: none,
       and vertex buffers are read in place. */
    uint64_t copies_base, copies_bytes;
} rt_executor_memory;

/* Opens a GPU device and gives it the memory. Returns 0, or -1 with the reason in error (no
   suitable device, the memory cannot be imported). */
int rt_executor_open(const rt_executor_memory *memory, rt_executor **executor, char *error, size_t error_size);

/* Runs the calls recorded for a command buffer (its guest address) within its submitted size, in
   order, and waits for the GPU. The state they set (registers, user data, shaders) carries over to
   the next buffer, as on the console's GPU, whose state no submission resets. Returns 0, or -1 with
   the reason in error. */
int rt_executor_run(rt_executor *executor, uint64_t buffer, uint32_t size, char *error, size_t error_size);
/* The same for calls already taken from their buffer (rt_render_submitted): count of them, in order. */
int rt_executor_run_calls(rt_executor *executor, const rt_render_call *calls, size_t count, char *error, size_t error_size);

/* The same without waiting: the calls are recorded and handed to the GPU, and *ticket names the
   submission (tickets count up). Their results (guest memory written, labels' preconditions) hold once
   rt_executor_wait_ticket has returned for that ticket or a later one. Returns 0, or -1 with the reason. */
int rt_executor_submit_calls(rt_executor *executor, const rt_render_call *calls, size_t count, uint64_t *ticket, char *error,
                             size_t error_size);
/* The same without handing the work to the GPU yet: the calls are recorded into the open batch, and
   *ticket names the submission that will hold them. Later calls join the same batch, until
   rt_executor_submit (or a wait inside the executor) hands it over. Waiting for *ticket before then
   blocks until it has been submitted and has run. The render targets they draw stay in their images,
   guarded from the CPU (rt_executor_memory's guard): their guest memory receives the draws when later
   GPU work reads that memory (a dispatch, an image over it), when the CPU touches it
   (rt_executor_resolve), or when rt_executor_submit_calls writes every drawn target back. A target
   that cannot be guarded is written back at the buffer's end. Returns 0, or -1 with the reason. */
/* The same, with each dispatch's table snapshot taken when the buffer was submitted (tables[i] for
   calls[i], runtime/table_snapshot.h; NULL: none). The Metal executor translates without snapshots
   and leaves them aside. */
int rt_executor_record_calls_with_tables(rt_executor *executor, const rt_render_call *calls, const rt_table_words *tables, size_t count,
                                         uint64_t *ticket, char *error, size_t error_size);
int rt_executor_record_calls(rt_executor *executor, const rt_render_call *calls, size_t count, uint64_t *ticket, char *error,
                             size_t error_size);
/* Before the CPU touches `length` bytes at guest address `address` (a fault on a guarded page):
   writes back the render targets drawn into over them, waits for that to run, and lifts the guards of
   the targets there whose memory is now current. Returns 0, or -1 with the reason. */
int rt_executor_resolve(rt_executor *executor, uint64_t address, uint64_t length, char *error, size_t error_size);
/* Records into the open batch, after the work recorded so far and before the work after it, a fill of
   `bytes` of guest memory at `address` with the 32-bit `word` (a fill the GPU's command processor makes
   between its calls: DMA_DATA, WRITE_DATA), so that the CPU need not wait for that work to make it
   itself; *ticket names the submission that will hold it. The CPU's reads through the executor wait for
   it as for a dispatch's stores. Returns 0; 1 without recording anything when the GPU does not take it
   (not whole aligned dwords, outside the GPU-visible memory, over a render or depth target or its
   metadata, whose state the executor keeps apart: the caller fills the memory itself once the work has
   run); -1 with the reason. */
int rt_executor_fill(rt_executor *executor, uint64_t address, uint64_t bytes, uint32_t word, uint64_t *ticket, char *error,
                     size_t error_size);
/* Hands the open batch, if any, to the GPU without waiting. Returns 0, or -1 with the reason. */
int rt_executor_submit(rt_executor *executor, char *error, size_t error_size);
/* Waits until the submission `ticket` (and every one before it) has run; ticket 0 returns at once. Unlike
   the other calls it may run on another thread while the executor records; a ticket still open (the
   batch not yet handed to the GPU) waits for its handover first, and the GPU's wait limit counts from
   there. Run-time stops are reported by the next call on the recording thread. Returns 0, or -1 with
   the reason (the GPU failed). */
int rt_executor_wait_ticket(rt_executor *executor, uint64_t ticket, char *error, size_t error_size);
/* The same for a copy of `bytes` from `from` to `to`, each a guest address, or a byte offset into the
   GDS (rt_executor_memory's gds) when from_gds or to_gds is set. Also declined (1) for a source or
   destination over a render or depth target or its metadata, outside its memory, or for guest ranges
   that overlap. */
int rt_executor_copy(rt_executor *executor, uint64_t to, int to_gds, uint64_t from, int from_gds, uint64_t bytes, uint64_t *ticket,
                     char *error, size_t error_size);
/* The latest ticket whose submission (and every one before it) has run, without waiting; 0 when not
   known. Like rt_executor_wait_ticket it may run on another thread. */
uint64_t rt_executor_done_ticket(rt_executor *executor);
/* Whether the CPU may write `bytes` of guest memory at `address` now, in stream order, while the GPU still
   runs earlier work (a constant engine's dump): 1 when no batch, open or not yet run, reads that memory in
   place as it runs (rather than the descriptors the executor read before recording it) or may store
   there; 0 when the write must wait for the GPU. The first ask for memory starts noting the batches'
   reads of it, and answers 0 (nothing earlier noted them). Not for another thread. */
int rt_executor_cpu_write_ready(rt_executor *executor, uint64_t address, uint64_t bytes);
/* Notes that the CPU is about to write `bytes` of guest memory at `address` (UINT64_MAX bytes: memory of
   no known range; 0: none) once the GPU's work has run (a step the renderer performs after
   rt_executor_finish): what the executor keeps of that memory on the GPU (index ranges' copies) is
   copied again before its next use. Not for another thread. */
void rt_executor_cpu_writes(rt_executor *executor, uint64_t address, uint64_t bytes);
/* Notes that a step the renderer defers (performed on another thread once the work before it has run)
   writes `bytes` of guest memory at `address` (UINT64_MAX bytes: memory of no known range; 0: none):
   the executor keeps no copy of that memory on the GPU (index ranges there are read where they are)
   from now on. Not for another thread. */
void rt_executor_deferred_writes(rt_executor *executor, uint64_t address, uint64_t bytes);
/* Waits until all submitted work has run and checks the run-time stop words. Returns 0, or -1 with the
   reason. */
int rt_executor_finish(rt_executor *executor, char *error, size_t error_size);
/* How long a wait for submitted work gives the GPU before the call fails naming the unfinished batch's
   draws and dispatches; 0 is the default (20 s, render_executor.c). For tests. */
void rt_executor_set_wait_limit(rt_executor *executor, uint64_t nanoseconds);
/* Forgets the state earlier buffers set, as a GPU fresh from reset has none (tests: independent cases). */
void rt_executor_reset(rt_executor *executor);
/* The queue the next calls come from: RT_EXECUTOR_GRAPHICS_QUEUE, or a compute queue's id (1 to
   RT_EXECUTOR_QUEUES - 1, sceGnmMapComputeQueue's). Each queue keeps its own compute state (the compute
   shader, its user data, the indirect arguments' base), as each of the console GPU's queues keeps its
   own registers: a compute queue's buffer dispatches with the shader its queue bound last, whatever
   another queue bound since. The rest of the state is the graphics queue's. Calls start on the
   graphics queue. Returns 0, or -1 with the reason (a queue out of range). */
enum { RT_EXECUTOR_GRAPHICS_QUEUE = 0, RT_EXECUTOR_QUEUES = 65 };
int rt_executor_select_queue(rt_executor *executor, unsigned queue, char *error, size_t error_size);

/* The pixels of the image standing for the render target at a guest address, width x height
   from its top left, as 8-bit BGRA (the display's frames). Returns 0, or -1 when no draw has used
   that address or the size is past the image. */
int rt_executor_read_target(rt_executor *executor, uint64_t address, uint32_t *bgra, uint32_t width, uint32_t height,
                            char *error, size_t error_size);

/* A copy of a render target's image taken in order with the recorded work, for showing at a flip
   without waiting for the work after it: rt_executor_snapshot_target records the copy into the open
   batch (after everything recorded so far) and answers the ticket that batch gets and the snapshot's
   slot; once that ticket has been signalled (rt_executor_wait_ticket, from any thread),
   rt_executor_read_snapshot gives its pixels as rt_executor_read_target does, and
   rt_executor_release_snapshot frees the slot. Only read and release may run on another thread than
   the executor's other calls. A few slots are kept; taking one still held waits for its release. */
typedef struct {
    uint64_t ticket;
    unsigned slot;
} rt_executor_snapshot;
int rt_executor_snapshot_target(rt_executor *executor, uint64_t address, rt_executor_snapshot *snapshot, char *error, size_t error_size);
int rt_executor_read_snapshot(rt_executor *executor, const rt_executor_snapshot *snapshot, uint32_t *bgra, uint32_t width, uint32_t height,
                              char *error, size_t error_size);
void rt_executor_release_snapshot(rt_executor *executor, const rt_executor_snapshot *snapshot);

/* How many shaders the executor took from its translation cache (runtime/translation_cache.h) and how
   many it translated, since it opened (Vulkan executor). */
void rt_executor_translations(const rt_executor *executor, size_t *found, size_t *made);
/* What the executor did with the shader catalog since it opened (compile_catalog), once its workers
   are done (it waits for them): the shaders made again, those of them translated (the translation
   cache lacked them) and those whose pipelines the driver compiled (the pipeline cache lacked them)
   (Vulkan executor). */
void rt_executor_launch_compiles(rt_executor *executor, size_t *shaders, size_t *translated, size_t *compiled);
/* The same for the pipeline catalog's draw pipelines: those made again at launch and those of them the
   driver compiled (Vulkan executor). */
void rt_executor_launch_pipelines(rt_executor *executor, size_t *pipelines, size_t *compiled);
/* How many pipelines draws made since the executor opened: found in the pipeline cache (made without the
   driver's compiler) and compiled (Vulkan executor). */
void rt_executor_draw_pipelines(const rt_executor *executor, size_t *cached, size_t *compiled);
/* A function each launch worker calls as it starts making a draw pipeline, with the pipeline's place among
   the launch pipelines (the pipeline catalog's recipes that could be made again, in the order they were
   kept), before making it, from the worker's thread (NULL: none, the default); set before
   rt_executor_open. For tests: a worker held there keeps its pipeline being made. */
void rt_executor_set_launch_pipeline_hook(void (*hook)(size_t pipeline));
/* How the executors opened next look for a draw's pipeline in the pipeline cache before compiling it; set
   before rt_executor_open. For tests: RT_PIPELINE_PROBE_DEVICE (the default) uses
   VK_EXT_pipeline_creation_cache_control where the device has it; RT_PIPELINE_PROBE_NONE never does, as
   on a device without it; RT_PIPELINE_PROBE_MISS finds none there, every draw's pipeline needing the
   compiler. */
enum { RT_PIPELINE_PROBE_DEVICE, RT_PIPELINE_PROBE_NONE, RT_PIPELINE_PROBE_MISS };
void rt_executor_set_pipeline_probe(int probe);
/* A function each draw pipeline worker (async_pipelines) calls as it takes a pipeline to make, before
   making it, from the worker's thread (NULL: none, the default); set before rt_executor_open, or while
   no executor is open. For tests: a worker held there keeps the draws with that pipeline left out. */
void rt_executor_set_pipeline_job_hook(void (*hook)(void));

void rt_executor_close(rt_executor *executor);

#ifdef __cplusplus
}
#endif

#endif
