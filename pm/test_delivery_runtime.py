import json,os,sys,tempfile,threading,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parent.resolve()))
import delivery_runtime as d, estimate_worker as w, planning_tools as tools,po_monitor as monitor,sprints as sp

class Integration(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.cfg={'teams':{'alpha':{'Pat':dict(session='pat')}}}
        self.job=dict(team='alpha',member='Pat',operation='readiness',stories=[{'title':'Search'}])
    def test_a2a_replay_and_conflict(self):
        with patch.object(w,'handle',return_value=dict(basis='From team',done=True,vote=4)) as handler:
            req=w.envelope(self.job,'msg')
            with ThreadPoolExecutor(2) as pool:
                one,two=pool.map(lambda r:w.rpc(self.cfg,r,self.root),[req,req])
            self.assertEqual(handler.call_count,1)
            self.assertEqual(one,two)
            self.assertEqual(w.unwrap(one,self.job,'msg')['vote'],4)
            self.assertEqual(w.rpc(self.cfg,dict(method='tasks/get',params={'id':one['result']['id']}),self.root)['result'],one['result'])
            with self.assertRaises(ValueError):w.rpc(self.cfg,w.envelope(dict(self.job,stories=[]),'msg'),self.root)
            with self.assertRaises(ValueError):w.rpc(self.cfg,w.envelope(dict(self.job,operation='approve'),'x'),self.root)
            with self.assertRaises(KeyError):w.rpc(self.cfg,w.envelope(dict(self.job,team='foreign'),'x'),self.root)
    def test_recovery(self):
        key=d.request_id('alpha','event',1)
        with ThreadPoolExecutor(1) as pool:
            self.assertEqual(d.submit(pool,self.root,key,lambda t,j:dict(result=3),{},{}).result(),{'result':3})
        with ThreadPoolExecutor(1) as pool:
            self.assertEqual(d.submit(pool,self.root,key,None,{},{}).result(),{'result':3})
        self.assertNotEqual(key,d.request_id('beta','event',1))
    def test_dispatch_parallel_single_writer(self):
        barrier=threading.Barrier(2,timeout=4)
        class Demo:
            @staticmethod
            def run(target,payload):
                barrier.wait()
                return dict(basis='Direct member evidence',vote=4,done=True)
        team=dict(id='alpha',active_epics=[],named=[])
        config=dict(since='',agents=dict(alpha=dict(engineering=dict(members={n:dict(provider='demo') for n in ('Pat','Jo')}))))
        f=dict(id='f',board='b',team='alpha',planning=dict(id='q',state='running',turns=0,log=[]))
        b=dict(team='alpha',id='b',brief_id='f',phase='review',version=1,activity=[],start='2099-01-01',end='2099-01-12',
               plan=dict(goal='Find results',members={'Pat':{},'Jo':{}}),stories=[],definitions={'answer':{'stories':{}}},
               readiness_review=dict(checks={}),pursuit=dict(owners=['Pat','Jo'],missing=[],checks=['vote'],stage='collecting',round=1,replies={},at='2099-01-01'))
        sp.pi.save_json(self.root,sp.FILE,dict(briefs=[f],boards=[b]))
        with patch.object(monitor,'PRIVATE',self.root), patch.dict(w.ADAPTERS,demo=Demo),ThreadPoolExecutor(2) as pool:
            disp=monitor.Dispatcher(config,pool)
            def tick():disp.tick(self.root,dict(teams=[team],epics=[],features=[],stories=[]),dict(events=[]),[])
            tick()
            disp.active[1].result(timeout=6)
            for future in disp.parallel.values():future.result(timeout=6)
            tick()
            tick()
            b=sp.load(self.root)['boards'][0]
            self.assertEqual(set(b['pursuit']['replies']),{'Pat','Jo'})
            self.assertEqual(b['pursuit']['stage'],'review')
            self.assertTrue(b['definition_request'])
    def test_mcp_scope(self):
        sp.pi.save_json(self.root,'portfolio.json',dict(teams=[dict(id='a',active_epics=['e'])],epics=[dict(id='e')],
          features=[dict(id='f',epic='e')],stories=[dict(id='s',feature='f'),dict(id='private',feature='other')]))
        def rpc(method,**kw):return tools.rpc(self.root,'a',dict(id=2,method=method,params=kw))
        self.assertIn('tools',rpc('initialize')['result']['capabilities'])
        self.assertEqual(len(rpc('tools/list')['result']['tools']),5)
        self.assertNotIn('private',str(rpc('tools/call',name='backlog')))
        self.assertIn('error',rpc('tools/call',name='sprint',arguments={'team':'b'}))
        self.assertIn('error',rpc('tools/call',name='approve'))
        with self.assertRaises(ValueError):tools.github('wrong/../repo',42)
    def test_local_http_provider(self):
        from http.server import BaseHTTPRequestHandler,HTTPServer
        import a2a_http
        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def respond(self,value):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(value).encode())
            def do_GET(self):
                self.respond(dict(protocolVersion='0.3.0',url=endpoint,skills=[dict(id='readiness')]))
            def do_POST(self):
                msg=json.loads(self.rfile.read(int(self.headers['content-length'])))
                result=dict(id='ticket',kind='task',status=dict(state='working'))
                if msg['method']=='tasks/get':
                    result.update(status=dict(state='completed'),artifacts=[dict(parts=[dict(kind='data',data=dict(vote=4))])])
                self.respond(dict(jsonrpc='2.0',id=msg['id'],result=result))
        with HTTPServer(('127.0.0.1',0),Endpoint) as http:
            endpoint='http://127.0.0.1:'+str(http.server_port)+'/tasks'
            thread=threading.Thread(target=http.serve_forever,daemon=True)
            thread.start()
            try:
                target=dict(endpoint=endpoint,provider='a2a',skill='readiness')
                with patch.object(a2a_http.time,'sleep'):
                    self.assertEqual(a2a_http.invoke(target,self.job,'id'),dict(vote=4))
                with self.assertRaises(ValueError):a2a_http.discover(dict(target,skill='invalid'))
                with self.assertRaises(ValueError):a2a_http.discover(dict(target,endpoint='https://example.org/'))
            finally:http.shutdown();thread.join()
    def test_legacy_serializes(self):
        import time
        lock=threading.Lock()
        def legacy(target,job):
            self.assertTrue(lock.acquire(False))
            try:
                time.sleep(.02)
                return dict(legacy=True)
            finally:lock.release()
        with patch.object(w,'request',return_value=dict(ok=True)), ThreadPoolExecutor(2) as pool:
            fs=[d.submit(pool,self.root,str(n),legacy,dict(socket='old',provider='demo'),self.job) for n in range(2)]
            self.assertTrue(all(f.result()['legacy'] for f in fs))
