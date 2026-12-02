/* The two clocks every daemon reads, in one place (D-030).
 *
 * mono is CLOCK_MONOTONIC: it never steps, so every deadline, backoff and sample time is
 * taken from it, and it compares only within one boot. wall is CLOCK_REALTIME, Unix time:
 * a record carries it, but it is trusted only once the clock module has set it
 * (scripts/clock_boot.sh). A clock_gettime failure, which on Linux means a bug, is logged
 * with errno and reads as 0, so a deadline computed from it passes at once.
 */
#ifndef CARWATCH_CLOCK_H
#define CARWATCH_CLOCK_H

#include <stdint.h>

uint64_t mono_ns(void);
int64_t  mono_ms(void);
uint64_t wall_ns(void);

#endif
