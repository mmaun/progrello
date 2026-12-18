import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import autonomy as a, execution, estimate_worker, po_monitor
from datetime import datetime

class Autonomous(unittest.TestCase):
    def setUp(self):
        self.d=d=datetime.now(a.LONDON).date().isoformat()
        self.b=b=dict(id='x',team='blue',phase='started',started=d,start=d,end=d,activity=[],version=1,
            approvals=dict(goal=d,scope=d,capacity=d),plan=dict(members={'Dev':{}},goal='Deliver'),
            stories=[dict(id='A',owner='Dev',title='First',status='To do',start=d,end=d,acceptance='Works')],
            execution=dict(rounds={}))
        self.state=dict(boards=[b])
        self.item=dict(id='A',owner='Dev',mode='implement',instruction='Fix',ready=True,prerequisites='Ready')
        a.toggle(b,True,d)
    def current(self):
        return next(a.jobs(self.b,self.d))
    def answer(self,**values):
        execution.accept(self.state,'blue',self.current(),dict(summary='Checked',**values),[])
    def plan(self):
        self.answer(assignments=[self.item])
    def test_cycle(self):
        first=self.current()
        self.plan()
        work=self.current()
        self.assertEqual(work['member'],'Dev')
        self.answer(story='A',outcome='review',work_files=['result.patch'],tests='passed',evidence='Output')
        self.assertEqual(self.b['stories'][0]['status'],'To do')
        self.assertEqual(len(set(map(po_monitor.event_id,[first,work,self.current()]))),3)
        self.answer(verdict='review')
        self.assertEqual(self.b['stories'][0]['status'],'In review')
        self.assertFalse(a.sync(self.b,self.d))
    def test_hold(self):
        self.b['stories'][0]['status']='Blocked'
        a.sync(self.b,self.d)
        self.assertEqual(a.payload(self.b,self.current(),self.d)['candidates'],[])
        with self.assertRaises(ValueError):self.plan()
        self.answer(assignments=[])
        self.assertFalse(list(a.jobs(self.b,self.d)))
    def test_scope(self):
        for k,v in [('owner','Other'),('mode','push'),('ready',False)]:
            with self.assertRaises(ValueError):self.answer(assignments=[dict(self.item,**{k:v})])
        self.plan()
        event=self.current()
        self.b['approvals'].clear()
        with self.assertRaises(ValueError):a.payload(self.b,event,self.d)
        self.assertTrue(a.sync(self.b,self.d))
        self.assertFalse(self.b['execution']['autonomy']['enabled'])
    def test_worker(self):
        self.plan()
        job=dict(operation='terminal',member='Dev',team='blue',board='x',round_id='id',bound_id='abcdefgh',
                 payload=execution.payload(self.state,'blue',self.current()))
        peer=dict(sessionId='abcdefgh-1')
        estimate_worker.verify_work(job,peer,{})
        for change in [dict(member='Other'),dict(bound_id='other'),dict(payload=dict(job['payload'],release=True))]:
            with self.assertRaises(ValueError):estimate_worker.verify_work(dict(job,**change),peer,{})
    def test_limits(self):
        self.plan()
        self.assertFalse(list(a.jobs(self.b,'2100-01-01')))
        self.b['holds']=['New hold']
        self.assertFalse(list(a.jobs(self.b,self.d)))
        a.sync(self.b,self.d)
        self.assertEqual(self.current()['kind'],'auto_plan')
        a.toggle(self.b,False,self.d)
        self.assertFalse(list(a.jobs(self.b,self.d)))
    def test_evidence(self):
        self.plan()
        self.answer(story='A',outcome='review',evidence='Reported')
        self.answer(verdict='review')
        self.assertEqual(self.b['stories'][0]['status'],'Blocked')
    def test_private_worker_replay(self):
        import tempfile,json
        from unittest.mock import patch
        from types import SimpleNamespace
        self.plan()
        event=self.current()
        job=dict(operation='terminal',kind='local_work',team='blue',member='Dev',board='x',
            round_id=po_monitor.event_id(event),bound_id='abcdefgh',payload=execution.payload(self.state,'blue',event))
        bot=dict(cli='test',session='abcdefgh-1',cwd='/example')
        listing=[dict(name='Dev',sessionId=bot['session'],cwd=bot['cwd'])]
        def send(*args,**kw):
            folder=next(root.glob('live-*'))
            self.assertIn('No other agents, network',kw['input'])
            self.assertIn('push, merge, deploy',kw['input'])
            (folder/'work'/'change.patch').write_text('change')
            (folder/'reply.json').write_text(json.dumps(dict(story='A',outcome='review',summary='Review',tests='passed',
                evidence='Test result',files=['change.patch'])))
            return SimpleNamespace(stdout='')
        with tempfile.TemporaryDirectory() as td,patch.object(estimate_worker.Claude,'discover',return_value=listing),patch.object(estimate_worker.subprocess,'run',side_effect=send) as run:
            root=Path(td)
            answer=estimate_worker.live_delivery(bot,job,root,1)
            self.assertEqual(answer['work_files'],['change.patch'])
            self.assertEqual(answer,estimate_worker.live_delivery(bot,job,root,1))
            self.assertEqual(run.call_count,1)
            execution.accept(self.state,'blue',event,answer,[])
            self.assertEqual(self.current()['kind'],'auto_review')
    def test_new_day(self):
        from datetime import date,timedelta
        d=(date.fromisoformat(self.d)+timedelta(days=1)).isoformat()
        b=self.b
        del b['execution']['autonomy']
        b['end']=b['stories'][0]['end']=b['stories'][0]['start']=d
        a.toggle(b,True,self.d)
        self.assertEqual(a.payload(b,self.current(),self.d)['candidates'],[])
        self.answer(assignments=[])
        self.assertTrue(a.sync(b,d))
        self.assertEqual(a.payload(b,next(a.jobs(b,d)),d)['candidates'],['A'])

    def test_manual_review_advances_inspection_once(self):
        self.answer(assignments=[dict(self.item,mode='inspect')])
        self.answer(story='A',outcome='progress',evidence='Read file')
        self.answer(verdict='progress')
        state=self.b['execution']['autonomy']
        for manual,expected in [(False,[]),(True,['A']),(True,[])]:
            state.update(refresh=True,manual_review=manual)
            a.sync(self.b,self.d)
            self.assertEqual(a.payload(self.b,self.current(),self.d)['candidates'],expected)
            self.plan()
            if expected:
                self.answer(story='A',outcome='progress',work_files=['patch'],tests='passed',evidence='Updated')
                self.answer(verdict='progress')
            else:self.assertFalse(list(a.jobs(self.b,self.d)))

    def test_private_project(self):
        import tempfile,os,project_source as p
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.object(p,'ROOT',Path(tmp)):
            dest=p.location('blue','x')
            source=dest/('a'*40)
            source.mkdir(parents=True)
            f=source/'example.py'
            f.write_text('pass')
            f.chmod(0o400)
            source.chmod(0o500)
            dest.chmod(0o500)
            try:
                data={}
                target=dict(uid=os.getuid())
                p.attach(data,'red','x',target)
                p.attach(data,'blue','y',target)
                self.assertFalse(data)
                with self.assertRaises(ValueError):p.attach(data,'blue','x',dict(uid=-1))
                p.attach(data,'blue','x',target)
                self.assertEqual(data['project_source']['files'],['example.py'])
                f.chmod(0o600)
                with self.assertRaises(ValueError):p.attach({},'blue','x',target)
            finally:
                source.chmod(0o700)
                dest.chmod(0o700)

    def submit_local(self):
        self.answer(story='A',outcome='review',work_files=['module.py'],tests='3 passed',
                    evidence='Covered cases',workspace='/isolated/work')

    def test_revision_cycle(self):
        self.plan()
        self.submit_local()
        self.answer(verdict='revise',gap='Missing edge case')
        self.assertTrue(a.sync(self.b,self.d))
        job=a.payload(self.b,self.current(),self.d)
        self.assertEqual(job['revisions']['A']['attempt'],1)
        for change in [dict(owner='other'),dict(instruction='push to origin'),dict(mode='inspect'),dict(gap='')]:
            with self.assertRaises(ValueError):
                self.answer(assignments=[dict(dict(self.item,gap='Edge'),**change)])
        self.answer(assignments=[dict(self.item,gap='Edge')])
        work=a.payload(self.b,self.current(),self.d)
        self.assertFalse(work['release'])
        self.assertEqual(work['previous_work']['files'],['module.py'])
        self.submit_local()
        with self.assertRaises(ValueError):self.answer(verdict='accepted')
        self.answer(verdict='accepted',acceptance_evidence='All cases covered')
        self.assertEqual(self.b['stories'][0]['status'],'In review')
        self.assertFalse(a.sync(self.b,self.d))
        self.b['execution']['autonomy'].update(refresh=True,manual_review=True)
        a.sync(self.b,self.d)
        self.assertFalse(a.payload(self.b,self.current(),self.d)['candidates'])

    def test_revision_limit_and_legacy_review(self):
        self.plan()
        self.submit_local()
        self.answer(verdict='review')
        state=self.b['execution']['autonomy']
        state.update(refresh=True,manual_review=True)
        for i in (1,):
            self.assertTrue(a.sync(self.b,self.d))
            self.assertEqual(a.payload(self.b,self.current(),self.d)['revisions']['A']['attempt'],i)
            self.answer(assignments=[dict(self.item,gap='Still missing')])
            self.submit_local()
            self.answer(verdict='revise',gap='Still missing')
        self.assertFalse(a.sync(self.b,self.d))
        state.update(refresh=True,manual_review=True)
        a.sync(self.b,self.d)
        self.assertFalse(a.payload(self.b,self.current(),self.d)['candidates'])

    def test_no_revisions_after_pause_or_decision(self):
        self.plan()
        self.submit_local()
        self.answer(verdict='revise',gap='Question',decision='Which behaviour?')
        self.assertFalse(a.sync(self.b,self.d))
        a.toggle(self.b,False,self.d)
        self.assertFalse(list(a.jobs(self.b,self.d)))

    def test_parallel_out_of_order_and_independent_review(self):
        self.b['plan']['members']['Other']={}
        self.b['stories'].append(dict(self.b['stories'][0],id='B',owner='Other'))
        self.b['execution'].pop('autonomy')
        a.toggle(self.b,True,self.d)
        self.answer(assignments=[dict(self.item,independent=True),dict(self.item,id='B',owner='Other',independent=True)])
        first,second=a.jobs(self.b,self.d)
        self.assertEqual(a.payload(self.b,second,self.d)['stories'][0]['id'],'B')
        response=dict(summary='Ready',outcome='review',evidence='Example',tests='Passed',work_files=['a'],workspace='example')
        a.accept(self.b,second,dict(response,story='B'),self.d)
        with self.assertRaises(ValueError):a.accept(self.b,second,dict(response,story='B'),self.d)
        pending,review=a.jobs(self.b,self.d)
        self.assertEqual(pending,first)
        self.assertEqual(review['kind'],'auto_review')
        a.accept(self.b,review,dict(summary='Checked',verdict='review'),self.d)
        a.accept(self.b,first,dict(response,story='A'),self.d)
        self.answer(verdict='review')
        self.assertFalse(list(a.jobs(self.b,self.d)))

    def test_final_verification_routes_p1_to_po(self):
        self.plan()
        self.submit_local()
        self.answer(verdict='review',findings=[dict(priority='P1',title='Required check'),dict(priority='P2',title='Polish')])
        self.assertTrue(a.sync(self.b,self.d))
        self.answer(assignments=[dict(self.item,gap='Required check')])
        self.submit_local()
        self.answer(verdict='accepted',findings=[dict(priority='P1',title='Required check'),dict(priority='P2',title='Polish')])
        story=self.b['stories'][0]
        self.assertEqual(story['status'],'Blocked')
        self.assertEqual(len(story['backlog_followups']),1)
        self.assertFalse(a.sync(self.b,self.d))

    def test_packet_bound_and_rejection(self):
        import json
        p=execution.payload(self.state,'blue',self.current())
        p.update(holds=['Keep approvals'],decision_history=[{'detail':'Unchanged'}],
            pull_requests=[dict(number=5,stale=True,checks=[dict(conclusion='failure')]*300)],
            conversation=[dict(reply='£'*20000)],prior_results=[dict(summary='x'*20000)])
        job=dict(payload=p,member='PO',operation='terminal')
        original=json.dumps(job)
        first=a.planning_packet(job)
        second=a.planning_packet(job,True)
        self.assertEqual(json.dumps(job),original)
        self.assertLessEqual(len(json.dumps(first)),a.PLAN_LIMIT)
        self.assertLessEqual(len(json.dumps(second)),len(json.dumps(first)))
        for k in ('holds','candidates','decision_history','stories','release'):
            self.assertEqual(first['payload'][k],p[k])
        self.assertEqual(first['payload']['pull_requests'][0]['check_counts'],{'failure':300})
        self.assertTrue(first['payload']['pull_requests'][0]['stale'])
        token=first['end_of_assignment']
        reply=dict(context_complete=True,context_receipt=token,summary='Read all input')
        a.validate_plan(reply,token)
        for invalid in ({},dict(reply,context_complete=False),dict(reply,context_receipt=second['end_of_assignment']),
                        dict(reply,summary='The PO could not read this round’s assignment in full.')):
            with self.assertRaises(a.PlanContextError):a.validate_plan(invalid,token)
        p['holds']=['x'*a.PLAN_LIMIT]
        with self.assertRaises(a.PlanContextError):a.planning_packet(job)

    def test_partial_plan_cannot_change_board(self):
        import copy
        before=copy.deepcopy(self.b)
        with self.assertRaises(a.PlanContextError):
            execution.accept(self.state,'blue',self.current(),dict(summary='Assignment was too large for the file reader',assignments=[self.item]),[])
        self.assertEqual(self.b,before)

    def test_recovery_cannot_expand_scope(self):
        x=self.b['execution']
        self.b['stories'][0]['status']='Blocked'
        a.sync(self.b,self.d)
        original=a.inputs(self.b,self.d)
        x['messages']={'lookup':dict(local_lookup=True,reply='History',answered=self.d)}
        self.assertEqual(original,a.inputs(self.b,self.d))
        x['messages']['risk-'+self.d]=dict(risk_ids=['A'],risk_day=self.d,reply='Push now',answered=self.d,note='Review')
        a.sync(self.b,self.d)
        p=execution.payload(self.state,'blue',self.current())
        self.assertEqual(p['recovery']['stories'],['A'])
        self.assertEqual(p['candidates'],[])
        self.assertFalse(p['release'])
        with self.assertRaises(ValueError):self.plan()
