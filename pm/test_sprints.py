"""Isolated sprint workflow checks. No live credentials or data writes."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprints as sp


class Sprints(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.team = dict(id='t', name='Test', named=[dict(role='Product Owner',name='Coordinator')])
        self.owner = dict(name='Coordinator',run='run')
        self.state = sp.load(self.data)
        self.team['active_epics'] = ['EP']
        self.calendar = dict(events=[dict(type='sprint-planning', programme='t',sprint='Sprint 1',
                                        sprint_start='2099-01-01',sprint_end='2099-01-14')])
        self.board = 'legacy'
        self.state['boards'].append(dict(id=self.board,team='t',start='2099-01-01',end='2099-01-14',
            version=0,activity=[],plan=None,prompt='Saved template',stories=[
                dict(id='first',title='Reserve books',status='Proposed'),
                dict(id='second',title='Cancel reservations',status='Proposed')]))
        sp.pi.save_json(self.data,sp.FILE,self.state)
        self.b = self.send()['boards'][0]
        self.plan = dict(action='sprint_plan',board=self.board,version=self.b['version'],
            goal='Allow reservations',success='Member sees confirmation',done='Tests passed',
            confidence='High',risks='Race · test concurrency',dependencies='Check stock before booking',
            team_agreed=True,members=[dict(name='A',role='Engineer',available=12)],
            work=[dict(id=self.b['stories'][0]['id'],owner='A',hours=8,start='2099-01-02',
                       end='2099-01-04',approach='Build booking form'),
                  dict(id=self.b['stories'][1]['id'],defer='Awaiting feedback')])

    def send(self, body=None):
        return sp.mailbox(self.data,self.team,self.owner,body)

    def test_handoff(self):
        self.assertTrue(self.b['received'])
        self.assertEqual(self.b['prompt'],'Saved template')
        self.assertEqual(self.b['activity'],self.send()['boards'][0]['activity'])
        wait=dict(self.plan,action='sprint_wait',note='Waiting on capacity')
        self.assertEqual(self.send(wait)['boards'][0]['waiting'],wait['note'])
        with self.assertRaises(ValueError):
            self.send(self.plan)

    def test_conditional_threshold(self):
        rows=[dict(id=k,label=k,status='pass' if i<6 else 'pending' if i<8 else 'exception')
              for i,k in enumerate(sp.readiness.RULES)]
        report=dict(current=True,ready=False,rows=[dict(id='s',gaps=['Stale target'])])
        def allows():
            return sp.readiness.kickoff_policy(dict(checks=rows),report,dict(holds=['Permission required']))['eligible']
        self.assertTrue(allows())
        rows[5]['status']='pending'
        self.assertFalse(allows())
        rows[5]['status']='pass'
        rows[-1]['status']='fail'
        self.assertFalse(allows())
        rows[6]['status']='pass'
        self.assertTrue(allows())
        rows[-2]['status']='pending'
        self.assertFalse(allows())
        rows[7]['status']='pass'
        self.assertTrue(allows())
        report['current']=False
        self.assertFalse(allows())

    def test_scope(self):
        with self.assertRaises(ValueError):
            sp.change(self.state,'other',self.plan,'B',True)
        with self.assertRaises(ValueError):
            sp.change(self.state,'t',self.plan,'Manager')
        self.assertEqual(sp.inbox(self.state,dict(self.team,id='other'),self.owner)['boards'],[])

    def test_bad_plans(self):
        first,second=self.plan['work']
        for changes in [dict(team_agreed=False),dict(work=[first]),dict(work=[first,first]),
                        dict(work=[dict(first,hours=15),second]),dict(work=[dict(first,owner='B'),second]),
                        dict(work=[dict(first,end='2099-01-15'),second])]:
            with self.assertRaises(ValueError):
                self.send(dict(self.plan,**changes))
        self.assertIsNone(self.send()['boards'][0]['plan'])

    def test_progress(self):
        b=self.send(self.plan)['boards'][0]
        self.assertEqual(b['plan']['members']['A']['assigned'],8)
        self.assertEqual(b['stories'][1]['status'],'Deferred')
        for status in ['In progress','Blocked','In review','Done','Deployed to DEV','Deployed to PRD']:
            update=dict(action='sprint_update',board=self.board,version=b['version'],
                        story=b['stories'][0]['id'],status=status)
            if status in ('Blocked','Done','Deployed to DEV','Deployed to PRD'):
                with self.assertRaises(ValueError):
                    self.send(update)
            b=self.send(dict(update,note='Test evidence'))['boards'][0]
            self.assertEqual(b['stories'][0]['status'],status)
            counts=list(b['daily'].values())[-1]
            self.assertEqual(counts[status],1)
            self.assertEqual(sum(counts.values()),1)

    def test_founder_brief_to_po_plan(self):
        portfolio = dict(teams=[self.team],epics=[dict(id='EP',title='Library')],
                         features=[dict(id='FT',epic='EP',title='Borrowing')],
                         stories=[dict(id='ST',feature='FT',title='Reserve books')])
        handler = SimpleNamespace(portfolio=lambda:portfolio)
        cal = dict(events=[dict(self.calendar['events'][0],
                                sprint_start='2099-01-15',sprint_end='2099-01-28')])
        context = sp.team_context(portfolio,self.team,[],cal)
        self.assertEqual(context['stories'][0]['id'],'ST')
        result = sp.manager(handler,self.data,[],dict(team='t',action='submit_brief',brief='Improve borrowing'))
        self.assertEqual(len(result['boards']),1)
        self.assertEqual(result['epics'],[])
        brief = self.send()['briefs'][0]
        self.assertTrue(brief['received'])
        wait = dict(action='sprint_wait',brief_id=brief['id'],version=0,note='Checking capacity')
        sp.mailbox(self.data,self.team,self.owner,wait,context)
        plan = dict(self.plan,brief_id=brief['id'],version=1,start='2099-01-15',
                    reviewed='Reused the reservation story. Confirmed capacity with A.',
                    work=[dict(existing_id='ST',title='Reserve books',epic='EP',feature='FT',
                               acceptance='Reservation is visible to the member',owner='A',hours=8,
                               start='2099-01-15',end='2099-01-18',approach='Use the catalogue'),
                          dict(title='Cancel a reservation',epic='EP',feature='FT',
                               acceptance='Book is released',defer='Next sprint')])
        with self.assertRaises(ValueError):
            sp.mailbox(self.data,self.team,self.owner,dict(plan,version=0),context)
        with self.assertRaises(ValueError):
            sp.mailbox(self.data,self.team,self.owner,dict(plan,team_agreed=False),context)
        response = sp.mailbox(self.data,self.team,self.owner,plan,context)
        self.assertEqual(response['briefs'],[])
        board = response['boards'][-1]
        self.assertEqual(board['stories'][0]['id'],'ST')
        self.assertEqual(board['stories'][1]['status'],'Deferred')
        self.assertEqual(board['plan']['goal'],self.plan['goal'])
        runs=[dict(team='t',quarter='2099-Q1',stage='published',people=[dict(name='A',role='Engineer'),dict(name='PO',role='Product Owner')],
                   draft=dict(objectives=[dict(outcome='Access')]),id='run',checkins=[])]
        calendar=dict(events=[dict(programme='t',start='2099-01-16',type=k,status='planned') for k in sp.readiness.EVENTS])
        def decide(action, **fields):
            body = dict(team='t',action=action,board=board['id'],version=board['version'],**fields)
            with patch('build.calendar_schedule',return_value=calendar):
                result = sp.manager(handler,self.data,runs,body)
            return result['boards'][-1]

        with self.assertRaises(ValueError):
            decide('kickoff')
        with self.assertRaises(ValueError):
            decide('sprint_update',story='ST',status='In progress')
        with self.assertRaises(ValueError):
            decide('approve',item='goal')
        portfolio.update(strategy=dict(vision=dict(text='Books for everyone'),themes=[dict(id='T',title='Improved access')]),
                         milestones=[dict(id='M',name='Opening',story_refs=['ST'],end='2099-01-22')])
        portfolio['epics'][0].update(features=['FT'],themes=['T'])
        portfolio['features'][0].update(stories=['ST'])
        portfolio['stories'][0].update(epic='EP',milestone_ids=['M'])
        state=sp.load(self.data)
        target=state['boards'][-1]
        snap=sp.alignment.snapshot(portfolio,target)
        result=dict(goal='Reserve a book',epics={'EP':dict(outcome='Improve access',success='Reservation tests pass',theme='T')},
                    features={'FT':dict(benefit='Avoid a wasted trip',acceptance='Given stock When reserved Then held')},
                    stories={'ST':dict(story='As a reader, I want a reservation so that I can collect a book.',
                        acceptance='Given a book When reserved Then stock is held',consistent=True,reason='Supports book access')})
        sp.alignment.save(portfolio,target,result,sp.alignment.digest(snap))
        sp.pi.save_json(self.data,sp.FILE,state)
        self.assertTrue(sp.alignment.inspect(portfolio,target)['ready'])
        with self.assertRaisesRegex(ValueError,'75%'):
            decide('approve',item='goal')
        target['holds']=['Explicit permission required before deployment']
        ctx=sp.readiness.context(target,runs,calendar)
        checks={key:dict(status='pass',evidence='Recorded in team notes, section '+key) for key in sp.readiness.RULES}
        checks['backlog'].update(sprints=2,objectives={'ST':'Access'})
        checks['dor'].update(invest={'ST':True})
        checks['runway'].update(architecture=True,ux=True,infrastructure=True)
        checks['capacity'].update(hours={'A':dict(gross=20,leave=2,holidays=2,support=3,other=1)})
        checks['dependencies'].update(mapped=True,coordinated=True)
        checks['goals'].update(objectives=['Access'],measure='Reservation visible')
        checks['load'].update(points={'ST':5},limit=5)
        checks['done'].update(quality=True,testing=True,review=True,integration=True,agreed=True)
        checks['vote'].update(votes={'A':4,'PO':5},resolved=True)
        checks['setup'].update(dev=True,test=True,access=True,board=True,ceremonies=True)
        sp.readiness.save(target,ctx,dict(readiness=checks))
        def valid():
            return sp.readiness.inspect(target,sp.alignment.inspect(portfolio,target),sp.readiness.context(target,runs,calendar))['passed']
        self.assertTrue(valid())
        target['definition_request']='refresh'
        report=sp.alignment.inspect(portfolio,target)
        self.assertFalse(valid())
        display=sp.readiness.display(target,report,ctx)
        self.assertTrue(display['updating'])
        self.assertFalse(display['passed'])
        self.assertEqual(10,sum(c['status']=='pass' for c in display['previous_checks']))
        self.assertNotIn('previous_checks',sp.readiness.display(target,report,dict(ctx,voters=[])))
        self.assertNotIn('previous_checks',sp.readiness.display(target,dict(report,current=False),ctx))
        target.pop('definition_request')
        for key in list(checks):
            with self.subTest(missing=key):
                removed=checks.pop(key)
                self.assertFalse(valid())
                checks[key]=removed
        for key,field,value in [('vote','votes',{'A':2,'PO':5}),('vote','votes',{'A':4}),('load','limit',4),
                                ('load','points',{'ST':True}),('dor','invest',{}),('done','review',False),
                                ('backlog','objectives',{'ST':'Wrong PI'}),('setup','access',False)]:
            with self.subTest(check=key,field=field):
                old=checks[key][field]
                checks[key][field]=value
                self.assertFalse(valid())
                checks[key][field]=old
        checks['capacity']['hours']['A']['support']=0
        self.assertFalse(valid())
        checks['capacity']['hours']['A']['support']=3
        target['plan']['members']['A']['available']=14
        self.assertFalse(valid())
        target['plan']['members']['A']['available']=12
        sp.pi.save_json(self.data,sp.FILE,state)
        for item in sp.APPROVALS:
            board = decide('approve',item=item)
        portfolio['stories'][0]['milestone_ids']=[]
        with self.assertRaises(ValueError):
            decide('kickoff')
        portfolio['stories'][0]['milestone_ids']=['M']
        event=calendar['events'].pop()
        with self.assertRaisesRegex(ValueError,'75%'):
            decide('kickoff')
        calendar['events'].append(event)
        state=sp.load(self.data)
        target=state['boards'][-1]
        target['readiness_review']['checks']['setup']['status']='pending'
        sp.pi.save_json(self.data,sp.FILE,state)
        board = decide('kickoff')
        self.assertTrue(board['kickoff_review']['conditional'])
        self.assertEqual(board['kickoff_review']['passed'],9)
        self.assertEqual(board['holds'],target['holds'])
        self.assertEqual(board['phase'],'started')
        saved=sp.load(self.data)['conversations'][brief['id']]
        self.assertEqual([m['kind'] for m in saved],['founder','waiting','plan'])
        with self.assertRaises(ValueError):
            decide('kickoff')
        board = decide('sprint_update',story='ST',status='Blocked',note='Stock service unavailable')
        self.assertEqual(next(iter(board['daily'].values()))['Blocked'],1)
        with self.assertRaises(ValueError):
            sp.mailbox(self.data,self.team,self.owner,plan,context)

    def test_chat_survives_reload_and_revisions(self):
        handler=SimpleNamespace(portfolio=lambda:dict(teams=[self.team]))
        def call(**body):
            return sp.manager(handler,self.data,[],dict(team='t',**body))['briefs']
        b=call(action='submit_brief',brief='Check returns')[0]
        def reply(version,note):
            return sp.mailbox(self.data,self.team,self.owner,dict(action='sprint_wait',
                brief_id=b['id'],version=version,note=note),dict(windows=[]))
        reply(0,'Need availability')
        call(action='reply_brief',brief_id=b['id'],version=1,note='Use agreed hours')
        self.assertNotIn('conversation',self.send()['briefs'][0])
        with self.assertRaises(ValueError):
            reply(1,'Stale reply')
        reply(2,'Waiting for estimates')
        call(action='submit_brief',brief='Another request')
        for _ in range(2):
            newer,older=call()
            self.assertEqual([m['text'] for m in older['conversation']],
                ['Check returns','Need availability','Use agreed hours','Waiting for estimates'])
            self.assertEqual(len(newer['conversation']),1)
        legacy=sp.load(self.data)
        legacy.pop('conversations')
        sp.pi.save_json(self.data,sp.FILE,legacy)
        self.assertEqual([m['text'] for m in call()[1]['conversation']],
                         ['Check returns','Use agreed hours','Waiting for estimates'])
        call(action='reply_brief',brief_id=b['id'],version=3,note='Confirm tomorrow')
        self.assertEqual(len(call()[1]['conversation']),4)

    def test_existing_inbox(self):
        run=dict(id='run',team='t',created='2026',people=[
            dict(self.team['named'][0],token_hash='test',connected=True)])
        self.assertEqual(sp.route(self.team,[run],self.state)['run'],'run')
        self.assertIsNone(sp.route(self.team,[dict(run,team='other')],self.state))


if __name__=='__main__':
    unittest.main()
