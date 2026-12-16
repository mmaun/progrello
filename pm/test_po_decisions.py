import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import po_decisions as d
import execution
a=d.auth
auto=d.autonomy

class Decisions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)
        self.day=t=a.today()
        self.portfolio=dict(teams=[dict(id='blue')])
        self.x=x=dict(rounds={},channel=dict(reference='po',id='C',at='2020',received=True),
           routing=dict(reference='po',channel='C',enabled=True,targets={'Engineer':'pin'}),
           inbound=dict(M=dict(at=d.pi.now(),reference='po',text='Please approve a local fix and test',kind='question')))
        self.b=b=dict(id='B',name='Current',team='blue',start=t,end=t,started=t,phase='started',version=1,activity=[],
            approvals=dict(goal=t,scope=t,capacity=t),plan=dict(goal='Deliver',members={'Engineer':{}}),
            stories=[dict(id='S',owner='Engineer',title='Feature',start=t,end=t,status='To do',acceptance='Tested')],execution=x)
        auto.toggle(b,True,t)
        self.state=dict(boards=[b])
        auto.accept(b,self.job(),dict(summary='Waiting',assignments=[]),t)
        self.save()
        self.store=dict(teams=dict(blue=dict(rules=a.DEFAULT.copy(),paused=False)),sprints={},requests={},history=[])
        self.policy()
    def save(self):d.pi.save_json(self.data,d.sprints.FILE,self.state)
    def policy(self):d.pi.save_json(self.data,a.FILE,self.store)
    def job(self):return next(auto.jobs(self.b,self.day))
    def cards(self):
        view=dict(self.b)
        d.present(view,a.load(self.data))
        return view['decision_cards']
    def choose(self,action,card=None,**opts):
        r=card or self.cards()[0]
        d.respond(self.data,self.b,dict(request=r['id'],revision=r['revision'],decision=action,note='Why?',**opts),self.portfolio)
    def plan(self):
        self.assertTrue(d.schedule(self.data,self.b))
        self.assertEqual(auto.payload(self.b,self.job(),self.day)['candidates'],['S'])
        row=dict(id='S',owner='Engineer',mode='implement',instruction='Offline fix',ready=True,prerequisites='Checked',rationale='Feature owns the issue')
        auto.accept(self.b,self.job(),dict(summary='Ready',assignments=[row]),self.day)
        self.save()
    def gate(self):
        return a.gate(self.data,self.b,self.job(),auto.payload(self.b,self.job(),self.day),'pin')
    def test_automatic_local(self):
        d.incoming(self.data,self.b,'M')
        self.plan()
        self.assertIsNone(self.gate())
        self.assertFalse(self.cards())
        self.assertFalse(d.schedule(self.data,self.b))
    def test_mixed_request_goes_to_po_only(self):
        self.x['inbound']['M']['text']='Fix needs a founder go. Push and rerun rehearsal.'
        card=self.cards()[0]
        self.assertNotIn('choices',card)
        with self.assertRaises(ValueError):self.choose('approve')
        with self.assertRaises(ValueError):self.choose('assess',story='S')
        d.incoming(self.data,self.b,'M')
        self.assertFalse(self.cards())
        self.plan()
        self.assertIsNone(self.gate())
        work=auto.payload(self.b,self.job(),self.day)
        self.assertFalse(work['release'])
        self.assertTrue(work['local_only'])
        self.assertNotIn('request',work)
    def test_invalid_owner_and_remote_step(self):
        self.choose('assess')
        d.schedule(self.data,self.b)
        row=dict(id='S',owner='Engineer',mode='implement',ready=True,instruction='Fix',rationale='Match',prerequisites='Ready')
        for changes in [dict(owner='Other'),dict(id='unknown'),dict(instruction='Push changes'),dict(rationale=''),dict(ready=False)]:
            with self.assertRaises(ValueError):
                auto.accept(self.b,self.job(),dict(summary='Invalid',assignments=[{**row,**changes}]),self.day)
    def test_no_policy_requires_approval(self):
        self.store['teams'].clear()
        self.policy()
        self.choose('assess')
        self.plan()
        self.assertIn('decision',self.gate())
        self.assertEqual(self.cards()[0]['story_title'],'Feature')
        self.choose('approve')
        self.assertIsNone(self.gate())
    def test_no_automatic_publishing(self):
        self.x['inbound']['M']['text']='Please approve push to the test branch.'
        d.incoming(self.data,self.b,'M')
        self.assertFalse(d.schedule(self.data,self.b))
        self.assertFalse(self.cards()[0]['can_assess'])
    def test_discussion_and_decline(self):
        self.choose('discuss')
        self.assertEqual(len(self.cards()),1)
        self.choose('decline')
        self.assertFalse(self.cards())
        self.assertFalse(d.schedule(self.data,self.b))
        self.assertEqual(len(self.x['messages']),2)
    def test_policy_change(self):
        self.choose('assess')
        self.store['teams']['blue']['paused']=True
        self.policy()
        d.schedule(self.data,self.b)
        self.assertFalse(self.cards()[0]['can_assess'])
        self.assertFalse(list(auto.jobs(self.b,self.day)))
    def test_wrong_po_and_expired(self):
        self.x['channel']['reference']='different'
        self.assertFalse(self.cards())
        self.x['channel']['reference']='po'
        card=self.cards()[0]
        self.b['end']='2000'
        with self.assertRaises(ValueError):self.choose('approve',card=card)
    def test_ask_once(self):
        self.store['teams']['blue']['rules']['implement']='ask'
        self.policy()
        d.incoming(self.data,self.b,'M')
        self.plan()
        self.assertIn('decision',self.gate())
        self.assertEqual(self.cards()[0]['kind'],'policy')
        self.choose('approve')
        self.assertIsNone(self.gate())
    def test_unverified_prerequisites(self):
        self.choose('assess')
        d.schedule(self.data,self.b)
        auto.accept(self.b,self.job(),dict(summary='Unclear',assignments=[]),self.day)
        self.assertFalse(self.cards())
        self.assertTrue(d.schedule(self.data,self.b))
        self.assertEqual(auto.payload(self.b,self.job(),self.day)['previous_review'],'Unclear')
        auto.accept(self.b,self.job(),dict(summary='Need evidence',assignments=[]),self.day)
        self.assertEqual(self.cards()[0]['reason'],'Need evidence')
    def test_close_without_grant(self):
        self.store['teams']['blue']['rules']['implement']='ask'
        self.policy()
        self.choose('assess')
        self.plan()
        self.assertIn('decision',self.gate())
        self.choose('resolve',resolution='external')
        self.assertEqual(self.gate(),'Closed without dispatch')
        self.assertFalse(self.cards())
    def test_record_only(self):
        card=self.cards()[0]
        self.choose('resolve',resolution='approved')
        self.assertFalse(self.cards())
        self.assertFalse(self.x.get('messages'))
        self.assertFalse(self.x.get('reviews'))
        self.assertFalse(a.load(self.data)['requests'])
        with self.assertRaises(ValueError):self.choose('resolve',card=card,resolution='approved')

class ScopedReviews(unittest.TestCase):
    cards=Decisions.cards
    choose=Decisions.choose
    save=Decisions.save
    policy=Decisions.policy
    job=Decisions.job
    def setUp(self):
        Decisions.setUp(self)
        self.x['inbound']['M'].update(kind='question',text=(
            'Founder go needed: rerun the invoice dev rehearsal from #42 head abcd123. '
            'Scope: dev only, synthetic accounts. Stop on the first error. '
            'No pre-PRD, no prod, no merge. To approve, the founder types: go rerun #42 dev rehearsal.'))
        d.sync.reconcile(self.b)

    def test_scope_confirmation(self):
        card=self.cards()[0]
        self.assertEqual(card['confirmation']['phrase'],'go rerun #42 dev rehearsal')
        for wrong in ['approve','go rerun #43 dev rehearsal','go rerun #42 dev rehearsal and merge']:
            with self.assertRaises(ValueError):self.choose('confirm_scope',card,phrase=wrong)
        self.assertNotIn('messages',self.x)
        self.choose('confirm_scope',card,phrase=card['confirmation']['phrase'])
        self.assertIn('abcd123',next(iter(self.x['messages'].values()))['note'])
        self.assertFalse(self.cards())
        with self.assertRaises(ValueError):self.choose('confirm_scope',card,phrase=card['confirmation']['phrase'])
        self.assertEqual(len(self.x['messages']),1)

    def test_no_mixed_or_stale(self):
        card=self.cards()[0]
        m=self.x['inbound']['M']
        m['text']=m['text'].replace('synthetic','push and deploy then synthetic')
        self.assertNotIn('confirmation',self.cards()[0])
        with self.assertRaises(ValueError):self.choose('confirm_scope',card,phrase=card['confirmation']['phrase'])

    def test_direct_rerun(self):
        self.x['inbound']['M']['at']='2022'
        def report(k,at,text):
            self.x['inbound'][k]=dict(kind='decision',reference='po',at=at,text=text)
            d.sync.reconcile(self.b)
        report('A','2023','Founder "Rerun the test" approves the rerun of the invoice dev rehearsal from #42 head abcd123. Dev only with synthetic records.')
        report('B','2024','PO acceptance: synthetic dev rehearsal rerun from abcd124 passed')
        self.assertFalse(d.sync.closed(self.x,'M'))
        self.assertNotIn('confirmation',self.cards()[0])
        report('C','2025','PO acceptance: synthetic dev rehearsal rerun from abcd123 passed')
        self.assertEqual(d.sync.record(self.x,'M')['state'],'external')
        self.assertFalse(self.cards())
        d.sync.reconcile(self.b)
        self.assertEqual(len(d.sync.record(self.x,'M')['events']),1)

    def test_plan_question(self):
        cycle=self.x['autonomy']['cycles'][self.x['autonomy']['current']]
        cycle['decision']='Founder: push the reviewed change?'
        card=next(r for r in self.cards() if r['kind']=='plan')
        with self.assertRaises(ValueError):self.choose('approve',card)
        self.choose('decline',card)
        self.assertFalse(any(r['kind']=='plan' for r in self.cards()))
