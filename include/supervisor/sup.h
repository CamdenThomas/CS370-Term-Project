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

#endif
