#!/usr/bin/env python3
"""critic.py - bind a separate reviewer's blind verdict to the exact files a user will see.

Each subject (one deliverable: "readme", "settings page") keeps its rounds in .critic/<subject>/rounds.json under the
current directory. A round is opened by `snapshot` (the digest of the declared files and screenshots), gets a blind
`first-look` from the critic, then a `verdict` after the reveal. Any change to the files makes the round's digest stale;
a digest that already passed needs no new round. Run `critic.py <command> --help` for each command."""
import argparse
import hashlib
import json
import re
import string
import sys
import time
from pathlib import Path

CAP = 3                     # revise verdicts before a person decides
STATE = Path('.critic')
SKIP = {'.git', 'node_modules', '__pycache__', '.venv', '.critic'}
MARKS = ('fixed', 'open', 'dropped')
PROMPTS = Path(__file__).resolve().parent.parent / 'references'   # first-look.md, reveal.md: $placeholders
FENCE = re.compile(r'```(?:json)?\s*\n(.*?)```', re.S)
SECTION = re.compile(r'^[#*\s]*(VERDICT|EARLIER|BLOCKERS|NOTES)[*\s]*:[*\s]*', re.M | re.I)   # the reveal reply's headings


class Refused(Exception):
    pass


def folder(subject):
    name = re.sub(r'[^\w.-]+', '-', subject.strip()).strip('-.')
    if not name:
        raise Refused('--subject needs letters or digits')
    return STATE / name


def load(subject):
    path = folder(subject) / 'rounds.json'
    if path.exists():
        return json.loads(path.read_text(encoding='utf-8'))
    return {'subject': subject, 'audience': None, 'request': None, 'rounds': [], 'passed': {}, 'rulings': []}


def save(data):
    path = folder(data['subject']) / 'rounds.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    tmp.replace(path)


def walk(inputs):
    """The files under the declared paths (folders expanded, in a stable order), as given relative to the project."""
    out = []
    for given in inputs:
        path = Path(given)
        if STATE in path.parents or path == STATE:
            raise Refused(f'{given}: files under .critic/ are review records, not the deliverable')
        if path.is_file():
            out.append(path)
        elif path.is_dir():
            out += [p for p in sorted(path.rglob('*')) if p.is_file() and not SKIP & set(p.relative_to(path).parts)]
        else:
            raise Refused(f'{given}: no such file or folder')
    return out


def digest(inputs):
    """sha256 over 'sha256  path' lines of every declared file: one name for exactly this content."""
    files = [{'path': p.as_posix(), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in walk(inputs)]
    listing = ''.join(f"{f['sha256']}  {f['path']}\n" for f in sorted(files, key=lambda f: f['path']))
    return hashlib.sha256(listing.encode()).hexdigest(), files


def open_blockers(data):
    judged = [r for r in data['rounds'] if r['verdict']]
    return judged[-1]['verdict']['open'] if judged else []


def since_ruling(data):
    """The rounds after a person's last ruling: escalations before it are settled."""
    return data['rounds'][data['rulings'][-1]['after_round'] if data['rulings'] else 0:]


def revises(data):
    """Revise verdicts and abandoned rounds since the last pass or ruling: the count the cap applies to."""
    count = 0
    for r in since_ruling(data):
        verdict = r['verdict'] and r['verdict']['verdict']
        count = 0 if verdict == 'pass' else count + (verdict == 'revise' or bool(r.get('abandoned')))
    return count


def held(data):
    judged = [r for r in since_ruling(data) if r['verdict']]
    return judged[-1]['verdict'].get('held', []) if judged else []


def current(data, need_fresh=True):
    """The open round (no verdict yet); with need_fresh, refused when the files changed since its snapshot."""
    if not data['rounds'] or data['rounds'][-1]['verdict']:
        raise Refused(f"no open round for '{data['subject']}': run snapshot first")
    rnd = data['rounds'][-1]
    if need_fresh:
        now, _ = digest(rnd['files_in'] + rnd['shots_in'])
        if now != rnd['digest']:
            raise Refused(f"stale: the files changed since round {rnd['n']}'s snapshot ({rnd['digest'][:12]} -> {now[:12]}). "
                          'Run snapshot again; a verdict only counts for the exact files the critic saw.')
    return rnd


def escalation(data, why):
    lines = [f"ESCALATE: {why}. A person decides now; do not open another round on '{data['subject']}' yourself."]
    for b in open_blockers(data):
        lines.append(f"  critic {b['id']}: {b['where']} - {b['hits']} ({b['why']})")
        if b.get('declined'):
            lines.append(f"    builder declines: {b['declined']}")
    lines.append('  After their decision: snapshot ... --ruling "who decided what" (lifts this and resets the round count).')
    return '\n'.join(lines)


def cmd_snapshot(args):
    data = load(args.subject)
    for key in ('audience', 'request'):
        value = getattr(args, key)
        if data[key] is None and not value:
            raise Refused(f'--{key} is required on the first snapshot of a subject')
        if value and data[key] and value != data[key]:
            raise Refused(f"--{key} is fixed for '{args.subject}' ({data[key]!r}); a different {key} is a new subject")
        data[key] = data[key] or value
    dig, files = digest(args.files + args.shots)
    if dig in data['passed']:   # a revert to passed content is judged already
        save(data)
        print(f"digest {dig}\nalready passed in round {data['passed'][dig]}: no new review needed")
        return 0
    rounds, closed = data['rounds'], None
    if rounds and not rounds[-1]['verdict'] and not rounds[-1].get('abandoned'):
        if not rounds[-1]['first_look']:   # nothing recorded yet: re-declare it in place
            rounds.pop()
        elif rounds[-1]['digest'] == dig:
            raise Refused(f"round {rounds[-1]['n']} already has a first look of these exact files: record its verdict (verdict --reply FILE)")
        else:   # edited after the first look: the round is kept, closed unjudged, and counts toward the cap
            closed = rounds[-1]
            closed['abandoned'] = stamp()
    if args.ruling:   # settles every round so far, the escalated ones included
        data['rulings'].append({'after_round': len(rounds), 'text': args.ruling, 'at': stamp()})
    if revises(data) >= CAP:
        raise Refused(escalation(data, f'{CAP} revise rounds used'))
    if held(data):
        raise Refused(escalation(data, f"the critic holds declined blocker(s) {', '.join(held(data))}"))
    declined = {}
    open_ids = {b['id'] for b in open_blockers(data)}
    for item in args.decline:
        key, sep, why = item.partition('=')
        if not sep or not why.strip() or key.strip() not in open_ids:
            raise Refused(f"--decline {item}: ID=reason, ID one of the open blockers ({', '.join(sorted(open_ids)) or 'none'})")
        declined[key.strip()] = why.strip()
    rnd = {'n': len(rounds) + 1, 'digest': dig, 'files_in': args.files, 'shots_in': args.shots, 'files': files,
           'declined': declined, 'opened': stamp(), 'first_look': None, 'verdict': None}
    rounds.append(rnd)
    if closed:
        print(f"round {closed['n']} closed unjudged: its files changed after the first look (counts as a revise round)")
    save(data)
    print(f"digest {dig}\nround {rnd['n']} opened for '{args.subject}' ({len(files)} files)")
    return 0


def cmd_packet(args):
    data = load(args.subject)
    rnd = current(data)
    paths = '\n'.join(f"- {f['path']}" for f in rnd['files'])
    head = (f"Deliverable '{data['subject']}', round {rnd['n']}, digest {rnd['digest']}\n"
            f"Files, relative to the project folder:\n{paths}\n")
    if args.phase == 'first-look':
        print(prompt('first-look', audience=data['audience'], request=data['request'], head=head))
        return 0
    if not rnd['first_look']:
        raise Refused('the reveal comes after the first look: record it with first-look --findings FILE')
    if not args.notes:
        raise Refused('--notes FILE: the builder\'s notes on this round (write "none" in it if there are none)')
    notes = Path(args.notes)
    if notes.as_posix() in {f['path'] for f in rnd['files']}:
        raise Refused(f'{args.notes} is part of the deliverable; builder notes live outside it')
    earlier = '\n'.join(f"- {b['id']} at {b['where']}: {b['hits']} ({b['why']})"
                        + (f"\n  builder declines it: {rnd['declined'][b['id']]}" if b['id'] in rnd['declined'] else '')
                        for b in open_blockers(data)) or '- none'
    print(prompt('reveal', head=head, look=rnd['first_look']['text'], notes=notes.read_text(encoding='utf-8').strip(),
                        earlier=earlier))
    return 0


def cmd_first_look(args):
    data = load(args.subject)
    rnd = current(data)
    if rnd['first_look']:
        raise Refused(f"round {rnd['n']} already has its first look; it is not rewritten after the reveal")
    text = Path(args.findings).read_text(encoding='utf-8').strip()
    if not text:
        raise Refused(f'{args.findings} is empty')
    rnd['first_look'] = {'text': text, 'at': stamp()}
    save(data)
    print(f"first look recorded for round {rnd['n']}; next: packet --phase reveal --notes FILE")
    return 0


def parse_blockers(text, source):
    """A JSON list of {where, hits, why}: raw, or the first ```json block; empty, 'none' or [] is no blockers."""
    fenced = FENCE.search(text)
    body = (fenced.group(1) if fenced else text).strip()
    if body.lower().rstrip('.') in ('', 'none', '[]'):
        return []
    try:
        items = json.loads(body)
    except ValueError as err:
        raise Refused(f'{source}: a JSON list of {{"where", "hits", "why"}} (raw or in a ```json block): {err}') from None
    if not isinstance(items, list) or not all(isinstance(b, dict) and {'where', 'hits', 'why'} <= set(b)
                                              and all(str(b[k]).strip() for k in ('where', 'hits', 'why')) for b in items):
        raise Refused(f'{source}: each blocker needs non-empty "where", "hits" and "why"')
    return [{k: str(b[k]).strip() for k in ('where', 'hits', 'why')} for b in items]


def parse_marks(words):
    """'1.1=fixed 1.2=open' (one argument or several, commas allowed) or 'none' -> {'1.1': 'fixed', ...}"""
    marks = dict(re.findall(r'([\w.]+)\s*=\s*(\w+)', ' '.join(words)))
    if any(v not in MARKS for v in marks.values()):
        raise Refused(f"earlier marks are ID=fixed|open|dropped, got {' '.join(words)!r}")
    return marks


def parse_reply(path):
    """The critic's reveal reply (references/reveal.md): VERDICT, EARLIER and BLOCKERS sections, NOTES ignored."""
    text = Path(path).read_text(encoding='utf-8')
    heads = list(SECTION.finditer(text))
    parts = {m.group(1).upper(): text[m.end():nxt.start() if nxt else len(text)].strip()
             for m, nxt in zip(heads, heads[1:] + [None])}
    verdict = re.fullmatch(r'(pass|revise)\W*', parts.get('VERDICT', '').split('\n')[0].strip(), re.I)
    if not verdict:
        raise Refused(f'{path}: no "VERDICT: pass" or "VERDICT: revise" line')
    return verdict.group(1).lower(), parse_blockers(parts.get('BLOCKERS', ''), path), parse_marks([parts.get('EARLIER', '')])


def cmd_verdict(args):
    data = load(args.subject)
    rnd = current(data)
    if not rnd['first_look']:
        raise Refused('no verdict before the first look: record it with first-look --findings FILE')
    if args.reply and (args.verdict or args.blockers or args.earlier):
        raise Refused('--reply reads the verdict, blockers and earlier marks from the reply: give it alone, or the flags')
    if args.reply:
        verdict, new, marks = parse_reply(args.reply)
    elif args.verdict:
        verdict, marks = args.verdict, parse_marks(args.earlier)
        new = parse_blockers(Path(args.blockers).read_text(encoding='utf-8'), args.blockers) if args.blockers else []
    else:
        raise Refused("--reply FILE (the critic's reply), or --verdict pass|revise")
    before = {b['id']: b for b in open_blockers(data)}
    if set(marks) != set(before):
        raise Refused(f"mark each blocker open from the last round ({', '.join(before) or 'none'}) "
                      f"as ID=fixed|open|dropped, no others; got {', '.join(marks) or 'none'}")
    kept = [dict(before[k], declined=rnd['declined'].get(k)) for k, v in marks.items() if v == 'open']
    added = [{'id': f"{rnd['n']}.{i}", **b} for i, b in enumerate(new, 1)]
    if verdict == 'pass' and (kept or added):
        raise Refused('a pass carries no open blocker: mark fixed/dropped, or give revise')
    if verdict == 'revise' and not (kept or added):
        raise Refused('revise needs at least one blocker a real user would hit (new in BLOCKERS, or an earlier one open)')
    rnd['verdict'] = {'verdict': verdict, 'earlier': marks, 'open': kept + added, 'at': stamp(),
                      'held': sorted(k for k in rnd['declined'] if marks.get(k) == 'open')}
    if verdict == 'pass':
        data['passed'][rnd['digest']] = rnd['n']
    save(data)
    print(f"round {rnd['n']}: {verdict}" + (f", {len(kept) + len(added)} open blocker(s)" if kept or added else ''))
    for b in kept + added:
        print(f"  {b['id']} at {b['where']}: {b['hits']}")
    if rnd['verdict']['held']:
        print(escalation(data, f"the critic holds declined blocker(s) {', '.join(rnd['verdict']['held'])}"))
    elif verdict == 'revise' and revises(data) >= CAP:
        print(escalation(data, f'{CAP} revise rounds used'))
    return 0


def cmd_status(args):
    names = [args.subject] if args.subject else sorted(
        json.loads(p.read_text(encoding='utf-8'))['subject'] for p in STATE.glob('*/rounds.json'))
    if not names:
        print('no subjects yet: run snapshot')
    for name in names:
        data = load(name)
        if not data['rounds']:
            print(f"'{name}': no rounds")
            continue
        rnd = data['rounds'][-1]
        try:
            now, _ = digest(rnd['files_in'] + rnd['shots_in'])
        except Refused as gone:
            now = f'missing ({gone})'
        fresh = ('fresh' if now == rnd['digest'] else f"files match the digest passed in round {data['passed'][now]}"
                 if now in data['passed'] else 'files changed since this verdict, which no longer covers them' if rnd['verdict']
                 else 'STALE: files changed since this snapshot')
        phase = (rnd['verdict']['verdict'] if rnd['verdict'] else 'awaiting verdict' if rnd['first_look']
                 else 'awaiting first look')
        print(f"'{name}': round {rnd['n']} {phase}, digest {rnd['digest'][:12]} ({fresh}), "
              f"revise rounds {revises(data)}/{CAP}")
        for b in open_blockers(data):
            print(f"  open {b['id']} at {b['where']}: {b['hits']}")
    return 0


def prompt(name, **values):
    return string.Template((PROMPTS / f'{name}.md').read_text(encoding='utf-8')).substitute(values).strip()


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def main(argv=None):
    ap = argparse.ArgumentParser(prog='critic.py', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='command', required=True)
    s = sub.add_parser('snapshot', help='hash the deliverable and open a round')
    s.add_argument('--subject', required=True, help='the deliverable, same name every round (e.g. readme)')
    s.add_argument('--files', nargs='+', required=True, help='what the user sees (files or folders)')
    s.add_argument('--shots', nargs='*', default=[], metavar='PNG', help='screenshots of it, part of the digest')
    s.add_argument('--audience', help='who meets it, e.g. "a developer who found this repo" (first round)')
    s.add_argument('--request', help='the original request, in its own words (first round)')
    s.add_argument('--decline', action='append', default=[], metavar='ID=REASON',
                   help='an open blocker you will not fix, with your reason; the critic sees it at the reveal (repeatable)')
    s.add_argument('--ruling', metavar='TEXT', help="a person's decision after ESCALATE; resets the round count")
    p = sub.add_parser('packet', help='print the text to hand to the critic for a phase')
    p.add_argument('--subject', required=True)
    p.add_argument('--phase', required=True, choices=('first-look', 'reveal'))
    p.add_argument('--notes', metavar='FILE', help="reveal: the builder's notes for this round")
    f = sub.add_parser('first-look', help="record the critic's blind findings")
    f.add_argument('--subject', required=True)
    f.add_argument('--findings', required=True, metavar='FILE')
    v = sub.add_parser('verdict', help="record the critic's pass or revise")
    v.add_argument('--subject', required=True)
    v.add_argument('--reply', metavar='FILE', help="the critic's reveal reply: reads VERDICT, EARLIER and BLOCKERS from it")
    v.add_argument('--verdict', choices=('pass', 'revise'), help='instead of --reply: the verdict')
    v.add_argument('--blockers', metavar='FILE', help='instead of --reply: new blockers, JSON list of {where, hits, why}')
    v.add_argument('--earlier', nargs='+', action='extend', default=[], metavar='ID=MARK',
                   help='instead of --reply: each blocker open from the last round, ID=fixed|open|dropped (repeatable)')
    t = sub.add_parser('status', help='rounds, digest freshness and open blockers')
    t.add_argument('--subject')
    args = ap.parse_args(argv)
    try:
        return globals()['cmd_' + args.command.replace('-', '_')](args)
    except Refused as why:
        print(f'refused: {why}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
