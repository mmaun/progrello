import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import programme_v3 as v
import board_reconcile as br
import test_programme_v3 as fixture


class Reconciliation(unittest.TestCase):
    def setUp(self):
        self.f=fixture.Programme()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        b=self.b=self.f.b
        b.update(version=1,activity=[])
        self.story=b['stories'][0]
        self.story.update(status='In review',acceptance='A user can export data',updated=self.f.day+'T00:00:00+00:00',
                          note='QA verified exports in two tests')
        self.x=b['execution']
        self.x.update(inbound={'one':dict(at=v.pi.now(),kind='update',text='I accepted the export. QA passed.',channel='north',reference='north-po')},
                      forecasts={'task':dict(end=self.f.day)})
        self.x["autonomy"]["scope"]=v.autonomy.fingerprint(b)
        self.f.enable()
        self.t=v.track(self.f.s,b)
        self.tick()
        self.j=next(j for j in self.t['jobs'].values() if j['phase']==br.PHASE)
        self.row=dict(story='task',source='in/one',proof='card/task',verdict='accepted',criteria_met=True,
                      unchanged_scope=True,no_conflict=True,scope='Export',reason='QA tested export with two users.',
                      followups=['Document exports','Document exports.'])

    def tick(self):
        br.advance(self.f.s,self.b,self.t,self.f.day,lambda b:True,[])

    def submit(self,*rows):
        v.accept(self.j,dict(reply='Attested',reviews=list(rows)))
        self.tick()

    def test_move_idempotent(self):
        before=copy.deepcopy(self.b['approvals'])
        self.submit(self.row)
        self.tick()
        self.assertEqual(self.story['status'],'Done')
        self.assertEqual(self.b['approvals'],before)
        self.assertEqual(len(self.story['backlog_followups']),1)
        self.assertEqual(len(self.story['acceptance_history']),1)
        self.assertEqual(self.x['forecasts']['task']['resolution'],'Obsolete')
        self.assertEqual(self.b['daily'][self.f.day]['Done'],1)

    def test_conflicting_or_missing(self):
        for patch in [dict(proof='foreign'),dict(no_conflict=False),dict(criteria_met=False),
                      dict(unchanged_scope=False),dict(source='card/task'),dict(followups='bad'),
                      dict(verdict='hold'),dict(founder_question='Approve it?')]:
            self.assertFalse(br.validate(self.story,dict(self.row,**patch),self.j['context']['evidence']))
        self.submit(self.row,self.row)
        self.assertEqual(self.story['status'],'In review')

    def test_superseded(self):
        self.x['inbound']['one']['text']='I have withdrawn acceptance.'
        self.submit(self.row)
        self.assertTrue(self.j['stale'])
        self.assertEqual(self.story['status'],'In review')

    def test_changed_pin(self):
        self.x['channel']['reference']='other'
        self.assertFalse(v.permitted(self.f.s,self.b,self.j,self.f.store,self.f.day))
        self.submit(self.row)
        self.assertEqual(self.story['status'],'In review')

    def test_scope_limited(self):
        self.row.update(unchanged_scope=False,exception='qa/1',scope='Desktop only')
        records=self.j['context']['evidence']
        records['qa/1']=dict(at=v.pi.now(),kind='member',story='task',text='The founder accepted desktop only')
        self.assertTrue(br.validate(self.story,self.row,records))
        records['qa/1']['story']='other'
        self.assertFalse(br.validate(self.story,self.row,records))

    def test_keep_protected_requests(self):
        cycle=dict(decision='Will you move export to Done and deploy?')
        self.x['autonomy'].update(current='test',cycles={'test':cycle})
        self.submit(self.row)
        self.assertIn('decision',cycle)
        cycle['decision']='Will you move export to Done on the board?'
        br.clear_routine(self.b,[self.story],'receipt')
        self.assertIn('resolved_question',cycle)

    def test_blocked_requires_corroboration(self):
        self.story.update(status='Blocked')
        source=dict(kind='plan',at=v.pi.now(),story='task',text='Export is no longer blocked. Preparing the file.')
        self.j['context']['evidence']['plan/result']=source
        r=dict(source='plan/result',working=True,progress='The export is being prepared.')
        br.update_hold(self.b,self.story,r,self.j,'job')
        self.assertEqual(self.story['status'],'Blocked')
        br.update_hold(self.b,self.story,dict(r,blocker_cleared=True),self.j,'job')
        self.assertEqual(self.story['status'],'In progress')

    def test_withdraw_forecast_keeps_dates(self):
        approved=self.story['end']
        self.submit(dict(story='task',verdict='hold',reason='QA pending',obsolete_forecast=True,
                         forecast_reason='The reported delay has been withdrawn by QA.'))
        self.assertEqual(self.story['end'],approved)
        self.assertEqual(self.story['status'],'In review')
        self.assertEqual(self.x['forecasts']['task']['resolution'],'Obsolete')

    def test_backlog_tracking_preserves_source_and_team(self):
        import initiatives
        from types import SimpleNamespace
        self.submit(self.row)
        server=SimpleNamespace(initiative_jobs={})
        v.pi.save_json(self.f.data,v.sprints.FILE,self.f.s)
        def api(**kw):
            return initiatives.api(server,self.f.data,{},kw)
        item,=api()['followups']
        body=dict(action='followup_status',team='other',board=self.b['id'],story='task',id=item['id'],
                  status='Resolved',previous='Open',evidence='New documentation verified')
        with self.assertRaises(ValueError):
            api(**body)
        body['team']=self.b['team']
        api(**body)
        self.assertEqual(api()['followups'][0]['status'],'Resolved')
        with self.assertRaises(ValueError):
            api(**body)
        self.assertEqual(v.sprints.load(self.f.data)['boards'][0]['stories'][0]['status'],'Done')

    def test_newer_contradiction(self):
        records=self.j['context']['evidence']
        records['qa/later']=dict(story='task',kind='member',at='2099',text='Acceptance withdrawn.')
        self.assertFalse(br.validate(self.story,self.row,records))

    def test_duplicates_only_same_open_question(self):
        self.x['inbound']={k:dict(at=v.pi.now(),kind='question',text=q,channel='north',reference='north-po')
                          for k,q in [('a','Approve budget A?'),('b','Approve budget A?'),('c','Approve budget B?')]}
        self.x['decision_register']={k:dict(state='open',events=[]) for k in self.x['inbound']}
        self.tick()
        self.tick()
        self.assertEqual(self.t['duplicates'],{'b':'a'})
        self.assertEqual([r['state'] for r in self.x['decision_register'].values()],['open','duplicate','open'])

    def test_mixed_status_in_one_reply(self):
        records=self.j['context']['evidence']
        records['in/one']['text']='The export and import are accepted. Audit decisions are not yet recorded.'
        self.assertTrue(br.validate(self.story,self.row,records))
        records['in/one']['text']='The export is not yet accepted. Import passed.'
        self.assertFalse(br.validate(self.story,self.row,records))
