import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import decision_sync as sync
import po_decisions as decisions
import execution

class Sync(unittest.TestCase):
    def setUp(self):
        self.x=x=dict(channel=dict(id='C',reference='paired',received='yes',answered='yes',at='2025'),inbound={},rounds={})
        self.b=dict(team='blue',id='sprint',phase='started',started='2025',start='2025',end='2099',
            execution=x,approvals=dict(goal=True),stories=[],holds=['No release'])
        self.post('a','Founder decision: update the older database version and revise the runbook? A) Update B) Wait',kind='question')
        self.ref=sync.ref(self.b,'a')
    def post(self,key,text,kind='decision',**kwargs):
        self.x['inbound'][key]=dict(dict(kind=kind,text=text,reference='paired',channel='C',at='2026-01-02T00:00:0'+str(len(self.x['inbound']))+'+00:00'),**kwargs)
    def report(self,key,tail):
        self.post(key,'Decision '+self.ref+' | '+tail)
        sync.reconcile(self.b)
    def row(self):return sync.record(self.x,'a')
    def test_confirm_replay(self):
        self.report('b','approved | Option A')
        self.assertTrue(sync.closed(self.x,'a'))
        self.assertEqual(self.row()['option'],'Option A')
        self.assertFalse(sync.reconcile(self.b))
        self.assertEqual(len(self.row()['events']),1)
        self.assertEqual(self.b['holds'],['No release'])
        self.assertEqual(self.b['approvals'],dict(goal=True))
        self.assertNotIn('reviews',self.x)
        self.assertNotIn('messages',self.x)
    def test_conflicts(self):
        self.report('b','approved | Option A')
        self.report('c','approved | Option B')
        self.assertEqual(self.row()['state'],'conflict')
        self.assertFalse(sync.closed(self.x,'a'))
        sync.manual(self.b,'a',dict(resolution='external'))
        self.assertFalse(sync.reconcile(self.b))
        self.assertTrue(sync.closed(self.x,'a'))
    def test_partial(self):
        self.report('b','partial | Documentation still pending')
        self.assertFalse(sync.closed(self.x,'a'))
        decisions.present(self.b,dict(teams={},sprints={},requests={}))
        self.assertEqual(self.b['decision_cards'][0]['reason'],'Documentation still pending')
    def test_out_of_scope(self):
        line='Decision '+self.ref+' | approved | Option A'
        self.post('b',line,reference='other')
        self.post('c',line,channel='older')
        self.post('d',line,at='2025-12-15')
        self.post('e',line.replace(self.ref,sync.ref(dict(self.b,team='red'),'a')))
        self.post('f',line.replace(self.ref,sync.ref(dict(self.b,id='other'),'a')))
        sync.reconcile(self.b)
        self.assertFalse(sync.closed(self.x,'a'))
    def test_context_requires_reply(self):
        self.post('b','Founder confirmed option A for the database version and runbook update.')
        self.assertTrue(sync.reconcile(self.b))
        self.assertFalse(sync.closed(self.x,'a'))
        self.assertFalse(sync.reconcile(self.b))
        self.assertEqual(len(self.x['messages']),1)
        state=dict(boards=[self.b])
        evt=next(execution.jobs('blue',state,'2026'))
        self.assertEqual(execution.payload(state,'blue',evt)['reference'],self.ref)
        execution.accept(state,'blue',evt,dict(reply='Decision '+self.ref+' | approved | Option A'),[])
        self.assertTrue(sync.closed(self.x,'a'))
        self.assertFalse(execution.conversation(self.b))
    def test_context_ambiguous(self):
        self.post('b',self.x['inbound']['a']['text'],kind='question')
        self.post('c','Founder approved the database version and runbook update. Option A.')
        sync.reconcile(self.b)
        self.assertFalse(self.x.get('messages'))
    def test_manual_supersedes_check(self):
        self.post('b','Founder confirmed option A for the database version and runbook update.')
        sync.reconcile(self.b)
        sync.manual(self.b,'a',dict(resolution='approved',evidence='b',note='Already approved'))
        self.assertEqual(self.row()['events'][0]['source'],'b')
        self.assertEqual(self.row()['option'],'Option A')
        self.assertFalse(list(execution.jobs('blue',dict(boards=[self.b]),'2026')))
        with self.assertRaises(ValueError):sync.manual(self.b,'a',dict(resolution='invalid'))
    def test_unclear_option(self):
        self.report('b','approved | Option Z')
        self.assertFalse(sync.closed(self.x,'a'))
    def test_checkin_bound_to_original_verified_session(self):
        sync.reconcile(self.b)
        record=dict(task='turn',decision_binding=dict(channel='C',po='paired',refs=[self.ref]))
        reply=dict(decision_updates=['Decision '+self.ref+' | approved | Option A'])
        for wrong in [dict(channel='D'),dict(po='other'),dict(refs=[])]:
            sync.apply_reply(self.b,dict(record,decision_binding={**record['decision_binding'],**wrong}),reply)
            self.assertFalse(sync.closed(self.x,'a'))
        sync.apply_reply(self.b,record,reply)
        sync.apply_reply(self.b,record,reply)
        self.assertEqual(len(self.row()['events']),1)
        self.assertTrue(sync.closed(self.x,'a'))
