import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import team_capacity as cap,po_monitor as m

class Capacity(unittest.TestCase):
    def setUp(self):
        self.team=dict(id='garden',named=[dict(name=n,role=r) for n,r in [('P','Product Owner'),('A','Engineering'),('B','QA'),('C','QA'),('D',None)]])
        self.rows=cap.roster(self.team,dict(engineering=dict(members={'A':dict(cli='test'),'B':dict(cli='test'),'C':dict(paused=True),'X':dict(cli='test')})))
        self.q=dict(id='q',state='running',team_roster=self.rows,started='2099-01-01')
        self.f=dict(team='garden',id='f',board='b',planning=self.q)
        self.b=dict(id='b',team='garden',phase='review',version=1,definition_request='now',start='2099-01-01',end='2099-01-10',plan=dict(goal='Garden',members={'A':dict(assigned=5,available=12)}),
                    stories=[dict(title='Plant',owner='A',hours=5),dict(title='Water',status='Deferred')])
        self.state=dict(boards=[self.b],briefs=[self.f])
    def events(self):
        return list(m.session_jobs(self.team,[],self.state,''))
    def test_roster(self):
        self.assertEqual([x['member'] for x in self.events()],['A','B'])
        self.assertFalse(cap.job(self.f,self.b,'B',{},self.state)['actual_assignment'])
        with self.assertRaises(ValueError):cap.collect(self.f,self.b,self.events()[0],dict(available=250,basis='bad'))
        for e in self.events():cap.collect(self.f,self.b,e,dict(available=None,basis='No hours verified'))
        self.assertEqual([x['kind'] for x in self.events()],['staffing'])
        event=self.events()[0]
        role=dict(role='QA',indexes=[0],members=['B'],status='gap',extra=1,reason='Testing',alternative='Pair')
        with self.assertRaises(ValueError):cap.save_staffing(self.f,self.b,event,dict(roles=[dict(role,members=['X'])]))
        with self.assertRaises(ValueError):cap.save_staffing(self.f,self.b,event,dict(roles=[dict(role,indexes=[])]))
        cap.save_staffing(self.f,self.b,event,dict(roles=[role]))
        self.assertEqual([x['kind'] for x in self.events()],['support'])
        self.assertEqual(list(self.b['plan']['members']),['A'])
        self.assertEqual(len(cap.view(self.f,self.b,self.rows)[1]['work']),1)
        self.q['staffing_request']=dict(id='scenario',note='Compare QA')
        self.assertEqual(self.events()[0]['kind'],'staffing')
        self.assertEqual(self.events()[0]['request'],'scenario')
        self.assertEqual(self.events_with_active()[0]['kind'],'definitions')
        self.b['stories'][0]['title']='Different'
        self.assertEqual([x['member'] for x in self.events()],['A','B'])
    def events_with_active(self):
        return list(m.session_jobs(self.team,[],self.state,'',inflight='q:definitions:b:1:'))
    def test_team_boundary(self):
        self.assertFalse(list(m.session_jobs(dict(id='other'),[],self.state,'')))
        self.q['state']='paused'
        self.assertFalse(self.events())

    def test_survey_is_not_the_voting_roll(self):
        payload=dict(task='',enrolled_participants=['A','B','X'],
                     readiness=dict(context=dict(voters=['A','P'],plan=self.b['plan'])))
        cap.guide(payload,self.f,self.b)
        self.assertEqual(payload['enrolled_participants'],['A'])
        self.assertEqual(payload['readiness']['context']['voters'],['A','P'])
        self.assertIn('B',[p['name'] for p in payload['teams_roster']])
        self.assertIn('readiness.context.voters',payload['task'])

    def test_cross_role_support(self):
        self.q['team_roster'].append(dict(name='Z',role='Builder',status='Enrolled'))
        for e in self.events():
            cap.collect(self.f,self.b,e,dict(available=None,basis='Can test',estimates=[dict(index=0)]))
        cap.save_staffing(self.f,self.b,self.events()[0],dict(roles=[
            dict(role='QA',indexes=[0],members=['B'],status='unknown',extra=0,reason='Check',alternative='Pair')]))
        ev,=self.events()
        self.assertEqual(ev['member'],'B')
        cap.support_reply(self.f,self.b,ev,{},dict(agreed=False,basis='No time'))
        ev,=self.events()
        self.assertEqual(ev['member'],'Z')
        job=cap.support_job(self.f,self.b,ev,{},self.state)
        self.assertEqual(job['role'],'QA')
        self.assertEqual([x['title'] for x in job['stories']],['Plant'])
        answer=dict(agreed=True,available=2,basis='Can test',estimates=[dict(index=0,hours=3,start='2099-01-01',end='2099-01-02')])
        with self.assertRaises(ValueError):cap.support_reply(self.f,self.b,ev,{},answer)
        answer['available']=4
        cap.support_reply(self.f,self.b,ev,{},answer)
        self.assertEqual(self.events()[0]['kind'],'definitions')
        self.assertTrue(cap.coverage(self.f,self.b)[0]['reply']['agreed'])
        self.assertEqual(self.b['stories'][0]['owner'],'A')
        self.b['stories'][0]['hours']=6
        self.assertFalse(cap.coverage(self.f,self.b)[0]['reply'])
        self.b['approvals']={'goal':True}
        self.assertFalse(list(cap.support_events(self.f,self.b)))
