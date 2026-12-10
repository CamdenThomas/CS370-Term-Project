# docs/ — the index

`CLAUDE.md` holds the rules, this file says where everything else lives, and each topic
has one **source**. When two documents disagree, the source wins: fix the other one.
`D-###` labels cite the old decision log, removed on 2026-10-28
(`git show 8c09b3d:docs/DECISIONS.md`; D-046 is its last entry).

## Where each topic lives

| Topic | Source | Must agree with |
| --- | --- | --- |
| Rules for every session, git and PRs | [`../CLAUDE.md`](../CLAUDE.md) | `.gitmessage`, the PR template |
| Why those rules; the board, cutting, repo settings | [`PROCESS.md`](PROCESS.md) | — |
| Open work, questions, dates, exit criteria, M5 deliverables | [`milestones.md`](milestones.md) | GitHub (synced from it) |
| Who owns what (D-026) | [`DESIGN.md`](DESIGN.md) §9 | `CLAUDE.md` §6 |
| Processes, rings, sockets; storage; failure modes; light | [`DESIGN.md`](DESIGN.md) §1, §4–§6 | README |
| Query verbs and reply records | [`API.md`](API.md) | `include/interface/kv.h`, README |
| Evaluation targets, then results | [`DESIGN.md`](DESIGN.md) §8, then [`EVALUATION.md`](EVALUATION.md) | — |
| Parts, wiring, measurements | [`HARDWARE.md`](HARDWARE.md) | README, DESIGN §6 |
| The cars' sensors; surveying and logging a car | [`PID_SURVEY.md`](PID_SURVEY.md) | DESIGN §3 |
| The demo bench and its live faults | [`DEMO.md`](DEMO.md) | `scripts/demo_bench.sh` |
| The 48-hour soak | [`../soak/README.md`](../soak/README.md) | DESIGN §7 |
| Bench experiments on the Pi and their raw results | [`../experiments/README.md`](../experiments/README.md) | EVALUATION §2, §3, §6 |
| The Python tools | [`../tools/README.md`](../tools/README.md) | — |
| Transcript copy-out | `../partners/<name>/transcripts/README.md` | `CLAUDE.md` §0 |
| Markdown and spelling rules | [`../.markdownlint.jsonc`](../.markdownlint.jsonc), [`../cspell.json`](../cspell.json) | — |
| The rubric | [`handout/CS370-TermProject.md`](handout/CS370-TermProject.md) | everything |

## Graded documents

| Document | Answers | First author | Due |
| --- | --- | --- | --- |
| [`PROBLEM.md`](PROBLEM.md) | Who is this for, what goes wrong without it, and why a device? | Camden; Lance wrote its header and risk (c94da22) | M1 |
| [`DESIGN.md`](DESIGN.md) | How is it built, which mechanisms, how does it fail, what will we measure? | Camden | M2, as built at M5 |
| [`EVALUATION.md`](EVALUATION.md) | What did we measure, and what are the limits? | Camden (skeleton) | M5 |
| [`../README.md`](../README.md) | What carwatch is, and how a TA gets it running on a clean Pi | Camden | M5 |

No document has an owner (D-026): "first author" is history, not an assignment. Each
partner's PROMPTLOG, REFLECTION and raw transcripts are in [`../partners/`](../partners/).
