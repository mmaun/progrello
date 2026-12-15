import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import coordination as cm
import execution
import autonomy
import po_channel


class Coordination(unittest.TestCase):
    def setUp(self):
        self.day=day=datetime.now(execution.LONDON).date().isoformat()
        self.b=b=dict(team='blue',phase='started',started=day,activity=[],version=1,
            id='s',start=day,end=day,plan=dict(goal='Example',members={'Dev':{}}),
            approvals=dict(goal=True,scope=True,capacity=True),execution=dict(rounds={'start':dict(report='sent')}),
            stories=[dict(id='A',status='In review',title='Example',owner='Dev',start=day,end=day,acceptance='Verified')])
        self.state=dict(boards=[b])
        autonomy.toggle(b,True,day)
        self.a=a=b['execution']['autonomy']
        self.c=c=a['cycles'][a['current']]
        c['phase']='waiting'
        self.clock=datetime.fromisoformat(c['at']).timestamp()

    def tick(self,minutes,config=None):
        return cm.maintain(self.state,'blue',config or {},self.day,self.clock+minutes*60)

    def test_no_polling_turns_or_duplicate_reminders(self):
        self.tick(0)
        self.assertFalse(self.tick(2))
        self.assertFalse(self.a['refresh'])
        self.tick(30)
        self.assertTrue(self.a['manual_review'])
        self.a['refresh']=False
        self.tick(60)
        self.a['refresh']=False
        self.tick(90)
        self.assertFalse(self.a['refresh'])
        self.assertEqual(self.b['execution']['monitor']['probes'],2)
        self.assertIn('No progress',self.b['execution']['monitor']['diagnosis'])

    def test_team_intervals_and_pause(self):
        cm.configure(self.state,'blue',dict(check='3',stall='15'))
        self.assertEqual(cm.settings(self.state,'green')['stall'],30)
        with self.assertRaises(ValueError):cm.configure(self.state,'blue',dict(check=30,stall=1))
        self.tick(15)
        self.assertTrue(self.a['refresh'])
        self.a.update(enabled=False,refresh=False)
        self.tick(90)
        self.assertFalse(self.a['refresh'])

    def test_automatic_pairing_is_idempotent(self):
        config=dict(po_terminal=dict(socket='example',role='PO'))
        with patch.object(po_channel.worker,'request',side_effect=[
            dict(live_terminal=True,relay_version=5,po_outbox=True),dict(PO=dict(verified=True,reference='test'))]) as send:
            self.tick(0,config)
            self.tick(6,config)
            self.assertEqual(send.call_count,2)
        self.assertEqual(next(execution.jobs('blue',self.state,self.day))['kind'],'po_link')

    def test_reconnect_does_not_switch_sessions(self):
        x=self.b['execution']
        x['channel']=dict(reference='trusted',problem='missing')
        with patch.object(po_channel.worker,'request',side_effect=[
            dict(live_terminal=True,relay_version=5,po_outbox=True),dict(PO=dict(verified=True,reference='other'))]):
            self.tick(0,dict(po_terminal=dict(socket='example')))
        self.assertEqual(x['channel']['reference'],'trusted')
        self.assertIn('Pairing changed',x['monitor']['connection_issue'])

    def test_forecast_preserves_commitment(self):
        scope=autonomy.fingerprint(self.b)
        cm.reconcile(self.state,self.b,dict(forecasts=[dict(story='A',end='2099-01-01',evidence='Estimate')]),self.day)
        self.assertEqual(self.b['execution']['forecasts']['A']['end'],'2099-01-01')
        self.assertEqual(autonomy.fingerprint(self.b),scope)

    def test_support_window_dedup_and_read_only(self):
        self.tick(0)
        slot=dict(member='QA',story='A',start='2099-01-01',end='2099-01-01')
        request=dict(consults=[dict(member='QA',story='A',question='Review test gaps')])
        with patch.object(cm,'roster_context',return_value=({'QA':'Tester'},[slot],{})):
            cm.reconcile(self.state,self.b,request,self.day)
            self.assertNotIn('consults',self.b['execution'])
            slot.update(start=self.day,end=self.day)
            for i in range(2):cm.reconcile(self.state,self.b,request,self.day)
        jobs=list(execution.jobs('blue',self.state,self.day))
        self.assertEqual(len(jobs),1)
        payload=execution.payload(self.state,'blue',jobs[0])
        self.assertTrue(payload['read_only'])
        self.assertFalse(payload['release'])
        execution.accept(self.state,'blue',jobs[0],dict(reply='Needs review'),[])
        self.tick(1)
        self.assertTrue(self.a['refresh'])
        self.assertEqual(self.b['stories'][0]['owner'],'Dev')

    def test_evidence_interrupt_and_no_busy_duplicate(self):
        self.tick(0)
        self.c['phase']='auto_review'
        self.b['execution']['channel']=dict(received='one')
        self.tick(1)
        self.assertFalse(self.a['refresh'])
        self.c['phase']='waiting'
        self.tick(6)
        self.assertTrue(self.a['refresh'])
        self.a['refresh']=False
        self.tick(11)
        self.assertFalse(self.a['refresh'])

    def test_only_new_scoped_terminal_reports(self):
        import tempfile,json,terminal_reports as tr
        ch=dict(role='PO',id='abc',report_session='trusted')
        row=dict(type='assistant',sessionId='trusted',cwd='/demo',uuid='one',timestamp=cm.pi.now(),
                 message=dict(role='assistant',content=[dict(type='text',text='PROGRELLO-abc update Verified')]))
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'report'
            p.write_text(json.dumps(row)+'\n')
            with patch.object(tr,'source',return_value=(p,dict(session='trusted',cwd='/demo'))):
                tr.begin({},self.b,ch)
                with p.open('a') as f:
                    for change in [dict(type='user'),dict(isSidechain=True),dict(sessionId='wrong'),
                                   dict(cwd='/wrong'),dict(message=dict(role='assistant',content=[dict(type='text',text='PROGRELLO-xyz update Other')])),{}]:
                        f.write(json.dumps(dict(row,**change))+'\n')
                msgs=tr.read({},self.b,ch)
                self.assertEqual([m['text'] for m in msgs],['Verified'])
                self.assertFalse(tr.read({},self.b,ch))
                ch['report_session']='wrong'
                with self.assertRaises(ValueError):tr.read({},self.b,ch)

    def test_date_requires_explicit_current_forecast(self):
        day=self.day
        self.b['end']='2099-12-31'
        self.a['scope']=autonomy.fingerprint(self.b)
        cm.reconcile(self.state,self.b,dict(forecasts=[dict(story='A',end='2099-01-01',evidence='New date')]),day)
        body=dict(story='A',action='accept_forecast',forecast='2099-01-02')
        with self.assertRaises(ValueError):cm.resolve_date(self.b,body,day)
        self.assertEqual(self.b['stories'][0]['end'],day)
        cm.resolve_date(self.b,dict(body,forecast='2099-01-01'),day)
        self.assertEqual(self.b['stories'][0]['end'],'2099-01-01')
        self.assertEqual(self.a['scope'],autonomy.fingerprint(self.b))
        with self.assertRaises(ValueError):cm.resolve_date(self.b,dict(body,forecast='2099-01-01'),day)

    def test_activity_requires_fresh_same_round_file(self):
        import tempfile,json,hashlib,terminal_reports as tr
        with tempfile.TemporaryDirectory() as tmp:
            bot=dict(peer="Dev",session="one")
            job=dict(id='s',member='Dev')
            digest=hashlib.sha256(json.dumps(['blue','s','round','Dev','one']).encode()).hexdigest()
            work=Path(tmp)/'receipts'/('live-'+digest)/'work'
            work.mkdir(parents=True,mode=0o700)
            with patch.object(tr,'host',return_value=(Path(tmp).resolve(),bot)):
                f=work/'draft'
                f.write_text('example')
                when=f.stat().st_mtime
                self.assertTrue(tr.recent_work({},'blue',job,'round',when))
                self.assertFalse(tr.recent_work({},'blue',job,'other',when))
                self.assertFalse(tr.recent_work({},'blue',job,'round',when+301))
