import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import team_design as design
import team_host as host
import estimate_worker as worker
import po_monitor
import sprints


class TeamDesignTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        pool = ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        self.server = SimpleNamespace(dispatcher=None,prompt_worker=pool)
        self.data = dict(teams=[],epics=[],features=[],strategy=dict(vision={}))
        design.pi.save_json(self.root,"portfolio.json",self.data)
        self.cfg = dict(host=dict(root=str(self.root),id="test",cwd="/project",cli="claude"),
                        teams={},designs={})
        self.spec = dict(roles=["Product Owner","QA","QA"],mission="Test local software",name="Quality")
        self.job = dict(team="team-0123456789abcdef",operation="team_create",host="test",**self.spec)

    def api(self,action,**body):
        return design.api(self.server,self.root,design.merge(self.root,self.data),dict(action=action,**body))

    def test_offline_and_manual(self):
        with patch.object(design.HTTPConnection,"request",side_effect=OSError):
            draft=self.api("suggest",mission=self.spec["mission"])
            self.server.team_draft[1].result()
            self.assertIn("unavailable",self.api("draft",**draft)["source"])
        self.assertFalse(design.designs(self.root))
        with patch.object(worker,"request") as request:
            answer=self.api("approve",**self.spec)
            self.assertFalse(answer["launch"])
            self.assertTrue(self.api("status",team=answer["team"])["unpaired"])
            request.assert_not_called()
        self.assertEqual(len(design.merge(self.root,self.data)["teams"]),1)
        with self.assertRaises(ValueError):
            self.api("approve",**self.spec)

    def test_changed_host_and_missing_po(self):
        with self.assertRaises(ValueError):
            self.api("approve",**dict(self.spec,roles=["Developer","QA"]))
        with patch.object(design,"probe",return_value=dict(host="new")):
            with self.assertRaises(ValueError):
                self.api("approve",launch=True,account="user",host="old",**self.spec)
        self.assertFalse(design.designs(self.root))

    def test_duplicate_delivery_after_restart(self):
        with patch.object(host,"launch") as launch:
            response=worker.handle(self.cfg,self.job)
            self.assertEqual(len(set(response["peers"].values())),3)
            saved=json.loads((self.root/"connections.json").read_text())
            self.assertEqual(response,worker.handle(saved,self.job))
            with self.assertRaises(ValueError):
                worker.handle(saved,dict(self.job,name="Different"))
            self.assertEqual(launch.call_count,3)
            self.assertEqual(len({call.args[0]["session"] for call in launch.call_args_list}),3)

    def test_partial_launch(self):
        with patch.object(host,"launch",side_effect=[None,OSError(),None,None]) as launch:
            self.assertEqual(worker.handle(self.cfg,self.job)["failed"],["Member 1"])
            self.assertEqual(worker.handle(self.cfg,self.job)["failed"],[])
            self.assertEqual(launch.call_count,4)

    def test_managed_enrolment_and_routing(self):
        service=dict(agents={"existing":{"intact":True}})
        self.server.dispatcher=SimpleNamespace(service=service)
        info=dict(profile="default",account="local",workspace="/project",host="test",target=dict(uid=12,socket="/temp"))
        with patch.object(po_monitor,"PRIVATE",self.root),patch.object(design,"probe",return_value=info), \
             patch.object(host,"launch") as launch,patch.object(worker,"request",side_effect=lambda _,job:worker.handle(self.cfg,job)):
            key=self.api("approve",launch=True,**info,**self.spec)["team"]
            self.server.team_jobs[key].result()
            design.finish(self.server,self.root)
            self.assertEqual(launch.call_count,3)
            self.assertTrue(service["agents"]["existing"]["intact"])
            self.assertEqual(len(service["agents"][key]["engineering"]["members"]),2)
            run=design.pi.read_runs(self.root)
            self.assertEqual(run[0]["stage"],"briefing")
            team=design.designs(self.root)[key]["team"]
            self.assertEqual(sprints.route(team,run,{"owners":{}})["name"],"PO")
            with patch.object(worker.Claude,"discover",return_value=[]):
                self.api("status",team=key)
                self.server.team_checks[key].result()
                self.assertFalse(self.api("status",team=key)["rows"]["PO"]["verified"])

    def test_launch_arguments(self):
        with patch.object(host.sys,"platform","darwin"),patch.object(host.subprocess,"run") as run:
            run.return_value.returncode=0
            run.return_value.stdout="221:/dev/ttys013"
            worker.handle(self.cfg,dict(self.job,mission="$(echo untrusted)"))
            calls=[call.args[0] for call in run.call_args_list]
            self.assertEqual(calls[0][-3:],["Project-Quality-PO","0",""])
            self.assertEqual(calls[1][-3:],["Project-Quality-QA","221","/dev/ttys013"])
            self.assertEqual(calls[2][-3:],["Project-Quality-QA-2","221","/dev/ttys013"])
            self.assertEqual(run.call_count,3)
            for file in self.root.glob("*.command"):
                self.assertNotIn("untrusted",file.read_text())
                self.assertIn("--session-id",file.read_text())
                self.assertNotIn("--dangerously",file.read_text())

    def test_wizard_ignores_browser_path_and_does_not_approve(self):
        from concurrent.futures import Future
        job=Future()
        job.set_result(dict(account="desktop",workspace="/selected",host="id",profile="mac-demo",target={}))
        self.server.folder_job=job
        with patch.object(sys,"platform","darwin"):
            answer=self.api("folder_status",workspace="/other")
        self.assertEqual(answer["workspace"],"/selected")
        self.assertNotIn("target",answer)
        self.assertFalse(design.designs(self.root))

    def test_wizard_cancel_preserves_draft(self):
        from concurrent.futures import Future
        job=Future()
        job.set_exception(ValueError("cancelled"))
        self.server.folder_job=job
        with patch.object(sys,"platform","darwin"),self.assertRaisesRegex(ValueError,"cancelled"):
            self.api("folder_status")
        self.assertIsNone(self.server.folder_job)
        self.assertFalse(design.designs(self.root))

    def test_restore_requires_approved_binding(self):
        import team_wizard
        account="desktop"
        info=dict(account=account,profile="mac-demo",workspace=str(self.root),host="saved")
        cfg=self.root/".progrello-teams"/str(__import__("os").getuid())/"mac-demo"
        cfg.mkdir(parents=True)
        (cfg/"connections.json").write_text(json.dumps(dict(host=dict(id="saved",cwd=str(self.root)))))
        with patch.object(Path,"home",return_value=self.root),patch.object(team_wizard,"start") as start:
            team_wizard.restore({"team":dict(host=info)},account,None)
            team_wizard.restore({"team":dict(host=dict(info,host="changed"),guided=True)},account,None)
            start.assert_not_called()
            team_wizard.restore({"team":dict(host=info,guided=True)},account,None)
            start.assert_called_once()

    def test_tab_target_closed(self):
        with patch.object(host.subprocess,"run",side_effect=[
                SimpleNamespace(returncode=0,stdout="no-anchor"),
                SimpleNamespace(returncode=0,stdout="91:/dev/ttys002")]) as run:
            self.assertEqual(host.terminal_tab("file","QA",("95","/dev/ttys001")),("91","/dev/ttys002"))
            self.assertEqual(run.call_args.args[0][-2:],["0",""])

    def test_automation_denied_and_timeout(self):
        with patch.object(host.subprocess,"run",return_value=SimpleNamespace(returncode=1,stderr="(-1743)")) as run:
            self.assertFalse(host.terminal_tab("file","QA",None))
            self.assertEqual(run.call_args.args[0],["/usr/bin/open","-a","Terminal","file"])
        with patch.object(host.subprocess,"run",side_effect=host.subprocess.TimeoutExpired("osascript",45)) as run:
            self.assertFalse(host.terminal_tab("file","QA",None))
            run.assert_called_once()

    def test_manage_draft_and_restore_after_refresh(self):
        key=self.api("approve",**self.spec)["team"]
        model=self.api("manage",team=key)
        model["name"]="Quality engineering"
        model["people"].append(dict(name="Member 3",role="Tester"))
        self.api("edit",team=key,**model)
        with self.assertRaises(ValueError):
            self.api("edit",team=key,**model)
        current=self.api("manage",team=key)
        self.assertEqual(current["people"][-1]["role"],"Tester")
        with self.assertRaises(ValueError):
            self.api("delete",team=key,version=current["version"])
        self.api("delete",team=key,confirm=True,version=current["version"])
        self.assertEqual(design.merge(self.root,dict(teams=[]))["teams"],[])
        self.assertNotIn(key,design.live_designs(self.root))
        with self.assertRaises(ValueError):
            self.api("launch",team=key)
        item=self.api("deleted")["teams"][0]
        self.api("restore",team=key,version=item["version"])
        self.assertEqual(self.api("manage",team=key)["name"],"Quality engineering")

    def test_imported_team_preserves_backlog_and_inherited_roles(self):
        team=dict(id="other",name="Simple",active_epics=["A"],named=[dict(name="Alex",role="Engineer")])
        self.data["teams"].append(team)
        model=self.api("manage",team="other")
        model.update(mission="Work together",name="Simple team")
        self.api("edit",team="other",**model)
        fresh=dict(team,active_epics=["B"],named=[dict(name="Alex",role="Lead")])
        result=design.merge(self.root,dict(teams=[fresh]))["teams"][0]
        self.assertEqual(result["active_epics"],["B"])
        self.assertEqual(result["named"][0]["role"],"Lead")
        self.assertEqual(result["name"],"Simple team")
        self.assertEqual(team["name"],"Simple")

    def test_running_sprint_and_session_protection(self):
        key=self.api("approve",**self.spec)["team"]
        self.server.dispatcher=SimpleNamespace(service=dict(agents={key:{"paired":True}}))
        model=self.api("manage",team=key)
        self.assertTrue(model["linked"])
        with self.assertRaises(ValueError):
            self.api("edit",team=key,**dict(model,people=model["people"][:-1]))
        self.api("edit",team=key,**dict(model,name="Renamed"))
        design.pi.save_json(self.root,sprints.FILE,dict(boards=[dict(team=key,phase="started",end="2099-01-01")]))
        model=self.api("manage",team=key)
        with self.assertRaises(ValueError):
            self.api("delete",team=key,confirm=True,version=model["version"])
        model["people"][1]["role"]="Engineer"
        with self.assertRaises(ValueError):
            self.api("edit",team=key,**model)
        self.assertEqual(self.api("manage",team=key)["name"],"Renamed")

    def test_labels_and_saved_reopen(self):
        self.assertEqual(host.session_labels("/work/studio","PlatformTeam",
            ["Product Owner","QAExpert","QA","QA 2","Developer"]),
            ["Studio-Platform-PO","Studio-Platform-QA","Studio-Platform-QA-2",
             "Studio-Platform-QA-2-2","Studio-Platform-Developer"])
        with patch.object(host,"launch"),patch.object(host.time,"time",return_value=1):
            worker.handle(self.cfg,self.job)
        team=self.cfg["teams"][self.job["team"]]
        ids=[b["session"] for b in team.values()]
        history=self.root/".claude/projects/demo"
        history.mkdir(parents=True)
        (history/(ids[1]+".jsonl")).touch()
        live=[dict(sessionId=ids[0],name=team["PO"]["peer"],state="busy")]
        with patch.object(Path,"home",return_value=self.root),patch.object(worker.Claude,"discover",return_value=live),patch.object(host,"launch") as launch:
            worker.handle(self.cfg,dict(self.job,operation="team_reopen"))
            worker.handle(self.cfg,dict(self.job,operation="team_reopen"))
            self.assertEqual([call.args[0]["session"] for call in launch.call_args_list],ids[1:])
            self.assertTrue(team["Member 1"]["resume"])
            self.assertFalse(team["Member 2"]["resume"])

    def test_shell_emits_both_titles(self):
        import subprocess
        bot=dict(cli="/usr/bin/true",cwd=str(self.root),session="sample",peer="private-id")
        with patch.object(host.sys,"platform","darwin"),patch.object(host,"terminal_tab"):
            host.launch(bot,self.root,title="Studio-Platform-PO")
        output=subprocess.check_output([str(self.root/"sample.command")])
        self.assertEqual(output,b"\x1b]1;Studio-Platform-PO\x07\x1b]2;Studio-Platform-PO\x07")

    def test_question_does_not_modify_team(self):
        previous=dict(name="Connectors",roles=["Product Owner","Developer","Developer","QA"])
        result=dict(action="revise",reply="Two developers can build adapters in parallel.",name="Other",roles=["QA"])
        with patch.object(design,"HTTPConnection") as http:
            client=http.return_value
            client.getresponse.return_value.read.return_value=json.dumps(dict(response=json.dumps(result)))
            job=self.api("suggest",mission="Build integrations",previous=previous,message="why doo you need 2 devs")
            self.server.team_draft[1].result()
            response=self.api("draft",**job)
            self.assertFalse(response["changed"])
            self.assertEqual(response["reply"],result["reply"])
            self.assertEqual(response["roles"],previous["roles"])
            self.assertEqual(response["name"],previous["name"])
            request=json.loads(client.request.call_args.args[2])
            self.assertEqual(json.loads(request["prompt"])["mission"],"Build integrations")
            self.assertNotIn("roles",request["format"]["properties"])
        self.assertFalse(design.designs(self.root))

    def test_change_and_answer_failure(self):
        previous=dict(name="Connectors",roles=["Product Owner","Developer","Developer","QA"])
        change=dict(action="revise",name="Connectors",roles=["Developer","QA"],reply="Kept one developer and QA.")
        with patch.object(design,"HTTPConnection") as http:
            client=http.return_value
            client.getresponse.return_value.read.return_value=json.dumps(dict(response=json.dumps(change)))
            response=design.propose("Connectors",previous,"Can you remove one developer?")
            self.assertTrue(response["changed"])
            self.assertEqual(response["roles"],["Product Owner","Developer","QA"])
            client.request.side_effect=OSError()
            result=design.propose("Connectors",previous,"Why two developers?")
            self.assertFalse(result["changed"])
            self.assertEqual(result["roles"],previous["roles"])
            self.assertIn("unchanged",result["reply"])
