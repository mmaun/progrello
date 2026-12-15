import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent.resolve()))
import execution as ex
import po_monitor as monitor
from datetime import datetime

class Delivery(unittest.TestCase):
    def setUp(self):
        self.today=datetime.now(ex.LONDON).date().isoformat()
        self.b=dict(id='b',team='team',start='2001-01-01',end='2099-01-01',started='2001-01-01T00:00:00+00:00',
            phase='started',plan=dict(goal='Example'),approvals=dict(goal=1,scope=1,capacity=1),
            stories=[dict(id=k,title=k,owner=k,status='To do',start=self.today) for k in ['one','two']]+[dict(status='Deferred')],
            version=0,activity=[],holds=['No release'])
        self.state=dict(boards=[self.b])
        self.assertTrue(ex.activate(self.b))
        ex.sync('team',self.state,[],self.today)
    def jobs(self):
        return list(ex.jobs('team',self.state,self.today))
    def handoff(self,event):
        ex.accept(self.state,'team',event,dict(instructions=dict(one='Review scope',two='Review dates')),[])
    def reply(self,event,n,status='In progress',artifact=''):
        answer=dict(yesterday='None',today='Assessing scope',blockers='None',
            stories={n:dict(acknowledged=True,status=status,artifact=artifact,note='Draft test matrix')})
        ex.accept(self.state,'team',event,answer,[])
    def test_routing(self):
        self.assertFalse(ex.activate(self.b))
        self.assertFalse(list(ex.jobs('other',self.state,self.today)))
        self.assertFalse(list(ex.jobs('team',self.state,'2100-01-01')))
        self.handoff(self.jobs()[0])
        one,two=self.jobs()
        self.assertNotEqual(monitor.event_id(one),monitor.event_id(two))
        self.assertEqual([x['id'] for x in ex.payload(self.state,'team',one)['stories']],['one'])
        with self.assertRaises(ValueError):self.reply(one,'two')
        with self.assertRaises(ValueError):self.reply(one,'one','Done')
        self.reply(one,'one')
        self.assertEqual(self.b['stories'][0]['status'],'To do')
        self.reply(two,'two',artifact='A detailed acceptance test case with inputs and observed expected results')
        self.assertEqual(self.b['stories'][1]['status'],'In progress')
        self.assertEqual(self.b['holds'],['No release'])
        ex.accept(self.state,'team',self.jobs()[0],dict(summary='Two replies',blockers='None',delays='None',next='Review'),[])
        self.assertFalse(self.jobs())
    def test_ceremony(self):
        c=dict(at=ex.pi.now(),stage='collecting',kind='standup',id='d',ceremony=dict(date=self.today,type='daily-scrum',title='Daily Scrum'),replies={})
        runs=[dict(id='r',team='team',checkins=[c],people=[dict(id=n,name=n,role='Product Owner' if n=='PO' else 'Engineer') for n in ['one','two','PO']])]
        self.assertTrue(ex.sync('team',self.state,runs,self.today))
        self.assertFalse(ex.sync('team',self.state,runs,self.today))
        self.handoff(self.jobs()[-1])
        for ev in self.jobs()[1:]:self.reply(ev,ev['member'],'To do')
        ex.accept(self.state,'team',self.jobs()[-1],dict(summary='Daily',blockers='None',delays='None',next='Verify'),runs)
        self.assertTrue(ex.publish(self.state,runs))
        self.assertEqual(c['stage'],'reported')
        self.assertFalse(ex.publish(self.state,runs))
        self.assertEqual(len(c['replies']),2)

    def test_offline_confirmation_and_resume(self):
        self.handoff(self.jobs()[0])
        for job in self.jobs():
            ex.issue(self.state,'team',job,'Delivery connector update required')
        for ev in self.jobs():
            if ev['kind']=='assignment_check':
                self.assertEqual(ex.payload(self.state,'team',ev)['operation'],'readiness')
                ex.accept(self.state,'team',ev,dict(basis='Planning only',blockers='No access'),[])
        first,second,summary=self.jobs()
        self.assertTrue(summary['partial'])
        ex.accept(self.state,'team',summary,dict(summary='Partial',next='Upgrade '*200,delays='Unknown',blockers='Connection '*200),[])
        self.assertEqual(self.jobs(),[first,second])
        self.reply(first,'one','To do')
        self.reply(second,'two','Blocked')
        self.assertNotEqual(monitor.event_id(summary),monitor.event_id(self.jobs()[0]))
        self.assertEqual(self.b['stories'][1]['status'],'Blocked')

    def test_stale_and_future(self):
        self.handoff(self.jobs()[0])
        a,b=self.jobs()
        self.b['stories'][0]['start']='2099-01-01'
        self.b['stories'][1].update(status='Done',updated=ex.pi.now())
        self.reply(a,'one',artifact='Actual response text '*10)
        self.reply(b,'two',artifact='Actual response text '*10)
        self.assertEqual([s['status'] for s in self.b['stories']],['To do','Done','Deferred'])

    def test_worker_protocol(self):
        from unittest.mock import patch
        import estimate_worker as w
        from tempfile import TemporaryDirectory
        self.handoff(self.jobs()[0])
        ev=self.jobs()[0]
        cfg=dict(teams=dict(team=dict(one=dict(session='s',cli='test',cwd='.'))))
        job=ex.payload(self.state,'team',ev)
        self.assertTrue(w.handle(cfg,dict(operation='ping',team='team'))['delivery'])
        with TemporaryDirectory() as tmp,patch.object(w.Claude,'discover',return_value=[]),patch.object(w.Claude,'run',return_value=dict(today='Testing')) as invoke:
            for _ in range(2):
                result=w.rpc(cfg,w.envelope(job,'same-id'),Path(tmp))
                self.assertEqual(w.unwrap(result,job,'same-id')['today'],'Testing')
            invoke.assert_called_once()

    def test_owner_lists(self):
        self.assertEqual(ex.update_text(['One','Two']), 'One\nTwo')
        self.assertEqual(ex.update_text([]),'None reported')
        with self.assertRaises(ValueError):ex.update_text([dict(status='Done')])
        self.handoff(self.jobs()[0])
        first=self.jobs()[0]
        ex.accept(self.state,'team',first,dict(yesterday=['Checked scope'],today=['Waiting for review'],
                  blockers=['Pending review'],stories={'one':dict(acknowledged=True,status='To do',
                  note='Review pending',artifact='Draft only')}),[])
        r=self.b['execution']['rounds']['start']
        self.assertEqual(r['replies']['one']['blockers'],'Pending review')
        self.assertEqual(self.b['stories'][0]['status'],'To do')

    def test_terminal_handoff(self):
        self.handoff(self.jobs()[0])
        for ev in self.jobs():self.reply(ev,ev['member'],'To do')
        ex.accept(self.state,'team',self.jobs()[0],dict(summary='Report',blockers='None',delays='None',next='Review'),[])
        self.assertTrue(ex.request_terminal(self.b))
        self.assertFalse(ex.request_terminal(self.b))
        self.assertEqual(len(self.jobs()),2)
        for ev in self.jobs():
            self.assertTrue(ex.payload(self.state,'team',ev)['live_required'])

    def test_terminal_pin_and_receipt(self):
        import estimate_worker as w,json
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from types import SimpleNamespace
        bot=dict(cli='claude',session='123',cwd='/example')
        listed=dict(sessionId='123',name='one',cwd='/example')
        self.handoff(self.jobs()[0])
        job=ex.payload(self.state,'team',self.jobs()[0])
        with TemporaryDirectory() as tmp,patch.object(w.Claude,'discover') as discover,patch.object(w.subprocess,'run') as run:
            for entries in ([],[listed,listed],[dict(listed,cwd='/wrong')],[dict(listed,sessionId='mismatch')]):
                discover.return_value=entries
                with self.assertRaises(ValueError):w.live_delivery(bot,job,Path(tmp),1)
            run.assert_not_called()
            discover.return_value=[listed]
            def send(args,**kw):
                self.assertNotIn('--resume',args)
                self.assertNotIn(job['instruction'],kw['input'])
                self.assertIn('separate messaging address',kw['input'])
                self.assertNotIn('expected local session ID starts',kw['input'])
                root=next(Path(tmp).glob('live-*'))
                (root/'reply.json').write_text(json.dumps(dict(stories={'one':{}})))
                return SimpleNamespace(returncode=0,stdout='{"result":"SENT"}')
            run.side_effect=send
            for _ in range(2):
                self.assertTrue(w.live_delivery(bot,job,Path(tmp),1)['live_terminal'])
            run.assert_called_once()

    def test_relay_receipts(self):
        import estimate_worker as w,json
        def line(**kw):return json.dumps(dict(message=dict(content=[kw])))
        call=line(type='tool_use',name='SendMessage',id='call')
        self.assertEqual(w.relay_status('{"result":"SENT"}'),'No SendMessage call observed')
        self.assertEqual(w.relay_status(call+'\n'+line(type='tool_result',tool_use_id='call',is_error=True)),'Peer message rejected')
        self.assertIn('awaiting',w.relay_status(call+'\n'+line(type='tool_result',tool_use_id='call',content='Delivered')))

    def test_delivery_chat(self):
        self.assertEqual(ex.midpoint(dict(start='2026-12-13',end='2026-12-24')),'2026-12-18')
        ex.ask_po(self.b,'Any progress?')
        event=self.jobs()[0]
        self.assertEqual(event['kind'],'sprint_chat')
        self.assertEqual(ex.payload(self.state,'team',event)['question'],'Any progress?')
        with self.assertRaises(ValueError):ex.payload(self.state,'other',event)
        ex.accept(self.state,'team',event,dict(reply='Waiting for evidence.'),[])
        self.assertEqual(self.b['holds'],['No release'])
        self.assertEqual(self.jobs()[0]['kind'],'handoff')
        ex.ask_po(self.b,'What is missing?')
        self.assertEqual(ex.payload(self.state,'team',self.jobs()[0])['history'][0]['reply'],'Waiting for evidence.')
        self.assertTrue(ex.ask_po(self.b,'Midpoint',mid=True))
        self.assertFalse(ex.ask_po(self.b,'Midpoint',mid=True))
        self.b['phase']='review'
        with self.assertRaises(ValueError):ex.ask_po(self.b,'No')
