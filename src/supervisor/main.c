/* supervisor — mechanism E.
 *
 * A diagnostic recorder that dies silently has actively harmed its user, who believes
 * it is on duty. Any child may be kill -9'd at any time; the system degrades, logs,
 * and recovers.
 *
 * The supervisor makes obdd's ring (D-039), then starts storaged, obdd, analyzed and
 * statusd as children, in that order, and restarts any that exits after the delay
 * include/supervisor/sup.h decides: backoff while a child keeps dying young, and FAILED,
 * retried every five minutes, after a restart storm. Every start, exit and storm is an
 * event (D-042), so the log itself shows what mechanism E did; so is each process's CPU
 * time and RSS, at start and at every heartbeat (hourly), for the soak's figures.
 *
 * A child starts with nothing of the supervisor's but stdin, stdout and stderr: every
 * other descriptor is closed before exec, its signal mask and handlers are the defaults,
 * and it gets SIGTERM if the supervisor dies (PR_SET_PDEATHSIG), so no restart orphans a
 * descriptor or a process. A physically absent adapter is not a crash: obdd stays up and
 * retries /dev/obd itself (src/obd/main.c), so only a real exit reaches the backoff.
 *
 * It watches the ring it made: a sample pushed in the last 10 s is a box RUNNING, none
 * since start BOOTING, none lately WAITING (engine off, key in ACC, dongle gone); a child
 * not running, or a ring over half full, is DEGRADED, and a ring that stays over half
 * full for 30 s means storaged is alive but stuck, so it is killed and restarted. Each
 * change is an event, and drives the tri-color light (D-027) when --led-pins names it.
 *
 * On SIGTERM or SIGINT it stops the children in reverse order, storaged last so it
 * drains what obdd pushed, each with SIGTERM and then, after 5 s, SIGKILL.
 *
 *   supervisor [--bin DIR] [--log-dir DIR] [--events PATH] [--port PATH]
 *              [--replay CAPTURE [--speed X]] [--src live|replay|synth]
 *              [--http-bind ADDR] [--http-port N] [--without NAME]...
 *              [--backoff-ms N] [--heartbeat-s N]
 *              [--led-pins R,G[,B]] [--led-chip PATH] [--led-active-low] [--ctl PATH]
 *
 * --bin is where the daemons are (default: the supervisor's own directory). --replay runs
 * obdd on a capture instead of /dev/obd: the demo's bench rig. --src labels the
 * supervisor's and storaged's own records (default live, replay with --replay). --without
 * leaves a daemon out. --backoff-ms sets the first restart delay (default 1000), so tests
 * and the demo need not wait. --led-pins are line offsets on --led-chip (default
 * /dev/gpiochip0, the Pi's header); without them there is no light. Exit codes: 0 after SIGTERM or SIGINT, 1 if it cannot start,
 * 2 on bad arguments.
 *
 * It answers `status` on the control socket --ctl (default /run/carwatch/ctl.sock, D-043,
 * docs/API.md §4.1), at most CTL_PER_TICK clients a tick, each from this same loop: a
 * socket it cannot make is logged and the box runs without it.
 */
#include "common/events.h"
#include "common/log.h"
#include "ipc/ring.h"
#include "ipc/uds.h"
#include "supervisor/light.h"
#include "supervisor/sup.h"

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define TICK_MS        100
#define STOP_GRACE_MS  5000
#define MAX_ARGS       12
#define CTL_PER_TICK   4
#define CLOCK_STATE    "/run/carwatch-clock.state"   /* scripts/clock_boot.sh writes it */

typedef enum { C_WAITING, C_RUNNING, C_FAILED, C_STOPPED } cstate_t;

static const char *cstate_name(cstate_t s)
{
    switch (s) {
    case C_WAITING: return "waiting";
    case C_RUNNING: return "running";
    case C_FAILED:  return "failed";
    case C_STOPPED: return "stopped";
    }
    return "?";
}

typedef struct {
    const char  *name;
    bool         enabled;
    char         path[PATH_MAX];
    const char  *argv[MAX_ARGS];       /* argv[0] is path; NULL-terminated */
    cstate_t     state;
    pid_t        pid;
    int64_t      started_ms;
    int64_t      restart_at_ms;
    unsigned     starts;
    sup_policy_t policy;
} child_t;

enum { CH_STORAGED, CH_OBDD, CH_ANALYZED, CH_STATUSD, N_CHILDREN };

typedef struct {
    child_t     c[N_CHILDREN];
    ev_sender_t ev;
    uint8_t     src;
    ring_t     *ring;
    unsigned    heartbeat_s;
    int64_t     next_beat_ms;
    uint64_t    restarts;
    light_t     light;
    sup_box_t   box;
    uint64_t    last_head;          /* the ring's head at the last look */
    int64_t     last_sample_ms;
    bool        sampled_ever;
    int64_t     backlog_since_ms;   /* 0 when the ring is not over half full */
    int64_t     started_ms;
    bool        sampled_recently;
    int         ctl_fd;             /* -1 when there is no control socket */
} sup_t;

static volatile sig_atomic_t g_stop;
static int g_wake[2] = { -1, -1 };   /* self-pipe: a signal makes poll() return */

static void wake(void)
{
    int saved = errno;
    ssize_t n = write(g_wake[1], "x", 1);   /* full pipe: already awake, nothing lost */
    (void)n;
    errno = saved;
}

static void on_chld(int sig) { (void)sig; wake(); }
static void on_stop(int sig) { g_stop = sig; wake(); }

static int64_t mono_ms(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) != 0) {
        LOG_E("clock_gettime_failed errno=%d (%s)", errno, strerror(errno));
        return 0;
    }
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static int usage(void)
{
    fprintf(stderr,
            "usage: supervisor [--bin DIR] [--log-dir DIR] [--events PATH] [--port PATH]\n"
            "                  [--replay CAPTURE [--speed X]] [--src live|replay|synth]\n"
            "                  [--http-bind ADDR] [--http-port N] [--without NAME]...\n"
            "                  [--backoff-ms N] [--heartbeat-s N]\n"
            "                  [--led-pins R,G[,B]] [--led-chip PATH] [--led-active-low]\n"
            "                  [--ctl PATH]\n"
            "exit status: 0 stopped by SIGTERM or SIGINT, 1 could not start, 2 bad arguments\n");
    return 2;
}

static bool parse_uint(const char *s, unsigned long lo, unsigned long hi, unsigned long *out)
{
    char *end;
    if (s[0] < '0' || s[0] > '9') return false;
    errno = 0;
    unsigned long v = strtoul(s, &end, 10);
    if (errno != 0 || *end != '\0' || v < lo || v > hi) return false;
    *out = v;
    return true;
}

/* The directory this binary is in: where the other daemons are, unless --bin says. */
static int own_dir(char *out, size_t cap)
{
    ssize_t n = readlink("/proc/self/exe", out, cap - 1);
    if (n < 0) {
        LOG_E("readlink_failed path=/proc/self/exe errno=%d (%s)", errno, strerror(errno));
        return -1;
    }
    out[n] = '\0';
    char *slash = strrchr(out, '/');
    if (slash == NULL) return -1;
    *slash = '\0';
    return 0;
}

/* In the child, between fork and exec: nothing of the supervisor's survives but 0-2. */
static void exec_child(const child_t *c, pid_t parent)
{
    sigset_t none;
    (void)sigemptyset(&none);
    (void)sigprocmask(SIG_SETMASK, &none, NULL);
    (void)signal(SIGCHLD, SIG_DFL);
    (void)signal(SIGTERM, SIG_DFL);
    (void)signal(SIGINT, SIG_DFL);
    (void)signal(SIGPIPE, SIG_DFL);
    if (prctl(PR_SET_PDEATHSIG, SIGTERM) != 0 || getppid() != parent) _exit(126);
    if (close_range(3, ~0u, 0) != 0)
        for (int fd = 3; fd < 1024; fd++) (void)close(fd);
    execv(c->path, (char *const *)c->argv);
    /* Single-threaded parent, so stdio is safe here; this lands in the journal. */
    fprintf(stderr, "supervisor: exec %s failed: %s\n", c->path, strerror(errno));
    _exit(127);
}

static void schedule(sup_t *s, child_t *c, int64_t now, int64_t up_ms)
{
    bool storm = false;
    int64_t delay = sup_on_exit(&c->policy, now, up_ms, &storm);
    c->restart_at_ms = now + delay;
    c->state = storm ? C_FAILED : C_WAITING;
    if (storm)
        ev_send(&s->ev, EV_SUP_CHILD_FAILED, s->src, "name=%s exits=%u window_s=%d retry_s=%d",
                c->name, SUP_STORM_EXITS, SUP_STORM_WINDOW_MS / 1000,
                SUP_FAILED_RETRY_MS / 1000);
}

static void start_child(sup_t *s, child_t *c, int64_t now)
{
    pid_t parent = getpid();
    pid_t pid = fork();
    if (pid < 0) {
        /* No process, so no exit to wait for: count it as one that died at once. */
        LOG_E("fork_failed name=%s errno=%d (%s)", c->name, errno, strerror(errno));
        schedule(s, c, now, 0);
        return;
    }
    if (pid == 0) exec_child(c, parent);
    c->pid = pid;
    c->state = C_RUNNING;
    c->started_ms = now;
    c->starts++;
    if (c->starts > 1) s->restarts++;
    ev_send(&s->ev, EV_SUP_CHILD_START, s->src, "name=%s pid=%d start=%u", c->name, (int)pid,
            c->starts);
}

static child_t *by_pid(sup_t *s, pid_t pid)
{
    for (int i = 0; i < N_CHILDREN; i++)
        if (s->c[i].state == C_RUNNING && s->c[i].pid == pid) return &s->c[i];
    return NULL;
}

static void describe(int status, char *out, size_t cap)
{
    if (WIFEXITED(status)) snprintf(out, cap, "status=%d", WEXITSTATUS(status));
    else if (WIFSIGNALED(status)) snprintf(out, cap, "signal=%d", WTERMSIG(status));
    else snprintf(out, cap, "raw=%d", status);
}

/* Collects every child that has exited, and schedules its restart. */
static void reap(sup_t *s, int64_t now)
{
    for (;;) {
        int status;
        pid_t pid = waitpid(-1, &status, WNOHANG);
        if (pid == 0) return;
        if (pid < 0) {
            if (errno == EINTR) continue;
            if (errno != ECHILD) LOG_E("waitpid_failed errno=%d (%s)", errno, strerror(errno));
            return;
        }
        child_t *c = by_pid(s, pid);
        if (c == NULL) {
            LOG_W("reaped_unknown pid=%d", (int)pid);
            continue;
        }
        char how[32];
        describe(status, how, sizeof how);
        int64_t up = now - c->started_ms;
        c->pid = 0;
        schedule(s, c, now, up);
        ev_send(&s->ev, EV_SUP_CHILD_EXIT, s->src, "name=%s pid=%d %s up_ms=%" PRId64
                " restart_ms=%" PRId64, c->name, (int)pid, how, up, c->restart_at_ms - now);
    }
}

/* SIGTERM, then SIGKILL after STOP_GRACE_MS; waits for the child either way. */
static void stop_child(child_t *c)
{
    if (c->state != C_RUNNING) {
        c->state = C_STOPPED;
        return;
    }
    if (kill(c->pid, SIGTERM) != 0 && errno != ESRCH)
        LOG_E("kill_failed name=%s pid=%d errno=%d (%s)", c->name, (int)c->pid, errno,
              strerror(errno));
    int status = 0;
    pid_t got = 0;
    for (int64_t end = mono_ms() + STOP_GRACE_MS; mono_ms() < end;) {
        got = waitpid(c->pid, &status, WNOHANG);
        if (got != 0) break;
        struct timespec t = { 0, 50 * 1000000L };
        (void)nanosleep(&t, NULL);
    }
    bool killed = false;
    if (got == 0) {
        killed = true;
        if (kill(c->pid, SIGKILL) != 0 && errno != ESRCH)
            LOG_E("kill_failed name=%s pid=%d errno=%d (%s)", c->name, (int)c->pid, errno,
                  strerror(errno));
        while ((got = waitpid(c->pid, &status, 0)) < 0 && errno == EINTR) {}
    }
    char how[32] = "gone";
    if (got > 0) describe(status, how, sizeof how);
    else if (got < 0) LOG_E("waitpid_failed name=%s errno=%d (%s)", c->name, errno,
                            strerror(errno));
    LOG_I("child_stop name=%s pid=%d %s killed=%d", c->name, (int)c->pid, how, (int)killed);
    c->pid = 0;
    c->state = C_STOPPED;
}

/* "17,27,22": up to LIGHT_MAX_PINS line offsets. */
static bool parse_pins(const char *s, unsigned *pins, unsigned *n)
{
    *n = 0;
    while (*s != '\0' && *n < LIGHT_MAX_PINS) {
        char *end;
        if (*s < '0' || *s > '9') return false;
        unsigned long v = strtoul(s, &end, 10);
        if (v > 511 || (*end != ',' && *end != '\0')) return false;
        pins[(*n)++] = (unsigned)v;
        s = *end == ',' ? end + 1 : end;
    }
    return *s == '\0' && *n >= 2;
}

/* The box's state from its children and its ring, as an event when it changes, and the
 * light's colors for this instant. */
static void observe(sup_t *s, int64_t now)
{
    uint64_t head = atomic_load_explicit(&s->ring->head, memory_order_acquire);
    if (head != s->last_head) {
        s->last_head = head;
        s->last_sample_ms = now;
        s->sampled_ever = true;
    }

    size_t depth = ring_depth(s->ring);
    bool backlog = depth > RING_CAPACITY / 2;
    child_t *st = &s->c[CH_STORAGED];
    if (!backlog) {
        s->backlog_since_ms = 0;
    } else if (s->backlog_since_ms == 0) {
        s->backlog_since_ms = now;
    } else if (now - s->backlog_since_ms >= SUP_BACKLOG_MS && st->state == C_RUNNING) {
        /* Alive but not draining: only a restart frees obdd's slots (DESIGN 4, ring). */
        ev_send(&s->ev, EV_SUP_RING_BACKLOG, s->src, "depth=%zu action=restart_storaged", depth);
        if (kill(st->pid, SIGKILL) != 0 && errno != ESRCH)
            LOG_E("kill_failed name=storaged pid=%d errno=%d (%s)", (int)st->pid, errno,
                  strerror(errno));
        s->backlog_since_ms = now;   /* give the new storaged its own 30 s */
    }

    sup_box_in_t in = { .children_ok = true, .backlog = backlog,
                        .sampled_ever = s->sampled_ever,
                        .sampled_recently = s->sampled_ever &&
                                            now - s->last_sample_ms < SUP_QUIET_MS };
    s->sampled_recently = in.sampled_recently;
    for (int i = 0; i < N_CHILDREN; i++)
        if (s->c[i].enabled && s->c[i].state != C_RUNNING) in.children_ok = false;
    sup_box_t box = sup_box_state(&in);
    if (box != s->box) {
        ev_send(&s->ev, EV_SUP_BOX_STATE, s->src, "from=%s to=%s", sup_box_name(s->box),
                sup_box_name(box));
        s->box = box;
    }
    light_set(&s->light, sup_light(box, now));
}

/* One process's CPU time in ms and RSS in KiB, from /proc/<pid>/stat. Returns 0, or -1
 * having logged why. */
static int read_stat(const char *name, pid_t pid, uint64_t *cpu_ms, uint64_t *utime_ms,
                     uint64_t *rss_kib)
{
    char path[64], text[512];
    snprintf(path, sizeof path, "/proc/%d/stat", (int)pid);
    FILE *f = fopen(path, "re");
    if (f == NULL) {
        LOG_W("stat_unreadable name=%s path=%s errno=%d (%s)", name, path, errno,
              strerror(errno));
        return -1;
    }
    size_t n = fread(text, 1, sizeof text - 1, f);
    (void)fclose(f);
    text[n] = '\0';
    sup_stat_t st;
    if (sup_parse_stat(text, &st) != 0) {
        LOG_W("stat_unparsed name=%s pid=%d", name, (int)pid);
        return -1;
    }
    /* A child read in the instant of its exec, or as it exits, has no pages mapped: that
     * is no reading, and a zero would pull EVALUATION's per-process figures down. */
    if (st.rss_pages == 0) {
        LOG_I("stat_skipped name=%s pid=%d reason=no_resident_pages", name, (int)pid);
        return -1;
    }
    long tck = sysconf(_SC_CLK_TCK), page = sysconf(_SC_PAGESIZE);
    if (tck <= 0 || page <= 0) {
        LOG_W("sysconf_failed clk_tck=%ld pagesize=%ld", tck, page);
        return -1;
    }
    *utime_ms = st.utime_ticks * 1000u / (uint64_t)tck;
    *cpu_ms = *utime_ms + st.stime_ticks * 1000u / (uint64_t)tck;
    *rss_kib = st.rss_pages * (uint64_t)page / 1024u;
    return 0;
}

/* One process's CPU and RSS, as an event: EVALUATION 3's per-process figures come from
 * these, at start and hourly, so they are in the log itself and not only the journal. */
static void report_stats(sup_t *s, const char *name, pid_t pid)
{
    uint64_t cpu_ms, utime_ms, rss_kib;
    if (read_stat(name, pid, &cpu_ms, &utime_ms, &rss_kib) != 0) return;
    ev_send(&s->ev, EV_SUP_STATS, s->src, "name=%s pid=%d utime_ms=%" PRIu64 " stime_ms=%"
            PRIu64 " rss_kib=%" PRIu64, name, (int)pid, utime_ms, cpu_ms - utime_ms, rss_kib);
}

/* One process's line of status: its numbers only while it runs. */
static void status_proc(sup_proc_t *p, const char *name, const char *state, pid_t pid,
                        int64_t up_ms, unsigned restarts)
{
    memset(p, 0, sizeof *p);
    p->name = name;
    p->state = state;
    p->restarts = restarts;
    if (pid <= 0) return;
    uint64_t cpu_ms, utime_ms, rss_kib;
    if (read_stat(name, pid, &cpu_ms, &utime_ms, &rss_kib) != 0) return;
    p->have_stat = true;
    p->pid = (int)pid;
    p->uptime_s = up_ms / 1000;
    p->rss_kb = rss_kib;
    p->cpu_pct = up_ms > 0 ? 100.0 * (double)cpu_ms / (double)up_ms : 0.0;
}

/* Whether scripts/clock_boot.sh found the PiRTC set at this boot. */
static bool time_trusted(void)
{
    char line[16] = "";
    FILE *f = fopen(CLOCK_STATE, "re");
    if (f == NULL) return false;            /* no clock unit, or not run: not trusted */
    bool ok = fgets(line, sizeof line, f) != NULL && strncmp(line, "trusted=1", 9) == 0;
    (void)fclose(f);
    return ok;
}

static const char *child_status(const child_t *c)
{
    if (!c->enabled) return "off";
    switch (c->state) {
    case C_RUNNING: return "up";
    case C_WAITING: return "restarting";
    case C_FAILED:  return "failed";
    case C_STOPPED: return "off";
    }
    return "off";
}

/* Answers up to CTL_PER_TICK waiting clients, one request line each. */
static void serve_ctl(sup_t *s, int64_t now)
{
    static sup_status_t st;
    static char reply[4096];
    char line[CTL_LINE_MAX];
    for (int k = 0; k < CTL_PER_TICK; k++) {
        int client = ctl_accept_line(s->ctl_fd, line, sizeof line);
        if (client < 0) return;
        memset(&st, 0, sizeof st);
        status_proc(&st.proc[st.nproc++], "supervisor", "up", getpid(), now - s->started_ms,
                    0);
        for (int i = 0; i < N_CHILDREN; i++) {
            const child_t *c = &s->c[i];
            bool up = c->enabled && c->state == C_RUNNING;
            status_proc(&st.proc[st.nproc++], c->name, child_status(c), up ? c->pid : 0,
                        now - c->started_ms, c->starts > 0 ? c->starts - 1 : 0);
        }
        st.ring_depth = ring_depth(s->ring);
        st.ring_capacity = RING_CAPACITY;
        st.box = s->box;
        st.light_fitted = s->light.fd >= 0;
        st.dongle_up = s->sampled_recently;
        st.time_trusted = time_trusted();
        st.src = s->src == SRC_LIVE ? "live" : s->src == SRC_REPLAY ? "replay" : "synth";
        st.samples = s->last_head;
        size_t n = sup_ctl_reply(line, &st, reply, sizeof reply);
        if (n == 0) {
            LOG_E("ctl_reply_too_long cap=%zu", sizeof reply);
            n = (size_t)snprintf(reply, sizeof reply, "err internal reply too long\n");
        }
        ctl_reply(client, reply, n);
    }
}

static void heartbeat(sup_t *s, int64_t now)
{
    if (now < s->next_beat_ms) return;
    log_heartbeat(s->restarts, ring_overruns(s->ring));
    report_stats(s, "supervisor", getpid());
    for (int i = 0; i < N_CHILDREN; i++) {
        const child_t *c = &s->c[i];
        if (!c->enabled) continue;
        LOG_I("child name=%s state=%s pid=%d starts=%u", c->name, cstate_name(c->state),
              (int)c->pid, c->starts);
        if (c->state == C_RUNNING) report_stats(s, c->name, c->pid);
    }
    s->next_beat_ms = now + (int64_t)s->heartbeat_s * 1000;
}

static int install_signals(void)
{
    if (pipe2(g_wake, O_CLOEXEC | O_NONBLOCK) != 0) {
        LOG_E("pipe2_failed errno=%d (%s)", errno, strerror(errno));
        return -1;
    }
    struct sigaction chld, stop, ign;
    memset(&chld, 0, sizeof chld);
    memset(&stop, 0, sizeof stop);
    memset(&ign, 0, sizeof ign);
    chld.sa_handler = on_chld;
    chld.sa_flags = SA_NOCLDSTOP | SA_RESTART;
    stop.sa_handler = on_stop;
    ign.sa_handler = SIG_IGN;
    if (sigemptyset(&chld.sa_mask) != 0 || sigemptyset(&stop.sa_mask) != 0 ||
        sigemptyset(&ign.sa_mask) != 0 || sigaction(SIGCHLD, &chld, NULL) != 0 ||
        sigaction(SIGTERM, &stop, NULL) != 0 || sigaction(SIGINT, &stop, NULL) != 0 ||
        sigaction(SIGPIPE, &ign, NULL) != 0) {
        LOG_E("sigaction_failed errno=%d (%s)", errno, strerror(errno));
        return -1;
    }
    return 0;
}

static int set_args(child_t *c, const char *dir, const char *name, const char *const *args)
{
    c->name = name;
    c->enabled = true;
    int len = snprintf(c->path, sizeof c->path, "%s/%s", dir, name);
    if (len < 0 || (size_t)len >= sizeof c->path) {
        LOG_E("path_too_long name=%s dir=%s", name, dir);
        return -1;
    }
    size_t n = 0;
    c->argv[n++] = c->path;
    for (; args[n - 1] != NULL && n < MAX_ARGS - 1; n++) c->argv[n] = args[n - 1];
    c->argv[n] = NULL;
    return 0;
}

int main(int argc, char **argv)
{
    static sup_t s;                    /* the event queue is 13 KB: off the stack */
    static char bin[PATH_MAX];
    const char *bin_arg = NULL, *log_dir = "/var/lib/carwatch/log";
    const char *events = EV_SOCK_DEFAULT, *port = "/dev/obd", *replay = NULL, *speed = "1";
    const char *src_name = NULL, *http_bind = "127.0.0.1", *http_port = "8080";
    const char *ctl_path = CTL_SOCK_DEFAULT;
    const char *without[N_CHILDREN];
    size_t n_without = 0;
    unsigned long backoff_ms = SUP_BACKOFF_MIN_MS, heartbeat_s = 3600, v;

    const char *led_chip = "/dev/gpiochip0";
    unsigned led_pins[LIGHT_MAX_PINS], n_pins = 0;
    bool led_active_low = false;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *val = i + 1 < argc ? argv[i + 1] : NULL;
        if (strcmp(a, "--led-active-low") == 0) {
            led_active_low = true;
            continue;
        }
        if (val == NULL) return usage();
        i++;
        if (strcmp(a, "--bin") == 0) bin_arg = val;
        else if (strcmp(a, "--log-dir") == 0) log_dir = val;
        else if (strcmp(a, "--events") == 0) events = val;
        else if (strcmp(a, "--port") == 0) port = val;
        else if (strcmp(a, "--replay") == 0) replay = val;
        else if (strcmp(a, "--speed") == 0) speed = val;
        else if (strcmp(a, "--src") == 0) src_name = val;
        else if (strcmp(a, "--http-bind") == 0) http_bind = val;
        else if (strcmp(a, "--http-port") == 0 && parse_uint(val, 0, 65535, &v)) http_port = val;
        else if (strcmp(a, "--without") == 0 && n_without < N_CHILDREN) without[n_without++] = val;
        else if (strcmp(a, "--backoff-ms") == 0 && parse_uint(val, 1, 600000, &v)) backoff_ms = v;
        else if (strcmp(a, "--heartbeat-s") == 0 && parse_uint(val, 1, 86400, &v)) heartbeat_s = v;
        else if (strcmp(a, "--led-pins") == 0 && parse_pins(val, led_pins, &n_pins)) {}
        else if (strcmp(a, "--led-chip") == 0) led_chip = val;
        else if (strcmp(a, "--ctl") == 0) ctl_path = val;
        else return usage();
    }
    if (src_name == NULL) src_name = replay != NULL ? "replay" : "live";
    if (strcmp(src_name, "live") == 0) s.src = SRC_LIVE;
    else if (strcmp(src_name, "replay") == 0) s.src = SRC_REPLAY;
    else if (strcmp(src_name, "synth") == 0) s.src = SRC_SYNTH;
    else return usage();

    log_init("supervisor", LOG_INFO);
    log_set_src((data_src_t)s.src);
    if (bin_arg != NULL) snprintf(bin, sizeof bin, "%s", bin_arg);
    else if (own_dir(bin, sizeof bin) != 0) return 1;

    const char *storaged_args[] = { "--dir", log_dir, "--src", src_name, "--events", events,
                                    NULL };
    const char *obdd_live[] = { "--port", port, "--events", events, NULL };
    const char *obdd_replay[] = { "--replay", replay, "--speed", speed, "--events", events,
                                  NULL };
    const char *analyzed_args[] = { "--dir", log_dir, "--events", events, "--src", src_name,
                                    NULL };
    const char *statusd_args[] = { "--bind", http_bind, "--port", http_port, NULL };
    if (set_args(&s.c[CH_STORAGED], bin, "storaged", storaged_args) != 0 ||
        set_args(&s.c[CH_OBDD], bin, "obdd", replay != NULL ? obdd_replay : obdd_live) != 0 ||
        set_args(&s.c[CH_ANALYZED], bin, "analyzed", analyzed_args) != 0 ||
        set_args(&s.c[CH_STATUSD], bin, "statusd", statusd_args) != 0)
        return 1;
    for (size_t w = 0; w < n_without; w++) {
        bool known = false;
        for (int i = 0; i < N_CHILDREN; i++) {
            if (strcmp(s.c[i].name, without[w]) != 0) continue;
            s.c[i].enabled = false;
            known = true;
        }
        if (!known) return usage();
    }

    if (install_signals() != 0) return 1;

    /* The ring first: storaged and obdd attach to it and never make it (D-039). */
    s.ring = ring_create(RING_NAME_OBD);
    if (s.ring == NULL) {
        LOG_E("exit status=1 reason=no_ring");   /* shm.c said why */
        return 1;
    }
    s.heartbeat_s = (unsigned)heartbeat_s;
    ev_sender_init(&s.ev, events);
    s.light.fd = -1;
    if (n_pins > 0) (void)light_open(&s.light, led_chip, led_pins, n_pins, led_active_low);
    else LOG_I("light_off reason=no_pins: --led-pins names them");
    s.ctl_fd = ctl_listen(ctl_path);   /* -1: logged; the box records without it */

    char names[64] = "";
    size_t nn = 0;
    for (int i = 0; i < N_CHILDREN; i++) {
        sup_policy_init(&s.c[i].policy, (int64_t)backoff_ms);
        s.c[i].state = s.c[i].enabled ? C_WAITING : C_STOPPED;
        if (s.c[i].enabled)
            nn += (size_t)snprintf(names + nn, sizeof names - nn, "%s%s", nn > 0 ? "," : "",
                                   s.c[i].name);
    }
    LOG_I("start bin=%s log_dir=%s events=%s %s=%s", bin, log_dir, events,
          replay != NULL ? "replay" : "port", replay != NULL ? replay : port);
    ev_send(&s.ev, EV_SUP_START, s.src, "ring_gen=%" PRIx64 " children=%s",
            s.ring->generation, names);

    int64_t now = mono_ms();
    s.started_ms = now;
    s.next_beat_ms = now;
    for (int i = 0; i < N_CHILDREN; i++)
        if (s.c[i].enabled) start_child(&s, &s.c[i], now);

    struct pollfd pfd[2] = { { .fd = g_wake[0], .events = POLLIN },
                             { .fd = s.ctl_fd, .events = POLLIN } };   /* -1: ignored */
    while (!g_stop) {
        if (poll(pfd, 2, TICK_MS) < 0 && errno != EINTR)
            LOG_E("poll_failed errno=%d (%s)", errno, strerror(errno));
        char drain[64];
        while (read(g_wake[0], drain, sizeof drain) > 0) {}
        now = mono_ms();
        reap(&s, now);
        for (int i = 0; i < N_CHILDREN && !g_stop; i++) {
            child_t *c = &s.c[i];
            if ((c->state == C_WAITING || c->state == C_FAILED) && now >= c->restart_at_ms)
                start_child(&s, c, now);
        }
        observe(&s, now);
        if (s.ctl_fd >= 0) serve_ctl(&s, now);
        (void)ev_flush(&s.ev);
        heartbeat(&s, now);
    }

    LOG_I("stopping signal=%d", (int)g_stop);
    ctl_close(s.ctl_fd, ctl_path);   /* no answers from a box going off duty */
    for (int i = N_CHILDREN - 1; i >= 0; i--) stop_child(&s.c[i]);
    light_close(&s.light);    /* dark: the box is off duty */
    ev_sender_close(&s.ev);   /* storaged is gone: what is queued is in the journal */
    ring_detach(s.ring);
    int rc = ring_destroy(RING_NAME_OBD) == 0 ? 0 : 1;
    LOG_I("stop restarts=%" PRIu64 " clean=%d", s.restarts, rc == 0);
    return rc;
}
