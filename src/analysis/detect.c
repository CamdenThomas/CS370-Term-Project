#include "analysis/detect.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PID_LOAD    0x04u
#define PID_COOLANT 0x05u
#define PID_IAT     0x0Fu
#define PID_RPM     0x0Cu
#define PID_MAP     0x0Bu
#define PID_MAF     0x10u
#define PID_AMBIENT 0x46u

/* The groups' sensors, in DESIGN.md §3's order; a car's fixed set is these ∩ what it has. */
static const uint8_t k_cool[] = { 0x05, 0x0F, 0x46, 0x04, 0x0D };
static const uint8_t k_airfuel[] = { 0x06, 0x07, 0x0B, 0x10, 0x0C, 0x15, 0x24 };

/* About each sensor's resolution: the least variance a baseline may claim (model.h). */
static double floor_of(uint8_t pid)
{
    switch (pid) {
    case 0x04: return 1.5;    /* load, % */
    case 0x05: return 1.0;    /* coolant, °C: whole degrees */
    case 0x06: return 1.0;    /* short-term trim, % */
    case 0x07: return 0.5;    /* long-term trim, % */
    case 0x0B: return 1.5;    /* MAP, kPa */
    case 0x0C: return 40.0;   /* rpm */
    case 0x0D: return 2.0;    /* speed, km/h */
    case 0x0F: return 1.0;    /* intake air, °C */
    case 0x10: return 0.5;    /* MAF, g/s */
    case 0x15: return 0.05;   /* O2, V */
    case 0x24: return 0.02;   /* lambda */
    case 0x46: return 1.0;    /* ambient, °C */
    default:   return 1.0;
    }
}

const char *ana_area_name(ana_area_t area)
{
    switch (area) {
    case AREA_NONE:    return "none";
    case AREA_COOLING: return "cooling";
    case AREA_AIRFUEL: return "airfuel";
    case AREA_SENSOR:  return "sensor";
    case AREA_UNKNOWN: return "unknown";
    case ANA_AREAS:    break;
    }
    return "?";
}

const char *ana_state_name(ana_state_t s)
{
    switch (s) {
    case ANA_NORMAL:  return "normal";
    case ANA_SUSPECT: return "suspect";
    case ANA_ALERT:   return "alert";
    }
    return "?";
}

void ana_init(ana_t *a, ana_emit_fn emit, void *ctx)
{
    memset(a, 0, sizeof *a);
    a->emit = emit;
    a->ctx = ctx;
    a->peak_pid = -1;
}

static bool has(const uint8_t *bits, uint8_t pid)
{
    return ((unsigned)bits[pid >> 3] >> (pid & 7u) & 1u) != 0;
}

void ana_supported(ana_t *a, const char *pids)
{
    memset(a->supported, 0, sizeof a->supported);
    for (const char *p = pids; *p != '\0';) {
        char *end;
        unsigned long v = strtoul(p, &end, 16);
        if (end == p || v > 0xFF) break;
        a->supported[v >> 3] = (uint8_t)(a->supported[v >> 3] | (1u << (v & 7u)));
        p = *end == ',' ? end + 1 : end;
        if (*end != ',') break;
    }
    a->supported_known = true;
}

void ana_pid_state(ana_t *a, uint8_t pid, bool absent) { a->absent[pid] = absent; }

static void emit(ana_t *a, ana_ev_kind_t kind, ana_area_t area, int pid, double score,
                 unsigned bin, uint64_t wall_ns, double secs, const char *detail)
{
    ana_event_t e;
    memset(&e, 0, sizeof e);
    e.kind = kind;
    e.area = area;
    e.pid = pid;
    e.score = score;
    e.bin = bin;
    e.boot_id = a->boot_id;
    e.wall_ns = wall_ns;
    e.secs = secs;
    snprintf(e.detail, sizeof e.detail, "%s", detail);
    if (a->emit != NULL) a->emit(a->ctx, &e);
}

/* Fixes each group's sensors: the car's supported list, or what the data carried. */
static void fix_features(ana_t *a, uint64_t wall_ns)
{
    uint8_t seen[32];
    memset(seen, 0, sizeof seen);
    for (unsigned p = 0; p < 256; p++)
        if (a->latest[p].seen) seen[p >> 3] = (uint8_t)(seen[p >> 3] | (1u << (p & 7u)));
    const uint8_t *bits = a->supported_known ? a->supported : seen;

    static const struct { const uint8_t *pids; unsigned n; } groups[2] = {
        { k_cool, sizeof k_cool }, { k_airfuel, sizeof k_airfuel },
    };
    for (unsigned g = 0; g < 2; g++)
        for (unsigned i = 0; i < groups[g].n; i++)
            if (has(bits, groups[g].pids[i])) {
                a->feat[g][a->k[g]++] = groups[g].pids[i];
                a->feat[ANA_G_ALL][a->k[ANA_G_ALL]++] = groups[g].pids[i];
            }
    a->fixed = true;

    char d[96];
    size_t n = (size_t)snprintf(d, sizeof d, "from=%s", a->supported_known ? "supported" : "data");
    static const char *names[ANA_GROUPS] = { "cool", "airfuel", "all" };
    for (unsigned g = 0; g < ANA_G_ALL && n < sizeof d; g++) {
        n += (size_t)snprintf(d + n, sizeof d - n, " %s=", names[g]);
        for (unsigned i = 0; i < a->k[g] && n < sizeof d; i++)
            n += (size_t)snprintf(d + n, sizeof d - n, "%s%02X", i > 0 ? "," : "", a->feat[g][i]);
    }
    emit(a, ANA_EV_FEATURES, AREA_NONE, -1, 0.0, 0, wall_ns, 0.0, d);
}

static bool fresh(const ana_t *a, uint8_t pid, uint64_t now)
{
    const ana_latest_t *l = &a->latest[pid];
    return l->seen && now - l->at_ns <= (uint64_t)ANA_STALE_MS * 1000000u;
}

/* A sensor at its decoder's rail reads a broken circuit, not the world. */
static bool pinned(uint8_t pid, double v)
{
    switch (pid) {
    case PID_COOLANT:
    case PID_IAT:
    case PID_AMBIENT: return v <= -39.5 || v >= 214.5;
    case PID_MAF:     return v >= 655.0;
    case PID_MAP:     return v >= 254.5;
    default:          return false;
    }
}

/* The sensor rule. Returns the suspect PID, or -1, with why in *why. */
static int sensor_rule(const ana_t *a, uint64_t now, const char **why)
{
    for (unsigned i = 0; i < a->k[ANA_G_ALL]; i++) {
        uint8_t pid = a->feat[ANA_G_ALL][i];
        if (a->absent[pid]) { *why = "absent"; return pid; }
        if (a->latest[pid].seen && !fresh(a, pid, now)) { *why = "silent"; return pid; }
        if (fresh(a, pid, now) && pinned(pid, a->latest[pid].v)) { *why = "pinned"; return pid; }
    }
    return -1;
}

/* At a cold start the three temperatures share the air's: the odd one out is suspect. */
static void cold_soak(ana_t *a, uint64_t now, uint64_t wall_ns, unsigned bin)
{
    static const uint8_t t[3] = { PID_COOLANT, PID_IAT, PID_AMBIENT };
    for (unsigned i = 0; i < 3; i++)
        if (!fresh(a, t[i], now)) return;   /* not all read yet: the next snapshot */
    a->soak_checked = true;
    if (a->latest[PID_COOLANT].v >= ANA_COLD_C) return;
    for (unsigned i = 0; i < 3; i++) {
        double me = a->latest[t[i]].v;
        double o1 = a->latest[t[(i + 1) % 3]].v, o2 = a->latest[t[(i + 2) % 3]].v;
        if (fabs(o1 - o2) <= ANA_SOAK_AGREE_C && fabs(me - o1) > ANA_SOAK_OFF_C &&
            fabs(me - o2) > ANA_SOAK_OFF_C) {
            char d[48];
            snprintf(d, sizeof d, "coldsoak off_c=%.1f", me - 0.5 * (o1 + o2));
            emit(a, ANA_EV_COLDSOAK, AREA_SENSOR, t[i], ANA_SENSOR_SCORE, bin, wall_ns, 0.0, d);
            return;
        }
    }
}

static ana_area_t argmax(const unsigned *tally)
{
    ana_area_t best = AREA_UNKNOWN;
    for (int r = AREA_COOLING; r < ANA_AREAS; r++)
        if (tally[r] > tally[best]) best = (ana_area_t)r;
    return best;
}

/* One snapshot through the state machine. score < 0: no score (bin learning). */
static void step(ana_t *a, ana_area_t area, double score, int pid, const char *why,
                 unsigned bin, uint64_t wall_ns)
{
    double snap_s = ANA_SNAP_MS / 1000.0;
    switch (a->state) {
    case ANA_NORMAL:
        if (area == AREA_NONE) return;
        a->state = ANA_SUSPECT;
        a->run = 0;
        memset(a->tally, 0, sizeof a->tally);
        a->peak = 0.0;
        a->peak_pid = -1;
        a->peak_detail[0] = '\0';
        /* fall through - this snapshot is the first of the run */
    case ANA_SUSPECT:
        if (area == AREA_NONE) {
            if (score >= 0.0) a->state = ANA_NORMAL;   /* a calm score ends a suspicion */
            return;
        }
        a->run++;
        a->tally[area]++;
        if (score > a->peak) a->peak = score;
        if (pid >= 0) {
            a->peak_pid = pid;
            snprintf(a->peak_detail, sizeof a->peak_detail, "%s", why);
        }
        if (a->run < ANA_DWELL_ON) return;
        a->state = ANA_ALERT;
        a->alert_area = argmax(a->tally);
        a->alert_snaps = 0;
        a->calm = 0;
        emit(a, ANA_EV_ALERT, a->alert_area, a->alert_area == AREA_SENSOR ? a->peak_pid : -1,
             a->peak, bin, wall_ns, a->run * snap_s,
             a->alert_area == AREA_SENSOR ? a->peak_detail : "residual");
        return;
    case ANA_ALERT:
        a->alert_snaps++;
        if (score > a->peak) a->peak = score;
        if (area == AREA_NONE && score >= 0.0 && score < ANA_T_LO) a->calm++;
        else if (area != AREA_NONE || score >= ANA_T_LO) a->calm = 0;
        if (a->calm < ANA_DWELL_OFF) return;
        a->state = ANA_NORMAL;
        emit(a, ANA_EV_CLEAR, a->alert_area, -1, a->peak, bin, wall_ns,
             a->alert_snaps * snap_s, "calm");
        return;
    }
}

static void snapshot(ana_t *a, uint64_t now, uint64_t wall_ns)
{
    if (!fresh(a, PID_RPM, now) || !fresh(a, PID_LOAD, now) || !fresh(a, PID_COOLANT, now)) {
        a->skipped++;
        return;
    }
    a->snapshots++;
    unsigned bin = ana_bin(a->latest[PID_RPM].v, a->latest[PID_LOAD].v,
                           a->latest[PID_COOLANT].v);
    if (!a->soak_checked) cold_soak(a, now, wall_ns, bin);

    double x[ANA_GROUPS][ANA_MAX_DIM], fl[ANA_GROUPS][ANA_MAX_DIM], score[ANA_GROUPS];
    bool valid[ANA_GROUPS];
    for (unsigned g = 0; g < ANA_GROUPS; g++) {
        valid[g] = a->k[g] > 0;
        score[g] = -1.0;
        for (unsigned i = 0; i < a->k[g] && valid[g]; i++) {
            uint8_t pid = a->feat[g][i];
            valid[g] = fresh(a, pid, now) && !pinned(pid, a->latest[pid].v);
            x[g][i] = a->latest[pid].v;
            fl[g][i] = floor_of(pid);
        }
        const ana_stats_t *s = &a->stats[bin][g];
        if (valid[g] && s->n >= ANA_BIN_MIN) {
            double d2 = ana_mahalanobis2(s, a->k[g], x[g], fl[g]);
            if (d2 >= 0.0) score[g] = d2 / a->k[g];
        }
    }

    const char *why = "";
    int pid = sensor_rule(a, now, &why);
    ana_area_t area = AREA_NONE;
    double top = score[ANA_G_COOL] > score[ANA_G_AIRFUEL] ? score[ANA_G_COOL]
                                                         : score[ANA_G_AIRFUEL];
    if (score[ANA_G_ALL] > top) top = score[ANA_G_ALL];
    if (pid >= 0) {
        area = AREA_SENSOR;
        top = ANA_SENSOR_SCORE;
    } else if (score[ANA_G_COOL] > ANA_T_HI || score[ANA_G_AIRFUEL] > ANA_T_HI) {
        area = score[ANA_G_COOL] >= score[ANA_G_AIRFUEL] ? AREA_COOLING : AREA_AIRFUEL;
    } else if (score[ANA_G_ALL] > ANA_T_HI) {
        area = AREA_UNKNOWN;
    }
    if (top >= 0.0) a->scored++;
    for (unsigned g = 0; g < ANA_GROUPS; g++) {
        if (score[g] < 0.0) continue;
        if (a->drive_wall_ns == 0) a->drive_wall_ns = wall_ns;
        a->drive_sum[g] += score[g];
        a->drive_n[g]++;
    }
    step(a, area, top, pid, why, bin, wall_ns);

    /* Learn only what is normal while nothing is open: a fault is never learned. */
    if (a->state != ANA_NORMAL || area != AREA_NONE) return;
    for (unsigned g = 0; g < ANA_GROUPS; g++) {
        if (!valid[g]) continue;
        ana_stats_add(&a->stats[bin][g], x[g], a->k[g]);
        if (g == ANA_G_ALL && a->stats[bin][g].n == ANA_BIN_MIN) {
            a->bins_ready++;
            char d[32];
            snprintf(d, sizeof d, "ready=%llu", (unsigned long long)a->bins_ready);
            emit(a, ANA_EV_BIN_READY, AREA_NONE, -1, 0.0, bin, wall_ns, 0.0, d);
        }
    }
    a->learned++;
}

void ana_end_drive(ana_t *a)
{
    static const ana_area_t area_of[ANA_GROUPS] = { AREA_COOLING, AREA_AIRFUEL, AREA_UNKNOWN };
    bool trusted = !a->drive_untrusted && a->drive_wall_ns != 0;
    for (unsigned g = 0; g < ANA_GROUPS && trusted; g++) {
        if (a->drive_n[g] < ANA_TREND_SNAPS) continue;
        double mean = a->drive_sum[g] / a->drive_n[g];
        trend_push(&a->trend[g], (double)a->drive_wall_ns / 86400e9, mean);
        if (a->trend[g].n < TREND_MIN_DRIVES) continue;
        double slope = trend_slope(&a->trend[g]);
        if (isnan(slope)) continue;
        char d[32];
        snprintf(d, sizeof d, "drives=%u", a->trend[g].n);
        emit(a, ANA_EV_TREND, area_of[g], -1, slope, 0, a->drive_wall_ns, mean, d);
    }
    memset(a->drive_sum, 0, sizeof a->drive_sum);
    memset(a->drive_n, 0, sizeof a->drive_n);
    a->drive_wall_ns = 0;
    a->drive_untrusted = false;
}

void ana_wall_untrusted(ana_t *a) { a->drive_untrusted = true; }

void ana_sample(ana_t *a, uint32_t boot_id, uint64_t mono_ns, uint64_t wall_ns, uint8_t pid,
                float value)
{
    if (!a->have_boot || boot_id != a->boot_id) {
        if (a->have_boot) ana_end_drive(a);   /* under the old boot_id: the trend is its */
        /* A new drive: monotonic time starts over, and nothing current carries across. */
        a->have_boot = true;
        a->boot_id = boot_id;
        memset(a->latest, 0, sizeof a->latest);
        memset(a->absent, 0, sizeof a->absent);
        a->first_ns = mono_ns;
        a->next_snap_ns = mono_ns + (uint64_t)ANA_SNAP_MS * 1000000u;
        a->soak_checked = false;
    }
    if (isnan(value)) return;
    a->latest[pid].seen = true;
    a->latest[pid].v = value;
    a->latest[pid].at_ns = mono_ns;

    if (mono_ns < a->next_snap_ns) return;
    a->next_snap_ns = mono_ns + (uint64_t)ANA_SNAP_MS * 1000000u;
    if (!a->fixed) {
        if (!a->supported_known && mono_ns - a->first_ns < (uint64_t)ANA_LEARN_SET_MS * 1000000u)
            return;
        fix_features(a, wall_ns);
    }
    snapshot(a, mono_ns, wall_ns);
}
