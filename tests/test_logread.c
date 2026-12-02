/* analyzed's log reader (include/analysis/logread.h): committed batches only, in order,
 * across segments, and a torn or open tail read again whole once it is committed. */
#include "analysis/logread.h"
#include "common/log.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int failures;

#define CHECK(cond, msg) do { \
    if (!(cond)) { fprintf(stderr, "  FAIL %s:%d: %s\n", __FILE__, __LINE__, msg); \
                   failures++; } } while (0)

static char g_dir[64];
static uint64_t g_seq;

typedef struct { int n; uint8_t pids[64]; } seen_t;

static void on_record(void *ctx, const rec_hdr_t *h, const uint8_t *body)
{
    seen_t *s = ctx;
    if (h->kind == REC_SAMPLE && s->n < 64) {
        rec_sample_t r;
        memcpy(&r, body, sizeof r);
        s->pids[s->n++] = r.pid;
    }
}

static size_t put(uint8_t *buf, size_t at, uint16_t kind, const void *body, uint16_t len)
{
    rec_hdr_t h;
    memset(&h, 0, sizeof h);
    h.kind = kind;
    h.body_len = len;
    h.seq = g_seq++;
    h.src = SRC_SYNTH;
    h.boot_id = 1;
    return at + rec_encode(buf + at, 4096 - at, &h, body);
}

/* A batch of n samples with pids first, first+1, ...; commit=false leaves it open. */
static size_t batch(uint8_t *buf, size_t at, uint8_t first, int n, bool commit)
{
    rec_begin_t b = { .txn_id = g_seq };
    at = put(buf, at, REC_BEGIN, &b, sizeof b);
    for (int i = 0; i < n; i++) {
        rec_sample_t s;
        memset(&s, 0, sizeof s);
        s.mode = 1;
        s.pid = (uint8_t)(first + i);
        s.value = 1.0f;
        at = put(buf, at, REC_SAMPLE, &s, sizeof s);
    }
    if (commit) {
        rec_commit_t c = { .txn_id = b.txn_id, .records = (uint32_t)n };
        at = put(buf, at, REC_COMMIT, &c, sizeof c);
    }
    return at;
}

static void append(uint64_t first_seq, const uint8_t *buf, size_t len)
{
    char path[128];
    snprintf(path, sizeof path, "%s/log-%016" PRIx64 ".cwr", g_dir, first_seq);
    FILE *f = fopen(path, "ab");
    if (f == NULL || fwrite(buf, 1, len, f) != len || fclose(f) != 0) {
        perror(path);
        exit(2);
    }
}

int main(void)
{
    log_init("test_logread", LOG_ERROR);
    snprintf(g_dir, sizeof g_dir, "/tmp/test_logread.XXXXXX");
    if (mkdtemp(g_dir) == NULL) { perror("mkdtemp"); return 2; }

    logread_t r;
    seen_t seen = { 0 };
    CHECK(lr_open(&r, g_dir) == 0, "opens");
    CHECK(lr_poll(&r, on_record, &seen) == 0 && seen.n == 0, "an empty directory is no data");

    /* One committed batch of three, then an open batch of two. */
    static uint8_t buf[4096];
    size_t len = batch(buf, 0, 0x10, 3, true);
    len = batch(buf, len, 0x20, 2, false);
    append(0, buf, len);
    CHECK(lr_poll(&r, on_record, &seen) == 1, "one batch is committed");
    CHECK(seen.n == 3 && seen.pids[0] == 0x10 && seen.pids[2] == 0x12,
          "its three samples, in order, and none of the open batch");

    /* Its COMMIT arrives, then half a record of a third batch: a torn tail. */
    rec_commit_t c = { .txn_id = 0, .records = 2 };
    size_t clen = put(buf, 0, REC_COMMIT, &c, sizeof c);
    append(0, buf, clen);
    size_t tlen = batch(buf, 0, 0x30, 1, true);
    append(0, buf, tlen / 2);
    CHECK(lr_poll(&r, on_record, &seen) == 1, "the open batch, now committed");
    CHECK(seen.n == 5 && seen.pids[3] == 0x20 && seen.pids[4] == 0x21,
          "both its samples arrive, once, after the first three");
    CHECK(lr_poll(&r, on_record, &seen) == 0 && seen.n == 5, "a torn tail is not data yet");

    /* The rest of the torn batch lands: it is applied whole. */
    append(0, buf + tlen / 2, tlen - tlen / 2);
    CHECK(lr_poll(&r, on_record, &seen) == 1 && seen.n == 6 && seen.pids[5] == 0x30,
          "the completed batch arrives whole");

    /* A newer segment: the old one is finished and the reader moves on. */
    len = batch(buf, 0, 0x40, 2, true);
    append(1000, buf, len);
    CHECK(lr_poll(&r, on_record, &seen) == 1 && seen.n == 8 && seen.pids[7] == 0x41,
          "the next segment's batch, after everything in the first");
    CHECK(r.segments == 2, "two segments read");

    /* A fresh reader of the same log gets everything again, in the same order. */
    logread_t again;
    seen_t all = { 0 };
    CHECK(lr_open(&again, g_dir) == 0, "a second reader opens");
    CHECK(lr_poll(&again, on_record, &all) == 4 && all.n == 8 &&
          memcmp(all.pids, seen.pids, 8) == 0, "a rebuild from the log sees the same records");
    lr_close(&again);
    lr_close(&r);

    char cmd[96];
    snprintf(cmd, sizeof cmd, "rm -rf %s", g_dir);
    if (system(cmd) != 0) fprintf(stderr, "  could not remove %s\n", g_dir);
    return failures == 0 ? 0 : 1;
}
