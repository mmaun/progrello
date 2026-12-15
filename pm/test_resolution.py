"""Exercise the review loop without calling an external agent."""
import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import resolution as r, po_monitor as monitor
from copy import deepcopy

class ReviewLoop(unittest.TestCase):
    def setUp(self):
        self.reply=dict(agreed=True,available=8,estimates=[dict(index=0,hours=5,start='2030-01-01',end='2030-01-02')],
                        basis='The staging image build was verified today.',blockers='None')
        self.b=dict(id='b',team='t',plan=dict(goal='Ship',members={'Alice':dict(available=8,assigned=5)}),
                    version=1,phase='review',start='2030-01-01',end='2030-01-05',activity=[],
                    holds=['Confirm staging image build. Owner: Alice','Require staging image approval. Owner: founder'],
                    stories=[dict(id='s',title='Image',status='To do',owner='Alice',start='2030-01-01',end='2030-01-02')],definitions={'signature':'x'})
        self.f=dict(team='t',auto_estimate=True,draft=dict(goal='Ship',stories=[dict(title='Image')],window=dict(id='2030-01-01',end='2030-01-05')),
                    estimation=dict(policy=dict(hours_per_day=24),owners=['Alice'],replies={'Alice':deepcopy(self.reply)}))
        self.config=dict(engineering=dict(members={'Alice':{}}))
        self.ctx=dict(holds=self.b['holds'])
    def check(self):
        return r.prepare_review({},self.b,self.f,self.ctx,self.config,'2030-01-01')
    def test_owner(self):
        self.assertTrue(self.check())
        self.assertFalse(self.check())
        self.assertEqual(list(monitor.pending(dict(id='t'),[],dict(boards=[self.b]),''))[0]['kind'],'verify')
        self.assertFalse(r.verification(self.f,self.b,'Alice',dict(boards=[self.b]))['commitments'])
        r.collect(self.b,self.f,'Alice',self.reply)
        self.assertTrue(self.b['definition_request'])
        r.resolve_holds(self.b,dict(resolved_holds=[dict(index=i,owner='Alice',quote=self.reply['basis']) for i in (0,1)]))
        self.assertEqual(len(self.b['holds']),1)
        self.assertIn('founder',self.b['holds'][0])
    def test_mismatch(self):
        self.check()
        self.b['stories'][0]['title']='Different scope'
        r.collect(self.b,self.f,'Alice',dict(self.reply,available=6))
        self.assertTrue(self.b['check_results']['Alice']['changed'])
        self.assertEqual(self.b['plan']['members']['Alice']['available'],8)
        r.resolve_holds(self.b,dict(resolved_holds=[dict(index=0,owner='Alice',quote=self.reply['basis'])]))
        self.assertEqual(len(self.b['holds']),3)
    def test_proposed_terms_need_po(self):
        self.b['stories'][0]['hours']=5
        self.check()
        r.collect(self.b,self.f,'Alice',dict(self.reply,available=6))
        self.assertEqual(self.b['plan']['members']['Alice']['available'],6)
        self.assertEqual(self.f['estimation']['replies']['Alice']['available'],8)
        self.assertEqual(self.b['check_results']['Alice']['previous']['member']['available'],8)
        r.accept_terms(self.b,dict(confirmed_estimate_owners=['Another']))
        self.assertEqual(len(self.b['holds']),3)
        r.accept_terms(self.b,dict(confirmed_estimate_owners=['Alice']))
        self.assertEqual(len(self.b['holds']),2)
        self.assertIn('founder',self.b['holds'][-1])
    def test_capacity_recheck_once(self):
        self.b['stories'][0]['hours']=5
        self.check()
        r.collect(self.b,self.f,'Alice',dict(self.reply,available=6))
        self.b['readiness_review']=dict(checks=dict(capacity=dict(status='pending')))
        self.assertTrue(r.additional_capacity(self.b,self.f,self.config))
        self.assertEqual(self.b['check_owners'],['Alice'])
        self.assertTrue(self.b['earlier_estimates']['Alice']['proposed'])
        r.collect(self.b,self.f,'Alice',dict(self.reply,available=7))
        self.assertFalse(r.additional_capacity(self.b,self.f,self.config))
        r.accept_terms(self.b,dict(readiness=dict(confirmed_estimate_owners=['Alice'])))
        self.assertTrue(self.b['check_results']['Alice']['confirmed'])
        self.assertEqual(len(self.b['holds']),2)
    def test_new_evidence(self):
        self.check()
        self.b['check_owners']=[]
        self.ctx['objectives']=['new']
        self.assertTrue(self.check())
        self.assertIn('definition_request',self.b)
        self.assertFalse(self.check())
    def test_founder_scope_preserves_gates(self):
        self.b.update(name='Sprint 1',brief_id='f',approvals={})
        self.f.update(id='f',board='b',brief='Scope',created='2030-01-01')
        state=dict(boards=[self.b],briefs=[self.f])
        msg=dict(action='keep_story',story='s')
        with self.assertRaises(ValueError):
            r.decision(state,self.b,msg)
        self.b['holds'].append('Index 0: founder decision on whether it stays in Sprint 1. Owner: founder')
        r.decision(state,self.b,msg)
        r.decision(state,self.b,dict(action='pi_undone'))
        self.assertEqual(len(self.b['holds']),2)
        self.assertTrue(self.b['pi_undone'])
        self.assertEqual(self.b['approvals'],{})
        self.assertEqual(len(self.f['founder_updates']),2)
        self.assertEqual(self.b['phase'],'review')
    def test_indexed_confirmation(self):
        self.b['holds']=['Index 0: requires a new staging image. Owner: Alice',
                         'Index 0: founder approval for a new staging image. Owner: Alice']
        self.b['check_results']={'Alice':dict(agreed=True,blockers='Index 0 (new staging image): satisfied, since the image is not available yet.')}
        self.assertFalse(r.owner_clearances(self.b))
        self.b['check_results']['Alice']['blockers']='Index 0 (new staging image): satisfied, since build 123 is complete.'
        self.assertTrue(r.owner_clearances(self.b))
        self.assertFalse(r.owner_clearances(self.b))
        self.assertEqual(len(self.b['holds']),1)
        self.assertIn('founder',self.b['holds'][0])
    def test_build_proof(self):
        import tempfile,hashlib
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'build.md'
            line='#100 MERGED, NEW_CUT main #101'
            src.write_text(line)
            hold='#100 and #101 must be merged and cut before any work.'
            self.b['holds'].append(hold)
            entry=dict(team='t',board='b',file=str(src),issue=hold,line=1,digest=hashlib.sha256(line.encode()).hexdigest())
            self.assertFalse(r.verify_cut(self.b,[dict(entry,team='other')]))
            self.assertTrue(r.verify_cut(self.b,[entry]))
            self.assertFalse(r.verify_cut(self.b,[entry]))
            src.write_text('changed')
            self.assertTrue(r.verify_cut(self.b,[entry]))
            self.assertIn(hold,self.b['holds'])
    def test_reserve(self):
        self.b['readiness_review']=dict(checks=dict(capacity=dict(status='pending',hours=dict(Alice=dict(gross=9,leave=0,holidays=0,support=.5,other=0)))))
        reply=dict(confirmed=True,agreed=True,basis='8.5 h available')
        self.b['check_results']={'Alice':reply}
        self.assertFalse(r.rounding_review(self.b))
        reply['basis']='8.5 h, rounded down to 8 h'
        self.assertTrue(r.rounding_review(self.b))
        self.assertFalse(r.rounding_review(self.b))
        self.assertEqual(self.b['definition_followup']['rounding'][0]['reserve'],.5)
        self.assertEqual(self.b['readiness_review']['checks']['capacity']['status'],'pending')
    def test_paused(self):
        self.config['engineering']['members']['Alice']['paused']=True
        self.assertFalse(self.check())
if __name__=='__main__':unittest.main()
