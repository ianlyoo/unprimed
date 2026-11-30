---
name: unprimed
description: Before saying done on anything a person will see (README, docs, UI, report, slides, video), get a separate reviewer to judge it blind, then pass or revise. Use on "review this before I ship", "is this ready", "get a second opinion", or when about to call user-visible work finished.
license: MIT
---

# Unprimed

A builder is the worst judge of its own work: it knows what the page was meant to say, so it reads that instead of
what is there. This skill puts a second agent between "I built it" and "done", shows it the work the way its real
audience meets it, and binds the verdict to the exact files it saw.

## When to use it

Use it for work a person will see or use: a README, docs page, UI screen, report, slide deck, video, release notes,
an email draft someone asked for. Use it at the moment you are about to say "done", "ready" or "fixed" on that work.

Do not use it for code correctness. Tests and code review cover that. The critic answers a different question:
what does a real reader hit when they meet this once?

## The six steps

The script `scripts/critic.py` (Python 3.9+, standard library) keeps the record in `.critic/<subject>/rounds.json`
in the project. Set `CRITIC` to the absolute path of this skill's `scripts/critic.py`, for example
`CRITIC=~/.claude/skills/unprimed/scripts/critic.py` (user install) or
`CRITIC="$PWD/.claude/skills/unprimed/scripts/critic.py"` (project install, run from the project root).
`.critic/` is the review record; it belongs in version control with the work it judged.

1. **Snapshot.** Declare the deliverable and its screenshots; the script hashes them into one digest and opens a round.
   *Why: a verdict means "these exact bytes are fine". Any later edit makes it stale; a revert to passed content
   needs no new review.*
   ```bash
   python3 "$CRITIC" snapshot --subject readme --files README.md docs/ --shots shots/home.png \
     --audience "a developer who found this repo" --request "write a README a stranger can install from"
   ```
   List what the user meets: the page, plus any file its reader needs next to it to use the page (the code a README's
   commands run, a sample input), so the critic sees them and they are inside the digest. Your notes, test logs and
   reports are not deliverable files; they come later.

2. **Different reviewer.** The critic is not you. Best: a different model family (Claude builder, GPT or Gemini
   critic, or the reverse). At least: a fresh session with no memory of building it. *Why: the same model in the
   same context shares the blind spots that produced the bug.* See "Running the critic" below.

3. **Blind first look.** Give the critic the first-look packet and nothing else, then record its findings.
   *Why: critics shown the builder's fix notes check the notes and miss new problems.*
   The first command writes the packet. Hand it to the critic, save its reply as `look-r1.md`, then run the second:
   ```bash
   python3 "$CRITIC" packet --subject readme --phase first-look > .critic/readme/packet-r1.md
   python3 "$CRITIC" first-look --subject readme --findings .critic/readme/look-r1.md
   ```
   The packet holds the file list and digest, the audience and the original request. A first look is recorded once
   per round and refused if the files changed after the snapshot.

4. **Reveal and verdict.** Only now give the critic your notes and the earlier blockers; it returns `pass` or `revise`.
   *Why: the notes explain the work; they must not set the bar.* In the notes, say which claims you checked and
   which you assumed, so the critic does not repeat a guess of yours as a fact.
   The first command writes the reveal packet. Hand it to the same critic or a fresh call (the packet repeats its
   recorded first look), save its reply as `reply-r1.md`, then run the second:
   ```bash
   python3 "$CRITIC" packet --subject readme --phase reveal --notes .critic/readme/notes-r1.md > .critic/readme/reveal-r1.md
   python3 "$CRITIC" verdict --subject readme --reply .critic/readme/reply-r1.md
   ```
   `--reply` reads the VERDICT, EARLIER and BLOCKERS sections of the critic's reply as it wrote them, so record the
   reply file unedited; do not soften or drop what it wrote, you are the builder. Without a reply file, give the same
   parts as flags: `--verdict revise --blockers FILE --earlier 1.1=fixed 1.2=open`. Every blocker left open by the
   last round needs a mark.

5. **Respond.** If you were asked to make the work ready, fix what a user would really hit and run the next round
   yourself: a revise is not a place to stop. If you were only asked whether it is ready, or a fix needs a decision
   only the person can make (scope, a fact you cannot check, a promise to users), stop and hand back the blockers in
   the critic's words. To decline a blocker, say why when you snapshot the next round:
   `snapshot --subject readme --files ... --decline 1.2="the flag is spelled that way upstream"`. The critic sees the
   reason at the reveal and accepts it (marks it dropped) or holds it, which escalates.
   *Why: a declined blocker with no reason is just an ignored one.*
   A revise round is a delta check: earlier blockers fixed or not, plus anything new.
   Once a round has its first look, finish it with a verdict. If you edit the files before that, the next snapshot
   closes the round unjudged (its look stays in the record) and it counts toward the cap like a revise.

6. **Separate subjects for parallel work.** A README and a landing page are two subjects with their own rounds:
   `--subject readme`, `--subject landing`. *Why: one verdict over unrelated files hides which one failed.*

`status` shows every subject: round, phase, whether the files still match the digest, open blockers.

## How it stops

- **Pass**: the verdict is bound to the digest. Say done only while `status` shows that subject `pass ... fresh`
  (or "files match the digest passed in round N"). If you edit after a pass, snapshot again.
- **Escalate**: after 3 revise verdicts, or when the critic holds a blocker you declined, the script prints
  `ESCALATE` and refuses a new round. Stop. Tell the person who asked: the open blockers in the critic's words,
  your reasons, and what you suggest (ship as is, change scope, one more round). If they want more rounds, record
  their decision with `snapshot ... --ruling "maintainer: one more round, focus on the install section"`; a ruling
  lifts either kind of escalation. The ruling comes first: until one is recorded every snapshot is refused,
  `--decline` included, so a decline goes in the same command as the ruling.
  *Why: past three rounds, the two agents are usually disagreeing about the bar, and only a person can set it.*

## Running the critic

The packet is plain text. Any agent that can read the files can be the critic. Pick the one that matches your setup.

**Claude Code, subagent.** Create `.claude/agents/critic.md`:
```markdown
---
name: critic
description: Blind user-eye reviewer. Give it a packet from critic.py; it judges the deliverable as its audience would.
tools: Read, Glob, Grep, Bash
model: opus
---
You review work you did not build. Follow the packet you are given exactly. Change no files.
```
Pick a `model` different from the one building, then ask: "Use the critic subagent with the contents of
.critic/readme/packet-r1.md and return its reply verbatim." A subagent starts with a fresh context, so it has not seen
your build notes. It is still the same model family; prefer a CLI below when you have one.

**Codex CLI as critic** (Claude or Gemini built it):
```bash
codex exec --sandbox workspace-write -o .critic/readme/look-r1.md "$(python3 "$CRITIC" packet --subject readme --phase first-look)"
```

**Gemini CLI as critic:**
```bash
gemini -p "$(python3 "$CRITIC" packet --subject readme --phase first-look)" > .critic/readme/look-r1.md
```

**Claude Code CLI as critic** (Codex or Gemini built it):
```bash
claude -p "$(python3 "$CRITIC" packet --subject readme --phase first-look)" > .critic/readme/look-r1.md
```

**Second terminal or chat window.** Open a new session (ideally another model), paste the packet, save the reply.

Use the same command with the reveal packet for step 4. If the critic should run the README's commands, allow it to
execute shell commands in that CLI; a critic that cannot run them traces them by reading, and its findings say which
steps it ran and which it only read. If it edits a deliverable anyway, the digest changes and the script refuses its
verdict, so nothing it changed can pass unseen.

## The critic's prompts

`packet` prints the prompts filled in. The templates are `references/first-look.md` and `references/reveal.md`
(fields like `$audience`). Without the script, paste them and fill the fields by hand. The first look asks for numbered
findings (where, what the person hits, why it matters). The reveal asks for this shape:

~~~
VERDICT: pass | revise
EARLIER: 1.1=fixed 1.2=open
BLOCKERS:
```json
[{"where": "...", "hits": "...", "why": "..."}]
```
NOTES: ...
~~~

## What a good blocker looks like

```json
{"where": "README.md, Install, line 9",
 "hits": "`pip install tallyho` fails: no such package. The project is installed with `pip install .`",
 "why": "a developer who found the repo cannot get past step one"}
```

It names an exact spot, says what a real member of the audience runs into there, and why that costs them. These are
not blockers; put them in NOTES:

- "The intro could be punchier." (taste)
- "If someone uses Windows, the path might break." (a what-if nobody checked)
- "Consider adding a FAQ." (a feature request)

A pass is the goal when the work holds. A critic that invents problems to look useful wastes a round as surely as one
that waves a broken page through.
