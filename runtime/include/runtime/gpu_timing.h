/* SPDX-License-Identifier: GPL-2.0-or-later */
/* GPU timing totals: where the Vulkan executor's GPU time goes, by kind of work and by shader
   (docs/RENDERER.md, "GPU timing"; PB_GPU_TIMING=1).

   The executor writes a timestamp after each piece of work it records into a batch, and one when the
   batch begins. Once the batch has run it reads them back, and each span between two timestamps is
   added here to the work that ends it: its kind, and for a draw or a dispatch its shaders (a draw's
   vertex and pixel shader addresses, a dispatch's shader address and 0), the identifiers the
   executor's other reports name work by. Every PB_GPU_TIMING_EVERY frames the executor prints the
   totals (gpu_timing_report) and starts them again.

   This part holds no Vulkan: the arithmetic on timestamp values, the totals and the report. */
#ifndef RUNTIME_GPU_TIMING_H
#define RUNTIME_GPU_TIMING_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#ifdef __cplusplus
extern "C" {
#endif

enum gpu_work_kind {
    GPU_WORK_DRAW,
    GPU_WORK_DISPATCH,
    GPU_WORK_FILL,       /* buffer fills and image clears */
    GPU_WORK_COPY,       /* buffer and image copies between GPU resources */
    GPU_WORK_STAGING,    /* guest texels into images: uploads and detiling */
    GPU_WORK_WRITE_BACK, /* targets and images back into guest memory: copies out and tiling */
    GPU_WORK_PRESENT,    /* the presentation copy of a flip's target */
    GPU_WORK_OTHER,      /* a batch's end: work past the last timestamp a batch had room for */
    GPU_WORK_KINDS
};

/* One draw or dispatch shader set's totals. */
typedef struct {
    unsigned kind; /* GPU_WORK_DRAW or GPU_WORK_DISPATCH */
    uint64_t first, second;
    uint64_t ticks, count;
} gpu_timing_pipeline;

/* Totals since the last report. pipelines is an open-addressed table of capacity entries (a power of
   two, or 0), count of them used (ticks or count nonzero). */
typedef struct {
    uint64_t kind_ticks[GPU_WORK_KINDS];
    gpu_timing_pipeline *pipelines;
    size_t pipeline_count, capacity;
} gpu_timing_totals;

enum { GPU_TIMING_TOP = 10 }; /* the shader sets a report names */

/* The ticks from timestamp `start` to `end` of a queue whose timestamps have valid_bits bits (1 to 64):
   the counter wraps at 2^valid_bits, so the difference is taken modulo that. */
uint64_t gpu_timing_ticks(uint64_t start, uint64_t end, unsigned valid_bits);

/* Ticks in milliseconds, with period_ns nanoseconds per tick (VkPhysicalDeviceLimits timestampPeriod). */
double gpu_timing_ms(uint64_t ticks, float period_ns);

/* Adds one span of `ticks` to `kind`, and for a draw or a dispatch to its shader set (first, second).
   A shader set the table has no memory for counts in its kind only. */
void gpu_timing_add(gpu_timing_totals *totals, unsigned kind, uint64_t first, uint64_t second, uint64_t ticks);

/* The n shader sets with the most ticks into top (fewer when there are fewer), in that order; ties go
   to the lower kind, then first, then second, so a report never depends on the table's order. */
size_t gpu_timing_top(const gpu_timing_totals *totals, gpu_timing_pipeline *top, size_t n);

/* Writes the totals over `frames` frames to out, every line starting "executor: gpu timing:": the frames
   and the milliseconds per frame in all and by kind, then the GPU_TIMING_TOP shader sets with theirs and
   their draws or dispatches per frame. Nothing for 0 frames. */
void gpu_timing_report(FILE *out, const gpu_timing_totals *totals, unsigned frames, float period_ns);

/* Starts the totals again (the table keeps its memory). */
void gpu_timing_clear(gpu_timing_totals *totals);

void gpu_timing_free(gpu_timing_totals *totals);

#ifdef __cplusplus
}
#endif

#endif
