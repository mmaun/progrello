import unittest,sys,os,socket
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import engineering as e, po_monitor as m, estimate_worker as worker

class Routing(unittest.TestCase):
    def setUp(self):
        self.team=dict(id='another-team')
        self.b=dict(id='brief',created='2030-02-01',version=4,team=self.team['id'],auto_estimate=True,
                    draft=dict(goal='Outcome',window=dict(id='2030-02-01',end='2030-02-06'),stories=[dict(title=t,acceptance=t) for t in ['A','B']]))
        self.r=dict(id='r',team=self.team['id'],people=[dict(name=n,role='Developer') for n in ('One','Two')])
        e.assign(self.b,self.r,dict(hours_per_day=24),dict(owners=['One','Two']))
    def events(self):
        return list(m.pending(self.team,[self.r],dict(briefs=[self.b]),''))
    def reply(self,i,h=6):
        e.record(self.b,['One','Two'][i],dict(agreed=True,available=32,basis='Confirmed',blockers='none',
              estimates=[dict(index=i,hours=h,start='2030-02-01',end='2030-02-01')]))
    def test_route(self):
        self.assertEqual(2,len(set(map(m.event_id,self.events()))))
        self.assertEqual(['A'],[s['title'] for s in e.job(self.b,'One',dict(boards=[]))['stories']])
        self.reply(0)
        self.assertEqual(['Two'],[x['member'] for x in self.events()])
        self.reply(1)
        self.assertEqual(['consolidate'],[x['kind'] for x in self.events()])
        body=dict(start='2030-02-01',members=[dict(name=n,available=32) for n in ('One','Two')],
           work=[dict(title=k,acceptance=k,owner=n,hours=6,start='2030-02-01',end='2030-02-01') for k,n in zip('AB',['One','Two'])])
        e.validate(self.b,body)
        body['work'][0]['hours']=4
        with self.assertRaises(ValueError):e.validate(self.b,body)
    def test_invalid(self):
        with self.assertRaises(ValueError):self.reply(0,25)
        with self.assertRaises(ValueError):e.assign(self.b,self.r,{},dict(owners=['Unknown','Two']))
        self.reply(0)
        with self.assertRaises(ValueError):self.reply(0)
        e.record(self.b,'Two',dict(agreed=False,basis='Busy',blockers='Dependency'))
        with self.assertRaises(ValueError):e.validate(self.b,{})
    def test_correction(self):
        import resolution
        self.reply(0)
        e.record(self.b,'Two',dict(agreed=False,basis='Capacity',blockers='Waiting'))
        payload=resolution.reduction(self.b)
        self.assertEqual([r['index'] for r in payload['eligible']],[1])
        with self.assertRaises(ValueError) as error:
            e.reduce_scope(self.b,dict(defer=[dict(index=0,reason='invalid')]))
        resolution.guide(payload,dict(correction=resolution.advice(error.exception),attempts=2))
        self.assertIn('protected stories',payload['task'])
        self.assertEqual(self.b['version'],4)
        self.assertEqual(resolution.register(self.b)[0]['id'],'decline:Two')
        e.reduce_scope(self.b,dict(defer=[dict(index=1,reason='Declined')]))
        self.assertEqual(self.events()[0]['kind'],'consolidate')
        self.assertEqual(e.active(self.b['estimation']),['One'])
        self.assertEqual(resolution.register(self.b)[0]['id'],'plan')
        self.assertEqual(e.confirmed_scope(self.b,self.r)['work'][0]['hours'],6)
        self.assertIsNone(resolution.advice(ValueError('untrusted exception')))

    def test_peer(self):
        a,b=socket.socketpair()
        with a,b:
            worker.verify(a,os.getuid())
            with self.assertRaises(PermissionError):worker.verify(a,os.getuid()+1)
            worker.send(a,{'request':1})
            self.assertEqual(worker.receive(b),{'request':1})
if __name__=='__main__': unittest.main()
