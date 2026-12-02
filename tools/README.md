# tools/ — Python is allowed here (and in its tests, `tests/tools/`) only

Per the handout: the systems core is C; the interface layer may use anything, but **no
graded mechanism may hide in it.** Nothing in this directory is part of the shipped
product's runtime path.

**Present:**

| Tool | Purpose |
| --- | --- |
| `board_sync.py` | Mirrors the checklist in `docs/milestones.md` onto GitHub issues and the project board. Not a product tool at all — it is how the plan is maintained. See `docs/BOARD/BOARD.md`. |
| `pidscan.py` | Mode 01 supported-PID survey for one car: protocol, battery, VIN hash, one reading per PID. Feeds `pid-survey.md`, which sets each testbed's inputs (**D-022**). |
| `obdlog.py` | The drive logger: every supported PID to `data/drive-*.jsonl` (**D-033**), rpm and load one request in four (`--fast`), static PIDs once into the header, every answering ECU's line kept (**D-044**). Run book: `docs/hardware/first-drive.md`. |
| `obdsim.py` | The fake OBD2 port: an ELM327 emulator on a pty with a scripted drive (`--two-ecu` makes a second ECU answer some PIDs), for development and tests, never the soak's data source (**D-023**). Sessions against it are labeled `synth`. |
| `obdsum.py` | Per-session and per-PID summary of a drive log: rates, gaps, events. |
| `obdplot.py` | PNG figures of a drive log: every PID on one time axis, speed against rpm, reply intervals. |
| `obdview.py` | One offline HTML page per drive log to scrub, zoom and read every PID at once. |
| `obdbins.py` | Operating-point binning prototype: per rpm x load cell, each PID's mean and spread. A look at the data, not the product's analysis. |
| `faultlog.py` | The soak's phone notes (`14:02 vac on`, `14:12 vac off`) to the ground-truth CSV of induced faults: one row per fault with its start, end, expected area and `src`. Refuses any line it cannot read for certain. |
| `faultscore.py` | analyzed's alerts in the soak's log against `faultlog.py`'s ground truth: per area caught and named right, median latency, a confusion matrix, false alarms per 10 running hours, against DESIGN 8's targets. |
| `soakreport.py` | The soak's figures from storaged's log: sessions and recovery losses, supervisor and obdd events, per-process CPU and RSS against DESIGN 8's targets, verdicts; `report.txt`, three CSVs and `rss.png`. |
| `obdlib.py`, `elm.py`, `macgps.py`, `cwlog.py` | Shared code: reply parsing and PID decoding; one adapter session; optional Mac location; storaged's log, committed batches only. |

Replaying a capture through the real pipeline is not a tool here: it is `obdd --replay`, in
C, run by `make replay FIX=<capture>.jsonl` (`scripts/replay.sh`).

**Setup:** `make toolcheck` builds `.venv/` from `requirements-analysis.txt` (pyserial,
matplotlib, numpy) and runs the tool tests in `tests/tools/` (D-032). Run a tool as
`PYTHONPATH=tools .venv/bin/python tools/<tool>.py`. Logging alone needs only
`requirements.txt`; `--gps` needs `requirements-gps.txt`.

**The labeling rule is absolute.** Every record and log line these tools produce carries
its `src`: `live` only for `obdlog.py` and `pidscan.py` talking to a real car, otherwise
`replay` or `synth`, all the way through to
the report and the demo screen.
