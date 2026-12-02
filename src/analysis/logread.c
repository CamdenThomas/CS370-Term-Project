#include "analysis/logread.h"

#include "common/log.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int lr_open(logread_t *r, const char *dir)
{
    memset(r, 0, sizeof *r);
    if (snprintf(r->dir, sizeof r->dir, "%s", dir) >= (int)sizeof r->dir) {
        LOG_E("logread_dir_too_long dir=%s", dir);
        return -1;
    }
    r->buf = malloc(LR_CHUNK);
    if (r->buf == NULL) {
        LOG_E("alloc_failed bytes=%u", LR_CHUNK);
        return -1;
    }
    return 0;
}

void lr_close(logread_t *r)
{
    free(r->buf);
    r->buf = NULL;
}

/* The smallest segment whose first seq is above after (or any, if !have_after). Returns
 * 1 found, 0 none, -1 the directory cannot be read. */
static int next_segment(const logread_t *r, bool have_after, uint64_t after, uint64_t *out)
{
    DIR *d = opendir(r->dir);
    if (d == NULL) {
        LOG_E("logread_opendir_failed dir=%s errno=%d (%s)", r->dir, errno, strerror(errno));
        return -1;
    }
    int found = 0;
    struct dirent *e;
    while ((e = readdir(d)) != NULL) {
        uint64_t s;
        char tail[8];
        if (sscanf(e->d_name, "log-%16" SCNx64 ".%7s", &s, tail) != 2 ||
            strcmp(tail, "cwr") != 0)
            continue;
        if (have_after && s <= after) continue;
        if (!found || s < *out) *out = s;
        found = 1;
    }
    if (closedir(d) != 0)
        LOG_W("logread_closedir_failed dir=%s errno=%d (%s)", r->dir, errno, strerror(errno));
    return found;
}

/* Applies every whole committed batch in buf[0, len); returns the bytes they span. */
static size_t apply(logread_t *r, const uint8_t *buf, size_t len, lr_record_fn fn, void *ctx)
{
    size_t pos = 0, begin = 0, committed = 0;
    bool in_batch = false;
    while (pos < len) {
        rec_hdr_t h;
        const uint8_t *body;
        size_t size;
        rec_status_t st = rec_decode(buf + pos, len - pos, &h, &body, &size);
        if (st != REC_OK) {
            /* Short: the tail being written, read again next time. Anything else is
             * damage storaged's recovery will cut at its next boot: stop before it. */
            if (st != REC_SHORT && !r->bad_said)
                LOG_W("logread_unreadable segment=%016" PRIx64 " offset=%" PRIu64 " status=%s",
                      r->seg_first, r->off + pos, rec_status_name(st));
            if (st != REC_SHORT) r->bad_said = true;
            break;
        }
        if (h.kind == REC_BEGIN) {
            begin = pos;
            in_batch = true;
        } else if (h.kind == REC_COMMIT && in_batch) {
            /* The batch is durable: replay its records, decoded again, in order. */
            for (size_t p = begin; p < pos;) {
                rec_hdr_t bh;
                const uint8_t *bb;
                size_t bs;
                if (rec_decode(buf + p, pos - p, &bh, &bb, &bs) != REC_OK) break;
                if (bh.kind != REC_BEGIN) {
                    fn(ctx, &bh, bb);
                    r->records++;
                }
                p += bs;
            }
            committed = pos + size;
            in_batch = false;
            r->batches++;
        }
        pos += size;
    }
    return committed;
}

/* Reads the current segment from r->off; returns batches applied, or -1. */
static long read_segment(logread_t *r, lr_record_fn fn, void *ctx)
{
    char path[sizeof r->dir + 32];
    snprintf(path, sizeof path, "%s/log-%016" PRIx64 ".cwr", r->dir, r->seg_first);
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        LOG_E("logread_open_failed path=%s errno=%d (%s)", path, errno, strerror(errno));
        return -1;
    }
    long batches = 0;
    for (;;) {
        ssize_t n = pread(fd, r->buf, LR_CHUNK, (off_t)r->off);
        if (n < 0) {
            if (errno == EINTR) continue;
            LOG_E("logread_read_failed path=%s errno=%d (%s)", path, errno, strerror(errno));
            batches = -1;
            break;
        }
        uint64_t before = r->batches;
        size_t used = apply(r, r->buf, (size_t)n, fn, ctx);
        batches += (long)(r->batches - before);
        r->off += used;
        if (used == 0 || (size_t)n < LR_CHUNK) break;   /* the end, or a batch still open */
    }
    if (close(fd) != 0) LOG_W("logread_close_failed errno=%d (%s)", errno, strerror(errno));
    return batches;
}

long lr_poll(logread_t *r, lr_record_fn fn, void *ctx)
{
    long total = 0;
    for (;;) {
        if (!r->have_seg) {
            int f = next_segment(r, false, 0, &r->seg_first);
            if (f <= 0) return f < 0 ? -1 : total;
            r->have_seg = true;
            r->off = 0;
            r->bad_said = false;
            r->segments++;
        }
        long got = read_segment(r, fn, ctx);
        if (got < 0) return -1;
        total += got;

        uint64_t next;
        int f = next_segment(r, true, r->seg_first, &next);
        if (f < 0) return -1;
        if (f == 0) return total;                 /* the newest: wait for more */
        /* A newer segment exists, so this one is finished: move on. */
        r->seg_first = next;
        r->off = 0;
        r->bad_said = false;
        r->segments++;
    }
}
