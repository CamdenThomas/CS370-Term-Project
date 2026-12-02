/* The supervisor's decisions, as pure functions (mechanism E): when to restart a child
 * that exited, and when a child that keeps exiting is a restart storm. src/supervisor/
 * main.c does the processes; everything here is testable without one (tests/test_sup.c).
 *
 * The storm is the failure that matters at hour 31 of a soak: a child whose hardware is
 * gone, or whose binary is broken, restarted in a tight loop. Backoff doubles from the
 * minimum to SUP_BACKOFF_MAX_MS while a child keeps dying young; SUP_STORM_EXITS exits
 * inside SUP_STORM_WINDOW_MS put it in FAILED, retried only every SUP_FAILED_RETRY_MS, and
 * the box shows DEGRADED. A child that stayed up SUP_STABLE_MS is healthy again: its next
 * exit starts the backoff from the minimum.
 */
#ifndef CARWATCH_SUP_H
#define CARWATCH_SUP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SUP_BACKOFF_MIN_MS   1000     /* the first restart: --backoff-ms changes it */
#define SUP_BACKOFF_MAX_MS   60000
#define SUP_STORM_EXITS      5u
#define SUP_STORM_WINDOW_MS  60000
#define SUP_FAILED_RETRY_MS  300000
#define SUP_STABLE_MS        30000

typedef struct {
    int64_t  min_ms;                     /* the first delay; SUP_BACKOFF_MIN_MS in service */
    int64_t  exits[SUP_STORM_EXITS];     /* when the latest exits happened, oldest first */
    size_t   n_exits;
    unsigned streak;                     /* exits in a row without SUP_STABLE_MS of uptime */
} sup_policy_t;

void sup_policy_init(sup_policy_t *p, int64_t min_ms);

/* A child exited at now_ms after up_ms of running. Returns how long to wait before
 * starting it again, and sets *storm when this exit makes SUP_STORM_EXITS inside
 * SUP_STORM_WINDOW_MS: the delay is then SUP_FAILED_RETRY_MS, and the count starts over,
 * so the retry gets a fresh window. */
int64_t sup_on_exit(sup_policy_t *p, int64_t now_ms, int64_t up_ms, bool *storm);

/* One process's CPU and memory from /proc/<pid>/stat: the soak's per-process CPU and RSS
 * (DESIGN 8, EVALUATION 3). Ticks are clock ticks (sysconf(_SC_CLK_TCK)); rss is pages. */
typedef struct {
    uint64_t utime_ticks, stime_ticks;
    uint64_t rss_pages;
} sup_stat_t;

/* Parses the text of /proc/<pid>/stat. The name field may hold spaces and parentheses, so
 * the fields are counted from its last ')'. Returns 0, or -1 if the text is not one. */
int sup_parse_stat(const char *text, sup_stat_t *out);

/* The box's state, from which the light is driven (DESIGN 6, D-027). WAITING is a box
 * that has recorded and now hears nothing: engine off, key in ACC, or the dongle gone. */
typedef enum { BOX_BOOTING, BOX_WAITING, BOX_RUNNING, BOX_DEGRADED } sup_box_t;

#define SUP_QUIET_MS    10000   /* no new sample for this long: not RUNNING */
#define SUP_BACKLOG_MS  30000   /* a ring over half full this long: storaged is stuck */

typedef struct {
    bool children_ok;       /* every enabled child is running */
    bool backlog;           /* the ring is over half full: storaged is not draining */
    bool sampled_ever;      /* a sample has been pushed since the supervisor started */
    bool sampled_recently;  /* within SUP_QUIET_MS */
} sup_box_in_t;

sup_box_t   sup_box_state(const sup_box_in_t *in);
const char *sup_box_name(sup_box_t b);

/* The light's colors as bits, in the order --led-pins names the pins. */
#define SUP_LIGHT_RED   1u
#define SUP_LIGHT_GREEN 2u
#define SUP_LIGHT_BLUE  4u

/* Which colors are lit at t_ms: BOOTING steady yellow, WAITING a yellow blink every 2 s,
 * RUNNING a green pulse every second, DEGRADED red at 4 Hz. */
unsigned sup_light(sup_box_t b, int64_t t_ms);

/* The light's pattern in words, for status: yellow_steady, yellow_blink, green_pulse,
 * red_blink. */
const char *sup_light_name(sup_box_t b);

/* What `status` on the control socket reports (docs/API.md §4.1), gathered by main.c. A
 * process that is not running has have_stat false and reports null for its numbers. */
#define SUP_MAX_PROCS 5u

typedef struct {
    const char *name;
    const char *state;          /* up, restarting, failed, off */
    bool        have_stat;
    int         pid;
    int64_t     uptime_s;
    unsigned    restarts;
    uint64_t    rss_kb;
    double      cpu_pct;        /* CPU time over uptime, both since this process started */
} sup_proc_t;

typedef struct {
    sup_proc_t  proc[SUP_MAX_PROCS];
    size_t      nproc;
    size_t      ring_depth, ring_capacity;
    sup_box_t   box;
    bool        light_fitted;
    bool        dongle_up;      /* a sample within SUP_QUIET_MS */
    bool        time_trusted;   /* /run/carwatch-clock.state says trusted=1 */
    const char *src;            /* live, replay or synth: every record says it */
    uint64_t    samples;        /* pushed to the ring since this supervisor started */
} sup_status_t;

/* The whole reply to one request line: `status` gives st's records and "ok"; verdicts,
 * faults, series and baseline answer "err unavailable", since statusd reads those from
 * the log (docs/API.md §5); anything else "err unknown_verb". Returns the reply's length,
 * or 0 if it does not fit in cap (nothing half-written is sent). */
size_t sup_ctl_reply(const char *request, const sup_status_t *st, char *out, size_t cap);

#endif
