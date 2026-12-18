"""No network or live AI calls. Regression coverage for sprint maintenance and recovery."""
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
from types import SimpleNamespace
import unittest,sys,time,tempfile,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_programme_v3 as fixture
import backlog_maintenance as bm
import connections,execution,programme_manager as pm,estimate_worker as worker


class Maintenance(unittest.TestCase):
    def setUp(self):
        f=self.f=fixture.Programme()
        f.setUp()
        self.addCleanup(f.doCleanups)
        b=self.b=f.b
        b.update(activity=[],version=1)
        card=b['stories'][0]
        card.update(status='Done',backlog_followups={'item':dict(id='item',title='Bind client identity',status='Open')})
        b['stories'].append(dict(card,id='other',title='Other export',backlog_followups={
            'copy':dict(id='copy',title='Confirm client identity',status='Open')}))
        b['execution']['autonomy']['scope']=bm.v.autonomy.fingerprint(b)
        f.enable()
        b['execution']['messages']['previous']=dict(reply='The export needs expiry coverage.',answered=pm.pi.now(),note='Check')
        execution.ask_po(b,'Consolidate duplicate follow-ups and create missing backlog items.',maintenance=(f.s,f.store))
        key,self.m=list(b['execution']['messages'].items())[-1]
        self.e=dict(id=b['id'],kind='sprint_chat',version=key)
        self.add=dict(op='add',story='task',title='Add expiry coverage',owner='QA',description='Check expiry before export',
                      acceptance='Expired requests are rejected',source='chat/previous',quote='The export needs expiry coverage.')
        self.merge=dict(op='merge',story='task',keep='item',duplicate='copy',owner='Dev',same_outcome=True,
                        description='Check client identity',acceptance='Reject mismatched clients')
    def test_roundtrip(self):
        f=self.f
        before=deepcopy(self.b['approvals'])
        pkt=execution.payload(f.s,'north',self.e)
        self.assertEqual(pkt['allowed'],['add','merge'])
        self.assertTrue(pkt['read_only'])
        execution.accept(f.s,'north',self.e,dict(reply='Draft',edits=[self.merge,self.add,self.add]),[],store=f.store)
        first,second=self.b['stories']
        self.assertEqual(len(first['backlog_followups']),2)
        self.assertEqual(second['backlog_followups']['copy']['merged_into'],'item')
        self.assertEqual(self.b['approvals'],before)
        self.assertTrue(all(s['status']=='Done' for s in self.b['stories']))
        self.assertEqual(list(self.b['execution']['messages'].values())[-1]['maintenance_result'],
                         'Backlog updated · 1 added · 1 consolidated · No work scheduled.')
    def test_atomic(self):
        before=deepcopy(self.b['stories'])
        for overrides in [dict(owner='unknown'),dict(story='third'),dict(quote='Invented expiry coverage.'),dict(source='chat/unknown')]:
            bm.apply(self.f.s,self.b,self.m,dict(edits=[self.merge,dict(self.add,**overrides)]),self.f.store)
            self.assertEqual(before,self.b['stories'])
    def test_paused_or_changed(self):
        self.f.store['teams']['north']['paused']=True
        for _ in range(2):
            self.assertIn('unchanged',bm.apply(self.f.s,self.b,self.m,dict(edits=[self.add]),self.f.store))
            self.f.store['teams']['north']['paused']=False
            self.b['execution']['channel']['reference']='replacement'
    def test_read_only(self):
        for text in ('Review backlog follow-ups','Do not add follow-ups','Simulation only. Add follow-ups.',
                     'What if we merge duplicate follow-ups?', 'Record only. Do not create follow-ups.'):
            self.assertFalse(bm.intent(text))
    def test_interim_then_full(self):
        f=self.f
        other=f.board('south')
        f.s['boards'].append(other)
        q=dict(question='Outlook?',teams={})
        for b in f.s['boards']:
            name=b['team']
            q['teams'][b['id']]=dict(team=name,name=name)
            b['execution']['messages']['p']=dict(portfolio_for='p',note=q['question'],channel=name,reference=name+'-po')
        m=self.b['execution']['messages']['p']
        m.update(reply='Private answer',answered=pm.pi.now())
        view=lambda:pm.portfolio_view(f.s,f.store,'p',q)['interim']
        self.assertEqual(len(view()),2)
        self.assertNotIn('Private answer',str(view()))
        other['execution']['channel']['reference']='changed'
        self.assertEqual(len(view()),1)
        other['execution']['channel']['reference']='south-po'
        other['execution']['messages']['p'].update(reply='Received',answered=pm.pi.now())
        self.assertFalse(view())
        self.assertTrue(pm.portfolio_ready(f.s,f.store,'p',q))


class Recovery(unittest.TestCase):
    def test_safe_errors(self):
        for text,reason in [('ECONNRESET','Relay network unavailable'),('HTTP 429','Usage limit reached'),
                            ('unknown option','Relay configuration error'),('unauthorized','Claude sign-in required')]:
            self.assertEqual(worker.relay_failure(SimpleNamespace(stdout='',stderr=text,returncode=1)),reason)
    def test_recheck_identity(self):
        listed=dict(sessionId='123',name='blue',cwd='/project')
        bot=dict(session='123',cli='claude',cwd='/project')
        job=dict(team='alpha',member='blue',board='b',round_id='r',operation='terminal',kind='channel_probe',payload=dict(challenge='a'*32))
        with tempfile.TemporaryDirectory() as tmp,patch.object(worker.Claude,'discover',side_effect=[[listed],[dict(listed,sessionId='changed')]]),patch.object(worker.subprocess,'run') as relay:
            # Supply a local reply log so the probe reaches the second identity check.
            log=Path(tmp)/'session.jsonl'
            log.touch()
            with patch.object(worker,'response_log',return_value=log):
                with self.assertRaisesRegex(ValueError,'mismatch'):worker.live_delivery(bot,job,Path(tmp),1)
            relay.assert_not_called()
    def test_terminal_nonce(self):
        bot=dict(session='123',cli='claude',cwd='/project')
        job=dict(team='alpha',member='blue',board='b',round_id='r',operation='terminal',kind='channel_probe',payload=dict(challenge='a'*32))
        with tempfile.TemporaryDirectory() as td,patch.object(worker.Claude,'discover',return_value=[dict(sessionId='123',name='blue',cwd='/project')]),patch.object(worker.subprocess,'run') as relay:
            with patch.object(worker,'response_log',return_value=Path(td)),patch.object(worker,'terminal_response',return_value=({'challenge':'a'*32},10)):
                relay.return_value=SimpleNamespace(stdout='{"message":{"content":[{"type":"tool_use","name":"SendMessage","id":"c"},{"type":"tool_result","tool_use_id":"c"}]}}',returncode=0)
                answer=worker.live_delivery(bot,job,Path(td),1)
                self.assertEqual(answer['channel'],'terminal')
                self.assertNotIn('a'*32,relay.call_args.kwargs['input'])
                self.assertNotIn('--resume',relay.call_args.args[0])

    def test_recovery_respects_existing_retry_limit(self):
        import po_monitor
        record=dict(problem='Relay process failed',next=time.time()+40,attempts=1,failure=True)
        link=dict(reference='paired',verified=True,at=pm.pi.now())
        self.assertTrue(po_monitor.recovered_enquiry(record,link,'paired'))
        self.assertFalse(po_monitor.recovered_enquiry(record,link,'other'))
        self.assertFalse(po_monitor.recovered_enquiry(dict(record,exhausted=True),link,'paired'))
        self.assertFalse(po_monitor.recovered_enquiry(record,dict(link,verified=False),'paired'))

    def test_terminal_reply_stays_read_only(self):
        d=SimpleNamespace(link_tests={},service=dict(agents={'t':dict(engineering=dict(members={'a':dict(socket='local')}))}),
                          links={},link_due={})
        from concurrent.futures import Future
        f=Future()
        f.set_result(dict(state='Terminal reply only',terminal_proof=True,at=pm.pi.now(),verified=False))
        d.link_tests[('t','a')]=f
        connections.finish_links(d)
        health=connections.health(d,'t','a')
        self.assertTrue(health['read_only'])
        self.assertFalse(health['verified'])
        self.assertFalse(health['attention'])
