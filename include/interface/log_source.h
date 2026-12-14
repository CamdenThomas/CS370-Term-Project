/* A source that follows storaged's committed log for the two verbs that need no history of
 * samples: `faults` and `trends` (docs/API.md 4.3 and 4.6). Every other request goes to
 * the fallback source it was given, so the page keeps working while the rest is built
 * (board realsrc, #229).
 *
 * It reads the log the way analyzed does, with lr_poll (D-031): committed records only, in
 * order, and what it keeps is rebuilt from the whole log each time statusd starts, so it
 * holds no state a crash could lose. Each record it answers with carries the label the log
 * gave the data, src="live", "replay" or "synth" (CLAUDE.md 2.7), not one of its own.
 *
 * Memory is fixed: the newest LOGSRC_FAULTS fault events and the newest trend of each of
 * the four areas. Nothing is allocated here beyond logread's one read buffer.
 */
#ifndef CARWATCH_LOG_SOURCE_H
#define CARWATCH_LOG_SOURCE_H

#include "analysis/logread.h"
#include "interface/source.h"

#include <stdbool.h>
#include <stdint.h>

#define LOGSRC_FAULTS  128u    /* about 150 bytes each; a reply of them fits ROUTE_REPLY_MAX */
#define LOGSRC_AREAS   4u      /* cooling, airfuel, sensor, unknown (DESIGN.md 3) */
#define LOGSRC_DETAIL  96u     /* an event's text cut to 95 bytes, plus the NUL (API.md 4.3) */

typedef struct {
    uint64_t    t_s;                    /* Unix seconds, from the record's wall clock */
    uint32_t    boot;
    uint8_t     src;                    /* data_src_t */
    const char *kind, *source, *code;   /* string literals */
    char        detail[LOGSRC_DETAIL];  /* printable ASCII without '"' or '\' (kv.h) */
} logsrc_fault_t;

typedef struct {
    bool     have;
    uint8_t  src;
    double   slope_per_day, mean;
    uint32_t drives, boot;
    uint64_t wall_s;
} logsrc_trend_t;

typedef struct {
    logread_t      r;
    source_t       fallback;
    uint64_t       faults_seen;                 /* all of them; the ring keeps the newest */
    logsrc_fault_t faults[LOGSRC_FAULTS];
    logsrc_trend_t trend[LOGSRC_AREAS];
} logsrc_t;

/* Returns 0, or -1 having logged why. fallback must outlive l. */
int  logsrc_open(logsrc_t *l, const char *dir, source_t fallback);
void logsrc_close(logsrc_t *l);

/* Reads whatever has been committed since the last call, the whole log on the first.
 * Returns the batches read, or -1 if the log directory cannot be read (logged by lr_poll). */
long logsrc_poll(logsrc_t *l);

/* The seam for l; l must outlive the returned source. */
source_t logsrc_source(logsrc_t *l);

#endif
