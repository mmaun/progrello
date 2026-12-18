"""Offline sign-in and error routing tests. No provider calls."""
import json,sys,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import connections,estimate_worker as w,po_monitor


class RelayAuth(unittest.TestCase):
    def test_failure_classification(self):
        for message,reason in [('API Error: 401','Claude sign-in required'),
                ('API Error: 503','Relay service unavailable'),
                ('API Error: 429','Usage limit reached'),
                ('api_error',w.RELAY_ERRORS['relay_api']),
                ('credit balance too low',w.RELAY_ERRORS['relay_billing']),
                ('permission_error',w.RELAY_ERRORS['relay_denied'])]:
            out='\n'.join([json.dumps(dict(type='rate_limit_event',rate_limit_info=dict(status='allowed'))),
                          json.dumps(dict(type='result',is_error=True,result=message,error='api_error'))])
            self.assertEqual(w.relay_failure(SimpleNamespace(stdout=out,returncode=1)),reason)

    def test_cached_boolean_only(self):
        with patch.dict(w.AUTH_CACHE,clear=True),patch.object(w.subprocess,'run') as run:
            run.return_value.stdout='{"loggedIn":false,"email":"private"}'
            self.assertIs(w.signed_in('cli'),False)
            self.assertIs(w.signed_in('cli'),False)
            self.assertEqual(run.call_count,1)
            self.assertNotIn('private',str(w.AUTH_CACHE))
            run.return_value.stdout='{"loggedIn":true}'
            self.assertIs(w.signed_in('cli',refresh=True),True)
            run.return_value.stdout='unknown command'
            self.assertIsNone(w.signed_in('cli',refresh=True))

    def test_resume_requires_fresh_proof(self):
        info=dict(instance='i',relay_version=10,live_terminal=True,terminal_status={'QA':'Terminal replied'},
                  exchanges={'QA':dict(channel='mailbox',at=time.time(),reference='pin')})
        identity=dict(reference='pin',verified=True,signed_in=False)
        def check(previous,force=False):
            with patch.object(w,'request',side_effect=[info,{'QA':identity}]):
                return connections.check_target({},'blue','QA',previous,force)
        with patch.object(connections,'challenge',return_value=dict(verified=True)) as probe:
            hold=check({})
            self.assertFalse(hold['verified'])
            self.assertTrue(hold['auth_hold'])
            identity['signed_in']=None
            self.assertEqual(check(hold),hold)
            probe.assert_not_called()
            identity['signed_in']=True
            # Passive polling must neither trust an old exchange nor contact the terminal.
            resumed=check(hold)
            self.assertFalse(resumed['verified'])
            self.assertEqual(resumed['state'],'Signed in · check session')
            probe.assert_not_called()
            self.assertTrue(check(resumed,force=True)['verified'])
            probe.assert_called_once_with({},'blue','QA','pin','i')

    def test_route_paused_for_signed_out_worker(self):
        with patch.object(w,'request',side_effect=[dict(live_terminal=True,relay_version=10),
                         {'Agent':dict(reference='pin',verified=True,signed_in=False)}]):
            self.assertEqual(po_monitor.verified_route({'socket':'local'},'red','Agent'),(None,'Claude sign-in required'))
