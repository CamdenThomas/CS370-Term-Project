/* The supervisor's restart policy (include/supervisor/sup.h): backoff and the storm guard. */
#include "supervisor/sup.h"

#include <stdio.h>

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
    return failures == 0 ? 0 : 1;
}
