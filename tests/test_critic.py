"""critic.py through its command line, in a temporary project folder. Run: python3 -m unittest discover -s tests"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / 'scripts' / 'critic.py'
HELLO_DIGEST = 'c542ecfa5e23acccadeb4188670608c3b6e16f3c0adc2911d49c936e84197ac9'   # a.txt = "hello\n", worked by hand
BLOCKER = [{'where': 'README.md, Install', 'hits': 'pip install fails: no such package', 'why': 'they stop at step one'}]


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.write('a.txt', 'hello\n')
        self.write('notes.md', 'Fixed the install command.\n')
        self.write('look.md', 'FIRST LOOK\n1. Install fails.\n')
        self.write('blockers.json', json.dumps(BLOCKER))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        (self.dir / name).write_text(text, encoding='utf-8')

    def run_cli(self, *args, ok=True):
        done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.dir, capture_output=True, text=True)
        if ok is not None:
            self.assertEqual(done.returncode == 0, ok, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def snapshot(self, *extra, ok=True):
        return self.run_cli('snapshot', '--subject', 'readme', '--files', 'a.txt', '--audience', 'a developer who found the repo',
                            '--request', 'write a README', *extra, ok=ok)

    def look(self):
        self.run_cli('first-look', '--subject', 'readme', '--findings', 'look.md')

    def revise(self, *earlier):
        return self.run_cli('verdict', '--subject', 'readme', '--verdict', 'revise', '--blockers', 'blockers.json',
                            *[x for e in earlier for x in ('--earlier', e)])


class Rounds(Project):
    def test_blind_packet_then_reveal_then_pass(self):
        self.assertIn(f'digest {HELLO_DIGEST}\nround 1 opened', self.snapshot())
        blind = self.run_cli('packet', '--subject', 'readme', '--phase', 'first-look')
        for shown in ('a developer who found the repo', 'write a README', HELLO_DIGEST, '- a.txt'):
            self.assertIn(shown, blind)
        self.assertNotIn('Fixed the install command', blind)
        self.look()
        reveal = self.run_cli('packet', '--subject', 'readme', '--phase', 'reveal', '--notes', 'notes.md')
        self.assertIn('Fixed the install command', reveal)
        self.assertIn('1. Install fails.', reveal)
        self.assertIn('round 1: pass', self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass'))
        self.assertIn('round 1 pass, digest c542ecfa5e23 (fresh)', self.run_cli('status'))

    def test_stale_digest_is_refused(self):
        self.snapshot()
        self.write('a.txt', 'hello, edited\n')
        self.assertIn('stale', self.run_cli('first-look', '--subject', 'readme', '--findings', 'look.md', ok=False))
        self.write('a.txt', 'hello\n')
        self.look()
        self.write('a.txt', 'edited after the look\n')
        self.assertIn('stale', self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass', ok=False))
        self.assertIn('STALE', self.run_cli('status', '--subject', 'readme'))

    def test_reveal_and_verdict_wait_for_first_look(self):
        self.snapshot()
        out = self.run_cli('packet', '--subject', 'readme', '--phase', 'reveal', '--notes', 'notes.md', ok=False)
        self.assertIn('after the first look', out)
        self.assertIn('before the first look', self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass', ok=False))
        self.look()
        self.assertIn('already has its first look', self.run_cli('first-look', '--subject', 'readme', '--findings', 'look.md',
                                                                  ok=False))

    def test_third_revise_escalates_and_fourth_round_is_refused(self):
        for n, earlier in enumerate(([], ['1.1=open'], ['1.1=open', '2.1=open']), 1):
            self.write('a.txt', f'version {n}\n')
            self.snapshot()
            self.look()
            out = self.revise(*earlier)
        self.assertIn('ESCALATE: 3 revise rounds used', out)
        self.assertIn('critic 3.1: README.md, Install', out)
        self.write('a.txt', 'version 4\n')
        self.assertIn('ESCALATE', self.snapshot(ok=False))
        self.assertIn('round 4 opened', self.snapshot('--ruling', 'maintainer: keep going, one more round'))

    def test_revert_to_passed_digest_needs_no_round(self):
        self.snapshot()
        self.look()
        self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass')
        self.write('a.txt', 'hello, edited\n')
        self.assertIn('round 2 opened', self.snapshot())
        self.write('a.txt', 'hello\n')
        self.assertIn('already passed in round 1: no new review needed', self.snapshot())
        self.assertIn('files match the digest passed in round 1', self.run_cli('status', '--subject', 'readme'))

        rounds = json.loads((self.dir / '.critic/readme/rounds.json').read_text())['rounds']
        self.assertEqual([r['n'] for r in rounds], [1, 2])

    def test_a_pass_resets_the_round_count(self):
        self.snapshot()
        self.look()
        self.revise()
        self.write('a.txt', 'v2\n')
        self.snapshot()
        self.look()
        self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass', '--earlier', '1.1=fixed')
        self.write('a.txt', 'v3, months later\n')
        self.snapshot()
        self.look()
        self.revise()
        self.assertIn('round 3 revise', self.run_cli('status', '--subject', 'readme'))
        self.assertIn('revise rounds 1/3', self.run_cli('status', '--subject', 'readme'))


    def test_snapshot_never_drops_a_recorded_first_look(self):
        self.snapshot()
        self.write('a.txt', 'edited before any look\n')
        self.assertIn('round 1 opened', self.snapshot())          # nothing recorded yet: re-declared in place
        self.look()
        self.assertIn('round 1 already has a first look of these exact files', self.snapshot(ok=False))
        self.write('a.txt', 'edited after the look\n')
        out = self.snapshot()
        self.assertIn('round 1 closed unjudged', out)
        self.assertIn('round 2 opened', out)
        first = json.loads((self.dir / '.critic/readme/rounds.json').read_text())['rounds'][0]
        self.assertEqual(first['first_look']['text'], 'FIRST LOOK\n1. Install fails.')
        self.assertIn('revise rounds 1/3', self.run_cli('status', '--subject', 'readme'))

    def test_abandoned_rounds_count_toward_the_cap(self):
        for n, earlier in enumerate(([], ['1.1=open']), 1):
            self.write('a.txt', f'version {n}\n')
            self.snapshot()
            self.look()
            self.revise(*earlier)
        self.write('a.txt', 'version 3\n')
        self.snapshot()
        self.look()
        self.write('a.txt', 'version 3, edited instead of judged\n')
        self.assertIn('ESCALATE: 3 revise rounds used', self.snapshot(ok=False))


class Verdicts(Project):
    def test_verdict_read_from_the_critics_reply(self):
        two = BLOCKER + [{'where': 'README.md, Usage', 'hits': 'the example output differs', 'why': 'they think it broke'}]
        self.write('reply1.md', 'VERDICT: revise\nEARLIER: none\nBLOCKERS:\n```json\n' + json.dumps(two)
                   + '\n```\nNOTES: the intro reads well\n')
        self.snapshot()
        self.look()
        out = self.run_cli('verdict', '--subject', 'readme', '--reply', 'reply1.md')
        self.assertIn('round 1: revise, 2 open blocker(s)', out)
        self.assertIn('1.2 at README.md, Usage', out)
        self.write('a.txt', 'v2\n')
        self.snapshot()
        self.look()
        self.write('reply2.md', '**VERDICT:** pass\n**EARLIER:** 1.1=fixed 1.2=dropped\n**BLOCKERS:** []\nNOTES: none\n')
        self.assertIn('give it alone', self.run_cli('verdict', '--subject', 'readme', '--reply', 'reply2.md',
                                                    '--verdict', 'pass', ok=False))
        self.assertIn('round 2: pass', self.run_cli('verdict', '--subject', 'readme', '--reply', 'reply2.md'))
        self.assertEqual(json.loads((self.dir / '.critic/readme/rounds.json').read_text())['rounds'][1]['verdict']['earlier'],
                         {'1.1': 'fixed', '1.2': 'dropped'})

    def test_earlier_line_copied_as_one_flag(self):
        self.write('blockers.json', json.dumps(BLOCKER * 2))
        self.snapshot()
        self.look()
        self.revise()
        self.write('a.txt', 'v2\n')
        self.snapshot()
        self.look()
        out = self.run_cli('verdict', '--subject', 'readme', '--verdict', 'revise', '--earlier', '1.1=fixed', '1.2=open')
        self.assertIn('round 2: revise, 1 open blocker(s)\n  1.2 at', out)

    def test_earlier_blockers_must_each_be_marked(self):
        self.snapshot()
        self.look()
        self.revise()
        self.write('a.txt', 'fixed\n')
        self.snapshot()
        self.look()
        self.assertIn('mark each blocker open from the last round (1.1)', self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass',
                                                                   ok=False))
        out = self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass', '--earlier', '1.1=open', ok=False)
        self.assertIn('a pass carries no open blocker', out)
        self.assertIn('round 2: pass', self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass',
                                                    '--earlier', '1.1=fixed'))

    def test_held_decline_escalates(self):
        self.snapshot()
        self.look()
        self.revise()
        self.write('a.txt', 'changed\n')
        self.assertIn('--decline', self.snapshot('--decline', '9.9=nope', ok=False))
        self.snapshot('--decline', '1.1=the package name is right on the index')
        self.look()
        reveal = self.run_cli('packet', '--subject', 'readme', '--phase', 'reveal', '--notes', 'notes.md')
        self.assertIn('builder declines it: the package name is right on the index', reveal)
        out = self.run_cli('verdict', '--subject', 'readme', '--verdict', 'revise', '--earlier', '1.1=open')
        self.assertIn('ESCALATE: the critic holds declined blocker(s) 1.1', out)
        self.assertIn('builder declines: the package name is right on the index', out)
        self.write('a.txt', 'changed again\n')
        self.assertIn('ESCALATE', self.snapshot(ok=False))
        self.assertIn('round 3 opened', self.snapshot('--ruling', 'maintainer: keep the name, review the rest'))
        data = json.loads((self.dir / '.critic/readme/rounds.json').read_text())
        self.assertEqual(data['rulings'][0]['text'], 'maintainer: keep the name, review the rest')

    def test_blockers_from_a_fenced_reply(self):
        self.write('reply.md', 'VERDICT: revise\nBLOCKERS:\n```json\n' + json.dumps(BLOCKER) + '\n```\nNOTES: none\n')
        self.snapshot()
        self.look()
        out = self.run_cli('verdict', '--subject', 'readme', '--verdict', 'revise', '--blockers', 'reply.md')
        self.assertIn('1.1 at README.md, Install: pip install fails', out)
        self.write('bad.json', json.dumps([{'where': 'x', 'hits': ''}]))
        self.write('a.txt', 'v2\n')
        self.snapshot()
        self.look()
        self.assertIn('needs non-empty', self.run_cli('verdict', '--subject', 'readme', '--verdict', 'revise',
                                                      '--blockers', 'bad.json', '--earlier', '1.1=fixed', ok=False))


class Boundaries(Project):
    def test_builder_records_stay_out_of_the_deliverable(self):
        self.snapshot()
        self.look()
        self.run_cli('snapshot', '--subject', 'readme', '--files', 'a.txt', '.critic/readme/rounds.json', ok=False)
        (self.dir / 'site').mkdir()
        self.write('site/index.html', '<h1>hi</h1>')
        self.write('site/notes.md', 'builder notes')
        self.run_cli('snapshot', '--subject', 'page', '--files', 'site', '--audience', 'a phone user', '--request', 'a page')
        self.run_cli('first-look', '--subject', 'page', '--findings', 'look.md')
        out = self.run_cli('packet', '--subject', 'page', '--phase', 'reveal', '--notes', 'site/notes.md', ok=False)
        self.assertIn('part of the deliverable', out)

    def test_subjects_run_separately(self):
        self.write('b.txt', 'other\n')
        self.snapshot()
        self.run_cli('snapshot', '--subject', 'deck', '--files', 'b.txt', '--audience', 'a reader', '--request', 'a deck')
        self.look()
        self.run_cli('verdict', '--subject', 'readme', '--verdict', 'pass')
        status = self.run_cli('status')
        self.assertIn("'deck': round 1 awaiting first look", status)
        self.assertIn("'readme': round 1 pass", status)

    def test_audience_is_fixed_per_subject(self):
        self.snapshot()
        out = self.run_cli('snapshot', '--subject', 'readme', '--files', 'a.txt', '--audience', 'someone easier', ok=False)
        self.assertIn('--audience is fixed', out)


if __name__ == '__main__':
    unittest.main()
