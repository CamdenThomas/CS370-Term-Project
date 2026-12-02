#include "supervisor/sup.h"

#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void sup_policy_init(sup_policy_t *p, int64_t min_ms)
{
    memset(p, 0, sizeof *p);
    p->min_ms = min_ms > 0 ? min_ms : SUP_BACKOFF_MIN_MS;
}

int64_t sup_on_exit(sup_policy_t *p, int64_t now_ms, int64_t up_ms, bool *storm)
{
    *storm = false;
    if (up_ms >= SUP_STABLE_MS) p->streak = 0;

    /* Keep the latest SUP_STORM_EXITS exit times, oldest first. */
    if (p->n_exits == SUP_STORM_EXITS) {
        memmove(p->exits, p->exits + 1, (SUP_STORM_EXITS - 1) * sizeof p->exits[0]);
        p->n_exits--;
    }
    p->exits[p->n_exits++] = now_ms;

    if (p->n_exits == SUP_STORM_EXITS && now_ms - p->exits[0] <= SUP_STORM_WINDOW_MS) {
        *storm = true;
        p->n_exits = 0;
        return SUP_FAILED_RETRY_MS;
    }

    /* min, 2 min, 4 min, ... capped; the shift stops growing once past the cap. */
    int64_t delay = p->min_ms;
    for (unsigned i = 0; i < p->streak && delay < SUP_BACKOFF_MAX_MS; i++) delay *= 2;
    if (delay > SUP_BACKOFF_MAX_MS) delay = SUP_BACKOFF_MAX_MS;
    p->streak++;
    return delay;
}

int sup_parse_stat(const char *text, sup_stat_t *out)
{
    const char *p = strrchr(text, ')');
    if (p == NULL) return -1;
    p++;
    /* After the name: state is field 3; utime 14, stime 15, rss 24 (proc(5)). */
    uint64_t want[3] = { 0, 0, 0 };
    static const int at[3] = { 14, 15, 24 };
    int field = 3, got = 0;
    while (got < 3) {
        while (*p == ' ') p++;
        if (*p == '\0') return -1;
        if (field == at[got]) {
            char *end;
            errno = 0;
            unsigned long long v = strtoull(p, &end, 10);
            if (errno != 0 || end == p || (*end != ' ' && *end != '\0' && *end != '\n'))
                return -1;
            want[got++] = v;
            p = end;
        } else {
            while (*p != ' ' && *p != '\0') p++;
        }
        field++;
    }
    out->utime_ticks = want[0];
    out->stime_ticks = want[1];
    out->rss_pages = want[2];
    return 0;
}

sup_box_t sup_box_state(const sup_box_in_t *in)
{
    if (!in->children_ok || in->backlog) return BOX_DEGRADED;
    if (in->sampled_recently) return BOX_RUNNING;
    return in->sampled_ever ? BOX_WAITING : BOX_BOOTING;
}

const char *sup_box_name(sup_box_t b)
{
    switch (b) {
    case BOX_BOOTING:  return "booting";
    case BOX_WAITING:  return "waiting";
    case BOX_RUNNING:  return "running";
    case BOX_DEGRADED: return "degraded";
    }
    return "?";
}

unsigned sup_light(sup_box_t b, int64_t t_ms)
{
    const unsigned yellow = SUP_LIGHT_RED | SUP_LIGHT_GREEN;
    int64_t t = t_ms < 0 ? 0 : t_ms;
    switch (b) {
    case BOX_BOOTING:  return yellow;
    case BOX_WAITING:  return t % 2000 < 200 ? yellow : 0u;
    case BOX_RUNNING:  return t % 1000 < 200 ? SUP_LIGHT_GREEN : 0u;
    case BOX_DEGRADED: return t % 250 < 125 ? SUP_LIGHT_RED : 0u;
    }
    return 0u;
}

const char *sup_light_name(sup_box_t b)
{
    switch (b) {
    case BOX_BOOTING:  return "yellow_steady";
    case BOX_WAITING:  return "yellow_blink";
    case BOX_RUNNING:  return "green_pulse";
    case BOX_DEGRADED: return "red_blink";
    }
    return "?";
}

typedef struct {
    char  *buf;
    size_t cap, len;
    bool   over;
} reply_t;

static void put(reply_t *r, const char *fmt, ...) __attribute__((format(printf, 2, 3)));

static void put(reply_t *r, const char *fmt, ...)
{
    if (r->over) return;
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(r->buf + r->len, r->cap - r->len, fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= r->cap - r->len) {
        r->over = true;
        return;
    }
    r->len += (size_t)n;
}

static void put_status(reply_t *r, const sup_status_t *st)
{
    for (size_t i = 0; i < st->nproc && i < SUP_MAX_PROCS; i++) {
        const sup_proc_t *p = &st->proc[i];
        if (p->have_stat)
            put(r, "proc name=\"%s\" state=\"%s\" pid=%d uptime_s=%lld restarts=%u rss_kb=%llu "
                   "cpu_pct=%.1f src=\"%s\"\n", p->name, p->state, p->pid,
                (long long)p->uptime_s, p->restarts, (unsigned long long)p->rss_kb,
                p->cpu_pct, st->src);
        else
            put(r, "proc name=\"%s\" state=\"%s\" pid=null uptime_s=null restarts=%u "
                   "rss_kb=null cpu_pct=null src=\"%s\"\n", p->name, p->state, p->restarts,
                st->src);
    }
    put(r, "ring name=\"obd\" depth=%zu capacity=%zu src=\"%s\"\n", st->ring_depth,
        st->ring_capacity, st->src);
    put(r, "box state=\"%s\" light=\"%s\" dongle=\"%s\" time_trusted=%d src=\"%s\"\n",
        sup_box_name(st->box), st->light_fitted ? sup_light_name(st->box) : "none",
        st->dongle_up ? "up" : "quiet", st->time_trusted ? 1 : 0, st->src);
    put(r, "srcmix live=%llu replay=%llu synth=%llu src=\"%s\"\n",
        strcmp(st->src, "live") == 0 ? (unsigned long long)st->samples : 0ull,
        strcmp(st->src, "replay") == 0 ? (unsigned long long)st->samples : 0ull,
        strcmp(st->src, "synth") == 0 ? (unsigned long long)st->samples : 0ull, st->src);
    put(r, "ok\n");
}

size_t sup_ctl_reply(const char *request, const sup_status_t *st, char *out, size_t cap)
{
    reply_t r = { out, cap, 0, cap == 0 };
    const char *p = request + strspn(request, " \t");
    size_t n = strspn(p, "abcdefghijklmnopqrstuvwxyz_");
    bool alone = p[n] == '\0' || p[n] == ' ' || p[n] == '\t';
    char verb[16] = "";
    if (n > 0 && n < sizeof verb && alone) {
        memcpy(verb, p, n);
        verb[n] = '\0';
    }

    if (strcmp(verb, "status") == 0)
        put_status(&r, st);
    else if (strcmp(verb, "verdicts") == 0 || strcmp(verb, "faults") == 0 ||
             strcmp(verb, "series") == 0 || strcmp(verb, "baseline") == 0)
        put(&r, "err unavailable %s is read from the log by statusd (docs/API.md 5)\n", verb);
    else
        put(&r, "err unknown_verb no such verb\n");
    return r.over ? 0 : r.len;
}
