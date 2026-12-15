import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import readiness_loop as r, sprint_readiness as sr, sprints, po_monitor as monitor

class Loop(unittest.TestCase):
    def setUp(self):
        self.b=b=dict(id='sprint',team='sample',version=1,activity=[],phase='review',approvals={},pi_undone=True,
            start='2099-01-01',end='2099-01-14',stories=[dict(owner='A',id='x',hours=4,start='2099-01-01',end='2099-01-03',title='Test',status='To do')],
            definitions=dict(answer=dict(stories={})),plan=dict(goal='Ship',success='Acceptance test passes',members={'A':dict(available=6,assigned=4)}))
        self.ctx=sr.context(b,[],{})
        self.config=dict(engineering=dict(members={'A':{}},policy=dict(hours_per_day=24)))
        self.report=dict(current=True,rows=[dict(linked=True,strategy=True,gaps=[],quality=True)])
        self.raw=dict(done=dict(status='pass',quality=True,testing=True,review=True,integration=True,agreed=True,evidence='Quality criteria agreed'),
            vote=dict(status='pass',votes={'A':4},resolved=True,evidence='High confidence'))
        sr.save(b,self.ctx,dict(readiness=self.raw))
    def start(self):
        return r.start(self.b,self.ctx,self.config,self.report,'2099-01-01')
    def checks(self):
        return {c['id']:c['status'] for c in sr.inspect(self.b,self.report,self.ctx)['checks']}
    def finish(self):
        self.b.pop('definition_request')
        r.finish(self.b,self.report,self.ctx)
    def test_round(self):
        self.assertTrue(self.start())
        self.assertFalse(self.start())
        self.assertFalse(list(monitor.pending(dict(id='other'),[],dict(boards=[self.b]),'')))
        self.assertEqual(r.job(self.b,'A')['policy']['hours_per_day'],24)
        r.collect(self.b,'A',dict(basis='Inspected the plan',vote=4,done=True))
        self.assertFalse(self.start())
        self.finish()
        self.assertEqual(self.checks()['vote'],'pass')
        self.assertEqual(self.checks()['done'],'pass')
        self.assertFalse(self.start())
        self.b['pursuit']['due']='2000-01-01'
        self.assertTrue(self.start())
        r.collect(self.b,'A',dict(basis='Dependency blocks work',vote=2,done=False))
        self.finish()
        self.assertNotEqual(self.checks()['vote'],'pass')
        self.assertNotEqual(self.checks()['done'],'pass')
        self.assertFalse(self.start())
    def test_legacy_recheck(self):
        self.start()
        reply=dict(legacy=True,basis='Capacity cut',agreed=False,available=3,vote=5,done=True)
        r.collect(self.b,'A',reply)
        self.finish()
        self.assertIsNone(self.b['pursuit']['replies']['A'].get('vote'))
        self.assertNotEqual(self.checks()['done'],'pass')
        with patch.object(r,'upgraded',return_value=[]):
            self.assertTrue(self.start())
            r.collect(self.b,'A',reply)
            self.finish()
            self.assertFalse(self.start())
        self.assertTrue(self.start())
    def test_missing_pi_declaration_does_not_strand_or_fabricate_review(self):
        self.b.pop('pi_undone')
        self.b['brief_id']='draft'
        state=dict(boards=[self.b],briefs=[dict(team='sample',id='draft',board='sprint',brief='Review scope',created='2099-01-01')])
        sr.save(self.b,sr.context(self.b,[],{}),dict(readiness=self.raw))
        sprints.founder_review(state,'sample',dict(action='pi_undone',board='sprint',version=1))
        self.assertNotIn('definition_request',self.b)
        self.assertEqual(self.checks()['goals'],'undone')
        self.assertEqual(self.checks()['done'],'pass')
        self.assertFalse(self.b.get('pi_exception'))
        self.b['plan']['success']='A different outcome'
        self.assertEqual(self.checks()['done'],'pending')

    def test_pi_scope(self):
        self.assertEqual(self.checks()['goals'],'undone')
        def change(team):
            sprints.founder_review(dict(boards=[self.b]),team,dict(board='sprint',version=self.b['version'],action='pi_exception'))
        with self.assertRaises(ValueError):change('other')
        change('sample')
        self.assertEqual(self.checks()['goals'],'pending')
        self.raw.update(backlog=dict(refined=True,status='pending',evidence='One sprint is refined',sprints=1),
                        goals=dict(measurable=True,status='pending',evidence='Goal is measurable',measure='Acceptance passes'))
        self.assertEqual(self.checks()['goals'],'exception')
        self.assertEqual(self.checks()['backlog'],'exception')
        self.assertFalse(sr.inspect(self.b,self.report,self.ctx)['passed'])
        self.b['stories'][0]['hours']=6
        self.assertEqual(self.checks()['goals'],'undone')
    def test_not_active(self):
        self.b['approvals']['scope']='date'
        self.assertFalse(self.start())
        self.b['approvals']={}
        self.b['phase']='started'
        self.assertFalse(self.start())
    def test_pause_and_resume(self):
        self.config['engineering']['members']['A']['paused']=True
        self.start()
        self.assertEqual(self.b['pursuit']['missing'],['A'])
        self.finish()
        self.assertFalse(self.start())
        self.config['engineering']['members']['A']['paused']=False
        self.assertTrue(self.start())
        self.assertEqual(list(r.events(self.b))[0]['member'],'A')
    def test_changed_estimate_survives_upgrade(self):
        self.start()
        r.collect(self.b,'A',dict(basis='Hours no longer fit',legacy=True,available=2,agreed=False))
        self.finish()
        self.start()
        r.collect(self.b,'A',dict(basis='Confident if hours resolve',vote=4,done=True))
        self.assertEqual(r.changes(self.b,self.b['pursuit']['replies']),{'A':2})
    def test_no_duplicate_member_reply(self):
        self.start()
        reply=dict(basis='Ready to work',vote=5,done=True)
        r.collect(self.b,'A',reply)
        with self.assertRaises(ValueError):r.collect(self.b,'A',reply)
    def test_invalid_vote(self):
        self.start()
        for v in (0,6,True,'5'):
            with self.assertRaises(ValueError):r.collect(self.b,'A',dict(basis='Ready to work',vote=v))
    def test_transport_upgrade(self):
        self.start()
        payload=r.job(self.b,'A')
        with patch.object(r.worker,'request',side_effect=[dict(ok=True),dict(basis='Confirmed owner estimate',agreed=True,vote=4)]) as fn:
            result=r.deliver(dict(socket='test'),payload)
            self.assertTrue(result['legacy'])
            self.assertNotIn('vote',result)
            self.assertEqual(fn.call_args.args[1]['operation'],'estimate')
        with patch.object(r.worker,'request',side_effect=[dict(ok=True,readiness=True),dict(basis='Confirmed owner estimate',vote=4)]) as fn:
            self.assertEqual(r.deliver(dict(socket='test'),payload)['vote'],4)
            self.assertEqual(fn.call_args.args[1]['operation'],'readiness')
    def test_team_followup_visible(self):
        self.start()
        self.b['readiness']=sr.inspect(self.b,self.report,self.ctx)
        r.decorate(self.b)
        self.assertTrue(self.b['follow_up']['busy'])
        self.assertTrue(all(check.get('owner') and check.get('step') for check in self.b['readiness']['checks'] if check['status']!='pass'))
    def test_upgrade_worker(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        self.start()
        msg=r.job(self.b,'A')
        with patch.object(r.worker.subprocess,'run') as fn:
            self.assertIn('Vote 1-5',r.worker.engineering_protocol(msg))
            with self.assertRaises(ValueError):r.worker.Claude.run(dict(cwd='.',cli='test',session='test'),msg)
            fn.assert_not_called()
    def test_alignment_question_includes_full_measures(self):
        self.start()
        self.b['pursuit'].update(checks=[],questions={'A':{'alignment':'Review goals.measure'}})
        self.raw['goals']=dict(measure='Proposed: '+'a'*1000+' verified')
        self.b['definitions']['answer']['epics']={'test':dict(success='All searches pass')}
        msg=r.job(self.b,'A')
        self.assertEqual(msg['goals']['measure'],self.raw['goals']['measure'])
        self.assertEqual(msg['epic_measures'],{'test':'All searches pass'})
        self.assertEqual(msg['sprint_success'],self.b['plan']['success'])
        with patch.object(r.worker,'request',side_effect=[dict(ok=True),dict(basis='Test estimate',agreed=True)]) as fn:
            r.deliver(dict(socket='test'),msg)
            self.assertEqual(fn.call_args.args[1]['goals'],msg['goals'])
