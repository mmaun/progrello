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

    def test_scoped_recovery_requires_matching_receipt(self):
        import terminal_reports as tr
        b=self.b
        x=b['execution']
        ch=x['channel']=dict(id='abc',reference='verified',role='PO',report_session='p',at=cm.pi.now())
        stamp=datetime.fromisoformat(ch['at']).timestamp()
        row=dict(uuid='u',message=dict(role='user',content='Please send this to Progrello'))
        tr.remember(row,ch,stamp)
        self.assertNotIn('send this',str(ch))
        po_channel.recover(b,ch,stamp+44)
        self.assertFalse(x.get('messages'))
        po_channel.recover(b,ch,stamp+46)
        po_channel.recover(b,ch,stamp+47)
        self.assertEqual(len(x['messages']),1)
        r=next(iter(x['messages'].values()))
        self.assertIn(ch['last_intent'],po_channel.sync_task(ch,r))
        msg=dict(team='blue',board='s',kind='update',role='PO',at=stamp,id='a'*24,text='Unrelated')
        po_channel.receive(b,ch,msg)
        self.assertIn('pending',ch)
        msg.update(id='b'*24,text='Ref '+ch['last_intent']+' Please review')
        self.assertTrue(po_channel.receive(b,ch,msg))
        self.assertFalse(po_channel.receive(b,ch,msg))
        self.assertNotIn('pending',ch)
        tr.remember(row,ch,stamp)
        self.assertNotIn('pending',ch)
        self.assertFalse(x.get('reviews'))

    def test_recovery_exhaustion_and_pairing(self):
        ch=dict(id='abc',role='PO',report_session='p',reference='verified',pending=dict(token='x',at=100,attempts=0))
        self.b['execution']['channel']=ch
        self.assertFalse(po_channel.reminder(self.b,{},'PO','other'))
        for now in (160,300):
            po_channel.recover(self.b,ch,now)
            job=self.b['execution']['messages'][ch['pending']['job']]
            job['answered']=cm.pi.now()
            with self.assertRaises(ValueError):po_channel.sync_task(dict(ch,id='other'),job)
        po_channel.recover(self.b,ch,500)
        self.assertTrue(ch['pending']['failed'])
        self.assertEqual(ch['pending']['attempts'],2)

    def test_earlier_start_is_scoped(self):
        from datetime import timedelta
        b=self.b
        tomorrow=(datetime.fromisoformat(self.day)+timedelta(days=1)).date().isoformat()
        b['end']=tomorrow
        story=b['stories'][0]
        story.update(status='To do',start=tomorrow,end=tomorrow)
        self.a['scope']=autonomy.fingerprint(b)
        body=dict(story='A',member='Dev',question='Is an earlier start feasible?',start=self.day,
                  action='advance_start',reason='Confirmed')
        with patch.object(cm,'roster_context',return_value=({'Dev':'Engineer'},[],{})):
            cm.ask_member(self.state,b,body,self.day)
            cm.ask_member(self.state,b,body,self.day)
        key,=b['execution']['consults']
        body['confirmation']=key
        with self.assertRaises(ValueError):cm.resolve_date(b,body,self.day)
        b['execution']['consults'][key]['reply']='Available'
        cm.resolve_date(b,body,self.day)
        self.assertEqual((story['start'],story['end']),(self.day,tomorrow))
        self.assertEqual(self.a['scope'],autonomy.fingerprint(b))

    def test_multiple_direct_requests_do_not_overwrite_or_cross_confirm(self):
        import terminal_reports as tr
        ch=dict(id='x',reference='paired',role='PO',at=cm.pi.now())
        stamp=datetime.fromisoformat(ch['at']).timestamp()
        for uid in ['a','b']:
            tr.remember(dict(uuid=uid,message=dict(role='user',content='Just send this to Progrello')),ch,stamp)
        first=ch['pending']['token']
        self.assertNotEqual(first,ch['last_intent'])
        m=dict(team='blue',board='s',kind='update',role='PO',at=stamp,id='b'*24,text='Second',parent=ch['last_intent'])
        po_channel.receive(self.b,ch,m)
        self.assertEqual(ch['pending']['token'],first)
        self.assertFalse(ch['queued_intents'])
        po_channel.receive(self.b,ch,dict(m,id='a'*24,parent=first,text='First'))
        self.assertNotIn('pending',ch)

    def test_early_work_needs_owner_po_and_clear_dependencies(self):
        from datetime import timedelta
        b=self.b
        s=b['stories'][0]
        day=self.day
        later=(datetime.fromisoformat(day)+timedelta(days=1)).date().isoformat()
        b['end']=later
        s.update(status='To do',start=later,end=later)
        self.a['scope']=autonomy.fingerprint(b)
        b['holds']=['Review required']
        self.assertFalse(cm.early_candidate(b,s,day))
        b['holds']=[]
        with patch.object(cm,'roster_context',return_value=({'Dev':'Engineer'},[],{})):
            cm.reconcile(self.state,b,dict(early_starts=[dict(story='A',evidence='Dependencies cleared')]),day)
        self.assertFalse(cm.advance_ready(b,day))
        job=next(execution.jobs('blue',self.state,day))
        execution.accept(self.state,'blue',job,dict(reply='Capacity confirmed',can_start=True),[])
        self.assertTrue(cm.advance_ready(b,day))
        self.assertEqual((s['start'],s['end']),(day,later))
        self.assertEqual(b['activity'][-1]['actor'],'Progrello')

    def test_final_independent_findings_are_scoped(self):
        self.c['results']['A']=dict(at='v2',revision=True,files=['tests'],review='Ready')
        req=dict(member='QA',date=self.day,story='A',review=True,scope=self.a['scope'],at=cm.pi.now(),
                 submission='v2',recipient_ref='verified')
        self.b['execution']['consults']={'check':req}
        event=dict(kind='peer_review',id='s',version='check',member='QA',story='A')
        execution.accept(self.state,'blue',event,dict(reply='One remaining gap',findings=[
            dict(priority='P0',title='No validation'),dict(priority='P3',title='Clarify labels')]),[])
        story=self.b['stories'][0]
        self.assertEqual(story['status'],'Blocked')
        self.assertEqual(len(story['backlog_followups']),1)
        self.assertFalse(cm.consult_valid(self.b,dict(req,submission='v1'),self.day))

    def test_preparation_and_handover_are_separate_from_review(self):
        day=self.day
        b=self.b
        slot=dict(member='QA',story='A',start='2099-01-01',end='2099-01-02')
        self.c['results']['A']=dict(at=cm.pi.now(),files=['tests'],review='Ready')
        with patch.object(cm,'roster_context',return_value=({'Dev':'Engineer','QA':'Tester'},[slot],{})):
            cm.prepare(self.state,b,day)
            jobs=list(execution.jobs('blue',self.state,day))
            self.assertEqual(len(jobs),2)
            for j in jobs:
                p=execution.payload(self.state,'blue',j)
                self.assertTrue(p['read_only'])
                self.assertFalse(p['release'])
                execution.accept(self.state,'blue',j,dict(reply='Evidence summary'),[])
            cm.prepare(self.state,b,day)
            j,=execution.jobs('blue',self.state,day)
            p=execution.payload(self.state,'blue',j)
            self.assertEqual(p['handover'],'Evidence summary')
            self.assertFalse(p['artifacts'])
            self.assertEqual(j['member'],'QA')

    def test_reviewer_receives_previous_and_current_revision_only(self):
        b=self.b
        x=b['execution']
        for at,owner in [('one','Dev'),('two','Dev'),('other','Someone'),('three','Dev')]:
            self.a['cycles'][at]=dict(results={'A':dict(owner=owner,at=at,workspace='/work/'+at)})
        x['consults']={'q':dict(story='A',availability=True,member='Lead',reply='Reviewer confirmed')}
        r=dict(date=self.day,scope=self.a['scope'],story='A',member='QA',question='Check receipt',packet='Evidence',
               window=[self.day,self.day],review=False)
        p=cm.consultation(b,r,self.day)
        self.assertEqual([v['workspace'] for v in p['context']['revisions']],['/work/two','/work/three'])
        self.assertEqual(p['context']['coordination'][0]['reply'],'Reviewer confirmed')
        self.assertIn('No formal review',p['task'])
