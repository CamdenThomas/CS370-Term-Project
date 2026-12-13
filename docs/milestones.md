# Milestones

**This list is the board.** Every checkbox below is one GitHub issue (D-020). Tick a box
when the thing is true, run `python tools/board_sync.py`, and GitHub follows: the issue
closes, the table's progress updates, and the project board moves the card to Done. Add a
line to add an issue; sync writes its hidden `<!-- #n -->` tag. How it works:
`docs/PROCESS.md`, "The board".

Bold lines are each milestone's exit criteria; the plain lines under them are the tasks
that get there. A trailing `` `slug` `` is the short name other docs cite. Open lines have
no owner: any of them is for whoever is free (D-026). Ticked lines keep their `@camden` /
`@lance` as the record of who did the work.

<!-- board-sync:milestones -->

| M | Deliverable | Week | Due | Team hrs | Progress |
| --- | --- | --- | --- | --- | --- |
| M0 | Team formed; hardware ordered; repo + CLAUDE.md initialized | 4 | 2026-09-20 | 2–3 | ✅ 9/9 |
| M1 | Problem memo; each partner's `.jsonl` transcripts copied out | 5 | 2026-09-27 | 3–4 | ✅ 23/23 |
| M2 | Design document; both sensors electrically alive; **baseline collection starts** | 6–7 | 2026-10-28 | 8–10 | 🟡 52/53 |
| M3 | Checkpoint demo: sensors through pipeline into storage; ≥1 menu mechanism working | 8–10 | 2026-11-01 | 25–30 | ✅ 39/39 |
| M4 | Feature freeze; 48-hour soak begins | 11–14 | 2026-12-04 | 30–40 | 🟡 33/48 |
| M5 | Final submission: system, soak logs, eval report, process artifacts, transcripts | 15 | 2026-12-09 | 10–14 | 🟡 8/13 |
| M6 | Demo day: live demo, fault injection, individual defenses (date verified, D-008) | 15–16 | 2026-12-14 | — | 🟡 3/13 |

<sub>Edit Deliverable, Week, Due and hours by hand; sync fills Progress and sets the GitHub
milestone due dates. Dates verified against the syllabus 2026-09-21 (D-008); M2 moved to
its Canvas date, 2026-10-28. On 2026-12-02 Canvas's TPD3 (M4, M5 and M6 in one team
submission) set M5 to 8 pm 2026-12-09 and demos to 12-09 through 12-16 in CSB120, signup
closing 12-06; M4 is the soak's start in the Forester, moved from 12-03 to Friday 12-04
by Camden on 2026-12-02 so the 48 hours fall where there are fewest classes.</sub>
<!-- /board-sync:milestones -->

Note: the soak runs in the Forester from the morning of Friday 2026-12-04 to Sunday
12-06. The handout recommends margin to run it **twice**: a second 48 hours must start
by 8 pm 2026-12-07 to end before submission.

## M0 — Team formed; hardware ordered; repo + CLAUDE.md initialized

- [x] **Repo initialized, `CLAUDE.md` written and committed** <!-- #116 -->
- [x] **Directory structure and build system in place; `make` is green on stubs** <!--
      #117 -->
- [x] **Board live on GitHub, driven from this list** <!-- #118 -->
- [x] **Team registered as Camden Thomas + Lance Baron** `team` @camden <!-- #3 -->
- [x] **Lance's Honda year/model recorded (D-007)** `honda` @lance <!-- #5 -->
- [x] **Milestone dates verified against the syllabus (D-008)** `dates` @camden <!-- #6
      -->
- [x] **`cleanupPeriodDays` raised on both partners' machines** `cleanup` @camden <!-- #9
      -->
- [x] **Branch protection set on `main` (web UI; the API cannot do it)** `ghsetup` @camden
      <!-- #8 -->
- [x] M0 review: Lance reads and signs the decision log (cut 2026-10-28) `lancesign` <!--
      #10 -->

## M1 — Problem memo; each partner's `.jsonl` transcripts copied out

- [x] **`docs/PROBLEM.md` complete, all six headings, passes the phone-app test** `memo`
      @camden <!-- #15 -->
- [x] **A named user and a named vehicle, not a persona** `nameuser` @camden <!-- #14 -->
- [x] **Risk named plainly** <!-- #119 -->
- [x] **Both partners' transcripts copied to `partners/<name>/transcripts/`** `tx1` <!--
      #17 -->
- [x] **Hardware ordered (`docs/HARDWARE.md`): the dongle is bought; a USB-C cable and
      meter, two microSD cards** `order` <!-- #4 -->
- [x] M1 hardware: supported-PID survey on the Outback (cut) `pidsub` @camden <!-- #11 -->
- [x] M1 hardware: supported-PID survey on the Honda `pidhonda` <!-- #12 -->
- [x] M1 decision: is analog oil pressure available? If not, what replaces diagnostic #1?
      (cut, D-021) `oilq` <!-- #13 -->
- [x] M1 review: Lance reviews docs/PROBLEM.md against the phone-app test `memorev` <!--
      #16 -->
- [x] M1 docs: factor the plug-in product design through the repo `productform` @camden
      <!-- #86 -->
- [x] M1 docs: overhaul the repo for the Bluetooth OBD2, one-car design `overhaul` @camden
      <!-- #87 -->
- [x] M1 process: the transcript copy-out glob also matches the HW1 project folder
      `txglob` @camden <!-- #99 -->
- [x] M1 tools: board_sync still looks for docs/board.toml after the move to docs/BOARD/
      `boardpath` @camden <!-- #96 -->
- [x] M1 process: recover Camden's M0 transcripts from the Windows machine before they
      purge `txwin` @camden <!-- #97 -->
- [x] M1 tools: the 8e8c74a merge left board.toml and board.lock.json unparseable
      `boardmerge` @camden <!-- #102 -->
- [x] M1 docs: grammar, spelling and format pass over docs/PROBLEM.md `memopolish` @camden
      <!-- #103 -->
- [x] M1 docs: markdownlint and cSpell configs, and a clean pass over every doc `mdlint`
      @camden <!-- #104 -->
- [x] M1 docs: read OBD2 over a Bluetooth Classic (SPP) adapter instead of USB `btpivot`
      @camden <!-- #105 -->
- [x] M1 docs: condense CLAUDE.md into a rules-only index over the source docs
      `claudeindex` @camden <!-- #106 -->
- [x] M1 tools: make docs/milestones.md the board; retire board.toml (D-020) `boardlist`
      @camden <!-- #120 -->
- [x] M1 docs: reframe the repo as a one-car monitor that names the fault area (D-021)
      `reframe` @camden <!-- #127 -->
- [x] M1 decision: add electricalDrawing/ and the Makefile to LOCKED ownership map F.2
      (cut 2026-10-28) `ownmap` <!-- #112 -->
- [x] M1 hw: stop tracking electricalDrawing/.kicad_prl and .history (done by removing
      electricalDrawing/, c3bd8e2) `kicadtrack` <!-- #113 -->

## M2 — Design document; both sensors electrically alive; **baseline collection starts**

- [x] **`docs/DESIGN.md` complete: every handout §8 section, five pages or fewer**
      `designdoc` <!-- #28 -->
- [x] **Both sensors alive: real Mode 01 replies from a real car, captured and committed
      (`captures/forester/20261028T220659.957/`)** `firstcap` <!-- #20 -->
- [x] **Baseline data collection started on a real car; the model learns normal from it**
      (Camden, 2026-12-07: the soak's log, bin r0/l1/c2 ready at 2026-12-05T17:23:46Z)
      `baseline` <!-- #21 -->
- [x] M2 decision: 48-hour soak on a fake OBD2 port — ask Pallickara `soakq` <!-- #7 -->
- [x] M2 decision: get the professor's 48-hour soak definition (D-023) in writing
      `profmail` <!-- #131 -->
- [x] M2 docs: record the box redesign as D-022 to D-031 and bring every doc in line
      `boxdocs` <!-- #132 -->
- [x] M2 hardware: Bluetooth OBD2 adapter bring-up on the Pi, no car `bench` <!-- #18 -->
- [x] M2 hardware: supported-PID survey on the 2008 Forester, with protocol and VIN
      `pidforester` <!-- #133 -->
- [x] M2 hardware: two-node bench CAN bus — prove frames move before a car is attached
      (cut) `twonode` @camden <!-- #19 -->
- [x] M2 decision: finalize the on-disk format, including transaction, boot and shutdown
      records (Camden, 2026-12-04: as built, CWR1 in `include/store/record.h`, D-034)
      `recfmt` <!-- #22 -->
- [x] M2 decision: fsync discipline — batch size and interval (Camden, 2026-12-04: as
      built, a commit every second or 64 samples, D-035) `fsync` <!-- #23 -->
- [x] M2 docs: architecture diagram with a rate on every arrow `archdiag` <!-- #24 -->
- [x] M2 docs: failure-mode table `failtable` <!-- #25 -->
- [x] M2 docs: evaluation plan with committed target numbers `evalplan` <!-- #26 -->
- [x] M2 docs: constraints and substitutions section `substit` <!-- #27 -->
- [x] M2 hw: populate CS370_Project_Library.kicad_sym (cut 2026-10-28) `symlib` <!-- #29
      -->
- [x] M2 hw: draw the Power block (USB-C sink, protection, limiter, supercapacitor,
      converter) (cut 2026-10-28) `schpower` <!-- #30 -->
- [x] M2 hw: draw the CAN block (cut 2026-10-28) `schcan` <!-- #31 -->
- [x] M2 hw: draw the Pi interface block (light, source-present, halt-done) (cut
      2026-10-28) `schpi` <!-- #32 -->
- [x] M2 hw: measure MCP2515 module VCC and MISO with the Pi DISCONNECTED (cut) `meterv`
      @camden <!-- #33 -->
- [x] M2 hw: make hwcheck green; regenerate wiring.md and BOM.md from the schematic (cut
      2026-10-28) `hwgate` <!-- #34 -->
- [x] M2 process: transcript copy-out `tx2` <!-- #35 -->
- [x] M2 hardware: measure Bluetooth and Wi-Fi sharing the Pi 4's one radio (cut
      2026-12-04, Camden: obd_stats' reply times in the soak are the only measure) `btcoex`
      <!-- #110 -->
- [x] M2 decision: add a sensor on the Pi itself — MPU-6050, DS18B20, both, or neither?
      (answered 2026-10-28: neither) `pisensor` <!-- #93 -->
- [x] M2 hardware: order the DS18B20 probe and its 4.7 kΩ resistor, once drawn (D-037)
      (cut 2026-10-28) `probeorder` <!-- #168 -->
- [x] M2 hardware: DS18B20 bench bring-up on the Pi, with a `w1_slave` read pasted (cut
      2026-10-28) `probebench` <!-- #169 -->
- [x] M2 hardware: meter the owner's charger: dead at key-off, live in ACC, a crank dip
      that reboots the Pi, `vcgencmd get_throttled` (cut 2026-12-04, Camden: no meter
      before the deadline; the soak's key cycles are the evidence) `keyoff` <!-- #61 -->
- [x] M2 hardware: measure the OBD2 dongle's key-off current from pin 16 (cut 2026-12-04,
      Camden: no meter before the deadline) `dongledrain` <!-- #134 -->
- [x] M2 docs: power worksheet: Pi draw by state, shutdown and crank energy, bank size
      (cut 2026-10-28) `powerspec` <!-- #135 -->
- [x] M2 docs: power-event state machine and the grace period (cut 2026-10-28) `shutfsm`
      <!-- #136 -->
- [x] M2 docs: tri-color light patterns, priority, the boot state and the LED part
      (DESIGN §6, "The light, as built"; fitted 2026-12-09) `ledspec` <!-- #137 -->
- [x] M2 docs: report contents and format, box fault versus car fault (cut 2026-12-07,
      Camden: the report generator is cut) `reportspec` <!-- #138 -->
- [ ] M2 docs: real-time clock: part, backup cell, cabin temperature rating `rtcspec` <!--
      #139 -->
- [x] M2 docs: boot-time budget and what the first minute of a drive loses (DESIGN §6:
      first sample 28.0 s median after the kernel starts, 19 key-ons) `bootbudget`
      <!-- #140 -->
- [x] M2 docs: box mechanical spec: size, vents, heat-rated plastic, antenna clearance
      (cut 2026-12-07, Camden: no time before the deadline) `enclspec` <!-- #141 -->
- [x] M2 hardware: record the supply dip at crank with a meter (cut 2026-10-28) `cranklog`
      <!-- #142 -->
- [x] M2 hardware: supercapacitor bench test into a dummy load, no Pi, after the design is
      signed (cut 2026-10-28) `capbench` <!-- #143 -->
- [x] M2 docs: drawn architecture figure in docs/figures/, from DESIGN.md §1 (cut
      2026-12-07, Camden: §1's text diagram, a rate on every arrow, stands) `archfig`
      <!-- #156 -->
- [x] M2 decision: raw-log retention and rollup, by whole segments (D-034) (Camden,
      2026-12-04: keep every segment; nothing deletes or rolls up) `retention` <!-- #157 -->
- [x] M2 question: PID_SURVEY.md records the VIN hash only, or the raw VIN too? (Camden,
      2026-12-04: the hash only) `vinsurvey` <!-- #158 -->
- [x] M2 hardware: try obdlog --gps on the Mac once; record whether it works (cut
      2026-12-04, Camden: stale, nothing uses GPS) `gpstest` <!-- #159 -->
- [x] M2 submit: upload the zip to Canvas by 8 pm 2026-10-28: DESIGN.md as PDF, the
      transcripts, the capture video `m2format` <!-- #161 -->
- [x] M2 decision: how verdicts and supervisor events reach storage (D-031's open item)
      (Camden, 2026-12-04: as built, events over D-042's socket into storaged's batches)
      `verdictpath` <!-- #162 -->
- [x] M2 docs: name obdctl's five verbs and the supervisor socket protocol `ipcspec` <!--
      #163 -->
- [x] M2 build: `make` after `make asan` fails to link; the sanitizer build needs its own
      directory `asanbuild` <!-- #170 -->
- [x] M2 build: `make boundary` allows Unix sockets and bans every network family outside
      `src/interface/` (D-038) `boundaryrule` <!-- #171 -->
- [x] M2 build: Linux CI runs `make`, `make test` and `make asan` on every PR `linuxci`
      <!-- #172 -->
- [x] M2 tools: fix the board_sync, adapter and logger bugs the 2026-10-26 audit found
      `toolfix` <!-- #173 -->
- [x] M2 process: confirm Lance's identity in `.mailmap` (Camden, 2026-12-07: his 18
      commits show as one identity in `git shortlog`) `mailmap` <!-- #174 -->
- [x] M2 process: retire the decision log; choices live in CLAUDE.md, DESIGN.md and the
      commit that made them `dropdecisions` <!-- #186 -->
- [x] M2 docs: bring every document, the board and the tree in line with the 2026-10-28
      scope cut `scopecut` <!-- #191 -->
- [x] M2 process: every Markdown file passes markdownlint-cli2 and the whole tree passes
      cspell, with the tools' raw output exempt `lintall` <!-- #193 -->
- [x] M2 docs: replace the trained classifier with a fault-area rule and the page's trends
      `nomodel` <!-- #196 -->

## M3 — Checkpoint demo: sensors through pipeline into storage; ≥1 menu mechanism working

- [x] **`obdd` → ring → `storaged` → disk, end to end, on a real car** (Camden,
      2026-12-07: the soak's log, 436022 records, all `live`) `m3demo` <!-- #47 -->
- [x] **Mechanism D or E demonstrably working and instrumented** <!-- #121 -->
- [x] **Overnight soak-style runs already happening at small scale** (cut 2026-12-04,
      Camden: stale, the 48-hour soak replaces it) `nightly` <!-- #46 -->
- [x] **Replay harness runs a recorded capture through the real pipeline** `replay` <!--
      #45 -->
- [x] M3 capture: interrupt-driven read path for the Pi-side sensor (cut 2026-10-28)
      `canirq` <!-- #36 -->
- [x] M3 capture: --poll variant behind a flag for the mechanism-B comparison (cut
      2026-10-28) `canpoll` <!-- #37 -->
- [x] M3 obd: `obdd`: Mode 01 requester on `/dev/obd`, one request outstanding, at the
      logger's measured 20.7 replies/s `canreq` <!-- #88 -->
- [x] M3 obd: ELM327 reply parsing, Mode 01 decoding and the VIN hash in C, ported from
      `obdlib.py` with its tests `obddecode` <!-- #200 -->
- [x] M3 obd: one ELM327 session over a tty in C: prompt, timeout, resync, link lost,
      ported from `elm.py` `obdelm` <!-- #201 -->
- [x] M3 ipc: every daemon's events reach `storaged` over one `SOCK_SEQPACKET` socket
      (D-042, signed by Camden 2026-11-08) `eventsock` <!-- #202 -->
- [x] M3 ipc: `ring_depth` can report more than the capacity to an observer; `test_ring`
      failed 40 of 200 runs on arm64 Linux `ringdepth` <!-- #203 -->
- [x] M3 obd: drop `obdd --create-ring`, the bench stand-in, once the supervisor creates
      the ring (cut 2026-12-04, Camden: it stays, the experiment harnesses run obdd and
      storaged without the supervisor) `benchring` <!-- #204 -->
- [x] M3 tests: `test_elm.py` compares two reads of a moving simulated rpm; it failed 3 of
      200 runs under load `elmrace` <!-- #210 -->
- [x] M3 ambient: `ambientd` reads the DS18B20 into its own ring, labeled live (D-037)
      (cut 2026-10-28) `ambientd` <!-- #175 -->
- [x] M3 analysis: read committed records from the log as storaged appends them `logread`
      <!-- #144 -->
- [x] M3 ipc: move the ring into shared memory, prove cross-process `ringshm` <!-- #38 -->
- [x] M3 store: write path: BEGIN, records, COMMIT, one fsync per batch `storewrite` <!--
      #39 -->
- [x] M3 store: recovery: CRC scan, torn-tail and uncommitted-batch truncation
      `storerecover` <!-- #40 -->
- [x] M3 supervisor: fork/exec, waitpid, fd hygiene across restart `supfork` <!-- #41 -->
- [x] M3 supervisor: backoff and restart-storm guard `supbackoff` <!-- #42 -->
- [x] M3 supervisor: drive the tri-color light from child health and verdicts `led` <!--
      #89 -->
- [x] M3 common: wire hourly heartbeats through every daemon `heartbeat` <!-- #43 -->
- [x] M3 interface: obdctl UDS transport + status verb (cut 2026-12-02: obdctl removed;
      the supervisor answers `status` on ctl.sock, `ctlstatus`) `obdstatus` <!-- #44 -->
- [x] M3 tools: fake OBD2 port — an ELM327 emulator on a pty, labeled synth `obdsim` <!--
      #90 -->
- [x] M3 obd: `obdd --replay` reads obdlog JSONL captures into the ring at their recorded
      timing, labeled replay (synth stays synth); `replay.py` retired `replayjsonl`
      <!-- #160 -->
- [x] M3 tools: run obdlog on the Pi at every key-on until obdd exists, for baseline
      `pilogger` <!-- #164 -->
- [x] M3 supervisor: power-event handling and clean shutdown (cut 2026-10-28) `pwrmon`
      <!-- #145 -->
- [x] M3 supervisor: set the clock from the RTC at boot; flag invalid time `rtcboot` <!--
      #146 -->
- [x] M3 interface: the box's own Wi-Fi access point, WPA2, no upstream (merged in #274;
      Camden, 2026-12-04: the phone loaded the page from 192.168.4.1:8080 over it) `wifiap`
      <!-- #147 -->
- [x] M3 interface: report generator (HTML and CSV), labeled by data source (cut
      2026-12-07, Camden: never built, and the freeze forbids it now) `report` <!-- #148
      -->
- [x] M3 process: trimmed Pi image and boot-time measurement (cut 2026-12-04, Camden: no
      time before the deadline) `bootimg` <!-- #149 -->
- [x] M3 process: `provision_pi.sh` and `install.sh` take a clean Pi to a running box
      `provision` <!-- #176 -->
- [x] M3 interface: `statusd` runs as a supervised child and is built by the Makefile
      (D-043) `statusd` <!-- #177 -->
- [x] M3 interface: `statusd` serves the real source, a client of the control socket, so
      the page shows the car and not synth (cut 2026-12-02: statusd follows the log
      instead, `realsrc`) `realsource` <!-- #187 -->
- [x] M3 interface: `statusd` and its tests pass on macOS too; accept4, SOCK_NONBLOCK,
      /proc/self and SO_SNDBUF are Linux-only, so `make test` is red on a Mac (cut
      2026-11-08: C builds on the Pi and Linux CI only) `macbuild` <!-- #188 -->
- [x] M3 store: drop the probe ring and the second log namespace now that there is no
      sensor of our own `probering` <!-- #189 -->
- [x] M3 process: mount the Pi's root filesystem read-only, so a key-off cannot corrupt
      it; only the log partition is written (cut 2026-12-04, Camden: the overlay did not
      boot on the Pi and there was no screen to see why; the soak runs without it, so the
      demo does too, and the log stays on the SD card, with no USB stick) `rofs`
      <!-- #190 -->
- [x] M3 question: where the checkpoint demo runs with a live car, agreed with the TA
      (cut 2026-12-04, Camden: stale, M3 is past) `m3venue` <!-- #178 -->
- [x] M3 process: transcript copy-out `tx3` <!-- #48 -->

## M4 — Feature freeze; 48-hour soak begins

- [x] **Feature freeze: no new features after this line; bugs only** `freeze` <!-- #67 -->
- [ ] **Mechanisms D and E implemented and measured** <!-- #122 -->
- [ ] **Induced-fault captures recorded and labeled for each fault area (D-021)** <!--
      #123 -->
- [ ] **`make asan` and `make memcheck` clean everywhere** `sanitize` <!-- #70 -->
- [x] M4 tests: GitHub's build is green: the supervisor e2e leak check under a piped
      stdin, and test_elm's late reply on resync's deadline `flaky` <!-- #256 -->
- [x] **48-hour key-cycle soak begins (D-023), with the injected fault planned and
      scripted: the Forester, from the morning of 2026-12-04, every daemon running**
      `soak1` <!-- #68 -->
- [x] M4 analysis: operating-point binning (RPM x load x coolant temp) `bin` <!-- #49 -->
- [x] M4 analysis: per-bin running mean and variance (Welford) `welford` <!-- #50 -->
- [x] M4 analysis: A/B baseline checkpoints, and redo from the log after a power cut
      (cut 2026-12-02: analyzed rebuilds from the whole log at start) `persist` <!-- #51
      -->
- [x] M4 analysis: multivariate residual (Mahalanobis distance) `mahal` <!-- #52 -->
- [x] M4 analysis: robust trend estimation (Theil-Sen), shown on the page, not claimed
      (2026-12-02) `trend` <!-- #53 -->
- [x] M4 analysis: state machine with hysteresis and dwell `fsm` <!-- #54 -->
- [x] M4 tools: training pipeline and weights format with provenance header (cut
      2026-10-28: no trained model) `train` <!-- #55 -->
- [x] M4 analysis: C inference over our own weights (cut 2026-10-28: no trained model)
      `infer` <!-- #56 -->
- [x] M4 interface: remaining four obdctl verbs (cut 2026-12-02: obdctl removed)
      `obdrest` <!-- #57 -->
- [ ] M4 interface: read-only phone status page, with trends, over the box's own Wi-Fi
      `phoneview` <!-- #91 -->
- [x] M4 question: Lance signs docs/API.md's reply records, changes from the synthetic
      source included, and `baseline` left unserved (answered 2026-12-02: signed as
      written) `apisign` <!-- #225 -->
- [x] M4 question: who answers history queries: D-043's three sockets, or statusd
      following the log (docs/API.md §5) (answered 2026-12-02: statusd follows the log)
      `apiroute` <!-- #226 -->
- [ ] M4 interface: statusd's real source follows the committed log (docs/API.md §5);
      agreed 2026-12-02: Lance, by 2026-12-07 `realsrc` <!-- #229 -->
- [x] M4 supervisor: answer `status` on /run/carwatch/ctl.sock (docs/API.md §4.1)
      `ctlstatus` <!-- #230 -->
- [ ] M4 process: Lance reviews the merged #222 (supervisor) and #224 (analyzed) on
      GitHub; follow-up fixes are new PRs (agreed 2026-12-02) `latereview` <!-- #231 -->
- [ ] M4 question: what the website is and where it runs: statusd's own page, a static
      page statusd serves, or a server of its own `webplan` <!-- #232 -->
- [ ] M4 question: Lance confirms the supervisor's handover to Camden (DESIGN.md §9)
      `suphandover` <!-- #233 -->
- [x] M4 experiment: interrupt vs polling — latency distribution and CPU, idle and loaded
      (cut 2026-10-28: mechanism B declined, no sensor of our own) `expirq` <!-- #58 -->
- [x] M4 experiment: no-drop under CPU contention, proven by sequence accounting (Pi bench
      2026-12-08, replay: with 4 cores busy obdd wrote 22342 samples, ring_full=0, and
      storaged committed 22342; EVALUATION §2) `expdrop` <!-- #59 -->
- [x] M4 experiment: supervision — kill -9 each child, time detection and recovery (Pi
      bench 2026-12-08, replay: 80 of 80, detected in ≤ 3 ms, no descriptor leak;
      EVALUATION §6.2) `expkill` <!-- #92 -->
- [x] M4 experiment: crash consistency — N pulls of the USB-C cable mid-write, engine
      running (Pi bench 2026-12-08, replay, 20 pulls: 20 recovered, 0 records lost;
      EVALUATION §6.1) `expcrash` <!-- #60 -->
- [x] M4 experiment: fsync batch size — per record, 1 s and 10 s: latency, wear, loss
      (Pi bench 2026-12-08, replay; loss per cut not measured; EVALUATION §6.3)
      `expbatch` <!-- #165 -->
- [x] M4 tools: `faultlog`: write each induced fault's start and end, and score catch and
      false-alarm rates against analyzed's verdicts `faultlog` <!-- #214 -->
- [x] M4 soak: `scripts/soak_start.sh` checks the box and starts the soak from the laptop,
      and `--check` reads its health during the 48 hours `starter` <!-- #267 -->
- [ ] M4 ground truth: induce and label a vacuum leak on a testbed car `fvac` <!-- #62 -->
- [ ] M4 ground truth: induce and label a cooling anomaly `fcool` <!-- #63 -->
- [ ] M4 ground truth: sensor unplug — and demo-day rehearsal `funplug` <!-- #64 -->
- [x] M4: capture across a real oil change on the CR-V (cut, D-021) `foil` <!-- #65 -->
- [x] M4 hardware: fit the PiRTC (DS3231, from Mouser, due 2026-12-03) on the header,
      set it once, and check it after a power cut (Camden, 2026-12-04: trusted=1 after a
      power cut, with the CR1220 fitted) `rtc` <!-- #215 -->
- [x] M4 hardware: buy a CR1220 cell and fit it in the PiRTC; without it every key-off
      leaves the clock unreadable (measured 2026-12-03; Camden, 2026-12-04: fitted)
      `cell` <!-- #259 -->
- [x] M4 tools: `scripts/rtc_set.sh` fails when sudo on the Pi asks for a password, as
      it does for the user made when the card is flashed (found 2026-12-03) `password`
      <!-- #260 -->
- [x] M4 docs: the PiRTC's backup cell is a CR1220 sold separately, not built in; and
      HARDWARE.md records the paired dongle `backup` <!-- #261 -->
- [x] M4 build: `make asan` cannot run on the Pi: its kernel's 39-bit address space
      (CONFIG_ARM64_VA_BITS=39) lies below ASan's fixed allocator address, so ASan
      evidence comes from the container and CI (found 2026-12-03; Camden, 2026-12-07:
      EVALUATION §1 names the container as the sanitizer host) `sanitizer`
      <!-- #262 -->
- [ ] M4 tests: `test_server`'s accept-pause case fails under valgrind only, so `make
      memcheck` is red with 0 errors and 0 leaks in all 27 C test binaries (found
      2026-12-07) `pause` <!-- #302 -->
- [x] M4 obd: decode PIDs 4D and 4E (minutes with the MIL on, minutes since codes
      cleared), the car's own run-time witness for the soak's timeline `pid4e`
      <!-- #216 -->
- [x] M4 hardware: wire the tri-color light to GPIO pins clear of the PiRTC and record
      the pin numbers `ledpins` <!-- #217 -->
- [ ] M4 hardware: the box: shell, vents, USB-C port, light, mounting `encl` <!-- #66 -->
- [x] M4 experiment: clean-shutdown time distribution and supercapacitor margin (cut
      2026-10-28) `expshut` <!-- #150 -->
- [ ] M4 experiment: key-cycle recovery: N real cycles, unclean endings, records lost
      `keycyc` <!-- #151 -->
- [x] M4 hardware: Pi and supercapacitor temperature in a sealed shell in a hot cabin (cut
      2026-10-28) `thermal` <!-- #152 -->
- [x] M4 soak: 48-hour key-cycle run #2 (the margin) (cut 2026-12-04, Camden: soak 1
      ends Mon 12-07 08:00, and no second 48 hours fits before the 12-09 deadline) `soak2`
      <!-- #69 -->
- [ ] M4 process: transcript copy-out `tx4` <!-- #71 -->

## M5 — Final submission: system, soak logs, eval report, process artifacts, transcripts

- [x] **`docs/EVALUATION.md` written, with an honest limitations section** `evalreport`
      <!-- #73 -->
- [x] **Raw unedited soak logs committed** <!-- #124 -->
- [x] **`docs/DESIGN.md` as-built, with a changelog of what M2 got wrong** `designfinal`
      <!-- #74 -->
- [ ] **≥ 40 meaningful commits, both partners represented** `commitaudit` <!-- #78 -->
- [ ] **README verified on a clean Pi by someone who has never built it** `readmecheck`
      <!-- #75 -->
- [x] M5 tools: soak figures — RSS, CPU, event counts over 48h `plots` <!-- #72 -->
- [x] M5 docs: EVALUATION records the soak's deaf adapter: no samples from Sun 2026-12-06
      14:48 to the reconnect at Mon 11:30, the 8 boots between recovered with nothing to
      record, cause unproven (Camden, 2026-12-07: document it, no code before the demo)
      `deaf` <!-- #289 -->
- [x] M5 docs: EVALUATION and DESIGN record the fault day's choices: cooling not induced,
      the oil cap a separate small-leak group, the breather run an attempt only, no
      manifold hose opened (Camden, 2026-12-06 and 2026-12-07) `choices` <!-- #290 -->
- [x] M5 build: `install.sh` enables linger for the service user; without it RemoveIPC
      deletes the ring at every SSH logout (found in the soak 2026-12-06, set by hand on
      the Pi) `linger` <!-- #291 -->
- [x] M5 docs: PROBLEM.md as a product for any modern-car owner, with a named first user
      `memofinal` <!-- #218 -->
- [ ] M5 process: PROMPTLOG.md complete, both partners `promptlog` <!-- #76 -->
- [ ] M5 process: REFLECTION.md, both partners `reflection` <!-- #77 -->
- [ ] M5 submit: assemble the tarball and M5 transcript copy-out `tarball` <!-- #79 -->

## M6 — Demo day: live demo, fault injection, individual defenses (date verified, D-008)

Rehearse all three movements: the **demonstration** (they will unplug a sensor; graded
on graceful degradation, honest reporting through our own interface, and the log line
proving the system noticed), the **individual defense** (your subsystems line by line,
one PROMPTLOG judgment call, one question from across the ownership boundary), and **live
modification** (each partner alone at the keyboard makes one small unseen change to their
own subsystem).

- [x] M6 demo: a running car with live sensors at the demo, since the box is off at rest
      (cut 2026-12-02: the demo is the bench rig in CSB120) `democar` <!-- #153 -->
- [x] M6 demo: sign up for a slot in CSB120 before signup closes on 2026-12-06 (booked:
      Monday 2026-12-14 at noon) `demoslot` <!-- #219 -->
- [x] M6 demo: bench rig for CSB120: the Pi, obdsim replaying Forester drives labeled
      replay, the phone page, and live fault injection (kill -9, USB-C pull, dongle
      silent, a PID dropped) `demobench` <!-- #220 -->
- [ ] M6 demo: full rehearsal with surprise fault injection `demorehearse` <!-- #80 -->
- [ ] M6 demo: live-modification practice `livemod` <!-- #81 -->
- [ ] M6 demo: cross-boundary quiz `crossquiz` <!-- #82 -->
- [ ] M6 tools: a 15-minute stretch of a soak drive cut from storaged's log into an
      obdsim capture, so the demo replays real driving without looping `drivecut`
      <!-- #322 -->
- [ ] M6 tools: `scripts/demo.sh` prints a line every 2 s read back from the log, the
      product's events, a recovery banner after a power pull, and takes fault hotkeys
      `demoscript` <!-- #323 -->
- [ ] M6 tools: `tools/democheck.py`, a read-only health panel on the laptop during the
      demo: processes, clock and clock module, power, light, storage, Wi-Fi, faults
      `democheck` <!-- #324 -->
- [ ] M6 docs: DEMO.md runs the demo with `scripts/demo.sh` and `tools/democheck.py`
      `demorunbook` <!-- #325 -->
- [ ] M6 obd: a deaf adapter is named, not hidden: obdd logs repeated connect timeouts as
      an event, and the box leaves `booting` for a state the light and page show (found
      in the soak 2026-12-07; after the demo, Camden: the demo runs the soak's build)
      `silence` <!-- #292 -->
- [ ] M6 analysis: why MAF runs 2–4 raised no alert and run 1's alert never cleared,
      replaying the soak's log through `analyzed --once` (found 2026-12-07; after the
      deadline, Camden: EVALUATION states the facts only) `quiet` <!-- #296 -->
- [ ] M6 obd: obdd's lines before the adapter's banner (`start`, `tty_open_failed`,
      `bench_ring_created`) say `src=live` on the replay bench, since the label comes
      from the banner; no record carries it. A fix needs a human's choice: take the
      supervisor's `--src`, or a label for not yet known (found in the bench experiments
      2026-12-08) `banner` <!-- #307 -->
