/* SPDX-License-Identifier: GPL-2.0-or-later */
/* GPU timing totals (runtime/gpu_timing.h). */
#include "runtime/gpu_timing.h"

#include <stdlib.h>
#include <string.h>

enum { FIRST_CAPACITY = 256 };

static const char *const kind_names[GPU_WORK_KINDS] = {
    [GPU_WORK_DRAW] = "draws",          [GPU_WORK_DISPATCH] = "dispatches",      [GPU_WORK_FILL] = "fills",
    [GPU_WORK_COPY] = "copies",         [GPU_WORK_STAGING] = "staging",          [GPU_WORK_WRITE_BACK] = "write-backs",
    [GPU_WORK_PRESENT] = "presentation", [GPU_WORK_OTHER] = "other"};

uint64_t gpu_timing_ticks(uint64_t start, uint64_t end, unsigned valid_bits)
{
    const uint64_t mask = valid_bits >= 64 ? UINT64_MAX : (UINT64_C(1) << valid_bits) - 1;
    return (end - start) & mask; /* unsigned subtraction wraps; the mask keeps the counter's own width */
}

double gpu_timing_ms(uint64_t ticks, float period_ns) { return (double)ticks * period_ns / 1e6; }

static size_t slot_of(unsigned kind, uint64_t first, uint64_t second, size_t capacity)
{
    uint64_t h = first * 0x9e3779b97f4a7c15ull ^ second * 0xc2b2ae3d27d4eb4full ^ kind;
    h ^= h >> 29;
    return (size_t)(h * 0xbf58476d1ce4e5b9ull >> 32) & (capacity - 1);
}

/* The entry for a shader set, entered if new; NULL when the table cannot grow. */
static gpu_timing_pipeline *entry_for(gpu_timing_totals *t, unsigned kind, uint64_t first, uint64_t second)
{
    if ((t->pipeline_count + 1) * 2 > t->capacity) { /* at most half full, so a probe ends soon */
        const size_t capacity = t->capacity ? t->capacity * 2 : FIRST_CAPACITY;
        gpu_timing_pipeline *grown = calloc(capacity, sizeof *grown);
        if (!grown) return NULL;
        for (size_t i = 0; i < t->capacity; i++) {
            const gpu_timing_pipeline *p = &t->pipelines[i];
            if (!p->count) continue;
            size_t s = slot_of(p->kind, p->first, p->second, capacity);
            while (grown[s].count) s = (s + 1) & (capacity - 1);
            grown[s] = *p;
        }
        free(t->pipelines);
        t->pipelines = grown, t->capacity = capacity;
    }
    size_t s = slot_of(kind, first, second, t->capacity);
    for (;; s = (s + 1) & (t->capacity - 1)) {
        gpu_timing_pipeline *p = &t->pipelines[s];
        if (!p->count) {
            *p = (gpu_timing_pipeline){.kind = kind, .first = first, .second = second};
            t->pipeline_count++;
            return p;
        }
        if (p->kind == kind && p->first == first && p->second == second) return p;
    }
}

void gpu_timing_add(gpu_timing_totals *t, unsigned kind, uint64_t first, uint64_t second, uint64_t ticks)
{
    if (kind >= GPU_WORK_KINDS) kind = GPU_WORK_OTHER;
    t->kind_ticks[kind] += ticks;
    if (kind != GPU_WORK_DRAW && kind != GPU_WORK_DISPATCH) return;
    gpu_timing_pipeline *p = entry_for(t, kind, first, second);
    if (p) p->ticks += ticks, p->count++;
}

/* Whether a goes before b in a report: more ticks, then the lower kind, first and second. */
static int before(const gpu_timing_pipeline *a, const gpu_timing_pipeline *b)
{
    if (a->ticks != b->ticks) return a->ticks > b->ticks;
    if (a->kind != b->kind) return a->kind < b->kind;
    if (a->first != b->first) return a->first < b->first;
    return a->second < b->second;
}

size_t gpu_timing_top(const gpu_timing_totals *t, gpu_timing_pipeline *top, size_t n)
{
    size_t kept = 0;
    for (size_t i = 0; i < t->capacity; i++) { /* insertion into the n best so far */
        const gpu_timing_pipeline *p = &t->pipelines[i];
        if (!p->count || (kept == n && (!n || !before(p, &top[n - 1])))) continue;
        size_t at = kept < n ? kept++ : n - 1;
        for (; at > 0 && before(p, &top[at - 1]); at--) top[at] = top[at - 1];
        top[at] = *p;
    }
    return kept;
}

void gpu_timing_report(FILE *out, const gpu_timing_totals *t, unsigned frames, float period_ns)
{
    if (!frames) return;
    uint64_t all = 0;
    for (unsigned k = 0; k < GPU_WORK_KINDS; k++) all += t->kind_ticks[k];
    fprintf(out, "executor: gpu timing: %u frames, %.3f ms/frame:", frames, gpu_timing_ms(all, period_ns) / frames);
    for (unsigned k = 0; k < GPU_WORK_KINDS; k++)
        fprintf(out, "%s %s %.3f", k ? "," : "", kind_names[k], gpu_timing_ms(t->kind_ticks[k], period_ns) / frames);
    fputc('\n', out);
    gpu_timing_pipeline top[GPU_TIMING_TOP];
    const size_t n = gpu_timing_top(t, top, GPU_TIMING_TOP);
    for (size_t i = 0; i < n; i++) {
        const gpu_timing_pipeline *p = &top[i];
        const double ms = gpu_timing_ms(p->ticks, period_ns) / frames, per_frame = (double)p->count / frames;
        if (p->kind == GPU_WORK_DRAW)
            fprintf(out, "executor: gpu timing: %zu. draw vertex %#llx pixel %#llx: %.3f ms/frame, %.1f draws/frame\n", i + 1,
                    (unsigned long long)p->first, (unsigned long long)p->second, ms, per_frame);
        else
            fprintf(out, "executor: gpu timing: %zu. dispatch %#llx: %.3f ms/frame, %.1f dispatches/frame\n", i + 1, (unsigned long long)p->first,
                    ms, per_frame);
    }
}

void gpu_timing_clear(gpu_timing_totals *t)
{
    memset(t->kind_ticks, 0, sizeof t->kind_ticks);
    if (t->pipelines) memset(t->pipelines, 0, t->capacity * sizeof *t->pipelines);
    t->pipeline_count = 0;
}

void gpu_timing_free(gpu_timing_totals *t)
{
    free(t->pipelines);
    *t = (gpu_timing_totals){0};
}
