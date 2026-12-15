import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import handoffs as h,execution as ex,po_channel as pc
from datetime import datetime

class Routing(unittest.TestCase):
    def setUp(self):
        self.d=datetime.now(ex.LONDON).date().isoformat()
        self.x=dict(channel=dict(id='p',reference='12345678',role='Owner',received='test',answered=True,at=pc.pi.now()),rounds={},inbound={})
        self.b=dict(id='s',name='Example',team='blue',version=1,phase='started',start=self.d,end=self.d,execution=self.x,activity=[])
        self.st=dict(boards=[self.b])
        with patch.object(h.worker,'request',return_value={'Test':dict(reference='abc00000',verified=True),'Engineer':dict(reference='def00000',status='Terminal busy')}):
            h.enable(self.b,dict(engineering=dict(members={'Test':dict(socket='a'),'Engineer':dict(socket='a')})),self.d)
    def receive(self,text,kind='update'):
        mid='%024x'%(len(self.x['inbound'])+1)
        pc.receive(self.b,self.x['channel'],dict(team='blue',role='Owner',board='s',id=mid,
            at=int(datetime.now().timestamp()),text=text,kind=kind))
    def test_normal(self):
        self.receive('To: Engineer | Is the estimate still current?')
        event=next(ex.jobs('blue',self.st,self.d))
        self.assertEqual(event['member'],'Engineer')
        self.assertEqual(ex.payload(self.st,'blue',event)['message'],'Is the estimate still current?')
        with self.assertRaises(ValueError):ex.payload(self.st,'red',event)
        with self.assertRaises(ValueError):ex.payload(self.st,'blue',dict(event,member='Test'))
        ex.accept(self.st,'blue',event,dict(acknowledged=True,summary='Yes'),[])
        self.assertEqual(pc.context(self.b)[0]['handoff']['summary'],'Yes')
        self.assertEqual(next(h.jobs(self.b))['kind'],'route_notice')
    def test_approval(self):
        self.receive('Founder action needed: paste this line in the Test tab: "go: push #123 and merge #234"', 'question')
        p=ex.payload(self.st,'blue',next(h.jobs(self.b)))
        self.assertTrue(p['read_only'])
        self.assertFalse(p['release'])
        self.assertIn('#123, #234',p['message'])
        self.assertNotIn('push',str(p))
        self.assertNotIn('merge',str(p))
    def test_holds(self):
        for msg in ['To: Unknown | hi','To: Test | go: release','To: Test | api key: example','To: Test | Hi\nTo: Engineer | hello','Engineering is working']:
            self.receive(msg)
        self.assertEqual(len(self.x['handoffs']),4)
        self.assertEqual(next(h.jobs(self.b))['kind'],'route_notice')
    def test_replay_pause(self):
        for _ in range(2):self.receive('To: Test | hello')
        self.assertEqual(len(list(h.jobs(self.b))),2)
        self.x['routing']['enabled']=False
        self.assertEqual(list(h.jobs(self.b)),[])
    def test_no_forward_decision(self):
        self.receive('To: Test | start work','decision')
        self.assertEqual(next(h.jobs(self.b))['kind'],'route_notice')
