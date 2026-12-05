/* storaged as a process, against the real rings: samples pushed while storaged is
 * kill -9'd mid-stream and restarted must all reach the log exactly once (D-025, D-039),
 * and a SIGTERM must end the log cleanly. Mechanism D and E's promise, end to end. An
 * event sent while storaged is down must reach the log after it restarts, with its label
 * (D-042). */
#include "check.h"
#include "common/clock.h"
#include "common/events.h"
#include "common/log.h"
#include "ipc/ring.h"
#include "ipc/uds.h"
#include "store/wal.h"

#include <dirent.h>
#include <stdbool.h>
#include <fcntl.h>
#include <libgen.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define TOTAL   1000u
#define KILL_AT 300u

static char g_bin[512];
static char g_events[EV_PATH_MAX];

static pid_t start_storaged(const char *dir)
{
    pid_t pid = fork();
    if (pid == 0) {
        int null = open("/dev/null", O_WRONLY);
        if (null >= 0) { (void)dup2(null, STDOUT_FILENO); (void)close(null); }
        execl(g_bin, "storaged", "--dir", dir, "--src", "synth", "--events", g_events,
              (char *)NULL);
        _exit(127);
    }
    return pid;
}

/* The event records in a segment with this code: how many, and whether all were synth. */
static unsigned count_events(const uint8_t *buf, size_t len, uint16_t code, bool *all_synth)
{
    unsigned n = 0;
    *all_synth = true;
    size_t off = 0;
    rec_hdr_t h;
    const uint8_t *body;
    size_t size;
    while (off < len && rec_decode(buf + off, len - off, &h, &body, &size) == REC_OK) {
        if (h.kind == REC_EVENT && (uint16_t)(body[0] | body[1] << 8) == code) {
            n++;
            if (h.src != SRC_SYNTH) *all_synth = false;
        }
        off += size;
    }
    return n;
}

static void sleep_ms(long ms)
{
    struct timespec t = { ms / 1000, (ms % 1000) * 1000000L };
    (void)nanosleep(&t, NULL);
}

static int wait_drained(ring_t *r)
{
    for (int i = 0; i < 1000; i++) {   /* up to 10 s */
        if (ring_depth(r) == 0) return 0;
        sleep_ms(10);
    }
    return -1;
}

static void push(ring_t *r, uint32_t i)
{
    ring_slot_t s;
    memset(&s, 0, sizeof s);
    s.mode = 0x01; s.pid = 0x0C; s.len = 2;
    s.src = SRC_SYNTH;   /* test data is synthesized; label it (CLAUDE.md §2.7) */
    s.mono_ns = mono_ns();
    s.value = (float)i;
    memcpy(s.data, &i, 2);
    while (!ring_push(r, &s)) sleep_ms(1);
}

static void remove_dir(const char *dir)
{
    DIR *d = opendir(dir);
    if (d == NULL) return;
    struct dirent *e;
    char path[512];
    while ((e = readdir(d)) != NULL) {
        if (e->d_name[0] == '.') continue;
        snprintf(path, sizeof path, "%s/%s", dir, e->d_name);
        (void)unlink(path);
    }
    (void)closedir(d);
    (void)rmdir(dir);
}

/* storaged with extra arguments (up to four), its standard output to out. */
static pid_t start_storaged_with(const char *dir, const char *out, const char *a1,
                                 const char *a2, const char *a3, const char *a4)
{
    pid_t pid = fork();
    if (pid == 0) {
        int fd = open(out, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd >= 0) { (void)dup2(fd, STDOUT_FILENO); (void)dup2(fd, STDERR_FILENO);
                       (void)close(fd); }
        execl(g_bin, "storaged", "--dir", dir, "--src", "synth", "--events", g_events,
              a1, a2, a3, a4, (char *)NULL);
        _exit(127);
    }
    return pid;
}

static int exit_status(pid_t pid)
{
    int st = 0;
    if (waitpid(pid, &st, 0) != pid || !WIFEXITED(st)) return -1;
    return WEXITSTATUS(st);
}

/* expbatch (#165): out-of-range batch settings are refused before anything is opened, and
 * a per-record run logs a store_stats line at its clean stop that says so. */
static void test_batch_options(ring_t *obd, const char *dir)
{
    char out[512];
    snprintf(out, sizeof out, "%s/storaged.out", dir);
    CHECK(exit_status(start_storaged_with(dir, out, "--commit-ms", "0", NULL, NULL)) == 1,
          "--commit-ms 0 is refused");
    CHECK(exit_status(start_storaged_with(dir, out, "--batch-samples", "513", NULL,
                                          NULL)) == 1, "--batch-samples 513 is refused");
    CHECK(exit_status(start_storaged_with(dir, out, "--commit-ms", "5x", NULL, NULL)) == 1,
          "a number with junk is refused");
    CHECK(exit_status(start_storaged_with(dir, out, "--commit-ms", "+50", NULL, NULL)) == 1,
          "a sign is refused: digits only");

    pid_t pid = start_storaged_with(dir, out, "--commit-ms", "50", "--batch-samples", "1");
    CHECK(pid > 0, "start storaged per record");
    for (uint32_t i = 0; i < 20; i++) { push(obd, i); sleep_ms(5); }
    CHECK(wait_drained(obd) == 0, "drained per record");
    CHECK(kill(pid, SIGTERM) == 0, "SIGTERM");
    CHECK(exit_status(pid) == 0, "clean stop");

    FILE *f = fopen(out, "r");
    CHECK(f != NULL, "its output");
    if (f == NULL) return;
    char line[1024];
    bool start = false, stats = false;
    while (fgets(line, sizeof line, f) != NULL) {
        if (strstr(line, "start format=CWR1") && strstr(line, "commit_ms=50 batch_samples=1"))
            start = true;
        const char *p = strstr(line, "store_stats commits=");
        unsigned commits = 0;
        if (p != NULL && sscanf(p, "store_stats commits=%u", &commits) == 1 &&
            commits >= 20 && strstr(line, "batch_samples=1") && strstr(line, "lag_ms_p99="))
            stats = true;
    }
    (void)fclose(f);
    CHECK(start, "the start line names the batch policy");
    CHECK(stats, "the stop's store_stats line counts a commit per sample");
    (void)unlink(out);
}

/* The flags of every record in a log directory's first segment: whether any had
 * WALL_UNTRUSTED, whether all did, and how many records there were. */
static unsigned segment_flags(const char *logdir, bool *any, bool *all)
{
    char path[600];
    snprintf(path, sizeof path, "%s/log-%016x.cwr", logdir, 0u);
    *any = false;
    *all = true;
    FILE *f = fopen(path, "rb");
    if (f == NULL) return 0;
    static uint8_t buf[1u << 20];
    size_t len = fread(buf, 1, sizeof buf, f);
    (void)fclose(f);
    unsigned n = 0;
    size_t off = 0;
    rec_hdr_t h;
    const uint8_t *body;
    size_t size;
    while (off < len && rec_decode(buf + off, len - off, &h, &body, &size) == REC_OK) {
        bool u = (h.flags & REC_FLAG_WALL_UNTRUSTED) != 0;
        *any |= u;
        *all &= u;
        n++;
        off += size;
    }
    return n;
}

/* D-030: every record of a boot whose clock scripts/clock_boot.sh did not trust carries
 * WALL_UNTRUSTED; with trusted=1, none does. No state file is not trusted. */
static void test_clock_flag(ring_t *obd, const char *dir)
{
    static const struct { const char *state; bool untrusted; } runs[] = {
        { "trusted=1 source=rtc time=2026-12-05T15:00:00Z\n", false },
        { "trusted=0 reason=rtc_unreadable\n", true },
        { NULL, true },
    };
    for (unsigned r = 0; r < 3; r++) {
        char logdir[300], state[300], out[300];
        snprintf(logdir, sizeof logdir, "%s/clock%u", dir, r);
        snprintf(state, sizeof state, "%s/clock%u.state", dir, r);
        snprintf(out, sizeof out, "%s/clock%u.out", dir, r);
        CHECK(mkdir(logdir, 0755) == 0, "a log directory per run");
        if (runs[r].state != NULL) {
            FILE *f = fopen(state, "w");
            CHECK(f != NULL && fputs(runs[r].state, f) >= 0 && fclose(f) == 0,
                  "write the clock state");
        }
        pid_t pid = start_storaged_with(logdir, out, "--clock-state", state, NULL, NULL);
        CHECK(pid > 0, "start storaged with a clock state");
        for (uint32_t i = 0; i < 10; i++) push(obd, i);
        CHECK(wait_drained(obd) == 0, "drained");
        CHECK(kill(pid, SIGTERM) == 0 && exit_status(pid) == 0, "clean stop");
        bool any, all;
        unsigned n = segment_flags(logdir, &any, &all);
        CHECK(n > 10, "the samples and storaged's own records");
        if (runs[r].untrusted)
            CHECK(all, "an untrusted clock: every record says so");
        else
            CHECK(!any, "a trusted clock: no record says otherwise");
        (void)unlink(state);
        (void)unlink(out);
        remove_dir(logdir);
    }
}

int main(int argc, char **argv)
{
    (void)argc;
    log_init("test_storaged", LOG_FATAL);
    char self[512];
    snprintf(self, sizeof self, "%s", argv[0]);
    snprintf(g_bin, sizeof g_bin, "%s/storaged", dirname(self));

    char dir[256];
    const char *base = getenv("TMPDIR");
    snprintf(dir, sizeof dir, "%s/carwatch-storaged.XXXXXX", base != NULL ? base : "/tmp");
    if (mkdtemp(dir) == NULL) { perror("mkdtemp"); return 2; }
    if (snprintf(g_events, sizeof g_events, "%s/events.sock", dir) >= (int)sizeof g_events) {
        fprintf(stderr, "  TMPDIR too long for a socket path\n");
        return 2;
    }
    ev_sender_t ev;
    ev_sender_init(&ev, g_events);

    ring_t *obd = ring_create(RING_NAME_OBD);
    CHECK(obd != NULL, "create the ring");
    if (obd == NULL) return 1;

    pid_t pid = start_storaged(dir);
    CHECK(pid > 0, "start storaged");

    for (uint32_t i = 0; i < TOTAL; i++) {
        push(obd, i);
        if (i == KILL_AT) {
            /* Mid-stream, with a batch likely open: the supervisor's view of a crash. */
            CHECK(kill(pid, SIGKILL) == 0, "kill -9 storaged");
            int st;
            CHECK(waitpid(pid, &st, 0) == pid && WIFSIGNALED(st), "storaged died");
            /* obdd's view: an event while storaged is down is queued, not lost. */
            ev_send(&ev, EV_OBD_MULTI_ECU, SRC_SYNTH, "pid=05 n_ecu=2");
            CHECK(ev.n == 1, "the event is queued while storaged is down");
            pid = start_storaged(dir);
            CHECK(pid > 0, "restart storaged");
        }
        if (i % 4 == 0) sleep_ms(1);
    }

    for (int i = 0; i < 500 && ev_flush(&ev) > 0; i++) sleep_ms(10);
    CHECK(ev.n == 0 && ev.dropped == 0, "the queued event reached the restarted storaged");
    CHECK(wait_drained(obd) == 0, "storaged drained the ring");
    CHECK(kill(pid, SIGTERM) == 0, "SIGTERM storaged");
    int st = 0;
    CHECK(waitpid(pid, &st, 0) == pid && WIFEXITED(st) && WEXITSTATUS(st) == 0,
          "storaged stopped cleanly with status 0");

    /* Read the only segment back and count. */
    char path[512];
    snprintf(path, sizeof path, "%s/log-%016x.cwr", dir, 0u);
    FILE *f = fopen(path, "rb");
    CHECK(f != NULL, "segment exists");
    if (f != NULL) {
        uint8_t *buf = malloc(1u << 22);
        size_t len = buf != NULL ? fread(buf, 1, 1u << 22, f) : 0;
        (void)fclose(f);
        wal_scan_t sc;
        wal_scan(buf, len, &sc);
        CHECK(sc.committed_len == len, "the whole log is committed");
        CHECK(sc.ended_clean, "the log ends with a shutdown record");
        if (sc.samples_committed != TOTAL)
            fprintf(stderr, "  samples in log: %u, pushed: %u\n", sc.samples_committed, TOTAL);
        CHECK(sc.samples_committed == TOTAL, "every sample once: none lost, none twice");
        bool all_synth = false;
        unsigned n_ev = count_events(buf, len, EV_OBD_MULTI_ECU, &all_synth);
        if (n_ev != 1) fprintf(stderr, "  multi_ecu events in log: %u, sent: 1\n", n_ev);
        CHECK(n_ev == 1, "the event sent while storaged was down is in the log once");
        CHECK(all_synth, "the event keeps its sender's label");
        CHECK(count_events(buf, len, EV_STORE_STATS, &all_synth) >= 1,
              "the clean stop's store_stats is in the log, not only in the journal");
        free(buf);
    }

    test_batch_options(obd, dir);
    test_clock_flag(obd, dir);

    ev_sender_close(&ev);
    CHECK(ring_overruns(obd) == 0 && ring_rejected(obd) == 0, "no refusals");
    ring_detach(obd);
    (void)ring_destroy(RING_NAME_OBD);
    remove_dir(dir);
    return failures == 0 ? 0 : 1;
}
