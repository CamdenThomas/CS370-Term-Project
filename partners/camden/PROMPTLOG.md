# PROMPTLOG — Camden Thomas

<!-- cspell:words pinctrl gpioset logdisk sdcard raspberrypi -->

**6–10 annotated episodes by M5.** Required coverage (handout §12):

- [ ] One **revised plan** — a plan you rejected or changed, and why (E-01, E-02)
- [ ] One **rejected diff** — code the agent produced that you did not merge, and what
      was wrong with it (E-06)
- [ ] One **tool-output debugging loop with real hardware evidence** — dmesg, a timing
      capture, /proc/interrupts before and after (E-04, E-07)
- [ ] One **review of your partner's work** — what you questioned, what the answer was,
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

> **DRAFT — evidence only.** Everything below the line in *What came back* is the record
> of what actually happened, assembled from the session transcript so the details are
> exact rather than remembered. **"My judgment" is deliberately empty: that paragraph is
> the graded one and the one I will be asked to defend out loud, so it has to be mine.**
> Rewrite the rest in my own voice and delete this note before committing.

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

**My judgment.**

> *(Mine to write.)* The questions worth answering here:
>
> - I accepted the rewrite rather than the five bug fixes. Was that the right call, or was
>   it scope creep dressed up as architecture? What would I say to someone who argued the
>   script was two hours from working?
> - The diagnosis came from running `gh` commands and reading my own shell history, not
>   from reading the script. Four of the five faults were invisible in the source. What
>   does that say about how I should direct the agent when something "doesn't work"?
> - The agent's original `bootstrap_board.sh` asserted a `gh issue dependency` feature that
>   does not exist, with a confident version number and date. I did not check it. What is
>   my rule for that class of claim from here on?

**Outcome.** Commits: *(fill in)*. What I would do differently: *(fill in)*.

### E-02 — Avoid Overcomplicating CAN

**Milestone:** M1  **Date:** 2026-09-21  **Category:** plan change

**Context.**

**What I asked.** The actual prompt, or its substance. Include the evidence I pasted.

**What came back.** Summarized, with the part that mattered quoted.

**My judgment.** I had been digging around into ways to make accessing CAN simple for far
too long before even beginning the dreaded goal of untangling the car's CAN messages.

**Outcome.** Commit(s), and what I would do differently.

### E-03 — Which adapter, and does it work on a Mac?

**Milestone:** M2  **Date:** 2026-10-22 to 2026-10-26  **Category:** plan

> **DRAFT — evidence only,** written by the agent from the session, like E-01. Rewrite it
> in my own voice, write "My judgment" myself, and delete this note.

**Context.** Before buying the OBDLink LX (D-019), I wanted to log a drive from my Mac to
study the data before designing the pipeline around it.

**What I asked.** Whether the LX would connect to a Mac, since OBDLink lists only Android
and Windows, and whether a cheaper adapter was guaranteed to work on both the Mac and the
Pi.

**What came back.** The agent first said "yes" too confidently, then corrected itself:
the vendor list is a support statement, macOS normally exposes a Bluetooth SPP device as
`/dev/cu.*`, but no adapter is *guaranteed* on macOS, and it found no report of the LX
itself on a Mac. It recommended buying from a returnable seller and testing at the car.

**My judgment.** *(Mine to write.)* Was "likely, not guaranteed" enough to buy on? What is
my rule for an agent's first confident answer about hardware compatibility?

**Outcome.** Bought the LX. Tools and a run book for the first drive on branch
`camden/m2/car-ready-tools` (PR #155). The Mac pairing result goes in
`docs/hardware/first-drive.md`.

### E-04 — The adapter that answered once

**Milestone:** M2  **Date:** 2026-10-28  **Category:** hardware loop

> **DRAFT — evidence only,** written by the agent from the session and the commits, like
> E-01. Rewrite it in my own voice, write "My judgment" myself, and delete this note.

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

**My judgment.** *(Mine to write.)* The simulator never showed this because a pty does
not have a link to drop. What is my rule for "it works on the simulator" from here on?

**Outcome.** Commits `b1a6819`, `02ba151`; `captures/forester/20261028T220659.957/`.
Open: whether the Pi's RFCOMM behaves the same way (`bench`).

### E-05 — Lance's bench runs, against mine

**Milestone:** M5  **Date:** 2026-12-09  **Category:** partner review

> **DRAFT — evidence only,** written by the agent from PRs #313 and #314, like E-01.
> The review itself, the answer and the outcome are mine to do and write. Delete this
> note when done.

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

**What I asked Lance.** **[Camden writes: the question(s) I put to him — for example,
whether to rebase onto main, or keep his runs as a replication beside mine — and where:
a PR comment, a text, in person.]**

**His answer.** **[Camden writes: what Lance said.]**

**My judgment.** **[Camden writes. Questions worth answering: Is a second run on a
second Pi worth more as a replication than as a replacement? What does the `fsync` p99
gap say — the card, or the method? Two people ran the same experiment the same week
without knowing: what does that say about how we split the work, and what would I
change?]**

**Outcome.** **[Camden writes: merged, rebased or closed; the commits; what changed in
EVALUATION.]**

### E-06 — The USB stick I did not keep

**Milestone:** M4  **Date:** 2026-12-04, the night before the soak  **Category:**
rejected diff

> **DRAFT — evidence only,** written by the agent from the session of 2026-12-04, like
> E-01. Rewrite it in my own voice, write "My judgment" myself, and delete this note.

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

**My judgment.** **[Camden writes. Questions worth answering: The agent weighed what
had been tested; I weighed what the box physically is in a car. Which mattered more, and
why was the agent's list missing it? It had already watched a missing stick stop the
recording that same night: why did that not change its recommendation? Was a 40-minute
undo before an 08:00 start a risk I took knowingly?]**

**Outcome.** #283 cut `rofs`; #284 (`e5ef41b`, `2648ed6`, `ba47eb7`) moved the log back
to the SD card (`rofs.sh sdcard`: 2.9M on the stick, 2.9M on the card) and #286 made
every doc say SD-only. The soak and the drives after it ran SD-only: 30 key-offs, each
recovered with 0 records lost (EVALUATION §6.1). **[Camden writes: what I would do
differently.]**

### E-07 — The light that stayed yellow

**Milestone:** M4  **Date:** 2026-12-09  **Category:** hardware loop

> **DRAFT — evidence only,** written by the agent from the session, like E-01. Rewrite
> it in my own voice, write "My judgment" myself, and delete this note.

**Context.** The L-59EGW arrived after the soak. With three female-to-female jumpers,
five resistors and no breadboard, I wired it on the deadline day: a resistor twisted onto
each outer leg, the middle leg to ground on pin 9, red to GPIO17 (pin 11), green to
GPIO27 (pin 13), clear of the PiRTC on pins 1–6. That the middle leg is the common
cathode was the agent's assumption, not read from the datasheet; it said so and made the
first test the check.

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

**My judgment.** **[Camden writes. Questions worth answering: "Stuck" looked like a
wiring fault, and it was a pin state. What made the difference between rewiring and
measuring? The leg order was a guess, made safe by testing it first: is that an
acceptable way to use an agent's guess about a part it has never seen? What would I have
done without `pinctrl`?]**

**Outcome.** `experiments/pi-20261209/light-bench.txt`; DESIGN §6 records the pins;
PR #315, `ledpins` (#217) closed. **[Camden writes: what I would do differently.]**
