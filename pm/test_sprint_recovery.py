import json
import tempfile
import unittest
from types import SimpleNamespace
import test_autonomy
import sprint_recovery as recovery
import estimate_worker
from po_monitor import event_id


class Recovery(unittest.TestCase):
    def setUp(self):
        self.case=test_autonomy.Autonomous()
        self.case.setUp()
        self.b=self.case.b
        self.x=self.b['execution']
        self.d=self.case.d
        self.a=self.x['autonomy']
        self.c=self.a['cycles'][self.a['current']]

    def test_saved_reply(self):
        self.case.plan()
        event=self.case.current()
        key=recovery.delivery.request_id(self.b['team'],event_id(event),0)
        with tempfile.TemporaryDirectory() as root:
            path=recovery.delivery.path_for(root,key)
            path.parent.mkdir()
            reply=dict(summary='A'*2000,story='A',outcome='review',work_files=['fix'],tests='Passed',evidence='Offline')
            path.write_text(json.dumps(dict(answer=reply)))
            def restore(e):
                return recovery.restore_submission(self.b,e,dict(exhausted=True,attempts=1),root,self.d)
            self.assertFalse(restore(dict(event,id='other')))
            self.assertFalse(restore(dict(event,member='another')))
            self.assertFalse(restore(dict(event,version='stale')))
            self.assertTrue(restore(event))
            self.assertEqual(self.c['results']['A']['summary'],reply['summary'])
            self.assertEqual(self.case.current()['kind'],'auto_review')
            self.assertFalse(restore(event))
            self.assertEqual(self.b['stories'][0]['status'],'To do')

    def channel(self):
        self.x['channel']=dict(id='channel',reference='pinned',at=self.d)
        self.x['inbound']={'msg':dict(kind='update',at=self.d+'T10:00:00+00:00',channel='channel',reference='pinned')}

    def test_correction(self):
        self.channel()
        s=self.b['stories'][0]
        s.update(status='Blocked',updated=self.d+'T09:00:00+00:00')
        m=self.x['inbound']['msg']
        def update(title='First',status='In progress',ref='pinned'):
            m.update(text=f'Board correction, {title}: Verified new offline evidence. Status: {status}, not Blocked.',reference=ref)
            return recovery.reconcile(self.b,self.d)
        self.assertFalse(update('First extra'))
        self.assertFalse(update(status='Done'))
        self.assertFalse(update(ref='other'))
        self.assertTrue(update())
        self.assertEqual(s['status'],'In progress')
        self.assertFalse(update())

    def test_approval_is_evidence_only(self):
        self.channel()
        self.x['decision_register']={'msg':dict(state='open',events=[])}
        self.c.update(request='msg',channel='channel',po='pinned',eligible=['A'],targets={'Dev':'peer'})
        self.assertFalse(recovery.approvals(self.b))
        self.b['activity'].append(dict(time=self.c['at'],actor='Founder',event='Approved local preparation only · Dev · First'))
        self.assertTrue(recovery.approvals(self.b))
        self.assertEqual(self.x['decision_register']['msg']['state'],'partial')
        self.assertFalse(recovery.approvals(self.b))

    def test_isolate(self):
        self.case.plan()
        e=self.case.current()
        self.assertTrue(recovery.isolate(self.b,e,self.c,{}))
        self.assertIn('A',self.a['quarantined'])
        self.assertFalse(recovery.isolate(self.b,e,self.c,{}))
        self.assertFalse(list(recovery.autonomy.jobs(self.b,self.d)))

    def test_waiting_reviewer_does_not_occupy_dispatcher(self):
        from concurrent.futures import Future
        from po_monitor import Dispatcher
        dispatcher=Dispatcher.__new__(Dispatcher)
        future=Future()
        dispatcher.active=('peer_review:blue:one:Dev:False',future)
        dispatcher.parallel={}
        self.assertTrue(dispatcher.park_reviews())
        self.assertIsNone(dispatcher.active)
        future.set_result({})
        dispatcher.rotate()
        self.assertTrue(dispatcher.has_reply())
        self.assertFalse(dispatcher.park_reviews())

    def test_inspection_instructions(self):
        original='Save a review note and rerun tests'
        self.case.answer(assignments=[dict(self.case.item,mode='inspect',instruction=original)])
        payload=recovery.autonomy.payload(self.b,self.case.current(),self.d)
        self.assertEqual(payload['assignment']['review_context'],original)
        self.assertIn('reply JSON only',payload['assignment']['instruction'])
        self.assertEqual(self.c['queue'][0]['instruction'],original)

    def test_preserve_unrelated_inspection(self):
        self.b['stories'].append(dict(self.b['stories'][0],id='B'))
        self.a['scope']=recovery.autonomy.fingerprint(self.b)
        recovery.autonomy.sync(self.b,self.d)
        self.case.answer(assignments=[dict(self.case.item,mode='inspect')])
        original=self.case.current()
        self.b['stories'][1]['status']='Done'
        self.assertTrue(recovery.autonomy.sync(self.b,self.d))
        self.assertEqual(original,self.case.current())
        self.b['stories'][0]['status']='Blocked'
        recovery.autonomy.sync(self.b,self.d)
        self.assertNotEqual(original,self.case.current())

    def test_review_references_are_never_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            folder=recovery.delivery.Path(td)
            payload=dict(mode='inspect',stories=[dict(id='A')])
            job=dict(operation='terminal',kind='local_work',payload=payload)
            answer=dict(story='A',outcome='review',files=['src/login.py:40'],workspace='external')
            (folder/'reply.json').write_text(json.dumps(answer))
            saved=estimate_worker.read_reply(folder,job)
            self.assertEqual(saved['work_files'],[])
            self.assertNotIn('workspace',saved)
            payload['mode']='implement'
            with self.assertRaises(ValueError):estimate_worker.read_reply(folder,job)
            payload['mode']='inspect'
            payload['stories'][0]['id']='B'
            with self.assertRaises(ValueError):estimate_worker.read_reply(folder,job)

    def test_collect_without_resending(self):
        from unittest.mock import patch
        self.case.answer(assignments=[dict(self.case.item,mode='inspect')])
        event=self.case.current()
        cfg=dict(engineering=dict(members=dict(Dev=dict(socket='test'))))
        rec=dict(problem='Awaiting terminal reply')
        calls=[]
        def request(target,job):
            op=job['operation']
            calls.append(op)
            return dict(ping=dict(relay_version=7),identities=dict(Dev=dict(verified=True,reference='abcd')),
                collect_review=dict(status='received',answer=dict(story='A',summary='Read it',outcome='review',evidence='Report')))[op]
        with patch.object(estimate_worker,'request',request):
            self.assertTrue(recovery.late_review(self.b,event,rec,cfg,self.d,100))
            self.assertFalse(recovery.late_review(self.b,event,rec,cfg,self.d,101))
        self.assertEqual(calls,['ping','identities','collect_review'])
        self.assertEqual(self.case.current()['kind'],'auto_review')

    def test_collect_saved_inspection_is_bound_to_original(self):
        import hashlib
        from unittest.mock import patch
        from pathlib import Path
        self.case.answer(assignments=[dict(self.case.item,mode='inspect')])
        sid='abc12345-session'
        bot=dict(cli='test',session=sid,cwd='/example')
        cfg=dict(teams=dict(blue=dict(Dev=bot)))
        job=dict(operation='collect_review',team='blue',member='Dev',board='x',round_id='round',bound_id=sid[:8])
        original=dict(job,operation='terminal',kind='local_work',payload=recovery.autonomy.payload(self.b,self.case.current(),self.d))
        identity=['blue','x','round','Dev',sid]
        listing=[dict(name='Dev',sessionId=sid,cwd=bot['cwd'])]
        with tempfile.TemporaryDirectory() as td,patch.object(estimate_worker.Claude,'discover',return_value=listing):
            root=Path(td)
            folder=root/('live-'+hashlib.sha256(json.dumps(identity).encode()).hexdigest())
            folder.mkdir(mode=0o700)
            (folder/'assignment.json').write_text(json.dumps(original))
            self.assertEqual(estimate_worker.collect_review(cfg,job,root)['status'],'pending')
            (folder/'reply.json').write_text(json.dumps(dict(story='A',summary='Reviewed',files=['code:15'])))
            self.assertEqual(estimate_worker.collect_review(cfg,job,root)['answer'],dict(story='A',summary='Reviewed'))
            for change in [dict(board='other'),dict(bound_id='other'),dict(round_id='other')]:
                with self.assertRaises(ValueError):estimate_worker.collect_review(cfg,dict(job,**change),root)

    def test_delayed_inspection_after_retries(self):
        from unittest.mock import patch
        self.case.answer(assignments=[dict(self.case.item,mode='inspect')])
        event=self.case.current()
        recovery.isolate(self.b,event,self.c,dict(problem='Awaiting terminal reply'))
        recovery.autonomy.sync(self.b,self.d)
        self.case.answer(assignments=[])
        cfg=dict(engineering=dict(members=dict(Dev=dict(socket='test'))))
        checks={}
        with patch.object(estimate_worker,'request',side_effect=[
                dict(relay_version=7),dict(Dev=dict(verified=True,reference='abcd')),
                dict(status='received',answer=dict(story='A',outcome='review',summary='Checked',evidence='Result'))]):
            self.b['holds']=['New restriction']
            self.assertFalse(recovery.recover_held(self.b,cfg,self.d,100,checks))
            del self.b['holds']
            self.assertTrue(recovery.recover_held(self.b,cfg,self.d,100,checks))
            self.assertFalse(recovery.recover_held(self.b,cfg,self.d,100,checks))
        self.assertEqual(self.case.current()['kind'],'auto_review')
        self.assertEqual(self.b['stories'][0]['status'],'To do')
        self.assertNotIn('A',self.a['quarantined'])

    def test_manual_review_needs_later_matching_owner(self):
        self.case.plan()
        event=self.case.current()
        recovery.isolate(self.b,event,self.c,dict(problem='Awaiting terminal reply'))
        review=dict(story='A',status='In review',note='Review evidence received')
        r=dict(member='Other',story='A',scope=self.a['scope'],reply='Report',answered='2099-01-01T00:00:00+00:00')
        self.x['consults']={'key':r}
        recovery.sprints.progress(self.b,review,'Manager')
        self.assertIn('A',self.a['quarantined'])
        r['member']='Dev'
        recovery.sprints.progress(self.b,review,'Manager')
        self.assertNotIn('A',self.a['quarantined'])

    def test_relay(self):
        for reason,label in [('rate_limit_error','Usage limit reached'),('authentication_error','Claude sign-in required')]:
            self.assertEqual(estimate_worker.relay_failure(SimpleNamespace(stdout='',stderr=reason)),label)
