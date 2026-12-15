import os,sys,time,unittest,socket,tempfile,json
from unittest.mock import patch
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parent))
import po_channel as pc
import estimate_worker as worker
import execution,sprints
import pi_planning as pi

class Channel(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.day=datetime.now(pc.LONDON).date().isoformat()
        self.b=dict(team='blue',id='board',phase='started',start=self.day,end=self.day,execution=dict(rounds={}),
                    version=1,activity=[],holds=['Release held'],approvals={},plan=dict(goal='test'),stories=[])
        self.target=dict(role='Product',socket='test')
        self.service=dict(agents=dict(blue=dict(po_terminal=self.target)))
        self.peer=dict(name='Product',sessionId='abcdefgh-x',cwd='/project',kind='interactive',state='busy')
        self.cfg=dict(teams=dict(blue=dict(Product=dict(session='abcdefgh-x',cwd='/project'))))
        self.post=dict(team='blue',role='Product',board='board',kind='decision',text='Sample decision')
        for pa in (patch.object(worker,'LIVE_TERMINALS',True),patch.object(worker.Claude,'discover',return_value=[self.peer]),
                   patch.object(worker,'session_parent',return_value=self.peer),patch.object(worker,'sender_pid',return_value=55)):
            pa.start()
            self.addCleanup(pa.stop)
        self.ack=True
        self.ready=True
    def wire(self,target,job):
        if job['operation']=='ping':return dict(po_outbox=self.ready,relay_version=5,live_terminal=True)
        if job['operation']=='identities':return dict(Product=dict(verified=True,reference='abcdefgh'))
        if job.get('ack') and not self.ack:raise OSError()
        return worker.po_channel(self.cfg,job,self.root)
    def connect(self):
        pc.connect(self.b,self.target,self.day)
        pi.save_json(self.root,sprints.FILE,dict(boards=[self.b]))
    def test_post_replay_and_context(self):
        with patch.object(worker,'request',self.wire):
            self.connect()
            receipt=worker.po_channel(self.cfg,self.post,self.root,object())['queued']
            self.ack=False
            pc.collect(self.root,self.service,self.day)
            self.ack=True
            pc.collect(self.root,self.service,self.day)
            b=sprints.load(self.root)['boards'][0]
            self.assertEqual(b['holds'],['Release held'])
            self.assertEqual(b['approvals'],{})
            self.assertEqual(len(pc.context(b)),1)
            self.assertEqual(b['execution']['channel']['received'],receipt)
            self.assertEqual(worker.po_channel(self.cfg,dict(self.post,kind='status'),self.root,object())['received'],[receipt])
            execution.ask_po(b,'Explain')
            event=next(execution.jobs('blue',dict(boards=[b]),self.day))
            self.assertEqual(execution.payload(dict(boards=[b]),'blue',event)['po_updates'][0]['text'],'Sample decision')
    def test_upgrade(self):
        with patch.object(worker,'request',self.wire):
            self.ready=False
            self.connect()
            self.assertFalse(list(execution.jobs('blue',sprints.load(self.root),self.day)))
            self.ready=True
            pc.collect(self.root,self.service,self.day)
            state=sprints.load(self.root)
            job=next(execution.jobs('blue',state,self.day))
            self.assertEqual(job['kind'],'po_link')
            execution.accept(state,'blue',job,dict(receipt='test'),[])
            self.assertFalse(list(execution.jobs('blue',state,self.day)))
    def test_wrong_session(self):
        for changes in (dict(sessionId='wrong'),dict(cwd='/other')):
            with patch.object(worker,'session_parent',return_value=dict(self.peer,**changes)),self.assertRaises(PermissionError):
                worker.po_channel(self.cfg,self.post,self.root,object())
        with patch.object(worker.Claude,'discover',return_value=[self.peer,self.peer]),self.assertRaises(ValueError):
            worker.po_channel(self.cfg,self.post,self.root,object())
    def test_invalid(self):
        with patch.object(worker,'request',self.wire):
            self.connect()
        for change in (dict(board='other'),dict(team='elsewhere'),dict(role='Engineer'),dict(kind='approve'),dict(at=0)):
            with self.assertRaises(ValueError):
                pc.receive(self.b,self.b['execution']['channel'],dict(dict(self.post,id='1'*24,at=int(time.time())),**change))
    def test_save_before_ack(self):
        with patch.object(worker,'request',self.wire):
            self.connect()
            worker.po_channel(self.cfg,self.post,self.root,object())
            with patch.object(pi,'save_json',side_effect=OSError()),self.assertRaises(OSError):
                pc.collect(self.root,self.service,self.day)
            self.assertTrue(worker.po_channel(self.cfg,dict(self.post,kind='status'),self.root,object())['pending'])
    def test_pinned_session_required(self):
        with patch.object(worker,'request',self.wire):
            self.connect()
            self.cfg['teams']['blue']['Product']['session']='different'
            pc.collect(self.root,self.service,self.day)
            self.assertTrue(sprints.load(self.root)['boards'][0]['execution']['channel']['offline'])
