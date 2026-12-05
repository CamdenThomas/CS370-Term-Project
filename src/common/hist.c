#include "common/hist.h"

#include <string.h>

/* Bucket of v: 0..3 hold 0..3 exactly; from 4 on, v's power of two p (v in [2^p, 2^p+1))
 * and its next two bits pick one of four equal slices, bucket 4 * (p - 1) + slice. */
static unsigned bucket_of(uint64_t v)
{
    if (v < 4u) return (unsigned)v;
    unsigned p = 63u - (unsigned)__builtin_clzll(v);
    unsigned slice = (unsigned)(v >> (p - 2u)) & 3u;
    unsigned i = 4u * (p - 1u) + slice;
    return i < HIST_BUCKETS ? i : HIST_BUCKETS - 1u;
}

/* The largest value bucket i holds (the inverse of bucket_of). */
static uint64_t upper_of(unsigned i)
{
    if (i < 4u) return i;
    unsigned p = i / 4u + 1u, slice = i % 4u;
    uint64_t width = 1ull << (p - 2u);
    return ((4u + (uint64_t)slice) << (p - 2u)) + width - 1u;
}

void hist_reset(hist_t *h)
{
    memset(h, 0, sizeof *h);
}

void hist_add(hist_t *h, uint64_t us)
{
    h->b[bucket_of(us)]++;
    h->n++;
    h->sum_us += us;
    if (us > h->max_us) h->max_us = us;
}

uint64_t hist_pct(const hist_t *h, unsigned pct)
{
    if (h->n == 0) return 0;
    if (pct > 100u) pct = 100u;
    uint64_t rank = ((uint64_t)h->n * pct + 99u) / 100u;
    if (rank == 0) rank = 1;
    uint64_t seen = 0;
    for (unsigned i = 0; i < HIST_BUCKETS; i++) {
        seen += h->b[i];
        if (seen >= rank) {
            if (i == HIST_BUCKETS - 1u) return h->max_us;   /* it holds everything larger */
            uint64_t up = upper_of(i);
            return up < h->max_us ? up : h->max_us;
        }
    }
    return h->max_us;
}
