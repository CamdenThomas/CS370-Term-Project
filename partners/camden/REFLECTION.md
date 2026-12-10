# REFLECTION — Camden Thomas

<!-- cspell:words pinctrl pipefail SIGPIPE -->

One page, written at M5.

> **DRAFT — the agent put the facts in; every bold bracket is mine to write.** The facts
> are from the repository, the board and my PROMPTLOG. The opinions, the "why" and the
> "what changed in me" are mine, and they are what is graded. Delete each bracket and
> this note when done.

## Where the agent was most reliable against real hardware

When I pasted the box's own output, it read it closely and asked for the one next
command that would settle the question, instead of guessing. Instances:

- The light (E-07): "stuck yellow" settled by `pinctrl get 17,27` showing both pins
  driven high, before anything was rewired.
- The first Forester drive (E-04): a survey that worked and a logger stuck at 0 samples
  on the same port, read as macOS dropping the Bluetooth link on close; one open per run
  fixed it, and the next run logged 1113 samples.
- The night before the soak (E-06): `Dependency failed for carwatch.service`, read from
  the journal, with `lsblk` showing the stick arriving after the 20 s mount wait.

**[Camden writes: which of these, or another, I trust most, and why: what was it
about the evidence that made the agent reliable there?]**

## Where it was least reliable

Instances where it was confident about something it could not see:

- `bootstrap_board.sh` (E-01) relied on a `gh issue dependency` command, "landed
  2026-06", that does not exist.
- The OBDLink LX on a Mac (E-03): first "yes", corrected to "likely, not guaranteed".
- The LED's leg order (E-07): it assumed the middle leg is the common cathode without the
  datasheet. It said it was a guess and made the first test check it.
- On 2026-10-28 it read the TA's announcement as "M3 is now a short video, with no live
  demo"; I corrected it: M3 was still the live demo, and the video was a preview.

**[Camden writes: name the one instance I count as the worst, say what caught it (an
instrument, a command, me), and what rule I now follow for that kind of claim.]**

## One bug it introduced that I caught

The agent's Pi scripts piped into `grep -q` under `set -o pipefail`. `grep -q` exits at
its first match, the command writing into it gets SIGPIPE (exit 141), and `pipefail`
then fails the whole pipeline, so a line that was found reads as missing. On the Pi,
`install.sh` told me "no heartbeat within 60 s" while the heartbeat was in the journal.
PR #279 fixed six sites in four scripts and added `tests/tools/test_pipefail.py`, which
fails while any remains.

**[Camden writes: how I noticed it was the script and not the box; what changed in my
workflow afterward.]**

## The distance between what I wanted to build and what I built

What changed, from DESIGN §11 and the board:

- **Cut before building (2026-10-28):** the DS18B20 cabin probe, the supercapacitor and a
  clean shutdown at key-off, and the trained fault classifier, replaced by a fault-area
  rule we wrote.
- **Cut during the build:** the read-only root (`rofs`) and the USB log disk (2026-12-04),
  the report generator, the second 48-hour soak, the drawn figure and the box's
  mechanical spec.
- **Narrowed in the evaluation:** 20 cable pulls on the bench instead of 50 in the car;
  no cooling fault induced; air/fuel only as a small oil-cap leak at idle; four runs per
  area, not five. The rule caught 1 of 4 sensor faults and 0 of 4 air/fuel faults, with
  1.85 false alarms per 10 running hours against a target of 1.
- **Late:** the light, fitted only after the soak and the bench (2026-12-09).
- **Not yet built:** naming an adapter that is silent from the start (`silence`); the
  soak hid 19 hours of it as `booting`.
- **The claim:** "learns the normal of the car it is installed in … names the likely
  fault area, with measured catch and false-alarm rates", never "predicts failure".

**[Camden writes: the honest accounting. Which cut I would make again and which I
regret; whether the claim we defend is supported by 1 of 4 and 0 of 4; what the
smallest version that would still have been worth building is.]**

## (Optional) The Reach

**[Camden writes, or delete this section: if the box ran in someone's car for a week,
what they would do with it and what we would change.]**
