import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import sprint_readiness as sr


class Workload(unittest.TestCase):
    def setUp(self):
        self.reply=dict(basis="Velocity: none\nNet: 6 h\nExtra sprint support: 2 h",limit=None,done=True,vote=3)
        self.b=b=dict(id='b',team='example',start='2099-03-01',end='2099-03-14',
            stories=[dict(id='s',status='Ready',hours=4,owner='A'),dict(id='t',status='Deferred',hours=50)],
            plan=dict(members={'A':dict(available=6,assigned=4)}),pursuit=dict(replies={'A':self.reply}))
        self.ctx=sr.context(b,[],{})
        self.load=dict(method='hours',status='pass',velocity_history=False,extra_hours={'A':2},limit=None,evidence='No completed sprint history')
        self.capacity=dict(status='pass',evidence='Confirmed availability',hours={'A':dict(gross=10,support=2,other=2,leave=0,holidays=0)})
        self.vote=dict(status='pass',resolved=True,votes={'A':3},evidence='Confirmed after mitigation')
        sr.save(b,self.ctx,dict(readiness=dict(load=self.load,capacity=self.capacity,vote=self.vote)))

    def check(self,key='load'):
        checks=sr.inspect(self.b,dict(current=True,rows=[]),self.ctx)['checks']
        return next(x for x in checks if x['id']==key)['status']

    def test_exact_fit(self):
        self.assertEqual(self.check(),'pass')
        self.b['stories'][0]['hours']=5
        self.assertNotEqual(self.check(),'pass')

    def test_support_overload(self):
        self.reply.update(basis='Velocity: none\nNet: 6 h\nExtra sprint support: 3 h')
        self.load['extra_hours']['A']=3
        self.assertEqual(self.check(),'fail')

    def test_unknown_velocity_cannot_switch(self):
        for value in ['unknown','established','']:
            self.reply['basis']=f'Velocity: {value}\nNet: 6 h\nExtra sprint support: 2 h'
            self.assertEqual(self.check(),'pending')

    def test_cannot_switch_away_from_known_limit(self):
        self.reply['limit']=1
        self.assertEqual(self.check(),'pending')

    def test_missing_or_outdated(self):
        self.load.pop('extra_hours')
        self.assertEqual(self.check(),'pending')
        self.load.update(extra_hours={'A':2})
        self.capacity.update(status='pending')
        self.assertEqual(self.check(),'pending')
        self.capacity.update(status='pass')
        self.b['definition_request']='now'
        self.assertEqual(self.check(),'pending')

    def test_objections_and_low_votes(self):
        self.assertEqual(self.check('vote'),'pass')
        self.reply['basis']+='\nDelivery objection: deployment unavailable'
        self.assertNotEqual(self.check('vote'),'pass')
        self.reply.update(vote=2,basis='Delivery objection: none')
        self.vote['votes']['A']=2
        self.assertEqual(self.check('vote'),'fail')

    def test_established_team_uses_points(self):
        self.load.update(method='points',velocity_history=True,limit=5,points={'s':6})
        self.reply.update(points={'s':6},limit=5,basis='Velocity: established')
        self.assertEqual(self.check(),'fail')
        self.reply.update(points={'s':4})
        self.load.update(points={'s':4})
        self.assertEqual(self.check(),'pass')

    def test_review_escalation(self):
        import blockers
        f=dict(planning=dict(state='blocked',watch={},revision=0))
        q=f['planning']
        checks=sr.inspect(self.b,dict(current=True,rows=[]),self.ctx)['checks']
        blockers.followups(q,self.b,checks,1)
        self.assertFalse(blockers.escalate(f,self.b,2))
        self.assertTrue(blockers.escalate(f,self.b,86401))
        self.assertEqual(q['state'],'running')
        self.assertNotIn('watch',q)
        self.assertTrue(all('PO' in x['owners'] for x in self.b['definition_followup']['overdue']))
        self.assertFalse(blockers.escalate(f,self.b,86402))

    def test_independent_daily_budgets_include_weekend(self):
        import team_capacity as cap
        for _ in ('engineer','ops'):
            self.assertEqual(32,cap.window_budget('2026-12-19','2026-12-20','2026-12-18T09:00:00Z',16)['ceiling'])
        self.assertEqual(22,cap.window_budget('2026-12-19','2026-12-20','2026-12-19T18:00:00Z',16)['ceiling'])

    def test_target_increase_needs_confirmation(self):
        import blockers
        self.b.update(phase='review',approvals={})
        self.capacity['hours']['A']['gross']=14
        self.reply.update(at='2099-01-01T10:00:00Z',basis='Net: 10 h\nExtra sprint support: 2 h')
        self.b['pursuit']['policy']=dict(target_hours_per_session=16)
        m=self.b['plan']['members']['A']
        blockers.reconcile(self.b,self.ctx)
        self.assertEqual(6,m['available'])
        self.reply['basis']+='\nSession target: 16 h'
        blockers.reconcile(self.b,self.ctx)
        self.assertEqual(10,m['available'])

    def test_consistent_net_equation_and_total(self):
        self.reply.update(basis='Net: 10 - 2.5 - 1.5 = 6 h, an upper bound.\nNet: 6 h')
        self.assertEqual(sr.owner_hours(self.reply,'Net'),6)
        self.reply.update(basis='- Net: 10 - 2.5 - 1.5 = 6 h. This is an upper bound.\nNet: 6 h')
        self.assertEqual(sr.owner_hours(self.reply,'Net'),6)
        self.reply.update(basis='- Net: 10 - 2.5 - 1.5 = 6 h. Estimated only, shared quota unknown.\nNet: 6 h')
        self.assertEqual(sr.owner_hours(self.reply,'Net'),6)
        self.reply.update(basis='Net: 10 - 2 = 6 h\nNet: 6 h')
        self.assertIsNone(sr.owner_hours(self.reply,'Net'))
        self.reply.update(basis='Net: 7 h\nNet: 6 h')
        self.assertIsNone(sr.owner_hours(self.reply,'Net'))

    def test_targeted_clarification(self):
        import blockers
        f=dict(planning=dict(watch=dict(version=0),state='blocked',concerns=[dict(check='vote',label='Vote',owners=['PO','A'])]))
        self.b.update(version=0,activity=[])
        self.b['pursuit'].update(stage='waiting',round=1)
        self.vote['follow_up']=dict(owner='A')
        with self.assertRaises(ValueError):blockers.clarify(f,self.b,{},'wrong')
        blockers.clarify(f,self.b,dict(engineering=dict(members={'A':{}})),'vote')
        self.assertEqual(['A'],self.b['pursuit']['owners'])
        self.assertNotIn('watch',f['planning'])

    def test_story_planning_review(self):
        s=self.b['stories'][0]
        s.update(title='Search',start='2099-03-02',end='2099-03-09')
        self.b.pop('pursuit')
        ctx=sr.context(self.b,[],{})
        report=dict(current=True,rows=[dict(id='s',quality=True,gaps=[])])
        row=dict(state='managed',reason='Scheduled handoff',checkpoint='2099-03-08',mitigation='Use the agreed test fixture')
        dor=dict(status='pass',evidence='Scope reviewed',invest={'s':True})
        link=dict(story='s',owner='A',coordinated=True)
        deps=dict(mapped=True,coordinated=True,dependency_rows=[link])
        answer=dict(readiness=dict(dor=dor,dependencies=deps))
        def check(policy=True):
            sr.save(self.b,ctx,answer,story_policy=policy)
            return next(c for c in sr.inspect(self.b,report,ctx)['checks'] if c['id']=='dor')['status']
        self.assertEqual(check(False),'pass')
        self.assertEqual(check(),'pending')
        dor['assessments']={'s':row}
        self.assertEqual(check(),'pass')
        for key,value in [('checkpoint','2099-03-10'),('mitigation',''),('checkpoint','bad'),('state','blocked')]:
            original=row[key]
            row[key]=value
            self.assertNotEqual(check(),'pass')
            row[key]=original
        link['owner']='B'
        self.assertEqual(check(),'fail')
        link.update(owner='A',coordinated=False)
        self.assertEqual(check(),'fail')
        row.update(state='ready')
        self.assertEqual(check(),'pass')
        for key,value in [('owner','B'),('hours',0),('end',None),('end','2099-03-16')]:
            original=s[key]
            s[key]=value
            self.assertNotEqual(check(),'pass')
            s[key]=original
        report['rows'][0]['quality']=False
        self.assertEqual(check(),'fail')
