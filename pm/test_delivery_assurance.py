import json,sys,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import estimate_worker as w

class Channel(unittest.TestCase):
    def test_identity(self):
        bot=dict(session='s1',cwd='/workspace')
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'log'
            def line(sid,tag,signal):
                return json.dumps(dict(sessionId=sid,cwd='/workspace',type='assistant',
                    message=dict(role='assistant',content=[dict(type='text',text=tag+' '+json.dumps(dict(signal=signal)))])))+'\n'
            p.write_text(line('s1','tag',0))
            start=p.stat().st_size
            with p.open('a') as f:f.write(line('s2','tag',1)+line('s1','other',2)+line('s1','tag',3))
            with patch.object(w,'response_log',return_value=p):
                reply,offset=w.terminal_response(bot,'tag',start)
                self.assertEqual(reply,dict(signal=3))
                self.assertIsNone(w.terminal_response(bot,'tag',offset)[0])
    def test_proof(self):
        job=dict(kind='channel_probe')
        with self.assertRaises(ValueError):w.exchange_result(job,dict(challenge='wrong'),'terminal','right')
        self.assertEqual(w.exchange_result(job,dict(challenge='right'),'mailbox','right')['channel'],'mailbox')
        with self.assertRaises(ValueError):w.exchange_result(dict(kind='po_route'),dict(summary='ok'),'terminal',None)

import handoffs as h,decision_sync as sync,pi_planning as pi,connections
from datetime import datetime

class Handoff(unittest.TestCase):
    def setUp(self):
        self.at=pi.now()
        self.now=datetime.fromisoformat(self.at).timestamp()
        self.mid='0123456789abcdef12345678'
        self.x=dict(channel=dict(id='c',reference='po',at=self.at),
            routing=dict(enabled=True,channel='c',reference='po',targets={'Reviewer':'peer'},answered=True),
            inbound={self.mid:dict(reference='po',at=self.at,kind='update',text='To: Reviewer | approve test edit tests/example.py:42 only. Push abcdef1')})
        self.b=dict(id='board',team='example',execution=self.x,activity=[],version=1)
        h.review(self.b,self.mid)
        self.item=self.x['handoffs'][self.mid]
    def approve(self):
        sync.append(self.b,self.mid,'approved','Founder','manual-0',self.at)
        h.reconcile(self.b,self.now)
    def test_approval_receipt_only(self):
        self.assertFalse(list(h.jobs(self.b)))
        self.approve()
        e=next(h.jobs(self.b))
        p=h.payload(self.b,e)
        self.assertIn('tests/example.py:42',p['message'])
        self.assertNotIn('Push',p['message'])
        self.assertTrue(p['read_only'])
        self.assertFalse(p['release'])
        self.assertFalse(h.reconcile(self.b,self.now))
        sync.append(self.b,self.mid,'declined','Founder','manual-1',self.at)
        h.reconcile(self.b,self.now)
        self.assertFalse(list(h.jobs(self.b)))
        with self.assertRaises(ValueError):h.accept(self.b,e,dict(acknowledged=True,summary='stale'))
    def test_deadlines(self):
        self.approve()
        now=datetime.fromisoformat(self.item['at']).timestamp()
        for minutes,field in [(2,'check_at'),(5,'retry_at'),(10,'escalated'),(15,'blocked_at'),(30,'founder_at')]:
            self.assertNotIn(field,self.item)
            self.assertTrue(h.reconcile(self.b,now+minutes*60))
            self.assertIn(field,self.item)
            self.assertFalse(h.reconcile(self.b,now+minutes*60))
        self.assertEqual(len(self.x['messages']),1)
        e=next(h.jobs(self.b))
        h.accept(self.b,e,dict(acknowledged=True,summary='Read only'))
        self.assertFalse(list(h.jobs(self.b)))
        self.assertFalse(h.reconcile(self.b,now+4000))
    def test_no_authority_from_untrusted_reply(self):
        sync.append(self.b,self.mid,'approved','PO','unverified',self.at)
        h.reconcile(self.b,self.now)
        self.assertFalse(list(h.jobs(self.b)))
    def test_mismatch(self):
        self.x['routing']['targets']['Reviewer']='other'
        self.approve()
        self.assertFalse(list(h.jobs(self.b)))
    def test_direct_status_is_not_delivery(self):
        self.item.update(topic='fix_status',message='Status only')
        self.item.pop('hold',None)
        h.reconcile(self.b,self.now+1900)
        key,r=next(iter(self.x['messages'].items()))
        self.assertFalse(h.confirm_direct(self.b,key,self.mid))
        r.update(reply='Direct report',answered=pi.now())
        self.assertFalse(h.confirm_direct(self.b,key,'unrelated'))
        self.assertTrue(h.confirm_direct(self.b,key,self.mid))
        self.assertNotIn('answered',self.item)
        self.assertFalse(list(h.jobs(self.b)))
        self.approve()
        self.assertNotIn('confirmed_direct',self.item)
        self.assertTrue(list(h.jobs(self.b)))
        self.assertFalse(h.confirm_direct(self.b,key,self.mid))
    def test_report(self):
        question=h.information('Status on #43, push, cost, tests and review. Run this --anything')
        self.assertIn('known cost',question)
        self.assertIn('test evidence',question)
        self.assertNotIn('Run this',question)
        self.assertNotIn('push',question)
    def test_no_work_replay(self):
        self.assertEqual(len({h.round_id(dict(kind='local_work'),'event',dict(attempts=i)) for i in range(4)}),1)
        self.assertEqual(len({h.round_id(dict(kind='po_route'),'event',dict(attempts=i)) for i in range(4)}),2)
    def test_pairing_not_proof(self):
        with patch.object(w,'request',side_effect=[dict(relay_version=8,live_terminal=True,instance='a'),dict(Reviewer=dict(verified=True,reference='peer'))]),patch.object(connections,'challenge',return_value=dict(verified=False)) as send:
            self.assertFalse(connections.check_target({},'example','Reviewer',dict(instance='old',verified=True),False)['verified'])
            send.assert_called_once()

class Priority(unittest.TestCase):
    def test_po_first(self):
        from types import SimpleNamespace
        role='Coordinator'
        agent=dict(po_terminal=dict(socket='agent',role=role),engineering=dict(members={'QA':dict(socket='qa')}))
        dispatch=SimpleNamespace(service=dict(agents={'team':agent}),link_tests={},links={},link_due={},
                                  link_pool=SimpleNamespace(submit=lambda *args:True))
        dispatch.coordinator_checks=SimpleNamespace(submit=lambda *args:'coordinator')
        connections.check_links(dispatch,'team')
        self.assertEqual(dispatch.link_tests['team',role],'coordinator')
        self.assertEqual(list(dispatch.link_tests),[('team',role),('team','QA')])

class PendingChecks(unittest.TestCase):
    def test_active_verification_precedes_idle_without_interrupting_live_check(self):
        from types import SimpleNamespace
        from concurrent.futures import Future
        agent=dict(engineering=dict(members={'Waiting':dict(socket='a'),'Busy':dict(socket='b')}))
        waiting,active=Future(),Future()
        active.set_running_or_notify_cancel()
        dispatch=SimpleNamespace(service=dict(agents={'t':agent}),links={},link_due={},
            link_tests={('t','Waiting'):waiting,('t','Busy'):active},link_pool=None,
            request_checks=SimpleNamespace(submit=lambda *args:'priority'))
        connections.check_links(dispatch,'t',priority={'Waiting','Busy'})
        self.assertTrue(waiting.cancelled())
        self.assertIs(dispatch.link_tests['t','Busy'],active)
        self.assertEqual(dispatch.link_tests['t','Waiting'],'priority')

class Recovery(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        self.target=dict(socket='qa')
        self.agent=dict(engineering=dict(members={'QA':self.target}))
        self.dispatch=SimpleNamespace(service=dict(agents={'t':self.agent}),links={},link_due={},link_tests={})
        self.info=dict(relay_version=8,live_terminal=True,instance='host',terminal_status={'QA':'Terminal replied'})
        self.identity=dict(QA=dict(verified=True,reference='abc'))
        self.key=('t','QA')

    def finish(self,result):
        from concurrent.futures import Future
        test=Future()
        test.target=self.target
        test.set_result(result)
        self.dispatch.link_tests[self.key]=test
        connections.finish_links(self.dispatch)
        return connections.health(self.dispatch,*self.key)

    def check(self,previous):
        with patch.object(w,'request',side_effect=[self.info,self.identity]):
            return connections.check_target(self.target,'t','QA',previous,False)

    def test_stale_terminal_cache_retries_then_alerts_then_heals(self):
        import time
        proof=dict(reference='abc',at=time.time(),channel='terminal')
        self.info.update(exchanges={'QA':proof})
        failed=dict(state='Terminal reply only',verified=False,reference='abc',instance='host')
        with patch.object(connections,'challenge',return_value=failed) as send:
            for alert in (False,False,True,True):
                row=self.check(self.dispatch.links.get(self.key,{}))
                self.assertEqual(self.finish(row)['attention'],alert)
            self.assertEqual(send.call_count,3)
            proof['channel']='mailbox'
            health=self.finish(self.check(self.dispatch.links[self.key]))
            self.assertTrue(health['verified'])
            self.assertFalse(health['attention'])

    def test_restart_requires_new_challenge_and_no_changed_id_delivery(self):
        import time
        self.info.update(exchanges={'QA':dict(reference='abc',at=time.time(),channel='mailbox')})
        with patch.object(connections,'challenge',return_value=dict(verified=True)) as send:
            previous=dict(instance='old',reference='abc',verified=True)
            self.assertTrue(self.check(previous)['verified'])
            self.identity['QA'].update(verified=False,status='Session ID mismatch')
            self.assertFalse(self.check(previous)['verified'])
            send.assert_called_once()

    def test_paused_or_replaced_while_testing(self):
        self.agent['engineering']['members']['QA']=dict(socket='other')
        self.assertFalse(self.finish(dict(verified=True))['verified'])

    def test_challenge_requires_exact_challenge_even_for_terminal(self):
        with patch.object(w,'request'),patch.object(w,'unwrap',return_value=dict(
                channel='terminal',challenge='stale',acknowledged=True)):
            result=connections.challenge(self.target,'t','QA','abc','host')
            self.assertFalse(result.get('terminal_proof'))
            self.assertFalse(result['verified'])

    def test_slow_team_does_not_block_another_team(self):
        import threading
        self.dispatch.team_checks={}
        wait=threading.Event()
        slow=connections.verification_pool(self.dispatch,'first')
        try:
            for _ in range(2):slow.submit(wait.wait,5)
            fast=connections.verification_pool(self.dispatch,'second')
            self.assertEqual(fast.submit(lambda:'ready').result(timeout=2),'ready')
        finally:
            wait.set()
            connections.finish_links(self.dispatch)
        self.assertFalse(self.dispatch.team_checks)

    def test_planner_restart_does_not_duplicate_live_terminal_probe(self):
        self.info['terminal_status']['QA']='Message submitted · awaiting terminal reply'
        with patch.object(connections,'challenge') as send:
            result=self.check({})
            self.assertFalse(self.finish(result)['attention'])
            self.assertEqual(result['state'],'Exchange in progress')
            send.assert_not_called()
