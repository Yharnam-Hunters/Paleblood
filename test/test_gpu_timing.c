/* SPDX-License-Identifier: GPL-2.0-or-later */
/* GPU timing totals (runtime/renderer/gpu_timing.c): spans count to their kind, and draws and dispatches
   to their shader set too; the top shader sets come by ticks with ties in key order, whatever order
   they were added in; timestamps wrap at the queue's valid bits; ticks become milliseconds by the
   device's timestamp period; the report's lines are as written. */
#include "runtime/gpu_timing.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;
#define CHECK(cond)                                                                                \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #cond);                             \
            failures++;                                                                            \
        }                                                                                          \
    } while (0)

static void ticks_wrap_at_valid_bits(void)
{
    CHECK(gpu_timing_ticks(100, 350, 64) == 250);
    CHECK(gpu_timing_ticks(UINT64_MAX - 9, 10, 64) == 20);               /* a 64-bit counter wrapping */
    CHECK(gpu_timing_ticks((UINT64_C(1) << 36) - 5, 7, 36) == 12);      /* a 36-bit counter wrapping */
    CHECK(gpu_timing_ticks(0xff0, 0x10, 12) == 0x20);
    CHECK(gpu_timing_ticks(5, 5, 48) == 0);
    /* bits above the valid ones (undefined in the spec) do not count */
    CHECK(gpu_timing_ticks(UINT64_C(0xabc0000000000010), UINT64_C(0x1230000000000030), 40) == 0x20);
}

static void ticks_become_milliseconds(void)
{
    CHECK(gpu_timing_ms(1000000, 1.0f) == 1.0);
    CHECK(gpu_timing_ms(2000000, 0.5f) == 1.0);
    const double ms = gpu_timing_ms(3000, 83.333f); /* 12 MHz: 3000 ticks are 0.25 ms */
    CHECK(ms > 0.24999 && ms < 0.25001);
    CHECK(gpu_timing_ms(0, 52.08f) == 0.0);
}

static void spans_count_by_kind_and_shader_set(void)
{
    gpu_timing_totals t = {0};
    gpu_timing_add(&t, GPU_WORK_DRAW, 0x1000, 0x2000, 30);
    gpu_timing_add(&t, GPU_WORK_DRAW, 0x1000, 0x2000, 12);
    gpu_timing_add(&t, GPU_WORK_DRAW, 0x1000, 0x3000, 5);
    gpu_timing_add(&t, GPU_WORK_DISPATCH, 0x1000, 0, 7);
    gpu_timing_add(&t, GPU_WORK_DRAW, 0x1000, 0, 9);          /* a depth-only draw, not the dispatch */
    gpu_timing_add(&t, GPU_WORK_STAGING, 0x1000, 0x2000, 100); /* not a shader set's */
    gpu_timing_add(&t, GPU_WORK_FILL, 0, 0, 4);
    gpu_timing_add(&t, GPU_WORK_KINDS + 3, 0, 0, 2);          /* an unknown kind is other work */
    CHECK(t.kind_ticks[GPU_WORK_DRAW] == 56);
    CHECK(t.kind_ticks[GPU_WORK_DISPATCH] == 7);
    CHECK(t.kind_ticks[GPU_WORK_STAGING] == 100);
    CHECK(t.kind_ticks[GPU_WORK_FILL] == 4);
    CHECK(t.kind_ticks[GPU_WORK_OTHER] == 2);
    CHECK(t.kind_ticks[GPU_WORK_COPY] == 0);
    CHECK(t.pipeline_count == 4);
    gpu_timing_pipeline top[GPU_TIMING_TOP];
    CHECK(gpu_timing_top(&t, top, GPU_TIMING_TOP) == 4);
    CHECK(top[0].kind == GPU_WORK_DRAW && top[0].first == 0x1000 && top[0].second == 0x2000 && top[0].ticks == 42 && top[0].count == 2);
    CHECK(top[1].kind == GPU_WORK_DRAW && top[1].second == 0 && top[1].ticks == 9 && top[1].count == 1);
    CHECK(top[2].kind == GPU_WORK_DISPATCH && top[2].ticks == 7);
    CHECK(top[3].second == 0x3000 && top[3].ticks == 5);
    gpu_timing_clear(&t);
    CHECK(t.pipeline_count == 0 && t.kind_ticks[GPU_WORK_DRAW] == 0 && gpu_timing_top(&t, top, GPU_TIMING_TOP) == 0);
    gpu_timing_add(&t, GPU_WORK_DISPATCH, 0x40, 0, 3);
    CHECK(gpu_timing_top(&t, top, GPU_TIMING_TOP) == 1 && top[0].count == 1 && top[0].ticks == 3);
    gpu_timing_free(&t);
}

enum { SETS = 1000 };

/* Shader set i's ticks: many ties, so the order inside a tie decides most places. */
static uint64_t ticks_of(unsigned i) { return 10 + i % 7 * 100; }

/* The top ten of SETS shader sets, added in the order step gives (a stride coprime with SETS). */
static void top_ten_in_order(unsigned step)
{
    gpu_timing_totals t = {0};
    for (unsigned n = 0, i = 0; n < SETS; n++, i = (i + step) % SETS)
        gpu_timing_add(&t, i % 2 ? GPU_WORK_DISPATCH : GPU_WORK_DRAW, 0x8000 - i, i % 3, ticks_of(i));
    CHECK(t.pipeline_count == SETS); /* the table grew past its first capacity */
    gpu_timing_pipeline top[GPU_TIMING_TOP];
    CHECK(gpu_timing_top(&t, top, GPU_TIMING_TOP) == GPU_TIMING_TOP);
    for (unsigned k = 0; k < GPU_TIMING_TOP; k++) CHECK(top[k].ticks == ticks_of(6));
    /* among the ties: draws (even i) first, then by first ascending, which is i descending */
    unsigned expected = SETS, k = 0;
    for (; k < GPU_TIMING_TOP; k++) {
        do expected--;
        while (expected % 7 != 6 || expected % 2);
        CHECK(top[k].kind == GPU_WORK_DRAW && top[k].first == 0x8000 - expected && top[k].second == expected % 3);
    }
    gpu_timing_pipeline three[3];
    CHECK(gpu_timing_top(&t, three, 3) == 3 && !memcmp(three, top, sizeof three));
    CHECK(gpu_timing_top(&t, three, 0) == 0);
    gpu_timing_free(&t);
}

static void report_lines(void)
{
    gpu_timing_totals t = {0};
    gpu_timing_add(&t, GPU_WORK_DRAW, 0x100, 0x200, 3000000);
    gpu_timing_add(&t, GPU_WORK_DRAW, 0x100, 0x200, 1000000);
    gpu_timing_add(&t, GPU_WORK_DISPATCH, 0x300, 0, 1000000);
    gpu_timing_add(&t, GPU_WORK_STAGING, 0, 0, 500000);
    gpu_timing_add(&t, GPU_WORK_PRESENT, 0, 0, 100000);
    char text[1024] = {0};
    FILE *out = fmemopen(text, sizeof text - 1, "w");
    CHECK(out != NULL);
    if (!out) return;
    gpu_timing_report(out, &t, 2, 1.0f);
    gpu_timing_report(out, &t, 0, 1.0f); /* nothing */
    fclose(out);
    const char *expected = "executor: gpu timing: 2 frames, 2.800 ms/frame: draws 2.000, dispatches 0.500, fills 0.000, copies 0.000, "
                           "staging 0.250, write-backs 0.000, presentation 0.050, other 0.000\n"
                           "executor: gpu timing: 1. draw vertex 0x100 pixel 0x200: 2.000 ms/frame, 1.0 draws/frame\n"
                           "executor: gpu timing: 2. dispatch 0x300: 0.500 ms/frame, 0.5 dispatches/frame\n";
    CHECK(!strcmp(text, expected));
    if (strcmp(text, expected)) fprintf(stderr, "report:\n%s", text);
    gpu_timing_free(&t);
}

int main(void)
{
    ticks_wrap_at_valid_bits();
    ticks_become_milliseconds();
    spans_count_by_kind_and_shader_set();
    top_ten_in_order(1);
    top_ten_in_order(7);
    top_ten_in_order(SETS - 1);
    report_lines();
    if (failures) fprintf(stderr, "%d failures\n", failures);
    else printf("gpu timing: all checks passed\n");
    return failures ? 1 : 0;
}
