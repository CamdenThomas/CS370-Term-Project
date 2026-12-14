# The demo bench (CSB120, Monday 2026-12-14, noon)

<!-- cspell:words democheck logcapture -->

The box is off whenever the car is, so the demo cannot use a running car (`democar`, cut
2026-12-02). Instead the Pi runs the whole stack against a fake OBD2 adapter,
`tools/obdsim.py --capture`, which serves a drive recorded in the Forester byte for byte.
Its banner says REPLAY, so obdd labels every sample `replay`, the supervisor and storaged
are told the same, and the phone page shows it (CLAUDE.md §2.7). Everything past the
adapter (obdd, the ring, storaged, analyzed, statusd, the supervisor, the light) is the
product, unchanged.

## Before the demo, once

On the Pi, over SSH from the laptop:

```sh
cd ~/carwatch && git pull && make
sudo systemctl disable --now carwatch.service   # the bench drives the light instead
sudo install -d -o "$USER" -g "$USER" /var/lib/carwatch/demo
```

`scripts/demo.sh` calls no sudo, so nothing asks a password on stage, and it refuses to
start while `carwatch.service` runs. After the demo: `sudo systemctl enable --now
carwatch.service`.

On the laptop: in CSB120 there is no home Wi-Fi, so the Pi brings up its own access point
(`carwatch`, 192.168.4.1) 60 s after it boots (`scripts/wifi_fallback.sh`). Join it, and
turn off auto-join for every other network, so the laptop comes back to `carwatch` after
the power pull and not to campus Wi-Fi. Open two terminal windows, both big enough to read
from the back of the room.

## Running it

| Window | Command | Shows |
| --- | --- | --- |
| 1, on the projector | `ssh camden@192.168.4.1`, then `cd ~/carwatch && scripts/demo.sh --fresh` | the demo itself |
| 2, beside it | `tools/democheck.py camden@192.168.4.1`, on the laptop | the box's health, every 3 s |
| a phone | `http://192.168.4.1:8080` on the `carwatch` network | the product's own page |

`demo.sh` replays the first 15 minutes of a Forester drive from the soak (2026-12-05,
boot 2) at real speed, cut once from the soak's log in the repository by
`tools/logcapture.py`. obdsim's banner says REPLAY, so every record is labeled `replay`
(CLAUDE.md §2.7). Window 1 prints a short header, then one line every 2 s, read back from
the log on the SD card: how many samples were committed since the last line, the engine's
values, the box's state, light and restarts, the drive's position and `src=replay`. The
product's events print as they are committed, in plain words. `--fresh` is for the first
run only: it empties the demo log and starts the drive at 00:00. `q` or Ctrl-C stops the
bench cleanly and prints every session of the log.

## Faults to inject, live

Keys in window 1, no Enter:

| Key | Fault | What to point at |
| --- | --- | --- |
| `k` | obdd killed with SIGKILL | `!! obdd died (signal 9)`, then `obdd is running again` about a second later (1.002 s on 2026-12-09); `restarts=1` on the next line and in window 2 |
| `s`, then `s` | the adapter goes silent, as if pulled out | `a bad reply`, `obdd reset the adapter`, then `the adapter stopped answering (adapter_deaf)`; `+0 stored` and `dongle=quiet`; the light blinks yellow; after the second `s`, `the adapter answers again` within the 30 s backoff |
| `m`, then `m` | the MAF unplugged: it answers NO DATA | after five NO DATA replies, `sensor 10 (Mass air flow) stopped answering`; the other sensors keep coming; after the second `m`, `answers again` at the next once-a-minute retry |
| none | the power cable, pulled by anyone, at any moment | see below |

**The power pull.** Anyone may pull the Pi's USB-C cable whenever they like: nothing in
the script waits for it. Window 2 says `PI UNREACHABLE since …` and keeps trying. Plug it
back in. The Pi boots in about 40 s and its access point is up about 60 s later; the
laptop rejoins `carwatch`. Then, in window 1: `ssh camden@192.168.4.1`, then
`cd ~/carwatch && scripts/demo.sh`, without `--fresh`. The green RECOVERED box comes from
storaged's own boot record. It shows how many committed records were kept (every one
CRC-checked), how many bytes of half-written tail were cut, how many samples were lost
(the one batch being written, under a second), what share of the last run's samples is on
disk, when the last record before the cut was written, and how long the box was off. The
drive resumes from where it was cut.

**The clock module.** Pull the PiRTC off the header while the demo runs: window 2 says
`TIME TRUSTED (set from the clock module at boot), BUT THE CLOCK MODULE IS NOT ANSWERING
NOW`. Time stays trusted until the next boot, because the clock was set from the module
at boot (`scripts/clock_boot.sh`).

## The page's faults and trends, from the log

The `statusd` inside the bench answers from made-up data. A second `statusd`, started by
hand, can follow the bench's own log instead (board item `realsrc`, in part): its `faults`
and `trends` come from the log, with the log's own `src` on every record, and the rest of
the page stays synthetic, so the page's banner still says so. It only reads the log, so it
is safe beside the bench. In a third window on the Pi, once window 1 is running:

```sh
cd ~/carwatch && build/bin/statusd --bind 192.168.4.1 --port 8081 \
    --log-dir /var/lib/carwatch/demo/log
```

A phone on the `carwatch` network opens `http://192.168.4.1:8081`. Its first line says how
many records it read and how long that took (`log_caught_up`). Press `k` in window 1: a
`child_exit` and, a second later, a `child_start` appear on the Faults tab and in
`/report.csv`, labeled `replay`.

The Trends tab stays empty here: a trend needs at least three drives with a trusted clock,
and the bench replays one. It says so ("Not enough drives yet"). For a populated tab, copy
a soak log to the Pi and point `--log-dir` at it. The soak's logs are Camden's Forester,
labeled `live`: say whose car it is. The report's two verdict rows are still synthetic and
say `synth`. None of this has been rehearsed on the Pi.

## Ten minutes

| Minute | Do | Say |
| --- | --- | --- |
| 0 | windows 1 and 2 up, phone on the page | a real drive, replayed into the real box; each line is read back from the SD card |
| 1 | point at `+46 stored`, the values, `src=replay` | about 23 samples a second, committed once a second; replayed data is labeled everywhere |
| 2 | `k` | a crashed process is restarted in about a second; the light shows it |
| 3 | `s`, wait for `adapter_deaf`, `s` | a dead adapter is named, not hidden, and the box recovers by itself |
| 5 | `m`, wait for `stopped answering`, `m` | one lost sensor does not stop the others |
| any, best by 6 | the TA pulls the cable | every key-off is a power cut; the next start says what it kept, cut and lost |
| 9 | `q` | the recap: every session of the log, each recovery's numbers |

Pull the cable by minute 6 at the latest: the reboot, the access point and the rerun take
about two minutes.

## Before Monday

- [ ] Rehearse it end to end on the Pi, with the phone on the access point
      (`demorehearse`).
- [ ] Pack the Pi, its USB-C charger and cable, the laptop, a phone, and the OBDLink LX.
      Bring the dongle even though the bench does not need it, as evidence of the car path.
