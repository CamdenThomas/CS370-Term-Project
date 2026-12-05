/* analyzed — the intelligence. All of it ours (handout §3.3; CLAUDE.md §2.2): statistics we
 * wrote, over our own data, with no trained model of any kind (decided 2026-10-28).
 *
 * It reads committed records from storaged's log as they land (src/analysis/logread.c;
 * never the ring, D-031), keeps only those labeled --src, so a replayed or synthetic drive
 * never enters a live car's baseline (CLAUDE.md §2.7), and runs them through the detector
 * (src/analysis/detect.c: bins, Welford baselines, Mahalanobis residuals, the fault-area
 * rule, a state machine with hysteresis and dwell). Verdicts go to storaged as events
 * (D-042), labeled like the data they judge.
 *
 * At start it rebuilds everything from the whole log instead of loading a checkpoint:
 * what it knows is exactly what the log holds, so a crash, a kill -9 or a power cut loses
 * nothing it learned (Camden, 2026-12-02, in place of D-025's A/B checkpoints; about 4 MB
 * per running hour reads back in seconds). Verdicts met while catching up were sent when
 * they first happened, so they are logged, not sent twice.
 *
 *   analyzed [--dir DIR] [--events PATH] [--src live|replay|synth] [--once]
 *
 * --once reads the log to its end, prints every verdict and a summary, and exits: a
 * finished log (the soak's) scored offline. Exit codes: 0 after SIGTERM, SIGINT or --once,
 * 1 if it cannot start, 2 on bad arguments.
 */
#include "analysis/detect.h"
#include "analysis/logread.h"
#include "common/clock.h"
#include "common/events.h"
#include "common/log.h"
#include "ipc/uds.h"

#include <errno.h>
#include <inttypes.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define POLL_MS       500
#define RETRY_MS      5000
#define HEARTBEAT_MS  (3600 * 1000)

static volatile sig_atomic_t g_stop;
static void on_signal(int sig) { (void)sig; g_stop = 1; }

typedef struct {
    ana_t       ana;
    ev_sender_t ev;
    uint8_t     src;
    bool        live;          /* caught up and not --once: verdicts are sent */
    uint64_t    alerts, clears, ignored;
    /* A drive's trend is met when the next boot's first sample is, which at key-on is
     * while catching up: the drive's own analyzed died at key-off before it could send
     * it. The newest drive's trend events wait here until caught up, and are sent then
     * unless the log already holds one for that boot (an analyzed restarted mid-drive). */
    ana_event_t pending[ANA_GROUPS];
    unsigned    n_pending;
    bool        trend_logged;
    uint32_t    trend_logged_boot;  /* boot= of the newest trend event in the log */
} analyzed_t;

static void sleep_ms(long ms)
{
    struct timespec t = { ms / 1000, (ms % 1000) * 1000000L };
    (void)nanosleep(&t, NULL);
}

static uint16_t code_of(ana_ev_kind_t k)
{
    switch (k) {
    case ANA_EV_ALERT:     return EV_ANA_ALERT;
    case ANA_EV_CLEAR:     return EV_ANA_CLEAR;
    case ANA_EV_COLDSOAK:  return EV_ANA_COLDSOAK;
    case ANA_EV_BIN_READY: return EV_ANA_BIN_READY;
    case ANA_EV_FEATURES:  return EV_ANA_FEATURES;
    case ANA_EV_TREND:     return EV_ANA_TREND;
    }
    return 0;
}

static const char *kind_name(ana_ev_kind_t k)
{
    switch (k) {
    case ANA_EV_ALERT:     return "alert";
    case ANA_EV_CLEAR:     return "clear";
    case ANA_EV_COLDSOAK:  return "coldsoak";
    case ANA_EV_BIN_READY: return "bin_ready";
    case ANA_EV_FEATURES:  return "features";
    case ANA_EV_TREND:     return "trend";
    }
    return "?";
}

static void verdict_text(const ana_event_t *e, char *text, size_t size)
{
    char bin[16], pid[12] = "-";
    ana_bin_name(e->bin, bin, sizeof bin);
    if (e->pid >= 0) snprintf(pid, sizeof pid, "%02X", (unsigned)e->pid & 0xFFu);
    if (e->kind == ANA_EV_FEATURES)
        snprintf(text, size, "%s", e->detail);
    else if (e->kind == ANA_EV_BIN_READY)
        snprintf(text, size, "bin=%s %s", bin, e->detail);
    else if (e->kind == ANA_EV_TREND)
        snprintf(text, size, "area=%s slope_per_day=%.4f mean=%.3f %s boot=%" PRIu32
                 " wall_s=%" PRIu64, ana_area_name(e->area), e->score, e->secs, e->detail,
                 e->boot_id, e->wall_ns / 1000000000u);
    else
        snprintf(text, size, "area=%s pid=%s score=%.1f bin=%s secs=%.1f why=%s "
                 "boot=%" PRIu32 " wall_s=%" PRIu64, ana_area_name(e->area), pid, e->score,
                 bin, e->secs, e->detail, e->boot_id, e->wall_ns / 1000000000u);
}

static void on_verdict(void *ctx, const ana_event_t *e)
{
    analyzed_t *a = ctx;
    if (e->kind == ANA_EV_ALERT) a->alerts++;
    if (e->kind == ANA_EV_CLEAR) a->clears++;
    if (e->kind == ANA_EV_TREND && !a->live) {
        if (a->n_pending > 0 && a->pending[0].boot_id != e->boot_id) a->n_pending = 0;
        if (a->n_pending < ANA_GROUPS) a->pending[a->n_pending++] = *e;
    }

    char text[EV_TEXT_MAX];
    verdict_text(e, text, sizeof text);
    if (a->live) ev_send(&a->ev, code_of(e->kind), a->src, "%s", text);
    else LOG_I("verdict kind=%s %s", kind_name(e->kind), text);
}

/* "key=XX" in an event's text: the hex after it, or -1. */
static int hex_after(const char *text, const char *key)
{
    const char *p = strstr(text, key);
    if (p == NULL) return -1;
    char *end;
    unsigned long v = strtoul(p + strlen(key), &end, 16);
    return end == p + strlen(key) || v > 0xFF ? -1 : (int)v;
}

static void on_record(void *ctx, const rec_hdr_t *h, const uint8_t *body)
{
    analyzed_t *a = ctx;
    if (h->src != a->src) {
        a->ignored++;
        return;
    }
    if (h->kind == REC_SAMPLE) {
        rec_sample_t s;
        memcpy(&s, body, sizeof s);
        if (s.mode == 0x01) {
            ana_sample(&a->ana, h->boot_id, h->mono_ns, h->wall_ns, s.pid, s.value);
            if (h->flags & REC_FLAG_WALL_UNTRUSTED) ana_wall_untrusted(&a->ana);
        }
        return;
    }
    if (h->kind != REC_EVENT) return;
    /* An event body is code, len, then len bytes of text (record.h); rec_decode checked
     * len against body_len. */
    uint16_t code, len;
    memcpy(&code, body, sizeof code);
    memcpy(&len, body + 2, sizeof len);
    char text[REC_EVENT_TEXT_MAX + 1];
    size_t n = len < REC_EVENT_TEXT_MAX ? len : REC_EVENT_TEXT_MAX;
    memcpy(text, body + 4, n);
    text[n] = '\0';
    if (code == EV_ANA_TREND) {
        const char *p = strstr(text, " boot=");
        char *end;
        unsigned long b = p != NULL ? strtoul(p + 6, &end, 10) : 0;
        if (p != NULL && end != p + 6) {
            a->trend_logged = true;
            a->trend_logged_boot = (uint32_t)b;
        }
    } else if (code == EV_OBD_SUPPORTED) {
        const char *p = strstr(text, "pids=");
        if (p != NULL) ana_supported(&a->ana, p + 5);
    } else if (code == EV_OBD_PID_ABSENT || code == EV_OBD_PID_PRESENT) {
        int pid = hex_after(text, "pid=");
        if (pid >= 0) ana_pid_state(&a->ana, (uint8_t)pid, code == EV_OBD_PID_ABSENT);
    }
}

/* Once caught up: the newest drive's trend, unless an earlier analyzed sent it. */
static void send_pending_trends(analyzed_t *a)
{
    if (a->n_pending == 0) return;
    if (a->trend_logged && a->trend_logged_boot == a->pending[0].boot_id) {
        a->n_pending = 0;
        return;
    }
    for (unsigned i = 0; i < a->n_pending; i++) {
        char text[EV_TEXT_MAX];
        verdict_text(&a->pending[i], text, sizeof text);
        ev_send(&a->ev, EV_ANA_TREND, a->src, "%s", text);
    }
    LOG_I("trend_sent_late boot=%" PRIu32 " groups=%u", a->pending[0].boot_id, a->n_pending);
    a->n_pending = 0;
}

static int usage(void)
{
    fprintf(stderr, "usage: analyzed [--dir DIR] [--events PATH] [--src live|replay|synth] "
                    "[--once]\n"
                    "exit status: 0 stopped or --once done, 1 could not start, "
                    "2 bad arguments\n");
    return 2;
}

static void summary(const analyzed_t *a, const logread_t *r, const char *what)
{
    LOG_I("%s records=%" PRIu64 " batches=%" PRIu64 " ignored_other_src=%" PRIu64
          " snapshots=%" PRIu64 " skipped=%" PRIu64 " scored=%" PRIu64 " learned=%" PRIu64
          " bins_ready=%" PRIu64 " alerts=%" PRIu64 " clears=%" PRIu64 " state=%s", what,
          r->records, r->batches, a->ignored, a->ana.snapshots, a->ana.skipped,
          a->ana.scored, a->ana.learned, a->ana.bins_ready, a->alerts, a->clears,
          ana_state_name(a->ana.state));
}

int main(int argc, char **argv)
{
    static analyzed_t a;          /* the detector's baselines are ~180 KB */
    const char *dir = "/var/lib/carwatch/log", *events = EV_SOCK_DEFAULT, *src = "live";
    bool once = false;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--once") == 0) once = true;
        else if (strcmp(argv[i], "--dir") == 0 && i + 1 < argc) dir = argv[++i];
        else if (strcmp(argv[i], "--events") == 0 && i + 1 < argc) events = argv[++i];
        else if (strcmp(argv[i], "--src") == 0 && i + 1 < argc) src = argv[++i];
        else return usage();
    }
    a.src = (uint8_t)log_src_parse(src);
    if (a.src == SRC_INVALID) return usage();

    log_init("analyzed", LOG_INFO);
    log_set_src((data_src_t)a.src);
    LOG_I("start dir=%s src=%s once=%d", dir, src, (int)once);

    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_signal;
    if (sigemptyset(&sa.sa_mask) != 0 || sigaction(SIGTERM, &sa, NULL) != 0 ||
        sigaction(SIGINT, &sa, NULL) != 0) {
        LOG_E("sigaction_failed errno=%d (%s)", errno, strerror(errno));
        return 1;
    }

    logread_t r;
    if (lr_open(&r, dir) != 0) return 1;
    ana_init(&a.ana, on_verdict, &a);
    if (!once) ev_sender_init(&a.ev, events);

    int rc = 0;
    if (once) {
        long n;
        while ((n = lr_poll(&r, on_record, &a)) > 0) {}
        if (n < 0) rc = 1;
        ana_end_drive(&a.ana);   /* the log's last drive is over: its trend counts */
        summary(&a, &r, "done");
        lr_close(&r);
        return rc;
    }

    log_heartbeat(0, 0);
    int64_t next_beat = mono_ms() + HEARTBEAT_MS;
    bool down = false;
    while (!g_stop) {
        long n = lr_poll(&r, on_record, &a);
        if (n < 0) {
            if (!down) LOG_W("log_unreadable dir=%s: retrying every %d s", dir, RETRY_MS / 1000);
            down = true;
            sleep_ms(RETRY_MS);
            continue;
        }
        down = false;
        if (n == 0 && !a.live) {
            a.live = true;    /* caught up: from here a verdict is news */
            summary(&a, &r, "caught_up");
            send_pending_trends(&a);
        }
        (void)ev_flush(&a.ev);
        int64_t now = mono_ms();
        if (now >= next_beat) {
            log_heartbeat(a.ana.snapshots, a.ana.skipped);
            next_beat = now + HEARTBEAT_MS;
        }
        if (n == 0) sleep_ms(POLL_MS);
    }
    summary(&a, &r, "stop");
    ev_sender_close(&a.ev);
    lr_close(&r);
    return rc;
}
