# The demo bench (CSB120, Monday 2026-12-14, noon)

The box is off whenever the car is, so the demo cannot use a running car (`democar`, cut
2026-12-02). Instead the Pi runs the whole stack against a fake OBD2 adapter,
`tools/obdsim.py --capture`, which serves a drive recorded in the Forester byte for byte.
Its banner says REPLAY, so obdd labels every sample `replay`, the supervisor and storaged
are told the same, and the phone page shows it (CLAUDE.md §2.7). Everything past the
adapter (obdd, the ring, storaged, analyzed, statusd, the supervisor, the light) is the
product, unchanged.

There are two ways to put the fake adapter in front of the Pi. Path A is the one to
rehearse. Path B is closer to the car, and is untested.

## Path A: all on the Pi (the one to rely on)

`obdsim` makes a pty on the Pi, and the supervisor reads it as it would read `/dev/obd`.

```sh
cd ~/carwatch && make
LED_PINS=<r,g,b> HTTP_BIND=<ap address> scripts/demo_bench.sh
```

The script stops `carwatch.service` if it is running, starts obdsim on the Forester drive
of 2026-10-28, and runs the supervisor in the foreground with its log in
`/var/lib/carwatch/demo/log`. It prints the fault commands below. Ctrl-C stops
everything. `SPEED=4` plays the drive four times as fast, so its operating points change
in a short demo.

## Path B: the laptop as the adapter (untested)

The laptop plays the OBDLink LX: obdsim serves the drive on the laptop's Bluetooth serial
port, and the Pi reaches it over RFCOMM exactly as it reaches the dongle. Nothing of this
has been tried. In particular, nobody has checked whether current macOS still offers an
incoming serial port. If any step fails, use Path A.

1. Pair the Pi with the laptop: on the Pi, `bluetoothctl`, then `pair <laptop MAC>` and
   `trust <laptop MAC>`.
2. On the laptop:
   `python3 tools/obdsim.py --capture captures/forester/20261028T220659.957/drive.jsonl
   --device /dev/cu.Bluetooth-Incoming-Port`.
3. On the Pi, bind `/dev/obd` to the laptop instead of the dongle:
   `scripts/provision_pi.sh <laptop MAC>`. It binds RFCOMM channel 1. If the laptop
   serves another channel, `rfcomm` reports that it cannot connect.
4. `sudo systemctl restart carwatch`. The light turns green when samples flow.
5. Afterward, `scripts/provision_pi.sh <dongle MAC>` puts the dongle back.

On this path the box runs as its installed service, labeled by obdd from the banner. The
supervisor's own records say `live`, because the service is started with no `--src`.
That mixed label is the reason Path A is the one to rely on.

## Faults to inject, live

| Fault | Command (on the Pi, or the laptop for B) | What to point at |
| --- | --- | --- |
| A process crashes | `pkill -9 -x obdd` (or `storaged`, `analyzed`, `statusd`) | the light goes red, then green within a second; `status` shows `restarts=1` |
| The dongle goes silent | `kill -USR1 $(cat /var/lib/carwatch/demo/obdsim.pid)`, then the same again | `reply_bad` three times, `adapter_reset`, then `link_lost reason=adapter_deaf`; the light blinks yellow; after the second signal, `reconnected` within the 30 s backoff, and green |
| A sensor drops out | `kill -USR2 $(cat /var/lib/carwatch/demo/obdsim.pid)`, then the same again | after five `NO DATA` replies, `pid_absent` for 10 (the MAF); after the second signal, `pid_present` at the next once-a-minute retry |
| Power cut | pull the Pi's USB-C cable, plug it back, run `scripts/demo_bench.sh` again | the next start's boot record says `recovered`, with what it truncated |

On Path B the two signals go to the obdsim running on the laptop (`pkill -USR1 -f obdsim`).

## Before Monday

- [ ] Rehearse Path A end to end on the Pi, with the phone on the access point
      (`demorehearse`).
- [ ] Try Path B once. Write down here whether it worked and what macOS called the port.
- [ ] Pack the Pi, its USB-C charger and cable, the laptop, a phone, and the OBDLink LX.
      Bring the dongle even though Path A does not need it, as evidence of the car path.
