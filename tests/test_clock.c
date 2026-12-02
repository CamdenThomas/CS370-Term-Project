/* The shared clocks (include/common/clock.h): monotonic never steps back, the two units
 * agree, and wall time is Unix time. */
#include "check.h"
#include "common/clock.h"

#include <stdio.h>

int main(void)
{
    uint64_t prev = mono_ns();
    for (int i = 0; i < 100000; i++) {
        uint64_t now = mono_ns();
        CHECK(now >= prev, "monotonic never steps back");
        prev = now;
    }
    CHECK(prev > 0, "monotonic reads");

    uint64_t ns = mono_ns();
    int64_t  ms = mono_ms();
    CHECK(ms >= (int64_t)(ns / 1000000u) && ms - (int64_t)(ns / 1000000u) < 1000,
          "milliseconds are the same clock as nanoseconds");

    /* 2020-01-01: a wall clock before it was never set (the build host's is). */
    CHECK(wall_ns() > 1577836800ull * 1000000000ull, "wall time is Unix time, in ns");
    return failures == 0 ? 0 : 1;
}
