/* A fixed-size latency histogram in microseconds, for the timing lines the heartbeats
 * carry (EVALUATION 2 and 6.3): no allocation, no floating point, safe to keep in a
 * daemon for 48 hours.
 *
 * Four buckets per power of two, so a bucket is at most a quarter of its lower edge wide;
 * values 0 to 7 are exact. A percentile answers the upper edge of the bucket that holds
 * it, capped by the true max, so it is never below the true value and at most a quarter
 * above it, for values under about 235 s. Values from there on share the last bucket,
 * whose percentile is the true max.
 */
#ifndef CARWATCH_HIST_H
#define CARWATCH_HIST_H

#include <stdint.h>

#define HIST_BUCKETS 108u   /* 27 powers of two x 4 */

typedef struct {
    uint32_t n;
    uint64_t max_us;
    uint32_t b[HIST_BUCKETS];
} hist_t;

void     hist_reset(hist_t *h);
void     hist_add(hist_t *h, uint64_t us);
/* The pct-th percentile (1..100), as above; 0 when the histogram is empty. */
uint64_t hist_pct(const hist_t *h, unsigned pct);

#endif
