# unprimed

An agent skill that puts a second, independent reviewer between "I built it" and "done" for anything a person will
see: a README, docs, a UI, a report, a slide deck, a video. The reviewer first meets the work blind, the way its real
audience would, and only then reads the builder's notes. Its verdict is bound to a hash of the exact files it saw, so
an edit after a pass is visible and a revert to passed content needs no new review. A small Python script keeps the
record; the skill tells the agent how to run the loop and how to stop.

## The problem

Coding agents are good at checking their own work against what they meant to build. That is the wrong check for
user-facing work. The agent reads its README knowing what the install command is supposed to be, so it does not see
that the command is wrong. Reviews by a second agent help, but they fail in their own ways:

- The reviewer is given the builder's notes ("fixed the install command") and checks the claim instead of the page,
  so a fix that never landed passes, and new problems go unnoticed.
- The verdict is not tied to anything. The builder edits after the pass, and the pass still gets reported.
- Builder and reviewer disagree about the bar and loop for many rounds.

This skill fixes the order (blind look first, notes second), binds each verdict to a hash of the files, and caps
the loop at three revise rounds before a person decides.

## Terms

- **Subject**: one deliverable under review, by a name you pick (`readme`, `landing`). Each subject has its own rounds.
- **Digest**: a sha256 over the paths and contents of the files you declare. Any edit changes it, so a verdict names
  exactly what was reviewed.
- **Blocker**: a problem a real member of the audience would hit, with where, what they hit and why it costs them.
  A `revise` verdict needs at least one; taste and what-ifs are not blockers.

## Install

For Claude Code, as a user skill:

```bash
git clone https://github.com/ianlyoo/unprimed ~/.claude/skills/unprimed
```

or for one project, from the project's root folder:

```bash
git clone https://github.com/ianlyoo/unprimed .claude/skills/unprimed
```

Any agent that reads a SKILL.md file works too (Codex CLI, Gemini CLI, others): clone the repo anywhere and point the
agent at `unprimed/SKILL.md`, for example by adding "Before you call user-visible work done, follow
path/to/unprimed/SKILL.md" to your AGENTS.md or GEMINI.md.

The script needs Python 3.9 or newer and nothing else.

## First task (about 3 minutes)

This runs one full cycle on a two-line README with a typo in its install command. In real use another agent writes
the critic's files (`look1.md`, `reply1.md`, `look2.md`); here you play the critic so you can see each step.

The first line assumes the user install. If you cloned somewhere else, set `CRITIC` to the absolute path of
`scripts/critic.py` in your clone instead; for the project install, run
`CRITIC="$PWD/.claude/skills/unprimed/scripts/critic.py"` from the project root. The block works pasted into bash
or zsh.

```bash
CRITIC=~/.claude/skills/unprimed/scripts/critic.py
cd "$(mktemp -d)"
printf '# hello\n\nPrint a greeting.\n\n    pip install helo\n    hello --name Ada\n' > README.md

python3 "$CRITIC" snapshot --subject readme --files README.md \
  --audience "a developer who found this repo" --request "a README for the hello tool"
python3 "$CRITIC" packet --subject readme --phase first-look | head -6

printf 'FIRST LOOK\n1. README.md line 5: pip install helo - the tool is hello.\n' > look1.md
python3 "$CRITIC" first-look --subject readme --findings look1.md
printf 'VERDICT: revise\nEARLIER: none\nBLOCKERS:\n[{"where": "README.md line 5", "hits": "pip install helo: wrong package name", "why": "they cannot install it"}]\nNOTES: the usage line is clear\n' > reply1.md
python3 "$CRITIC" verdict --subject readme --reply reply1.md

sed -i.bak 's/helo$/hello/' README.md
python3 "$CRITIC" snapshot --subject readme --files README.md
python3 "$CRITIC" verdict --subject readme --verdict pass --earlier 1.1=fixed || true
printf 'FIRST LOOK\n1. Install and usage read fine.\n' > look2.md
python3 "$CRITIC" first-look --subject readme --findings look2.md
echo 'Fixed the package name.' > notes.md
python3 "$CRITIC" packet --subject readme --phase reveal --notes notes.md > reveal.md
python3 "$CRITIC" verdict --subject readme --verdict pass --earlier 1.1=fixed
python3 "$CRITIC" status

echo 'One more line.' >> README.md
python3 "$CRITIC" status
```

Round 1's verdict is read from the critic's reply file (`--reply`); round 2's is given as flags, the other way to
record one. The first `verdict` in round 2 is refused on purpose, because the critic has not had its first look yet:
it prints the `refused:` line below on stderr and exits 2, and `|| true` keeps a shell that stops on errors going.
Every other line is stdout.

Expected output:

```
digest a446a3b91b4d8c96b839c2f6980e44724f208d43bf5c669215240dea06b2f573
round 1 opened for 'readme' (1 files)
# Blind first look

You are reviewing work you did not build, as this person meets it: a developer who found this repo
What they asked for: a README for the hello tool

Deliverable 'readme', round 1, digest a446a3b91b4d8c96b839c2f6980e44724f208d43bf5c669215240dea06b2f573
first look recorded for round 1; next: packet --phase reveal --notes FILE
round 1: revise, 1 open blocker(s)
  1.1 at README.md line 5: pip install helo: wrong package name
digest 222d51415b01cefd82282a9c85520e766ca2f0d662326bcaaeeccfdcf3fc2bd5
round 2 opened for 'readme' (1 files)
refused: no verdict before the first look: record it with first-look --findings FILE
first look recorded for round 2; next: packet --phase reveal --notes FILE
round 2: pass
'readme': round 2 pass, digest 222d51415b01 (fresh), revise rounds 0/3
'readme': round 2 pass, digest 222d51415b01 (files changed since this verdict, which no longer covers them), revise rounds 0/3
```

The last line is the point: the pass covers the README as the critic saw it, not the edited one. Open `reveal.md` to
see what the critic gets after its first look: its recorded findings, the builder's notes, the open blockers, and the
reply format. Everything is stored in `.critic/readme/rounds.json`.

Commit `.critic/` with your project. It is the review record: for each round, the digest the reviewer saw, its blind
first look and the verdict. Anyone who clones the repo can run `status` and see whether a pass still covers the files.
Declare files by paths relative to the project folder, as in the examples, and it holds no machine-specific paths;
packets list the files the way you declared them.

To use it for real, ask your agent: "Review the README before I ship it." The skill has it snapshot the files, run the
first look with a different agent (`codex exec`, `gemini -p`, `claude -p`, a subagent or a second terminal), reveal,
record the verdict, and fix or escalate. `SKILL.md` has the exact commands for each setup.

## How it works

| Step | Command | What it enforces |
|---|---|---|
| Snapshot | `snapshot --subject S --files F... [--shots PNG...] --audience A --request R` | sha256 of each file, one digest over the list; opens round N. A digest that already passed opens no round. |
| Blind packet | `packet --subject S --phase first-look` | Prints only the file list, digest, audience and request. |
| First look | `first-look --subject S --findings FILE` | Recorded once per round; refused if the files changed since the snapshot. |
| Reveal | `packet --subject S --phase reveal --notes FILE` | Refused before the first look. Adds the builder's notes and the open blockers (with any declines). |
| Verdict | `verdict --subject S --reply FILE`, or `--verdict pass\|revise [--blockers FILE] [--earlier ID=MARK ...]` | Reads VERDICT, EARLIER and BLOCKERS from the critic's reply, or takes them as flags; `--earlier` takes one or more `ID=fixed\|open\|dropped` and can be repeated. Refused on a stale digest. Every open blocker must be marked. A pass carries no open blocker. |
| Decline | `snapshot ... --decline ID=REASON` (repeatable) | The builder declines a blocker with a reason; if the critic keeps it open, the script prints ESCALATE. |
| Cap | (automatic) | The third revise verdict prints ESCALATE and the next snapshot is refused until `--ruling "TEXT"` records a person's decision, which lifts either kind of escalation. A pass resets the count. |
| Re-snapshot | `snapshot` with an open round | Before its first look, the round is re-declared in place. After it: refused for the same files; for changed files the round is closed unjudged, its look kept, and it counts toward the cap. |
| Status | `status [--subject S]` | Round, phase, digest freshness, open blockers, revise count. |

Each subject (`readme`, `landing`, `deck`) has its own rounds, so parallel deliverables are reviewed separately.
Files under `.critic/` cannot be declared as deliverables, and the notes file cannot be one of the deliverable files.
Run `python3 scripts/critic.py <command> --help` for every option.

Tests: `python3 -m unittest discover -s tests` (standard library only; pytest also runs them).

## Limits

- The script cannot tell which model wrote a file. That the critic is a different agent, and that its replies are
  recorded unedited, is up to the person or agent running the loop; the skill says how, the script keeps the record.
- The digest covers the files you declare. A page served from a build you did not declare, or a live URL, is not
  covered; declare the built output and screenshots.
- It judges what a user meets, not whether the code is correct. Keep your tests and code review.
- It costs time: each round is two reviewer calls (first look, then reveal), so a review that takes three rounds is
  six calls.
- One project folder, one writer at a time: `rounds.json` is not locked against two agents writing at once.

## License

MIT. See [LICENSE](LICENSE).
