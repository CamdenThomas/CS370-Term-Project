/* analyzed's detector: committed samples in, verdicts out (DESIGN.md §3, steps 1-3, 5, 6).
 *
 * Every ANA_SNAP_MS of a drive it takes a snapshot of the newest value of each sensor,
 * provided rpm, load and coolant (the bin's axes) are fresh. In the snapshot's bin it
 * scores three groups, each by Mahalanobis distance divided by its dimension (d²/k):
 *
 *   cooling   coolant 05, intake air 0F, ambient 46, load 04, speed 0D
 *   air/fuel  fuel trims 06 and 07, MAP 0B, MAF 10, rpm 0C, O2 15, lambda 24
 *   all       both together: a broken partnership that fits neither group
 *
 * The fault-area rule (ours, no trained model; decided 2026-10-28):
 *   - sensor/electrical, first: a sensor obdd reports absent, one that stopped answering
 *     while its partners still do, or one pinned at its decoder's limit (a temperature of
 *     -40 °C is an open circuit, not weather);
 *   - otherwise the group, cooling or air/fuel, with the larger score over ANA_T_HI;
 *   - otherwise unknown, when only the joint score is over it;
 *   - otherwise normal.
 * A bin scores only once it has ANA_BIN_MIN snapshots; until then it is learning.
 *
 * Verdicts go through one state machine with hysteresis and dwell, so a monitor that cries
 * wolf is not unplugged: ANA_DWELL_ON abnormal snapshots in a row raise an alert naming
 * the area seen most often among them; ANA_DWELL_OFF in a row under ANA_T_LO clear it. A
 * snapshot with no score (its bin still learning) moves neither way. Baselines learn only
 * from snapshots that are normal while no alert or suspicion is open, so a fault is never
 * learned as normal.
 *
 * At the first snapshot of a cold drive (coolant under ANA_COLD_C), coolant, intake air
 * and ambient should agree, the engine having soaked to the air: one that disagrees with
 * the other two, which agree, is a suspect sensor (a cold-soak event, no dwell).
 *
 * Which sensors a car has comes from obdd's supported event, or failing that from what
 * the first ANA_LEARN_SET_MS of data carried; the set is then fixed for the log's life.
 *
 * When a drive ends (the next boot_id, or ana_end_drive), each group's mean score over the
 * drive's scored snapshots becomes one point of that group's trend, if it had
 * ANA_TREND_SNAPS of them and its wall time is trusted; from TREND_MIN_DRIVES points on, a
 * trend event carries the Theil–Sen slope per day. A drive whose clock lost its time is
 * held out (DESIGN.md §3: cross-drive trends wait until wall time is trusted).
 */
#ifndef CARWATCH_DETECT_H
#define CARWATCH_DETECT_H

#include "analysis/model.h"
#include "analysis/trend.h"

#include <stdbool.h>
#include <stdint.h>

#define ANA_SNAP_MS       2500     /* one Forester round of every PID is 2.6 s */
#define ANA_STALE_MS      8000     /* older than this, a value is not current */
#define ANA_LEARN_SET_MS  10000
#define ANA_BIN_MIN       60u      /* snapshots: 2.5 min of driving in that bin */
#define ANA_T_HI          4.0      /* d²/k over this is abnormal */
#define ANA_T_LO          2.0      /* d²/k under this is calm */
#define ANA_DWELL_ON      6u       /* 15 s of abnormal raises an alert */
#define ANA_DWELL_OFF     12u      /* 30 s of calm clears it */
#define ANA_SENSOR_SCORE  100.0    /* the score a sensor-rule snapshot carries */
#define ANA_COLD_C        40.0
#define ANA_SOAK_AGREE_C  5.0
#define ANA_SOAK_OFF_C    12.0
#define ANA_TREND_SNAPS   24u      /* scored snapshots: a minute makes a drive a trend point */

typedef enum { AREA_NONE, AREA_COOLING, AREA_AIRFUEL, AREA_SENSOR, AREA_UNKNOWN,
               ANA_AREAS } ana_area_t;
enum { ANA_G_COOL, ANA_G_AIRFUEL, ANA_G_ALL, ANA_GROUPS };
typedef enum { ANA_NORMAL, ANA_SUSPECT, ANA_ALERT } ana_state_t;

typedef enum { ANA_EV_ALERT, ANA_EV_CLEAR, ANA_EV_COLDSOAK, ANA_EV_BIN_READY,
               ANA_EV_FEATURES, ANA_EV_TREND } ana_ev_kind_t;

typedef struct {
    ana_ev_kind_t kind;
    ana_area_t    area;
    int           pid;          /* the suspect sensor, or -1 */
    double        score;        /* the highest d²/k of the episode; trend: slope per day */
    unsigned      bin;
    uint32_t      boot_id;
    uint64_t      wall_ns;      /* of the snapshot that decided it */
    double        secs;         /* alert: how long it was suspect; clear: how long it lasted;
                                   trend: the drive's mean d²/k */
    char          detail[96];   /* absent | silent | pinned | coldsoak, or the feature set */
} ana_event_t;

typedef void (*ana_emit_fn)(void *ctx, const ana_event_t *e);

typedef struct {
    bool     seen;
    double   v;
    uint64_t at_ns;
} ana_latest_t;

typedef struct {
    ana_emit_fn  emit;
    void        *ctx;

    bool         supported_known, fixed;
    uint8_t      supported[32];                     /* bitmap of PIDs the car lists */
    uint8_t      feat[ANA_GROUPS][ANA_MAX_DIM];     /* the fixed PIDs of each group */
    unsigned     k[ANA_GROUPS];
    bool         absent[256];

    uint32_t     boot_id;
    bool         have_boot;
    uint64_t     first_ns, next_snap_ns;
    bool         soak_checked;
    ana_latest_t latest[256];

    ana_state_t  state;
    unsigned     run, calm;
    unsigned     tally[ANA_AREAS];
    double       peak;
    int          peak_pid;
    char         peak_detail[16];
    unsigned     alert_snaps;
    ana_area_t   alert_area;

    ana_stats_t  stats[ANA_BINS][ANA_GROUPS];

    /* This drive's mean residual per group, for the cross-drive trends (trend.h). */
    double         drive_sum[ANA_GROUPS];
    unsigned       drive_n[ANA_GROUPS];
    uint64_t       drive_wall_ns;     /* of its first scored snapshot */
    bool           drive_untrusted;   /* a record said the clock lost its time (D-030) */
    trend_series_t trend[ANA_GROUPS];
    uint64_t     snapshots, skipped, learned, scored, bins_ready;
} ana_t;

/* a is large (about 180 KB): keep it static. */
void ana_init(ana_t *a, ana_emit_fn emit, void *ctx);

/* obdd's supported list, "01,03,04,...": which sensors this car has. */
void ana_supported(ana_t *a, const char *pids);

/* obdd's pid_absent and pid_present events. */
void ana_pid_state(ana_t *a, uint8_t pid, bool absent);

/* One committed sample, in log order. NaN values (PIDs with no formula) are ignored. */
void ana_sample(ana_t *a, uint32_t boot_id, uint64_t mono_ns, uint64_t wall_ns, uint8_t pid,
                float value);
/* The record just given to ana_sample carried WALL_UNTRUSTED: its drive makes no trend. */
void ana_wall_untrusted(ana_t *a);
/* The log has ended mid-drive (--once): close the drive as the next boot would. */
void ana_end_drive(ana_t *a);

const char *ana_area_name(ana_area_t area);
const char *ana_state_name(ana_state_t s);

#endif
