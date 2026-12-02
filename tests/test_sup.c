/* The supervisor's restart policy (include/supervisor/sup.h): backoff and the storm guard;
 * and its reply to the control socket's requests (docs/API.md §4.1). */
#include "interface/kv.h"
#include "supervisor/sup.h"

#include <stdio.h>
#include <string.h>

static int failures;

#define CHECK(cond, msg) do { \
    if (!(cond)) { fprintf(stderr, "  FAIL %s:%d: %s\n", __FILE__, __LINE__, msg); \
                   failures++; } } while (0)

static void backoff_doubles_to_the_cap(void)
{
    sup_policy_t p;
    bool storm;
    sup_policy_init(&p, 1000);
    /* Exits a minute apart: never a storm, so only the backoff is seen. */
    static const int64_t want[] = { 1000, 2000, 4000, 8000, 16000, 32000, 60000, 60000 };
    for (size_t i = 0; i < sizeof want / sizeof want[0]; i++) {
        int64_t got = sup_on_exit(&p, (int64_t)i * 61000, 100, &storm);
        CHECK(got == want[i], "delay doubles from the minimum and stops at the cap");
        CHECK(!storm, "exits a minute apart are not a storm");
    }
}

static void stable_uptime_resets_the_backoff(void)
{
    sup_policy_t p;
    bool storm;
    sup_policy_init(&p, 1000);
    (void)sup_on_exit(&p, 0, 100, &storm);
    (void)sup_on_exit(&p, 70000, 100, &storm);
    CHECK(sup_on_exit(&p, 140000, 100, &storm) == 4000, "third young exit waits 4 s");
    CHECK(sup_on_exit(&p, 300000, SUP_STABLE_MS, &storm) == 1000,
          "an exit after SUP_STABLE_MS of uptime starts again from the minimum");
}

static void five_exits_in_a_minute_is_a_storm(void)
{
    sup_policy_t p;
    bool storm = false;
    sup_policy_init(&p, 100);
    int64_t t = 0, delay = 0;
    for (unsigned i = 0; i < SUP_STORM_EXITS; i++) {
        delay = sup_on_exit(&p, t, 10, &storm);
        CHECK(storm == (i == SUP_STORM_EXITS - 1), "only the fifth exit is the storm");
        t += delay + 10;
    }
    CHECK(delay == SUP_FAILED_RETRY_MS, "a storm waits the failed-retry interval");

    /* The retry after a storm gets a fresh window: one more exit is not a storm. */
    delay = sup_on_exit(&p, t, 10, &storm);
    CHECK(!storm, "the count starts over after a storm");
    CHECK(delay > 0 && delay <= SUP_BACKOFF_MAX_MS, "and backs off normally");
}

static void exits_spread_past_the_window_are_not_a_storm(void)
{
    sup_policy_t p;
    bool storm = false, any = false;
    sup_policy_init(&p, 1000);
    for (int i = 0; i < 20; i++) {
        (void)sup_on_exit(&p, (int64_t)i * 16000, 100, &storm);   /* 5 exits span 64 s */
        any = any || storm;
    }
    CHECK(!any, "five exits spread over more than the window never trip the guard");
}

static void zero_minimum_means_the_default(void)
{
    sup_policy_t p;
    bool storm;
    sup_policy_init(&p, 0);
    CHECK(sup_on_exit(&p, 0, 0, &storm) == SUP_BACKOFF_MIN_MS, "min 0 is the default");
}

static void stat_fields_are_counted_from_the_last_paren(void)
{
    sup_stat_t st;
    /* proc(5)'s layout, with an awkward name: spaces and a ')' inside it. */
    const char *line = "4242 (a b) c) S 1 4242 4242 0 -1 4194560 172 0 0 0 "
                       "37 12 0 0 20 0 1 0 1234 2306048 448 18446744073709551615";
    CHECK(sup_parse_stat(line, &st) == 0, "a stat line parses");
    CHECK(st.utime_ticks == 37 && st.stime_ticks == 12, "utime and stime are fields 14, 15");
    CHECK(st.rss_pages == 448, "rss is field 24");
    CHECK(sup_parse_stat("4242 (x) S 1 2", &st) == -1, "a short line is refused");
    CHECK(sup_parse_stat("no paren at all", &st) == -1, "a line with no name is refused");
}

static void box_state_follows_children_ring_and_samples(void)
{
    sup_box_in_t in = { .children_ok = true };
    CHECK(sup_box_state(&in) == BOX_BOOTING, "no sample yet: booting");
    in.sampled_ever = in.sampled_recently = true;
    CHECK(sup_box_state(&in) == BOX_RUNNING, "samples flowing, all up: running");
    in.sampled_recently = false;
    CHECK(sup_box_state(&in) == BOX_WAITING, "samples stopped: waiting for the car");
    in.children_ok = false;
    CHECK(sup_box_state(&in) == BOX_DEGRADED, "a child down: degraded");
    in.children_ok = true;
    in.backlog = true;
    in.sampled_recently = true;
    CHECK(sup_box_state(&in) == BOX_DEGRADED, "storaged not draining: degraded");
}

static void light_patterns(void)
{
    const unsigned yellow = SUP_LIGHT_RED | SUP_LIGHT_GREEN;
    CHECK(sup_light(BOX_BOOTING, 0) == yellow && sup_light(BOX_BOOTING, 777) == yellow,
          "booting is steady yellow");
    CHECK(sup_light(BOX_RUNNING, 100) == SUP_LIGHT_GREEN && sup_light(BOX_RUNNING, 500) == 0,
          "running is a short green pulse each second");
    CHECK(sup_light(BOX_DEGRADED, 50) == SUP_LIGHT_RED && sup_light(BOX_DEGRADED, 200) == 0 &&
          sup_light(BOX_DEGRADED, 300) == SUP_LIGHT_RED, "degraded blinks red at 4 Hz");
    CHECK(sup_light(BOX_WAITING, 100) == yellow && sup_light(BOX_WAITING, 1000) == 0,
          "waiting is a yellow blink every two seconds");
    unsigned lit = 0;
    for (int64_t t = 0; t < 4000; t += 10) lit |= sup_light(BOX_RUNNING, t);
    CHECK(lit == SUP_LIGHT_GREEN, "running never shows red");
}

static void sample_status(sup_status_t *st)
{
    memset(st, 0, sizeof *st);
    st->proc[0] = (sup_proc_t){ .name = "supervisor", .state = "up", .have_stat = true,
                                .pid = 400, .uptime_s = 5320, .restarts = 0, .rss_kb = 1200,
                                .cpu_pct = 0.44 };
    st->proc[1] = (sup_proc_t){ .name = "obdd", .state = "up", .have_stat = true, .pid = 412,
                                .uptime_s = 5310, .restarts = 1, .rss_kb = 2140,
                                .cpu_pct = 1.84 };
    st->proc[2] = (sup_proc_t){ .name = "statusd", .state = "restarting", .restarts = 3 };
    st->nproc = 3;
    st->ring_depth = 3;
    st->ring_capacity = 4096;
    st->box = BOX_RUNNING;
    st->light_fitted = true;
    st->dongle_up = true;
    st->time_trusted = true;
    st->src = "live";
    st->samples = 118204;
}

static void status_reply_matches_the_api(void)
{
    sup_status_t st;
    sample_status(&st);
    char out[2048];
    size_t n = sup_ctl_reply("status", &st, out, sizeof out);
    const char *want =
        "proc name=\"supervisor\" state=\"up\" pid=400 uptime_s=5320 restarts=0 rss_kb=1200 "
        "cpu_pct=0.4 src=\"live\"\n"
        "proc name=\"obdd\" state=\"up\" pid=412 uptime_s=5310 restarts=1 rss_kb=2140 "
        "cpu_pct=1.8 src=\"live\"\n"
        "proc name=\"statusd\" state=\"restarting\" pid=null uptime_s=null restarts=3 "
        "rss_kb=null cpu_pct=null src=\"live\"\n"
        "ring name=\"obd\" depth=3 capacity=4096 src=\"live\"\n"
        "box state=\"running\" light=\"green_pulse\" dongle=\"up\" time_trusted=1 "
        "src=\"live\"\n"
        "srcmix live=118204 replay=0 synth=0 src=\"live\"\n"
        "ok\n";
    CHECK(n == strlen(want) && strcmp(out, want) == 0, "status is docs/API.md 4.1's records");
    if (n != strlen(want) || strcmp(out, want) != 0) fprintf(stderr, "%s", out);
    CHECK(kv_reply_check(out, n, NULL) == KV_OK,
          "the reply parses under the control socket's grammar (include/interface/kv.h)");

    st.light_fitted = false;
    st.dongle_up = false;
    st.src = "synth";
    st.box = BOX_WAITING;
    CHECK(sup_ctl_reply("  status  ", &st, out, sizeof out) > 0, "spaces around the verb");
    CHECK(strstr(out, "box state=\"waiting\" light=\"none\" dongle=\"quiet\"") != NULL,
          "no light fitted says none; no samples says quiet");
    CHECK(strstr(out, "srcmix live=0 replay=0 synth=118204 src=\"synth\"") != NULL,
          "samples are credited to the supervisor's own label");
}

static void other_verbs_answer_err(void)
{
    sup_status_t st;
    sample_status(&st);
    char out[256];
    sup_ctl_reply("verdicts since=0", &st, out, sizeof out);
    CHECK(strncmp(out, "err unavailable verdicts ", 25) == 0, "log verbs are statusd's");
    sup_ctl_reply("baseline", &st, out, sizeof out);
    CHECK(strncmp(out, "err unavailable baseline ", 25) == 0, "baseline too");
    kv_line_t last;
    CHECK(kv_reply_check(out, strlen(out), &last) == KV_ERR &&
          strcmp(last.err_code, "unavailable") == 0, "an err line kv.h reads as one");
    sup_ctl_reply("reboot", &st, out, sizeof out);
    CHECK(strcmp(out, "err unknown_verb no such verb\n") == 0, "an unknown verb");
    sup_ctl_reply("statuses", &st, out, sizeof out);
    CHECK(strncmp(out, "err unknown_verb", 16) == 0, "a verb is a whole word");
    sup_ctl_reply("", &st, out, sizeof out);
    CHECK(strncmp(out, "err unknown_verb", 16) == 0, "an empty line");
}

static void a_reply_that_does_not_fit_is_not_cut(void)
{
    sup_status_t st;
    sample_status(&st);
    char out[64];
    CHECK(sup_ctl_reply("status", &st, out, sizeof out) == 0, "too small: 0, not half");
    CHECK(sup_ctl_reply("status", &st, out, 0) == 0, "no room at all: 0");
}

int main(void)
{
    backoff_doubles_to_the_cap();
    stable_uptime_resets_the_backoff();
    five_exits_in_a_minute_is_a_storm();
    exits_spread_past_the_window_are_not_a_storm();
    zero_minimum_means_the_default();
    stat_fields_are_counted_from_the_last_paren();
    box_state_follows_children_ring_and_samples();
    light_patterns();
    status_reply_matches_the_api();
    other_verbs_answer_err();
    a_reply_that_does_not_fit_is_not_cut();
    return failures == 0 ? 0 : 1;
}
