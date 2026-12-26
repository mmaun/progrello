"""Offline tests. No worker, network, planner or model required."""
import json
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
import authority
import programme_manager
import programme_memory as m
import refinement


class MemoryTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)
        self.pm=programme_manager.Manager(self.data,None)
        self.pm.api(dict(action='configure',enabled=True,limit=1,clarify=False))
        self.now=authority.today()
        self.story=dict(id='x',status='Blocked',title='Magenta',note='access denied PRIVATEEXAMPLE',updated=self.now)
        self.board=dict(id='s',team='a',phase='started',started=True,start=self.now,end=self.now,stories=[self.story])
        self.state=dict(boards=[self.board])
        self.policy=dict(teams={'a':dict(rules=authority.DEFAULT)},sprints={})
        self.plan=dict(teams={})

    def save(self):
        for f,obj in [('sprints.json',self.state),('refinement.json',self.plan),(authority.FILE,self.policy)]:
            (self.data/f).write_text(json.dumps(obj))
        self.pm.refresh_memory()
        self.assertIsNone(self.pm.memory_problem)
        self.assertEqual(json.loads((self.data/authority.FILE).read_text()),self.policy)

    def read(self,team='a',**args):
        return self.pm.api(dict(action='recall',team=team,**args))

    def outcomes(self,team,values,date=None):
        self.plan['teams'][team]=dict(cards=[dict(id='x',stage=5,title='Alpha',history=[
            dict(action='Planning check outcome',at=date or self.now,method='trace',passed=v,step=5)
            for v in values])])

    def test_private_replay_and_scope(self):
        self.save()
        v=self.read(query='Magenta')
        self.assertEqual(2,len(v['records']))
        self.assertIn('unconfirmed access',str(v))
        self.assertEqual([],self.read('b',query='Magenta')['records'])
        with closing(self.pm.connect()) as db:
            n=db.total_changes
            m.sync(db,self.data)
            self.assertEqual(n,db.total_changes)
            self.assertNotIn('PRIVATEEXAMPLE',str([tuple(r) for r in db.execute('SELECT * FROM experience')]))
            if m.indexed(db):db.execute('DROP TABLE experience_search')
            self.assertEqual(2,len(m.search(db,'a','Magenta')))
        self.pm=programme_manager.Manager(self.data,None)
        self.assertEqual(v['records'],self.read(query='magenta')['records'])
        self.assertEqual(0,self.pm.api()['calls'])

    def test_contradiction_then_correction(self):
        self.story['resolution']=[dict(label='Done',at=self.now)]
        self.save()
        self.assertIn('Conflict',str(self.read()))
        self.story.update(status='Done',note='offline only',acceptance_history=[dict(scope='offline')])
        self.save()
        self.assertNotIn('Conflict',str(self.read()))
        self.assertIn('offline limits',str(self.read()))
        self.assertFalse(self.read(query='access')['records'])
        self.state['boards']=[]
        self.save()
        self.assertEqual(0,self.read()['total'])

    def test_authority_rechecked_without_writing(self):
        self.save()
        self.assertEqual('Local recall',self.read()['modes']['sprint/s'])
        existing={'story/z':'other','story/x':'evidence'}
        with closing(self.pm.connect()) as db:
            def first():
                return next(iter(m.rank(db,self.policy,self.state,self.board,'Magenta',existing)))
            self.assertEqual('story/x',first())
            self.policy['teams']['a']['paused']=True
            self.assertEqual('story/z',first())
        self.save()
        self.assertEqual('Observe only',self.read()['modes']['sprint/s'])
        self.policy['teams']['a']=dict(rules=dict(authority.DEFAULT,route='deny'))
        self.save()
        self.assertEqual('Observe only',self.read()['modes']['sprint/s'])
        self.policy['teams']={}
        self.policy['sprints'][authority.scope_id('a','s')]=dict(rules=authority.DEFAULT)
        self.save()
        self.assertEqual('Local recall',self.read()['modes']['sprint/s'])
        self.assertIsNone(m.guidance(self.data,'a',5))
        self.board['phase']='closed'
        self.save()
        self.assertEqual('Observe only',self.read()['modes']['sprint/s'])

    def test_effectiveness_mute_decay_retire(self):
        self.outcomes('a',[True,True])
        self.save()
        self.assertEqual(75,next(l['confidence'] for l in self.read()['lessons'] if l['step']=='5'))
        self.assertIn('trace',m.guidance(self.data,'a',5)['prefer'])
        for mute in [True,False]:
            self.pm.api(dict(action='lesson',team='a',method='trace',step='5',muted=mute))
            self.assertEqual(mute,'trace' in m.guidance(self.data,'a',5)['avoid'])
        self.outcomes('a',[True,True,False,False])
        self.save()
        self.assertEqual('Retired',next(l['status'] for l in self.read()['lessons'] if l['step']=='5'))
        self.outcomes('a',[True,True],'2000-01-01')
        self.save()
        self.assertEqual('Expired',next(l['status'] for l in self.read()['lessons'] if l['step']=='5'))

    def test_sharing_and_disable(self):
        for t in ['b','c']:
            self.policy['teams'][t]=dict(rules=authority.DEFAULT)
            self.outcomes(t,[True,True])
            self.save()
            guidance=m.guidance(self.data,'a',5)
            self.assertEqual(['trace'] if t=='c' else [],refinement.advice({},dict(stage=5),guidance))
        self.assertFalse(self.read(query='Alpha')['records'])
        def setopts(enabled=True,adjust=True):
            self.pm.api(dict(action='learning',enabled=enabled,adjust=adjust,share=False))
        setopts()
        self.assertFalse(m.guidance(self.data,'a',5)['prefer'])
        setopts(adjust=False)
        self.assertIsNone(m.guidance(self.data,'a',5))
        self.assertEqual('Observe only',self.read()['modes']['sprint/s'])
        setopts(enabled=False)
        self.assertEqual(0,self.read()['total'])
        self.assertEqual(self.state,json.loads((self.data/'sprints.json').read_text()))
