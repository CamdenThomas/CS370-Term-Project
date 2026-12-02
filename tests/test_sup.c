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

int main(void)
{
    backoff_doubles_to_the_cap();
    stable_uptime_resets_the_backoff();
    five_exits_in_a_minute_is_a_storm();
    exits_spread_past_the_window_are_not_a_storm();
    zero_minimum_means_the_default();
    return failures == 0 ? 0 : 1;
}
