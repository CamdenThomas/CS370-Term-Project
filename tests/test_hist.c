/* The latency histogram behind the heartbeats' timing lines (EVALUATION 2 and 6.3): a
 * percentile is never below the true one and at most a quarter above it, an empty
 * histogram says 0, and a value past the last bucket is still bounded by the true max. */
#include "check.h"
#include "common/hist.h"

#include <stdint.h>
#include <stdlib.h>

/* The true percentile of the sorted values v[0..n): the ceil(n * pct / 100)-th smallest. */
static uint64_t true_pct(const uint64_t *v, unsigned n, unsigned pct)
{
    unsigned rank = (unsigned)(((uint64_t)n * pct + 99) / 100);
    if (rank == 0) rank = 1;
    return v[rank - 1];
}

static int cmp_u64(const void *a, const void *b)
{
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return (x > y) - (x < y);
}

static void test_empty_says_zero(void)
{
    hist_t h;
    hist_reset(&h);
    CHECK(h.n == 0, "empty after reset");
    CHECK(hist_pct(&h, 50) == 0 && hist_pct(&h, 99) == 0, "no data, no percentile");
}

static void test_small_values_are_exact(void)
{
    hist_t h;
    hist_reset(&h);
    for (uint64_t v = 0; v <= 7; v++) hist_add(&h, v);
    CHECK(h.n == 8 && h.max_us == 7, "count and max");
    CHECK(hist_pct(&h, 50) == 3, "p50 of 0..7 is 3, exactly");
    CHECK(hist_pct(&h, 100) == 7, "p100 is the max");
}

static void test_bounds_hold_for_any_spread(void)
{
    enum { N = 5000 };
    static uint64_t v[N];
    srand(7);
    hist_t h;
    hist_reset(&h);
    for (unsigned i = 0; i < N; i++) {
        /* Spread over seven decades, as fsync and reply times are. */
        uint64_t x = (uint64_t)rand() % 1000u;
        for (unsigned k = (unsigned)rand() % 5u; k > 0; k--) x *= 10u;
        v[i] = x;
        hist_add(&h, x);
    }
    qsort(v, N, sizeof v[0], cmp_u64);
    static const unsigned pcts[] = { 1, 50, 90, 95, 99, 100 };
    for (unsigned i = 0; i < sizeof pcts / sizeof pcts[0]; i++) {
        uint64_t t = true_pct(v, N, pcts[i]), got = hist_pct(&h, pcts[i]);
        CHECK(got >= t, "a percentile is never understated");
        CHECK(got <= t + t / 4u + 1u, "and at most a quarter over");
    }
    CHECK(h.max_us == v[N - 1], "the max is exact");
}

static void test_huge_values_are_bounded_by_the_max(void)
{
    hist_t h;
    hist_reset(&h);
    hist_add(&h, 10);
    hist_add(&h, 4000000000000ull);   /* 46 days: past the last bucket */
    CHECK(hist_pct(&h, 100) == 4000000000000ull, "the last bucket answers the true max");
    CHECK(hist_pct(&h, 50) >= 10 && hist_pct(&h, 50) <= 12, "and the rest are untouched");

    /* Past about 235 s the last bucket answers the max, however far above it is. */
    hist_reset(&h);
    for (int i = 0; i < 99; i++) hist_add(&h, 250000000u);   /* 250 s */
    hist_add(&h, 900000000u);                                /* 900 s */
    CHECK(hist_pct(&h, 50) == 900000000u, "the documented overstatement, and only there");
}

int main(void)
{
    test_empty_says_zero();
    test_small_values_are_exact();
    test_bounds_hold_for_any_spread();
    test_huge_values_are_bounded_by_the_max();
    return failures == 0 ? 0 : 1;
}
