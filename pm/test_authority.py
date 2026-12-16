import unittest,tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import authority as a
import sprints

class Authority(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data=Path(t.name)
        self.portfolio=dict(teams=[dict(id='blue'),dict(id='green')])
        self.b=dict(id='B',team='blue',name='Current',phase='started',started='yes',start='2020-01-01',end='2099-01-01',
              approvals=dict(goal=True,scope=True,capacity=True),execution=dict(routing=dict(enabled=True),autonomy=dict(enabled=True)),
              stories=[dict(id='S',title='Check',status='To do',owner='A',start='2020-01-01',end='2099-01-01')])
        a.pi.save_json(self.data,sprints.FILE,dict(boards=[self.b]))
        self.event=dict(kind='po_route',id='B',member='A',version='001')
        self.payload=dict(message='status',read_only=True,release=False)
    def view(self,scope='sprint',**opts):
        return a.api(self.data,self.portfolio,dict(team='blue',board='B',scope=scope,**opts))
    def change(self,action='confirm',scope='sprint',**opts):
        if action=='confirm' and scope=='sprint' and not self.view('team')['policy']:
            self.change(scope='team',rules=a.DEFAULT)
        d=self.view(scope)
        return self.view(scope,action=action,revision=d['revision'],**opts)
    def gate(self):
        return a.gate(self.data,self.b,self.event,self.payload,'reference')
    def test_no_grant_by_preview(self):
        self.assertFalse(self.view()['policy'])
        self.change('preview',rules=a.DEFAULT)
        self.assertIsNone(self.gate())
        self.assertFalse((self.data/a.FILE).exists())
    def test_change(self):
        draft=self.change('edit',text='Block handoffs. Ask me before coding.',rules=a.DEFAULT)
        self.assertEqual(draft['rules']['route'],'deny')
        self.assertEqual(draft['rules']['implement'],'ask')
        with self.assertRaises(ValueError):self.change('edit',text='Allow spending',rules=a.DEFAULT)
        with self.assertRaises(ValueError):self.change(rules=dict(a.DEFAULT,scope='allow'))
        with self.assertRaises(ValueError):self.change(rules=dict(a.DEFAULT,implement='allow'))
    def test_stale(self):
        d=self.view()
        self.change(scope='team',rules=a.DEFAULT)
        with self.assertRaises(ValueError):self.view(action='confirm',revision=d['revision'],rules=a.DEFAULT)
    def test_team_floor(self):
        self.change(scope='team',rules=dict(a.DEFAULT,route='deny'))
        with self.assertRaises(ValueError):self.change(rules=a.DEFAULT)
        self.assertIn('Declined',self.gate())
        self.assertEqual(self.view()['floor']['route'],'deny')
        with self.assertRaises(ValueError):a.api(self.data,self.portfolio,dict(team='green',board='B'))
    def test_exact_approval(self):
        self.change(rules=dict(a.DEFAULT,route='ask'))
        self.assertIn('decision',self.gate())
        req=self.view()['pending'][0]['id']
        self.change('once',request=req)
        self.assertIsNone(self.gate())
        self.payload['message']='another'
        self.assertIn('decision',self.gate())
        self.assertEqual(len(self.view()['pending']),1)
        with self.assertRaises(ValueError):self.change('once',request=req)
    def test_pause_and_revoke(self):
        self.change(scope='team',rules=a.DEFAULT)
        self.change('pause',scope='team')
        self.assertIn('paused',self.gate())
        self.change('resume',scope='team')
        self.assertIsNone(self.gate())
        self.change('revoke',scope='team')
        self.assertIn('paused',self.gate())
        with self.assertRaises(ValueError):self.change('resume',scope='team')
    def test_condition_and_expiry(self):
        self.change(rules=dict(a.DEFAULT,route='conditional'))
        self.assertIsNone(self.gate())
        self.event['member']='Other'
        self.assertIn('decision',self.gate())
        self.b['end']='2000-01-01'
        self.assertTrue(self.gate())
    def test_no_operational_authority(self):
        self.change(scope='team',rules=a.DEFAULT)
        self.payload['release']=True
        self.assertTrue(self.gate())
        self.event['kind']='local_work'
        self.payload=dict(assignment=dict(owner='A',ready=True,prerequisites=''),mode='inspect')
        self.assertTrue(self.gate())
    def test_simulation(self):
        sim=a.preview([('route','D','2026',True),('implement','A','2026',False),('local','D','2026',False)],a.DEFAULT)
        self.assertEqual(sim['counts'],dict(allow=0,conditional=1,ask=1,deny=0,unknown=1))
    def test_local_assignment(self):
        self.change(scope='team',rules=a.DEFAULT)
        self.event.update(kind='local_work',story='S')
        self.payload=dict(mode='inspect',assignment=dict(id='S',owner='A',ready=True,prerequisites='Evidence recorded'),
             stories=self.b['stories'],local_only=True,release=False,po_ready=True,approved=True)
        self.assertIsNone(self.gate())
        self.payload['stories'][0]['status']='Blocked'
        self.assertTrue(self.gate())
    def test_repeated_suggestion_requires_confirmation(self):
        self.change(rules=dict(a.DEFAULT,route='ask'))
        for i in range(2):
            self.event['version']=str(i)
            self.assertTrue(self.gate())
            self.change('once',request=self.view()['pending'][0]['id'])
        self.assertEqual(self.view()['repeated'],['route'])
        self.assertEqual(self.view()['rules']['route'],'ask')
    def test_team_page_does_not_select_a_sprint(self):
        d=a.api(self.data,self.portfolio,dict(team='blue'))
        self.assertEqual(d['scope'],'team')
        self.assertIsNone(d['board'])
        self.assertNotIn('boards',d)
        with self.assertRaises(ValueError):
            a.api(self.data,self.portfolio,dict(team='blue',board='B',scope='sprint',revision=self.view()['revision'],action='confirm',rules=a.DEFAULT))
    def test_inherit_changes_and_reset(self):
        self.change(scope='team',rules=dict(a.DEFAULT,check='ask'))
        self.change(rules=dict(a.DEFAULT,check='ask',route='deny'))
        self.assertEqual(self.view()['policy']['rules'],dict(route='deny'))
        self.change(scope='team',rules=dict(a.DEFAULT,implement='deny'))
        self.assertEqual(self.view()['rules']['check'],'allow')
        self.assertEqual(self.view()['rules']['implement'],'deny')
        self.assertEqual(self.view()['rules']['route'],'deny')
        self.change('inherit')
        self.assertEqual(self.view()['rules']['route'],'allow')
        self.assertIsNone(self.view()['policy'])
    def test_new_sprint_inherits_only_team(self):
        self.change(scope='team',rules=dict(a.DEFAULT,inspect='deny'))
        self.change(rules=dict(a.DEFAULT,route='deny',inspect='deny'))
        a.pi.save_json(self.data,sprints.FILE,dict(boards=[self.b,dict(self.b,id='future')]))
        future=a.api(self.data,self.portfolio,dict(team='blue',board='future'))
        self.assertTrue(future['inherited'])
        self.assertEqual(future['rules']['inspect'],'deny')
        self.assertEqual(future['rules']['route'],'allow')

    def test_coordination_only(self):
        self.b['execution'].update(channel=dict(id='c',reference='po',received='m'),
            consults={'001':dict(information_for='m',recipient_ref='reference',managed=True)})
        self.event.update(kind='peer_review')
        a.pi.save_json(self.data,sprints.FILE,dict(boards=[self.b]))
        self.assertTrue(self.gate())
        d=self.change('enable_coordination')
        self.assertTrue(d['coordination'])
        self.assertIsNone(self.gate())
        self.assertEqual(a.policies(a.load(self.data),'blue','B'),(None,None))
        self.assertEqual(a.manager_policies(a.load(self.data),dict(self.b,id='next')),(None,None))
        self.assertTrue(a.gate(self.data,self.b,self.event,self.payload,'other'))
        self.change('disable_coordination')
        self.assertTrue(self.gate())
