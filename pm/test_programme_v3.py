from datetime import timedelta
from pathlib import Path
from unittest.mock import patch, Mock
import copy
import json
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import programme_v3 as v
import programme_manager as pm
import execution
import po_monitor as monitor


class Programme(unittest.TestCase):
    def setUp(self):
        self.now=v.datetime.now(v.LONDON).replace(hour=10)
        self.day=str(self.now.date())
        self.b=self.board("north")
        self.s=dict(boards=[self.b],briefs=[])
        self.store=dict(teams={t:dict(paused=False,rules=v.authority.DEFAULT.copy()) for t in ["north","south"]},
                        sprints={},requests={},history=[])
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data=Path(self.tmp.name)
        self.manager=pm.Manager(self.data,None)
        self.manager.api(dict(action="configure",enabled=True,clarify=True,limit=10))
        pm.pi.save_json(self.data,v.authority.FILE,self.store)
        self.roster=patch.object(v.coordination,"roster_context",return_value=({"QA":"Reviewer","Dev":"Developer"},[],{}))
        self.roster.start()
        self.addCleanup(self.roster.stop)

    def board(self,team):
        x=dict(channel=dict(id=team,received=True,role="PO",reference=team+"-po",at="2000"),
               enabled=True,routing=dict(targets={"Dev":team+"-dev","QA":team+"-qa"}),messages={},rounds={})
        story=dict(id="task",title="Inspect export",status="Blocked",owner="Dev",start=self.day,end=self.day,hours=4)
        b=dict(id="board-"+team,team=team,phase="started",started=True,start="2000-01-01",end="2099-01-01",
               stories=[story],execution=x,approvals={k:True for k in v.sprints.APPROVALS},plan=dict(members={"Dev":{}}))
        x["autonomy"]=dict(scope=v.autonomy.fingerprint(b),enabled=True,cycles={})
        return b

    def enable(self,b=None,reviews=True):
        v.configure(self.s,b or self.b,self.store,self.day,dict(enabled=True,reviews=reviews))

    def tick(self,budget=20):
        return v.advance(self.s,self.store,self.now,budget,True)

    def answer(self,phase,b=None,**answer):
        b=b or self.b
        event=next(e for e in v.jobs(self.s,b,self.day) if execution.locate(self.s,b["team"],e)[1]["phase"]==phase)
        j=execution.locate(self.s,b["team"],event)[1]
        self.assertTrue(v.permitted(self.s,b,j,self.store,self.day))
        payload=execution.payload(self.s,b["team"],event)
        self.assertTrue(payload["read_only"])
        self.assertFalse(payload["release"])
        execution.accept(self.s,b["team"],event,dict(reply="Local evidence",**answer),[])
        return j

    def test_readonly_recovery_and_review(self):
        self.assertFalse(self.tick())
        self.enable()
        self.assertEqual(len(self.tick()),1)
        self.assertFalse(self.tick())
        self.answer("plan",reviewer="QA",alternative="Review in parallel")
        self.tick()
        self.answer("owner",actual_hours=6)
        self.tick()
        self.answer("capacity",available=True)
        self.tick()
        self.answer("review")
        self.tick()
        self.answer("verify",target=self.day)
        self.tick(0)
        self.assertEqual(v.snapshot(self.s,self.b,self.day)["cases"][0]["stage"],"Awaiting board evidence")
        self.assertEqual(self.b["stories"][0]["status"],"Blocked")
        self.b["stories"][0]["status"]="Done"
        self.tick()
        row=v.snapshot(self.s,self.b,self.day)
        self.assertEqual(row["resolved"],["Inspect export"])
        self.assertEqual(row["learning"]["estimate_ratio"],1.5)
        self.assertEqual(self.b["stories"][0]["owner"],"Dev")

    def test_no_reviewer_without_consent(self):
        self.enable(reviews=False)
        self.tick()
        self.answer("plan",reviewer="QA")
        self.tick()
        self.answer("owner")
        self.tick()
        self.answer("verify")
        self.assertNotIn("capacity",[j["phase"] for j in v.track(self.s,self.b)["jobs"].values()])

    def test_governance(self):
        for gate in v.GATES:
            self.enable()
            self.tick()
            before=copy.deepcopy(self.b)
            self.answer("plan",decision="Founder decision required",gate=gate,approved=True,push=True,deploy=True)
            self.assertFalse(self.tick())
            self.assertEqual(before,self.b)
            self.assertTrue(v.snapshot(self.s,self.b,self.day)["decisions"])
            self.s.pop("programme_v3")

    def test_pairing_policy_and_pause(self):
        self.enable()
        self.tick()
        j=next(iter(v.track(self.s,self.b)["jobs"].values()))
        self.assertTrue(v.can_send(self.data,self.s,self.b,j,"north-po"))
        self.assertFalse(v.can_send(self.data,self.s,self.b,j,"other"))
        self.store["teams"]["north"]["paused"]=True
        self.assertFalse(v.permitted(self.s,self.b,j,self.store,self.day))
        self.store["teams"]["north"]["paused"]=False
        self.b["execution"]["channel"]["reference"]="changed"
        self.assertFalse(v.permitted(self.s,self.b,j,self.store,self.day))
        v.configure(self.s,self.b,self.store,self.day,dict(enabled=False))
        self.assertFalse(list(v.jobs(self.s,self.b,self.day)))

    def test_cross_team(self):
        a=self.b
        b=self.board("south")
        self.s["boards"].append(b)
        for side,peer,direction in [(a,b,"dependency_to"),(b,a,"dependency_from")]:
            side["stories"][0]["status"]="Done"
            side["execution"]["messages"]["shared"]={direction:peer["id"],"peer_name":peer["team"],
                "channel":side["team"],"reference":side["team"]+"-po","dependency_status":"Confirmed","reply":"Sensitive detail","note":"Private question","at":self.day}
        self.enable(a)
        self.assertFalse(self.tick())
        self.enable(b)
        link=b["execution"]["messages"]["shared"]
        link["reference"]="stale"
        self.assertFalse(self.tick())
        link["reference"]="south-po"
        self.tick()
        self.answer("handover",b,ready=True,target=self.day)
        self.tick()
        j=self.answer("receipt",a,received=True)
        self.assertNotIn("Sensitive detail",json.dumps(j))
        self.assertNotIn("Private question",json.dumps(j))
        self.tick(0)
        self.assertEqual(v.snapshot(self.s,a,self.day)["cases"][0]["stage"],"Receipt confirmed")
        self.assertFalse(self.tick())

        self.now+=timedelta(days=1)
        self.assertFalse(self.tick())

    def test_queued_request_expires_when_resolved(self):
        self.enable()
        self.tick()
        self.b["stories"][0]["status"]="Done"
        self.tick()
        self.assertFalse(list(v.jobs(self.s,self.b,self.day)))

    def test_daily_brief_and_learning(self):
        self.tick()
        morning=v.track(self.s,self.b)["mornings"][self.day]
        self.assertEqual(morning["blocked"],1)
        self.b["stories"][0]["status"]="Done"
        self.tick()
        self.assertEqual(morning["blocked"],1)
        self.assertEqual(v.snapshot(self.s,self.b,str(self.now.date()+timedelta(days=1)))["change"],1)
        self.s["boards"].append(dict(team="north",id="past",phase="closed",stories=[
            dict(id=str(i),status="Done",title="Example",completed_at="2025-02-04",started_at="2025-02-01",
                 end="2025-02-02",hours=4,actual_hours=6) for i in range(3)]))
        m=v.metrics(self.s,"north")
        self.assertEqual((m["buffer"],m["observed_days"],m["estimate_ratio"]),(2,4,1.5))
        self.assertEqual(v.metrics(self.s,"south")["completed"],0)

    def test_real_dispatcher_offline(self):
        self.enable()
        self.tick()
        pm.pi.save_json(self.data,v.sprints.FILE,self.s)
        pool=Mock()
        service=dict(since='',agents={'north':dict(po_terminal=dict(role='PO',socket='test',uid=123))})
        portfolio=dict(teams=[dict(id='north',named=[],active_epics=[])],epics=[],stories=[],features=[])
        with patch.object(monitor,'PRIVATE',self.data),patch.object(monitor.po_channel,'collect'),patch.object(
            monitor,'verified_route',return_value=(dict(reference='north-po'),None)),patch.object(
            monitor.coordination,'maintain',return_value=False),patch.object(execution,'sync',return_value=False),patch.object(
            monitor,'session_jobs',side_effect=lambda *args: v.jobs(self.s,self.b,self.day)):
            d=monitor.Dispatcher(service,pool)
            d.tick(self.data,portfolio,dict(events=[]),[])
            packet=pool.submit.call_args.args[-1]
            self.assertEqual(packet["bound_id"],"north-po")
            self.assertTrue(packet["payload"]["read_only"])
            self.assertFalse(packet["payload"]["release"])
            self.assertNotIn("sprint_plan",packet["response_protocol"])

    def test_engineering_dispatcher_offline(self):
        self.enable()
        self.tick()
        self.answer("plan")
        self.tick()
        pm.pi.save_json(self.data,v.sprints.FILE,self.s)
        pool=Mock()
        service=dict(since='',agents={'north':dict(po_terminal=dict(role='PO',socket='test',uid=123),
            engineering=dict(members={'Dev':dict(role='Dev',socket='test',uid=123)}))})
        portfolio=dict(teams=[dict(id='north',named=[],active_epics=[])],epics=[],stories=[],features=[])
        with patch.object(monitor,'PRIVATE',self.data),patch.object(monitor.po_channel,'collect'),patch.object(
            monitor,'verified_route',return_value=(dict(reference='north-dev'),None)),patch.object(
            monitor.coordination,'maintain',return_value=False),patch.object(execution,'sync',return_value=False),patch.object(
            Path,'is_socket',return_value=True),patch.object(monitor,'session_jobs',side_effect=lambda *args: v.jobs(self.s,self.b,self.day)):
            d=monitor.Dispatcher(service,pool)
            d.tick(self.data,portfolio,dict(events=[]),[])
            packet=pool.submit.call_args.args[-1]
            self.assertEqual(packet["bound_id"],"north-dev")
            self.assertTrue(packet["payload"]["read_only"])
            self.assertFalse(packet["payload"]["release"])

    def test_decision_receipt_replaces_stale_question(self):
        self.enable()
        self.tick()
        self.answer("plan",decision="Is approval outstanding?",gate="permissions")
        self.tick()
        with patch.object(v.followup,"history",return_value=[dict(state="resolved")]):
            self.assertEqual(len(self.tick()),1)
            self.assertFalse(v.snapshot(self.s,self.b,self.day)["decisions"])
            self.assertFalse(self.tick())

    def test_recurring_is_distinct_from_ongoing(self):
        self.tick()
        self.now+=timedelta(days=1)
        self.tick()
        self.assertEqual(v.metrics(self.s,"north")["repeated_blockers"],0)
        self.b["stories"][0]["status"]="In progress"
        self.tick()
        self.b["stories"][0]["status"]="Blocked"
        self.tick()
        self.assertEqual(v.metrics(self.s,"north")["repeated_blockers"],1)

    def test_structured_followup(self):
        self.enable()
        self.b['stories'][0]['status']='In review'
        msg=dict(automatic=False,at=v.pi.now(),answered=v.pi.now(),note='Please ask the reviewer for availability')
        self.b['execution']['messages']['q']=msg
        item=dict(member='QA',story='task',purpose='review')
        v.capture_followups(self.s,self.b,msg,dict(followups=[item,item,dict(item,purpose='deploy')]))
        ref,=msg['followups'].values()
        self.tick(1)
        self.tick(0)
        self.assertNotIn('received',ref)
        self.answer('enquire')
        self.tick(1)
        self.assertIn('received',ref)
        self.assertNotIn('closed',ref)
        self.answer('report')
        self.tick(0)
        self.assertTrue(ref['closed'])
        self.assertEqual(ref['stage'],'PO received reply')
        self.assertEqual(self.b['stories'][0]['status'],'In review')

    def test_reject_unverified_or_unauthorised_followup(self):
        self.enable()
        msg=dict(automatic=False,at=v.pi.now(),note='Check with the reviewer')
        item=dict(member='QA',story='task',purpose='review')
        v.capture_followups(self.s,self.b,msg,dict(followups=[dict(item,member='Unknown'),
            dict(item,story='OtherTeam'),dict(item,purpose='push')]))
        self.assertNotIn('followups',msg)
        msg['note']='Do not contact anyone'
        v.capture_followups(self.s,self.b,msg,dict(followups=[item]))
        self.assertNotIn('followups',msg)

    def test_plain_promise_needs_confirmed_target(self):
        self.enable()
        msg=dict(automatic=False,at=v.pi.now(),answered=v.pi.now(),note="Please ask the reviewer",
                 reply="I am raising an urgent request through the planner.")
        self.b["execution"]["messages"]["q"]=msg
        v.capture_followups(self.s,self.b,msg,{})
        self.tick(1)
        self.assertFalse(msg.get("followups"))
        self.answer("clarify_contact",followups=[dict(member="QA",story="task",purpose="review")])
        self.tick(1)
        self.assertNotIn("contact_check",msg)
        self.assertEqual(next(iter(msg["followups"].values()))["stage"],"Queued for QA")

    def submission(self, reviews=True):
        s=self.b['stories'][0]
        s.update(status='In review',acceptance='Show the expected export')
        a=self.b['execution']['autonomy']
        result=dict(owner='Dev',mode='implement',outcome='review',status='In review',
                    at=v.pi.now(),review='Independent check needed',files=['export.py'],
                    evidence='Export snapshot',tests='Three tests passed')
        a.update(current='work',cycles=dict(work=dict(phase='waiting',date=self.day,
                 results={'task':result},queue=[])),scope=v.autonomy.fingerprint(self.b))
        self.enable(reviews=reviews)
        return result

    def test_immediate_independent_review_and_return(self):
        result=self.submission()
        self.tick()
        self.answer('flow_intake',reviewer='Reviewer')
        self.tick()
        job=self.answer('flow_review',available=True,received=True,evidence='export.py misses field X')
        self.assertEqual(job['member'],'QA')
        self.tick()
        self.answer('flow_return',correction='Field X missing')
        self.tick()
        self.assertEqual(self.answer('flow_gap')['member'],'Dev')
        self.tick()
        self.assertEqual(v.track(self.s,self.b)['flow']['task']['stage'],'Owner replied')
        self.assertEqual(self.b['stories'][0]['status'],'In review')
        self.assertFalse(self.tick())
        self.assertNotIn('accepted',result)

    def test_only_evidenced_review_counts(self):
        self.submission()
        self.tick()
        self.answer('flow_intake',reviewer='QA')
        self.tick()
        self.answer('flow_review',available=True,received=True)
        self.tick()
        self.assertEqual(v.track(self.s,self.b)['flow']['task']['stage'],'Acknowledged · findings pending')
        self.assertFalse(self.tick())

    def test_review_requires_grant_and_matching_revision(self):
        result=self.submission(False)
        self.tick()
        self.answer('flow_intake',reviewer='QA')
        self.assertFalse(self.tick())
        self.assertEqual(v.track(self.s,self.b)['flow']['task']['stage'],'Independent review off')
        self.enable(reviews=True)
        self.tick()
        j=next(j for j in v.track(self.s,self.b)['jobs'].values() if j['phase']=='flow_review')
        result['files']=['another.py']
        self.assertFalse(v.permitted(self.s,self.b,j,self.store,self.day))
        self.tick()
        self.assertTrue(j['cancelled'])

    def test_missing_handover_then_early_support(self):
        result=self.submission()
        result['tests']=''
        slot=dict(story='task',member='QA',start='2099-01-01',end='2099-01-02')
        with patch.object(v.coordination,'roster_context',return_value=({'QA':'Tester','Dev':'Developer'},[slot],{})):
            self.tick()
            self.answer('flow_handover')
            self.tick()
            self.answer('flow_intake',reviewer='QA')
            self.tick()
            event,=v.jobs(self.s,self.b,self.day)
            job=execution.locate(self.s,'north',event)[1]
            self.assertEqual(job['phase'],'flow_review')
            self.assertEqual(job['member'],'QA')
            self.assertTrue(v.permitted(self.s,self.b,job,self.store,self.day))
            self.assertEqual(slot['start'],'2099-01-01')

    def test_idle_owner_recheck_once_and_fixed_starts(self):
        self.submission()
        a=self.b["execution"]["autonomy"]
        a["cycles"]["work"]["results"]={}
        s=self.b["stories"][0]
        s.update(status="To do",start="2099-01-01",end="2099-01-01",fixed_start=True)
        a["scope"]=v.autonomy.fingerprint(self.b)
        self.enable()
        self.tick()
        self.assertFalse(a.get('refresh'))
        s.pop('fixed_start')
        self.tick()
        self.assertTrue(a['refresh'])
        a['refresh']=False
        self.tick()
        self.assertFalse(a['refresh'])
        self.assertEqual(s['start'],'2099-01-01')

    def test_one_review_per_member_and_revocation(self):
        result=self.submission()
        self.b['stories'].append(dict(self.b['stories'][0],id="second",title="Second"))
        a=self.b['execution']['autonomy']
        a['cycles']['work']['results']['second']=dict(result)
        a['scope']=v.autonomy.fingerprint(self.b)
        self.enable()
        self.tick()
        self.answer('flow_intake',reviewer='QA')
        self.answer('flow_intake',reviewer='QA')
        self.tick()
        event,=v.jobs(self.s,self.b,self.day)
        job=execution.locate(self.s,"north",event)[1]
        self.assertEqual(job['phase'],'flow_review')
        self.assertTrue(v.permitted(self.s,self.b,job,self.store,self.day))
        self.enable(reviews=False)
        self.assertFalse(v.permitted(self.s,self.b,job,self.store,self.day))
        self.assertFalse(list(v.jobs(self.s,self.b,self.day)))

    def test_waiting_owner_and_hard_gate(self):
        self.submission()
        a=self.b['execution']['autonomy']
        a['cycles']['work']['results']={}
        story=self.b['stories'][0]
        story.update(status='To do',start='2098-01-01',end='2099-01-01')
        a['scope']=v.autonomy.fingerprint(self.b)
        self.enable()
        for name in ('fixed_start','hold','not_before','dependencies','requires_approval'):
            story[name]=True
            self.assertFalse(v.delivery_flow.ready_pool(self.s,self.b,self.day))
            del story[name]
        self.assertEqual(v.delivery_flow.ready_pool(self.s,self.b,self.day),{'Dev':'task'})
        a['cycles']['work']['decision']='Awaiting founder'
        self.assertFalse(v.delivery_flow.ready_pool(self.s,self.b,self.day))
