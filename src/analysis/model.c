#include "analysis/model.h"

#include <math.h>
#include <stdio.h>

static unsigned axis(double v, const double *edges, unsigned n_edges)
{
    unsigned i = 0;
    while (i < n_edges && v >= edges[i]) i++;
    return i;
}

unsigned ana_bin(double rpm, double load, double coolant)
{
    static const double r[] = ANA_RPM_EDGES, l[] = ANA_LOAD_EDGES, c[] = ANA_COOLANT_EDGES;
    unsigned ri = axis(rpm, r, ANA_N_RPM - 1), li = axis(load, l, ANA_N_LOAD - 1);
    unsigned ci = axis(coolant, c, ANA_N_COOLANT - 1);
    return (ri * ANA_N_LOAD + li) * ANA_N_COOLANT + ci;
}

void ana_bin_name(unsigned bin, char *out, unsigned cap)
{
    unsigned ci = bin % ANA_N_COOLANT, li = (bin / ANA_N_COOLANT) % ANA_N_LOAD;
    unsigned ri = bin / (ANA_N_COOLANT * ANA_N_LOAD);
    snprintf(out, cap, "r%u/l%u/c%u", ri, li, ci);
}

void ana_stats_add(ana_stats_t *s, const double *x, unsigned k)
{
    double before[ANA_MAX_DIM];
    s->n++;
    for (unsigned i = 0; i < k; i++) {
        before[i] = x[i] - s->mean[i];
        s->mean[i] += before[i] / s->n;
    }
    for (unsigned i = 0; i < k; i++)
        for (unsigned j = 0; j < k; j++)
            s->m2[i][j] += before[i] * (x[j] - s->mean[j]);
}

double ana_mahalanobis2(const ana_stats_t *s, unsigned k, const double *x,
                        const double *floor)
{
    if (s->n < 2 || k == 0 || k > ANA_MAX_DIM) return -1.0;

    /* a = covariance + diag(floor²); then a = L Lᵀ in place (lower triangle). */
    double a[ANA_MAX_DIM][ANA_MAX_DIM];
    for (unsigned i = 0; i < k; i++)
        for (unsigned j = 0; j < k; j++)
            a[i][j] = 0.5 * (s->m2[i][j] + s->m2[j][i]) / (double)(s->n - 1) +
                      (i == j ? floor[i] * floor[i] : 0.0);
    for (unsigned j = 0; j < k; j++) {
        double d = a[j][j];
        for (unsigned p = 0; p < j; p++) d -= a[j][p] * a[j][p];
        if (!(d > 0.0)) return -1.0;
        a[j][j] = sqrt(d);
        for (unsigned i = j + 1; i < k; i++) {
            double v = a[i][j];
            for (unsigned p = 0; p < j; p++) v -= a[i][p] * a[j][p];
            a[i][j] = v / a[j][j];
        }
    }

    /* Solve L y = (x - mean); the distance² is |y|². */
    double y[ANA_MAX_DIM], d2 = 0.0;
    for (unsigned i = 0; i < k; i++) {
        double v = x[i] - s->mean[i];
        for (unsigned p = 0; p < i; p++) v -= a[i][p] * y[p];
        y[i] = v / a[i][i];
        d2 += y[i] * y[i];
    }
    return d2;
}
