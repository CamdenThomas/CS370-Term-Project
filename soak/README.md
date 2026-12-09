# soak/ — the 48-hour key-cycle run

<!-- cspell:words sendall -->

**What the soak is (D-023):** a 48-hour wall-clock window of the car's normal use. The box
boots at every key-on, records, and loses power at every key-off, on the live car
(`src=live`). The fake OBD2 port (`obdsim`) is a development tool and is never the soak's
data source. The professor confirmed this reading (reported by Camden, 2026-10-26;
board item `profmail`).

The handout requires the logs to show, at minimum:

1. A timestamped startup.
2. A heartbeat **at least hourly** recording process liveness, resident memory (RSS),
   and cumulative event counts.
3. **At least one injected fault** during the run — physically unplug a sensor for ten
   minutes, or `kill -9` a sensor process — with detection, degradation, and recovery
   visible in the log.
4. An orderly state at the end.

Under D-023 these apply per session: every session logs its start, a heartbeat at start,
at least hourly while running and at its end, and says whether it ended in a clean
shutdown or was recovered at the next boot. The off periods between drives are deliberate
gaps between a logged shutdown and a logged boot.

Raw, unedited logs are the graded deliverable. **Do not tidy them.** Real systems are
never that tidy, and a cleaned soak log is the artifact this course is best equipped to
notice.

## Runbook: Saturday 2026-12-05 08:00 to Monday 2026-12-07 08:00, the Forester

The box runs as its installed service, `carwatch.service`, and records every drive on its
own. What a person does is below, in order. Times are local (Mountain).

### Before the start: freeze, clock, shakedown

The box is SD-only: the log (`/var/lib/carwatch/log`) and the journal are on the Pi's SD
card, with no USB stick (the read-only root, `rofs`, was cut on 2026-12-04).

1. On the Pi, from the repository, on the merged main that will run the soak
   (Camden, 2026-12-04: everything lands before the soak, so the demo runs the soaked
   build): `git checkout main && git pull`, then
   `RTC=1 LED_PINS=17,27 HTTP_BIND=192.168.4.1 scripts/install.sh`. `LED_PINS` are the
   red and green legs of the L-59EGW (board `ledpins`); it is wired with the car off when
   it arrives on Sunday, and until then the pins drive nothing. Reboot when it says so.
2. From the laptop: `scripts/rtc_set.sh` (default `camden@raspberrypi.local`) sets the
   PiRTC once, with its CR1220 fitted. Pull the Pi's power for a minute and boot it.
3. From the laptop, in the car with the engine running: `scripts/soak_start.sh`. It
   refuses unless the clock is trusted and within 5 s of the laptop's; records the commit,
   the tree, `uname -a` and the odometer, and asks before soaking a commit that builds
   differently from the merged main; has you do a 15-minute shakedown drive; requires
   every process up, the box running and live samples flowing; and shows the boot's
   `ERROR` lines. Only when you type `START` does it stop carwatch, move the shakedown's
   log to `/var/lib/carwatch/log-shakedown` (nothing is deleted, and this is the only time
   the log is touched by hand), and start carwatch on an empty log. That moment is T0. It
   writes `soak/logs/soak-<T0>/start.txt`, and never moves the log twice.

During the soak, `scripts/soak_start.sh --check` (engine running, laptop on the Pi's
Wi-Fi) reads the clock, the status and the log's size, and changes nothing.

### Saturday: normal use, no faults

Drive as usual: errands, the commute, a highway stretch if there is one. Analyzed learns
this car's normal from these drives. A bin needs about ten minutes of the same operating
point before it judges anything, so variety and length both help. No faults today
(DESIGN 8: faults come after a day of normal).

There is no light on Saturday: the L-59EGW arrives Sunday. To see the box is recording,
`scripts/soak_start.sh --check` from the laptop in Wi-Fi range; otherwise drive and let the
log record what happened.

### Sunday: induced faults

First, with the car off (the box is then unpowered), fit the light: GPIO17 (header pin
11) through a 220 Ω resistor to the red anode, GPIO27 (pin 13) through a 220 Ω resistor
to the green anode, and the common cathode to ground (pin 9). Take which leg is which
from the L-59EGW datasheet's drawing, not from memory. At the next key-on it should show
steady yellow (both legs) while it boots, then a green pulse once samples flow; a red
blink means a process is down. If red and green come out swapped, swap the two anode
wires. Note the time of the key-off and the key-on in the notes.

The target is five of each of the three scored faults (DESIGN 8), plus one dongle pull
and one `kill -9`. Fewer is acceptable if it is reported as fewer. Run them in blocks
after a warm-up drive of at least 15 minutes, **parked, parking brake on, engine
idling**, except the cooling fault, which needs the car moving.

| Fault | How | Hold | Expect |
| --- | --- | --- | --- |
| Vacuum leak | pull one small vacuum hose off the intake at idle | 10 min | an `airfuel` alert |
| Sensor unplug | unplug the MAF/intake-air connector at idle | 10 min | a `sensor` alert; obdd may log `pid_absent` and `mil_on`; the check-engine light may come on |
| Cooling | cardboard over the lower grille, then drive | 10–15 min | a `cool` alert |
| Dongle pull | unplug the OBDLink, engine running | 10 min | `link_lost`, then `reconnected`; light from green to yellow blink |
| Process crash | over SSH: `sudo pkill -9 -x obdd` | — | a `child_exit` event with `signal=9`, a restart within a second; light red, then green |

Between two faults, run the engine normally for at least **10 minutes**. The scorer
counts an alert up to 5 minutes after a fault ends as that fault's, so closer spacing
blurs which fault an alert belongs to.

**Safety.** The engine bay is hot and the fan can start on its own. Keep hands, sleeves
and hair clear of the belts and the fan. Reach the hose and the connector with the engine
idling, or switch off, make the change, and restart. Take the cardboard off at once if
the temperature gauge rises past its usual place. Put every hose and connector back
exactly as it was, and check by eye before driving. A check-engine light from the MAF
unplug should go out by itself after a few normal drives. Do not clear codes for the
soak's sake.

### What ran on Sunday 2026-12-06

Camden decided each change on the day; `notes.txt` is the record as typed, and
`notes-fixed.txt` is what `faultlog` read.

- **No light.** The L-59EGW had not arrived.
- **Vacuum.** No manifold hose was safely reachable. The oil filler cap was taken off at
  idle four times, 11:00 to 12:12, 10 to 12 minutes each; air blew out of the filler,
  not in. The short- plus long-term fuel trim moved +4.7, +2.3, +1.5 and +2.1 points
  against the 10 minutes before. So the four runs are scored as their own small-leak
  group, apart from a full vacuum leak, which was never induced (Camden, 2026-12-06). A
  breather hose on the intake box, opened at 13:00 for about 3 minutes, moved the trim
  +1.5: an attempt, not scored (Camden, 2026-12-07).
- **Cooling.** Not induced (Camden, 2026-12-06: in December cold it would likely go
  unseen).
- **MAF.** Four unplugs, 13:20 to 14:35, 10 to 15 minutes each: four, to match the vacuum
  runs. The first re-plug stalled the engine, so the other three went back in with the
  key off.
- **Box faults.** One dongle pull, 12:25 to 12:35. Two `kill -9` of `obdd`, 12:45 and
  12:56: the first left `obdd` unable to restart, because the login manager's
  `RemoveIPC` deleted the ring when the SSH session closed. The fix on the Pi at 12:51,
  `loginctl enable-linger camden`, came before the second (board `linger`).

### The notes: one line as each fault starts, one as it ends

In the phone's notes, in local time, as it happens:

```text
Sun 12-06
09:40 vac on   hose by the throttle body
09:50 vac off
10:05 maf unplug
10:15 maf back
10:40 cool on
10:55 cool off
11:20 dongle out
11:30 dongle plugged
11:45 kill obdd
```

`tools/faultlog.py` reads the `vac`, `maf`, `cool` and `dongle` lines, and refuses any
line it cannot read for certain, giving the line number. A line it does not know, such
as the `kill` line, has to be removed before the import. Keep that line in the raw copy
of the notes anyway: the `kill -9` is found in the log itself.

### Monday morning: collect, then report

```sh
STAMP=$(ls -d soak/logs/soak-*/ | tail -n 1 | sed 's|.*/soak-||; s|/$||')  # soak_start's
rsync -a camden@raspberrypi.local:/var/lib/carwatch/log/ soak/logs/soak-$STAMP/log/
cp <the pasted notes> soak/logs/soak-$STAMP/notes.txt        # raw, as typed
python3 tools/faultlog.py soak/logs/soak-$STAMP/notes.txt --date 2026-12-05 \
    -o soak/logs/soak-$STAMP/faults.csv
PYTHONPATH=tools .venv/bin/python tools/soakreport.py soak/logs/soak-$STAMP/log \
    -o soak/logs/soak-$STAMP/report --src live          # the venv has matplotlib
python3 tools/faultscore.py soak/logs/soak-$STAMP/faults.csv soak/logs/soak-$STAMP/log \
    -o soak/logs/soak-$STAMP/score
```

Commit the log directory and `notes.txt` exactly as copied, in their own commit. The
report, the score and the faults file go in a second commit. If the notes needed a fix
before `faultlog` would read them, commit the fixed copy as `notes-fixed.txt` beside
the raw one, never in its place.

### Evidence checklist, before the logs are called done

Each item points to where its proof is found. A box with no proof stays unticked in the
report, and the report says so.

- [ ] A timestamped startup for every session: `report.txt`'s session count, and
      `sessions.csv` with no `untrusted_wall` records.
- [ ] A heartbeat at least hourly with each process's RSS and CPU: `stats.csv`, about one
      row per process per running hour, plus one at every start.
- [ ] At least one injected fault with detection, degradation and recovery in the log:
      the `kill -9` (`child_exit`, then `child_start`, with the box degraded and then
      running again), and the dongle pull (`link_lost`, then `reconnected`).
- [ ] Every key-off recovered at the next boot: `sessions.csv`, where `prev_end` is
      `recovered` or `clean` and never missing, and `lost at recovery` in `report.txt`.
- [ ] An orderly state at the end: the last session's last heartbeat, then a collection
      taken with the box idle.
- [ ] Each induced fault in `faults.csv`, scored in `score/score.txt`, with the targets'
      met or MISSED copied into EVALUATION §4 as they are.
- [ ] RSS slope and CPU per process from `report.txt` and `rss.png` into EVALUATION §3.
- [ ] The raw log and the raw notes committed before anything derived from them.

## After the soak: `post-soak-20261208`

The box stayed in the Forester and kept recording at every key-on until it came inside on
2026-12-08. `logs/post-soak-20261208/log` is the Pi's log as `rsync` copied it at
2026-12-08T20:34:44Z, byte for byte: its first segment is the soak's, and the soak's
second segment is the first 9,623,795 bytes of this one's. The soak folder is unchanged.
Its `report/` is `soakreport --src live` over that log, so it spans every session:

| Sessions | What they are |
| --- | --- |
| 1–20 | the soak; its numbers are in `soak-20261205T165558Z` |
| 21–28 | eight ordinary drives, 2026-12-07 and -08; no faults induced |
| 29 | a key-on at 12:19 MST on 2026-12-08: obdd's connects timed out for 5 minutes, 0 samples |
| 30 | a key-on at 12:28: timeouts until 12:31:29, then connected at 13.8 V without being unplugged, 4,738 samples |
| 31 | the indoor boot on the desk, no adapter, 0 samples; the copy was taken during it |

Sessions 21–30 add 141,679 live samples over 110 running minutes. Every key-off was
recovered at the next boot (30 of 30 in the log, 0 records lost), and analyzed raised no
new verdict. Whether the engine was running before 12:31 in sessions 29 and 30 was not
recorded, so their cause is not established. Sessions 21–30 have six 5-minute intervals
with a capture-to-durable p99 over 2.5 s, and each is its session's first, right after
boot.
