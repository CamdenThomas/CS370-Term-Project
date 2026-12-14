/* The log-following source: see include/interface/log_source.h. */
#include "interface/log_source.h"

#include "common/events.h"
#include "common/log.h"
#include "store/record.h"

#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned long long ull;

/* The area names analyzed logs, in the order a trends reply lists them. */
static const char *const k_areas[LOGSRC_AREAS] = { "cooling", "airfuel", "sensor", "unknown" };

/* ------------------------------------------------------------------- faults */

/* The events that are faults, and the rubric's word for each (API.md 4.3). The two with
 * more than one meaning, child_start and box_state, are judged in fault_of. */
static const struct { uint16_t code; const char *name, *kind; } k_faults[] = {
    { EV_SUP_CHILD_EXIT,   "child_exit",   "detection" },
    { EV_SUP_RING_BACKLOG, "ring_backlog", "detection" },
    { EV_OBD_LINK_LOST,    "link_lost",    "detection" },
    { EV_OBD_REPLY_BAD,    "reply_bad",    "detection" },
    { EV_OBD_PID_ABSENT,   "pid_absent",   "detection" },
    { EV_OBD_MIL_ON,       "mil_on",       "detection" },
    { EV_ANA_ALERT,        "alert",        "detection" },
    { EV_ANA_COLDSOAK,     "coldsoak",     "detection" },
    { EV_SUP_CHILD_FAILED, "child_failed", "degradation" },
    { EV_OBD_RECONNECTED,  "reconnected",  "recovery" },
    { EV_OBD_PID_PRESENT,  "pid_present",  "recovery" },
    { EV_ANA_CLEAR,        "clear",        "recovery" },
};
#define NFAULTS (sizeof k_faults / sizeof k_faults[0])

/* The value of key in "key=value key=value" text, copied into out[cap]. */
static bool field(const char *text, const char *key, char *out, size_t cap)
{
    size_t k = strlen(key);

    for (const char *p = text; (p = strstr(p, key)) != NULL; p += k) {
        if ((p == text || p[-1] == ' ') && p[k] == '=') {
            p += k + 1;
            size_t n = strcspn(p, " ");
            if (n >= cap) return false;
            memcpy(out, p, n);
            out[n] = '\0';
            return true;
        }
    }
    return false;
}

static bool field_is(const char *text, const char *key, const char *want)
{
    char v[32];

    return field(text, key, v, sizeof v) && strcmp(v, want) == 0;
}

static const char *sender_name(uint16_t code)
{
    switch (EV_SENDER(code)) {
    case EV_SENDER_SUPERVISOR: return "supervisor";
    case EV_SENDER_OBDD:       return "obdd";
    case EV_SENDER_ANALYZED:   return "analyzed";
    case EV_SENDER_STORAGED:   return "storaged";
    default:                   return "unknown";
    }
}

/* Whether the event is a fault, and if so its code name and kind. */
static bool fault_of(uint16_t code, const char *text, const char **name, const char **kind)
{
    for (size_t i = 0; i < NFAULTS; i++) {
        if (k_faults[i].code != code) continue;
        *name = k_faults[i].name;
        *kind = k_faults[i].kind;
        return true;
    }
    if (code == EV_SUP_CHILD_START) {         /* the first start of a child is no fault */
        char v[16];
        if (!field(text, "start", v, sizeof v) || strtoul(v, NULL, 10) < 2) return false;
        *name = "child_start";
        *kind = "recovery";
        return true;
    }
    if (code == EV_SUP_BOX_STATE) {
        *name = "box_state";
        if (field_is(text, "to", "degraded")) *kind = "degradation";
        else if (field_is(text, "from", "degraded")) *kind = "recovery";
        else return false;
        return true;
    }
    return false;
}

/* A string the reply grammar can carry: printable ASCII, no '"' and no '\' (kv.h). */
static void clean_copy(char *out, size_t cap, const char *text)
{
    size_t i = 0;

    for (; i + 1 < cap && text[i] != '\0'; i++) {
        unsigned char c = (unsigned char)text[i];
        out[i] = (c < 0x20 || c > 0x7E || c == '"' || c == '\\') ? '?' : (char)c;
    }
    out[i] = '\0';
}

static void keep_fault(logsrc_t *l, const rec_hdr_t *h, uint16_t code, const char *text)
{
    const char *name, *kind;

    if (!fault_of(code, text, &name, &kind)) return;
    logsrc_fault_t *f = &l->faults[l->faults_seen % LOGSRC_FAULTS];
    f->t_s = h->wall_ns / 1000000000u;
    f->boot = h->boot_id;
    f->src = h->src;
    f->kind = kind;
    f->source = sender_name(code);
    f->code = name;
    clean_copy(f->detail, sizeof f->detail, text);
    l->faults_seen++;
}

/* ------------------------------------------------------------------- trends */

/* analyzed's text: area= slope_per_day= mean= drives= boot= wall_s= (events.h). A trend
 * that does not parse, or names no known area, is skipped and logged, never guessed. */
static void keep_trend(logsrc_t *l, const rec_hdr_t *h, const char *text)
{
    char area[16], slope[32], mean[32], drives[16], boot[16], wall[24];

    if (!field(text, "area", area, sizeof area) ||
        !field(text, "slope_per_day", slope, sizeof slope) ||
        !field(text, "mean", mean, sizeof mean) ||
        !field(text, "drives", drives, sizeof drives)) {
        LOG_W("trend_unreadable seq=%llu", (ull)h->seq);
        return;
    }
    for (size_t i = 0; i < LOGSRC_AREAS; i++) {
        if (strcmp(area, k_areas[i]) != 0) continue;
        logsrc_trend_t t = { .have = true, .src = h->src };
        t.slope_per_day = strtod(slope, NULL);
        t.mean = strtod(mean, NULL);
        t.drives = (uint32_t)strtoul(drives, NULL, 10);
        t.boot = field(text, "boot", boot, sizeof boot) ? (uint32_t)strtoul(boot, NULL, 10)
                                                        : h->boot_id;
        t.wall_s = field(text, "wall_s", wall, sizeof wall) ? strtoull(wall, NULL, 10)
                                                            : h->wall_ns / 1000000000u;
        if (!isfinite(t.slope_per_day) || !isfinite(t.mean)) {
            LOG_W("trend_not_finite seq=%llu area=%s", (ull)h->seq, area);
            return;
        }
        l->trend[i] = t;     /* the log is in order: the newest overwrites */
        return;
    }
    LOG_W("trend_unknown_area seq=%llu area=%s", (ull)h->seq, area);
}

/* ------------------------------------------------------------------ the log */

static void on_record(void *ctx, const rec_hdr_t *h, const uint8_t *body)
{
    logsrc_t *l = ctx;
    uint16_t code, len;
    char text[REC_EVENT_TEXT_MAX + 1];

    if (h->kind != REC_EVENT) return;
    /* rec_decode checked len against body_len (record.h). */
    memcpy(&code, body, sizeof code);
    memcpy(&len, body + 2, sizeof len);
    size_t n = len < REC_EVENT_TEXT_MAX ? len : REC_EVENT_TEXT_MAX;
    memcpy(text, body + 4, n);
    text[n] = '\0';

    if (code == EV_ANA_TREND) keep_trend(l, h, text);
    else keep_fault(l, h, code, text);
}

int logsrc_open(logsrc_t *l, const char *dir, source_t fallback)
{
    memset(l, 0, sizeof *l);
    l->fallback = fallback;
    return lr_open(&l->r, dir);
}

void logsrc_close(logsrc_t *l)
{
    lr_close(&l->r);
}

long logsrc_poll(logsrc_t *l)
{
    return lr_poll(&l->r, on_record, l);
}

/* ------------------------------------------------------------------ replies */

typedef struct {
    char  *buf;
    size_t cap, len;
    bool   over;
} out_t;

static void outf(out_t *o, const char *fmt, ...) __attribute__((format(printf, 2, 3)));

static void outf(out_t *o, const char *fmt, ...)
{
    if (o->over) return;
    size_t room = o->cap - o->len;
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(o->buf + o->len, room, fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= room) { o->over = true; return; }
    o->len += (size_t)n;
}

static ssize_t finish(const out_t *o)
{
    return o->over ? -1 : (ssize_t)o->len;
}

static ssize_t reply_faults(const logsrc_t *l, char *out, size_t cap)
{
    out_t o = { out, cap, 0, false };
    uint64_t n = l->faults_seen < LOGSRC_FAULTS ? l->faults_seen : LOGSRC_FAULTS;

    for (uint64_t i = l->faults_seen - n; i < l->faults_seen; i++) {   /* oldest first */
        const logsrc_fault_t *f = &l->faults[i % LOGSRC_FAULTS];
        outf(&o, "fault t_s=%llu boot=%u kind=\"%s\" source=\"%s\" code=\"%s\" detail=\"%s\" "
                 "src=\"%s\"\n", (ull)f->t_s, (unsigned)f->boot, f->kind, f->source, f->code,
             f->detail, log_src_name((data_src_t)f->src));
    }
    outf(&o, "ok\n");
    return finish(&o);
}

static ssize_t reply_trends(const logsrc_t *l, char *out, size_t cap)
{
    out_t o = { out, cap, 0, false };

    for (size_t i = 0; i < LOGSRC_AREAS; i++) {
        const logsrc_trend_t *t = &l->trend[i];
        if (!t->have) continue;
        outf(&o, "trend area=\"%s\" slope_per_day=%.4f mean=%.3f drives=%u boot=%u "
                 "wall_s=%llu src=\"%s\"\n", k_areas[i], t->slope_per_day, t->mean,
             (unsigned)t->drives, (unsigned)t->boot, (ull)t->wall_s,
             log_src_name((data_src_t)t->src));
    }
    outf(&o, "ok\n");
    return finish(&o);
}

/* Whether request is the verb, alone or followed by arguments. */
static bool is_verb(const char *request, const char *verb)
{
    size_t n = strlen(verb);

    return strncmp(request, verb, n) == 0 && (request[n] == '\0' || request[n] == ' ');
}

static ssize_t logsrc_query(void *ctx, const char *request, char *out, size_t cap)
{
    logsrc_t *l = ctx;

    if (is_verb(request, "faults")) return reply_faults(l, out, cap);
    if (is_verb(request, "trends")) return reply_trends(l, out, cap);
    return source_query(&l->fallback, request, out, cap);
}

source_t logsrc_source(logsrc_t *l)
{
    return (source_t){ .query = logsrc_query, .ctx = l };
}
