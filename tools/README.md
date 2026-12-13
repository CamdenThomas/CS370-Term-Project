# tools/ — the Python, none of it in the product

<!-- cspell:words democheck demoview logcapture -->

The product is C (`src/`). Python lives only here and in its tests, `tests/tools/`
(CLAUDE.md §2.5), and no graded mechanism hides in it. Every record a tool writes carries
its `src`: `live` only for `pidscan` and `obdlog` talking to a real car, otherwise
`replay` or `synth`, all the way to the report.

**Setup:** `make toolcheck` builds `.venv/` from `requirements-analysis.txt` (pyserial,
matplotlib, numpy) and runs `tests/tools/`. Run a tool as
`PYTHONPATH=tools .venv/bin/python tools/<tool>.py`; each one's docstring is its manual.
Logging alone needs only `requirements.txt`; `obdlog --gps` needs `requirements-gps.txt`.

## Survey and record a car

| Tool | Does |
| --- | --- |
| `pidscan.py` | Mode 01 supported-PID survey of one car: protocol, battery, VIN hash, one reading per PID (`docs/PID_SURVEY.md`). |
| `obdlog.py` | Drive logger: every supported PID to JSONL, rpm and load one request in four, every answering ECU's line kept (D-033, D-044). `scripts/capture.sh` wraps it with `pidscan` and `obdsum` and commits the capture. |
| `obdsum.py` | Per-PID summary of a drive log: rates, gaps, events. |
| `obdplot.py`, `obdview.py` | A drive log as PNG figures, or as one offline HTML page to scrub and zoom. |

## Stand in for the car

| Tool | Does |
| --- | --- |
| `obdsim.py` | The fake OBD2 port: an ELM327 emulator on a pty, serving a scripted drive (`synth`) or a recorded one (`--capture`, `replay`), with faults on cue for the demo (`docs/DEMO.md`). Never the soak's data source (D-023). |
| `demoview.py` | The demo's window (`scripts/demo.sh`): a line every 2 s read back from the log, the product's events in plain words, the recovery banner after a power pull, fault keys, and a recap. |
| `democheck.py` | The demo's health panel on the laptop: one SSH connection to its own `--probe` on the Pi, a read-only reading every 3 s (processes, clock module, power, light, storage, Wi-Fi, faults). |
| `logcapture.py` | A stretch of one boot of storaged's log as a capture `obdsim --capture` serves byte for byte, label unchanged; refuses a stretch with an alert in it. |

Replaying a capture through the real pipeline is C, not a tool: `make replay FIX=...`
(`obdd --replay`, `scripts/replay.sh`).

## Score the soak

| Tool | Does |
| --- | --- |
| `faultlog.py` | The soak's phone notes (`14:02 vac on`) to the ground-truth CSV of induced faults; refuses any line it cannot read for certain. |
| `soakreport.py` | From storaged's log: sessions and recovery losses, events, per-process CPU and RSS against DESIGN §8, verdicts; `report.txt`, CSVs, `rss.png`. |
| `faultscore.py` | analyzed's alerts against the ground truth: caught, named right, latency, confusion matrix, false alarms per 10 running hours. |
| `expkill.py` | One run of `scripts/exp_kill.sh`: per child, time from `kill -9` to the supervisor's exit and restart events, obdd's time to read again, the box's states, descriptor growth (EVALUATION §6.2). The other bench experiments are `scripts/exp_hog.sh`, `exp_batch.sh` and `exp_pull.sh`. |

## Run the project

| Tool | Does |
| --- | --- |
| `board_sync.py` | Makes GitHub's issues and board match `docs/milestones.md` (D-020). |

## Shared code

`obdlib.py` (ELM327 reply parsing, Mode 01 decoding, the VIN hash), `elm.py` (one adapter
session), `cwlog.py` (storaged's log, committed batches only, and the event codes from
`include/common/events.h`), `macgps.py` (optional Mac location for `obdlog --gps`).
