# Bench run: CPU hog, 2026-12-09

`scripts/exp_hog.sh` on Lance's Pi (hostname `carwatch`, Pi 4, 1847 MB, kernel
`6.18.65+rpt-rpi-v8`, no RTC), from the working tree of `main` at `e63cc91`, 22:10 to
22:40 UTC. `obdsim` replays `captures/forester/20261028T220659.957/drive.jsonl`, so
every record is `replay`, not `live`.

- `idle/`: 15 minutes, no load.
- `hog/`: the next 15 minutes with 4 copies of `yes > /dev/null`, one per core.

Each holds `tools/soakreport.py`'s output, unedited: `report.txt`, `sessions.csv`,
`stats.csv` (every process's CPU and RSS each minute), `timing.csv` and `verdicts.csv`.

Not committed: the raw logs (`log/*.cwr`, 1.4 MB each) and `supervisor.out`, which stay on
the Pi in `/var/lib/carwatch/exp/hog-20261209T221019Z/`. The reports are derived from them
by `tools/soakreport.py`.
