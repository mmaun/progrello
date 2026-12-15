import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import alignment as a
import po_monitor as monitor

class Alignment(unittest.TestCase):
    def setUp(self):
        self.p=dict(teams=[dict(id='team',active_epics=['e'])],
            strategy=dict(vision=dict(text='Access'),themes=[dict(id='t',title='Access')]),
            epics=[dict(id='e',themes=['t'],features=['f'])],
            features=[dict(id='f',epic='e',stories=['s'])],
            stories=[dict(id='s',epic='e',feature='f',milestone_ids=['m'])],
            milestones=[dict(id='m',story_refs=['s'],end='2030-01-04')])
        self.b=dict(id='b',phase='review',version=1,team='team',start='2030-01-01',end='2030-01-06',plan=dict(goal='Access'),
            stories=[dict(id='s',existing_id='s',status='To do',feature='f',epic='e',start='2030-01-01',end='2030-01-03'),dict(status='Deferred')])
        self.answer=dict(goal='Enable access',epics={'e':dict(outcome='Member access',success='All checks pass',theme='t')},
            features={'f':dict(benefit='Member access',acceptance='Given membership When signed in Then access works')},
            stories={'s':dict(story='As a member, I want access so that I can work.',acceptance='Given a member When logged in Then allow access',consistent=True,reason='Matches access')})
    def review(self):
        a.save(self.p,self.b,self.answer,a.digest(a.snapshot(self.p,self.b)))
        return a.inspect(self.p,self.b)
    def test_exact_label_and_pending_review(self):
        self.p['epics'][0]['title']='Membership'
        self.p['features'][0]['title']='Member access'
        story=self.b['stories'][0]
        story.update(epic='e Membership',feature='f Member access')
        report=a.inspect(self.p,self.b)
        self.assertFalse(report['ready'])
        self.assertEqual(report['rows'][0]['gaps'],[])
        self.assertTrue(self.review()['ready'])
        story['feature']='f Other access'
        self.assertFalse(a.inspect(self.p,self.b)['rows'][0]['linked'])

    def test_reallocated(self):
        self.p['stories'][0].update(disposition='Re-scoped',milestone='m2')
        self.assertFalse(self.review()['ready'])
        self.p['milestones'].append(dict(id='m2',story_refs=['s']))
        self.assertEqual(self.review()['rows'][0]['targets'],['m2'])
    def test_dates_and_baseline(self):
        self.assertTrue(self.review()['ready'])
        self.p['milestones'][0]['end']='2030-01-02'
        self.assertFalse(a.inspect(self.p,self.b)['current'])
        self.assertEqual(self.review()['targets'][0]['late'],1)
        self.p['milestones'][0].update(end='2030-01-05',target_text='stale baseline')
        self.assertFalse(self.review()['ready'])
    def test_definition_format_and_scope(self):
        self.assertTrue(self.review()['ready'])
        self.answer['stories']['s']['story']='Add access'
        self.assertFalse(self.review()['ready'])
        self.answer['stories']={}
        with self.assertRaises(ValueError):self.review()
    def test_parent_mismatch(self):
        self.p['features'][0]['epic']='another'
        self.assertFalse(self.review()['ready'])
    def test_queue_once(self):
        self.b['definition_request']='2030-01-01'
        pending=lambda:list(monitor.pending(self.p['teams'][0],[],dict(boards=[self.b]),''))
        self.assertEqual([j['kind'] for j in pending()],['definitions'])
        self.review()
        self.assertFalse(pending())
if __name__=='__main__':unittest.main()
