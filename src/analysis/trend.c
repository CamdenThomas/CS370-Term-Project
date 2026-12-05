#include "analysis/trend.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

void trend_push(trend_series_t *s, double day, double mean)
{
    if (s->n == TREND_DRIVES) {
        memmove(s->day, s->day + 1, (TREND_DRIVES - 1u) * sizeof s->day[0]);
        memmove(s->mean, s->mean + 1, (TREND_DRIVES - 1u) * sizeof s->mean[0]);
        s->n--;
    }
    s->day[s->n] = day;
    s->mean[s->n] = mean;
    s->n++;
}

static int cmp_double(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

double trend_slope(const trend_series_t *s)
{
    static double slope[TREND_DRIVES * (TREND_DRIVES - 1u) / 2u];   /* 16 KB: not the stack */
    unsigned m = 0;
    for (unsigned i = 0; i < s->n; i++)
        for (unsigned j = i + 1; j < s->n; j++)
            if (s->day[j] != s->day[i])   /* two drives at one time say nothing of a slope */
                slope[m++] = (s->mean[j] - s->mean[i]) / (s->day[j] - s->day[i]);
    if (m == 0) return NAN;
    qsort(slope, m, sizeof slope[0], cmp_double);
    return m % 2u == 1u ? slope[m / 2u] : (slope[m / 2u - 1u] + slope[m / 2u]) / 2.0;
}
