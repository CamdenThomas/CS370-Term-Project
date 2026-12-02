/* The C tests' one assertion. CHECK records a failure with its file and line and goes on,
 * so one run reports every broken check; each test's main ends with
 * `return failures == 0 ? 0 : 1;`, and make test prints PASS or FAIL from that. */
#ifndef CARWATCH_CHECK_H
#define CARWATCH_CHECK_H

#include <stdio.h>

static int failures;

#define CHECK(cond, msg) do { \
    if (!(cond)) { fprintf(stderr, "  FAIL %s:%d: %s\n", __FILE__, __LINE__, msg); \
                   failures++; } } while (0)

#endif
