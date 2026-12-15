from datetime import datetime
from pathlib import Path
import sys
import unittest
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parent))
import ceremony_runner as runner
import pi_checkin
import pi_planning
import po_monitor
import estimate_worker as worker


class CeremonyStart(unittest.TestCase):
    def setUp(self):
        self.team=dict(id="new",name="New",named=[dict(name="PO",role="Product Owner")],
                       active_epics=[],team_created_at="2026-12-15T09:44:13+00:00")
        self.portfolio=dict(teams=[self.team],strategy=dict(vision="Test"),features=[],epics=[])
        self.event=dict(title="Daily Scrum",type="daily-scrum",programme="new",status="planned",
                        start="2026-12-15",time="09:30",cadence_id="daily")
        self.runs=[]

    def tick(self):
        clock=datetime(2026,12,15,11,tzinfo=ZoneInfo("Europe/London"))
        return runner.run_clock(self.runs,self.portfolio,dict(events=[self.event]),clock,pi_planning,pi_checkin)

    def test_before_then_after(self):
        self.assertFalse(self.tick()[0])
        self.assertEqual(self.runs,[])
        self.event["time"]="10:00"
        self.assertTrue(self.tick()[0])
        self.assertFalse(self.tick()[0])
        self.assertEqual(len(self.runs[0]["checkins"]),1)
        info=po_monitor.summary(self.portfolio,self.runs,dict(owners={},boards=[]),{}, {})["teams"]["new"]
        self.assertEqual(info["ceremony"],"Daily Scrum")

    def test_reconcile_only_unanswered_early_requests(self):
        stamp=self.team.pop("team_created_at")
        self.tick()
        run=self.runs[0]
        prior=run["checkins"][0]
        run["checkins"].extend([dict(prior,id="in-progress",stage="collecting"),
            dict(prior,id="answered",replies={"owner":"yes"}),dict(prior,id="manual",ceremony=None)])
        self.team["team_created_at"]=stamp
        self.assertTrue(self.tick()[0])
        self.assertEqual([c["id"] for c in run["skipped_checkins"]],[prior["id"]])
        self.assertEqual(len(run["checkins"]),3)
        self.assertFalse(self.tick()[0])

    def test_summer_time(self):
        self.team["team_created_at"]="2026-07-15T08:31:00+00:00"
        self.assertTrue(runner.predates_team(self.team,dict(date="2026-07-15",time="09:30")))
        self.assertFalse(runner.predates_team(self.team,dict(date="2026-07-15",time="09:31")))

    def test_unconfirmed_dispatch(self):
        job=dict(team="new",member="PO")
        result=dict(id=worker.task_key("new","PO","test"),status=dict(state="failed",reason="dispatch_unconfirmed"))
        with self.assertRaisesRegex(ValueError,"No confirmed live dispatch"):
            worker.unwrap(dict(jsonrpc="2.0",id="test",result=result),job,"test")
