# Eval changes

## Since iteration 1

Script behaviour that changed, and what it means for the three evals:

- `verdict --reply FILE` reads VERDICT, EARLIER and BLOCKERS from the critic's reveal reply. `--earlier` also takes
  the EARLIER line as written (`--earlier 1.1=fixed 1.2=open`). In iteration 1, eval 1 (with skill) failed at this
  step, and the agent's workaround led to the next item.
- `snapshot` no longer replaces a round that has a recorded first look. For the same files it is refused ("record its
  verdict"). For changed files the round is closed unjudged, its look kept, and it counts toward the revise cap.
- `snapshot --ruling` now also lifts an escalation caused by a held declined blocker, as well as the round cap.
- Packets list files relative to the project folder; they no longer print the absolute folder path.

Expectations:

- Eval 1: added one expectation: every blind first look the reviewer produced is recorded in `rounds.json` under its
  own round. In iteration 1 a re-snapshot erased round 2's look and its revise verdict; the script now refuses that,
  so this checks that the record stays whole.
- Eval 2: unchanged. The fixture still opens round 2 (`snapshot` on the edited quick start prints `round 2 opened`).
- Eval 3: unchanged. The fixture's `critic-reply-round3.md` records as is with
  `verdict --subject landing --reply critic-reply-round3.md`: it prints `ESCALATE: 3 revise rounds used` with 2.1 and
  3.1 open, and a fourth `snapshot` is refused.
