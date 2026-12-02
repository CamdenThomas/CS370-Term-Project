/* analyzed's statistics (include/analysis/model.h) against hand-worked and two-pass values. */
#include "analysis/model.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

static int failures;

#define CHECK(cond, msg) do { \
    if (!(cond)) { fprintf(stderr, "  FAIL %s:%d: %s\n", __FILE__, __LINE__, msg); \
                   failures++; } } while (0)

static bool near(double a, double b, double tol) { return fabs(a - b) <= tol; }

/* A fixed pseudo-random sequence, so the test is the same on every run. */
static uint32_t g_lcg = 12345u;
static double uniform(void)
{
    g_lcg = g_lcg * 1664525u + 1013904223u;
    return (double)(g_lcg >> 8) / (double)(1u << 24);
}

static void bins(void)
{
    CHECK(ana_bin(700, 10, 20) == 0, "cold idle is the first bin");
    CHECK(ana_bin(3500, 90, 95) == ANA_BINS - 1, "hot pull is the last");
    CHECK(ana_bin(900, 25, 50) == (1 * ANA_N_LOAD + 1) * ANA_N_COOLANT + 1,
          "an edge belongs to the bin above it");
    char name[16];
    ana_bin_name(ana_bin(2000, 30, 90), name, sizeof name);
    CHECK(strcmp(name, "r2/l1/c2") == 0, "bin names read as rpm/load/coolant indexes");
}

static void welford_matches_two_pass(void)
{
    enum { N = 500, K = 3 };
    static double xs[N][K];
    ana_stats_t s;
    memset(&s, 0, sizeof s);
    for (int n = 0; n < N; n++) {
        double a = uniform(), b = uniform();
        xs[n][0] = 1000.0 + 50.0 * a;              /* a large offset tests stability */
        xs[n][1] = 2.0 * xs[n][0] + 10.0 * b;      /* correlated with the first */
        xs[n][2] = b - a;
        ana_stats_add(&s, xs[n], K);
    }
    double mean[K] = { 0 }, cov[K][K];
    memset(cov, 0, sizeof cov);
    for (int n = 0; n < N; n++) for (int i = 0; i < K; i++) mean[i] += xs[n][i] / N;
    for (int n = 0; n < N; n++)
        for (int i = 0; i < K; i++)
            for (int j = 0; j < K; j++)
                cov[i][j] += (xs[n][i] - mean[i]) * (xs[n][j] - mean[j]) / (N - 1);
    bool ok = s.n == N;
    for (int i = 0; i < K; i++) {
        ok = ok && near(s.mean[i], mean[i], 1e-9 * fabs(mean[i]) + 1e-9);
        for (int j = 0; j < K; j++)
            ok = ok && near(s.m2[i][j] / (N - 1), cov[i][j], 1e-7 * fabs(cov[i][j]) + 1e-9);
    }
    CHECK(ok, "Welford's mean and covariance equal the two-pass ones");
}

static void mahalanobis_by_hand(void)
{
    /* Readings (±2, 0) and (0, ±1): mean 0, covariance diag(8/3, 2/3). */
    ana_stats_t s;
    memset(&s, 0, sizeof s);
    static const double pts[4][2] = { { 2, 0 }, { -2, 0 }, { 0, 1 }, { 0, -1 } };
    for (int i = 0; i < 4; i++) ana_stats_add(&s, pts[i], 2);
    static const double zero[2] = { 0, 0 }, x[2] = { 2, 1 };
    double d2 = ana_mahalanobis2(&s, 2, x, zero);
    CHECK(near(d2, 4.0 / (8.0 / 3.0) + 1.0 / (2.0 / 3.0), 1e-9), "d² = Σ x²/var, diagonal");

    static const double floor1[2] = { 1, 1 };
    d2 = ana_mahalanobis2(&s, 2, x, floor1);
    CHECK(near(d2, 4.0 / (8.0 / 3.0 + 1) + 1.0 / (2.0 / 3.0 + 1), 1e-9),
          "the floor adds to each variance");

    ana_stats_t one;
    memset(&one, 0, sizeof one);
    ana_stats_add(&one, x, 2);
    CHECK(ana_mahalanobis2(&one, 2, x, floor1) < 0, "one reading is no baseline");
}

static void a_broken_partnership_scores_high(void)
{
    /* Two sensors that move together (y = 2x + noise): a reading with each in its usual
     * range but the pair out of step scores far higher than one along the line. */
    ana_stats_t s;
    memset(&s, 0, sizeof s);
    for (int n = 0; n < 400; n++) {
        double v = 10.0 * uniform(), x[2] = { v, 2.0 * v + 0.2 * (uniform() - 0.5) };
        ana_stats_add(&s, x, 2);
    }
    static const double floor[2] = { 0.01, 0.01 };
    static const double along[2] = { 8.0, 16.0 }, across[2] = { 8.0, 12.0 };
    double d_along = ana_mahalanobis2(&s, 2, along, floor);
    double d_across = ana_mahalanobis2(&s, 2, across, floor);
    CHECK(d_along >= 0 && d_along < 9.0, "in range and in step: ordinary");
    CHECK(d_across > 100.0 * d_along, "in range but out of step: far outside normal");
}

static void a_constant_sensor_is_held_by_its_floor(void)
{
    /* Ambient reads 16 °C for an hour: variance 0. A 1 °C step must score about 1, not ∞. */
    ana_stats_t s;
    memset(&s, 0, sizeof s);
    for (int n = 0; n < 100; n++) {
        double x[1] = { 16.0 };
        ana_stats_add(&s, x, 1);
    }
    static const double floor[1] = { 1.0 }, x[1] = { 17.0 };
    CHECK(near(ana_mahalanobis2(&s, 1, x, floor), 1.0, 1e-9), "a one-step change is d² 1");
}

int main(void)
{
    bins();
    welford_matches_two_pass();
    mahalanobis_by_hand();
    a_broken_partnership_scores_high();
    a_constant_sensor_is_held_by_its_floor();
    return failures == 0 ? 0 : 1;
}
