# PROMPTLOG — Lance Baron

**6–10 annotated episodes by M5.** Required coverage (handout §12):

- [x] One **revised plan** — a plan you rejected or changed, and why
- [x] One **rejected diff** — code the agent produced that you did not merge, and what
      was wrong with it
- [x] One **tool-output debugging loop with real hardware evidence** — dmesg, a timing
      capture, /proc/interrupts before and after
- [x] One **review of your partner's work** — what you questioned, what the answer was,
      what changed

> Write these **as they happen**. A log reconstructed in Week 15 reads like a log
> reconstructed in Week 15, and one of these episodes is defended out loud on demo day.
>
> "A team whose two halves never disagreed about anything all semester has not been
> reviewing."


## Episodes
### E-01 — "Serve the existing logs" meant two different things

**Milestone:** M3  **Date:** 2026-10-28  **Category:** revised plan
**Transcript:** `11642085-fa19-4d8f-8a0f-67a6448677ab.jsonl`, rows 81–162

**Context.** Step 6 of the `statusd` plan generated a CSV report from the source. I
realized that would store the same data twice, since the box already keeps logs.

**What I asked.** "Eventually the plan is going to just serve the logs that we read from
for the source, instead of generating our own CSV from the source effectively double
storing something. Re-write the plan to serve the existing logs."

**What came back.** Claude read "logs" as the `log-<seq>.cwr` segments `storaged`
writes (D-034) and rewrote the plan: `/report.csv` became `/api/logs` and
`/logs/<name>.cwr`, with a new streaming path in `server.c` (a 16 MB segment does not fit
the 48 KB buffer or the 5 s write deadline) and an off-box `tools/cwr2csv.py`. It flagged
two things for a human: `statusd` would read the log directory itself, which bends D-043
("only control-socket verbs"), and the streaming commit was the biggest to review.

**My correction.** "When I meant logs I meant the journal text logs. Don't change any
actual files, but re-write the plan for step 6 using that instead." I then interrupted
that rewrite and chose to skip step 6: "we will just add a dummy download button down
the line."

**My judgment.** What made the `.cwr` reading wrong for us, and why
cutting step 6 was better than rewriting it a second time?

The biggest problem with reading the `.cwr` wrong was re-doing work. There was not a
need to process that into another file type, as it had planned on putting into a .csv
format, which while would make it easier to view with typical programs there would be
lots of minor decisions that would make the world of difference in how useful the
re-format actually was, so omitting it not only made that PR simpler, but reduced the
possible confusion and loss of data with re-formatting.

**Outcome.** Step 6, the one that had planned to re-format data was omitted from that PR.

---

### E-02 — `http_status_for(HTTP_OK)` returned 0, and I rejected the diff twice

**Milestone:** M3  **Date:** 2026-10-28  **Category:** rejected diff
**Transcript:** `ef45f476-8ddb-4e0c-aeb6-c6de4ae930a7.jsonl`, rows 196–240

**Context.** Writing `src/interface/http.c` for `statusd`, test first: `test_http`
failed to link, as it should, with `undefined reference to 'http_write_head'`.

**What came back.** The first `http.c` carried two mapping functions:
`http_status_for(p)`, parse outcome to number, and a static `status_text(code)`, number to
reason phrase.

**What I rejected.** The write, with these reasons: "In `http_status_for` why does
`HTTP_OK` not return 200? Then also why is there that mapping function and `*status_text`
where it takes the case number and returns a `char*`."

**What came back next.** Claude defended the split (200 is the route's decision, not the
parser's) and then said the 0 for "no refusal" was "the weakest part of that function":
a caller who forgets to check passes 0 to `http_write_head` and gets -1.

**My decision.** "Let's go with the enum trick, as it is common practice, and most IDEs
will tell you the value on hover." Claude removed `http_status_for` and made each
refusal enum value its own HTTP status (`HTTP_BAD` is 400, `HTTP_BAD_METHOD` is 405,
`HTTP_TOO_LARGE` is 431). I then rejected the rewritten `http.c` too: "Update the
hardcoded numbers with the enums for `*status_texts`, then write."

**My judgment.** What was wrong with the first diff, and why was
the second still not mergeable? What does "a refusal is its own status" buy a reader?

The function as it was written on the first time worked, but would cause a human reader
a lot of headache, as it adds multiple mapping functions in between the useful values.
The enum solution reduces the amount of code read, and allows for simpler
expansion by just adding another enum, rather than adding to the mapping function and
allows for other functions to reference the enums as well.

**Outcome.** `61be86f` (parse requests and write response heads), `b70b7b9` (refuse HEAD
explicitly). The enum solution is what is in the current interface process now.

---

### E-03 — The batch experiment that never started

**Milestone:** M4  **Date:** 2026-12-09  **Category:** hardware loop
**Transcript:** `35ca6dce-6aa1-4bd4-b2f0-536192b8146b.jsonl`, rows 191–345

**Context.** Running the three bench experiments on the real Pi (`carwatch`, Pi 4,
kernel 6.18.65) over SSH: `exp_hog.sh` first, then `exp_batch.sh`. Everything replays a
Forester capture, so every record is `src=replay`.

**What I asked.** "You should be able to run them with `user@10.252.8.251`." Only the
three latter experiments, not the repeated kill.

**What came back.** `exp_hog.sh` ran 15 minutes idle and 15 with four hogs. Then
`exp_batch.sh` stopped: `sudo: a terminal is required to read the password`. Claude's
first read was that the NOPASSWD rule works because `sudo -n -v` had passed. Its second
read corrected that: the `-v` had passed only on a credential cached from my terminal
(`timestamp_type=global`), the cache had expired, and the rule does not cover `sudo -v`.
Its test directories `exp/t1` and `exp/t2` were left behind, because `rmdir` is not in
the rule either.

**What I checked.** "So just re-confirming you just ran `exp_batch`, but
stopped early due to a timed out `sudo -v`." The answer: nothing moved, and the batch had
never started, so there was no partial data. The only output was the two sudo errors in
`~/expout/batch.out`. I refreshed the cache with `ssh -t user@10.252.8.251 sudo -v`.

**Evidence.** `batch-20261209T224645Z`, 10 minutes each: card writes 258.5 MB per-sample
(75.8x the log bytes), 13.7 MB at 1 s (14.6x), 3.1 MB at 10 s (3.7x). `fsync` p50 about
10 ms, p99 14 ms. The 1 s setting wrote 5.3% of per-sample's bytes against DESIGN §8's
one-fifth target. Under four hogs the mean CPU fell (0.24% against 0.47% idle), and
Claude recorded that as measured and unexplained, not guessed.

**My judgment.**  Which of Claude's two sudo diagnoses did the
evidence settle?

It made it clear which test failed, as I had thought it would do each test sequentially,
whereas it dispatched each test in parallel, which was an unexpected surprise. Then
simply re-running that HW test was a nice and easy outcome.

**Outcome.** The test data was added to the repo nicely.

---

### E-04 — Questioning the supercapacitor bank

**Milestone:** M2  **Date:** 2026-10-28  **Category:** partner review
**Transcript:** `f9ec3c57-fd76-4dfe-9db3-0f78fc6b52d4.jsonl`, with my earlier battery
comparison in `ea1827bd-fc5c-48f8-bef9-585638d9fdd4.jsonl` (2026-10-21)

**Context.** DESIGN §6 and D-024 (Camden's) specify a supercapacitor bank of about 10 F
to carry the Pi through a key-off. I had once been told "no supercaps or battery" in a
session of my own and had not written it down.

**What I asked.** Where the power numbers belong; whether the "no bank" decision was
documented; whether the Pi's own regulation made the bank unnecessary; how large a bank
a 5 s shutdown needs; whether such cells exist; whether the bank would double the
current drawn from the car's battery at start-up; where the 4 W figure came from; and
what recovery would look like with no bank.

**What came back.**

- **No decision to drop it.** D-024 (decided 2026-10-21) chose the bank and is marked
  unreviewed, with both our boxes empty. My own session of 2026-10-21 had leaned the
  other way ("USB-C first, add a supercap only if measurements show it's needed") and
  never fed into D-024.
- **The regulator argument.** Claude agreed a regulator cannot remove the 12 V to 5 V
  conversion, but said the bank is there for the instant the source vanishes at
  key-off, which regulation does nothing about.
- **Sizing.** 2.2 F bare, 2.9 F with margin, for 5 s at 4 W (23.5 J). D-024's "about
  10 F" comes from the 18 s case.
- **The 4 W.** "An estimate that Claude wrote into D-024... Nothing in the repo measures
  it." The Pi 4's 5 V at 3 A is the supply rating, not the typical draw.
- **Parts.** 5 F, 2.7 V cells exist at about $2, but several were out of stock or had
  22 to 24 week lead times. Claude admitted it had oversold "common".
- **Start-up current.** About double for roughly 12 s while the bank charges, under 0.5%
  of a starter's draw; the real risk is the inrush into an empty bank.
- **No bank.** Mechanism D covers it, losing up to 1 s per key-off, but every session
  would end "unclean", and the log cannot protect the SD card's filesystem from a power
  cut.

**My judgment.**  Which of my objections held (the unmeasured 4 W did)
and which did not (the regulator)?

This really was a SW solution that I was trying to implement in HW. I also am an EE
major and just tried to shoehorn in a *battery* solution initially but had not realized
the increased risk and complexity that came with that for a project that mainly is
focused on SW / firmware. The numbers that I had claude run was just the final nail in
the coffin that decided that it would have to be a SW solution.

**Outcome.** This was the final debate with claude that stopped the external HW
for shutoff protection. Talking with Camden happened in person and was not
documented with claude or git.

---

### E-05 — "How can the box report its own death?" and the grey state

**Milestone:** M3  **Date:** 2026-10-28  **Category:** revised plan (design)
**Transcript:** `11642085-fa19-4d8f-8a0f-67a6448677ab.jsonl`, rows 173–197. My answer at
row 190 is the longest message I sent in any session.

**Context.** Designing the `statusd` page, I picked a layout whose top bar is one
status bar, green or red, and asked for it explained without writing anything.

**What came back.** Claude described the bar, then added a third state I had not asked
for: grey, "can't reach the box", after three missed polls, because "a page that last
saw green and then lost contact would keep showing green."

**What I questioned.** "I am a bit confused on how the box could properly report its
status, as the website is hosted on the box itself." Claude agreed this was a real
hole and answered with a table of who notices each failure: a dead worker is seen by the
supervisor (red), a dead supervisor by `statusd` (red, 503), and a dead `statusd`, a
powered-off box or an out-of-range phone only by the phone, which shows grey. It added
that grey cannot tell those apart, so the copy must say "it may be off, out of range, or
not running", never "Box is down", and that the tri-color light (D-027) is the
independent observer.

**My decisions.** I answered Claude's three open questions in one message: "1. Grey
works now. 2. The light should be driven by the source in actual production but for now
just leave a comment in the JS. 3. Just alternate between the three colors for now,
rotating between them every 2 seconds, and put it next to the comment about needing to
be driven by the source." Claude then listed what that costs: the bar and the Faults tab
will disagree during the demo (so the bar says "DEMO: colors cycle every 2 s, this is not
real health"), grey is simulated, and the cycle sits behind one `DEMO_CYCLE` constant.
I told it not to write the plan file and to build the tab system first.

**My judgment.**  Why is grey required for honesty, and what did my
question about the box reporting on itself change in the design?

Going into that design I had the mindset that it would just be a quick way to tell if
the analysis had found anything. Claude came up with the nice idea to report for
internal errors, but failed to properly communicate that any *internal* errors was what
it was talking about as I hyper-focused on the problem with the website not being
reachable if the box was powered off. The option of gray adds another option that all
good or uh-oh, so when going to fix something in action it allows for easier debugging.

**Outcome.** `0dd5a21` (add the status page frame). The `TODO(ctlsource)` comment is
the open board item that makes the bar follow the source's `light` field.

---

### E-06 — The tabs that could be dragged off the page

**Milestone:** M3  **Date:** 2026-10-28  **Category:** bug the agent introduced
**Transcript:** `11642085-fa19-4d8f-8a0f-67a6448677ab.jsonl`, rows 274–340

**Context.** Claude built the status page frame (`page.c`): a sticky bar, four tabs
chosen by the URL hash, and a demo color cycle. It wrote `test_page` first and saw it
fail, then all three gates passed: `make test` (136 Python tests, every C test),
`make asan`, and the boundary check.

**What the tests could not show.** Claude tried a headless Firefox screenshot to look at
the page. It failed (`ls: cannot access .../now.png`), and its summary said plainly "I
haven't checked it in a browser." No test covers how a link behaves under a held mouse
button.

**What I found.** I opened the live page: "The tabs work, the bar cycles properly, the
back and forward buttons work, and the layout looks good. Notably I can 'drag' the tabs
off of their origin if I hold the click, was that an intentional feature? It just looks
like the tab ghosts over the rest of the screen."

**What came back.** "No, that wasn't intentional." The tabs and the bar were ordinary
`<a href>` links, and browsers let you drag a link by default. Claude wrote the failing
test first (exactly five elements with `draggable='false'`: four tabs and the bar), then
added `draggable='false'` and `user-select:none` so a held click does not highlight
text either. `make test` and `make asan` passed again. It said it had not re-tested the
drag itself and asked me to.

**My judgment.** What did my live check find that three green gates
could not, and what does that say about trusting "tests pass" for a page?

I used to be a web developer, so I was familiar with Firefox's headaches with some very
odd logical errors, so I was expecting something going in. There are some automated web
testing with things like selenium, but that is much more for js testing, so with the UI,
things had to just be tested manually. This goes against the everything has a test
philosophy, but the overhead to establish automated UI testing was out of scope for the
project, and at the end of the day many services are just people testing them anyway.

**Outcome.** I confirmed "The fix worked", and the fix went in `0dd5a21` with the page.
Use this episode for REFLECTION's "one bug it introduced that you caught."

---

### E-07 — "Are there not other ideas than a per key basis fix?"

**Milestone:** M3  **Date:** 2026-10-28  **Category:** revised plan (design)
**Transcript:** `ef45f476-8ddb-4e0c-aeb6-c6de4ae930a7.jsonl`, rows 539–650 and 753

**Context.** `statusd` turns the control socket's text lines into JSON for the page.
Claude had already committed the `kv` parser (`591718b`) with no quoting, so every value
was plain text with no type. It listed that as an "open limit". Then, in the breakdown
for `json.c` (row 627), it chose to write every `kv` value as a JSON string: guessing
"looks like a number" would make PID `0C` a string and PID `46` a number, so one field
would change type depending on the car.

**What I asked.** "A fair amount of the stats that we are going to send the webpage are
going to be numbers, so including doubles and ints make sense, lets look into how we could
implement that."

**What came back.** Claude added `json_int`, `json_uint`, `json_double`, `json_null` and
`json_number` to the writer. For turning text into numbers it compared three options:
guess from the value (rejected, for the PID reason above), a per-key table in `statusd`
listing the numeric keys such as `rss_kb`, `uptime_s` and `restarts` ("Recommended"),
and a type marker in the grammar such as `rss_kb#=1840` (rejected: it "changes D-045's
grammar and clutters what a human types by hand").

**What I questioned.** "Lets look more into the kv text problem. Are there not other
ideas than a per key basis fix? Like a special character for non-numbers, like how
normal strings work?"

**What came back next.** "Yes, there is, and it's better than a per-key table. The type
belongs to the **source** that writes the line, not to a table in `statusd`." Strings are
quoted. A bare value must be a valid JSON number or `null`, and anything else bare, like
`pid=0C` or `src=synth`, is rejected as `KV_BAD` at parse time. Forgetting a quote then
fails loudly instead of silently changing a type. Its table also rejected a "quote only to
force a string" variant, because forgetting one quote on one PID would change its type.

**My decisions.** "Lets do the quoted-strings grammar. Go ahead and start writing the
JSON writer." After the writer landed, I limited the work on the parser Claude had
already committed: "Lets just go straight to the tests, as kv.c is already written.
Change as little code as possible."

**My judgment.** What was wrong with putting the types in a table
inside `statusd`, and what did the quoted grammar change about who is responsible for a
value's type?

Adding a bit of syntax to the parser made sense from a programmer's perspective,
but I was confused, and truthfully a bit angry about the suggestion to hardcode
flags with pre-determined types. I think this opens my mind a bit to Claude's
limits as struggles with *elegant* design solutions. Adding the quotes to determine
types just seemed like a simple solution to the text vs number problem. It did bring up
type marker, but didn't recognize the obvious answer. The solution did end up putting
the types onto the json sender rather than the receiver, so there is no guessing on types.

**Outcome.** `591718b` (the unquoted `kv` parser), `49fba68` (the JSON writer with
numbers), `852c500` (type `kv` values by quoting strings).

---
