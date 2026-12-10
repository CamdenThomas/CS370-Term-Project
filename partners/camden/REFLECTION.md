# REFLECTION — Camden Thomas

<!-- cspell:words pinctrl pipefail SIGPIPE -->

One page, written at M5.

## Where the agent was most reliable against real hardware

Claude was most reliable when I was in the thick of the soak and the fault testing and
had too many things to manage at once. It wrote scripts and answered highly specific
questions on the fly, and that kept the whole process moving. What made it reliable there
was that I pasted the box's own output, and it read that closely and asked for the one
next command that would settle the question, instead of guessing:

- The night before the soak (E-06): `Dependency failed for carwatch.service`, read from
  the journal, with `lsblk` showing the stick arriving after the 20 s mount wait.
- The first Forester drive (E-04): a survey that worked and a logger stuck at 0 samples
  on the same port, read as macOS dropping the Bluetooth link on close; one open per run
  fixed it, and the next run logged 1113 samples.
- The light (E-07): "stuck yellow" settled by `pinctrl get 17,27` showing both pins
  driven high, before anything was rewired.

## Where it was least reliable

The worst was `bootstrap_board.sh` (E-01). It relied on a `gh issue dependency`
command that it said had "landed 2026-06". The command does not exist in gh 2.100.0, so
about 90 dependency links would have quietly degraded to plain comments, and nothing in
the script looked wrong. Running `gh` caught it, not reading the code. My rule since: a
command or feature the agent cites gets checked, with `--help` or a dry run, before
anything is built on it.

Other times it was confident about something it could not see:

- The OBDLink LX on a Mac (E-03): first "yes", corrected to "likely, not guaranteed".
- The LED's leg order (E-07): which leg is the common one was a guess, not read from the
  datasheet. It said it was a guess and made the first test check it.
- On 2026-10-28 it read the TA's announcement as "M3 is now a short video, with no live
  demo"; I corrected it: M3 was still the live demo, and the video was a preview.

## One bug it introduced that I caught

The agent's Pi scripts piped into `grep -q` under `set -o pipefail`. `grep -q` exits at
its first match, the command writing into it gets SIGPIPE (exit 141), and `pipefail`
then fails the whole pipeline, so a line that was found reads as missing. On the Pi,
`install.sh` told me "no heartbeat within 60 s" while the heartbeat was in the journal.
PR #279 fixed six sites in four scripts and added `tests/tools/test_pipefail.py`, which
fails while any remains.

I caught it because the script's verdict contradicted what I could see: it said there
was no heartbeat, but the service was clearly running and its heartbeat was in the
journal, so the script was wrong, not the box.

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

Cutting the read-only root was an obvious call once I refused a loose thumb drive,
though with more time and resources I expect a second attempt at `rofs` would work. What
I most wish we had achieved is a faster boot, logging from the moment the key turns: the
first sample arrives a median 28 s after the kernel starts, so every drive loses its
first half-minute of warm-up, and a cold start is exactly where diagnosis data matters
most.

## (Optional) The Reach

In a week of use, the owner would wish the box did more with all the data it records:
more of it processed and explained on the page, not only stored. With weeks of a car's
normal instead of five hours, the same statistics we wrote (per-bin baselines, residuals
and trends) could flag a developing fault earlier, which is the claim we make, not a
prediction of failure.
