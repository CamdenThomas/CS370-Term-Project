/* The cross-drive trend (include/analysis/trend.h): the Theil–Sen slope finds a steady
 * rise through drives that carry a fault, ignores two drives at one time, keeps only the
 * newest TREND_DRIVES drives, and says NAN when there is no slope to say. */
#include "check.h"
#include "analysis/trend.h"

#include <math.h>

static void test_too_few_drives(void)
{
    trend_series_t s = { .n = 0 };
    CHECK(isnan(trend_slope(&s)), "no drives, no slope");
    trend_push(&s, 10.0, 1.0);
    CHECK(isnan(trend_slope(&s)), "one drive, no slope");
    trend_push(&s, 10.0, 3.0);
    CHECK(isnan(trend_slope(&s)), "two drives on the same instant, no slope");
}

static void test_robust_to_fault_drives(void)
{
    trend_series_t s = { .n = 0 };
    for (unsigned d = 0; d < 10; d++) {
        double y = 1.0 + 0.2 * d;
        if (d == 3 || d == 7) y = 40.0;   /* two drives with a fault in them */
        trend_push(&s, 100.0 + d, y);
    }
    double b = trend_slope(&s);
    CHECK(fabs(b - 0.2) < 0.03, "the slope is the steady rise, not the fault drives");
}

static void test_flat_is_zero(void)
{
    trend_series_t s = { .n = 0 };
    for (unsigned d = 0; d < 5; d++) trend_push(&s, 0.5 * d, 2.0);
    CHECK(trend_slope(&s) == 0.0, "no change across drives is a slope of zero");
}

static void test_keeps_the_newest(void)
{
    trend_series_t s = { .n = 0 };
    for (unsigned d = 0; d < TREND_DRIVES + 10u; d++)
        trend_push(&s, (double)d, d < 10u ? 100.0 - 10.0 * d : 1.0);   /* old drives fell */
    CHECK(s.n == TREND_DRIVES, "at most TREND_DRIVES drives");
    CHECK(s.day[0] == 10.0 && s.day[TREND_DRIVES - 1u] == TREND_DRIVES + 9.0,
          "the oldest were dropped, oldest first");
    CHECK(trend_slope(&s) == 0.0, "and no longer count");
}

int main(void)
{
    test_too_few_drives();
    test_robust_to_fault_drives();
    test_flat_is_zero();
    test_keeps_the_newest();
    return failures == 0 ? 0 : 1;
}
