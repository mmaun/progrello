import sys
import unittest
import json
from datetime import timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import programme_v3 as v
import board_reconcile as br
import board_followthrough as flow
import test_board_reconcile as fixture
import programme_manager as pm


class FollowThrough(unittest.TestCase):
    def setUp(self):
        a=self.a=fixture.Reconciliation()
        a.setUp()
        self.addCleanup(a.doCleanups)
        self.f=a.f
        self.t=a.t
        self.s=a.story
        self.now=v.datetime.now(v.LONDON)
        self.reply=dict(a.row,verdict='awaiting_receipt',revision='r8',followups=[],reason='All export criteria verified by the PO.')
        self.reply.pop('proof')
        self.job=None
        a.x['inbound']['one']['text']='I accepted task export. QA passed.'
        a.t['jobs'].clear()
        a.tick()
        a.j=next(iter(a.t['jobs'].values()))

    def advance(self,allowed=True):
        tickets=[]
        br.advance(self.f.s,self.f.b,self.t,self.f.day,lambda b:allowed,tickets,now=self.now)
        return [self.t['jobs'][k] for k in tickets]

    def ask(self):
        v.accept(self.a.j,dict(reply='Filing required',reviews=[self.reply]))
        self.job,=self.advance()
        self.assertEqual(self.job['phase'],flow.PHASE)
        self.assertTrue(v.permitted(self.f.s,self.f.b,self.job,self.f.store,self.f.day))
        self.assertEqual(self.job['member'],'QA')

    def respond(self,**changes):
        result={k:self.job['context'][k] for k in ('request','story','revision')}
        result.update(all_met=True,passed=True,reference='QA/results/report',limitations=[])
        result.update(changes)
        v.accept(self.job,dict(reply='Verified all export criteria. All tests passed.',result=result))

    def test_local_on_last_call(self):
        self.ask()
        self.respond()
        self.assertEqual(self.advance(False),[])
        self.assertEqual(self.s['status'],'Done')
        self.assertEqual(self.s['resolution'][-1]['label'],'Done')
        self.advance(False)
        self.assertEqual(len(self.s['acceptance_history']),1)

    def test_limits_and_resume(self):
        v.accept(self.a.j,dict(reply='Receipt pending',reviews=[self.reply]))
        self.assertEqual(self.advance(False),[])
        self.assertEqual(self.s['resolution'][-1]['label'],'Daily limit reached')
        self.assertEqual(self.advance()[0]['phase'],flow.PHASE)

    def test_limited(self):
        self.ask()
        self.respond(limitations=['Only local tests'])
        self.advance(False)
        self.assertEqual(self.s['status'],'In review')

    def test_conflict(self):
        self.ask()
        self.respond()
        self.a.x['inbound']['one']['text']='Acceptance withdrawn'
        self.advance(False)
        self.assertEqual(self.s['status'],'In review')

    def test_wrong_revision(self):
        self.ask()
        self.respond(revision='r7')
        self.advance(False)
        self.assertEqual(self.s['status'],'In review')

    def test_repin(self):
        self.ask()
        self.a.x['routing']['targets']['QA']='new'
        self.assertFalse(v.permitted(self.f.s,self.f.b,self.job,self.f.store,self.f.day))
        self.respond()
        self.advance(False)
        self.assertEqual(self.s['status'],'In review')

    def test_retries_and_restart(self):
        self.ask()
        restored=json.loads(json.dumps(self.f.s))
        self.f.s=restored
        self.f.b=restored['boards'][0]
        self.t=v.track(restored,self.f.b)
        self.assertFalse(self.advance())
        self.now+=timedelta(minutes=16)
        retry,=self.advance()
        self.assertNotEqual(retry['ticket'],self.job['ticket'])
        self.assertTrue(self.t['jobs'][self.job['ticket']]['cancelled'])
        self.now+=timedelta(minutes=16)
        self.assertFalse(self.advance())
        self.now+=timedelta(minutes=15)
        self.assertEqual(len(self.advance()),1)
        self.now+=timedelta(minutes=61)
        self.assertFalse(self.advance())

    def test_checkin_needs_pin_and_exact_link(self):
        x=self.a.x
        x['consults']={'a':dict(answered=v.pi.now(),member='QA',recipient_ref='north-qa',
            po_ref='north-po',channel='north',scope=x['autonomy']['scope'],story=None,
            reply='Offline only. task: Passed export tests.')}
        self.assertIn('result/a/task',br.evidence(self.f.b,self.t))
        x['consults']['a']['recipient_ref']='other'
        self.assertNotIn('result/a/task',br.evidence(self.f.b,self.t))

    def test_setting_persistence(self):
        m=self.f.manager
        self.assertEqual(m.api()['board_limit'],8)
        args=dict(action='configure',enabled=True,limit=28,clarify=True)
        for value in [-1,True,2.5,101]:
            with self.assertRaises(ValueError):m.api(dict(args,board_limit=value))
        for value in [0,11]:
            m.api(dict(args,board_limit=value))
            self.assertEqual(pm.Manager(self.f.data,None).api(args)['board_limit'],value)
