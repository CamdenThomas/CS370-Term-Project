# experiments/ — bench runs on the Pi

One folder per day of runs, each run's output as the Pi wrote it, unedited (the linters
skip the run folders). Every record and line in them is `replay`: `tools/obdsim.py`
serves a recorded Forester drive (`captures/forester/20261028T220659.957`), so nothing
here is live data. The results are in `docs/EVALUATION.md` §2, §3 and §6.

## `pi-20261208`: the four bench experiments, Tuesday 2026-12-08

Camden ran them on the box's Raspberry Pi 4, at his desk, from main `314dd19`, with
`carwatch.service` stopped by each script and the clock trusted (`source=rtc`). The
scripts' terminal output is `exp_kill.txt`, `exp_hog.txt` and `exp_batch.txt`.

| Run | Script | What it did | Board |
| --- | --- | --- | --- |
| `kill-20261208T204049Z` | `scripts/exp_kill.sh` | `kill -9` each of the 4 children 20 times, 35 s apart, on the demo bench; `kills.csv` and expkill's `table.md` | `expkill` #92 |
| `hog-20261208T221354Z` | `scripts/exp_hog.sh` | the bench 15 min idle, then 15 min with 4 `yes` hogs (one per core), heartbeats every minute | `expdrop` #59 |
| `batch-20261208T225442Z` | `scripts/exp_batch.sh` | obdd and storaged without the supervisor, 10 min each at one `fsync` per sample, per second and per 10 s; card sectors in `disk.txt` | `expbatch` #165 |
| `pull` | `scripts/exp_pull.sh` | 20 pulls of the Pi's USB-C cable, each 30 to 90 s into a bench session; `pulls.txt` has when each was asked for | `expcrash` #60 |

To rebuild a run's report: `python3 tools/soakreport.py <run>/log -o <dir> --src replay`.
For the kill table, `tools/expkill.py` also needs the run's `supervisor.out`.

**Not committed.** The bench's stdout for the kill, hog and pull runs (`supervisor.out`,
four files, about 375 KB): Claude commits no file it has not read whole (CLAUDE.md §7.1),
and these were too long to read in the session. They are on the Pi under
`/var/lib/carwatch/exp/`. Also left out: the first exp_hog attempt
(`hog-20261208T214325Z`), which stopped at a sudo prompt after its idle half (#306 fixes
the script); the reports, which the command above rebuilds; and each run's `obd` link to
its pseudo-terminal.

## `pi-20261209`: the light on the demo bench, Wednesday 2026-12-09

`light-bench.txt` is the terminal of `LED_PINS=17,27 scripts/demo_bench.sh`, as Camden
pasted it, from the light's first run: one `pkill -9 -x obdd`, then obdsim silenced and
brought back. What Camden saw at each `from=… to=…` event is in DESIGN §6 (board
`ledpins`).
