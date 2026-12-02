/* The statistics analyzed learns a car's normal with (DESIGN.md §3), all ours: no
 * library, no trained model (CLAUDE.md §2.2).
 *
 * An operating point is a bin of rpm × load × coolant temperature, so a cold idle is never
 * compared with a warm cruise. In each bin, a running mean and covariance (Welford's
 * update, one sample at a time, numerically stable) of a group of sensors; a new reading
 * is scored by its Mahalanobis distance from that mean, which is large when the sensors
 * stop moving together the way they normally do, even if each is in its usual range.
 *
 * Real sensors are quantized: ambient air reads whole degrees and can sit on one value for
 * an hour, giving a variance of zero and an infinite distance for the first 1 °C change.
 * So every sensor has a floor, about its resolution, added to its variance before scoring.
 */
#ifndef CARWATCH_MODEL_H
#define CARWATCH_MODEL_H

#include <stdbool.h>
#include <stdint.h>

#define ANA_MAX_DIM 12u

/* Bin edges, chosen from the Forester's first capture (idle 640 rpm, revs to 2970, load
 * 6-55 %, coolant 96-98 °C warm). 4 × 4 × 3 = 48 bins. */
#define ANA_RPM_EDGES     { 900.0, 1600.0, 2500.0 }
#define ANA_LOAD_EDGES    { 25.0, 45.0, 65.0 }
#define ANA_COOLANT_EDGES { 50.0, 80.0 }   /* cold, warming, warm */
#define ANA_N_RPM     4u
#define ANA_N_LOAD    4u
#define ANA_N_COOLANT 3u
#define ANA_BINS      (ANA_N_RPM * ANA_N_LOAD * ANA_N_COOLANT)

/* The bin of an operating point, 0 to ANA_BINS - 1. */
unsigned ana_bin(double rpm, double load, double coolant);

/* "r1/l0/c2": the bin's three axis indexes, for log lines. */
void ana_bin_name(unsigned bin, char *out, unsigned cap);

typedef struct {
    uint32_t n;
    double   mean[ANA_MAX_DIM];
    double   m2[ANA_MAX_DIM][ANA_MAX_DIM];   /* sum of (x - mean) outer (x - new mean) */
} ana_stats_t;

/* Adds one k-dimensional reading. */
void ana_stats_add(ana_stats_t *s, const double *x, unsigned k);

/* The squared Mahalanobis distance of x from s's mean, under s's sample covariance with
 * floor[i]² added to each variance. Returns -1 when s has fewer than 2 readings or the
 * matrix is not positive definite (cannot happen with positive floors). */
double ana_mahalanobis2(const ana_stats_t *s, unsigned k, const double *x,
                        const double *floor);

#endif
