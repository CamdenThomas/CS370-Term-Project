#include "supervisor/sup.h"

#include <errno.h>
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
