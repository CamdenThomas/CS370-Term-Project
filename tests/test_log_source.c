/* The log-following source (include/interface/log_source.h): a log written the way
 * storaged writes one goes in, and `faults` and `trends` replies come out, each line
 * labeled with the log's own src. Anything else is the fallback's. */
#include "check.h"
#include "common/events.h"
#include "common/log.h"
#include "interface/kv.h"
#include "interface/log_source.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static char     g_dir[64];
static uint64_t g_seq;
static uint32_t g_boot = 1;
static uint64_t g_wall_s = 1700000000u;
static uint8_t  g_src = SRC_SYNTH;

static ssize_t fallback_query(void *ctx, const char *request, char *out, size_t cap)
{
    (void)ctx;
    /* Only the verb and the request's length: a quote in a string would break the grammar. */
    int n = snprintf(out, cap, "fallback verb=\"%.*s\" len=%zu\nok\n",
                     (int)strcspn(request, " "), request, strlen(request));
    return n < 0 || (size_t)n >= cap ? -1 : n;
}

static size_t put(uint8_t *buf, size_t cap, size_t at, uint16_t kind, const void *body,
                  uint16_t len)
{
    rec_hdr_t h;
    memset(&h, 0, sizeof h);
    h.kind = kind;
    h.body_len = len;
    h.seq = g_seq++;
    h.wall_ns = g_wall_s++ * 1000000000ULL;
    h.src = g_src;
    h.boot_id = g_boot;
    return at + rec_encode(buf + at, cap - at, &h, body);
}

static size_t put_event(uint8_t *buf, size_t cap, size_t at, uint16_t code, const char *text)
{
    rec_event_t e;
    memset(&e, 0, sizeof e);
    e.code = code;
    e.len = (uint16_t)strlen(text);
    memcpy(e.text, text, e.len);
    return put(buf, cap, at, REC_EVENT, &e, (uint16_t)(4u + e.len));
}

/* Appends one committed batch holding the events to the log's one segment. */
static void commit_events(const uint16_t *codes, const char *const *texts, size_t n)
{
    static uint8_t buf[1u << 16];
    size_t at = 0;
    rec_begin_t b = { .txn_id = g_seq };

    at = put(buf, sizeof buf, at, REC_BEGIN, &b, sizeof b);
    for (size_t i = 0; i < n; i++) at = put_event(buf, sizeof buf, at, codes[i], texts[i]);
    rec_commit_t c = { .txn_id = b.txn_id, .records = (uint32_t)n };
    at = put(buf, sizeof buf, at, REC_COMMIT, &c, sizeof c);

    char path[128];
    snprintf(path, sizeof path, "%s/log-%016" PRIx64 ".cwr", g_dir, (uint64_t)0);
    FILE *f = fopen(path, "ab");
    if (f == NULL || fwrite(buf, 1, at, f) != at || fclose(f) != 0) {
        perror(path);
        exit(2);
    }
}

static char     reply[(64u * 1024u)];
static logsrc_t src;
static source_t seam;

static bool ask(const char *request)
{
    ssize_t n = source_query(&seam, request, reply, sizeof reply);
    if (n < 0) return false;
    reply[n] = '\0';
    return kv_reply_check(reply, (size_t)n, NULL) == KV_OK;
}

static size_t lines(const char *tag)
{
    size_t n = 0, k = strlen(tag);
    for (const char *p = reply; *p != '\0'; p = strchr(p, '\n') != NULL ? strchr(p, '\n') + 1 : p + strlen(p))
        if (strncmp(p, tag, k) == 0 && p[k] == ' ') n++;
    return n;
}

static bool has(const char *needle) { return strstr(reply, needle) != NULL; }

int main(void)
{
    log_init("test_log_source", LOG_ERROR);
    snprintf(g_dir, sizeof g_dir, "/tmp/test_log_source.XXXXXX");
    if (mkdtemp(g_dir) == NULL) { perror("mkdtemp"); return 2; }

    seam = logsrc_source(&src);
    CHECK(logsrc_open(&src, g_dir, (source_t){ fallback_query, NULL }) == 0, "opens");
    seam = logsrc_source(&src);

    CHECK(logsrc_poll(&src) == 0, "an empty directory is no data");
    CHECK(ask("faults") && strcmp(reply, "ok\n") == 0, "no faults is a bare ok");
    CHECK(ask("trends") && strcmp(reply, "ok\n") == 0, "and no trends: a fresh box");
    CHECK(ask("verdicts") && has("fallback verb=\"verdicts\" len=8"), "other verbs are the fallback's");
    CHECK(ask("series pid=\"0C\"") && has("verb=\"series\" len=15"), "with their arguments");

    /* Events a drive would log: three are faults, three are not. */
    {
        const uint16_t codes[] = { EV_SUP_CHILD_START, EV_SUP_CHILD_EXIT, EV_SUP_CHILD_START,
                                   EV_SUP_BOX_STATE, EV_SUP_BOX_STATE, EV_ANA_ALERT,
                                   EV_ANA_CLEAR, EV_OBD_STATS };
        const char *const texts[] = {
            "name=obdd pid=100 start=1", "name=obdd pid=100 signal=9 up_ms=5310000",
            "name=obdd pid=101 start=2", "from=running to=degraded", "from=degraded to=running",
            "area=cooling pid=null score=5.3 bin=r0/l0/c2", "area=cooling secs=40.0",
            "requests=10" };
        commit_events(codes, texts, sizeof codes / sizeof codes[0]);
    }
    CHECK(logsrc_poll(&src) == 1, "one committed batch");
    CHECK(ask("faults"), "a faults reply is a well-formed reply");
    CHECK(lines("fault") == 6, "six faults: a first start and a stats event are not");
    CHECK(has("kind=\"detection\" source=\"supervisor\" code=\"child_exit\" "
              "detail=\"name=obdd pid=100 signal=9 up_ms=5310000\" src=\"synth\""),
          "a kill, labeled with the log's src");
    CHECK(has("kind=\"recovery\" source=\"supervisor\" code=\"child_start\" "
              "detail=\"name=obdd pid=101 start=2\""), "a restart is a recovery");
    CHECK(has("kind=\"degradation\" source=\"supervisor\" code=\"box_state\"") &&
          has("kind=\"recovery\" source=\"supervisor\" code=\"box_state\""),
          "the box going to and coming back from degraded");
    CHECK(has("kind=\"detection\" source=\"analyzed\" code=\"alert\"") &&
          has("kind=\"recovery\" source=\"analyzed\" code=\"clear\""), "analyzed's alert and clear");
    CHECK(strstr(reply, "child_exit") < strstr(reply, "code=\"alert\""), "oldest first");
    CHECK(has("t_s=1700000002 boot=1 kind=\"detection\""), "the record's wall time and boot");

    /* A trend per area, the newest of an area replacing the older, and text that is not
     * ours to trust: a quote in a detail, and an area nobody knows. */
    {
        const uint16_t codes[] = { EV_ANA_TREND, EV_ANA_TREND, EV_ANA_TREND, EV_ANA_TREND,
                                   EV_OBD_LINK_LOST };
        const char *const texts[] = {
            "area=cooling slope_per_day=0.1200 mean=1.400 drives=3 boot=3 wall_s=1700000100",
            "area=cooling slope_per_day=-0.0300 mean=0.900 drives=4 boot=4 wall_s=1700000200",
            "area=airfuel slope_per_day=1.5000 mean=2.000 drives=4 boot=4 wall_s=1700000200",
            "area=bogus slope_per_day=1.0000 mean=1.000 drives=4 boot=4 wall_s=1700000200",
            "adapter said \"no\" \\ and \x01 more" };
        g_src = SRC_REPLAY;
        commit_events(codes, texts, sizeof codes / sizeof codes[0]);
    }
    CHECK(logsrc_poll(&src) == 1, "the next batch, and only it");
    CHECK(ask("trends") && lines("trend") == 2, "two areas have a trend; a bogus one is skipped");
    CHECK(has("trend area=\"cooling\" slope_per_day=-0.0300 mean=0.900 drives=4 boot=4 "
              "wall_s=1700000200 src=\"replay\""), "the newer cooling trend, its sign kept");
    CHECK(!has("0.1200") && has("area=\"airfuel\"") && !has("bogus"), "not the older, not the bogus");
    CHECK(strstr(reply, "cooling") < strstr(reply, "airfuel"), "in the order of the area table");
    CHECK(ask("faults") && lines("fault") == 7, "the link loss joined the faults");
    CHECK(has("detail=\"adapter said ?no? ? and ? more\" src=\"replay\""),
          "quotes, backslashes and control bytes cannot break the reply");
    CHECK(has("src=\"synth\"") && has("src=\"replay\""), "each record keeps its own label");

    /* More faults than the ring holds: the newest are kept, oldest first. */
    {
        enum { N = LOGSRC_FAULTS + 20 };
        static uint16_t codes[N];
        static char text[N][24];
        static const char *texts[N];
        for (size_t i = 0; i < N; i++) {
            codes[i] = EV_OBD_REPLY_BAD;
            snprintf(text[i], sizeof text[i], "n=%zu", i);
            texts[i] = text[i];
        }
        commit_events(codes, texts, N);
    }
    CHECK(logsrc_poll(&src) == 1, "a long batch");
    CHECK(ask("faults") && lines("fault") == LOGSRC_FAULTS, "the ring holds LOGSRC_FAULTS");
    CHECK(has("detail=\"n=147\"") && !has("detail=\"n=19\"") && has("detail=\"n=20\""),
          "the oldest were overwritten; the newest are kept");

    /* A reply that cannot fit is -1, not half a reply. */
    char tiny[64];
    CHECK(source_query(&seam, "faults", tiny, sizeof tiny) == -1, "too small is -1");

    /* A reader started afterward sees the same: nothing is kept but the log. */
    logsrc_t again;
    CHECK(logsrc_open(&again, g_dir, (source_t){ fallback_query, NULL }) == 0, "a second reader");
    CHECK(logsrc_poll(&again) == 3 && again.faults_seen == src.faults_seen,
          "a rebuild from the log finds the same faults");
    logsrc_close(&again);
    logsrc_close(&src);

    char cmd[96];
    snprintf(cmd, sizeof cmd, "rm -rf %s", g_dir);
    if (system(cmd) != 0) fprintf(stderr, "  could not remove %s\n", g_dir);
    return failures == 0 ? 0 : 1;
}
