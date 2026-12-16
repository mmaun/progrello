import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import triage as t
import po_decisions as pd
import decision_sync as sync


class TriageTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data=Path(folder.name)
        self.story=dict(id='s',title='Sample fix · development only',status='In review',owner='Engineer')
        self.x=dict(channel=dict(id='c',reference='po',at='2000',received=True),inbound={},
                    autonomy=dict(current='one',cycles={'one':dict(at=t.pi.now())}))
        self.b=dict(team='a',id='b',phase='started',started=True,start='2000',end='2099',plan=dict(goal='Sample'),
                    stories=[self.story],execution=self.x,activity=[],version=1)
        self.question='Founder decision request (governance test only). Question: should the monthly development budget rise by 90 pounds? No push.'
        self.store=t.authority.load(self.data)

    def add(self,mid,text,kind='question'):
        self.x['inbound'][mid]=dict(at=t.pi.now(),text=text,reference='po',channel='c',kind=kind)
        sync.reconcile(self.b)

    def cards(self):
        pd.present(self.b,self.store)
        t.project(self.b)
        return self.b['decision_cards']

    def test_choice_does_not_dispatch_or_reopen(self):
        self.add('q',self.question)
        self.x['autonomy']['cycles']['one']['decision']='Founder: should the monthly dev budget rise by £90? Governance test only.'
        card,=self.cards()
        self.assertIn('£90',card['label'])
        req=dict(request='q',revision=card['revision'],decision='approve')
        with self.assertRaises(ValueError):pd.respond(self.data,self.b,req,{})
        req.update(decision='record_yes')
        pd.respond(self.data,self.b,req,{})
        sync.reconcile(self.b)
        self.assertEqual(sync.record(self.x,'q')['state'],'simulated')
        self.assertFalse(self.cards())
        self.assertFalse(self.x.get('messages'))
        with self.assertRaises(ValueError):pd.respond(self.data,self.b,req,{})

    def test_different_amount_and_real_request_kept(self):
        self.assertNotEqual(t.budget(self.question),t.budget(self.question.replace('90','80')))
        self.assertNotEqual(t.budget(self.question),t.budget(self.question.replace('governance test only','real')))
        self.assertIsNone(t.budget('Information only. Was a £90 budget approved?'))

    def test_lookup_stays_in_own_team(self):
        self.add('a','Information request only. Has Beta received approval?')
        self.add('b','Repeat of the existing request '+sync.ref(self.b,'a')+'. Has Beta received approval?')
        self.x['lookup_routes']=t.routing(self.b,[dict(id='other',name='Beta')])
        card,=self.cards()
        self.assertEqual(card['route']['team'],'other')
        self.assertTrue(card['routine'])
        self.assertEqual(card['related'],['b'])
        self.assertFalse(sync.open_list(self.b))

    def test_linked_answer_only(self):
        self.add('q','Hypothetical policy question. Is approval needed for deployment?')
        r=dict(manager_for='q',channel='c',reference='old',reply='Closed as answered.')
        self.x['messages']={'k':r}
        a=dict(kind='information')
        self.assertFalse(t.answered(self.b,'q',a))
        r['reference']='po'
        self.assertTrue(t.answered(self.b,'q',a))
        self.assertFalse(self.cards())
        self.assertFalse(t.answered(self.b,'q',a))

    def test_acceptance_once(self):
        self.add('m','PO acceptance: Sample fix. Acceptance is met for development. No merge.','decision')
        self.assertTrue(t.reconcile(self.b))
        self.assertEqual(self.story['status'],'Done')
        self.assertFalse(t.reconcile(self.b))
        self.assertEqual(self.b['version'],2)

    def test_reject_stale_ambiguous_or_unverified(self):
        self.add('m','PO acceptance: Sample fix. Acceptance is met for development.','decision')
        self.b['stories'].append(dict(self.story,id='other'))
        self.assertFalse(t.reconcile(self.b))
        self.b['stories'].pop()
        self.story['updated']='2098'
        self.assertFalse(t.reconcile(self.b))
        self.story.pop('updated')
        self.x['channel']['reference']='different'
        self.assertFalse(t.reconcile(self.b))

    def test_consult_once_after_verification(self):
        self.add('q','Information only. Ask Engineer for the status of Sample fix · development only.')
        d=SimpleNamespace(links={})
        p=(dict(rules=t.authority.DEFAULT),None)
        args=({},self.b,'q',dict(kind='information',recipient='Engineer'),d,p)
        with patch('coordination.roster_context',return_value=({'Engineer':'dev'},[],{})),patch('coordination.consult_valid',return_value=True):
            self.assertFalse(t.consult(*args))
            d.links[('a','Engineer')]=dict(verified=True,reference='one')
            self.assertTrue(t.consult(*args))
            self.assertFalse(t.consult(*args))
            self.assertEqual(len(self.x['consults']),1)
