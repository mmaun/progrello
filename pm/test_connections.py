import sys,unittest,json,socket,tempfile,os
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parent))
import connections as c,estimate_worker as w,po_monitor as m,engineering as e

class Demo:
    @staticmethod
    def discover(bot):
        return []
    @staticmethod
    def resolve(name,bot,agents):
        return bot,'Idle'
    @staticmethod
    def run(bot,job):
        return {'count':len(job['stories'])}

class Connections(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.pool=ThreadPoolExecutor(2)
        self.addCleanup(self.pool.shutdown)
        patcher=patch.dict(w.ADAPTERS,{'demo':Demo})
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher=patch.object(m,'PRIVATE',self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.bot=dict(provider='demo',session='private-id')
        self.cfg=dict(teams={'test':{'A':self.bot}})
    def test_worker_permissions(self):
        with self.assertRaises(KeyError):w.handle(self.cfg,dict(team='other',member='A'))
        with self.assertRaises(KeyError):w.handle(self.cfg,dict(team='test',member='B'))
        with self.assertRaises(ValueError):w.handle(self.cfg,dict(team='test',member='A',operation='approve'))
        with self.assertRaises(ValueError):w.handle(self.cfg,dict(team='test',member='A',stories=[]))
    def test_transport(self):
        path=str(self.path/'agent.sock')
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(path)
            server.listen(1)
            def run():
                client,_=server.accept()
                with client:
                    w.verify(client,os.getuid())
                    w.send(client,w.handle(self.cfg,w.receive(client)))
            for job in [dict(team='test',operation='discover'),dict(team='test',member='A',stories=[{}])]:
                future=self.pool.submit(run)
                answer=w.request(dict(socket=path,uid=os.getuid()),job)
                future.result()
                self.assertNotIn('private-id',json.dumps(answer))
            self.assertEqual(answer,dict(count=1))
    def test_controls(self):
        members={'A':self.bot}
        service=dict(agents={'test':dict(engineering=dict(members=members))})
        dispatch=m.Dispatcher(service,self.pool)
        def call(**kw):
            return c.api(dispatch,dict(teams=[dict(id='test',named=[])]),[],dict(owners={}),dict(team='test',name='A',**kw))
        call(action='pause')
        self.assertTrue(self.bot['paused'])
        call(action='enable')
        self.assertFalse(self.bot['paused'])
        call(action='capacity',hours=4)
        self.assertEqual(self.bot['daily_limit'],4)
        with self.assertRaises(ValueError):call(action='capacity',hours=27)
        with self.assertRaises(ValueError):call(action='retry',job='foreign')
        self.assertNotIn('private-id',json.dumps(call()))
    def test_local_discovery(self):
        with patch.object(w.Claude,'discover',return_value=[dict(name='A',cwd=str(self.path),sessionId='test')]):
            result=c.discover('t',{},dict(cli='demo',session='PO'),[dict(name='A',role='Dev'),dict(name='B',role='QA')])
            self.assertEqual(list(result['candidates']),['A'])
            self.assertEqual(result['candidates']['A']['target']['session'],'test')
    def test_revised_scope(self):
        b=dict(team='sample',version=3,draft=dict(goal='outcome',window=dict(id='2026-12-13',end='2026-12-24'),stories=[dict(title=str(i),acceptance='x') for i in range(3)]),estimation=dict(owners=['A','A','B'],revision=3,replies={},policy=dict(hours_per_day=24)))
        r=dict(people=[dict(name=n,role='Dev') for n in ['A','B']])
        def reply(i):
         return dict(agreed=True,available=20,basis='hours',blockers='none',estimates=[dict(index=i,hours=6,start='2026-12-13',end='2026-12-14')])
        e.record(b,'A',dict(agreed=False,basis='no',blockers=['unready']))
        e.record(b,'B',reply(2))
        e.reduce_scope(b,dict(defer=[dict(index=1,reason='unready')]))
        assert len(e.job(b,'A',dict(boards=[]))['stories'])==1
        e.record(b,'A',reply(0))
        a=e.assemble(b,r,dict(team_agreed=True,approaches=['task','Deferred','task']))
        e.validate(b,a)
        assert a['work'][1]['defer']=='unready'

    def test_named_match(self):
        bot=dict(session='old',cwd='/one',follow_named_session=True)
        current=dict(sessionId='new',name='A',cwd='/one')
        with self.assertRaisesRegex(ValueError,'mismatch'):w.Claude.resolve('A',bot,[current])
        with self.assertRaisesRegex(ValueError,'not open'):w.Claude.resolve('B',bot,[current])
        with self.assertRaises(ValueError):w.Claude.resolve('A',bot,[current,current])
if __name__=='__main__':unittest.main()

class SingleSession(unittest.TestCase):
    def test_pinned_identity(self):
        bot=dict(session='full-id-01',peer='owner',cwd='/app')
        live=dict(sessionId='full-id-01',name='owner',cwd='/app',kind='interactive')
        self.assertIs(w.verify_identity('PO',bot,[live]),live)
        for x in (dict(sessionId='full-id-02'),dict(cwd='/different'),dict(name='other'),dict(kind='background'),dict(status='busy')):
            with self.assertRaises(ValueError):w.verify_identity('PO',bot,[dict(live,**x)])
        with self.assertRaises(ValueError):w.verify_identity('PO',bot,[live,live])

    def test_legacy_and_unverified_routes_do_not_receive_work(self):
        target=dict(socket='x',uid=123)
        with patch.object(w,'request',return_value=dict(live_terminal=True,relay_version=2)) as call:
            self.assertIsNone(m.verified_route(target,'team','PO')[0])
            call.assert_called_once()
        with patch.object(w,'request',side_effect=[dict(live_terminal=True,relay_version=3),{'PO':dict(verified=False,status='Session ID mismatch')}]):
            self.assertEqual(m.verified_route(target,'team','PO'),(None,'Session ID mismatch'))

    def test_po_and_engineer_cannot_share_terminal(self):
        a=dict(cli='x',peer='person',session='unique',cwd='/project')
        cfg=dict(teams={'team':{'PO':a,'dev':a}})
        self.assertFalse(any(row['verified'] for row in w.bindings(cfg,'team').values()))

    def test_chat_waits_for_exact_po_then_routes_and_persists(self):
        from concurrent.futures import Future
        from datetime import datetime
        import execution as ex
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'PRIVATE',Path(tmp)):
            root=Path(tmp)
            service=dict(since='',agents={'t':dict(po_terminal=dict(role='PO',socket='test',uid=123))})
            team=dict(id='t',named=[],active_epics=[])
            portfolio=dict(teams=[team],epics=[],stories=[],features=[])
            board=dict(id='b',phase='started',team='t',start='2000-01-01',end='2099-12-31',started='2000-01-01',
                plan=dict(goal='search'),stories=[],execution=dict(rounds={'start':dict(report={},at='2000-01-01')}))
            ex.ask_po(board,'Give me a status update')
            m.pi.save_json(root,m.sprints.FILE,dict(boards=[board],briefs=[]))
            class Fake:
                def submit(self,fn,target,payload):
                    self.payload=payload
                    self.future=Future()
                    return self.future
            pool=Fake()
            d=m.Dispatcher(service,pool)
            def tick():d.tick(root,portfolio,dict(events=[]),[])
            with patch.object(m,'verified_route',return_value=(None,'Session ID mismatch')):tick()
            self.assertFalse(hasattr(pool,'payload'))
            for record in d.records.values():
                if type(record)==dict:record['next']=0
            with patch.object(m,'verified_route',return_value=(dict(reference='12345678'),None)):tick()
            self.assertEqual(pool.payload['operation'],'terminal')
            self.assertEqual(pool.payload['bound_id'],'12345678')
            self.assertEqual(pool.payload['payload']['question'],'Give me a status update')
            pool.future.set_result(dict(reply='Awaiting team confirmation.'))
            tick()
            self.assertEqual(ex.conversation(m.sprints.load(root)['boards'][0])[-1]['reply'],'Awaiting team confirmation.')

    def test_first_job_can_be_a_po_link(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'PRIVATE',Path(tmp)):
            root=Path(tmp)
            service=dict(since='',agents={'t':dict(po_terminal=dict(role='PO',socket='test',uid=123))})
            portfolio=dict(teams=[dict(id='t',named=[],active_epics=[])],epics=[],stories=[],features=[])
            channel=dict(id='link',issues={},at=m.pi.now(),reference='12345678',role='PO')
            board=dict(id='b',phase='started',team='t',start='2000-01-01',end='2099-12-31',started='2000-01-01',
                plan=dict(goal='search'),stories=[],execution=dict(channel=channel,rounds={'start':dict(report={},at='2000-01-01')}))
            m.pi.save_json(root,m.sprints.FILE,dict(boards=[board],briefs=[]))
            pool=Mock()
            dispatcher=m.Dispatcher(service,pool)
            with patch.object(m,'verified_route',return_value=(dict(reference='12345678'),None)),patch.object(m.po_channel,'collect'),patch.object(m.po_channel,'reminder',return_value='') as remind:
                dispatcher.tick(root,portfolio,dict(events=[]),[])
                remind.assert_called_once()
                self.assertEqual(pool.submit.call_args.args[-1]['bound_id'],'12345678')

    def test_background_error_keeps_planner_alive(self):
        import pi_server as server
        from types import SimpleNamespace
        from unittest.mock import Mock
        app=SimpleNamespace(scheduler_enabled=True,dispatcher=None,next_tick=0,tick=Mock(side_effect=UnboundLocalError()))
        with patch.object(server.team_design,'finish'),patch.object(server.initiatives,'finish'),patch.object(sys,'stderr'),patch.object(server,'monotonic',return_value=100):
            server.PlannerServer.service_actions(app)
            self.assertIn('Retrying',app.scheduler_status['error'])
            server.PlannerServer.service_actions(app)
            app.tick.assert_called_once()
            app.tick.side_effect=None
            with patch.object(server,'monotonic',return_value=121):
                server.PlannerServer.service_actions(app)
                self.assertEqual(app.tick.call_count,2)
