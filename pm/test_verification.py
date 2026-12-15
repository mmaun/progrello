import sys, json, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parent))
import verification as v


class Verification(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.board=dict(team='team',id='id',start='a',end='b',stories=[
            dict(id='s',owner='eng',title='Search',status='Open'),
            dict(id='d',owner='dev',title='Other',status='Deferred')])
        self.pr=dict(story='s',repo='demo/app',number=3,head='a'*40,merged=False,
                     state='open',checks=[dict(conclusion='success')],total=1)
        (self.root/'evidence_sources.json').write_text(json.dumps({'team':[self.pr,dict(self.pr,story='d')]}))
        self.task=v.catalogue(self.root,self.root,self.board)[0]

    def test_assignment(self):
        order=v.commission(self.root,self.root,self.board,'session',{},lambda *_:dict(checks=['V1']))
        self.assertEqual([self.task],order['tasks'])
        self.assertEqual('eng',self.task['owner'])

    def test_refuse_unknown_assignment(self):
        order=v.commission(self.root,self.root,self.board,'session',{},lambda *_:dict(checks=['V2','deploy']))
        self.assertIn('error',order)

    def test_checks(self):
        def result(pr):return v.assess(self.task,dict(pulls=[pr]))[0]
        self.assertEqual('Passed',result(self.pr))
        self.assertEqual('Unavailable',result(dict(self.pr,repo='other/app')))
        for c in ('skipped',None,'neutral'):
            self.assertEqual('Incomplete',result(dict(self.pr,checks=[dict(conclusion=c)])))
        self.assertEqual('Incomplete',result(dict(self.pr,checks=[])))
        self.assertEqual('Incomplete',result(dict(self.pr,total=2)))
        self.assertEqual('Failed',result(dict(self.pr,checks=[dict(conclusion='failure')])))

    @patch('subprocess.run')
    def test_log_bound_to_commit(self,run):
        cfg=dict(self.pr,sha='b'*40,job=42,markers=['expected'],finding='known failure')
        with self.assertRaises(ValueError):v.read_job(cfg,[self.pr],{})
        run.assert_not_called()
        cfg['sha']=self.pr['head']
        meta=dict(id=42,head_sha=cfg['sha'],steps=[],conclusion='failure')
        run.side_effect=[SimpleNamespace(stdout=json.dumps(meta).encode()),SimpleNamespace(stdout=b'expected private data')]
        result=v.read_job(cfg,[self.pr],{})
        self.assertEqual(result['observation'],'known failure')
        self.assertNotIn('private data',str(result))
        self.assertTrue(all('GET' in c.args[0] for c in run.call_args_list))

    def test_reply_is_scoped(self):
        q=dict(verification=dict(tasks=[self.task]))
        v.accept(q,'dev',dict(basis='V1: wrong owner'))
        self.assertNotIn('review',self.task)
        v.accept(q,'eng',dict(basis='V1: test confirmed'))
        self.assertEqual(self.task['review'],'test confirmed')
        v.bind(q,{'pulls':[]})
        self.assertNotIn('review',self.task)
        self.assertEqual(self.task['status'],'Unavailable')

    def test_restricted_handoffs_cannot_grant_permission(self):
        self.board['holds']=['Founder go before deployment']
        order=dict(tasks=[dict(self.task,status='Failed',approval=True)]*2)
        self.assertEqual(['controlled','founder'],[x['permission'] for x in v.handoffs(order,self.board)])
        self.assertNotIn('approvals',self.board)
        self.board['stories'][0]['owner']='another'
        q=dict(verification=order)
        v.present(q,self.board)
        self.assertEqual('Superseded',q['verification']['tasks'][0]['status'])
        self.assertEqual('Failed',order['tasks'][0]['status'])

    def test_recover_annotated_replies_after_refresh(self):
        q=dict(verification=dict(checked='2026-01-01',tasks=[self.task]))
        r=dict(at='2025-01-01',basis='- V1 (story, #3): check pending')
        self.board['pursuit']=dict(replies={'eng':r})
        v.present(q,self.board)
        self.assertNotIn('review',q['verification']['tasks'][0])
        r['at']='2026-01-02'
        v.present(q,self.board)
        self.assertEqual('check pending',q['verification']['tasks'][0]['review'])
