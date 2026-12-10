# carwatch

<!-- cspell:words Imager rfkill sendall -->

A small in-car box that watches one car's engine. It reads the car's own sensors through
a Bluetooth OBD2 dongle, learns what *that specific car* looks like at each operating
point, and flags behavior that leaves its normal, naming the likely fault area, before a
check-engine light would. A rough first draft of the idea: one box, one dongle, one car at
a time.

CS 370 Operating Systems term project — Camden Thomas & Lance Baron, Colorado State
University.

> **Status, 2026-12-09:** every daemon runs and is tested: `obdd`, `storaged`,
> `analyzed`, the supervisor and the phone page's `statusd`. The 48-hour soak ran in the
> Forester from 2026-12-05 (`soak/`), the bench experiments ran on the Pi on 2026-12-08
> (`experiments/`), and the results, misses included, are in `docs/EVALUATION.md`. The
> light arrived after both and was fitted on 2026-12-09, on GPIO17 and GPIO27
> (`LED_PINS=17,27`, `docs/DESIGN.md` §6). Every document is indexed in
> [`docs/README.md`](docs/README.md); progress is on the board,
> [`docs/milestones.md`](docs/milestones.md).

## What it does

It learns how all the engine sensors normally move *together* at each operating point, and
flags a broken partnership that no single threshold could see (decision D-021). When it
flags something, it names the likely fault area:

| Fault area | Sensors that cooperate | Why a threshold can't do it |
| --- | --- | --- |
| Cooling | coolant temp + intake temp + ambient air temp + load + speed | A lazy or short-cycling thermostat shows up in *how* temperature moves with load, not in any single reading. |
| Air/fuel mixture (vacuum leak, MAF, O2) | short+long term fuel trim + MAP or MAF + RPM + O2 | Trim is only meaningful relative to load; the fault is which way trims move *as load changes*. |
| Sensor or electrical | any sensor against its usual partners; after a long soak, coolant + intake temp + ambient | A dead or unplugged sensor reads a plausible value that no longer agrees with the others. |
| Unusual, area unknown | all of them | Behavior outside the learned normal that matches no known area is still worth a flag. |

We measure how often it catches faults we induce and how often it false-alarms (decision
D-022). The soak measured it on Camden's 2008 Subaru Forester, with an unplugged MAF
sensor and a small oil-cap leak; Lance's 2015 Honda CR-V was not surveyed. Every result is
labeled with the car it came from (`docs/EVALUATION.md` §4).

## Hardware

Parts and connections: `docs/HARDWARE.md`. In short: a Raspberry Pi 4 with its microSD
card, a clock module and one light, in a small box with one USB-C port, plus a Bluetooth
Classic OBD2 dongle (OBDLink LX) in the car's OBD2 port. Plug the dongle into the OBD2
port and the box into any USB-C charger in the car; nothing is cut or wired into the car.
The box runs only while the car does: the charger dies at key-off and so does the box, and
the storage layer (mechanism D) recovers the log at the next boot. There is no battery,
supercapacitor, cooling or sensor of our own: the scope was cut to the engine's own
sensors on 2026-10-28, with the TA's agreement. The Pi pairs with the dongle and reads it
over RFCOMM as `/dev/obd` (decision D-019). The Forester publishes 43 Mode 01 sensors over
CAN; on the Pi, in the soak, `obdd` read a median 23.3 of them a second per drive
(`docs/EVALUATION.md` §2).

**The light** (decision D-027). Every live state pulses, so a light that is stuck can only
mean the box is not running:

| Light | Meaning |
| --- | --- |
| green, a pulse every second | recording, all systems go |
| yellow, a blink every 2 s | waiting: the car has gone quiet (engine off, key in ACC) or the dongle is gone |
| red, fast blink | a process in the box is down or failing, or storage is falling behind; the car's verdicts are on the phone page, not the light |
| steady yellow | booting |
| any other steady light, or dark while the car runs | **not running** |
| dark while the car is off | normal: the box is off |

## Setup, from a clean Raspberry Pi

About an hour, most of it `apt-get`. Every command runs on the Pi, as the user who will
own the box (never as root: the scripts call `sudo` themselves), from the repository root,
except where it says laptop.

1. **Flash the card.** Raspberry Pi Imager, Raspberry Pi OS (64-bit, Bookworm or later;
   Lite is enough). In its settings: a user, SSH on, and the home Wi-Fi for setup. The
   box's own access point comes later (`wifiap`).
2. **Put the tree on the Pi**, at `~/carwatch`: unpack the submission's tar file there,
   or `git clone` the repository into it. Then `cd ~/carwatch`.
3. **Packages, serial access, the tools' venv:** `scripts/provision_pi.sh`. Log out and
   back in once if it says your user was added to `dialout`.
4. **Pair the dongle, once.** Plug the OBDLink LX into the car's OBD2 port with the
   ignition on, so the dongle is powered. Then press its button and run
   `bluetoothctl`, then `power on`, `scan on`, `pair <MAC>`, `trust <MAC>` and `quit`.
   Answer `yes` when `pair` asks you to confirm a passkey. Keep the Pi within a few
   meters of the car. If `power on` fails with `org.bluez.Error.Failed`, the radio is
   soft-blocked, as it is on a freshly flashed card: `quit`, run
   `sudo rfkill unblock bluetooth`, and start `bluetoothctl` again.
5. **Bind it to `/dev/obd` at every boot:** `scripts/provision_pi.sh <MAC>`. It ends by
   listing `/dev/rfcomm0` and `/dev/obd`.
6. **Build and test:** `make && make test`. Both must pass with no warnings. Later, run
   the tests only with the box stopped (`sudo systemctl stop carwatch`): the end-to-end
   tests use the box's own ring name.
7. **Install the box:**

   ```sh
   RTC=1 LED_PINS=17,27 scripts/install.sh
   ```

   `RTC=1` turns on the PiRTC clock module. `LED_PINS` are the light's red and green GPIO
   lines, 17 and 27 as built (`docs/DESIGN.md` §6); leave it out and the box runs
   without a light.
   The script builds the daemons, installs `carwatch.service`, starts it, and waits for
   the supervisor's first heartbeat. If it added the clock overlay it says so: then
   `sudo reboot`, and on the laptop run `ssh-copy-id <user>@<host>.local` and then
   `scripts/rtc_set.sh <user>@<host>.local`, once each. With the module's CR1220 cell
   fitted, a power cut and a boot later `cat /run/carwatch-clock.state` says `trusted=1`.
8. **Check it.** With the car running, the light pulses green, and:

   ```sh
   systemctl status carwatch                  # active (running)
   journalctl -u carwatch -b | grep -c heartbeat
   python3 -c 'import socket; s = socket.socket(socket.AF_UNIX); \
       s.connect("/run/carwatch/ctl.sock"); s.sendall(b"status\n"); \
       print(s.makefile().read())'           # every process up, then ok
   ```

From here the box needs nothing: it boots at every key-on, records, and recovers its log
at the next boot after every key-off. Its log is `/var/lib/carwatch/log`.

**Without a car**, a recorded Forester drive runs through the real pipeline, labeled
`replay`: `make replay FIX=captures/forester/20261028T220659.957/drive.jsonl SPEED=10`.

**If it can't boot, it can't be graded.** This section is graded: report anything in it
that did not work as written.

## Reading it

**From a phone:** join the box's own Wi-Fi network (no internet: it has none) and open
its status page, `http://192.168.4.1:8080`. It is read-only (decisions D-013, D-028).
Its data source is still synthetic, and every row it serves says `src=synth` (board
`realsrc`); the box's real state is on the control socket below. The box is off whenever
the car is, so to read it at home, plug it into any USB-C charger there.

**On the box:** the control socket `/run/carwatch/ctl.sock` answers `status` (step 8
above; decision D-043). The history (`verdicts`, `faults`, `series`) is the page's
`/api/` routes, read from the log by `statusd`. Every request and reply is in
`docs/API.md`.

## Repository layout

```text
src/                systems core, C17, -Wall -Wextra -Werror clean
  obd/              capture daemon: Mode 01 requests over the OBD2 adapter tty
  ipc/              SPSC ring + Unix-socket protocol between processes   [mechanism E]
  store/            append-only crash-consistent log                     [mechanism D]
  analysis/         binning, baselines, residuals, trends, fault-area rule, state machine
  supervisor/       spawn, restart with backoff, heartbeats, the light  [mechanism E]
  interface/        statusd: the read-only phone page over HTTP (D-013, D-028)
  common/           logging and shared helpers
include/            each subsystem's headers, under the same names as src/
tests/              C unit tests; tests/tools/ holds the Python tool tests (make test)
tools/              Python only here: board sync, PID survey, drive logger, simulator,
                    plots, replay
scripts/            provision a clean Pi; install the service; capture.sh records a car
soak/               the 48-hour soak: its runbook, then its raw logs
experiments/        the bench experiments' raw results, by day of runs (replay)
captures/           every live capture from a real car, committed whole, by car and time
docs/               everything written — start at docs/README.md
partners/           each partner's PROMPTLOG, REFLECTION, raw transcripts
```

`fixtures/` holds labeled captures for tests (one `synth` drive so far). `build/` is
created by `make` and git-ignored; `soak/logs/` holds the soak's raw logs, committed as
copied (`soak/README.md`), and Lance's repeat of two bench experiments on his own Pi
(`docs/EVALUATION.md` §6.4).

## The boundary

This product contains no LLM client, no cloud inference, no third-party pretrained model
and no trained model of any kind: the intelligence is statistics we wrote in C
(`src/analysis/`), logged as verdicts and trends. The only network activity in the
shipped tree is serving the read-only status page on the box's own Wi-Fi access point,
which has no upstream connection. See `CLAUDE.md` §2.
