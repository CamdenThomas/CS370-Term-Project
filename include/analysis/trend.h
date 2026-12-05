/* Cross-drive trends (DESIGN.md §3 step 4): one point per drive, the drive's mean residual
 * (d²/k) in one sensor group, against the drive's wall time in days, and the Theil–Sen
 * slope through them: the median of the slopes between every pair of drives. One drive
 * with a fault in it moves a mean a lot and the median hardly at all, which is why this
 * and not least squares. Shown, not claimed: a week of drives is not weeks of normal
 * (Camden, 2026-12-02).
 */
#ifndef CARWATCH_TREND_H
#define CARWATCH_TREND_H

#define TREND_DRIVES     64u   /* the newest drives kept; 2016 pairs at most */
#define TREND_MIN_DRIVES 3u    /* fewer, and no slope is reported */

typedef struct {
    double day[TREND_DRIVES];  /* wall time of the drive's first scored snapshot, in days */
    double mean[TREND_DRIVES];
    unsigned n;                /* oldest first */
} trend_series_t;

/* Appends a drive; at TREND_DRIVES the oldest is dropped. */
void   trend_push(trend_series_t *s, double day, double mean);
/* The Theil–Sen slope per day; NAN if no two drives have different days. */
double trend_slope(const trend_series_t *s);

#endif
