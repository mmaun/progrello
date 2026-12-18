"""Story evidence, routing and safety regression checks."""
import sys
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import board_reconcile as br
import connections
import followup
import test_board_followthrough as fixtures
import test_followup as messaging


class SprintChecks(unittest.TestCase):
    def fixture(self, kind=fixtures.FollowThrough):
        f=kind()
        f.setUp()
        self.addCleanup(f.doCleanups)
        return f

    def test_missing_reviewer(self):
        f=self.fixture()
        f.reply.update(verdict='hold',reason='Independent QA results still pending.')
        f.ask()
        self.assertFalse(f.advance())

    def test_separate_exclusions(self):
        story=dict(id='task',acceptance='Export includes invoice totals')
        head='PASS Export includes invoice totals.'
        tail='Future integration not tested.'
        review=dict(scope='Invoice export',reason=head,unchanged_scope=True,
                    proof='result/x/task',followups=['Integration'],boundaries_confirmed=True,
                    passed_evidence=head,excluded_evidence=tail)
        proof=dict(at='2026',story='task',kind='member',text=head+' '+tail)
        self.assertTrue(br.scoped_pass(story,review,proof,{}))
        for bad in ['Invoice totals not tested.', 'Required fields not verified.', 'Criterion failed. Future integration not tested.']:
            self.assertFalse(br.scoped_pass(story,dict(review,excluded_evidence=bad),dict(proof,text=head+' '+bad),{}))
        self.assertFalse(br.scoped_pass(story,review,dict(proof,story='other'),{}))

    def test_checkin_context(self):
        f=self.fixture(messaging.FollowUp)
        f.b['stories'].append(dict(id='two',title='Endpoint',status='Blocked',owner='Lead',acceptance='Return result'))
        ids=followup.context_ids({},f.b,'Check currently blocked Sprint 6 stories','Lead')
        self.assertEqual(ids,['two'])
        row,=followup.story_context(f.b,ids)
        self.assertEqual(row['criteria'],'Return result')
        self.assertEqual(row['owner'],'Lead')

    def test_recovery_once(self):
        key=('a','Agent')
        pool=Mock()
        link=dict(at='2000-01-01T00:00:00+00:00',exhausted=True,reference='pin',instance='i')
        d=SimpleNamespace(links={key:link},link_tests={},link_due={},request_checks=pool,
                          service={'agents':{'a':{'engineering':{'members':{'Agent':{'socket':'local'}}}}}})
        for request in ('one','one','two'):
            connections.check_links(d,'a',priority={'Agent':request})
            d.link_tests.clear()
        self.assertEqual(pool.submit.call_count,2)
        self.assertTrue(pool.submit.call_args.args[-1])
        board=dict(team='a',execution=dict(routing=dict(targets={'Agent':'other'})))
        self.assertIn('mismatch',followup.connection_reason(d,board,'Agent',920))

    def test_done_note_requires_unambiguous_revision(self):
        f=self.fixture(messaging.FollowUp)
        s=f.b['stories'][0]
        s.update(status='Done',title='Fix application login · local',updated='2020',note='Original evidence')
        f.add('message','Fix application login merged as abc12345.')
        f.x['inbound']['message']['kind']='update'
        view=followup.current_stories(f.b)[0]
        self.assertIn('abc12345',view['note'])
        self.assertEqual(view['previous_note'],s['note'])
        f.b['stories'].append(dict(s,id='other',title='Fix application login · hosted'))
        self.assertFalse(list(followup.publication_events(f.b)))

    def test_unchanged_rejected_attestation(self):
        f=self.fixture()
        f.a.submit(dict(f.a.row,proof='missing'))
        f.a.tick()
        self.assertEqual(len(f.t['jobs']),1)
        self.assertEqual(f.s['status'],'In review')
