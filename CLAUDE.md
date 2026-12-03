# CS370 Term Project — Team Rules

**Project:** `carwatch`, an in-vehicle diagnostic recorder, on whenever the car is, that
learns *this* car's normal and reports developing faults before a check-engine light would.
**Team:** Camden Thomas (`crash8750@gmail.com`) · Lance Baron · CS 370, Colorado State
(Pallickara). **Rubric:** `docs/handout/CS370-TermProject.md` is law; this file is how we
obey it. Rules only: every other topic has one home, listed in `docs/README.md`; the
reasons behind these rules are in `docs/PROCESS.md`.

## 0. Every session

Claude is required in our **workflow** and forbidden in our **product** (handout §3.3,
§10.3).

**Start:** (1) `python tools/board_sync.py --status`: where we are; work comes from its open
boxes, nowhere else. (2) Say whose session it is, Camden's or Lance's. Any open task may be
taken (D-026), but not a subsystem the other partner has claimed (§6) unless told. (3)
`git status` clean, `git pull` on `main`, branch **before** the first edit.

**End, every time:**

1. Nothing uncommitted, no stray files.
2. A draft PR opened or updated, template filled, `make` / `make test` / `make asan` output
   pasted.
3. Every decision made without a human is named under "What I am least sure about" and in
   the `WHY` of the commit that enacts it.
4. `python tools/board_sync.py`, the only thing that moves cards.
5. This session's `.jsonl` copied out (`partners/<name>/transcripts/README.md`).
6. A summary: branch, one line per commit, PR link, decisions, what needs human review.

Settled choices live here and in `docs/DESIGN.md`; never change one without saying so and
getting a human yes.

## 1. Commands

```sh
make              # build everything, -Wall -Wextra -Werror clean
make test         # C tests, Python tool tests (the board among them), boundary check
make asan         # the tests under AddressSanitizer + UBSan
make memcheck     # valgrind over the test binaries
make replay FIX=fixtures/<name>   # a labeled capture through the real pipeline
make deploy PI=pi@<host>          # rsync, then build on the Pi
python tools/board_sync.py --status | --check | (no flag: reconcile)
```

**A change is DONE only when `make`, `make test` and `make asan` pass and their output is
pasted.** Not "should pass." Output. C builds on the Pi and in the Linux container only.

## 2. Hard constraints (graded boundaries)

1. **No hosted models, no network.** No LLM API, no cloud inference, no network call except
   serving the device's own LAN page. `src/` holds no HTTP client, ever; a grader confirms
   it in sixty seconds (`make boundary`).
2. **Our intelligence, our code.** Baselines, residuals, trends and the fault-area rule are
   statistics we write in C over our own data (§5). No trained model, no third-party
   weights (decided 2026-10-28).
3. **It works with the network unplugged.** Full stop.
4. **C17**, `-Wall -Wextra -Werror`, no VLAs, `goto` cleanup for multi-resource functions.
   Every allocation checked; every syscall error path handled *and logged*.
5. **Python only in `tools/`, `ui/` and `tests/tools/`.** No graded mechanism hides there.
6. **Every daemon is supervisable:** clean exit codes, no fd leaked across restart,
   heartbeat within 60 s of start, survives `kill -9` of any sibling.
7. **Replayed or synthesized data is labeled EVERYWHERE**: every record carries
   `src=live|replay|synth`. An integrity boundary, not a style choice.
8. **Never weaken, skip or delete a test to pass.** A wrong test is said to be wrong and
   fixed in its own commit, with the reason.

## 3. What we are building

A Raspberry Pi in one small box with one USB-C port, fed by the owner's charger: on at
key-on, off at key-off (every key-off is a power cut, which mechanism D recovers from), and
nothing on the car is cut. A Bluetooth Classic OBD2 adapter is read over RFCOMM as
`/dev/obd` (D-019). Testbeds: Camden's **2008 Subaru Forester** and Lance's **2015 Honda
CR-V EX-L**; neither is required of anyone (D-022). **Scope, cut 2026-10-28 with the TA:**
no battery, supercapacitor, cooling or sensor of our own; the engine's sensors over
Bluetooth and a phone page over the box's own Wi-Fi (D-013) are the product. Mode 01
(D-012) reads every sensor the car publishes (43 on the Forester, `captures/forester/`);
the device learns this car's normal per operating point, flags what leaves it and names the
likely fault area. One tri-color light shows its state (D-027). A rough first draft.

**The claim we defend (D-021, D-022):** *"learns the normal of the car it is installed in
across its engine sensors, flags behavior outside it and names the likely fault area, with
measured catch and false-alarm rates on faults we induce."* Never "predicts failure"
(handout §5).

## 4. Mechanisms

Committed and measured: **D** (append-only, crash-consistent storage) and **E**
(multi-process with a supervisor). **B** and **F** declined (no sensor of our own). **A**,
**C** and raw CAN are stretch.

## 5. The intelligence

All ours: operating-point bins → per-bin baselines → Mahalanobis residuals → Theil–Sen
trends → a fault-area rule (which sensor group carries the residual) → a state machine with
hysteresis, shown as trends and statistics on the phone page. Every diagnostic needs two
cooperating sensors.

## 6. Ownership

No pre-assigned owners (D-026). A subsystem belongs to whoever lands its first substantive
commit (`docs/DESIGN.md` §9): first authorship and answerability at the defense, not
exclusivity.

## 7. Git and pull requests

Why history is graded, with worked examples: `docs/PROCESS.md`.

**7.1 The five absolutes.** Short of an explicit human override in the current session,
Claude may never: (1) commit to `main`; (2) merge, approve or close a PR (only a human
merges); (3) `push --force` or force-with-lease, rebase a pushed branch, amend a pushed
commit, or `reset --hard` anything pushed; (4) `git add -A`, `git add .` or
`git commit -a` (stage explicit paths); (5) commit a file whose full current contents were
not read this session. Breaking one is a stop-work event: say so, no workaround.

**7.2 Branches.** `<owner>/<milestone>/<slug>` (`camden/m3/obd-reader`): one purpose, one
session, three days at most, from freshly pulled `main`. Unrelated work found mid-branch
gets its own branch; branching from an open branch is said in the PR.

**7.3 Commits.** One responsibility: the reviewer approves it as **one yes-or-no
decision**, and its purpose fits one sentence without "and". Tests ship with the behavior.
Refactors, formatting, renames and moves are separate, labeled commits; two subsystems,
two commits; docs, one resolved question per commit. **Every commit builds and passes on
its own.** Past ~400 lines, say in `WHY` why it is indivisible.

**7.4 Messages.** `.gitmessage`: `M<n> <area>: <imperative summary>`, then `WHAT` /
`WHY` / `REVIEW` / `VERIFY`. `<area>`: `obd`, `ipc`, `store`, `analysis`, `supervisor`,
`interface`, `common`, `build`, `tests`, `tools`, `soak`, `hw`, `docs`, `process`.
**Banned:** `wip`, `fix`, `fixes`, `updates`, `misc`, `cleanup`, `changes`, `more work`,
`address feedback`, or anything that does not say what changed.

**7.5 Pull requests.** One reviewable claim, titled like its lead commit; a title that needs
"and" is two PRs. A draft **from the first commit**. Touching the other partner's area:
titled `[cross]`, *their* review. Body: `.github/PULL_REQUEST_TEMPLATE.md`, every section
filled, `Closes #<n>`, a non-empty "What I am least sure about", **verbatim** `make` /
`make test` / `make asan` output. Never marked ready with a section unfilled.

**7.6 The merge gate.** **If the reviewer does not understand a line, the PR does not
merge.** Explain it in a comment, split the commit, or rewrite it simpler; never "trust
it". The reviewer's questions: the PR template.

**7.7 Decisions.** A decision and the code that enacts it share a commit, whose `WHY` says
who decided it.

**7.8 When to stop.** Do not commit a change with two inseparable responsibilities, one that
needs a decision no human made, touches the other partner's area by more than a line,
weakens a test, leaves `make` / `make test` / `make asan` red, or guesses at hardware
without evidence (§8.4). **Add an open box to `docs/milestones.md` instead**, run sync, and
go on with what is unblocked.

**7.9 Volume.** ≥ 40 meaningful commits over the semester, both partners well represented.

**7.10 The board.** **`docs/milestones.md` is the board** (D-020): one checkbox, one issue.
Never create, retitle, re-milestone or re-assign an issue with `gh` or the web: edit the
line and run sync. Never type or change a `<!-- #n -->` tag. Humans may comment and close
on GitHub. **Claude never ticks a question, decision or hardware line.** How-to and
repository settings: `docs/PROCESS.md`.

## 8. Workflow

1. **Plan first.** A multi-file or algorithmic change: plan mode, wait for approval.
2. **Explore before writing.** Read the code and the datasheet; say what you read.
3. **Tests lead.** New behavior gets a test that fails first.
4. **Evidence over assertion (handout §10.2).** No hardware fix from a verbal description.
   Paste the artifact: `dmesg`, the raw adapter replies, `vcgencmd get_throttled`, the
   timing histogram. Without evidence, say what to capture; a measured voltage beats any
   opinion.
5. **Adversarial review.** Every milestone's diff: a fresh-context agent review *and* the
   other partner's.
6. **Smallest diff that passes.** Do not improve what nobody asked about.
7. **Run to completion; declare blockers.** Stop with a board line at a decision that
   needs a human.
8. **Credit discipline.** Few tool calls, no re-reads of what is in context, no
   re-derivation of settled results, independent work batched, smallest edits.
9. **Lint-clean writing.** Every `.md` passes markdownlint (`.markdownlint.jsonc`) and
   every file passes cSpell en-US (`cspell.json`), D-018.

## 9. Records and deliverables

Transcripts: copied out every session, raw, never edited (`partners/<name>/transcripts/`).
`partners/<name>/PROMPTLOG.md`: episodes written as they happen. Deliverables: handout §12,
checked off in `docs/milestones.md` M5. Open questions live on the board, never in a doc.
