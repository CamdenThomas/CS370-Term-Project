# Claude Code transcripts — Camden Thomas

Camden's raw `.jsonl` session files, copied out of Claude Code's own store. They are a
graded deliverable (handout §12, CLAUDE.md §9): **raw — not summarized, not exported, not
retyped, never edited.** Claude Code deletes its copies after `cleanupPeriodDays`, so this
folder is the only copy guaranteed to survive (why: `docs/PROCESS.md`). Beside it,
`../PROMPTLOG.md` holds the annotated episodes and `../REFLECTION.md` the M5 page.

## At the end of every session

Exit Claude Code (`/exit`) so the session file is complete. On Camden's Mac the repository
is `~/dev/school/cs370/car-watch`, so Claude Code keeps its sessions in
`~/.claude/projects/-Users-crash-dev-school-cs370-car-watch/`. In a terminal, one line
copies every session, stages them, and shows what is staged:

```sh
cd ~/dev/school/cs370/car-watch && ls -d ~/.claude/projects/*car-watch*/ && cp ~/.claude/projects/*car-watch*/*.jsonl partners/camden/transcripts/ && git add partners/camden/transcripts/*.jsonl && git status --short partners/camden/transcripts/
```

The `ls -d` must print exactly one folder, the one ending in `cs370-car-watch`. If zsh
answers `no matches found`, or prints another project's folder, stop and list
`~/.claude/projects/` before copying: a wider pattern can copy another assignment's
sessions into this graded folder.

Then commit on the session's branch, so the transcripts ride that session's pull request:

```sh
git commit -m "M<n> process: copy out Camden's Claude Code transcripts"
```

Copying again is safe: a session file only grows, so a newer copy replaces an older,
shorter one of the same session.
