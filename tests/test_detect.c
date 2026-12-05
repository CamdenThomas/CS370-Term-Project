/* analyzed's detector (include/analysis/detect.h) on a synthetic car: it learns a warm
 * idle, stays quiet on more of the same, and names the area of each fault DESIGN.md §3
 * induces: a vacuum leak, a cooling fault, a pinned sensor, a silent one, a cold-soak
 * disagreement. All values here are synthetic, made in this file. */
#include "check.h"
#include "analysis/detect.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

static uint32_t g_lcg = 2026u;
static double noise(double sd)   /* about N(0, sd²): a sum of four uniforms */
{
    double s = 0.0;
    for (int i = 0; i < 4; i++) {
        g_lcg = g_lcg * 1664525u + 1013904223u;
        s += (double)(g_lcg >> 8) / (double)(1u << 24);
    }
    return (s - 2.0) * sd * 1.7320508;
}

typedef struct { int n; ana_event_t ev[64]; } got_t;

static void on_event(void *ctx, const ana_event_t *e)
{
    got_t *g = ctx;
    if (g->n < 64) g->ev[g->n++] = *e;
}

static const ana_event_t *find(const got_t *g, int from, ana_ev_kind_t kind)
{
    for (int i = from; i < g->n; i++)
        if (g->ev[i].kind == kind) return &g->ev[i];
    return NULL;
}

typedef enum { F_NONE, F_VACUUM, F_COOLING, F_PINNED, F_SILENT } fault_t;

static ana_t g_a;          /* 180 KB: static */
static double g_t;         /* seconds into the current boot */
static uint32_t g_boot = 1;
static uint64_t g_wall0 = 1700000000000000000ull;   /* wall time at the drive's start */
static double g_drift;                              /* coolant creeping up across drives */

/* seconds of a warm idle, every PID twice a second, with a fault applied. */
static void idle(double seconds, fault_t f)
{
    for (double end = g_t + seconds; g_t < end; g_t += 0.5) {
        struct { uint8_t pid; double v; } s[] = {
            { 0x0C, 750 + noise(20) },  { 0x04, 20 + noise(1.5) }, { 0x05, 90 + g_drift + noise(0.4) },
            { 0x0F, 35 + noise(0.6) },  { 0x46, 15 },              { 0x0D, 0 },
            { 0x06, 0 + noise(1.5) },   { 0x07, -3 + noise(0.4) }, { 0x0B, 30 + noise(1) },
            { 0x10, 2.5 + noise(0.2) }, { 0x15, 0.5 + noise(0.15) }, { 0x24, 1 + noise(0.01) },
        };
        for (size_t i = 0; i < sizeof s / sizeof s[0]; i++) {
            if (f == F_VACUUM && s[i].pid == 0x06) s[i].v += 6;
            if (f == F_VACUUM && s[i].pid == 0x07) s[i].v += 10;
            if (f == F_VACUUM && s[i].pid == 0x0B) s[i].v += 5;
            if (f == F_COOLING && s[i].pid == 0x05) s[i].v += 10;
            if (f == F_PINNED && s[i].pid == 0x0F) s[i].v = -40;
            if (f == F_SILENT && s[i].pid == 0x10) continue;
            uint64_t ns = (uint64_t)(g_t * 1e9) + i * 1000u;
            ana_sample(&g_a, g_boot, ns, g_wall0 + ns, s[i].pid, (float)s[i].v);
        }
    }
}

static int alerts_and_clears(const got_t *g, int from, ana_area_t area, const char *what)
{
    const ana_event_t *al = find(g, from, ANA_EV_ALERT);
    char msg[96];
    snprintf(msg, sizeof msg, "%s: an alert naming %s", what, ana_area_name(area));
    CHECK(al != NULL && al->area == area, msg);
    if (al != NULL) {
        snprintf(msg, sizeof msg, "%s: raised after the dwell, not on one snapshot", what);
        CHECK(al->secs >= ANA_DWELL_ON * ANA_SNAP_MS / 1000.0 - 0.01, msg);
    }
    const ana_event_t *cl = find(g, from, ANA_EV_CLEAR);
    snprintf(msg, sizeof msg, "%s: cleared once the car is normal again", what);
    CHECK(cl != NULL && cl->area == area, msg);
    return g->n;
}

int main(void)
{
    got_t got = { 0 };
    ana_init(&g_a, on_event, &got);
    ana_supported(&g_a, "01,03,04,05,06,07,0B,0C,0D,0F,10,15,1F,24,42,46");

    idle(30 * 60, F_NONE);   /* half an hour of warm idle: 720 snapshots */
    const ana_event_t *fe = find(&got, 0, ANA_EV_FEATURES);
    CHECK(fe != NULL && strstr(fe->detail, "cool=05,0F,46,04,0D") != NULL &&
          strstr(fe->detail, "airfuel=06,07,0B,10,0C,15,24") != NULL,
          "the groups are DESIGN.md's, from the supported list");
    CHECK(find(&got, 0, ANA_EV_BIN_READY) != NULL, "the warm idle bin became ready");
    CHECK(find(&got, 0, ANA_EV_ALERT) == NULL, "no alert while learning or after, on normal");
    unsigned bin = ana_bin(750, 20, 90);
    uint32_t learned = g_a.stats[bin][ANA_G_ALL].n;
    CHECK(learned > 600, "the idle bin learned most snapshots");

    int mark = got.n;
    idle(60, F_VACUUM);
    CHECK(g_a.stats[bin][ANA_G_ALL].n <= learned + ANA_DWELL_ON,
          "a fault is not learned as normal");
    idle(120, F_NONE);
    mark = alerts_and_clears(&got, mark, AREA_AIRFUEL, "vacuum leak");

    idle(60, F_COOLING);
    idle(120, F_NONE);
    mark = alerts_and_clears(&got, mark, AREA_COOLING, "coolant 10 C hot");

    idle(60, F_PINNED);
    const ana_event_t *al = find(&got, mark, ANA_EV_ALERT);
    CHECK(al != NULL && al->area == AREA_SENSOR && al->pid == 0x0F &&
          strcmp(al->detail, "pinned") == 0, "intake air at -40 C: its sensor, pinned");
    idle(120, F_NONE);
    mark = alerts_and_clears(&got, mark, AREA_SENSOR, "pinned intake air");

    idle(60, F_SILENT);
    al = find(&got, mark, ANA_EV_ALERT);
    CHECK(al != NULL && al->area == AREA_SENSOR && al->pid == 0x10 &&
          strcmp(al->detail, "silent") == 0, "MAF stops answering: its sensor, silent");
    idle(120, F_NONE);
    mark = alerts_and_clears(&got, mark, AREA_SENSOR, "silent MAF");

    /* One wild snapshot is not a fault. */
    ana_sample(&g_a, g_boot, (uint64_t)(g_t * 1e9), 0, 0x07, 25.0f);
    idle(60, F_NONE);
    CHECK(find(&got, mark, ANA_EV_ALERT) == NULL, "one outlier raises nothing (dwell)");

    /* A new drive, cold: coolant and intake air agree, ambient reads 20 C warmer. */
    g_boot++;
    g_t = 0;
    for (int i = 0; i < 12; i++, g_t += 0.5) {
        uint64_t ns = (uint64_t)(g_t * 1e9);
        ana_sample(&g_a, g_boot, ns, 0, 0x0C, 900.0f);
        ana_sample(&g_a, g_boot, ns + 1, 0, 0x04, 30.0f);
        ana_sample(&g_a, g_boot, ns + 2, 0, 0x05, 8.0f);
        ana_sample(&g_a, g_boot, ns + 3, 0, 0x0F, 9.0f);
        ana_sample(&g_a, g_boot, ns + 4, 0, 0x46, 29.0f);
    }
    const ana_event_t *cs = find(&got, mark, ANA_EV_COLDSOAK);
    CHECK(cs != NULL && cs->pid == 0x46 && cs->area == AREA_SENSOR,
          "at a cold start the ambient sensor that disagrees with the other two is suspect");

    /* Drives a day apart, coolant 0.3 C warmer each: the cooling trend rises, the
     * air/fuel one does not. The first drive (the faults above) is a point too. */
    int tmark = got.n;
    for (unsigned d = 0; d < 6; d++) {
        g_boot++;
        g_t = 0;
        g_wall0 += 86400ull * 1000000000ull;
        g_drift = 0.3 * d;
        idle(10 * 60, F_NONE);
    }
    CHECK(find(&got, tmark, ANA_EV_ALERT) == NULL, "a slow creep raises no alert");
    const ana_event_t *cool = NULL, *air = NULL;
    for (int i = tmark; i < got.n; i++) {
        if (got.ev[i].kind != ANA_EV_TREND) continue;
        if (got.ev[i].area == AREA_COOLING) cool = &got.ev[i];
        if (got.ev[i].area == AREA_AIRFUEL) air = &got.ev[i];
    }
    CHECK(cool != NULL && strcmp(cool->detail, "drives=6") == 0,
          "a trend once a drive ends, over every trusted drive but the open one");
    CHECK(cool != NULL && air != NULL && cool->score > 0.0 && cool->score > 4 * fabs(air->score),
          "the cooling residual rises across drives; air/fuel's stays flat");
    CHECK(cool != NULL && cool->boot_id == g_boot - 1u, "the trend is the drive that ended");

    /* A drive whose clock lost its time is no trend point. */
    g_boot++;
    g_t = 0;
    g_wall0 += 86400ull * 1000000000ull;
    tmark = got.n;
    idle(10 * 60, F_NONE);
    ana_wall_untrusted(&g_a);
    ana_end_drive(&g_a);
    CHECK(find(&got, tmark, ANA_EV_TREND) != NULL &&
          find(&got, tmark, ANA_EV_TREND)->boot_id == g_boot - 1u,
          "the open drive closed at the boot change");
    bool untrusted_trend = false;
    for (int i = tmark; i < got.n; i++)
        untrusted_trend |= got.ev[i].kind == ANA_EV_TREND && got.ev[i].boot_id == g_boot;
    CHECK(!untrusted_trend && g_a.trend[ANA_G_COOL].n == 7, "an untrusted drive is held out");

    CHECK(got.n < 64, "no event was lost to this test's buffer");
    CHECK(strcmp(ana_area_name(AREA_AIRFUEL), "airfuel") == 0 &&
          strcmp(ana_state_name(ANA_ALERT), "alert") == 0, "names for log lines");
    return failures == 0 ? 0 : 1;
}
