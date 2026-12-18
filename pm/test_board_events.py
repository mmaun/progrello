import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import board_events as events
import programme_v3 as v
import test_board_reconcile as fixture


class BoardEvents(unittest.TestCase):
    def setUp(self):
        a=self.a=fixture.Reconciliation()
        a.setUp()
        self.addCleanup(a.doCleanups)
        self.s=a.story
        self.s.update(feature='f',acceptance='Record findings in the backlog',note='Pending backlog update')
        self.item=dict(id='init',team=a.b['team'],version=1,stage='Ready for sprint',
                       epics=[dict(features=[dict(id='f',stories=[dict(id='task',title='Report')])])])
        a.f.s['initiatives']=[self.item]
        self.keys=[]

    def run_check(self):
        a=self.a
        events.administer(a.f.s,a.b,a.t,a.f.day,lambda b:True,self.keys)
        return a.t['jobs'][self.keys[-1]] if self.keys else None

    def test_write_once_and_readback(self):
        j=self.run_check()
        v.accept(j,dict(reply='record',complete=True,total=1,entries=[
            dict(number=1,target='task',wording='Retain the current export format.')]))
        verify=self.run_check()
        self.assertEqual(verify['phase'],events.VERIFY)
        self.assertEqual(self.s['status'],'In review')
        self.assertEqual(self.item['version'],2)
        answer=dict(reply='readback',records_match=True,accepted=True,all_met=True,
                    evidence='All criteria and review evidence verified.',followups=[])
        v.accept(verify,dict(answer,receipt='wrong'))
        retry=self.run_check()
        self.assertEqual(self.s['status'],'In review')
        v.accept(retry,dict(answer,receipt=self.s['backlog_receipt']['id']))
        self.run_check()
        self.run_check()
        self.assertEqual(self.s['status'],'Done')
        self.assertEqual(self.item['version'],2)

    def test_invalid_and_incomplete_entries(self):
        j=self.run_check()
        for target,n in [('other',1),('task',2)]:
            events.collect(j,dict(complete=True,total=n,entries=[
                dict(number=1,target=target,wording='Clarify the scope.')]))
            self.assertNotIn('entries',j)

    def test_changed_backlog(self):
        j=self.run_check()
        self.item['version']+=1
        v.accept(j,dict(reply='record',complete=True,total=1,entries=[
            dict(number=1,target='task',wording='Retain the current export format.')]))
        self.run_check()
        self.assertTrue(j['stale'])
        self.assertNotIn('backlog_receipt',self.s)

    def test_foreign_initiative(self):
        self.item['team']='foreign'
        self.assertIsNone(self.run_check())

    def test_progress_requires_story_evidence(self):
        self.s['status']='To do'
        record=dict(at='2099',text='Unrelated work started',kind='member',story='other')
        job=dict(context=dict(evidence=dict(entry=record)))
        result=dict(observed_status='In progress',confirmed=True,status_source='entry',progress='The owner has started work.')
        events.change_status(self.a.b,self.s,result,job,'k')
        self.assertEqual(self.s['status'],'To do')
        record['story']='task'
        events.change_status(self.a.b,self.s,result,job,'k')
        self.assertEqual(self.s['status'],'In progress')
        record['text']='QA review started'
        result['observed_status']='In review'
        events.change_status(self.a.b,self.s,result,job,'k')
        self.assertEqual(self.s['status'],'In review')
        result['observed_status']='Done'
        events.change_status(self.a.b,self.s,result,job,'k')
        self.assertEqual(self.s['status'],'In review')

    def test_addressed_review(self):
        stories=[dict(id='a1',title='Billing export',owner='a'),dict(id='a2',title='Billing import',owner='b')]
        people=lambda text:events.recipients(text,stories,{'a':'Engineer','b':'Engineer','c':'QA'},[],self.a.b)
        self.assertEqual(people('Check billing export review'),['a','c'])
        self.assertEqual(people('Check the billing story'),[])

    def test_workspace_fail_closed(self):
        with patch('po_monitor.read',return_value={'east':{'root':str(Path.cwd())}}):
            self.assertIsNone(events.workspace('west')['project'])
            self.assertEqual(events.workspace('east')['project'],str(Path.cwd()))
        with patch('po_monitor.read',return_value=[]):
            self.assertIsNone(events.workspace('east')['project'])
