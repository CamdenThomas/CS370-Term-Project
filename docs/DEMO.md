# The demo bench (CSB120, Monday 2026-12-14, noon)

The box is off whenever the car is, so the demo cannot use a running car (`democar`, cut
2026-12-02). Instead the Pi runs the whole stack against a fake OBD2 adapter,
`tools/obdsim.py --capture`, which serves a drive recorded in the Forester byte for byte.
Its banner says REPLAY, so obdd labels every sample `replay`, the supervisor and storaged
are told the same, and the phone page shows it (CLAUDE.md §2.7). Everything past the
adapter (obdd, the ring, storaged, analyzed, statusd, the supervisor, the light) is the
product, unchanged.

## Running it

`obdsim` makes a pty on the Pi, and the supervisor reads it as it would read `/dev/obd`.

```sh
cd ~/carwatch && make
LED_PINS=17,27 HTTP_BIND=192.168.4.1 scripts/demo_bench.sh
```

The script stops `carwatch.service` if it is running, starts obdsim on the Forester drive
of 2026-10-28, and runs the supervisor in the foreground with its log in
`/var/lib/carwatch/demo/log`. It prints the fault commands below. Ctrl-C stops
everything. `SPEED=4` plays the drive four times as fast, so its operating points change
in a short demo.

## Faults to inject, live

| Fault | Command (on the Pi) | What to point at |
| --- | --- | --- |
| A process crashes | `pkill -9 -x obdd` (or `storaged`, `analyzed`, `statusd`) | the light goes red, then green about a second later (1.002 s on 2026-12-09); `status` shows `restarts=1` |
| The dongle goes silent | `kill -USR1 $(cat /var/lib/carwatch/demo/obdsim.pid)`, then the same again | `reply_bad` three times, `adapter_reset`, then `link_lost reason=adapter_deaf`; the light blinks yellow; after the second signal, `reconnected` within the 30 s backoff, and green |
| A sensor drops out | `kill -USR2 $(cat /var/lib/carwatch/demo/obdsim.pid)`, then the same again | after five `NO DATA` replies, `pid_absent` for 10 (the MAF); after the second signal, `pid_present` at the next once-a-minute retry |
| Power cut | pull the Pi's USB-C cable, plug it back, run `scripts/demo_bench.sh` again | the next start's boot record says `recovered`, with what it truncated |

## Before Monday

- [ ] Rehearse it end to end on the Pi, with the phone on the access point
      (`demorehearse`).
- [ ] Pack the Pi, its USB-C charger and cable, the laptop, a phone, and the OBDLink LX.
      Bring the dongle even though the bench does not need it, as evidence of the car path.
