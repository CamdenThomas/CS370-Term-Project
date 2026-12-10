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
| Sanitizers | not on the Pi: its kernel's 39-bit address space is below ASan's fixed allocator address (board `sanitizer`). In the arm64 Linux container (Debian 12, gcc 12.2.0, valgrind 3.19.0) on `9c672a1`, 2026-12-07: `make asan` passes; valgrind on all 27 C test binaries: 0 errors, 0 leaks. `make memcheck` still fails one assertion in `test_server`'s accept-pause case, under valgrind only (board `pause`) |
| Car, adapter | 2008 Subaru Forester 2.5X, 140604 mi at the start; OBDLink LX (`ELM327 v1.4b`) over RFCOMM (`/dev/obd`, D-019), ISO 15765-4 CAN 11/500, 43 PIDs |
| **Soak** (live) | commit `c46423b`; T0 Sat 2026-12-05 09:55 MST to Mon 12-07 09:55 MST; 21 sessions, 5.41 running hours, 436022 records; `soak/logs/soak-20261205T165558Z/` |
| **Post-soak** (live) | the same box and build, kept in the car to 2026-12-08: sessions 21–31, 110 more running minutes; `soak/logs/post-soak-20261208/` (#309) |
| **Bench** (replay) | main `314dd19`, Tue 2026-12-08, the same Pi on a desk; `scripts/exp_kill.sh`, `exp_hog.sh`, `exp_batch.sh`, `exp_pull.sh`; `experiments/pi-20261208/` |
| **Bench, repeated** (replay) | Lance's Pi 4 (hostname `carwatch`, its own SD card, no clock module), from main `e63cc91`, Wed 2026-12-09: `exp_hog.sh` and `exp_batch.sh` again; `soak/logs/bench-hog-20261209T221019Z/`, `soak/logs/bench-batch-20261209T224645Z/` (§6.4) |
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
| capture → durable | soak, in the car | live | 53 | 655 ms | 1048 / 8388 ms | 11 | 9702 ms | p50 met, p99 MISSED |
| capture → durable | post-soak drives | live | 17 | 655 ms | 1572 / 5242 ms | 6 | 6710 ms | p50 met, p99 MISSED |
| capture → durable | bench, idle | replay | 3 | 655 ms | 1048 / 2097 ms | 0 | 3396 ms | met |
| capture → durable | bench, 4 cores busy | replay | 4 | 655 ms | 1048 / 2097 ms | 0 | 3168 ms | met |

| Requests | src | Runs | Rate min / median | Reply p99 worst | Target ≥ 15/s |
| --- | --- | --- | --- | --- | --- |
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

### 6.4 The bench repeated on a second Pi

Lance ran `exp_hog.sh` and `exp_batch.sh` again on his own Pi 4 and SD card on 2026-12-09,
replay, one trial per setting (§1). His runs agree with §2, §3 and §6.3: 24.8 requests/s
idle and with 4 hogs; capture to durable in the 655 / 1048 ms buckets (p50 / p99) in
both; total CPU halved under the hogs, 0.47 → 0.24 % against 0.50 → 0.24 %; 82 MB of card
writes per hour at 1 s; and 75.8×, 14.6× and 3.7× written per byte stored per sample, per
second and per 10 s, against 76, 15 and 4. The one difference is `fsync` p99 at 1 s:
14.3–16.4 ms on his card against 41–786 ms on the box's, which points at the card, not
the method. Two Pis and two cards, one trial each, give the same conclusions.

## 7. Limitations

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
