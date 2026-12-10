# PROMPTLOG — Camden Thomas

<!-- cspell:words pinctrl gpioset logdisk sdcard raspberrypi -->

**6–10 annotated episodes by M5.** Required coverage (handout §12):

- [x] One **revised plan** — a plan you rejected or changed, and why (E-01, E-02)
- [x] One **rejected diff** — code the agent produced that you did not merge, and what
      was wrong with it (E-06)
- [x] One **tool-output debugging loop with real hardware evidence** — dmesg, a timing
      capture, /proc/interrupts before and after (E-04, E-07)
- [x] One **review of your partner's work** — what you questioned, what the answer was,
      what changed (E-05)

> Write these **as they happen**. A log reconstructed in Week 15 reads like a log
> reconstructed in Week 15, and one of these episodes is defended out loud on demo day.
>
> "A team whose two halves never disagreed about anything all semester has not been
> reviewing."

---

## Episode template

### E-00 — (short title)

**Milestone:** M?  **Date:**
**Category:** plan / rejected diff / hardware loop / partner review

**Context.** What I was trying to do and what I already knew.

**What I asked.** The actual prompt, or its substance. Include the evidence I pasted.

**What came back.** Summarized, with the part that mattered quoted.

**My judgment.** What I accepted, what I rejected, and *why* — this paragraph is the
one that is graded and the one I will be asked to defend.

**Outcome.** Commit(s), and what I would do differently.

---

## Episodes

### E-01 — The board that never populated

**Milestone:** M0  **Date:** 2026-09-11  **Category:** revised plan

**Context.** `tools/bootstrap_board.sh` was supposed to create the whole GitHub board —
7 labels, 7 milestones, ~80 issues and ~90 blocked-by dependencies — in one run. I ran it
dry, then for real, twice. Nothing appeared in Issues, nothing appeared on the project
board, and the script never seemed to finish. I had no error message to work from.

**What I asked.** To diagnose why the script produced nothing, and then to compare the
generate-once-from-a-script approach against a one-time setup that I adjust incrementally
as questions get answered — because what I actually need is for answers from Lance and me
to propagate into the board and the docs, not for the whole plan to be regenerated.

**What came back.** Five separate faults, found by running things rather than reading the
script:

1. **The script was never executed.** My shell history showed `./tools/bootstrap_board.sh`
   run from PowerShell. `bash` is not on PATH there, so PowerShell handed the `.sh` file to
   the Windows file association instead of running it — which is both why nothing happened
   and why it appeared to hang. The same script run under Git Bash produced correct
   dry-run output immediately.
2. **It never touched the project board at all.** Its own closing lines read
   `Next: 1. Add all issues to the project board and set up the columns.` Even a perfect
   run would have left the kanban empty.
3. **The token had no `project` scope.** `gh project list` returned
   `error: your authentication token is missing required scopes [read:project]`.
4. **`gh issue dependency` does not exist** in gh 2.100.0, despite the script's header
   claiming the feature "landed 2026-06". All ~90 dependency links would have silently
   degraded to plain comments, at two failed API round-trips each.
5. **Every failure was swallowed** — `2>/dev/null` on issue creation, `|| echo "(exists,
   skipping)"` on milestones, and a `set -e` bug on the final line that makes a *successful*
   real run exit 1. A half-broken run and a working run looked identical.

The deeper finding was architectural, and it is the one that mattered: the script was a
**generator**, not a **reconciler**. It refused to run a second time (`Open issues already
exist. Re-running would create duplicates.`), so it could not be used to add a single task
later, and the plan text lived in 33KB of bash that could not safely be re-executed. Fixing
the five bugs would have left that intact.

**What replaced it.** `docs/board.toml` as the source of truth, `tools/board_sync.py` as an
idempotent reconciler, `docs/board.lock.json` holding the slug→issue mapping. Verified by
running it three times: the first created 80 issues, the second reported
`created 0, updated 40`, the third reported `created 0, updated 0, reads 7, writes 0`.
Items absent from the manifest are never touched.

**My judgment.** The diagnosis came from running `gh` commands and reading my own shell
history, not from reading the script: four of the five faults were invisible in the
source, so Claude could not have seen them there. The process it generated, though, was
plainly wrong for how a person actually works: a script that can run only once cannot take
in the answers that arrive week by week.

**Outcome.** `03f7bc8` added the bootstrap script and `15ac280` replaced it with the
reconciler, both 2026-09-11. What I would do differently: before accepting a one-shot
generator, ask whether it can be re-run safely, and check any command the agent cites
(`gh … --help`) before building on it.

### E-02 — Avoid Overcomplicating CAN

**Milestone:** M1  **Date:** 2026-09-21  **Category:** revised plan

**Context.** The plan was a box that splices into the car's CAN high and low wires just
behind the OBD2 port and reads the raw bus. Before writing M1, I was still looking for a
practical, non-invasive way to tap CAN on Lance's 2015 CR-V EX-L.

**What I asked.** First, whether we could skip the OBD2 port and tap CAN on an unfiltered
line without cutting anything; then, once the trim was known, I changed the question: what
if the box simply plugs into the OBD2 port, takes USB-C power from the car, records, and
shows its status on a phone, "to prove its worth, not the end-all million-dollar product".

**What came back.** The best tap, a pass-through harness at the lane-keep camera, needs
Honda Sensing, which a 2015 EX-L does not have; so "the OBD2 port is back to being the
best tap point". On the plug-in framing: "plug-and-play pushes us toward standard Mode 01
PIDs", which work on every car since 1996, "while broadcast decoding is different for
each make", and a warning light on one GPIO pin answers the 3 a.m. test.

**My judgment.** I had spent far too long digging for ways to make access to CAN simple,
before even starting on the hard part, untangling the car's CAN messages. Mode 01 through
the port, the same on every car, was the simpler plan, and it is the one we built.

**Outcome.** Board `productform` (#86) and `overhaul` (#87) carried the plug-in design
through the repository; raw CAN stayed a stretch goal (CLAUDE.md §4). What I would do
differently: set a time limit on exploring an approach before committing to one.

### E-03 — Which adapter, and does it work on a Mac?

**Milestone:** M2  **Date:** 2026-10-22 to 2026-10-26  **Category:** plan

**Context.** Before buying the OBDLink LX (D-019), I wanted to log a drive from my Mac to
study the data before designing the pipeline around it.

**What I asked.** Whether the LX would connect to a Mac, since OBDLink lists only Android
and Windows, and whether a cheaper adapter was guaranteed to work on both the Mac and the
Pi.

**What came back.** The agent first said "yes" too confidently, then corrected itself:
the vendor list is a support statement, macOS normally exposes a Bluetooth SPP device as
`/dev/cu.*`, but no adapter is *guaranteed* on macOS, and it found no report of the LX
itself on a Mac. It recommended buying from a returnable seller and testing at the car.

**My judgment.** Where money was involved I had to be extra careful that Claude had
considered every factor before I bought a part, so that I did not pay for parts I would
not need. Its first answer was a confident "yes"; only the follow-up question got the
honest "likely, not guaranteed".

**Outcome.** Bought the LX. Tools and a run book for the first drive on branch
`camden/m2/car-ready-tools` (PR #155). The Mac pairing result goes in
`docs/hardware/first-drive.md`.

### E-04 — The adapter that answered once

**Milestone:** M2  **Date:** 2026-10-28  **Category:** hardware loop

**Context.** The first drive of the Forester, with `scripts/capture.sh` recording the
video clip for the M2 zip. The script ran `pidscan` (survey) and then `obdlog` (the drive
log) against the same Bluetooth serial port, as the run book said, and both had worked
back to back against `obdsim`.

**What I asked.** Why the survey printed 43 PIDs and then the logger sat at zero samples
on the same port, seconds later, engine running.

**What came back.** The evidence was the logger's own status line (0 samples, no error)
against the survey that had just succeeded, and `ls /dev/cu.*` still listing the port.
The agent's reading: on macOS, closing a Bluetooth SPP serial port drops the RFCOMM
link, and reopening the device node does not re-establish it, so the second process gets
a port that accepts writes and never answers. It is recorded in the script itself:

> On macOS, closing a Bluetooth serial port drops the link, and reopening the port does
> not bring it back: obdlog then gets no bytes at all (2026-10-28, OBDLink LX).

The fix (`b1a6819`): open a real adapter once per run. The logger owns the port, and
step 1 shows the newest live survey from disk instead of re-running `pidscan`. The next
run logged 1042 samples in 50.9 s (ended by Ctrl-C), and the one after it, 1113 samples
in 53.8 s at 20.7 samples/s, is the capture committed as `02ba151`.

**My judgment.** The simulator never showed this, because a pty has no link to drop. It
showed me how unreliable a test against a simulator can be, and why the box needs a
signal light: something that shows at a glance when it is not behaving as expected.

**Outcome.** Commits `b1a6819`, `02ba151`; `captures/forester/20261028T220659.957/`.
Open: whether the Pi's RFCOMM behaves the same way (`bench`).

### E-05 — Lance's bench runs, against mine

**Milestone:** M5  **Date:** 2026-12-09  **Category:** partner review

**Context.** On 2026-12-08 I ran the four bench experiments on the box's Pi
(`experiments/pi-20261208/`), and #310 put them in EVALUATION §2, §3 and §6.3. On
2026-12-09, about three hours before the deadline, Lance opened #313 (the CPU-hog run)
and #314 (the `fsync` batch-size run): the same scripts, `exp_hog.sh` and `exp_batch.sh`,
run on his own Pi (hostname `carwatch`, no clock module), each PR a data commit and an
EVALUATION commit.

**What I found reading them.**

- Both are written against EVALUATION as it was at `e63cc91`, before #310 merged, so
  they rewrite rows that no longer exist ("not run (§7)") and GitHub marks both
  `CONFLICTING`. Lance's own "least sure" list already noticed the two PRs edit the same
  line of §1.
- His numbers agree with mine on a second Pi and a second SD card: 24.8 requests/s idle
  and loaded in both; capture-to-durable p50 / p99 in the 655 / 1048 ms buckets idle and
  loaded; total CPU halving under 4 hogs (his 0.47 → 0.24 %, mine 0.50 → 0.24 %); 82 MB
  per hour of card writes at 1 s in both; write amplification 75.8× / 14.6× / 3.7×
  against my 76 / 15 / 4.
- One real difference: `fsync` p99 at 1 s was 14.3–16.4 ms on his card and 41–786 ms on
  mine.
- His PR bodies say markdownlint and cSpell were not run.

**What we asked each other.** Lance and I talked it through together: main already held
my runs of the same two experiments, so his PRs could not merge as written, and closing
them would throw away a second Pi's data.

**What we decided.** Keep his runs as a replication beside mine, not as a replacement.

**My judgment.** A second Pi and a second SD card reproducing the same rates, lags and
write amplification is stronger evidence than either run alone, and the one number that
differed, `fsync` p99, points at the card, not the method. Two of us running the same
experiment in the same week also says we did not tell each other what we were running.

**Outcome.** Lance's data commits merge; EVALUATION gets one paragraph naming the second
Pi's results and the `fsync` p99 difference; his EVALUATION commits, written before #310,
are dropped. What I would do differently: post on the board which experiment each of us
is running before we run it.

### E-06 — The USB stick I did not keep

**Milestone:** M4  **Date:** 2026-12-04, the night before the soak  **Category:**
rejected diff

**Context.** The read-only root (`rofs`) needed somewhere writable for the log, so the
agent's scripts put the log on a USB stick: an `fstab` mount by UUID with a 20 s wait,
and a `carwatch.service` drop-in (`logdisk.conf`) so carwatch refuses to start without
it, rather than write the log to the SD card under the mount point. The journal was moved
onto the stick too (#282). That evening's shakedown in the car showed what that costs:
the stick was not plugged in at boot, the mount gave up after 20 s, and the journal read
`Dependency failed for carwatch.service`: no recording at all until a reboot with the
stick in. The overlay itself did not boot on the Pi, and with no screen to see why I
cut `rofs` ("cut rofs, we'll soak without it").

**What I asked.** "so why do we need the usb i thought that was only to try rofs"

**What came back.** The agent agreed the stick existed only for `rofs`, then recommended
keeping it anyway: "It's a choice, and I'd still keep it", because it was the setup that
had passed that night's tests, it kept the log off the OS's card, and moving back meant
undoing the mount, the start rule and the journal setting before an 08:00 start.

**What I said,** in substance (the typed original is in the transcript of that night):
no stick. It is bulky and insecure; one wrong jostle in the car and the 48-hour soak is
ruined. The box is supposed to be as small and sealed as possible, not a box with an old
USB drive hanging out of it waiting to fall out.

**My judgment.** A read-only file system would be ideal for the OS, but the extra drive
was a liability in a car, which is not a stable place for hardware. The agent weighed
which setup had been tested; I weighed what the box physically has to survive.

**Outcome.** #283 cut `rofs`; #284 (`e5ef41b`, `2648ed6`, `ba47eb7`) moved the log back to
the SD card (`rofs.sh sdcard`: 2.9M on the stick, 2.9M on the card) and #286 made every
doc say SD-only. The soak and the drives after it ran SD-only: 30 key-offs, each recovered
with 0 records lost (EVALUATION §6.1). What I would do differently: decide what the box
physically has to survive (a car, no loose parts) before letting the agent build an option
that adds hardware.

### E-07 — The light that stayed yellow

**Milestone:** M4  **Date:** 2026-12-09  **Category:** hardware loop

**Context.** The L-59EGW arrived after the soak. With three female-to-female jumpers,
five resistors and no breadboard, I wired it on the deadline day: a resistor twisted onto
each outer leg, the middle leg to ground on pin 9, red to GPIO17 (pin 11), green to
GPIO27 (pin 13), clear of the PiRTC on pins 1–6. That the part has a common cathode came
from its datasheet (checked 2026-12-05); that the middle leg is the common one was the
agent's assumption, which it said, and it made the first test the check.

**What I asked.** First, why only one of three `gpioset` commands ran: I had pasted all
three at once, and `gpioset` v2.2.1 holds the line until Ctrl-C, so the other two lines
were typed into it and lost. Then: "seems stuck yellow nothing on the light changes".

**What came back.** A hypothesis, then a command to test it before touching the wires:
on the Pi a line can stay driven after `gpioset` exits, so red from the first command and
green from the second would leave both on, which is yellow. The evidence:

```text
camden@raspberrypi:~ $ pinctrl get 17,27
17: op -- pd | hi // GPIO17 = output
27: op -- pd | hi // GPIO27 = output
```

`pinctrl set 17,27 op dl` turned it off, and each pin alone lit red, then green: the
wiring was right. After `install.sh` with `LED_PINS=17,27` it showed steady yellow again;
the journal had `light_on chip=/dev/gpiochip0 lines=2`, and the agent read
`src/supervisor/sup.c` to show the box stays `BOOTING`, steady yellow, until its first
sample, so with no adapter in reach that was correct. On the demo bench every state
matched its logged event: `from=booting to=running`, the `pkill -9 -x obdd` giving
`to=degraded` and `to=running` 1.002 s later, and the silenced dongle giving
`to=waiting`.

**My judgment.** Claude makes some kinds of debugging far easier, especially when I am
pushing past what I am comfortable experimenting with. "Stuck yellow" looked like a wiring
fault; one command showed it was a pin state, before I rewired anything.

**Outcome.** `experiments/pi-20261209/light-bench.txt`; DESIGN §6 records the pins;
PR #315, `ledpins` (#217) closed. What I would do differently: run one command at a
time, and read the pins' state (`pinctrl get`) before touching the wiring.
