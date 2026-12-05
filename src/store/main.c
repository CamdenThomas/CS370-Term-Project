/* storaged — append-only, crash-consistent log. Mechanism D lives here.
 *
 * Drains obdd's ring (D-031) into the write-ahead log in batches: BEGIN, samples, COMMIT,
 * one fsync, at 64 samples or one second (D-025, D-035) unless --batch-samples or
 * --commit-ms say otherwise (expbatch, #165). A ring slot is released only after the batch
 * holding it is durable, so a kill -9 at any instant loses nothing (D-039).
 *
 * Every other daemon's events arrive on one Unix socket, D-042's, and go into the same
 * batches, ordered with the samples by seq.
 *
 *   storaged [--dir DIR] [--src live|replay|synth] [--events PATH]
 *            [--commit-ms 1..60000] [--batch-samples 1..512] [--clock-state PATH]
 *
 * At start it reads the clock state scripts/clock_boot.sh wrote at boot (default
 * /run/carwatch-clock.state). Unless it says trusted=1, every record of this run carries
 * WALL_UNTRUSTED (D-030, DESIGN.md §6): its wall time may be made up, and analyzed holds
 * such drives out of the cross-drive trends. No file is not trusted, as the supervisor's
 * status says.
 *
 * Every five minutes and at a clean stop it logs a store_stats line: commits, bytes
 * written, and the fsync time and the capture-to-durable lag of every sample since the
 * last such line, as p50, p99 and max (EVALUATION 2 and 6.3).
 *
 * --src labels storaged's own records (boot, shutdown, events); every sample and every
 * received event keeps the label its sender gave it. Without the event socket storaged
 * still records samples: it logs why and runs on. Exit codes: 0 after a clean stop, 1 if
 * it cannot start.
 */
#include "common/clock.h"
#include "common/log.h"
#include "ipc/ring.h"
#include "ipc/uds.h"
#include "store/record.h"
#include "store/wal.h"

#include <errno.h>
#include <inttypes.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define HEARTBEAT_NS (3600ull * 1000000000ull)   /* hourly (handout §3.4) */
/* store_stats more often than the heartbeat: every key-off is a power cut, so a line
 * waiting for the hour or a clean stop would be lost with most drives. */
#define STATS_NS     (300ull * 1000000000ull)
#define IDLE_NS      20000000L                   /* poll the ring every 20 ms when idle */
/* Events per batch. Room for these beside a full batch is in WAL_BUF_BYTES' slack of 32
 * records, so events can never crowd samples out of a batch. A few arrive per drive. */
#define EVENTS_PER_BATCH 16u

static volatile sig_atomic_t g_stop;

/* N in [lo, hi] from a string of decimal digits only, or -1. */
static long parse_range(const char *s, long lo, long hi)
{
    if (*s < '0' || *s > '9') return -1;   /* strtol would take " 50" and "+50" */
    char *end = NULL;
    errno = 0;
    long v = strtol(s, &end, 10);
    if (errno != 0 || end == s || *end != '\0' || v < lo || v > hi) return -1;
    return v;
}

/* One line of what the commits since the last one cost, then a fresh count. */
static void log_store_stats(wal_t *w)
{
    /* To the journal and, as an event, into the log itself: the journal may lose its
     * last minutes at a key-off, and a record in the log is as durable as the samples. */
    const wal_stats_t *st = &w->stats;
    rec_event_t e;
    memset(&e, 0, sizeof e);
    e.code = EV_STORE_STATS;
    int n = snprintf(e.text, sizeof e.text, "commits=%u bytes=%" PRIu64 " samples=%u "
                     "fsync_us_p50=%" PRIu64 " fsync_us_p99=%" PRIu64 " fsync_us_max=%" PRIu64
                     " lag_ms_p50=%" PRIu64 " lag_ms_p99=%" PRIu64 " lag_ms_max=%" PRIu64
                     " commit_ms=%" PRIu64 " batch_samples=%u", st->commits, st->bytes,
                     st->lag_us.n, hist_pct(&st->fsync_us, 50), hist_pct(&st->fsync_us, 99),
                     st->fsync_us.max_us, hist_pct(&st->lag_us, 50) / 1000u,
                     hist_pct(&st->lag_us, 99) / 1000u, st->lag_us.max_us / 1000u,
                     w->batch_ns / 1000000u, w->batch_cap);
    if (n < 0) n = 0;
    e.len = (uint16_t)((size_t)n < sizeof e.text ? (size_t)n : sizeof e.text - 1u);
    LOG_I("store_stats %.*s", (int)e.len, e.text);
    if (wal_add(w, REC_EVENT, w->src, mono_ns(), wall_ns(), &e, (uint16_t)(4u + e.len)) != 0)
        LOG_W("store_stats_not_logged: the journal line above is the only copy");
    wal_stats_reset(w);
}

static void on_signal(int sig) { (void)sig; g_stop = 1; }

typedef struct {
    const char *name;
    ring_t     *ring;
    size_t      taken;      /* slots in the open batch, released after it commits */
    bool        added;      /* the open batch holds a sample from this ring */
    uint64_t    last_seq;   /* ring seq of the newest slot taken */
    bool        skip;       /* D-039: slots up to skip_seq were committed before a restart */
    uint64_t    skip_seq;
} source_t;

/* Records which ring instance this run drains, so the next run can tell a ring that
 * outlived storaged from one made fresh at boot (D-039). "ns=0" names the one ring, as
 * every log so far has (wal_scan). */
static int note_generation(wal_t *w, const ring_t *r)
{
    rec_event_t e;
    memset(&e, 0, sizeof e);
    e.code = WAL_EV_RING_GEN;
    int n = snprintf(e.text, sizeof e.text, "ns=0 gen=%" PRIx64, r->generation);
    e.len = (uint16_t)n;
    return wal_add(w, REC_EVENT, w->src, mono_ns(), wall_ns(), &e,
                   (uint16_t)(4u + e.len));
}

/* Records, inside the batch, the newest ring slot it holds, so a run after a crash between
 * this batch's fsync and the ring release skips exactly what is durable (D-039). */
static int note_ring_seq(wal_t *w, uint64_t seq)
{
    rec_event_t e;
    memset(&e, 0, sizeof e);
    e.code = WAL_EV_RING_SEQ;
    int n = snprintf(e.text, sizeof e.text, "ns=0 seq=%" PRIx64, seq);
    e.len = (uint16_t)n;
    return wal_add(w, REC_EVENT, w->src, mono_ns(), wall_ns(), &e,
                   (uint16_t)(4u + e.len));
}

/* Moves unread slots of the ring into the open batch, up to the batch's sample cap. */
static uint64_t drain(wal_t *w, source_t *s)
{
    uint64_t added = 0;
    ring_slot_t slot;
    while (w->batch_samples < w->batch_cap && ring_peek(s->ring, s->taken, &slot)) {
        s->taken++;
        s->last_seq = slot.seq;
        if (s->skip && slot.seq <= s->skip_seq) continue;   /* durable before a restart */

        rec_sample_t r;
        memset(&r, 0, sizeof r);
        r.mode = slot.mode;
        r.pid = slot.pid;
        r.raw_len = slot.len < REC_RAW_MAX ? slot.len : (uint8_t)REC_RAW_MAX;
        memcpy(r.raw, slot.data, r.raw_len);
        r.value = slot.value;
        uint64_t now_mono = mono_ns(), now_wall = wall_ns();
        uint64_t age = now_mono > slot.mono_ns ? now_mono - slot.mono_ns : 0;
        if (wal_add(w, REC_SAMPLE, slot.src, slot.mono_ns, now_wall - age, &r, sizeof r) != 0) {
            /* Full or invalid: leave the slot for after the commit. */
            s->taken--;
            s->last_seq = slot.seq - 1;
            LOG_W("sample_not_added ring=%s seq=%" PRIu64 " src=%u", s->name, slot.seq,
                  (unsigned)slot.src);
            break;
        }
        added++;
        s->added = true;
    }
    return added;
}

/* Moves waiting events into the open batch, each as an event record with its sender's
 * src, while the batch has room (D-042). An event is read off the socket only when it can
 * be added, so none is taken and then dropped for want of space. */
static uint32_t take_events(wal_t *w, ev_receiver_t *rx, uint32_t *in_batch)
{
    uint32_t added = 0;
    ev_t ev;
    while (*in_batch < EVENTS_PER_BATCH && w->len + 3u * REC_MAX_SIZE <= sizeof w->buf &&
           ev_receive(rx, &ev, 1) == 1) {
        rec_event_t e;
        memset(&e, 0, sizeof e);
        e.code = ev.code;
        e.len = ev.len;
        memcpy(e.text, ev.text, ev.len);
        if (wal_add(w, REC_EVENT, ev.src, mono_ns(), wall_ns(), &e,
                    (uint16_t)(4u + e.len)) != 0) {
            /* Only an invalid record gets here; the sender's journal still has it. */
            LOG_E("event_not_added code=0x%04x src=%u len=%u", (unsigned)ev.code,
                  (unsigned)ev.src, (unsigned)ev.len);
            continue;
        }
        (*in_batch)++;
        added++;
    }
    return added;
}

/* Whether the boot's clock state says trusted=1; line gets its first line, or why not. */
static bool clock_trusted(const char *path, char *line, size_t size)
{
    FILE *f = fopen(path, "re");
    if (f == NULL) {
        snprintf(line, size, "unreadable: %s", strerror(errno));
        return false;
    }
    if (fgets(line, (int)size, f) == NULL) snprintf(line, size, "empty");
    (void)fclose(f);
    line[strcspn(line, "\n")] = '\0';
    return strncmp(line, "trusted=1", 9) == 0 && (line[9] == ' ' || line[9] == '\0');
}

int main(int argc, char **argv)
{
    const char *dir = "/var/lib/carwatch/log";
    const char *events_path = EV_SOCK_DEFAULT;
    uint8_t src = SRC_LIVE;
    const char *clock_state = "/run/carwatch-clock.state";
    long commit_ms = (long)(WAL_BATCH_NS / 1000000u), batch_samples = WAL_BATCH_SAMPLES;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--dir") == 0 && i + 1 < argc) {
            dir = argv[++i];
        } else if (strcmp(argv[i], "--events") == 0 && i + 1 < argc) {
            events_path = argv[++i];
        } else if (strcmp(argv[i], "--clock-state") == 0 && i + 1 < argc) {
            clock_state = argv[++i];
        } else if (strcmp(argv[i], "--src") == 0 && i + 1 < argc &&
                   (src = (uint8_t)log_src_parse(argv[i + 1])) != SRC_INVALID) {
            i++;
        } else if (strcmp(argv[i], "--commit-ms") == 0 && i + 1 < argc &&
                   (commit_ms = parse_range(argv[i + 1], 1, 60000)) > 0) {
            i++;
        } else if (strcmp(argv[i], "--batch-samples") == 0 && i + 1 < argc &&
                   (batch_samples = parse_range(argv[i + 1], 1, WAL_BATCH_MAX)) > 0) {
            i++;
        } else {
            fprintf(stderr, "usage: storaged [--dir DIR] [--src live|replay|synth] "
                            "[--events PATH] [--commit-ms 1..60000] "
                            "[--batch-samples 1..%u] [--clock-state PATH]\n", WAL_BATCH_MAX);
            return 1;
        }
    }

    log_init("storaged", LOG_INFO);
    log_set_src((data_src_t)src);
    LOG_I("start format=CWR1 dir=%s commit_ms=%ld batch_samples=%ld", dir, commit_ms,
          batch_samples);
    char clock_line[64];
    bool trusted = clock_trusted(clock_state, clock_line, sizeof clock_line);
    LOG_I("clock trusted=%d state=%s (%s)", (int)trusted, clock_state, clock_line);

    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_signal;
    if (sigemptyset(&sa.sa_mask) != 0 || sigaction(SIGTERM, &sa, NULL) != 0 ||
        sigaction(SIGINT, &sa, NULL) != 0) {
        LOG_E("sigaction_failed errno=%d (%s)", errno, strerror(errno));
        return 1;
    }

    /* Events are worth less than samples: without the socket, record samples anyway. */
    ev_receiver_t rx;
    if (ev_receiver_open(&rx, events_path) != 0)
        LOG_W("events_disabled path=%s: other daemons' events reach the journal only",
              events_path);

    int rc = 1;
    wal_t *w = NULL;
    source_t obd = { .name = RING_NAME_OBD };

    obd.ring = ring_attach(RING_NAME_OBD);
    if (obd.ring == NULL) goto out;            /* the supervisor makes it; it retries us */

    w = malloc(sizeof *w);
    if (w == NULL) {
        LOG_E("alloc_failed bytes=%zu", sizeof *w);
        goto out;
    }
    if (wal_open(w, dir, src, (uint8_t)(trusted ? 0u : REC_FLAG_WALL_UNTRUSTED)) != 0) goto out;
    if (wal_set_batch(w, (uint64_t)commit_ms * 1000000u, (uint32_t)batch_samples) != 0) {
        LOG_E("bad_batch commit_ms=%ld batch_samples=%ld", commit_ms, batch_samples);
        goto out;
    }

    if (w->recovered.ring_gen == obd.ring->generation && w->recovered.has_ring_seq) {
        obd.skip = true;
        obd.skip_seq = w->recovered.ring_seq;
    }
    if (note_generation(w, obd.ring) != 0 || wal_commit(w) != 0) goto out;
    LOG_I("draining prev_end=%u skip_obd=%d/%" PRIu64, (unsigned)w->prev_end, (int)obd.skip,
          obd.skip_seq);

    uint64_t samples = 0, events = 0;
    uint32_t ev_in_batch = 0;
    uint64_t next_beat = mono_ns(), next_stats = next_beat + STATS_NS;
    while (!g_stop) {
        uint64_t added = drain(w, &obd);
        uint32_t ev_added = take_events(w, &rx, &ev_in_batch);
        events += ev_added;

        if (wal_due(w, mono_ns()) || (obd.taken > 0 && !w->open_batch)) {
            int noted = obd.added ? note_ring_seq(w, obd.last_seq) : 0;
            if (noted != 0 || wal_commit(w) != 0) {
                /* The batch is gone from the log but not from the rings: start again.
                 * Its events are not in a ring: they survive in their senders' journals. */
                if (ev_in_batch > 0) LOG_E("events_lost count=%u", ev_in_batch);
                ev_in_batch = 0;
                obd.taken = 0;
                obd.added = false;
                struct timespec back = { 1, 0 };
                (void)nanosleep(&back, NULL);
                continue;
            }
            ev_in_batch = 0;
            if (obd.taken > 0 && !ring_release(obd.ring, obd.taken))
                LOG_E("ring_release_failed ring=%s n=%zu", obd.name, obd.taken);
            obd.taken = 0;
            obd.added = false;
        }
        samples += added;

        uint64_t now = mono_ns();
        if (now >= next_beat) {
            log_heartbeat(samples, ring_overruns(obd.ring));
            next_beat = now + HEARTBEAT_NS;
        }
        if (now >= next_stats) {
            log_store_stats(w);
            next_stats = now + STATS_NS;
        }
        if (added == 0 && ev_added == 0) {
            struct timespec idle = { 0, IDLE_NS };
            (void)nanosleep(&idle, NULL);
        }
    }

    /* Clean stop: take the last events, make the open batch durable, free its slots, and
     * mark the end. */
    events += take_events(w, &rx, &ev_in_batch);
    if (obd.added && note_ring_seq(w, obd.last_seq) != 0)
        LOG_E("ring_seq_note_failed ring=%s", obd.name);
    if (wal_commit(w) == 0 && obd.taken > 0)
        (void)ring_release(obd.ring, obd.taken);
    log_store_stats(w);   /* before the close, whose commit makes it durable */
    rc = wal_close(w, REC_SHUT_SIGNAL) == 0 ? 0 : 1;
    LOG_I("stop samples=%" PRIu64 " events=%" PRIu64 " events_refused=%" PRIu64 " clean=%d",
          samples, events, rx.refused, rc == 0);

out:
    if (rc != 0) LOG_E("exit status=1");
    ev_receiver_close(&rx);
    free(w);
    ring_detach(obd.ring);
    return rc;
}
