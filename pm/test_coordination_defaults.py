import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import programme_v3 as v
import test_programme_v3 as fixture


class Defaults(unittest.TestCase):
    def setUp(self):
        self.f=f=fixture.Programme()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.flags={k:True for k in v.OPTIONS}

    def apply(self,level='defaults',values=None):
        f=self.f
        v.save_preferences(f.s,f.store,f.day,dict(level=level,values=self.flags if values is None else values,
            team=f.b['team'],board=f.b['id'],revision=f.s.get('coordination_policy',{}).get('revision')),8,['north','south'])

    def test_inherit_and_restrict(self):
        f=self.f
        before=copy.deepcopy(f.b['approvals'])
        self.apply()
        self.apply('teams',dict(reviews=False,limit=6))
        self.apply('sprints',dict(early=False,limit=2))
        self.assertFalse(f.b['execution']['allow_early'])
        self.assertEqual(v.preferences(f.s,f.b,8)['limit'],2)
        new=f.board('north')
        new['id']='next'
        new['execution']['autonomy']['scope']=v.autonomy.fingerprint(new)
        f.s['boards'].append(new)
        other=f.board('south')
        f.s['boards'].append(other)
        f.tick()
        self.assertTrue(v.authorised(f.s,new,f.store,f.day))
        self.assertFalse(v.track(f.s,new)['reviews'])
        self.assertTrue(v.track(f.s,other)['reviews'])
        self.assertTrue(new['execution']['allow_early'])
        self.assertEqual(v.preferences(f.s,new,8)['limit'],6)
        self.apply('sprints',{})
        self.assertTrue(f.b['execution']['allow_early'])
        self.apply('teams',{})
        self.assertTrue(v.track(f.s,f.b)['reviews'])
        self.assertEqual(before,f.b['approvals'])

    def test_stale_and_paused(self):
        f=self.f
        self.apply()
        f.b['execution']['channel']['reference']='changed'
        f.tick()
        self.assertFalse(v.authorised(f.s,f.b,f.store,f.day))
        self.apply('teams',dict(enabled=False))
        self.assertFalse(v.track(f.s,f.b)['enabled'])

    def test_disabled_legacy_sprint_stays_off(self):
        f=self.f
        v.configure(f.s,f.b,f.store,f.day,dict(enabled=False))
        self.apply()
        f.tick()
        self.assertFalse(v.track(f.s,f.b)['enabled'])

    def test_reject_expansion(self):
        self.apply()
        self.apply('teams',dict(recovery=False,limit=3))
        for bad in [dict(recovery=True),dict(limit=4),dict(limit=True),dict(deploy=False)]:
            with self.assertRaises(ValueError):self.apply('sprints',bad)

    def test_missing_authority(self):
        f=self.f
        f.store['teams']['north']['paused']=True
        self.apply()
        f.tick()
        self.assertFalse(v.authorised(f.s,f.b,f.store,f.day))
        self.assertFalse(v.track(f.s,f.b).get('enabled'))
