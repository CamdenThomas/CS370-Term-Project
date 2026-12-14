# The query interface: what the phone page can ask

<!-- cspell:words airfuel coldsoak -->

**Status: signed.** Written 2026-12-02 by Claude in Camden's session (board item
`ipcspec`); Lance signed the reply records as written, and Camden and Lance chose option B
in section 5, at their meeting on 2026-12-02 (`apisign`, `apiroute`). It fixes the request
lines and the reply records that `statusd`'s real source must give, so the page Lance is
building and the daemons Camden is building meet in one place. Where it differs from
Lance's synthetic source (`src/interface/synth_source.c`), it says so and why.

The grammar is Lance's and is not changed here: one request line in, zero or more record
lines out, then `ok` or `err <code> <reason>` (`include/interface/kv.h`). A quoted value is
a string, a bare one a number or `null`. Every record carries `src="live|replay|synth"`
(CLAUDE.md §2.7). The example lines below are made up.

## 1. Transport (D-043, unchanged)

`/run/carwatch/ctl.sock`, a Unix `SOCK_STREAM` socket, mode 0660. A client sends one
request line of at most 512 bytes, reads the reply to its terminator, and the server
closes the connection. `statusd` turns each reply into JSON (`include/interface/route.h`):
`{"ok":true,"records":[{"tag":"proc",...}]}` or `{"ok":false,"code":...,"reason":...}`.

## 2. The verbs

| Request line | HTTP route | Answers |
| --- | --- | --- |
| `status` | `/api/status` | the box now: each daemon, the ring, the dongle, the light, the clock |
| `verdicts since=WHEN` | `/api/verdicts` | every alert analyzed raised, active or ended |
| `faults since=WHEN` | `/api/faults` | detection, degradation and recovery events from every daemon |
| `series pid="0C" from=WHEN to=WHEN` | `/api/series` | one sensor's readings in a window of at most an hour |
| `trends` | `/api/trends` | each fault area's newest cross-drive trend, once it has one; see 4.6 |
| `baseline pid="0C"` | none | the learned normal of one sensor; see 4.5 |

`WHEN` is `now`, a relative `-<n>s|m|h`, or Unix seconds, exactly as the synthetic source
parses it today. `since` defaults to the start of the current boot.

### 2.1 The report file (D-028)

`GET /report.csv` is not a verb: `statusd` asks the source for `verdicts`, then
`faults`, with the default window above, and joins the two replies into one file, which
the Faults panel offers as a download. It takes no query; one is a 400. Added
2026-12-11 beside the signed verbs; it changes none of them.

- **Columns,** in order: `record`, `id`, `t_s`, `end_s`, `boot`, `area`, `pid`,
  `score`, `bin`, `state`, `why`, `kind`, `source`, `code`, `detail`, `src`. `record`
  is the reply's tag, `verdict` or `fault`. A verdict's `start_s` fills `t_s`. A cell
  is empty when the field is `null` or the record does not have it.
- **Format:** `text/csv`; each row ends in a carriage return and a line feed. A string
  is always in quotes; one that starts with `=`, `+`, `-` or `@` gets a leading `'`, so
  a spreadsheet shows it and does not run it. A number is bare.
- **Label:** every row carries `src=live|replay|synth` (CLAUDE.md §2.7).
- **Size:** the body is at most 48 KB. A report that would not fit ends, on a whole row,
  with a `truncated` row.
- **Refusals** are plain text, not JSON, because a browser follows the link: `503` if
  the source is down, `500` for a reply that is malformed or too large.

## 3. Time

Wall time is trusted only when the clock module (a DS3231) has kept it across the power
cut (DESIGN.md §6); without the module, or with its backup lost, it can be wrong. Every
history record therefore carries `boot=` beside `t_s=` (Unix seconds), and `status` says
whether wall time is trusted. While it is not, the page should show times as "boot 41, 12
min in" rather than a clock time.

## 4. Reply records

### 4.1 `status`

```text
proc name="obdd" state="up" pid=412 uptime_s=5310 restarts=1 rss_kb=2140 cpu_pct=1.8 src="live"
ring name="obd" depth=3 capacity=4096 src="live"
box state="running" light="green_pulse" dongle="up" time_trusted=0 src="live"
srcmix live=118204 replay=0 synth=0 src="live"
ok
```

- `proc`: one line for each of `supervisor`, `storaged`, `obdd`, `analyzed`, `statusd`.
  `state` is `up`, `restarting` (in backoff), `failed` (the storm guard gave up for five
  minutes) or `off` (started `--without` it). All of it is the supervisor's own table and
  its `/proc/<pid>/stat` reads.
- `box`: the supervisor's box state (`booting`, `waiting`, `running`, `degraded`) and the
  light pattern it is showing. `dongle` is `up` while the ring's head moves and `quiet`
  when it has not moved for 10 s.
- **Changes from the synthetic source:** `ambientd`, the `ambient` ring and `probe=` are
  gone (cut 2026-10-28). `link` becomes `box`. `events=`, `drops=` and `overruns=` are
  dropped: the supervisor does not count them, and nothing else would.

### 4.2 `verdicts`

```text
verdict id=88213 area="airfuel" pid=null score=5.3 bin="r0/l0/c2" state="ended" start_s=1764703120 end_s=1764703168 boot=41 why="dwell" src="live"
verdict id=90377 area="sensor" pid="0F" score=100 bin="r0/l0/c2" state="active" start_s=1764704002 end_s=null boot=41 why="pinned" src="live"
ok
```

One record per alert analyzed sent (event `0x0401`), joined to the clear that ended it
(`0x0402`). `id` is the alert record's sequence number in the log, so it is the same on
every read and across restarts. `area` is `cooling`, `airfuel`, `sensor` or `unknown`
(DESIGN.md §3); `pid` names the sensor only when `area` is `sensor`. `score` is the
alert's peak squared Mahalanobis distance per sensor in its group, d²/k, where 4 trips an
alert and 100 stands for a sensor fault.

**Changes from the synthetic source:** `air_fuel` becomes `airfuel`, the name analyzed
logs. `residual` becomes `score`. `sensors="ltft,maf"` becomes `pid` plus `bin`, because
the area rule names a group, not a pair. Trends (Theil–Sen) are shown, not claimed
(2026-12-02), and are left out of this verb; `trends` (4.6) carries them.

### 4.3 `faults`

```text
fault t_s=1764703001 boot=41 kind="detection" source="supervisor" code="child_exit" detail="name=obdd pid=412 signal=9 up_ms=5310000 restart_ms=1000" src="live"
fault t_s=1764703002 boot=41 kind="recovery" source="supervisor" code="child_start" detail="name=obdd pid=419" src="live"
ok
```

Each is one event record from the log (`include/common/events.h`); `detail` is the event's
own text, cut to 95 bytes. `kind` follows the rubric's three words:

| `kind` | events |
| --- | --- |
| `detection` | `child_exit`, `ring_backlog`, `link_lost`, `reply_bad`, `pid_absent`, `mil_on`, analyzed's `alert` and `coldsoak` |
| `degradation` | `child_failed`, `box_state` to `degraded` |
| `recovery` | `child_start` after an exit, `reconnected`, `pid_present`, analyzed's `clear`, `box_state` from `degraded`, and storaged's boot record when it recovered a torn log |

`ecu_silent` and `ecu_awake` are key-off and key-on, not faults, and are left out.

### 4.4 `series`

```text
sample pid="05" t_s=1764703120 value=89.6 boot=41 src="live"
ok
```

Unchanged from the synthetic source except `boot=`, and that a missing reading is simply
absent rather than `value=null`: the log holds no record for a reply that never came, so
a gap shows as time between samples, and `faults` says why (`pid_absent`, `link_lost`).
At most 300 samples; a longer window is thinned evenly.
`pid` is any Mode 01 PID the car listed as supported (43 on the Forester); `probe` is gone.

### 4.5 `baseline`

Proposed: **not served for the final submission**, and `err unavailable` as today.
Analyzed rebuilds its baselines from the log and serves no queries, so serving this would
need a fourth socket for a view the claim does not depend on.

### 4.6 `trends`

```text
trend area="cooling" slope_per_day=0.12 mean=1.4 drives=6 boot=41 wall_s=1764703120 src="live"
ok
```

Added 2026-12-14 (Lance, so the Trends tab has a source). One record per area that has a
trend, the newest one analyzed logged (event `0x0406`, `EV_ANA_TREND`): `slope_per_day`
is the Theil–Sen slope of the area's per-drive mean d²/k, `mean` the drive that just
ended, `drives` how many drives the slope used, `boot` and `wall_s` that drive's boot and
end time. An area with fewer than `TREND_MIN_DRIVES` drives, or whose drives had no
trusted wall time, has no record, so a fresh box answers just `ok`. `area` is as in 4.2.
Trends are shown, not claimed; no threshold calls a slope good or bad.

## 5. Who answers: option B, chosen 2026-12-02

D-043 has the supervisor answer `status` and forward the history verbs to query sockets
in `storaged` and `analyzed`. Since then analyzed has come to rebuild everything from the
committed log (2026-12-02), which opens a simpler route.

| | A: D-043 as drafted | B: the reader reads the log (recommended) |
| --- | --- | --- |
| `status` | supervisor | supervisor, on `ctl.sock` |
| `verdicts`, `faults`, `series`, `trends` | storaged, through the supervisor | `statusd`'s source follows the committed log itself with `src/analysis/logread.c`, as analyzed does, keeping every verdict and fault event (a few per drive) and the last hour of samples in memory |
| New sockets | three (supervisor, storaged, analyzed) | one (supervisor) |
| Risk | storaged, the process mechanism D depends on, parses requests and reads while it writes | `statusd` holds about 1.5 MB more; D-043's rule "only the holder reads it" is bent, as D-031 already bends it for analyzed |
| Who builds what | Camden: three servers; Lance: a socket client | Camden: `status` on `ctl.sock`; Lance: the log-following source, reusing `logread` |

**Chosen: B** (Camden and Lance, 2026-12-02). Lance builds the log-following source by
2026-12-07, so the page shows the soak's real data before submission (`realsrc`); Camden
builds `status` on `ctl.sock`. Until the source lands, the page serves the synthetic one,
labeled `synth`.
