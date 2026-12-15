import unittest
import decision_register as reg

class Decisions(unittest.TestCase):
    def setUp(self):
        self.b=dict(id='test',holds=['Wait. Owner: founder'])
        self.line='1. Accept the PO recommendation for planning — Scope? • PO proposes — Smaller'
        self.c=dict(line=self.line,title='Scope?',proposal='Smaller',hold=self.b['holds'][0])
    def test_edited(self):
        reg.record(self.b,self.line+' if possible',[self.c])
        self.assertNotIn('planning_answers',self.b)
    def test_new_facts(self):
        reg.record(self.b,self.line,[self.c,self.c])
        self.assertFalse(reg.pending_holds(self.b))
        self.assertEqual(len(self.b['holds']),1)
        saved=self.b['planning_answers']
        key,=saved
        q=dict(decisions=[dict(decision='Scope'),dict(decision='Scope?',supersedes=key,new_evidence='Supplier withdrew',blocked_outcome='No alternative'),dict(decision='Cost?',new_evidence='Tax changed',blocked_outcome='Budget exceeded'),dict(decision='Add back deferred work?')])
        reg.review(self.b,q,dict(decision_actions=[dict(id=key,impact='Reduced')]))
        self.assertEqual(len(q['decisions']),2)
        self.assertEqual(len(q['clarify']),1)
        self.assertEqual(saved[key]['impact'],'Reduced')
        self.b['holds'].append('Different. Owner: founder')
        self.assertTrue(reg.pending_holds(self.b))
    def test_proposal(self):
        self.b.update(phase='review',plan=dict(members={'m':{}}),stories=[dict(owner='m'),dict(owner='m',status='Deferred')],start='2026-01-01',end='2026-01-10')
        row=dict(index=0,hours=3,start='2026-01-02',end='2026-01-02')
        r=dict(agreed=True,available=2,estimates=[row])
        self.assertFalse(reg.propose_terms(self.b,'m',r))
        r['available']=4
        self.assertFalse(reg.propose_terms(self.b,'m',dict(r,estimates=[dict(row,index=1)])))
        self.assertTrue(reg.propose_terms(self.b,'m',r))
        self.assertFalse(self.b['check_results']['m']['confirmed'])
        self.assertEqual(len(self.b['holds']),2)
    def test_revision_isolation(self):
        self.b.update(team='alpha',brief_id='f',start='a',end='b',stories=[],plan={},approvals={})
        reg.record(self.b,self.line,[self.c])
        row=next(iter(self.b['planning_answers'].values()))
        row['impact']='Old plan only'
        brief=dict(prior_plan=reg.snapshot(self.b))
        for change in ({'team':'other'},{'end':'c'},{'brief_id':'other'},{}):
            new=dict(self.b,id='replacement')
            new.pop('planning_answers')
            new.update(change)
            reg.restore(new,brief)
            self.assertEqual(bool(reg.outstanding(new)),not change)
    def test_hours_available_only(self):
        b=dict(id='s',team='t',start='a',end='b',stories=[{'hours':3}],plan=dict(members={'a':dict(available=4)}))
        b['pi_exception']=dict(scope=reg.alignment.digest(['s','t','a','b',b['plan'],b['stories']]))
        b['plan']['members']['a']['available']=3
        self.assertTrue(reg.carry_capacity_only(b,'a',4))
        b['stories'][0]['hours']=2
        self.assertFalse(reg.carry_capacity_only(b,'a',3))

class ConfirmationTests(unittest.TestCase):
    def test_only_matching_applied_wording_is_reconciled(self):
        issue="Form acceptance wording 'old label' versus agreed 'new label' needs founder confirmation. Owner: PO"
        gate='Approval to deploy. Owner: Founder'
        b=dict(id='example',phase='review',holds=[issue,gate])
        reg.keep(b,'Requirement','Confirm the change to new label, as discussed.')
        row=next(iter(b['planning_answers'].values()))
        for impact in ['Pending', "Applied: unrelated acceptance reads 'new label'", "Applied: form acceptance reads 'different choice'"]:
            row.update(impact=impact,reviewed='now')
            reg.reconcile_planning_holds(b)
            self.assertEqual(b['holds'],[issue,gate])
        reg.record_impacts(b,dict(decision_actions=[dict(id=row['id'],impact="Applied: form acceptance reads 'new label'.")]))
        reg.reconcile_planning_holds(b)
        reg.reconcile_planning_holds(b)
        self.assertEqual(b['holds'],[gate])
        self.assertEqual([x['decision_id'] for x in b['resolved_holds']],[row['id']])
        self.assertTrue(reg.pending_holds(b))
