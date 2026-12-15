import sys, unittest, tempfile, json, hashlib
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import blockers, alignment, readiness_loop, sprint_readiness, planning_session
import test_planning_session as fixture


class Resolver(unittest.TestCase):
    def setUp(self):
        f=fixture.Sessions()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f=f
        self.b=b=f.board
        self.ctx=ctx=sprint_readiness.context(b,[],{})
        b['definitions']=dict(answer=dict(stories={}),signature=alignment.digest(alignment.snapshot(f.port,b)))
        b['pursuit']=dict(replies={'A':dict(basis='Net: 2 h',at='now')},round=1,stage='waiting')
        sprint_readiness.save(b,ctx,dict(readiness=dict(capacity=dict(status='pass',evidence='verified',
            hours={'A':dict(gross=4,support=1,other=1,leave=0,holidays=0)}))))

    def start(self):
        f=self.f
        planning_session.change(f.handler,f.state,f.team,f.runs,dict(action='resolve_blockers',version=0),f.brief)

    def test_explicit_advice_does_not_request_approval(self):
        advice=dict(blocked_outcome='No mandatory outcome is blocked. Extra support is optional.')
        required=[dict(blocked_outcome='No outcome is blocked unless the date changes'),
                  dict(blocked_outcome='Release needs permission'),{},dict(advice,supersedes='prior')]
        q=dict(resolve={'id':'draft'},decisions=[advice]+required)
        planning_session.separate_advice(q)
        self.assertEqual(q['advice'],[advice])
        self.assertEqual(q['decisions'],required)

    def test_lane_must_match_current_owner_and_scope(self):
        row=dict(story='s',owner='A',sequence='first',dependency='review',coordinated=False)
        deps=dict(dependency_rows=[row])
        self.b['readiness_review']['checks']['dependencies']=deps
        self.assertFalse(blockers.programme_lane(self.b,self.f.port)[0]['coordinated'])
        row['owner']='B'
        self.assertFalse(blockers.programme_lane(self.b,self.f.port))
        row['owner']='A'
        self.b['stories'][0]['hours']=4
        self.assertFalse(blockers.programme_lane(self.b,self.f.port))

    def test_resume_target_change_keeps_current_version(self):
        self.start()
        f=self.f
        f.brief['planning']['resolve']['stage']='review'
        f.change('pause_planning')
        f.dispatch.service['agents']['t']['engineering'].setdefault('policy',{})['target_hours_per_session']=16
        f.change('resume_planning')
        self.assertEqual(f.brief['planning']['resolve'],dict(stage='checking',version=f.board['version']))

    def test_dispatch(self):
        f=self.f
        self.start()
        f.save()
        with patch.object(f.dispatch.pool,'submit') as submit:
            submit.return_value.done.return_value=True
            submit.return_value.result.return_value=dict(records=[])
            f.tick()
            f.tick()
        f.read()
        self.assertEqual(f.board['plan']['members']['A']['available'],2)
        self.assertEqual(f.board['holds'],['Permission. Owner: founder'])
        self.assertEqual(f.board['phase'],'review')
        self.assertIn('review',readiness_loop.job(f.board,'A')['po_questions'])
        f.tick()
        self.assertEqual(f.calls[-1]['blocker_review']['assignments'][0]['story'],'s')
        self.assertEqual(f.board['sprint_backlog']['items'][0]['lead'],'A')

    def test_refuse_approved_or_changed(self):
        self.b['approvals']={'scope':'yes'}
        with self.assertRaises(ValueError):self.start()
        self.b.update(approvals={},version=3)
        with self.assertRaises(ValueError):self.start()

    def test_no_unverified_or_overloaded_change(self):
        for basis in ['Net: 1 h','Net: 2 h\nNet: 1 h','unknown']:
            self.b['pursuit']['replies']['A']['basis']=basis
            blockers.reconcile(self.b,self.ctx)
            self.assertEqual(self.b['plan']['members']['A']['available'],3)
        self.b['plan']['members']['A']['assigned']=3
        self.b['pursuit']['replies']['A']['basis']='Net: 2 h'
        blockers.reconcile(self.b,self.ctx)
        self.assertEqual(self.b['plan']['members']['A']['available'],3)

    def test_changed_file_and_wrong_board_excluded(self):
        root=self.f.dir
        p=root/'sample.md'
        p.write_text('proof')
        record=dict(line=None,path=str(p),sha256=hashlib.sha256(b'proof').hexdigest(),board='b',finding='Validated')
        (root/'readiness_sources.json').write_text(json.dumps({'t':{'records':[record]}}))
        self.assertEqual(len(blockers.collect(root,'t','b',root)['records']),1)
        self.assertEqual(blockers.collect(root,'t','other',root)['records'],[])
        p.write_text('changed')
        self.assertEqual(blockers.collect(root,'t','b',root)['records'],[])

    def test_review_only_for_current_owner(self):
        b=self.b
        b['readiness_review']['checks']['dependencies']=dict(dependency_rows=[dict(story='s',owner='Other',coordinated=True)])
        blockers.dashboard(b,dict(resolve={'stage':'review'},state='blocked'),self.f.port)
        self.assertFalse(b['resolution_report']['rows'][0]['coordinated'])
        ctx=dict(ceremonies=[['sprint-planning','2099-01-04','']])
        self.assertEqual(blockers.schedule_check(b,ctx)['after_work_starts'],['sprint-planning'])

    def test_ci_digest_and_case(self):
        import io,zipfile
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as out:
            out.writestr('junit.xml','<testsuite><testcase classname="abc" name="case"/><testcase classname="abc" name="other"><skipped/></testcase></testsuite>')
        blob=buf.getvalue()
        meta=dict(workflow_run=dict(id=7,head_sha='a'*40),expired=False,digest='sha256:'+hashlib.sha256(blob).hexdigest())
        cfg=dict(story='s',sha='a'*40,suite='abc',case='case')
        result=blockers.junit_result(blob,meta,cfg)
        self.assertEqual((result['total'],result['passed'],result['case_passed']),(2,1,True))
        for name in ('other','missing'):
            self.assertFalse(blockers.junit_result(blob,meta,dict(cfg,case=name))['case_passed'])
        with self.assertRaises(ValueError):blockers.junit_result(blob,meta,dict(cfg,sha='b'*40))
        with self.assertRaises(ValueError):blockers.junit_result(blob+b' ',meta,cfg)

    def test_collection_does_not_display_a_false_zero(self):
        b=self.b
        b.update(readiness=dict(checks=[],passed=False),follow_up=dict(busy=True))
        q=dict(id='session',resolve={'stage':'review'},state='running')
        blockers.dashboard(b,q,self.f.port)
        self.assertTrue(b['readiness']['updating'])
        self.assertNotIn('previous_checks',b['readiness'])
        b['last_resolution_check']=dict(version=q['id'],scope=alignment.digest(alignment.snapshot(self.f.port,b)),checks=[{'status':'pass'}])
        blockers.dashboard(b,q,self.f.port)
        self.assertEqual(b['readiness']['previous_checks'],[{'status':'pass'}])

    def test_expired_record_not_in_followup(self):
        packet={}
        record={'expires':'2000-01-01T00:00:00Z','finding':'outdated'}
        blockers.guide(packet,dict(resolve=dict(evidence=dict(records=[record]))),'readiness')
        self.assertEqual(packet['blocker_review']['evidence']['records'],[])


class AutomaticReview(unittest.TestCase):
    change=fixture.Sessions.change
    submit=fixture.Sessions.submit
    # Use only the shared fixture here.
    def setUp(self):
        fixture.Sessions.setUp(self)
        self.brief['planning']=dict(state='blocked',message='Waiting for evidence or team access',
            id='watch',observed={},revision=1,turns=0,log=[],resolve=dict(stage='review'))
        self.q=self.brief['planning']
        blockers.arm(self.brief,self.board,0)

    def review(self,now):
        return blockers.revisit(self.dispatch,self.state,self.team,{},self.dir,self.dir,self.runs,now,'2099-01-02')

    def test_independent_owner_check_during_decision(self):
        question=dict(decision='Which pricing option?',recommendation='Annual')
        self.q.pop('watch')
        self.q.update(state='decision',decisions=[question],concerns=[dict(check='setup',owners=['PO','A'],label='Access')])
        self.board.update(pursuit=dict(stage='waiting',round=1,replies={'A':dict(basis='Prior')}),
            readiness_review=dict(checks=dict(setup=dict(follow_up=dict(owner='A')))))
        blockers.arm(self.brief,self.board,0)
        self.assertIn('watch',self.q)
        self.review(10)
        self.assertIn('watch',self.q)
        blockers.clarify(self.brief,self.board,self.dispatch.service['agents']['t'],'setup')
        self.assertEqual(self.board['pursuit']['owners'],['A'])
        self.assertIn('read-only',self.board['pursuit']['questions']['A']['setup'])
        self.assertEqual(self.q['pending_founder'],[question])
        self.assertNotIn('watch',self.q)

    def test_decisions_alone_never_trigger_team_polling(self):
        self.q.pop('watch')
        self.q.update(state='decision',concerns=[dict(check='goals')])
        blockers.arm(self.brief,self.board,0)
        self.assertNotIn('watch',self.q)

    def test_watch(self):
        from concurrent.futures import Future
        with patch.object(self.dispatch.pool,'submit') as submit:
            future=Future()
            submit.return_value=future
            self.review(3599)
            submit.assert_not_called()
            self.review(3600)
            self.review(3601)
            submit.assert_called_once()
            future.set_result({'records':[]})
            self.review(3602)
            self.assertEqual(self.q['state'],'blocked')
            changed=Future()
            changed.set_result({'records':[dict(source='note',finding='verified')]})
            submit.return_value=changed
            self.review(7300)
            self.review(7301)
            self.assertEqual(self.q['state'],'running')
            self.assertEqual(self.q['automatic'],1)
            self.assertIs(self.dispatch.preflight[self.q['id']],changed)
            self.assertNotIn('watch',self.q)

    def test_new_complete_board_goes_to_po_once(self):
        with patch.object(blockers,'programme_lane',return_value=[dict(owner='A')]):
            self.assertTrue(blockers.revisit(self.dispatch,self.state,self.team,{},self.dir,self.dir,self.runs,1,'2099-01-02',self.port))
        self.assertTrue(self.q['board_sent'])
        self.assertEqual(self.q['state'],'running')
        self.assertIn('dependencies',self.board['definition_followup']['po_actions'])
        self.assertNotIn('watch',self.q)

    def test_stop(self):
        self.change('end_planning')
        self.assertNotIn('watch',self.q)
        self.assertFalse(self.review(4000))

    def test_approval_stops(self):
        self.board['approvals']={'scope':True}
        self.assertTrue(self.review(4000))
        self.assertNotIn('watch',self.q)

    def test_limit(self):
        self.q.pop('watch')
        self.q['automatic']=3
        blockers.arm(self.brief,self.board,0)
        self.assertNotIn('watch',self.q)

    def test_ignore_timestamp_and_check_order(self):
        r=dict(story='s',repo='demo/repo',head='aaa',merged=False,number=1,state='open',base='main',checks=[{'name':'a'},{'name':'b'}])
        before=blockers.signals(dict(pulls=[r]),self.board)
        r['checked']='later'
        r['checks'].reverse()
        self.assertEqual(before,blockers.signals(dict(pulls=[r]),self.board))
        r['merged']=True
        self.assertNotEqual(before,blockers.signals(dict(pulls=[r]),self.board))

    def test_prior_handoff_survives_unrelated_reply(self):
        reply=dict(at='first',basis='I accept ownership.',vote=4)
        self.board['pursuit']=dict(replies={'A':reply})
        blockers.remember(self.q,self.board,'A')
        reply.update(at='second',basis='Waiting for access.')
        blockers.remember(self.q,self.board,'A')
        self.assertEqual(self.q['owner_notes']['A'],[dict(at='first',text='I accept ownership.')])

    def test_new_reference_requests_only_po(self):
        from concurrent.futures import Future
        self.q['resolve'].update(assignments=[dict(story='s')],evidence={})
        future=Future()
        future.set_result(dict(records=[dict(source='log',finding='owner confirmed')]))
        self.dispatch.preflight['watch-watch']=future
        self.assertTrue(self.review(4000))
        self.assertEqual(self.q['state'],'running')
        self.assertIn('definition_request',self.board)
        self.assertNotIn('pursuit',self.board)
