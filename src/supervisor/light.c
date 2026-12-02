#include "supervisor/light.h"

#include "common/log.h"

#include <errno.h>
#include <fcntl.h>
#include <linux/gpio.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

int light_open(light_t *l, const char *chip, const unsigned *pins, unsigned n,
               bool active_low)
{
    memset(l, 0, sizeof *l);
    l->fd = -1;
    if (n == 0 || n > LIGHT_MAX_PINS) {
        LOG_E("light_bad_pins n=%u", n);
        return -1;
    }
    int cfd = open(chip, O_RDWR | O_CLOEXEC);
    if (cfd < 0) {
        LOG_W("light_off chip=%s errno=%d (%s)", chip, errno, strerror(errno));
        return -1;
    }
    struct gpio_v2_line_request req;
    memset(&req, 0, sizeof req);
    for (unsigned i = 0; i < n; i++) req.offsets[i] = pins[i];
    req.num_lines = n;
    req.config.flags = GPIO_V2_LINE_FLAG_OUTPUT |
                       (active_low ? GPIO_V2_LINE_FLAG_ACTIVE_LOW : 0u);
    snprintf(req.consumer, sizeof req.consumer, "carwatch");
    int rc = ioctl(cfd, GPIO_V2_GET_LINE_IOCTL, &req);
    int saved = errno;
    if (close(cfd) != 0) LOG_W("light_chip_close_failed errno=%d (%s)", errno, strerror(errno));
    if (rc < 0) {
        LOG_W("light_off chip=%s lines=%u errno=%d (%s)", chip, n, saved, strerror(saved));
        return -1;
    }
    l->fd = req.fd;     /* the kernel makes it close-on-exec */
    l->n = n;
    l->last = ~0u;
    light_set(l, 0);
    LOG_I("light_on chip=%s lines=%u active_low=%d", chip, n, (int)active_low);
    return 0;
}

void light_set(light_t *l, unsigned mask)
{
    if (l->fd < 0 || mask == l->last) return;
    struct gpio_v2_line_values v;
    memset(&v, 0, sizeof v);
    v.mask = (1u << l->n) - 1u;
    v.bits = mask & v.mask;
    if (ioctl(l->fd, GPIO_V2_LINE_SET_VALUES_IOCTL, &v) < 0) {
        if (!l->error_said) LOG_E("light_set_failed errno=%d (%s)", errno, strerror(errno));
        l->error_said = true;
        return;
    }
    l->error_said = false;
    l->last = mask;
}

void light_close(light_t *l)
{
    if (l->fd < 0) return;
    light_set(l, 0);
    if (close(l->fd) != 0) LOG_W("light_close_failed errno=%d (%s)", errno, strerror(errno));
    l->fd = -1;
}
