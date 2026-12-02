# soak/ — the 48-hour key-cycle run

<!-- cspell:words sendall -->

**What the soak is (D-023):** a 48-hour wall-clock window of the car's normal use. The box
boots at every key-on, records, and shuts down at every key-off, on the live car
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

## Before the graded run

Start soak-style runs at small scale from **M3**, not M4: daily drives, plus overnight
bench runs on a home charger against `obdsim` (labeled `synth`) to find leaks. Every leak
found in Week 9 is a crisis avoided in Week 14. `make soakcheck` runs a one-hour bench
miniature.

Leave margin to run the graded soak **twice**. You will want to.

## Runbook: Friday 2026-12-04 to Sunday 2026-12-06, the Forester

The box runs as its installed service, `carwatch.service`, and records every drive on its
own. `run_soak.sh` is still a scaffold and is not used for this run. What a person does
is below, in order. Times are local (Mountain).

### Thursday night: freeze

1. On the Pi, from the repository, on the commit that will run the soak:
   `RTC=1 LED_PINS=<r,g,b> HTTP_BIND=<ap address or 127.0.0.1> scripts/install.sh`
   (`LED_PINS` from board item `ledpins`). Reboot when it says so.
2. From the laptop: `scripts/rtc_set.sh` (default `camden@raspberrypi.local`) sets the
   PiRTC once. Then on the Pi, `cat /run/carwatch-clock.state` must say `trusted=1`.
3. Write down `git rev-parse HEAD`, `uname -a` and the car's odometer. These go into the
   commit that adds the logs.
4. Shakedown: one short drive. During it the light pulses green. Afterward:

   ```sh
   python3 -c 'import socket; s = socket.socket(socket.AF_UNIX); \
       s.connect("/run/carwatch/ctl.sock"); s.sendall(b"status\n"); \
       print(s.makefile().read())'                   # every proc up, then ok
   journalctl -u carwatch -b | tail -40                # no error lines
   ```

5. Move the shakedown's log aside, so the soak's log starts with the soak. Nothing is
   deleted, and this is the only time the log is touched by hand:

   ```sh
   sudo systemctl stop carwatch
   sudo mv /var/lib/carwatch/log /var/lib/carwatch/log-shakedown
   sudo install -d -m 0755 -o "$USER" -g "$USER" /var/lib/carwatch/log
   sudo systemctl start carwatch
   ```

### Friday: normal use, no faults

Drive as usual: errands, the commute, a highway stretch if there is one. Analyzed learns
this car's normal from these drives. A bin needs about ten minutes of the same operating
point before it judges anything, so variety and length both help. No faults today
(DESIGN 8: faults come after a day of normal).

At each key-on, glance at the light: steady yellow while it boots, then a green pulse once
samples flow. A red blink means a process is down. Note the time and keep driving; the
log records what happened.

### Saturday and Sunday: induced faults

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

### The notes: one line as each fault starts, one as it ends

In the phone's notes, in local time, as it happens:

```text
Sat 12-05
14:02 vac on   hose by the throttle body
14:12 vac off
14:25 maf unplug
14:35 maf back
Sun 12-06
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

### Sunday evening: collect, then report

```sh
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p soak/logs/soak-$STAMP
rsync -a camden@raspberrypi.local:/var/lib/carwatch/log/ soak/logs/soak-$STAMP/log/
cp <the pasted notes> soak/logs/soak-$STAMP/notes.txt        # raw, as typed
python3 tools/faultlog.py soak/logs/soak-$STAMP/notes.txt --date 2026-12-04 \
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
