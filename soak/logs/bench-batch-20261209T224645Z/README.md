# Bench run: fsync batch size, 2026-12-09

`scripts/exp_batch.sh` on Lance's Pi (hostname `carwatch`, Pi 4, 1847 MB, kernel
`6.18.65+rpt-rpi-v8`, no RTC, SD card `mmcblk0`), from the working tree of `main` at
`e63cc91`, 22:46 to 23:17 UTC. `obdsim` replays
`captures/forester/20261028T220659.957/drive.jsonl`, so every record is `replay`, not
`live`. `carwatch.service` was stopped for the run and started again afterward.

Three settings, 10 minutes each, one after another, the same drive:

- `per-sample/`: `--batch-samples 1`, one `fsync` per sample.
- `1s/`: the defaults (D-035), one `fsync` per second or 64 samples.
- `10s/`: `--commit-ms 10000 --batch-samples 512`.

Each holds `disk.txt` (sectors the card wrote during the setting, from
`/sys/block/mmcblk0/stat`, which counts everything the Pi wrote, not only storaged),
`storaged.out` (its `store_stats` lines), `obdd.out` and `obdsim.out`, unedited. In
`obdd.out` the first lines say `src=live` until the adapter's first reply makes it
`replay`.

Not committed: the raw logs (`log/*.cwr`, 0.8 to 3.4 MB each), which are binary. They
stay on the Pi in `/var/lib/carwatch/exp/batch-20261209T224645Z/`.
