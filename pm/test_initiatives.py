"""Isolated backlog workflow with a scripted PO and engineer."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import initiatives as i
import po_monitor
import sprints as sp


def proposal():
    stories = [dict(title=title,owner='Engineer',story='As a guest, I want a receipt so that I can claim expenses.',
                    acceptance='Given a booking When I pay Then I see my receipt.',priority='High',
                    hours=3,dependencies='Payment',enablers='Test data') for title in ['Show receipt','Print receipt']]
    return dict(summary='Receipts for guests',epics=[dict(title='Better bookings',outcome='Faster claims',
        success='One click to print',theme=None,features=[dict(title='Receipts',benefit='Proof of payment',
            acceptance='Guests can print receipts',stories=stories)])])


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)
        self.team=dict(id='a',name='Hotel',active_epics=[],named=[dict(name='PO',role='Product Owner'),
            dict(name='Engineer',role='Developer')])
        self.portfolio=dict(teams=[self.team],epics=[],features=[],stories=[])
        pool=ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        self.config=dict(po_terminal=dict(role='PO'),engineering=dict(members={'Engineer':dict(socket='fake')}))
        self.server=SimpleNamespace(scheduler_enabled=True,dispatcher=SimpleNamespace(
            service=dict(agents={'a':self.config}),pool=pool))
        fake=patch.object(po_monitor,'ask',side_effect=self.answer)
        self.ask=fake.start()
        self.addCleanup(fake.stop)
        self.ready=True
        self.item=self.call('save',title='Payments',brief='Help guests claim expenses.')
        self.ask.assert_not_called()

    def answer(self,config,request):
        if request['task']==i.DRAFT:
            return proposal()
        if request['task']==i.ESTIMATE:
            return dict(estimates=[dict(id=s['id'],hours=4,ready=True,dependencies_confirmed=self.ready,
                                         note='Check payment') for s in request['stories']])
        if request['task']==i.REVIEW:
            return dict(summary='Reviewed',checks=[dict(id=s['id'],ready=True,note='Good')
                                                   for _,_,s in i.rows(request)])
        return dict(answer='The receipt is printable.')

    def call(self,action,**fields):
        body=dict(team='a',action=action,**fields)
        if hasattr(self,'item'):
            body.update(id=self.item['id'],version=self.item['version'])
        i.api(self.server,self.data,self.portfolio,body)
        for _,future in self.server.initiative_jobs.values():
            future.exception(timeout=3)
        self.item=i.api(self.server,self.data,self.portfolio,{})['items'][0]
        return self.item

    def test_full_cycle(self):
        self.assertEqual(self.call('generate')['stage'],'Review')
        self.assertEqual(self.call('discuss',message='Is it printable?')['messages'][-1]['by'],'PO')
        self.assertEqual(self.call('revise',message='Include print')['stage'],'Review')
        self.call('approve')
        self.ready=False
        self.assertEqual(self.call('refine',features=[self.item['epics'][0]['features'][0]['id']])['stage'],'Needs refinement')
        self.ready=True
        self.assertEqual(self.call('refine',features=[self.item['epics'][0]['features'][0]['id']])['stage'],'Ready for sprint')
        self.assertEqual([c.args[0]['po_terminal']['role'] for c in self.ask.call_args_list[-2:]],['Engineer','PO'])
        p=i.overlay(self.data,self.portfolio)
        ids=[s['id'] for s in p['stories']]
        state=sp.load(self.data)
        self.assertFalse(state.get('briefs'))
        for team,selection in [('b',ids),('a',[]),('a',ids[:1]*2),('a',['missing'])]:
            with self.assertRaises(ValueError):
                i.select(state,team,selection)
        handler=SimpleNamespace(portfolio=lambda:p,server=self.server)
        runs=[dict(team='a',id='r',created='now',people=[dict(name='PO',role='Product Owner',token_hash='mock')])]
        with patch.object(sp,'planning_windows',return_value=[dict(id='2099-01-01',end='2099-01-14',kind='Upcoming',work_start='2099-01-01')]):
            sp.manager(handler,self.data,runs,dict(team='a',action='plan_ready',stories=ids[:1],sprint='2099-01-01'))
        self.assertEqual(sp.load(self.data)['briefs'][0]['requested_start'],'2099-01-01')
        state=sp.load(self.data)
        b=state['briefs'][0]
        self.assertTrue(sp.sessions.running(b))
        self.assertEqual(b['backlog_scope'][0]['estimate'],4)
        self.assertEqual(len(i.select(state,'a',ids[1:])),1)
        with self.assertRaises(ValueError):
            i.select(state,'a',ids[:1])
        row=dict(existing_id=ids[0],title='Wrong',acceptance=p['stories'][0]['acceptance'])
        body=dict(action='sprint_draft',stories=[row])
        with self.assertRaises(ValueError):
            i.bind(b,body)
        row.update(title=p['stories'][0]['title'])
        i.bind(b,body)
        self.assertEqual(row['feature'],p['features'][0]['id'])
        plan=dict(action='sprint_plan',brief_id=b['id'],version=b['version'],start='2099-01-01',
            goal='Offer receipts',success='Receipt visible',done='Tests passed',confidence='High',
            risks='Payment delays',dependencies='Payments',reviewed='Team confirmed',team_agreed=True,
            members=[dict(name='Engineer',role='Developer',available=8)],
            work=[dict(row,owner='Engineer',hours=4,start='2099-01-02',end='2099-01-02',approach='Show totals')])
        ctx=sp.team_context(p,self.team,[],dict(events=[]))
        ctx['windows']=[dict(id=plan['start'],end='2099-01-14',name='Sprint')]
        sp.brief_reply(state,self.team,dict(name='PO'),plan,ctx)
        board=state['boards'][0]
        self.assertEqual(board['phase'],'review')
        self.assertEqual(board['stories'][0]['epic_title'],'Better bookings')
        self.assertEqual(len(i.select(state,'a',ids[1:])),1)
        self.assertNotIn('Backlog or parent mismatch',sp.alignment.inspect(p,board)['rows'][0]['gaps'])

    def test_rejection(self):
        self.call('generate')
        with self.assertRaises(ValueError):
            self.call('refine',features=[self.item['epics'][0]['features'][0]['id']])
        self.call('reject')
        with self.assertRaises(ValueError):
            self.call('approve')
        self.assertFalse(i.overlay(self.data,self.portfolio)['stories'])

    def test_invalid_proposal(self):
        self.ask.side_effect=lambda *_: dict(summary='Empty',epics=[])
        self.assertTrue(self.call('generate')['error'])
        self.assertEqual(self.item['stage'],'Draft')
        self.assertFalse(self.item['epics'])

    def test_unknown_engineer(self):
        self.config['engineering']['members']['Engineer']['paused']=True
        with self.assertRaises(ValueError):
            self.call('generate')
        self.ask.assert_not_called()

    def test_stale_review(self):
        self.call('generate')
        self.item['version']-=1
        with self.assertRaises(ValueError):
            self.call('approve')

    def test_partial_refinement_preserves_ready_work(self):
        self.call('generate')
        self.call('approve')
        def partial(config, request):
            answer=self.answer(config,request)
            if 'estimates' in answer:
                answer['estimates'][1]['hours']=None
            return answer
        self.ask.side_effect=partial
        item=self.call('refine',features=[self.item['epics'][0]['features'][0]['id']])
        self.assertEqual(item['stage'],'Needs refinement')
        ids=[s['id'] for _,_,s in i.rows(item)]
        state=sp.load(self.data)
        self.assertEqual(len(i.select(state,'a',ids[:1])),1)
        with self.assertRaises(ValueError):
            i.select(state,'a',ids[1:])
        self.ask.side_effect=self.answer
        self.assertEqual(self.call('refine',features=[self.item['epics'][0]['features'][0]['id']])['stage'],'Ready for sprint')
        self.assertEqual(len(self.ask.call_args_list[-2].args[1]['stories']),1)

    def test_unique_role_to_member(self):
        result=i.validate(proposal(),{'Member 1':'Engineer'}, {})
        self.assertEqual({s['owner'] for _,_,s in i.rows(result)}, {'Member 1'})
        with self.assertRaises(ValueError):
            i.validate(proposal(),{'Member 1':'Engineer','Member 2':'Engineer'}, {})
        with self.assertRaises(ValueError):
            i.validate(proposal(),{'Member 1':'Designer'}, {})

    def test_only_selected_feature_reaches_engineering_and_po(self):
        answer=proposal()
        features=answer['epics'][0]['features']
        features.append(dict(features[0],title='Other feature',
                             stories=[dict(features[0]['stories'].pop(),owner='Other')]))
        self.team['named'].append(dict(name='Other',role='QA'))
        self.config['engineering']['members']['Other']=dict(socket='fake')
        self.ask.side_effect=lambda *_: answer
        self.call('generate')
        self.call('approve')
        self.ask.side_effect=self.answer
        self.ask.reset_mock()
        selected,other=self.item['epics'][0]['features']
        for ids in ([],['foreign'],[selected['id']]*2):
            with self.assertRaises(ValueError):
                self.call('refine',features=ids)
        with self.assertRaises(ValueError):
            self.call('refine')
        self.ask.assert_not_called()
        self.config['engineering']['members']['Other']['paused']=True
        result=self.call('refine',features=[selected['id']])
        self.assertEqual(result['stage'],'Needs refinement')
        self.assertEqual(result['epics'][0]['features'][1],other)
        self.assertEqual(self.ask.call_count,2)
        for call in self.ask.call_args_list:
            self.assertNotIn(other['stories'][0]['id'],str(call.args[1]))
            self.assertNotIn('Other feature',str(call.args[1]))
        self.assertEqual([s['id'] for s in i.overlay(self.data,self.portfolio)['stories']],
                         [selected['stories'][0]['id']])
        self.config['engineering']['members']['Other']['paused']=False
        self.assertEqual(self.call('refine',features=[other['id']])['stage'],'Ready for sprint')

    def blocked_feature(self):
        self.call('generate')
        self.call('approve')
        key=self.item['epics'][0]['features'][0]['id']
        self.ready=False
        self.call('refine',features=[key])
        self.ask.reset_mock()
        return key

    def test_resolve_followup_and_founder(self):
        key=self.blocked_feature()
        def answers(config,request):
            if request['task']==i.PLAN:
                return dict(plans=[dict(id=s['id'],proposal='Use booking ID') for _,_,s in i.rows(request)])
            if request['task']==i.RECHECK:
                return dict(estimates=[dict(id=s['id'],hours=4,ready=True,dependencies_confirmed=True,
                                           note='Agreed') for s in request['stories']])
            if request['round']==1:
                first,second=request['stories']
                return dict(checks=[dict(id=first['id'],ready=False,note='Clarify',retry='Check payment ID'),
                                    dict(id=second['id'],ready=True,note='Cost',decision='Approve scope change?')])
            self.assertEqual(len(request['stories']),1)
            return dict(checks=[dict(id=request['stories'][0]['id'],ready=True,note='Confirmed')])
        self.ask.side_effect=answers
        item=self.call('resolve',features=[key])
        first,second=[s for _,_,s in i.rows(item)]
        self.assertTrue(first['ready'])
        self.assertFalse(second['ready'])
        self.assertEqual(second['decision'],'Approve scope change?')
        self.assertEqual(self.ask.call_count,5)
        self.assertEqual(len(i.resolution_scope(item,[key])[0]['features'][0]['stories']),1)

    def test_resolve_requires_evidence(self):
        key=self.blocked_feature()
        with self.assertRaises(ValueError):
            self.call('resolve',features=['wrong'])
        self.ask.assert_not_called()
        def answers(config,request):
            if request['task']==i.PLAN:
                return dict(plans=[dict(id=s['id'],proposal='Use booking ID') for _,_,s in i.rows(request)])
            if request['task']==i.RECHECK:
                return dict(estimates=[dict(id=s['id'],hours=None,ready=True,dependencies_confirmed=False,
                                            note='Pending') for s in request['stories']])
            return dict(checks=[dict(id=s['id'],ready=True,note='Check') for s in request['stories']])
        self.ask.side_effect=answers
        item=self.call('resolve',features=[key])
        self.assertEqual(item['stage'],'Needs refinement')
        self.assertFalse(any(s['ready'] for _,_,s in i.rows(item)))

    def test_consultation_only_with_feature_owners(self):
        key=self.blocked_feature()
        def replies(config,request):
            if request['task']==i.PLAN:
                return dict(consultations=[dict(owner='Outsider',question='Approve?')],
                            plans=[dict(id=s['id'],proposal='Review') for _,_,s in i.rows(request)])
        self.ask.side_effect=replies
        item=self.call('resolve',features=[key])
        self.assertIn('enrolled owners',item['error'])
        self.assertEqual(self.ask.call_count,1)

    def test_consultation_evidence_reaches_owner_and_po(self):
        key=self.blocked_feature()
        def replies(config,request):
            if request['task']==i.PLAN:
                return dict(consultations=[dict(owner='Engineer',question='Which field?')],
                            plans=[dict(id=s['id'],proposal='Review') for _,_,s in i.rows(request)])
            if request['task']==i.CONSULT:
                return dict(answer='Use payment ID')
            self.assertEqual(request['peer_answers']['Engineer']['answer'],'Use payment ID')
            if request['task']==i.RECHECK:
                return dict(estimates=[dict(id=s['id'],hours=2,ready=True,dependencies_confirmed=True,
                                             note='Accepted') for s in request['stories']])
            return dict(checks=[dict(id=s['id'],ready=True,note='Verified') for s in request['stories']])
        self.ask.side_effect=replies
        self.assertEqual(self.call('resolve',features=[key])['stage'],'Ready for sprint')

    def test_busy_session_rechecks_only_before_delivery(self):
        key=self.blocked_feature()
        self.ask.side_effect=[ValueError('Terminal busy'),ValueError('No confirmed live dispatch')]
        with patch('time.sleep') as sleep:
            item=self.call('resolve',features=[key])
        sleep.assert_called_once_with(2)
        self.assertEqual(self.ask.call_count,2)
        self.assertEqual(item['error'],'No confirmed live dispatch')

    def test_fixed_sprint_periods(self):
        from datetime import datetime,timedelta
        from zoneinfo import ZoneInfo
        import team_capacity
        today=datetime.now(ZoneInfo('Europe/London')).date()
        def event(n):
            start=today+timedelta(days=14*n-7)
            return dict(type='sprint-planning',programme='a',sprint='Sprint',sprint_start=str(start),
                        sprint_end=str(start+timedelta(days=13)))
        with patch('build.calendar_schedule',return_value=dict(events=[event(i) for i in (-1,0,1)])):
            state=sp.load(self.data)
            current,future,past=sp.planning_windows('a',state)
            self.assertEqual(current['id'],event(0)['sprint_start'])
            self.assertEqual(current['work_start'],str(today))
            self.assertEqual(future['work_start'],future['id'])
            self.assertIsNone(past['work_start'])
            self.assertEqual(team_capacity.window_budget(current['id'],current['end'],str(today)+'T00:00:00+00:00',16)['ceiling'],112)
            for value in [str(today),past['id']]:
                with self.assertRaises(ValueError):
                    sp.choose_window('a',state,dict(sprint=value,action='plan_ready'))
            self.call('generate')
            self.call('approve')
            self.call('refine',features=[self.item['epics'][0]['features'][0]['id']])
            ids=[s['id'] for _,_,s in i.rows(self.item)]
            self.ask.reset_mock()
            sp.manager(SimpleNamespace(portfolio=lambda:self.portfolio,server=self.server),self.data,[],
                       dict(team='a',action='retrospective',sprint=past['id'],stories=ids))
            self.ask.assert_not_called()
            self.assertFalse(i.allocated(sp.load(self.data)))

    def test_pending_sprint_already_has_a_workspace(self):
        event=dict(type='sprint-planning',programme='a',sprint='Sprint',sprint_start='2099-02-01',sprint_end='2099-02-14')
        with patch('build.calendar_schedule',return_value=dict(events=[event])):
            state=sp.load(self.data)
            window,=sp.planning_windows('a',state)
            state['briefs']=[dict(team='b',sprint=window)]
            self.assertEqual(sp.planning_windows('a',state),[window])
            state['briefs'][0]['team']='a'
            self.assertFalse(sp.planning_windows('a',state))
            with self.assertRaises(ValueError):
                sp.choose_window('a',state,dict(action='plan_ready',sprint=window['id']))
