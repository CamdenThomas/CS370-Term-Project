# Evaluation report — carwatch

<!-- cspell:words soakreport faultscore raspberrypi expkill ondemand -->

Every number here can be rebuilt from the repository with the command named beside it.
Each table says whether its data is **live** (the Forester, through the OBDLink) or
**replay** (`obdsim` serving a recorded Forester drive on the bench). No number is synth.

## 1. Method and setup

| Item | Value |
| --- | --- |
| Box | Raspberry Pi 4 (RAM not recorded), one writable ext4 SD card for the OS, the log and the journal (`rofs` cut), PiRTC (DS3231) with a CR1220 cell |
| OS and kernel | `Linux raspberrypi 6.18.65+rpt-rpi-v8 #1 SMP PREEMPT Debian 1:6.18.65-1+rpt1 (2026-11-27) aarch64`; CPU clock `ondemand`, 600–1800 MHz |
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
| Sanitizers | not on the Pi: its kernel's 39-bit address space is below ASan's fixed allocator address (board `sanitizer`). In the arm64 Linux container (Debian 12, gcc 12.2.0, valgrind 3.19.0) on `9c672a1`, 2026-12-07: `make asan` passes; valgrind on all 27 C test binaries: 0 errors, 0 leaks. `make memcheck` still fails one assertion in `test_server`'s accept-pause case, under valgrind only (board `pause`) |
| Car, adapter | 2008 Subaru Forester 2.5X, 140604 mi at the start; OBDLink LX (`ELM327 v1.4b`) over RFCOMM (`/dev/obd`, D-019), ISO 15765-4 CAN 11/500, 43 PIDs |
| **Soak** (live) | commit `c46423b`; T0 Sat 2026-12-05 09:55 MST to Mon 12-07 09:55 MST; 21 sessions, 5.41 running hours, 436022 records; `soak/logs/soak-20261205T165558Z/` |
| **Post-soak** (live) | the same box and build, kept in the car to 2026-12-08: sessions 21–31, 110 more running minutes; `soak/logs/post-soak-20261208/` (#309) |
| **Bench** (replay) | main `314dd19`, Tue 2026-12-08, the same Pi on a desk; `scripts/exp_kill.sh`, `exp_hog.sh`, `exp_batch.sh`, `exp_pull.sh`; `experiments/pi-20261208/` |
| Load generator | `exp_hog.sh`: 4 × `yes > /dev/null`, one per core, for the whole loaded run |

The soak's reports are `report/` (`tools/soakreport.py`) and `score/`
(`tools/faultscore.py` over `faults.csv` from `tools/faultlog.py`); `soak/README.md`,
"Monday morning", has the commands. Each bench run's report is
`tools/soakreport.py <run>/log -o <dir> --src replay` (`experiments/README.md`).

**What the 48 hours were.** The box is powered only while the key is on, so the 48 hours
hold 5.41 running hours: 1.07 h on Saturday, mostly driving; 4.09 h on Sunday, mostly
idling, parked, around the induced faults; and 0.25 h of Sunday-evening key-ons with no
samples, because the adapter had stopped answering (§7). The light (D-027) was fitted
only on 2026-12-09, after every run here, so "light" below is the state the supervisor
reported.

## 2. Latency / timing

Capture to durable is a sample's reply time to the `fsync` that holds it. storaged logs
each 5-minute interval's lag p50, p99 and max (`report/timing.csv`), not raw times, so a
whole-run percentile cannot be rebuilt, p95 was not logged, and the p99 target is judged
per interval. 655, 1048, 1310 and 1835 ms are histogram bucket bounds, not exact times.

| Path | Load | src | Intervals | p50 (median) | p99 median / worst | Over 2.5 s | max | Target ≤ 1.2 s / ≤ 2.5 s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| capture → durable, every interval | soak, no hog | live | 53 intervals | 655 ms (median of intervals) | not logged | 1048 ms median, 8388 ms worst; 11 over 2.5 s | 9702 ms | ≤ 1.2 s / ≤ 2.5 s (p50 / p99): p50 met, p99 MISSED |
| capture → durable, after a boot's first 5 min | soak, no hog | live | 42 intervals | 655 ms | not logged | 1048–2097 ms | 3613 ms | p99 met |
| capture → durable, bench idle | none | replay | 4 intervals (3 full, 1 partial) | 655 ms (median of intervals) | not logged | 1048 ms | 1050 ms | p50 and p99 met |
| capture → durable, bench loaded | 4 hogs | replay | 4 intervals (3 full, 1 partial) | 655 ms | not logged | 1048 ms | 1061 ms | p50 and p99 met |
| `kill -9` → detected | idle | | | | | | | not run (§7); the soak's two kills are in §6.2 |
| capture → durable | soak, in the car | live | 53 | 655 ms | 1048 / 8388 ms | 11 | 9702 ms | p50 met, p99 MISSED |
| capture → durable | post-soak drives | live | 17 | 655 ms | 1572 / 5242 ms | 6 | 6710 ms | p50 met, p99 MISSED |
| capture → durable | bench, idle | replay | 3 | 655 ms | 1048 / 2097 ms | 0 | 3396 ms | met |
| capture → durable | bench, 4 cores busy | replay | 4 | 655 ms | 1048 / 2097 ms | 0 | 3168 ms | met |

| Requests | src | Runs | Rate min / median | Reply p99 worst | Target ≥ 15/s |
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
start (DESIGN §3). The soak cannot say whether the target holds under a CPU hog.
`expbatch` (#165), which compares batch sizes on a replayed drive, is in §6.3.
start (DESIGN §3).

**Under load, the lag did not move.** With 4 hogs, one per core, the lag's p50 and p99
buckets were the same as idle (655 and 1048 ms), the worst lag 1061 ms against 1050, the
request rate 24.8/s in both, and the reply p99 49 ms against 40. Three limits: the
bench's logs start empty, so analyzed has nothing to rebuild and the boot-time misses
above are not exercised; the hogs ran at default priority on a replayed drive, not a
car on the road; and the lag buckets are coarse (655 to 1048 ms is one step), so a shift
under that step is invisible. `expbatch` (#165) is in §6.3.
| soak drives | live | 11 | 17.8 / 23.3 per s | 81 ms | met |
| bench idle; 4 cores busy | replay | 1; 1 | 24.8; 24.8 per s | 40; 49 ms | met |

**The misses are all at boot.** Each of the 17 live intervals over 2.5 s (11 in the soak,
6 after it) is the first 5 minutes of a session. In steady running the p99 stayed within
1048–2097 ms. Why is not established; boot-time I/O and analyzed rebuilding its
baselines from the whole log at start (DESIGN §3) are the suspects. The bench, on an
already-booted Pi with an empty log, missed in no interval, but its first interval was
still its slowest (§6.3). **A busy CPU changed nothing measurable:** the same p50, the same
p99 and the same request rate idle and with every core busy. The post-soak minimum rate,
10.2/s, is a window the adapter spent partly unconnected (`soak/README.md`), not a slow
poll. Detection after a `kill -9` is in §6.2.

**Boot to first sample** (live, 19 key-ons whose adapter answered at once): 23.3 / 28.0 /
46.0 s (min / median / max) after the kernel started, from each session's first sample
`mono_ns` (DESIGN §6). 18 of 19 are within DESIGN 8's 45 s; the firmware's time before
the kernel is not counted.

## 3. Resource footprint

![RSS per process over the soak, src live](../soak/logs/soak-20261205T165558Z/report/rss.png)

| Process | Soak (live): RSS first → last (KiB) | Slope (KB per running h) | CPU mean / max | Bench idle CPU (replay) | Bench, 4 cores busy |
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
| supervisor | 1744 → 1648 (max 1808) | −8.6 | 0.04 / 0.04 % | 0.05 / 0.07 % | 0.02 / 0.03 % |
| storaged | 1608 → 1588 (max 1668) | −0.5 | 0.22 / 0.22 % | 0.27 / 0.33 % | 0.13 / 0.15 % |
| obdd | 1480 → 1548 (max 1548) | −13.5 | 0.16 / 0.16 % | 0.14 / 0.17 % | 0.07 / 0.08 % |
| analyzed | 1784 → 1796 (max 2812) | −7.4 | 0.03 / 0.03 % | 0.04 / 0.05 % | 0.02 / 0.03 % |
| statusd | 1776 → 1856 (max 1856) | −11.8 | 0.00 / 0.00 % | 0.00 / 0.02 % | 0.00 / 0.02 % |
| all | | | 0.46 % | 0.50 % | 0.24 % |

Targets (DESIGN 8): slope < 100 KB per running hour; CPU each ≤ 10 % of a core, all ≤
25 %. All met. The soak column is `report/report.txt` (22 readings per process); the
bench columns are each run's report, with a heartbeat every minute (15 readings).

**Read the soak's footprint as a weak pass.** The supervisor reads RSS and CPU at each
start and then hourly, and only one session ran past an hour (Sunday's 97.6-minute idle,
boot 7). So the soak's CPU is that one hour of idling, and its RSS slope joins 21
sessions end to end, mostly comparing fresh starts. In that hour analyzed grew 1788 →
2812 KiB while every other process stayed within 30 KiB; whether it levels off, no run
was long enough to show. The bench adds per-minute readings: in 15 minutes idle every
process's RSS was flat, and with 4 hogs every process but obdd was flat. obdd's +192 KB/h
"MISSED" in the hog run is one step at start (1464 KiB at its first reading, a second in,
then 1592 KiB at all 14 after), not growth. The daemons used *less* CPU time under load
for the same work, most likely because `ondemand` clocks the cores up when they are busy;
that is a reading of the governor, not a measurement.

## 4. Domain metric

Detection against the ground truth we constructed (D-021), live, on Sunday 2026-12-06,
parked at idle (`soak/README.md`, "What ran on Sunday"): 4 MAF-connector unplugs
(**sensor**); 4 runs with the oil filler cap off (**airfuel**, scored as a small-leak
group: no manifold hose was safely reachable, and the cap moved the fuel trims only +1.5
to +4.7 points; a 3-minute breather-hose attempt is not scored, Camden 2026-12-07); no
cooling fault (Camden, 2026-12-06). Five per area was the target; four were run.

| Area | Induced | Caught | Named right | Median latency | Target ≥ 4 of 5 |
| --- | --- | --- | --- | --- | --- |
| sensor (MAF connector) | 4 | 1 | 1 | 21 s | MISSED |
| airfuel (oil cap, small leak) | 4 | 0 | 0 | — | MISSED |
| cool (cardboard) | 0 | — | — | — | none induced |

| Induced \ named | sensor | airfuel | cool | none |
| --- | --- | --- | --- | --- |
| sensor | 1 | 0 | 0 | 3 |
| airfuel | 0 | 0 | 0 | 4 |
| cool | 0 | 0 | 0 | 0 |

False alarms: 1 in 5.41 running hours = 1.85 per 10 h (target ≤ 1): MISSED. Source:
`score/score.txt` and `score/faults_scored.csv`. A fault counts as caught if an alert
*begins* between its start and 5 minutes after its end; the rules were merged before the
soak and none changed after the results. The post-soak drives add 110 minutes with no
fault and no new verdict.

- **The one catch.** MAF run 1 (13:20–13:30 MST) raised `alert area=sensor pid=0F
  why=pinned` at 13:20:22, 16 s after obdd's `mil_on dtc_count=1`. With the connector
  out, the ECU reported a fixed stand-in value (MAF 1.91 g/s, unmoving, against 2.2–2.3
  g/s that varied before), so no `pid_absent` was logged.
- **MAF runs 2–4 raised nothing**, and run 1's alert never cleared (no `clear
  area=sensor` in the log), so runs 2–4 began under a standing alert, and the rule counts
  only an alert that begins in a fault. Every run looked the same in the data: frozen MAF,
  long-term trim +14 to +15 %, idle up about 70 rpm. **Why it stayed silent is not
  established** (board `quiet`).
- **The false alarm** is `alert area=cooling` at 10:38:55 MST Saturday, in the first drive,
  in bin `r0/l1/c2`, ready 15 minutes earlier; it cleared Sunday at 11:00:11.
- **The check-engine light** lit by run 1 went out on Sunday between about 15:00 and 16:00
  (Camden, seen), during the adapter's silence (§7), so the log does not hold it.

## 5. Fault-injection results

One row per failure-table row (`docs/DESIGN.md` §4). Times are MST, Sunday 2026-12-06
unless marked; live excerpts are from the committed soak log (`tools/cwlog.py`).

| Failure (DESIGN §4) | Injected | Observed | Light | Log excerpt |
| --- | --- | --- | --- | --- |
| Bluetooth drops | dongle out 10 min, engine running, live, once | three timeouts and a failed reset, link lost 8 s after the first timeout; reconnected when it went back in | `running` → `waiting` → `running` | `12:26:06 link_lost reason=adapter_deaf`, `12:36:02 reconnected attempts=20` |
| Garbage or timeouts | not with `obdsim`; seen live in the pull above | `reply_bad` ×3, then `adapter_reset` | `running` until the link was lost | `12:25:58 reply_bad pid=0C kind=timeout`, `12:26:06 adapter_reset after=3 result=timeout` |
| A sensor unplugged | MAF connector, live, 4 times (§4) | `mil_on` each run, an alert in run 1 only; no `pid_absent` (stand-in value) | `running` | `13:20:06 mil_on dtc_count=1`, `13:20:22 alert area=sensor pid=0F why=pinned` |
| A child crashes | `kill -9` each child 20 times, replay (§6.2); obdd twice, live | 80 of 80 detected and restarted in about 1 s; live kill 1 could not restart (the ring deleted at SSH logout, §7) | `degraded` → `running` | `exp_kill.txt`, `kills.csv`; live `12:56:14 child_exit name=obdd signal=9` |
| Key-off and cable pulled | 20 USB-C pulls, replay; 30 key-offs, live | 50 of 50 `recovered`, 0 records and 0 bytes lost (§6.1) | `booting` at each start | `sessions.csv`: `prev_end` `recovered` |
| Power cut corrupts the root filesystem | the same 50 cuts | every boot came up; the kernel's ext4 lines were not collected | | |
| Clock invalid | not injected | every boot trusted: 0 records with an untrusted clock, live and replay | | `report.txt` |
| Bluetooth and Wi-Fi share a radio | Wi-Fi up all soak | reply p99 40–81 ms in every interval; a phone on the access point mid-drive not tested | | `reply p99 worst 81 ms` |
| **Not in §4: adapter deaf from the start** | found, not injected | 8 live boots, link open but no `ATZ` answer; only the journal shows it (§7) | `booting` throughout | journal: `connect_failed attempt=12 status=timeout` |

Not run: engine off with the key in ACC (`ecu_silent`), `obdd` hung by `SIGSTOP`,
`storaged` stalled by `SIGSTOP`, disk full or `fsync` error, `analyzed` killed mid-learning
compared with `analyzed --once`, a bad request to `statusd`, `kill -9` of the supervisor,
and undervoltage. Each is a row in DESIGN §4 with no evidence here.

## 6. Mechanism comparisons

### 6.1 Crash consistency (mechanism D)

| Cuts | Kind | src | Recovered | Records lost | Bytes truncated | Source |
| --- | --- | --- | --- | --- | --- | --- |
| 20 | USB-C cable pulled mid-session, on the bench | replay | 20 of 20 | 0 | 0 | `experiments/pi-20261208/pull` |
| 20 | `kill -9` of storaged mid-write | replay | 20 of 20 | 0 | 0 | `kill-20261208T204049Z` |
| 20 | soak key-offs | live | 20 of 20 | 0 | 0 | soak `report/sessions.csv` |
| 10 | post-soak key-offs | live | 10 of 10 | 0 | 0 | post-soak `report/sessions.csv` |

**Method.** `exp_pull.sh` starts the bench, waits a random 30–90 s and asks for the
cable; the cut lands at whatever point storaged's 1-second batch has reached, and nothing
aims it at an `fsync`. After each boot storaged scans the log, truncates a torn tail and
writes a boot record saying how the previous session ended. Recovery took 23 / 63 / 107 ms
(min / median / max, storaged start to its `recovered` line) over logs of up to 2.7 MB.

**Conclusion.** Committed records survived all 70 cuts. What this does not show: no cut
landed inside an `fsync` (0 bytes truncated each time), and the samples still in memory
waiting for the next commit are lost at every cut by design and are not counted, since
the cut's instant is known only to a person's reaction after the prompt. 20 pulls, not
the planned 50 (Camden, 2026-12-07).

### 6.2 Supervision (mechanism E)

`exp_kill.sh` killed each child with `kill -9` 20 times, 35 s apart (over the
supervisor's 30 s stable time, so each restart starts at the 1 s backoff), replay.
`tools/expkill.py` times each from the sender's own millisecond log lines.

| Child | Trials | Detect p50 / max | Back up p50 / max | Reading again p50 / max | Box during | Supervisor fds | Child fds |
| --- | --- | --- | --- | --- | --- | --- | --- |
| obdd | 20 | 1 / 2 ms | 1003 / 1004 ms | 1206 / 1210 ms | degraded → running | +0 | 5 every start |
| storaged | 20 | 1 / 2 ms | 1004 / 1005 ms | — | degraded → running | +0 | 6 |
| analyzed | 20 | 1 / 2 ms | 1003 / 1004 ms | — | degraded → running | +0 | 3 |
| statusd | 20 | 1 / 3 ms | 1004 / 1005 ms | — | degraded → running | +0 | 4 |

**Conclusion.** Against DESIGN 8: detection ≤ 100 ms, met (3 ms worst); no descriptor
leak, met (the supervisor held 7 before and after every kill, each child the same count
at every start). "Back up" is the 1 s backoff itself. No restart storm in 80 kills. The
soak's live kills agree once and show the limit once: kill 2 restarted in 1 s; kill 1
restarted, but the restarted obdd found no ring, because an SSH logout had deleted it
(§7), and the storm guard held it at a 5-minute retry (`child_failed`).

### 6.3 Write batching and `fsync` discipline (mechanism D, `expbatch`)

The same replayed Forester drive (`replay`, not `synth`) through `obdd` and `storaged` on
a Pi 4's SD card, 10 minutes per setting, one after another: one `fsync` per sample, per
second (D-035) and per ten seconds. Lance's Pi (`carwatch`), 2026-12-09, from
`scripts/exp_batch.sh`; data in `soak/logs/bench-batch-20261209T224645Z/`. All three
saw 14907 to 14921 samples.

| Batch | Commits per 5 min | `fsync` p50 / p99 (ms), two 5-min intervals | Card writes in 10 min (per hour) | Written per byte stored | Lag p99 (ms) | Source |
| --- | --- | --- | --- | --- | --- | --- |
| per sample | ~7450 | 10.2 / 14.3 and 10.2 / 14.3 | 258.5 MB (1551 MB) | 75.8× | 32 | `per-sample/` |
| 1 s (D-035) | ~288 | 10.2 / 14.3 and 10.2 / 16.4 | 13.7 MB (82 MB) | 14.6× | 1048 | `1s/` |
| 10 s | 31 | 12.3 / 12.9 and 12.3 / 15.0 | 3.1 MB (19 MB) | 3.7× | 10485 and 10057 | `10s/` |

Card writes are the sectors `/sys/block/mmcblk0/stat` counted, so they include anything
else the Pi wrote; "per byte stored" divides them by storaged's own `bytes` over the same
two intervals, so it is an upper bound on write amplification.

**Conclusion: one second was a defensible choice, not a proven optimum.** DESIGN §8 asks
of it at most one second lost and at most a fifth of per-sample's bytes. It wrote 5.3 %
of them (19× fewer, 26× fewer `fsync`s) and its lag p99 was 1048 ms, so a cut loses about
a second of samples at p99. One interval's worst lag was 1678 ms, so "≤ 1 s" holds at
p99, not at the maximum. The 10 s setting wrote another 4.4× less, for 10 times the
exposure (lag p99 about 10 s), so a cut loses up to about ten seconds, and DESIGN §5
already says longer batches lose warm-up at each cold-start reset. DESIGN §5 expected
per-record `fsync` to cost about 20× the `fsync` count; the measured ratio is 26×.

**What this does not show.** The `fsync` p50s do not separate the settings: the
histogram's buckets are coarse (10239 and 12287 µs are bucket bounds), so per-call cost
looks the same for 1 and for 64 or 512 samples. Records lost per power cut were **not
measured**: the "exposure" above is the lag, a bound inferred from it, not a counted loss;
the 20 key-offs in §6.1 ran at 1 s only. There is one trial per setting and two intervals
each, and no wear figure: bytes per hour is not a card lifetime.

Mechanisms B and F were declined (no sensor of our own), so they have no comparison here.
`exp_batch.sh` ran obdd and storaged alone for 10 minutes per setting on the Pi's SD card,
replay, about 14900 samples each. Bytes are the card's written sectors from
`/sys/block/mmcblk0/stat`, which include anything else the Pi wrote meanwhile.

| `fsync` every | Commits | `fsync` p50 / p99 per interval | Card bytes per hour | Card bytes per log byte | Capture → durable p50 / p99 |
| --- | --- | --- | --- | --- | --- |
| sample | 14913 | 7.2 ms / 33–41 ms | 1.56 GB | 76 | 20 ms / 114–655 ms |
| 1 s (D-035) | 572 | 8–12 ms / 41–786 ms | 82 MB | 15 | 655 ms / 1048–2097 ms |
| 10 s | 62 | 14–16 ms / 758–2387 ms | 21 MB | 4 | 5.2–6.3 s / 10.5–12.6 s |

**Conclusion.** One second is the right trade on this card. Per-sample commits wrote 19
times the 1-second bytes (target: 1 s at most ⅕, met) for the same drive, which is SD
wear. Ten seconds cuts the bytes by four but leaves up to about 12 s of samples at risk
at every key-off. DESIGN 8's other half, "1 s: ≤ 1 s lost", is **not shown**: a sample's
p99 wait to durability reached 2.1 s, and the loss per cut was not measured (§6.1). Every
run's first 5-minute interval was its slowest (1 s: `fsync` max 1.96 s and lag p99
2097 ms, then 47 ms and 1048 ms), the same pattern as the soak's boots (§2). Mechanisms B
and F were declined (no sensor of our own), so they have no comparison.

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
**The adapter went deaf, and the box did not say so.** The soak's last sample is Sunday
14:48:02 MST, at the key-off after the last MAF run, when the adapter was answering every
request. At each of the next 8 key-ons (Sunday 15:01 to Monday 11:25) the Bluetooth link
to the OBDLink LX opened, but the adapter answered no `ATZ`; obdd retried every 30 s.
Unplugging it and plugging it back in on Monday fixed it (obdd connected at 11:30:10).
The adapter is powered from the port's always-on pin, so a key cycle never resets it. The
cause is not established: no photo of its lights and no raw replies were taken. So the soak's
sensor data ends 19 h before its end; the box stayed `booting`, which means "starting
up", not "the adapter is not answering"; and the log holds nothing of it, since
`connect_failed` goes to the journal only. Two post-soak key-ons (2026-12-08 12:19 and
12:28 MST) also timed out, the second connecting by itself at 12:31:29 at 13.8 V; whether
the engine was running before that was not recorded. A dongle that goes silent while
running is reported (`link_lost reason=adapter_deaf`); one silent from the start is not
(board `silence`, after the demo, Camden 2026-12-07).

**Five hours of normal, one car.** The baseline learned from 5.41 running hours, 1.45 of
them before the first fault: not the day of normal driving the plan asked for, and far
from the weeks trends would need (DESIGN §3 keeps trends out of the claim). Every number
is from the Forester; nothing here says how the rule would do on the CR-V (D-022).

**The faults were few, small and parked.** Cooling was not induced; air/fuel only as a
small oil-cap leak; 4 runs per area, not 5, all at idle. So 0/4 on air/fuel says the rule
missed a small leak at idle, not that it misses vacuum leaks, and 1/4 on sensor is mostly
an open question (board `quiet`).

**The bench is replay.** §2's loaded run, §3's minute-by-minute footprint and all of §6
come from `obdsim` serving a recorded drive on a desk, not the car. They measure our
processes, the ring, the SD card and the supervisor, not the adapter or the Bluetooth
link. Each was one run of 10–15 minutes per setting.

**Not measured.** The firmware's part of boot time; samples lost per cut;
the §5 rows listed as not run; analyzed's RSS over a drive longer than an hour; the Pi's
RAM size. The bench's `supervisor.out` files are not committed (`experiments/README.md`),
so §6.2's table is rebuilt from the Pi's copy, not the repository.

**A deployment bug the soak found.** The login manager's `RemoveIPC` deletes a user's
shared memory when that user's last session ends; carwatch runs as that user, so an SSH
logout deleted the ring, and obdd could not restart after the soak's kill 1. It was fixed
by hand on Sunday at 12:51 (`loginctl enable-linger camden`); since #298
`scripts/install.sh` enables linger itself (board `linger`).

**No light during the measurements.** The tri-color light arrived after the soak and the
bench experiments and was fitted on 2026-12-09 (DESIGN §6). "Light" above is the state the
supervisor reported, which would have driven it.
