# Design document — carwatch

<!-- cspell:words Kingbright -->

Camden Thomas and Lance Baron · CS 370, Colorado State University · M2, 2026-10-28; as
built at M5, 2026-12-08 (§11 lists what changed)

**User and problem.** Lance drives a 2015 CR-V daily, and nothing reads his engine's
sensors except a check-engine light that speaks only once something has failed. carwatch
is a box that boots at every key-on, records every Mode 01 sensor through a Bluetooth
OBD2 dongle, learns *this* car's normal, and flags behavior that leaves it before the
light would. It is also tested on Camden's 2008 Forester (D-022), which made the first
live capture on 2026-10-28 (`captures/forester/20261028T220659.957/`). **Claim (D-021):**
it learns the normal of the car it is installed in, flags behavior outside it and names
the likely fault area, with measured catch and false-alarm rates on faults we induce.

**Scope.** The product is a Raspberry Pi 4 on the owner's own USB-C charger, an OBDLink
LX dongle read over Bluetooth, and a phone page over the box's own Wi-Fi, with a clock
module and a tri-color light on the Pi's header. It is deliberately that small: the
engine's own sensors, 43 of them on the Forester, are the cooperating sensors, and every
key-off is a power cut that the storage layer is built to survive. Nothing is cut or wired
into the car, and nothing of ours is added to it: no sensor, battery, supercapacitor or
cooling. The TA agreed to this scope on 2026-10-28; §7 prices it.

*`D-###` cites an entry of our decision log, kept in git history
(`git show 8c09b3d:docs/DECISIONS.md`).*

## 1. Architecture

```text
OBD2 port -- OBDLink LX (Bluetooth Classic SPP, D-019); the Forester speaks CAN 11-bit/500 k
   ~~ RFCOMM ~~> BlueZ -> /dev/rfcomm0 -> /dev/obd
  obdd       Mode 01, one request outstanding; 20.7 replies/s measured (Mac, see below),
    |        request cycle p50 42 ms, p99 91 ms; rpm and load 2.6 Hz, each other PID 0.4 Hz
    | ring: SPSC in shared memory, 20.7 slots/s; refuse and count when full, never overwrite
    v
  storaged [D]  BEGIN..records..COMMIT, one fsync per second or 64 samples;
    ^           1.2 KB/s, about 4 MB per running hour -> 16 MB segments, ext4 on the SD card
    |           events from every daemon: one SEQPACKET Unix socket, a few per drive (D-042)
    | committed records only, read back from the log, about 1 s behind (D-031)
    v
  analyzed      bins -> baselines -> residuals -> trends -> area rule -> FSM; a few verdicts per drive
    v
  supervisor [E] fork/exec, hourly heartbeats, restart with backoff --GPIO--> light, 1-4 Hz
    ^  Unix socket /run/carwatch/ctl.sock, on demand (D-043)
                statusd: GET-only HTTP over a poll() loop; page, JSON, CSV -> phone (D-013, D-045)
power: the owner's USB-C charger -> Pi 4. It dies at key-off, so every key-off is a power cut.
```

Every rate above is from the first Forester capture (54 s, 1113 samples, one ECU
answering, no `NO DATA`, no errors), made by the Python logger (D-033) **on a Mac**, whose
Bluetooth stack is not the Pi's: on the Pi, BlueZ shares one radio with the Wi-Fi access
point (`btcoex`), so 20.7 replies/s was the target `obdd` had to reach there. On the Pi,
in the soak, it sustained a median 23.3 replies/s per drive (17.8 in the slowest drive)
with a reply p99 of at most 81 ms (EVALUATION §2). Every daemon is single-threaded;
each logs a heartbeat at start, hourly and at every state change. One reply is one
sample, one record and one analysis step. Queries
go to the supervisor, which asks the process holding the answer (D-043); `analyzed` never
reads a ring (D-031). `statusd` reads a *source* behind one function; today that source
is synthetic and every row it serves says `src=synth` (D-045), and the real one is a
client of the control socket.

## 2. Mechanism mapping

D and E are the committed pair (D-017). B and F stay declined: 21 samples a second never
stresses a ring, and there is no sensor of our own to drive by interrupt.

| Item | Component | Justification from the user's requirements | Measured by |
| --- | --- | --- | --- |
| D | `storaged`; `analyzed` rebuilds from its log | Power vanishes at every key-off and whenever the cable is pulled, yet the record and weeks of learned baselines must survive, and no baseline may learn a sample a cut later erased (D-031): append-only CRC'd records, 1 s commits, and baselines rebuilt from committed records alone (D-025, D-035) | 50 cable pulls mid-write; records lost per cut; recovery time |
| E | `supervisor`, `src/ipc/` | A recorder that dies silently harms an owner who thinks it is on duty. Analysis, the least trusted code, must not take capture or storage down; the page server, the only network code, must not either | `kill -9` each child 20×: detection, recovery, fd leaks |

**Two distinct sensors that cooperate (handout §3.1).** The coolant thermistor, the
intake-air thermistor, the ambient-air sensor, the manifold pressure sensor, the mass
air-flow sensor and the oxygen sensors are separate transducers; the ECU only carries
their readings, and the dongle relays them. They cooperate inside one pipeline: every
sample is binned by the rpm, load and coolant temperature current when it arrived, and
every diagnostic in §3 fuses at least two of them, so no reading means anything alone.
They are also polled unequally by our choice, not theirs: rpm and load every request
cycle, since the bin axes must be fresh, the rest in round robin (2.6 Hz against 0.4 Hz).
The TA agreed on 2026-10-28 that this satisfies §3.1 without a sensor of our own. "Both
sensors alive" (M2) is the committed live capture; "through the pipeline" (M3) is the same
sensors as committed records labeled `live`.

## 3. Analysis: how normal is learned and a fault area named

All our code (handout §3.3). Per committed sample, `analyzed` (1) bins by rpm × load ×
coolant temperature, so a cold idle is never compared with a warm cruise; (2) keeps
per-bin running mean and covariance (Welford), rebuilt from the log at every start; (3)
scores the Mahalanobis distance from the bin's baseline, which fires when a *partnership*
breaks; (4) fits Theil–Sen slopes of each area's residual across drives (one point per
drive: its mean d²/k over a minute or more of scored snapshots, against its wall time),
logged as a trend event and meant for the page but not part of the claim, since one week
of drives is not weeks of normal (Camden, 2026-12-02); (5) names the area by a rule we
write: the sensor group in the table below that carries most of the residual, with no
trained model (decided 2026-10-28); (6)
surfaces verdicts through a hysteresis-and-dwell state machine, and the phone page shows
the trends and statistics behind each one.

The Forester publishes every sensor below (`PID_SURVEY.md`); the CR-V is not yet
surveyed.

| Fault area (D-021) | Cooperating sensors (PIDs) | Signature | Induced by |
| --- | --- | --- | --- |
| Cooling | coolant 05, intake air 0F, ambient 46, load 04, speed 0D | warm-up slope or settled temperature off its bin's normal for the same ambient and load | cardboard over the radiator; not induced in the soak (Camden, 2026-12-06: in December cold it would likely go unseen) |
| Air/fuel | fuel trims 06 and 07, MAP 0B, MAF 10, rpm 0C, O2 15 and lambda 24 | long-term trim rising at idle with idle MAP, shrinking with load | a small vacuum line opened; in the soak, with no manifold hose safely reachable, the oil filler cap taken off at idle, scored as its own small-leak group (Camden, 2026-12-06) |
| Sensor/electrical | the failed PID and its usual partners; module voltage 42; at a cold start, coolant, intake air and ambient | one PID absent or flat while its partners move; after a long soak, one temperature off the other two | a sensor unplugged |
| Unknown | all | residual high, no area matches | — |

No row can be called by one threshold on one value: each compares sensors that normally
move together, inside one bin. Drives are ordered by `boot_id`, a cold soak is recognized
by coolant, intake air and ambient agreeing at key-on, and cross-drive trends wait until
wall time is trusted (§6). The first capture already shows the partnerships: parked and
warm, revved between 640 and 2970 rpm, coolant sat at 96–98 °C with intake air at 40 °C
and ambient at 19 °C, and long-term trim averaged −5 % against a mean manifold pressure of
22 kPa.

## 4. Failure-mode table

Log lines are `<process> <level> <event> key=value` with `src`; the table names the event.

| Component | Failure | Detection | Response | Log event |
| --- | --- | --- | --- | --- |
| adapter | Bluetooth drops | `read` 0/`EIO`, `POLLHUP` | reopen `/dev/obd` with backoff | `link_lost`, `reconnected` |
| adapter | garbage or timeouts | parse failure; timeout | 3 in a row: `ATZ`, then reopen | `reply_bad`, `adapter_reset` |
| adapter | engine off, key in ACC | `0100` gets `NO DATA` | poll `0100` every few s, record nothing | `ecu_silent` |
| adapter | silent from the start: the link opens but nothing answers `ATZ` (found in the soak, 2026-12-06) | each connect attempt times out | as built, obdd retries every 30 s while power lasts and the box stays `BOOTING`, a state that does not name it (board `silence`) | `connect_failed status=timeout`, in the journal only, not the log |
| ECU | a sensor unplugged or failed | 5 `NO DATA` in a row; or pinned or flat while its partners move; MIL on (PID 01) | mark absent or suspect, retry each minute. ECUs often substitute a value and light the CEL: not caught before the light | `pid_absent`, `pid_present`, `mil_on`; analyzed's `alert area=sensor` |
| `obdd` | hangs with the link up, or the car goes quiet | no new sample in 10 s (`SUP_QUIET_MS`) | the box leaves RUNNING and the light blinks yellow; obdd's own link handling retries | `box_state to=waiting` |
| any child | crash, `kill -9` | `waitpid` | restart with backoff; others run on; past 5 exits in 60 s, retry every 5 min | `child_exit`, `child_start`, `child_failed` |
| ring | consumer stalls | the ring over half full for 30 s | refuse and count; the supervisor restarts `storaged`; red | `ring_full` (obdd), `ring_backlog` |
| storaged | power cut mid-write (every key-off) | bad CRC or no `COMMIT` at boot | truncate the tail and the open batch (D-025) | `recovered` |
| storaged | disk full; `fsync` or write `EIO` | return values | drop the batch from the log, keep its ring slots, retry in 1 s; the ring fills, then red | `fsync_failed`, `events_lost` |
| analyzed | killed or cut mid-learning | — | nothing to repair: it keeps no state but the log, and rebuilds from it at start | its start line |
| `statusd` | a bad or oversized request | the parser's limits | 4xx, 431 or 503; capture unaffected | `request_refused` |
| supervisor | dies | systemd `Restart=always` | light freezes steady = "not running" | journal (persistent, on the SD card) |
| clock | wall time untrusted at boot (no clock module, or its backup lost) | `scripts/clock_boot.sh` cannot read or trust the module | run on `mono_ns`; records carry `WALL_UNTRUSTED` | `trusted=0` in `/run/carwatch-clock.state` |
| power | cable pulled, crank dip, or charger live at key-off | unclean end at the next boot; `0100` silent with power on | crash recovery (D); a silent ECU with power on is recorded, not a fault | `recovered`, `ecu_silent` |
| OS | power cut corrupts the root filesystem | boot fails | accepted (`rofs` cut, Camden, 2026-12-04): one writable ext4 SD card holds the OS, the log and the journal; ext4 replays its journal at boot and D recovers the log | journal and kernel log, on the SD card |
| radio | Bluetooth and Wi-Fi share one chip | reply p99 in the heartbeat | measure (`btcoex`) | heartbeat |

## 5. Storage and data

- **Format (D-034, `include/store/record.h`):** a 40-byte header (`magic`, `kind`, `seq`,
  `mono_ns`, `wall_ns`, `src`, flags, `boot_id`), a typed body, a CRC32 over both. Kinds:
  sample, begin, commit, boot, shutdown, event. A sample is 56 bytes and keeps the reply's
  raw bytes beside the decoded value. 16 MB segments, never rewritten: only the torn tail
  of the newest is truncated at boot. A `src` of 0 is invalid and refused at the ring
  (D-040).
- **Rates, measured:** 20.7 samples/s is 1.2 KB/s, about 4 MB per running hour; a 32 GB
  card holds years of two-hour days.
- **Retention (Camden, 2026-12-04, as built):** every segment is kept; nothing deletes or
  rolls up. The log is on the Pi's 16 GB SD card (Camden, 2026-12-04: no USB log disk in
  the box, since one knocked loose in the car stops the recording); at about 4 MB per
  running hour its free space holds thousands of running hours, far past the course; D-041's
  oldest-first deletion at 80 % full was never built. Text logs go to the journal, kept
  across boots on the same card (`Storage=persistent`, `scripts/rofs.sh journal`) and
  size-capped by journald.
- **fsync (D-035, `include/store/wal.h`):** commit every second; the 64-sample cap only
  bounds a replay burst, since live data brings 21 a second. A cut loses at most a second
  of signals that move over minutes; longer batches would lose warm-up at each cold-start
  reset; per-record `fsync` is about 20× the `fsync` count, and `expbatch` measures what
  that costs in wear.
- **Crash story (coded, `src/store/wal.c`, tested across `kill -9` so far; power-cut
  recovery is measured in §8):** at boot `storaged`
  scans the newest segment, verifies CRCs, keeps everything up to the last `COMMIT`,
  truncates the rest (undo is truncation: nothing is overwritten), and writes a boot batch
  saying whether the last session ended clean. Since power dies at every key-off, almost
  every session ends unclean, and the soak measures recovery on every key cycle. `analyzed`
  keeps no checkpoint: at start it rebuilds its baselines from the whole log through the
  live code path, so it knows exactly what the log holds (Camden, 2026-12-02, in place of
  D-025's A/B checkpoints; about 4 MB per running hour reads back in seconds).

## 6. The box: hardware and power

A Pi 4 with a 32 GB A2 microSD card and a clock module, in a small shell with one USB-C
port and one light; the OBDLink LX in the car's OBD2 port; the owner's own USB-C charger
and a short cable.
Nothing on the car is cut. Parts and connections: `HARDWARE.md`.

Power is the charger's: live when the car runs, dead at key-off. The box therefore boots
unattended at every start and loses power at every stop. There is no stored energy and no
clean shutdown; mechanism D is designed for exactly that. The box is SD-only: the
operating system, the log and the journal share one writable ext4 SD card, with no USB
stick. The read-only root (`rofs`) was cut on 2026-12-04 (Camden: it did not boot), so
ext4's own journal is what stands between a cut and the operating system. A clock module on
I2C keeps wall time while the box is off (`rtcspec`); without one, records carry
`WALL_UNTRUSTED`, time is monotonic within a boot and ordered across boots by `boot_id`,
and `analyzed` keeps learning bins but holds cross-drive trends. The clock is an Adafruit
PiRTC, a DS3231 that presses onto header pins 1–6, so the sealed box has nothing to
solder (Camden, 2026-12-02; fitted 2026-12-03, `rtc`). Its backup cell is a CR1220, sold
separately, not built in (`cell`): without it the module loses its time at every key-off,
and the next boot is marked `trusted=0 reason=rtc_unreadable` (measured 2026-12-03).
With the cell every record carries real wall time, parked gaps
included, and the soak's calendar is the log itself. A written key-on and key-off log is
kept anyway, as a witness and as the fallback if the clock is not fitted, cross-checked
against counters the car keeps across key cycles: warm-ups (PID 30), distance (31) and
engine run time (1F this start, 4E since codes cleared). OBD2 carries no date or time of
day, and none of these counts while the engine is off, so they order and time drives but
cannot measure the gaps between them.

| State | Entered when | Supervisor does | Light (D-027) |
| --- | --- | --- | --- |
| `BOOTING` | power-on, until the first sample (28 s median after the kernel starts, `bootbudget`) | start children, await heartbeats | steady yellow |
| `RUNNING` | all healthy, a sample in the last 10 s | record | a green pulse every second |
| `WAITING` | all healthy, but no sample for 10 s: engine off, key in ACC, or the dongle gone | keep every child running; obdd retries the link | a yellow blink every 2 s |
| `DEGRADED` | a child down or failing, or the ring backing up | record what it can; log absent against crashed | red at 4 Hz |
| `OFF` | power gone | nothing; the next boot recovers | dark |

**The light, as built (`ledspec`).** Only the supervisor drives it (`--led-pins R,G`,
`src/supervisor/sup.c`), one state at a time, in priority `DEGRADED` (a child down or
failing, or the ring backing up) over `RUNNING` over `WAITING` over `BOOTING`, so a
crash shows red even while samples flow. It shows the box's health, not verdicts: an
alert is on the page and in the log, never on the light. The part is a Kingbright
L-59EGW, a red and green LED with a common cathode, yellow being both lit: GPIO17 (header
pin 11) to red and GPIO27 (pin 13) to green, each through 220 Ω, clear of the PiRTC on
pins 1–6, set by `LED_PINS=17,27` at install (`soak/README.md`). Until the supervisor
starts, about 15–20 s into a boot, the light is dark: the pull that would hold yellow from
power-up (`HARDWARE.md`) was never built. The part arrived after the soak and the bench
experiments, so neither had a light: there the supervisor's `box_state` events are what it
would have shown. Camden fitted it on 2026-12-09 (board `ledpins`): the middle leg to
ground on pin 9, a resistor twisted onto each outer leg, jumper wires to the header, no
breadboard. Set by hand, the two pins lit red, green and both; on the demo bench
(`experiments/pi-20261209/light-bench.txt`) Camden saw steady yellow, then the green
pulse, the red blink at `pkill -9 -x obdd` until its restart a second later, and the
yellow blink while obdsim was silent, each at the logged `from=… to=…` event. With no
adapter answering, the installed box stays steady yellow (`booting`, board `silence`).

**Boot budget, measured (`bootbudget`).** Every record carries `mono_ns`, the kernel's
monotonic clock, which starts with the kernel. Over the 19 key-ons of the soak and after
it whose adapter answered at once (boots 2–13 and 22–28), storaged wrote its boot record
a median 18.5 s after the kernel started, and the first sample arrived 23.3 / 28.0 /
46.0 s after it (min / median / max, each session's first sample record read with
`tools/cwlog.py`). Only boot 7, at 46.0 s, is over DESIGN 8's 45 s. The firmware's time
before the kernel is not counted, and a sample is durable up to about a second after it
arrives. So each drive loses its first half-minute or so, which is warm-up.

## 7. Constraints and substitutions

| Wanted | Using | Cost |
| --- | --- | --- |
| Every engine sensor | the 43 Mode 01 PIDs the Forester publishes (D-022); the CR-V not yet surveyed | oil pressure absent; lists differ by car |
| A sensor of our own beside the car's | none, since 2026-10-28 | the cold-soak cross-check uses the car's ambient sensor (46), which the car's own heat biases |
| A clean shutdown at key-off | none: power dies with the charger | the last ≤ 1 s of every drive is lost; the OS on its writable SD card must tolerate cuts (`rofs` cut); every key-off is a recovery test |
| Failing engines | induced, reversible faults on two healthy cars (D-021) | a few fault areas; no real wear-out |
| A trained fault classifier | a rule over the residual's sensor groups, and the trends the page shows | no learned weighting; a fault that fits no group is "unknown" |
| Raw CAN at ECU rate | Bluetooth Mode 01 request/response (D-019): 20.7 replies/s, each slow PID every 2.6 s | no bus timing; a link that drops; most of the mechanism menu leaves the data path (D-017) |
| 48 continuous hours | 48 h of normal use across key cycles (D-023), in the Forester from Saturday 2026-12-05 09:55 MST, every daemon running | sessions with gaps; the professor confirmed this reading |
| Recording from key-on | a Pi 4 boot: the first sample 28 s (median) after the kernel starts (`bootbudget`) | the first half-minute of warm-up is lost |
| The product on the first drives | a Python logger, labeled `live` (D-033, D-046) | proves nothing about `obdd`; enters the product only as `replay` |

## 8. Evaluation plan

| Measurement | Method | Target |
| --- | --- | --- |
| Reply → durable, p50 / p99 | timestamps at tty read and after `fsync`; idle and with a CPU hog | ≤ 1.2 s / ≤ 2.5 s |
| Sustained request rate | answers per second from the log, per drive | ≥ 15/s (20.7 measured by the logger); rpm and load every ≤ 0.5 s, every other input every ≤ 3 s |
| `kill -9` each child | 20 trials per child, from the log | detect ≤ 100 ms; heartbeat ≤ 5 s; no fd leak |
| Ring drops under contention | sequence accounting | 0 |
| CPU per process | `utime` + `stime` in each heartbeat; idle and with a CPU hog | each daemon ≤ 10 % of one core; all ≤ 25 % |
| RSS over the soak | heartbeats at start, hourly, end, per session | slope < 100 KB per running hour |
| fsync batch size (`expbatch`) | per record, 1 s, 10 s on the Pi's SD: `fsync` p99, bytes written, loss per cut | 1 s: ≤ 1 s lost, ≤ ⅕ the bytes |
| Every failure-table row (§4) | inject each (EVALUATION.md §5) | its event logged; capture never stops for another's fault |
| Detection per fault area | 5 induced events per area, on the soak's later drives after a day of normal; each start and end in a ground-truth log (`faultlog`) | ≥ 4 of 5; ≤ 1 false verdict per 10 h |
| Recovery after a cut mid-write | pull the USB-C cable, 50 times, engine running | 50 / 50 recover; ≤ 1 batch lost |
| Key-cycle recovery (`keycyc`) | N real drives; unclean endings and records lost, from the boot records | every session recovered; ≤ 1 s lost each |
| Boot to first durable sample | log time against power-on | ≤ 45 s |

## 9. Ownership map

A subsystem belongs to whoever lands its first substantive commit (D-026). At the
individual defense each partner answers for the subsystems listed as theirs here (Camden
and Lance, 2026-12-02).

| Subsystem | Owner | Evidence |
| --- | --- | --- |
| `src/ipc/` ring and shared memory; `src/store/` record format, CRC32, write-ahead log and `storaged`; `src/common/` logging; build and `board_sync` | Camden | M0: 0e66851, 269e2c5; M3: 3860d8e, 9b145d4, aaac098, 972015a |
| `tools/` OBD2 logging and analysis tools; `scripts/capture.sh` and `captures/` | Camden | M2: PR #155, #183 |
| `src/interface/` HTTP parser, JSON, control-socket reply grammar, routes, `poll()` server, page and `statusd` | Lance | M3: 61be86f, 591718b, e316a32, 38c25ed (PR #184) |
| `src/obd/` (`obdd`, the capture daemon: ELM327 session, Mode 01 decoding, schedule, replay) | Camden | M3: c66e8e6, c20ff5f, 8c94cc2, 5a0ce8e, 616ba41 (PRs #207–#213) |
| `src/supervisor/` (mechanism E: fork/exec, heartbeats, backoff, the light) | Camden | M4: 5a3e2f3, e8705da, 072a0ec, b645fe9, 1579741, 11b17d6 (PR #222). Taken from "Lance, intended" on 2026-12-02 so the soak could run with every daemon; Lance has not yet confirmed the handover |
| `src/analysis/` (`analyzed`: bins, baselines, residuals, the area rule, the state machine) | Camden | M4: 528ee99, d8736f1, c76b3c4, 73f61b5 (PR #224); trends: `include/analysis/trend.h` (PR #271), logged, not on the page |

## 10. AI-use plan

Claude Code is used for planning, explaining kernel and serial mechanics, test fixtures,
tooling, adversarial review and drafting; never at runtime. A draft binds nothing until
one of us has read it: every choice Claude made without a human is named in the pull
request under "What I am least sure about" and in the `WHY` of the commit that made it
(CLAUDE.md §0, §7.7). It is not used for measurements, which are taken by hand and
pasted as evidence (CLAUDE.md §8.4), nor for the judgments each partner records in
`PROMPTLOG.md`. The §3 fault-area rows and the §8 targets were drafted with Claude and
checked against the Forester capture; the transcripts are committed in `partners/`.
`src/` holds no network code except `statusd`, which serves the box's own access point
with no upstream (D-013, D-045); `make boundary`, in `make test`, fails the build
otherwise.

## 11. Changelog (M5)

What the M2 version of 2026-10-28 got wrong, found by building and measuring it. The
sections above now say what was built; `EVALUATION.md` has the numbers.

Already known on 2026-10-28: the design of 2026-10-21 had a DS18B20 cabin probe with its
own daemon, a supercapacitor power block, a clean shutdown at key-off and a trained fault
classifier. All four were cut before any was built, the classifier on 2026-10-28 in favor
of a fault-area rule and the page's trends. The second ring namespace reserved for the
probe stayed in storaged until 2026-12-02 (board `probering`). Found after M2:

- **Request rate.** M2 took 20.7 replies/s from a Mac as the Pi's target. On the Pi obdd
  sustained a median 23.3 per drive in the soak (§1).
- **The read-only root and the USB log disk.** Both cut on 2026-12-04 (Camden): the
  read-only root did not boot, and a USB disk knocked loose in the car stops the
  recording. One writable ext4 SD card holds the OS, the log and the journal (§4–§6).
- **Retention and checkpoints.** D-041's oldest-first deletion was never built: nothing is
  deleted (§5). D-025's A/B checkpoints became a rebuild of analyzed's baselines from the
  whole log at every start (Camden, 2026-12-02, §5).
- **Trends.** Built and logged, not on the page, and out of the claim: a week of drives is
  not weeks of normal (Camden, 2026-12-02, §3).
- **The clock.** The PiRTC's CR1220 cell is sold separately; without it every key-off lost
  the time (measured 2026-12-03, §6).
- **The light.** Designed at M2 and coded (board `led`), but the part arrived only after
  the soak and the bench experiments, so neither had one; fitted 2026-12-09 (§6).
- **Boot.** "About 30 s" was a guess; the soak measured the first sample 28 s (median)
  after the kernel starts (§6).
- **A silent adapter.** M2's table covered a link that drops while running, not one that
  never answers. The soak found one, and as built it shows only in the journal (§4, board
  `silence`).
- **Shared memory at logout.** The login manager's `RemoveIPC` deleted obdd's ring when an
  SSH session closed, so obdd could not restart after a `kill -9` in the soak;
  `scripts/install.sh` now enables linger (board `linger`).
- **Capture to durable.** The p99 target holds in steady running and is missed in the
  first 5 minutes after each boot, which M2 did not foresee (EVALUATION §2).
- **The soak.** Planned to start on 2026-12-04; T0 was Saturday 2026-12-05 09:55 MST
  (§7).
- **The faults.** Five per area in three areas was the plan. Four per area were run, no
  cooling fault, and air/fuel became an oil-cap small leak, since no vacuum hose was
  safely reachable (Camden, 2026-12-06, §3).
- **Cable pulls.** 50 in the car were planned; 20 were run on the bench, replay (Camden,
  2026-12-07, §8).
- **Where C builds.** On the Pi and in a Linux container, not on a Mac (2026-11-08). ASan
  cannot run on the Pi's 39-bit address space, so sanitizer evidence is the container's.
- **The supervisor's owner.** Lance at M2; Camden from 2026-12-02, so the soak could run
  with every daemon (§9).
