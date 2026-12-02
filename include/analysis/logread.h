/* analyzed's view of the log: committed records only, in order, as storaged appends them
 * (D-031; board logread, #144).
 *
 * analyzed never reads the ring: a baseline must never learn a sample a power cut later
 * erases. So a record reaches the sink only once its batch's COMMIT is on disk. Each poll
 * reads from the end of the last committed batch it applied, so a batch still being
 * written, or one storaged truncates at its next boot, is never half-applied: what follows
 * the last COMMIT is read again, whole, next time.
 *
 * Segments (log-<first seq, 16 hex digits>.cwr) are read oldest first. A segment is
 * finished once a newer one exists: storaged moves on only after a commit.
 */
#ifndef CARWATCH_LOGREAD_H
#define CARWATCH_LOGREAD_H

#include "store/record.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define LR_CHUNK (1u << 20)   /* read at most this much per read: far more than a batch */

typedef void (*lr_record_fn)(void *ctx, const rec_hdr_t *h, const uint8_t *body);

typedef struct {
    char     dir[200];
    bool     have_seg;
    uint64_t seg_first;      /* the current segment's first seq, from its name */
    uint64_t off;            /* end of the last committed batch applied in it */
    uint64_t records, batches, segments;
    bool     bad_said;       /* an unreadable record logged once per segment */
    uint8_t *buf;            /* LR_CHUNK bytes */
} logread_t;

/* Returns 0, or -1 having logged why (the buffer could not be allocated). */
int  lr_open(logread_t *r, const char *dir);
void lr_close(logread_t *r);

/* Hands every record of every batch committed since the last call to fn, in log order:
 * BEGIN and COMMIT themselves are not passed. Returns the number of batches applied, or
 * -1 if the directory cannot be read. */
long lr_poll(logread_t *r, lr_record_fn fn, void *ctx);

#endif
