from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime,timedelta,timezone
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import followup as f
import authority
import autonomy
import coordination
import decision_sync as sync
import execution
import sprints
import triage


class FollowUp(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.x=dict(channel=dict(id='pair',reference='pin',received='r',role='PO',at='2000'),
                    inbound={},messages={},autonomy=dict(enabled=True))
        self.b=dict(id='b',team='t',started=True,start='2000',end='2099',phase='started',
            approvals={k:True for k in sprints.APPROVALS},plan=dict(members=['Lead'],goal='Demo'),
            stories=[dict(id='one',title='Registration security',owner='Lead',status='In review')],execution=self.x)
        self.x['autonomy']['scope']=autonomy.fingerprint(self.b)
        self.roster={'Lead':'Engineering','Member 1':'Architect','Member 2':'Quality'}
        p=patch('coordination.roster_context',return_value=(self.roster,[],{}))
        p.start()
        self.addCleanup(p.stop)
        self.dispatch=SimpleNamespace(links={('t',k):dict(verified=True,reference='pin') for k in [*self.roster,'PO']})
        self.policy=(dict(rules=authority.DEFAULT),None)
        self.a=dict(kind='information',evidence=['story/one'])
        self.review='Contact Architect and Quality to confirm reviewer availability for registration.'
        self.status='Contact Engineering directly for status of registration security.'

    def add(self,k,text):
        self.x['inbound'][k]=dict(text=text,at=self.now.isoformat(),channel='pair',reference='pin',kind='question')

    def tick(self,k='m',seconds=0,enabled=True):
        f.advance({},self.b,k,self.a,self.dispatch,self.policy,self.now+timedelta(seconds=seconds),enabled)

    def test_record_and_rewording(self):
        self.add('before','Governance test only. Should the monthly development budget rise by 90 pounds for a namespace?')
        sync.append(self.b,'before','simulated','Founder','choice',self.now.isoformat(),'Record only','Approve')
        self.add('m','Should we increase our monthly dev allowance by £90 for a namespace? Governance simulation only.')
        self.a.update(kind='decision',evidence=['decision/before'])
        self.tick()
        case=self.x['manager_cases']['m']
        self.assertEqual(case['source'],'before')
        self.assertIn('Approve',case['answer'])
        self.assertIn(self.now.isoformat(),case['answer'])
        self.assertFalse(f.receipt(sync.record(self.x,'before'))['authority_granted'])
        for change in ('£91','€90'):
            self.assertIsNone(f.prior(self.b,'m',self.x['inbound']['m']['text'].replace('£90',change),self.a))
        self.assertIsNone(f.prior(self.b,'m',self.x['inbound']['m']['text'].split('?')[0],self.a))
        self.assertFalse(self.x.get('consults'))

    def test_status_exact_owner_and_binding(self):
        self.add('m',self.status)
        self.a['recipient']='Lead'
        self.tick()
        self.tick()
        row,=self.x['consults'].values()
        self.assertEqual(row['member'],'Lead')
        self.assertEqual(row['recipient_ref'],'pin')
        payload=coordination.consultation(self.b,row,row['date'])
        self.assertTrue(payload['read_only'])
        self.assertFalse(payload['release'])
        self.assertEqual(payload['subject'],'Registration security')
        self.x['channel']['reference']='other'
        self.assertFalse(coordination.consult_valid(self.b,row,row['date']))

    def test_paired_lookup_returns_only_same_board(self):
        self.add('m','Has the founder previously approved a budget for this team?')
        self.tick()
        self.tick()
        r,=self.x['messages'].values()
        self.assertTrue(r['manager_notice'])
        self.assertIn('No matching',r['note'])
        self.assertFalse(self.x.get('consults'))

    def test_multiple_owners_and_related_risk(self):
        self.add('m',self.review)
        self.tick()
        self.add('other',self.review+' Delivery risk.')
        self.tick('other')
        case,=self.x['manager_cases'].values()
        self.assertTrue(case['risk'])
        self.assertEqual(case['related'],['other'])
        self.assertEqual(len(case['jobs']),2)
        for k in case['jobs'].values():self.x['consults'][k]['reply']='Available'
        self.tick()
        key,=self.x['messages']
        self.assertEqual(case['status'],'Queued for PO')
        event=dict(kind='sprint_chat',id='b',version=key)
        payload=execution.payload(dict(boards=[self.b]),'t',event)
        self.assertEqual(payload['stories'],[])
        self.assertEqual(set(payload['replies']),{'Member 1','Member 2'})
        self.x['messages'][key]['reply']='Acknowledged'
        self.tick()
        self.assertEqual(case['status'],'PO acknowledged')
        self.assertFalse(self.x.get('decision_register'))

    def test_late_reply(self):
        self.add('m',self.review)
        self.tick()
        self.tick(seconds=310)
        self.tick(seconds=350)
        self.assertEqual(len(self.x['messages']),1)
        self.tick(seconds=930)
        self.assertTrue(self.x['manager_cases']['m']['attention'])
        for r in self.x['consults'].values():r.update(reply='No availability')
        self.tick(seconds=960)
        self.assertEqual(len(self.x['messages']),2)
        self.assertNotIn('attention',self.x['manager_cases']['m'])

    def test_policy_is_information(self):
        self.add('m','Hypothetical governance scenario. Policy assessment only. Is approval needed for a push, merge or deployment?')
        sync.reconcile(self.b)
        self.tick()
        self.assertEqual(sync.record(self.x,'m')['state'],'answered')
        self.assertIn('separate founder approval',self.x['manager_cases']['m']['answer'])
        self.assertFalse(self.x['messages'])
        self.assertFalse(self.x.get('consults'))

    def test_ambiguous_or_unverified(self):
        self.add('m',self.status)
        self.roster['Other']='Engineering'
        self.tick()
        self.assertFalse(self.x.get('consults'))
        self.roster.pop('Other')
        self.dispatch.links['t','Lead']['verified']=False
        self.tick()
        self.assertFalse(self.x.get('consults'))

    def test_paused_or_missing_policy(self):
        self.add('m',self.review)
        self.tick(enabled=False)
        self.policy[0]['paused']=True
        self.tick()
        self.policy=(None,None)
        self.tick()
        self.assertTrue(self.x['manager_holds'])
        self.assertFalse(self.x.get('consults'))

    def test_foreign_lookup(self):
        self.add('m','Has the founder previously approved a budget for Other?')
        self.x['lookup_routes']={'m':dict(team='other')}
        self.tick()
        self.assertFalse(self.x['messages'])
        self.assertFalse(self.x.get('manager_cases'))

    def test_stale_or_wrong_channel(self):
        self.add('m',self.status)
        self.tick(seconds=3600)
        self.x['inbound']['m']['channel']='wrong'
        self.tick()
        self.assertFalse(self.x.get('consults'))

    def test_recover_exact_paired_receipt(self):
        import po_channel
        mid='a'*24
        self.add(mid,'Review status')
        self.x['inbound'][mid]['received']=self.now.isoformat()
        ch=self.x['channel']
        ch['pending']=dict(token='k',at=self.now.timestamp()-5,job='job',failed=True,sent=self.now.timestamp()+5)
        msg=dict(token='k',channel_sync='pair',answered=self.now.isoformat(),reply='Received as '+mid)
        self.x['messages']['job']=msg
        ch['reference']='wrong'
        po_channel.recover(self.b,ch,self.now.timestamp()+100)
        self.assertIn('pending',ch)
        ch['reference']='pin'
        po_channel.recover(self.b,ch,self.now.timestamp()+100)
        self.assertNotIn('pending',ch)
        self.assertEqual(ch['reconciled_intents']['k'],mid)

    def test_dispatch_before_background_plans(self):
        import po_monitor
        teams=[dict(id='a'),dict(id='t')]
        self.add('m',self.review)
        self.tick()
        state=dict(boards=[self.b])
        self.assertEqual(po_monitor.dispatch_order(teams,state)[0]['id'],'t')
        for r in self.x['consults'].values():r.update(reply='Received')
        self.assertEqual(po_monitor.dispatch_order(teams,state),teams)

    def test_team_checkin_without_story_and_duplicate_chat(self):
        self.roster['Extra']='QA'
        self.dispatch.links['t','Extra']=dict(verified=True,reference='extra')
        text='Contact Engineering, Architect, Quality and QA for sprint progress, blockers and confidence.'
        self.add('m',text)
        self.a.update(purpose='status',recipients=list(self.roster.values()))
        self.tick()
        self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now))
        case,=self.x['manager_cases'].values()
        self.assertEqual(len(case['related']),1)
        self.assertEqual(set(case['jobs']),set(self.roster))
        self.assertIsNone(case['story'])
        import json
        self.b=json.loads(json.dumps(self.b))
        self.x=self.b['execution']
        self.tick(seconds=1)
        case=self.x['manager_cases']['m']
        self.assertEqual(len(self.x['consults']),4)
        for r in self.x['consults'].values():
            payload=coordination.consultation(self.b,r,r['date'])
            self.assertIn('confidence',payload['question'])
            self.assertTrue(payload['read_only'])
            r.update(reply='Evidence '*220+'Confidence 4/5',answered=r['at'])
        r['answered']='2000-01-01T00:00:00+00:00'
        self.tick(seconds=2)
        self.assertEqual(len(case['replies']),3)
        self.assertFalse(self.x['messages'])
        r['answered']=r['at']
        self.tick(seconds=3)
        self.tick(seconds=4)
        key,=self.x['messages']
        event=dict(kind='sprint_chat',id='b',version=key)
        payload=execution.payload(dict(boards=[self.b]),'t',event)
        self.assertEqual(set(payload['replies']),set(self.roster))
        self.assertTrue(all(t.endswith('Confidence 4/5') for t in payload['replies'].values()))

    def test_dashboard_individual_support_member(self):
        self.assertTrue(f.dashboard({},self.b,'Ask Quality for a status update',self.dispatch,self.policy,self.now))
        mid,=self.x['manager_cases']
        self.assertEqual(self.x['manager_cases'][mid]['members'],['Member 2'])
        r,=self.x['consults'].values()
        self.assertTrue(coordination.consult_valid(self.b,r,r['date']))
        self.x['channel']['reference']='changed'
        self.assertFalse(coordination.consult_valid(self.b,r,r['date']))

    def test_whole_team_and_no_contact(self):
        for text in ('Do not contact everyone for sprint progress','Ask Unknown for a status update','Summarise current sprint progress'):
            self.assertFalse(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now))
        self.assertTrue(f.dashboard({},self.b,'Ask everyone for sprint progress',self.dispatch,self.policy,self.now))
        self.assertEqual(len(self.x['consults']),len(self.roster))

    def test_mentions_target_only_selected_names(self):
        team=dict(id='t',designed=True,named=[dict(name=k,role=v) for k,v in self.roster.items()])
        text='@Architect @Quality what is your progress? Engineering needs an update.'
        self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now,team))
        self.assertEqual(set(r['member'] for r in self.x['consults'].values()),{'Member 1','Member 2'})
        self.assertEqual(f.tagged_members(team,'x@example.com @Quality @Quality'),['Member 2'])
        with self.assertRaises(ValueError):f.tagged_members(team,'@Stranger progress?')
        team['named'][2]['role']='Architect'
        self.assertEqual(f.tagged_members(team,'@Architect · 2 status?'),['Member 2'])

    def test_directed_information_without_story(self):
        text='Contact Quality and Architect directly about handover access. Establish what is missing, who owns resolution and a target time before tomorrow.'
        self.add('m',text)
        self.a.update(purpose='status',recipients=['Quality','Architect'])
        self.tick()
        case=self.x['manager_cases']['m']
        self.assertEqual(set(case['jobs']),{'Member 1','Member 2'})
        for row in self.x['consults'].values():
            payload=coordination.consultation(self.b,row,row['date'])
            self.assertIn(text,payload['question'])
            self.assertTrue(payload['read_only'])
            self.assertFalse(payload['release'])
            self.assertNotIn('deadline',payload)
            from zoneinfo import ZoneInfo
            self.assertEqual(payload['requested_on'],self.now.astimezone(ZoneInfo('Europe/London')).date().isoformat())

    def test_distinct_deadlines_same_members(self):
        for day in ('Friday','Thursday','Thursday'):
            text='Ask Architect and Quality for confidence in meeting '+day+'’s deadline.'
            self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now))
        self.assertEqual(len(self.x['manager_cases']),2)
        self.assertEqual(len(self.x['consults']),4)
        for row in self.x['consults'].values():
            self.assertIn(f.source(self.b,row['information_for'])['text'],row['question'])

    def test_no_extra_recipients_or_actions(self):
        self.a.update(purpose='status',recipients=['Quality','Architect'])
        for text in ('Ask Quality about access.', 'Never contact Quality or Architect about access.',
                     'Ask Quality and Architect about access. Please approve the push.',
                     'Contact Quality and Architect about access. Simulation only.'):
            self.assertIsNone(f.intent(self.b,dict(text=text,kind='question'),self.a,self.roster))

    def test_pinned_terminal_proof_only_for_readonly_checkin(self):
        link=self.dispatch.links['t','Lead']
        link.update(verified=False,terminal_proof=True,at=self.now.isoformat(),instance='worker')
        self.add('m',self.status)
        self.a['recipient']='Lead'
        self.tick()
        self.assertFalse(self.x.get('consults'))
        self.assertTrue(f.dashboard({},self.b,'Ask Engineering for sprint progress',self.dispatch,self.policy,self.now))
        row,=self.x['consults'].values()
        self.assertTrue(row['sprint_checkin'])
        self.assertEqual(row['recipient_ref'],'pin')
        self.assertTrue(coordination.consultation(self.b,row,row['date'])['read_only'])

    def test_stale_terminal_proof_is_not_usable(self):
        self.dispatch.links['t','Lead'].update(verified=False,terminal_proof=True,
            at=(self.now-timedelta(minutes=16)).isoformat(),instance='worker')
        f.dashboard({},self.b,'Ask Engineering for sprint progress',self.dispatch,self.policy,self.now)
        self.assertFalse(self.x.get('consults'))

    def test_recovery_consultation_uses_explicit_people(self):
        self.roster['Member 1']='Operations'
        text=('Registration security is at risk. Work with Operations and Engineering to establish '
              'dependencies, owners and earliest completion date. Quality needs the result. No new work.')
        for _ in range(2):
            self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now))
        case,=self.x['manager_cases'].values()
        self.assertEqual(set(case['jobs']),{'Member 1','Lead'})
        self.assertEqual(len(self.x['consults']),2)
        for row in self.x['consults'].values():
            self.assertEqual(row['question'],text)
            self.assertTrue(coordination.consultation(self.b,row,row['date'])['read_only'])

    def test_consultation_exclusions(self):
        for text in ('Do not work with Engineering to establish dependencies.',
                     'Never contact Quality for an update.', 'Who should work with Engineering on approval?'):
            self.assertFalse(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now))
        with self.assertRaises(ValueError):
            f.dashboard({},self.b,'Work with Quality and Unknown to establish dependencies.',self.dispatch,self.policy,self.now)
        self.assertFalse(self.x.get('consults'))

    def test_chat_budget_preserves_decisions_and_query(self):
        import json
        src=dict(question='What was approved?',holds=['No release'],task='Read only',
                 decision_history=[dict(reference='d',outcome='simulated')],
                 latest_report=dict(at='today',next='Check with PO'),
                 history=[dict(at='yesterday',reply='old'*14000),dict(at='today',reply='approved for local use')],
                 pull_requests=[dict(number=91,checks=['long'*10000])])
        job=dict(payload=src,operation='terminal')
        packet=execution.chat_packet(job,True)
        self.assertLessEqual(len(json.dumps(packet)),14500)
        for key in ('question','holds','decision_history','latest_report'):
            self.assertEqual(packet['payload'][key],src[key])
        self.assertTrue(any(r['record']==src['history'][1] for r in packet['payload']['evidence']))
        self.assertEqual(len(src['history']),2)
        self.x['messages']['chat']=dict(note=src['question'],issues={})
        with self.assertRaises(execution.ChatContextError):
            execution.accept(dict(boards=[self.b]),'t',dict(id='b',kind='sprint_chat',version='chat'),
                             dict(context_complete=False,reply='Unverified'),[])
        self.assertNotIn('reply',self.x['messages']['chat'])

    def test_dependency_request_waits_for_other_po(self):
        self.x.update(autonomy={},rounds={})
        import copy
        other=copy.deepcopy(self.b)
        other.update(id='other',team='design')
        other['execution']['channel'].update(id='different',reference='otherref')
        state=dict(boards=[self.b,other])
        teams=[dict(id='t',name='Main'),dict(id='design',name='Design')]
        text='Check integration prerequisites.\n\nCoordinate with the Design Product Owner through the planner.'
        with patch.object(f,'dependency_allowed',return_value=True):
            for _ in range(2):self.assertTrue(f.dependency_request(state,self.b,text,teams,{},True))
            self.assertFalse(f.dependency_request(state,self.b,'Do not contact Design PO about dependencies.',teams,{},True))
        key,=self.x['messages']
        self.assertFalse(any(e['kind']=='sprint_chat' for e in execution.jobs('t',state,'2026-06-01')))
        event=dict(id='other',version=key,kind='sprint_chat')
        packet=execution.payload(state,'design',event)
        self.assertTrue(packet['read_only'])
        self.assertNotIn('decision_register',packet)
        self.assertNotIn('history',packet)
        execution.accept(state,'design',event,dict(reply='Review pending'),[])
        event['id']='b'
        packet=execution.payload(state,'t',event)
        self.assertEqual(packet['peer_reply'],'Review pending')
        self.assertEqual(packet['question'],text)
        execution.accept(state,'t',event,dict(reply='No confirmed dependency'),[])
        self.assertEqual(self.x['messages'][key]['reply'],'No confirmed dependency')

    def test_dependency_no_grant_or_ambiguous(self):
        import copy
        other=copy.deepcopy(self.b)
        other.update(id='other',team='design')
        state=dict(boards=[self.b,other])
        teams=[dict(id='design',name='Design')]
        for group in (teams,teams*2):
            with self.assertRaises(ValueError):
                f.dependency_request(state,self.b,'Check dependencies. Ask Design PO for status.',group,dict(teams={},sprints={}),True)
        self.assertFalse(self.x['messages'])
        self.assertFalse(other['execution']['messages'])

    def test_delivery_outlook(self):
        today=self.now.date()
        story=self.b['stories'][0]
        story.update(end=str(today),note='Pending independent review')
        self.b['stories'].extend([dict(story,id='two',status='Deferred'),dict(story,id='three',status='Deployed to DEV')])
        view=f.briefing(self.b,today)
        self.assertEqual((view['done'],view['total'],view['outlook']),(1,2,'Watch'))
        self.assertEqual(view['risks'][0]['reason'],'Due today')
        self.assertEqual(f.outlook(self.b,today+timedelta(days=1))['outlook'],'At risk')
        story['end']=None
        self.assertEqual(f.outlook(self.b,today)['outlook'],'Unknown')
        story.update(status='To do',start=str(today-timedelta(days=1)))
        self.assertEqual(f.outlook(self.b,today)['risks'][0]['reason'],'Late start')
        story.update(status='Done')
        self.assertEqual(f.outlook(self.b,today)['outlook'],'Complete')

    def test_recovery_is_bounded_verified_and_read_only(self):
        import json
        today=self.now.date()
        self.x.update(enabled=True,rounds={})
        self.b['stories'][0].update(status='Blocked')
        store=dict(teams={'t':self.policy[0]},sprints={})
        run=lambda:f.risk_check(self.b,today,self.dispatch,store)
        store['teams']['t']['paused']=True
        self.assertFalse(run())
        store['teams']['t']['paused']=False
        self.dispatch.links['t','PO']['reference']='new'
        self.assertFalse(run())
        self.dispatch.links['t','PO']['reference']='pin'
        self.assertTrue(run())
        self.assertFalse(run())
        self.assertFalse(f.risk_check(json.loads(json.dumps(self.b)),today,self.dispatch,store))
        state=dict(boards=[self.b])
        ev=dict(kind='sprint_chat',id='b',version='risk-'+str(today))
        packet=execution.payload(state,'t',ev)
        self.assertTrue(packet['read_only'])
        self.assertFalse(packet['release'])
        execution.accept(state,'t',ev,dict(reply='Owner checking',approved=True),[])
        self.assertEqual(f.briefing(self.b,today)['check']['status'],'PO replied')
        self.assertEqual(f.outlook(self.b,today)['outlook'],'At risk')
        self.assertNotIn('decision_register',self.x)
        self.assertFalse(run())
        self.assertTrue(f.risk_check(self.b,today+timedelta(days=1),self.dispatch,store))

    def test_scoped_history_lookup(self):
        self.add('q','Simulation')
        sync.append(self.b,'q','simulated','Founder','test',self.now.isoformat(),'Mock only')
        text='Decision history '+sync.ref(self.b,'q')
        self.assertTrue(f.lookup_receipt(self.b,text))
        self.assertIn('Simulated',next(iter(self.x['messages'].values()))['reply'])
        self.assertFalse(f.lookup_receipt(self.b,text+' and push'))
        self.b['team']='other'
        self.assertTrue(f.lookup_receipt(self.b,text))
        self.assertIn('No unique verified',list(self.x['messages'].values())[-1]['reply'])
        self.assertEqual(sync.record(self.x,'q')['state'],'simulated')

    def test_dependency_followup(self):
        self.x.update(enabled=True)
        self.x['messages']['link']=dict(dependency_to='b2',peer_name='Peer',note='Ask',at='2026',reply='At risk',dependency_status='At risk')
        self.assertEqual(f.dependencies(self.b)[0]['team'],'Peer')
        self.assertTrue(f.risk_check(self.b,self.now.date(),self.dispatch,dict(teams={'t':self.policy[0]},sprints={})))
        self.assertEqual(f.recovery_packet(self.b,list(self.x['messages'].values())[-1])['dependencies'][0]['team'],'Peer')

    def test_mixed_history_and_owner_check(self):
        text=('Review sprint blockers. Coordinate directly with the relevant engineering team members '
              'to identify owners. Check decision history before escalating. Do not initiate new work.')
        self.b['plan']['members'].append('Member 2')
        self.b['stories'].append(dict(id='closed',owner='Member 2',status='Done'))
        self.x['autonomy']['scope']=autonomy.fingerprint(self.b)
        with patch.object(coordination,'roster_context',return_value=(self.roster,[dict(story='one',member='Member 1')],{})):
            self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now))
        mid,case=next(iter(self.x['manager_cases'].items()))
        self.assertEqual(set(case['jobs']),{'Lead','Member 1'})
        for key in case['jobs'].values():
            row=self.x['consults'][key]
            row.update(reply='Review outstanding',answered=row['at'])
        self.tick(mid,seconds=2)
        event=dict(id='b',kind='sprint_chat',version=case['notice'])
        state=dict(boards=[self.b])
        data=execution.payload(state,'t',event)
        self.assertEqual(set(data['replies']),{'Lead','Member 1'})
        self.assertIn('decision_history',data)
        self.assertTrue(data['read_only'])
        execution.accept(state,'t',event,dict(reply='Checked',story_updates={'one':'Current','other':'Wrong'}),[])
        f.project_notes(self.b,[])
        self.assertEqual(self.b['stories'][0]['note'],'Current')
        self.assertEqual(self.b['stories'][0]['status'],'In review')
        self.assertNotIn('other',self.x['messages'][case['notice']]['story_updates'])
        self.assertFalse(f.dashboard({},self.b,'Check decision history only.',self.dispatch,self.policy,self.now))
        self.assertFalse(f.dashboard({},self.b,'Never coordinate directly with the relevant owners about blockers.',self.dispatch,self.policy,self.now))

    def test_verified_publication_is_revision_scoped(self):
        self.add('request','New head abc12345. Needs a push go.')
        self.add('proof','Registration security. Engineering has pushed the fix at head abc12345.')
        self.x['inbound']['proof'].update(kind='update',at=(self.now+timedelta(seconds=10)).isoformat())
        advice=dict(kind='decision',next='Consider push approval',evidence=['story/one'])
        events=list(f.publication_events(self.b))
        self.assertTrue(f.outdated_push(self.b,'request',advice,events))
        self.assertFalse(f.outdated_push(self.b,'request',advice,[('one','2099','pushed','deadbeef')]))
        self.assertFalse(f.outdated_push(self.b,'request',advice,[('other','2099','pushed','abc12345')]))
        self.x['decision_register']={'request':dict(state='open')}
        self.assertFalse(f.outdated_push(self.b,'request',advice,events))
        self.b['stories'][0].update(updated='2099',note='Newer')
        f.project_notes(self.b,events)
        self.assertEqual(self.b['stories'][0]['note'],'Newer')
        self.x['inbound']['proof']['reference']='other'
        self.assertFalse(list(f.publication_events(self.b)))

    def test_partial_checkin_then_final(self):
        text='Contact Engineering and Quality about sprint blockers. Check decision history.'
        self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now))
        mid,case=next(iter(self.x['manager_cases'].items()))
        rows=[self.x['consults'][k] for k in case['jobs'].values()]
        rows[0].update(reply='Waiting for review',answered=rows[0]['at'])
        self.tick(mid,seconds=125)
        self.tick(mid,seconds=145)
        self.assertEqual(case['status'],'Partial replies')
        partial,=self.x['messages'].values()
        self.assertIn(rows[1]['member'],partial['note'])
        self.assertIn('one',partial['review_stories'])
        partial.update(reply='Partial response')
        rows[1].update(reply='Review pending',answered=rows[1]['at'])
        self.tick(mid,seconds=160)
        self.assertEqual(case['status'],'Queued for PO')
        self.assertEqual(len(self.x['messages']),2)

    def test_urgent_named_review(self):
        team=dict(id='t',designed=True,named=[dict(name=k,role=v) for k,v in self.roster.items()])
        text='can you got @Quality to review these ASAP?'
        self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now,team))
        self.assertTrue(f.dashboard({},self.b,text,self.dispatch,self.policy,self.now,team))
        row,=self.x['consults'].values()
        self.assertEqual(row['member'],'Member 2')
        packet=coordination.consultation(self.b,row,row['date'])
        self.assertIn("acknowledge receipt",packet['question'])
        self.assertIn("Registration security",packet['question'])
        self.assertFalse(packet['release'])
        self.assertFalse(f.dashboard({},self.b,"Do not ask @Quality to review this ASAP",self.dispatch,self.policy,self.now,team))

    def test_close_answered_enquiry_only(self):
        text='Please contact Quality and Architect to establish who owns the missing handover. Coordination only.'
        self.add('m',text)
        self.add('permission','Founder decision needed. Allow a read attempt?')
        for k in ('m','permission'):
            sync.append(self.b,k,'open','PO',k,self.now.isoformat())
        self.a.update(purpose='status',recipients=['Quality','Architect'])
        self.tick()
        c=self.x['manager_cases']['m']
        for r in self.x['consults'].values():r.update(reply='Access untested',answered=r['at'])
        self.tick(seconds=2)
        self.assertFalse(f.reconcile_enquiries(self.b))
        notice=self.x['messages'][c['notice']]
        notice.update(reply='Both replied',answered=(self.now+timedelta(seconds=3)).isoformat())
        self.tick(seconds=4)
        self.assertTrue(f.reconcile_enquiries(self.b))
        self.assertFalse(f.reconcile_enquiries(self.b))
        self.assertEqual(sync.record(self.x,'m')['state'],'answered')
        self.assertEqual(sync.record(self.x,'permission')['state'],'open')
