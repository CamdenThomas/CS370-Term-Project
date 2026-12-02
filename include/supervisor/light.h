/* The tri-color light on the Pi's header (D-027), through the GPIO character device's v2
 * interface (<linux/gpio.h>): no sysfs, no library. The supervisor is its only user.
 *
 * No light is a degraded box, not a dead one: if the chip or the lines cannot be had, it
 * says so once and every later call does nothing. The container, CI and the tests have no
 * GPIO and run that way.
 */
#ifndef CARWATCH_LIGHT_H
#define CARWATCH_LIGHT_H

#include <stdbool.h>

#define LIGHT_MAX_PINS 3u   /* red, green, blue: bit i of a mask is pins[i] */

typedef struct {
    int      fd;            /* the line request; -1 when there is no light */
    unsigned n;
    unsigned last;          /* the mask last written, so a steady color costs no ioctl */
    bool     error_said;
} light_t;

/* Requests pins[0..n) of chip as outputs, all off. Returns 0, or -1 having logged why;
 * the light is then off for good, and light_set and light_close are no-ops. */
int  light_open(light_t *l, const char *chip, const unsigned *pins, unsigned n,
                bool active_low);
void light_set(light_t *l, unsigned mask);
void light_close(light_t *l);

#endif
