# Evaluation report — carwatch

<!-- cspell:words soakreport faultscore raspberrypi -->

> **STATUS: M5 DRAFT, the soak's numbers in (2026-12-07), for both partners' review.**
> 3–4 pages. "Adjectives
> are not measurements."
> Claude can generate plausible code; it cannot fake your understanding of your own
> measurements — which is why the defense draws so heavily on this document. Every
> number in here must be one you can reproduce while someone watches.

## 1. Method and setup

Hardware, kernel version, build flags, what was running, how load was generated,
how many trials. Enough for a TA to re-measure.

**Every figure states whether its data is live, replay, or synth.** No exceptions.

| Item | Value |
| --- | --- |
| Box | Raspberry Pi 4 (RAM not recorded at the start), one writable ext4 SD card for the OS, the log and the journal (`rofs` cut), PiRTC (DS3231) with a CR1220 cell |
| OS and kernel | `Linux raspberrypi 6.18.65+rpt-rpi-v8 #1 SMP PREEMPT Debian 1:6.18.65-1+rpt1 (2026-11-27) aarch64` |
| Commit | `c46423b`, clean tree, building the same as the merged main `4186c81` |
| Build | `make`: `-std=c17 -Wall -Wextra -Werror -Wshadow -Wconversion -Wvla -O2 -g` |
| Sanitizers | not on the Pi: its kernel's 39-bit address space is below ASan's fixed allocator address (board `sanitizer`). In the arm64 Linux container (Debian 12, gcc 12.2.0, valgrind 3.19.0) on `9c672a1`, 2026-12-07: `make asan` passes; valgrind on all 27 C test binaries: 0 errors, 0 leaks. `make memcheck` still fails: one assertion in `test_server`'s accept-pause case, which lowers the descriptor limit that valgrind emulates, fails under valgrind only (board `pause`) |
| Car | 2008 Subaru Forester 2.5X, 140604 mi at the start |
| Adapter | OBDLink LX (`ELM327 v1.4b`) over RFCOMM (`/dev/obd`, D-019), ISO 15765-4 CAN 11/500, 43 PIDs |
| Data source per section | live for the soak: its log holds 436022 records, all `live`. `replay` for the bench rows (CPU hog, §2 and §3), each marked in its own table |
| Load generator | the soak: none. The bench (`scripts/exp_hog.sh`, 2026-12-09, `soak/logs/bench-hog-20261209T221019Z/`): 4 copies of `yes > /dev/null`, one per core, for 15 minutes, after a 15-minute idle run |
| Bench box | Lance's Pi 4 (hostname `carwatch`, 1847 MB, kernel `6.18.65+rpt-rpi-v8`, no RTC), not the soak's Pi, running `obdsim` on a Forester drive from `captures/forester/20261028T220659.957`, built from `main` at `e63cc91` |
| Soak window | T0 Sat 2026-12-05 09:55 MST to Mon 12-07 09:55 MST; records 16:55:52Z on 12-05 to 18:25:15Z on 12-07; 21 sessions, 5.41 running hours |

Every soak number below comes from `soak/logs/soak-20261205T165558Z/`: the start record
(`start.txt`), the raw log (`log/`) and phone notes (`notes.txt`), and what the tools
derive from them (`report/` by `tools/soakreport.py`, `score/` by `tools/faultscore.py`
over `faults.csv` from `tools/faultlog.py`). The commands that rebuild them are in
`soak/README.md`, "Monday morning".

**What the 48 hours were.** The box was powered only while the key was on, so the 48 hours
hold 5.41 running hours (`sessions.csv`). Saturday 12-05 gave 1.07 h, mostly driving.
Sunday 12-06 gave 4.09 h with data, mostly idling, parked, around the induced faults.
Seven later key-ons on Sunday afternoon and evening add 0.25 h with no samples, because
the adapter had stopped answering (§7). The light (D-027) was never fitted, so "light"
below is the state the status socket reported.

## 2. Latency / timing
>
> Distributions, not just means. Under both idle and loaded CPU.

- OBD reply arrival (tty read) → durable in the log: p50 / p95 / p99 / max, idle and loaded

| Path | Load | src | n | p50 | p95 | p99 | max | Target (DESIGN 8) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| capture → durable, every interval | soak, no hog | live | 53 intervals | 655 ms (median of intervals) | not logged | 1048 ms median, 8388 ms worst; 11 over 2.5 s | 9702 ms | ≤ 1.2 s / ≤ 2.5 s (p50 / p99): p50 met, p99 MISSED |
| capture → durable, after a boot's first 5 min | soak, no hog | live | 42 intervals | 655 ms | not logged | 1048–2097 ms | 3613 ms | p99 met |
| capture → durable, bench idle | none | replay | 4 intervals (3 full, 1 partial) | 655 ms (median of intervals) | not logged | 1048 ms | 1050 ms | p50 and p99 met |
| capture → durable, bench loaded | 4 hogs | replay | 4 intervals (3 full, 1 partial) | 655 ms | not logged | 1048 ms | 1061 ms | p50 and p99 met |
| `kill -9` → detected | idle | | | | | | | not run (§7); the soak's two kills are in §6.2 |

| Requests | src | Drives | Rate per drive, min / median | Reply p99, worst | Target |
| --- | --- | --- | --- | --- | --- |
| obdd's Mode 01 requests | live | 11 | 17.8 / 23.3 per s | 81 ms | ≥ 15/s per drive: met |
| obdd's requests, bench idle | replay | 1 | 24.8 / 24.8 per s | 40 ms | met |
| obdd's requests, bench with 4 hogs | replay | 1 | 24.8 / 24.8 per s | 49 ms | met |

Source: the timing block of `report/report.txt` and `report/timing.csv`, from storaged's
and obdd's stats events, one every 5 minutes; the bench rows from
`bench-hog-*/{idle,hog}/`. storaged logs each interval's lag p50, p99
and max, not raw times, and a whole-soak percentile cannot be rebuilt from them. So the
p99 target is judged on every interval, and p95 was not logged. The lag histogram's
buckets are coarse: 655, 1048, 1310 and 1835 ms are bucket bounds, not exact times. A
histogram figure would show those buckets, not the lag's shape, so there is none.

**The misses are all at boot.** The 11 intervals over 2.5 s are the first 5 minutes of
each of the 11 boots that logged stats. In steady running the p99 stayed within
1048–2097 ms. Why the first minutes are slow is not established. The likely suspects,
unmeasured, are boot-time I/O and analyzed rebuilding its baseline from the whole log at
start (DESIGN §3).

**Under load, the lag did not move.** With 4 hogs, one per core, the lag's p50 and p99
buckets were the same as idle (655 and 1048 ms), the worst lag 1061 ms against 1050, the
request rate 24.8/s in both, and the reply p99 49 ms against 40. Three limits: the
bench's logs start empty, so analyzed has nothing to rebuild and the boot-time misses
above are not exercised; the hogs ran at default priority on a replayed drive, not a
car on the road; and the lag buckets are coarse (655 to 1048 ms is one step), so a shift
under that step is invisible. `expbatch` (#165) is in §6.3.

## 3. Resource footprint
>
> CPU and RSS per process, at steady state and **over the full soak**. The hourly
> heartbeats give you this series for free — plot it.

Every heartbeat carries each process's RSS and its `utime` + `stime` from
`/proc/<pid>/stat`, so CPU is a series too, idle and under a CPU hog.

[figure: RSS vs. time, all processes, every session of the 48 h key-cycle window (D-023):
`tools/soakreport.py`'s `rss.png`]

| Process | Readings | RSS first → last (KiB) | RSS slope (KB per running hour) | CPU mean / max (%) | Met? |
| --- | --- | --- | --- | --- | --- |
| supervisor | 22 | 1744 → 1648 (max 1808) | −8.6 | 0.04 / 0.04 | met |
| storaged | 22 | 1608 → 1588 (max 1668) | −0.5 | 0.22 / 0.22 | met |
| obdd | 22 | 1480 → 1548 (max 1548) | −13.5 | 0.16 / 0.16 | met |
| analyzed | 22 | 1784 → 1796 (max 2812) | −7.4 | 0.03 / 0.03 | met |
| statusd | 22 | 1776 → 1856 (max 1856) | −11.8 | 0.00 / 0.00 | met |
| all | | | | 0.46 mean | met |

Targets (DESIGN 8): slope < 100 KB per running hour; CPU each ≤ 10 %, all ≤ 25 %. Copied
from `report/report.txt` as printed, src `live`, idle; figure `report/rss.png`.

**The bench, idle and under 4 hogs** (src `replay`, 15 minutes each, read every minute,
so 14 CPU intervals a run instead of the soak's one):

| Process | RSS idle / hogs (KiB, first = last) | CPU mean idle / hogs (%) | CPU max idle / hogs (%) |
| --- | --- | --- | --- |
| supervisor | 1812 / 1744 | 0.05 / 0.02 | 0.07 / 0.03 |
| storaged | 1580 / 1612 | 0.26 / 0.13 | 0.30 / 0.15 |
| obdd | 1468 / 1488 | 0.12 / 0.07 | 0.15 / 0.08 |
| analyzed | 1736 / 1740 | 0.03 / 0.02 | 0.05 / 0.03 |
| statusd | 1860 / 1852 | 0.00 / 0.00 | 0.02 / 0.02 |
| all | | 0.47 / 0.24 | |

No process grew in either run (slope +0.0 KB per hour), and every target was met. **Total
CPU was half as large under the hogs, and why is not established.** Whether the frequency
governor ramps the clock under load, so the same work costs fewer CPU milliseconds, was
not checked. Fifteen minutes cannot show a slow leak, so this is a floor on the soak's
evidence, not a replacement for it.

**Read these as a weak pass.** The supervisor logs each process's RSS and CPU at its
start and then hourly, and only one session ran past an hour: Sunday's 97.6-minute idle
around the oil-cap runs (boot 7). So:

- **CPU** is a difference between two readings of the same process, and the only such
  pair is that hour. Mean and max are both that one hour of idling, not 48 hours and not
  driving.
- **The RSS slope** joins 21 sessions end to end. 21 of each process's 22 readings are
  taken a second after start, so the slope mostly compares fresh starts. It cannot
  see growth inside a long run, because every key-off resets it.
- **That one hour shows growth in analyzed:** 1788 → 2812 KiB (+1024 KiB) from 10:44 to
  11:44 MST on 12-06, while every other process stayed within 30 KiB. Whether analyzed
  levels off or keeps growing over a longer drive, the soak cannot say (§7).

A flat line here is the whole point. A device that leaks for 48 hours and happens not
to die has not passed the soak; it has outrun it.

## 4. Domain metric
>
> The one the product lives or dies by.

Detection against the ground truth we constructed (D-021): for each induced fault, was it
flagged, how fast, and was the fault area named right, as a confusion matrix over fault
areas, with the false-positive rate called out
separately because a monitor that cries wolf twice gets unplugged.

**What was induced** (Sunday 2026-12-06, parked at idle; `soak/README.md`, "What ran on
Sunday 2026-12-06"):

- **sensor:** 4 MAF-connector unplugs.
- **airfuel:** 4 runs with the oil filler cap off, scored as a small-leak group. With no
  manifold hose safely reachable, no full vacuum leak was induced. The cap moved the fuel
  trims only +1.5 to +4.7 points (Camden, 2026-12-06). A 3-minute breather-hose attempt
  is not scored (Camden, 2026-12-07).
- **cool:** none (Camden, 2026-12-06).

Five per area was the target (DESIGN 8). Four is what was run.

| Area | Induced | Caught | Named right | Median latency (s) | Target ≥ 4 of 5 |
| --- | --- | --- | --- | --- | --- |
| sensor (MAF connector) | 4 | 1 | 1 | 21 | MISSED |
| airfuel (oil cap, small leak) | 4 | 0 | 0 | — | MISSED |
| cool (cardboard) | 0 | — | — | — | none induced |

| Induced \ named | sensor | airfuel | cool | none |
| --- | --- | --- | --- | --- |
| sensor | 1 | 0 | 0 | 3 |
| airfuel | 0 | 0 | 0 | 4 |
| cool | 0 | 0 | 0 | 0 |

False alarms: 1 in 5.41 running hours = 1.85 per 10 h (target ≤ 1): MISSED. Source:
`score/score.txt` and `score/faults_scored.csv`, from `tools/faultscore.py` over
`faults.csv` (`tools/faultlog.py`) and the soak's log, src `live`. A fault counts as
caught if an alert *begins* between its start and 5 minutes after its end. The rules were
merged before the soak and are in the tool's docstring; none changed after the results.

**What the log shows behind each number:**

- **The one catch.** MAF run 1 (13:20–13:30 MST) raised `alert area=sensor pid=0F
  why=pinned` at 13:20:22, 16 s after obdd's `mil_on dtc_count=1`. PID 0F is intake air
  temperature, whose sensor sits in the MAF connector. With the connector out, the ECU
  reported a fixed stand-in value: MAF 1.91 g/s, unmoving, against 2.2–2.3 g/s that
  varied before. No `pid_absent` was logged, because the PIDs kept answering.
- **MAF runs 2–4 raised nothing**, and the run-1 alert was never cleared: the log holds
  no `clear area=sensor` at all. So runs 2–4 began under a standing alert, and the rule
  counts only an alert that begins in a fault. Every run looked the same in the data:
  frozen MAF, long-term trim to +14 to +15 %, idle up about 70 rpm. analyzed restarted at
  each key cycle between runs and rebuilt its baselines from the whole log. **Why it
  stayed silent is not established** (board `quiet`).
- **The oil cap** moved the fuel trims only +1.5 to +4.7 points, a small leak by
  design of what could be reached. No `airfuel` alert was raised.
- **The false alarm** is `alert area=cooling` at 10:38:55 MST on Saturday 12-05, during
  the first drive after the start, in bin `r0/l1/c2`, which had become ready 15 minutes
  earlier. It cleared on Sunday at 11:00:11, about 1.1 running hours later.
- **The check-engine light**, lit by MAF run 1, went out on Sunday between about 15:00
  and 16:00 MST (Camden, seen, not logged). That was during the adapter's silence (§7),
  so the log does not hold the `mil_on` change.
- **Five hours is little normal.** analyzed had 5.41 running hours in all, about 1 h of
  it Saturday's driving, and the first fault came after 1.45 of them (`stats.csv`). The
  plan asked for a day of normal driving first (DESIGN 8).

## 5. Fault-injection results
>
> For each failure mode in the design document's table: what we injected, what the
> system did, and **the log excerpt proving it**.

One row per failure-table row (`docs/DESIGN.md` §4). A row that cannot be injected says
why, here.

| Failure (DESIGN §4) | How we inject it | Expected event | Observed | Light (D-027) | Log excerpt |
| --- | --- | --- | --- | --- | --- |
| Bluetooth drops | pull the dongle for 10 min, engine running | `link_lost`, `reconnected` | done once, 12-06 12:25–12:35 MST: three timeouts and a failed reset, then the link declared lost 8 s after the first timeout; reconnected at 12:36:02, the dongle having gone back in during 12:35 (the notes give the minute) | `running` → `waiting` → `running` | `12:26:06 link_lost reason=adapter_deaf`, `12:36:02 reconnected attempts=20` |
| Garbage or timeouts | `obdsim` serving bad replies (`synth`) | `reply_bad`, `adapter_reset` | not run with `obdsim`; seen live in the dongle pull above | `running` until the link was lost | `12:25:58 reply_bad pid=0C kind=timeout`, `12:26:06 adapter_reset after=3 result=timeout` |
| Engine off, key in ACC | key to ACC | `ecu_silent` | not run (§7) | | |
| A sensor unplugged | unplug one engine sensor, engine running (lights the CEL) | `pid_absent`, `mil_on`, `pid_present`; `alert area=sensor` | MAF connector, 4 times (§4): `mil_on` each run, an alert in run 1 only. No `pid_absent`: the ECU kept answering with a stand-in value | `running` throughout | `13:20:06 mil_on dtc_count=1`, `13:20:22 alert area=sensor pid=0F why=pinned` |
| `obdd` hangs with the link up | `SIGSTOP` `obdd` for 30 s | `box_state to=waiting`, then `to=running` once it is resumed | not run (§7) | | |
| A child crashes | `kill -9` each child, 20 times | `child_exit`, `child_start` | obdd only, twice. Kill 2: restarted in 1 s, reading again 7 s after the kill. Kill 1: restarted in 2 s, but the ring was gone (deleted at SSH logout, §7), so obdd exited 7 times and was held at a 5-minute retry until the 12:52 key cycle | `degraded` → `running` (kill 2); `degraded`/`waiting` for 7 min (kill 1) | `12:56:14 child_exit name=obdd signal=9`, `12:56:15 child_start name=obdd start=2`; kill 1: `12:45:35 child_failed name=obdd exits=5 window_s=60 retry_s=300` |
| Ring consumer stalls | `SIGSTOP` `storaged` for 5 min | `ring_backlog`, then `child_exit name=storaged` and `child_start` | not run (§7) | | |
| Power cut mid-write | pull the USB-C cable, engine running, 50 times | `recovered` | cable pulls not run (§7); every key-off below is a cut | | |
| Disk full; `fsync` error | log directory on a small loop-mounted filesystem, filled | `fsync_failed`; `events_lost` if a batch held events | not run (§7) | | |
| `analyzed` killed mid-learning | `kill -9` `analyzed` during a drive | at restart, the same verdicts as `analyzed --once` over the same log | not run; analyzed was cut by every key-off and rebuilt at the next boot, but its verdicts were not compared with `--once` (§7) | | |
| A bad or oversized request to `statusd` | a 5 KB header, a `..` path, a POST | 431, 400, 405; `request_refused` | not run (§7) | | |
| Supervisor dies | `kill -9` the supervisor | systemd restart, in the journal | not run (§7) | | |
| Clock invalid | boot without the clock module | `trusted=0 reason=no_rtc` in `/run/carwatch-clock.state` | not injected; every one of the 21 boots was trusted (0 records with an untrusted clock) | | `report.txt`: `records with an untrusted clock: 0` |
| Key-off and cable pulled | every key cycle of the soak; pull the USB-C | `recovered` at the next boot | 20 of 20 key-offs recovered, 0 records and 0 bytes lost (§6.1) | `booting` at each start | `sessions.csv`: `prev_end` `recovered` for boots 2–21 |
| Charger live with the engine off | leave the key in ACC | `ecu_silent`, nothing recorded | not run (§7) | | |
| Undervoltage | a weak charger | no event: `vcgencmd get_throttled`, read by hand | not read (§7) | | |
| Power cut corrupts the root filesystem | the 50 cable pulls above, then boot | boots; the kernel log shows any ext4 recovery (the root is writable: `rofs` cut) | 21 boots after 20 cuts, none failed; the kernel log's ext4 lines were not collected | | |
| Bluetooth and Wi-Fi share a radio | phone on the access point during a drive | reply p99 in the heartbeat | Wi-Fi up all soak (home network or the box's access point); reply p99 40–81 ms in every interval. A phone on the access point during a drive was not tested | | `report.txt`: `reply p99 worst 81 ms` |
| **Not in §4: the adapter deaf from the start** | found, not injected | none planned | from Sun 15:01 to Mon 11:30 (8 boots) the RFCOMM link opened but the adapter answered no `ATZ`. Nothing reached the log: obdd's `connect_failed status=timeout` goes only to the journal. Unplugging the adapter and plugging it back in fixed it (§7) | `booting` for every one of those sessions | journal: `connect_failed attempt=12 status=timeout retry_ms=30000` |

All times are MST, Sunday 2026-12-06 unless marked; excerpts are from the committed log
(read with `tools/cwlog.py`), except the last row's, which is from the Pi's journal.

## 6. Mechanism comparisons
>
> Required by our menu choices. Present as experiments: method, data, conclusion.

### 6.1 Crash consistency (mechanism D)

N cable pulls mid-write with the engine running, plus every real key-off of the soak (each
one is a power cut): recovery outcome each time, bytes lost per trial.

| Trials | Kind | Recovered | Records lost (max / total) | Bytes truncated (max) | Source |
| --- | --- | --- | --- | --- | --- |
| not run (§7) | cable pulled, engine running | | | | `expcrash` (#60) |
| 20 | soak key-offs, src `live` | 20 of 20 | 0 / 0 | 0 | `report/sessions.csv`, `keycyc` (#151) |

Each key-off cut the Pi's power with storaged running, at whatever point its 1-second
batch had reached. Every following boot found the previous session's last batch
committed and nothing to truncate. That is 20 cuts, not the 50 the plan asked for, and
none was timed to land mid-`fsync`, so it shows recovery working, not its limits.
`report.txt`: `how each session's predecessor ended: first=1, recovered=20`, `lost at
recovery: 0 records, 0 bytes`.

### 6.2 Supervision (mechanism E)

`kill -9` each child N times: time to detection, time to recovery, what degraded in the
meantime, and proof that no file descriptor leaked across the restart.

| Child | Trials | Detect p50 / max (ms) | Back up p50 / max (ms) | Box during | fd leak | Source |
| --- | --- | --- | --- | --- | --- | --- |
| storaged | not run (§7) | | | | | `expkill` (#92) |
| obdd | 2, in the soak | not measured: the kill's instant was not logged | restarted 1 s (kill 2) and 2 s (kill 1) after the exit; kill 2's adapter session 6 s after its restart | `degraded`, then `running` | not checked | the soak's log, §5 |
| analyzed | not run (§7) | | | | | |
| statusd | not run (§7) | | | | | |

The soak's two kills show the supervisor's path working once each way. Kill 2 recovered
on its own. In kill 1 the restart itself worked, but the restarted obdd found no ring
and exited, and the restart-storm guard held it at a 5-minute retry (`child_failed`).
The ring was gone because an SSH logout had deleted it (§7). That is a deployment fault
the supervisor reported but could not repair.

### 6.3 Write batching and `fsync` discipline (mechanism D, `expbatch`)

The same `synth` stream through `storaged` on the Pi's SD card with one `fsync` per record,
per second (D-035) and per ten seconds: `fsync` latency p50 / p99, bytes written (from
`/sys/block/mmcblk0/stat`), and records lost per power cut. The conclusion says whether
D-035's one second was the right choice.

| Batch | `fsync` p50 / p99 (ms) | Bytes written per hour | Records lost per cut | Source |
| --- | --- | --- | --- | --- |
| per record | not run (§7) | | | `expbatch` (#165) |
| 1 s (D-035) | not run as an experiment; the soak ran this setting (§2, §6.1) | | 0 in 20 key-offs | |
| 10 s | not run (§7) | | | |

Without the comparison there is no conclusion on whether one second was the right choice.

Mechanisms B and F were declined (no sensor of our own), so they have no comparison here.

## 7. Limitations

> Plainly. Closes the loop on the constraints and substitutions declared in
> docs/DESIGN.md §7.

"An honest limitations section is worth more at the defense than a suspiciously perfect
results section, and we notice which one we are reading."

**The adapter went deaf, and the box did not say so.** The last sample is Sunday 14:48:02
MST, the key-off after the last MAF run, when the adapter was answering every request
(8155 of 8155 in its last full 5-minute interval). At each of the next 8 key-ons (Sunday
15:01 through 20:24, Monday 11:25), the Bluetooth link to the OBDLink LX opened but the
adapter answered no `ATZ`. obdd retried every 30 s for as long as the car was on. Nothing
was touched between 14:48 and 15:01 (Camden). On Monday, after the 48 hours, Camden
unplugged the adapter and plugged it back in, and obdd connected on its next retry, at
11:30:10. The adapter is powered from the OBD port's always-on pin, so a key cycle never
resets it. The cause is not established: no photo of its lights and no raw replies were
taken. So:

- the soak's sensor data ends at 14:48 on Sunday, 19 h before its end, and the
  post-fault drives, when the check-engine light went out, are missing;
- at every one of those 8 key-ons the box stayed `booting` (steady yellow), a state
  that means "starting up", not "the adapter is not answering";
- the log has no record of it at all: obdd's `connect_failed` goes to the journal only,
  so the gap shows only as sessions with 0 samples (`sessions.csv`, boots 14–21).

A dongle that goes silent *while running* is reported (§5: `link_lost
reason=adapter_deaf`). One that is silent *from the start* is not. The demo runs the
soak's build, so this stays as measured. Camden decided on 2026-12-07 to document it with
no code change before the demo. Reporting it is board `silence`, after the demo.

**Five hours of normal, one car.** The baseline learned from 5.41 running hours, about 1
of them Saturday's driving and 1.45 before the first fault. That is not the day of normal
driving the plan asked for, and nowhere near the weeks the trends would need (DESIGN §3
already keeps trends out of the claim). Every number is from the Forester. The CR-V is
not surveyed, and nothing here says how the rule or its thresholds would do on it
(D-022). No number in this report came from replay or synth: every record is `live`.

**The faults were few, small and parked.**

- Cooling was not induced.
- Air/fuel was induced only as a small oil-cap leak (+1.5 to +4.7 trim points), not a
  vacuum line.
- Each area had 4 runs, not 5, all at idle with the car parked.
- So 0/4 on air/fuel says the rule missed a small leak at idle, not that it misses
  vacuum leaks.
- 1/4 on sensor is mostly a question nobody has answered yet: run 1's alert never
  cleared, and runs 2–4 raised none (board `quiet`).

**What was not run.**

| Item | Where | Board |
| --- | --- | --- |
| `kill -9` 20 times per child | §6.2 | `expkill` #92 |
| 50 cable pulls | §6.1 | `expcrash` #60 |
| Batch-size comparison | §6.3 | `expbatch` #165 |
| The failure rows marked "not run" | §5 | |

`docs/PROCESS.md` counts `expcrash` and `expkill` as never-cut, and both stay open on the
board. The soak's 20 key-offs and 2 kills are partial evidence for D and E, not those
experiments.

**Thin footprint evidence.** CPU is one hour of idling, and the RSS slope mostly compares
fresh starts (§3). analyzed grew 1 MB in that hour, and no run was long enough to show
whether it levels off.

**Slow first minutes.** The capture-to-durable p99 missed 2.5 s only in the first 5
minutes after each boot (§2). The cause is unmeasured. Under 4 CPU hogs the bench's lag
did not move, but its logs start empty, so it does not exercise the rebuild.

**A deployment bug the soak found.** The login manager's `RemoveIPC` deletes a user's
shared memory when that user's last session ends. carwatch runs as that user, so an SSH
logout deleted the ring, and obdd could not restart after kill 1 (§6.2). It was fixed
by hand on the Pi on Sunday at 12:51 (`loginctl enable-linger camden`), during the soak
and before kill 2. Since then `scripts/install.sh` enables linger itself (board
`linger`, #291), so a fresh install does not have the bug; the soak ran without that fix.

**No light.** The tri-color light was never fitted. "Light" in §5 is the state the
supervisor reported, which would have driven it.
