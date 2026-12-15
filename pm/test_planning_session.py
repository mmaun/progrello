"""Planning session integration tests. The fake pool never contacts a bot."""
import sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from concurrent.futures import Future
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import planning_session as sessions, po_monitor as monitor, sprints as sp

class Sessions(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name)
        private=patch.object(monitor,'PRIVATE',self.dir)
        private.start()
        self.addCleanup(private.stop)
        self.calls=[]
        self.team=dict(id='t',name='Sample',active_epics=[],named=[dict(name='PO',role='Product Owner')])
        self.port=dict(teams=[self.team],features=[],stories=[],epics=[])
        self.runs=[dict(team='t',id='r',people=[dict(name='PO',role='Product Owner',token_hash='x')],created='2026-01-01',stage='draft')]
        self.brief=dict(id='f',team='t',created='2026-01-01',board='b',version=0,brief='Improve search')
        self.board=dict(id='b',brief_id='f',team='t',phase='review',version=0,activity=[],approvals={},holds=['Permission. Owner: founder'],
            plan=dict(goal='Improve search',members={'A':dict(assigned=2,available=3)}),start='2099-01-01',end='2099-01-14',
            stories=[dict(title='Search',id='s',status='To do',owner='A',start='2099-01-01',end='2099-01-02',hours=2)])
        self.state=dict(briefs=[self.brief],boards=[self.board],owners={},epics=[])
        self.dispatch=monitor.Dispatcher(dict(since='',agents={'t':dict(po_terminal=dict(provider='demo'),engineering=dict(members={'A':{'provider':'demo'}}))}),self)
        self.handler=NS(server=NS(dispatcher=self.dispatch,scheduler_enabled=True))
    def submit(self,fn,target,payload):
        self.calls.append(payload)
        self.future=Future()
        return self.future
    def change(self,action):
        sessions.change(self.handler,self.state,self.team,self.runs,dict(action=action,session_version=self.brief.get('planning',{}).get('revision',0)),self.brief)
    def tick(self):
        self.dispatch.tick(self.dir,self.port,dict(events=[]),self.runs)
    def save(self):sp.pi.save_json(self.dir,sp.FILE,self.state)
    def read(self):
        self.state=sp.load(self.dir)
        self.brief=self.state['briefs'][0]
        self.board=self.state['boards'][0]
    def po(self):
        self.future.set_result(dict(goal='Improve search results',epics={},features={},stories={'s':dict(story='As a user I want search so that I can find things',acceptance='Given a user When searching Then return results',consistent=True,reason='Scope verified')},
            readiness={},planning_actions=[dict(owner='A',check='load',question='Can you estimate search points?')],
            founder_decisions=[dict(decision='Approve scope?',recommendation='Keep agreed scope')]))
    def test_live_cycle(self):
        self.save()
        self.tick()
        self.assertFalse(self.calls)
        self.change('start_planning')
        self.save()
        for _ in range(3):
            self.tick()
            self.assertIn('planning_actions',self.calls[-1]['task'])
            self.po()
            self.tick()
            self.tick()
            if self.calls[-1].get('operation')=='readiness':
                self.assertIn('load',self.calls[-1]['po_questions'])
                self.future.set_result(dict(basis='Points unknown'))
                self.tick()
        self.read()
        self.assertEqual(self.brief['planning']['state'],'decision')
        self.assertEqual(self.board['phase'],'review')
        self.assertEqual(self.board['approvals'],{})
        self.assertEqual(len(self.calls),5)
    def test_pause(self):
        self.change('start_planning')
        self.save()
        self.tick()
        self.read()
        self.change('pause_planning')
        self.save()
        self.po()
        self.tick()
        self.tick()
        self.read()
        self.assertEqual(self.brief['planning']['state'],'paused')
        self.assertEqual(len(self.calls),1)
        self.change('resume_planning')
        self.save()
        self.tick()
        self.assertEqual(self.calls[-1]['operation'],'readiness')
        self.read()
        self.change('end_planning')
        self.save()
        self.future.set_result(dict(basis='Still checking'))
        self.tick()
        self.tick()
        self.assertEqual(len(self.calls),2)
    def test_duplicate_start_and_isolation(self):
        self.change('start_planning')
        with self.assertRaises(ValueError):self.change('start_planning')
        self.brief['team']='other'
        with self.assertRaises(ValueError):self.change('end_planning')
    def test_inactive_draft(self):
        self.brief.pop('board')
        self.state['boards']=[]
        self.save()
        self.tick()
        self.assertFalse(self.calls)
        self.change('start_planning')
        self.assertEqual(next(monitor.session_jobs(self.team,self.runs,self.state,''))['kind'],'brief')
    def test_scheduled(self):
        self.runs[0]['checkins']=[dict(id=k,stage='queued',at='2099',replies={},ceremony=dict(type=k)) for k in ('sprint-planning','daily-scrum')]
        self.assertEqual([e['id'] for e in monitor.session_jobs(self.team,self.runs,self.state,'')],['daily-scrum'])
    def test_save_revision_then_kickoff(self):
        sp.founder_review(self.state,'t',dict(action='revise',board='b',version=0,note='Prioritise search'))
        self.assertTrue(self.brief['saved_update'])
        self.assertIn(self.board,self.state['boards'])
        self.change('start_planning')
        self.assertTrue(self.brief['needs_followup'])
        self.assertNotIn('board',self.brief)
        self.assertEqual(self.brief['founder_updates'][-1]['note'],'Prioritise search')
    def test_ready_has_no_execution(self):
        self.board['holds']=[]
        self.change('start_planning')
        with patch.object(sessions.readiness,'inspect',return_value=dict(passed=True,checks=[])):
            sessions.reviewed(self.brief,self.board,dict(ready=True),{},dict(founder_decisions=[]),{})
        self.assertEqual(self.brief['planning']['state'],'ready')
        self.assertEqual(self.board['phase'],'review')
        self.assertEqual(self.board['approvals'],{})
    def test_no_connector(self):
        self.dispatch.service['agents'].clear()
        with self.assertRaises(ValueError):self.change('start_planning')
        self.assertFalse(sessions.running(self.brief))
    def test_offline_asks_po_for_alternatives(self):
        self.change('start_planning')
        self.save()
        self.tick()
        self.po()
        self.tick()
        self.dispatch.service['agents']['t']['engineering']['members']['A']['paused']=True
        self.tick()
        self.tick()
        self.assertIn('A',self.calls[-1]['remaining_checks']['missing'])
    @patch('build.calendar_schedule',return_value=dict(events=[]))
    def test_discuss_follow_up_and_decide(self, calendar):
        self.handler.portfolio=lambda:self.port
        decision=dict(decision='Delivery guarantee?',recommendation='Discard duplicates.')
        self.brief['planning']=dict(state='decision',revision=2,decisions=[decision])
        self.save()
        def post(**updates):
            body=dict(action='decision_chat',team='t',board='b',version=0,session_version=2,
                      source=decision,note='Explain the risk',count=0)
            return sp.manager(self.handler,self.dir,self.runs,dict(body,**updates))
        for changes in [dict(version=1),dict(session_version=1),dict(source={'decision':'Changed'}),dict(team='other')]:
            with self.assertRaises((ValueError,StopIteration)):post(**changes)
        key=post(open=True)['thread']
        self.assertEqual(post(open=True)['thread'],key)
        self.assertFalse(list(monitor.decision_chat.jobs('other',sp.load(self.dir))))
        with self.assertRaises(ValueError):post()
        with self.assertRaises(ValueError):post(action='decision_verdict',thread=key,count=1,verdict='approve')
        for n in (1,3):
            self.tick()
            self.assertEqual(len(self.calls[-1]['conversation']),n)
            self.assertEqual(self.calls[-1]['decision'],decision)
            self.future.set_result(dict(answer='The work happens once.',action='approve'))
            self.tick()
            self.read()
            self.assertEqual(self.brief['planning']['decisions'],[decision])
            self.assertNotIn('planning_answers',self.board)
            self.assertEqual(self.brief['decision_chats'][key]['messages'][-1]['by'],'PO')
            if n==1:post(count=2,note='What about a retry?')
        with self.assertRaises(ValueError):post(action='decision_verdict',thread=key,count=2,verdict='approve')
        for verdict in ('reject','approve'):
            self.save()
            post(action='decision_verdict',thread=key,count=4,verdict=verdict)
            state=sp.load(self.dir)
            board=state['boards'][0]
            self.assertEqual(bool(board.get('planning_answers')),verdict=='approve')
            self.assertEqual(board['approvals'],{})
            self.assertEqual(state['briefs'][0]['planning']['state'],'running')
            with self.assertRaises(ValueError):post(action='decision_verdict',thread=key,count=4,verdict=verdict)
        self.tick()
        self.assertIn('Discard duplicates',self.calls[-1]['founder_decision_review']['message'])

    def test_decision_review(self):
        self.handler.portfolio=lambda:self.port
        self.brief['planning']=dict(state='decision',revision=2,decisions=[dict(decision='Scope',recommendation='Trim')])
        self.save()
        req=dict(action='send_decisions',team='t',board='b',version=0,session_version=2,note='Discuss scope. Keep search.')
        with patch('build.calendar_schedule',return_value=dict(events=[])):
            sp.manager(self.handler,self.dir,self.runs,req)
            with self.assertRaises(ValueError):sp.manager(self.handler,self.dir,self.runs,req)
        self.tick()
        self.assertEqual(self.calls[-1]['founder_decision_review']['message'],req['note'])
        self.po()
        self.future.result()['decision_reply']='Search can stay. Confirm timing.'
        self.tick()
        self.read()
        self.assertEqual([x['text'] for x in self.state['conversations']['f']][-2:],[req['note'],'Search can stay. Confirm timing.'])
        self.assertEqual(self.board['phase'],'review')
        self.assertEqual(self.board['holds'],['Permission. Owner: founder'])
        self.assertFalse(self.board['approvals'])
    def test_rejected_decision_does_not_write(self):
        self.handler.portfolio=lambda:self.port
        self.save()
        req=dict(action='send_decisions',team='t',board='b',version=0,session_version=0,note='Discuss timing.')
        with patch('build.calendar_schedule',return_value=dict(events=[])):
            for updates in (dict(version=1),dict(session_version=3),dict(note=' '),dict(note='x'*3001)):
                with self.assertRaises(ValueError):sp.manager(self.handler,self.dir,self.runs,dict(req,**updates))
        self.assertEqual(sp.load(self.dir),self.state)
    def test_binding_approval_reaches_agents_and_does_not_clear_permission(self):
        self.handler.portfolio=lambda:self.port
        self.save()
        note='1. Accept the PO recommendation for planning — Approve scope? • PO proposes — Keep agreed scope'
        choices=[dict(title='Approve scope?',proposal='Keep agreed scope',line=note)]
        req=dict(action='send_decisions',team='t',board='b',version=0,session_version=0,note=note,choices=choices)
        with patch('build.calendar_schedule',return_value=dict(events=[])):
            sp.manager(self.handler,self.dir,self.runs,req)
        self.tick()
        row,=self.calls[-1]['approved_planning']
        self.po()
        self.future.result().update(decision_reply='Kept scope',decision_actions=[dict(id=row['id'],impact='Kept scope')])
        self.tick()
        self.read()
        self.assertEqual(self.brief['planning']['decisions'],[])
        self.assertEqual(self.board['planning_answers'][row['id']]['impact'],'Kept scope')
        self.assertEqual(self.board['holds'],['Permission. Owner: founder'])
        self.assertFalse(self.board['approvals'])
        self.tick()
        self.assertEqual(self.calls[-1]['approved_planning'][0]['instruction'],'Keep agreed scope')
