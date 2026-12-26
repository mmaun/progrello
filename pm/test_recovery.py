from copy import deepcopy
from unittest.mock import patch
import unittest
import json
import refinement as r
import test_refinement as fixtures


class Recovery(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.Board()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def drain(self):
        from concurrent.futures import wait
        for _ in range(140):
            r.tick(self.f.server,self.f.data)
            wait([f for _,f in self.f.server.refinement_jobs.values()])
            if not self.f.server.refinement_jobs and getattr(self.f.server,"refinement_idle",None):return

    def test_recover_original_once(self):
        f=self.f
        f.start_flow()
        calls=[]
        def reply(target,payload):
            if 'Assess Estimation' in payload['task'] and not calls:
                calls.append(payload)
                raise KeyError('interrupted')
            return f.ask(target,payload)
        with patch.object(r.po_monitor,'ask',side_effect=reply),patch.object(r,'saved_review',
            return_value={' hours':3,'advice':'Confirmed','complexity':'Small'}) as get:
            self.drain()
            self.assertEqual(get.call_count,1)
            self.assertEqual(get.call_args.args[-1],r.authority.digest(calls[0]))
            self.assertEqual(len(r.available(f.data,'one')),2)
            self.assertEqual(sum('Assess Estimation' in q['task'] for q in f.calls),7)
            events=[e for c in r.load(f.data)['teams']['one']['cards'] for e in c['history']]
            self.assertTrue(any(e.get('method')=='receipt' and e['passed'] for e in events))

    def test_no_duplicate_on_unavailable_receipt(self):
        f=self.f
        f.start_flow()
        def reply(target,payload):
            if 'Assess Estimation' in payload['task']:raise KeyError('disconnected')
            return f.ask(target,payload)
        with patch.object(r.po_monitor,'ask',side_effect=reply),patch.object(r,'saved_review',side_effect=OSError) as get:
            self.drain()
            self.assertEqual(get.call_count,2)
            self.assertFalse(r.available(f.data,'one'))

    def test_size_and_ambiguity(self):
        packet=dict(context=dict(strategy='s'*50000,rules={'exit':'keep'},ticket=[dict(seed=dict(acceptance='Given'))]),
                    contributions={'QA':dict(hours=2,advice='q'*40000)},task='plan')
        before=deepcopy(packet)
        reduced=r.fit_packet(packet,6)
        self.assertEqual(packet,before)
        self.assertLessEqual(len(json.dumps(reduced,ensure_ascii=False)),r.PACKET_LIMIT)
        self.assertEqual(reduced['contributions']['QA']['hours'],2)
        for k in ['ticket','rules']:self.assertEqual(reduced['context'][k],packet['context'][k])
        packet['context']['rules']['exit']='x'*40000
        with self.assertRaises(ValueError):r.fit_packet(packet,6)
        with self.assertRaises(ValueError):r.complete(dict(stage=6,actor='QA',context={}),{'hours':2,' hours':3})

    def test_link_recheck_is_bounded(self):
        c=dict(stage=8,status=r.INPUT,context=dict(rules={}),routine_checks={'8':'earlier'},consulted=True,
               id='s',kind='Story',seed={},version=1,history=[],message='Need shared export validation',
               proposal=dict(gaps=['Need shared export validation'],dependencies_resolved=False))
        b=dict(cards=[c,dict(id='p',title='Export validation tests',kind='Story',seed=dict(owner='QA'))],rules={})
        self.assertEqual(r.readiness_trigger(c,{},b),'link')
        self.assertTrue(r.repair_input(b,c,None,None,None,None,'link'))
        c.update(status=r.INPUT,proposal=c['history'][-1]['previous'])
        self.assertIsNone(r.readiness_trigger(c,{},b))
        self.assertEqual(c['status'],r.INPUT)
        c['proposal']['founder_decision']=True
        c.pop('link_checked')
        self.assertIsNone(r.readiness_trigger(c,{},b))
        self.assertTrue(r.founder_input(c))

    def test_restrictions(self):
        b=dict(rules={})
        c=dict(stage=6,run='abc',kind='Story',context=dict(rules={}),status='Blocked',message=r.OVERSIZED,
               history=[dict(action='Stopped',stage=6)])
        self.assertEqual(r.recovery_plan(b,c),'compact')
        for change in [dict(stage=7),dict(recovered_run='abc'),dict(proposal=dict(founder_decision=True)),
                       dict(resolution=dict(decisions=[dict(state='Declined')]))]:
            self.assertIsNone(r.recovery_plan(b,dict(c,**change)))
        self.assertIsNone(r.recovery_plan(dict(b,paused=True),c))
        self.assertIsNone(r.recovery_plan(dict(rules={'6':{'exit':'different'}}),c))

    def test_scope_recheck_requires_fresh_same_team_evidence(self):
        f=self.f
        b=dict(id='one',roles={},rules={})
        c=dict(id='s',stage=8,status=r.INPUT,version=2,history=[],message='Verify referenced scope',
               proposal=dict(gaps=['Check ticket item-123'],dependencies_resolved=False),
               consulted=True,link_checked=True,routine_checks={'8':'earlier'},
               context=dict(rules={},people=[['Architect',['Architecture']],['Developer',['Engineering']]]),
               responses={'Architect':dict(advice='Need evidence'),'Developer':dict(advice='Existing reply')})
        row=dict(id='item-123',title='Original',status='Done',acceptance_history=[dict(scope='Offline only')])
        live=dict(boards=[dict(team='two',stories=[row])])
        self.assertIsNone(r.readiness_trigger(c,live,b))
        live['boards'][0]['team']='one'
        self.assertEqual(r.readiness_trigger(c,live,b),'scope')
        self.assertTrue(r.repair_input(b,c,f.team,f.config,{},f.p,'scope',live))
        self.assertEqual(set(c['responses']),{'Developer'})
        name,packet=r.assignment(b,c)
        self.assertEqual(name,'Architect')
        self.assertEqual(packet['context']['accepted_dependencies'][0]['scope'],'Offline only')
        c.update(status=r.INPUT,proposal=c['history'][-1]['previous'])
        self.assertIsNone(r.readiness_trigger(c,live,b))

    def test_refinement_preserves_strategy_and_original_comments(self):
        packet=dict(context=dict(ticket=[dict(seed={'story':'Keep'})],strategy={'constraints':'No release'},
                                 existing_stories=[{'id':'original'}],rules={'exit':'required'}),
                    contributions={'QA':dict(advice='first'+'x'*40000+'last')},task='refine')
        before=deepcopy(packet)
        reduced=r.fit_packet(packet,5)
        self.assertEqual(packet,before)
        self.assertLessEqual(len(json.dumps(reduced,ensure_ascii=False)),r.PACKET_LIMIT)
        for k,v in packet['context'].items():self.assertEqual(reduced['context'][k],v)
        self.assertIn('excerpts',reduced['task'])
        c=dict(stage=5,run='a',recovered_run='a',kind='Story',context=dict(rules={}),
               status='Blocked',message=r.OVERSIZED,responses=packet['contributions'],
               history=[dict(action='Stopped',stage=5)])
        self.assertEqual('compact',r.recovery_plan(dict(rules={}),c))
        self.assertIsNone(r.recovery_plan(dict(rules={}),dict(c,excerpt_run='a')))
        c['history'].insert(0,dict(request='sent',run='a',by='PO'))
        self.assertIsNone(r.recovery_plan(dict(rules={}),c))
