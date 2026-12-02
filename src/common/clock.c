#include "common/clock.h"

#include "common/log.h"

#include <errno.h>
#include <string.h>
#include <time.h>

static uint64_t read_ns(clockid_t id, const char *name)
{
    struct timespec t;
    if (clock_gettime(id, &t) != 0) {
        LOG_E("clock_gettime_failed clock=%s errno=%d (%s)", name, errno, strerror(errno));
        return 0;
    }
    return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec;
}

uint64_t mono_ns(void) { return read_ns(CLOCK_MONOTONIC, "monotonic"); }
int64_t  mono_ms(void) { return (int64_t)(mono_ns() / 1000000u); }
uint64_t wall_ns(void) { return read_ns(CLOCK_REALTIME, "realtime"); }
