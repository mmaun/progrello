"""Offline tests, including the local relay contract. No live messages."""
from concurrent.futures import Future
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kanban as kb
import sprints
import authority
import initiatives
import pi_planning as pi


class Immediate:
    def submit(self, fn, *args):
        f = Future()
        try:
            f.set_result(fn(*args))
        except Exception as error:
            f.set_exception(error)
        return f


class Continuous(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.team = dict(id='studio', name='Studio', active_epics=['e'], named=[dict(name='PO',role='Product Owner'),
                                                          dict(name='Taylor',role='Developer')])
        self.portfolio = dict(teams=[self.team,dict(self.team,id='second')], stories=[
            dict(id=n,title='Story '+n,ready=True,epic='e',feature='main',acceptance=['One','Two']) for n in ('one','two')])
        self.cfg = dict(po_terminal=dict(socket='test'),engineering=dict(members={'Taylor':dict(socket='test')}))
        self.server = SimpleNamespace(scheduler_enabled=True, dispatcher=SimpleNamespace(
            pool=Immediate(),service=dict(agents={'studio':self.cfg})))
        self.ids = dict(PO='12345678',Taylor='87654321')
        self.team['named'].append(dict(name='River',role='QA engineer'))
        self.ids['River']='77777777'
        self.cfg['engineering']['members']['River']=dict(socket='test')
        self.sent = []
        self.accept = True
        self.instruction = 'Prepare an isolated test fixture'
        self.policy('conditional')
        fake = patch.object(kb.transport,'request',side_effect=self.rpc)
        fake.start()
        self.addCleanup(fake.stop)

    def policy(self, level):
        store = authority.load(self.data)
        store['teams']['studio'] = dict(rules=dict(authority.DEFAULT,implement=level),paused=False)
        pi.save_json(self.data,authority.FILE,store)

    def rpc(self, target, msg):
        if msg.get('operation')=='ping':
            return dict(live_terminal=True,relay_version=9,local_work=True)
        if msg.get('operation')=='identities':
            return {k:dict(verified=True,reference=v) for k,v in self.ids.items()}
        job=msg['params']['message']['parts'][0]['data']
        payload=job['payload']
        self.assertFalse(payload['release'])
        self.assertEqual(job['bound_id'],self.ids[job['member']])
        sid=payload['stories'][0]['id']
        self.sent.append((job['member'],sid))
        if job['kind']=='local_work':
            kb.transport.verify_work(job,{'sessionId':job['bound_id']+'-demo'},None)
            result=dict(story=sid,summary='Local fixture',tests='Two pass',outcome='review',
                        evidence='Fixture covers both requirements',work_files=['test.py'])
        elif job['member']=='River':
            self.assertTrue(payload['read_only'])
            result=dict(id=sid,passed=True,answer='QA verified the supplied evidence')
        elif 'report' in payload:
            result=dict(id=sid,accepted=self.accept,criteria_met=True,evidence='Reviewed both checks',reason='Missing evidence')
        else:
            result=dict(id=sid,owner='Taylor',ready=True,prerequisites='No prerequisites',instruction=self.instruction)
        return dict(jsonrpc='2.0',id=msg['id'],result=dict(id=kb.transport.task_key('studio',job['member'],msg['id']),
                status=dict(state='completed'),artifacts=[dict(parts=[dict(data=result)])]))

    def call(self,action='view',**params):
        return kb.api(self.server,self.data,self.portfolio,dict({'team':'studio','action':action},**params))

    def change(self,action,key='one',**fields):
        return self.call(action,id=key,version=self.call()['version'],**fields)

    def move(self,automatic=True,release=False):
        moved=None
        for source in ('one','two'):
            preview=self.call('preview',kind='story',source=source)
            if preview['stories']:
                moved=self.call('move',kind='story',source=source,version=preview['version'],
                                digest=preview['digest'],automatic=automatic,track_release=release)
        if not moved:raise ValueError('No available stories')
        return moved

    def test_only_one_story_can_be_sent(self):
        for kind in ('feature','epic','enabler'):
            with self.assertRaises(ValueError):self.call('preview',kind=kind,source='main')
            with self.assertRaises(ValueError):self.call('move',kind=kind,source='main',version=0,digest='')
        self.assertFalse(self.call()['items'])

    def tick(self,n=1):
        for _ in range(n):
            kb.tick(self.server,self.data,self.portfolio)
        return self.call()['items']

    def test_complete_then_next(self):
        self.move()
        self.assertEqual(self.tick(3)[0]['status'],kb.QA)
        self.assertEqual(self.sent,[('Taylor','one'),('River','one')])
        self.assertEqual(self.tick()[0]['status'],kb.REVIEW)
        self.assertEqual(self.tick()[0]['status'],kb.DONE)
        self.assertEqual(self.sent,[('Taylor','one'),('River','one'),('PO','one')])
        self.assertEqual([c['status'] for c in self.tick(5)],[kb.DONE,kb.DONE])
        self.assertEqual(self.sent,[('Taylor','one'),('River','one'),('PO','one'),('Taylor','two'),('River','two'),('PO','two')])
        self.assertEqual(self.call(team='second')['items'],[])
        self.assertEqual(sprints.load(self.data)['boards'],[])

    def test_unconfirmed_or_held(self):
        self.move()
        self.policy('deny')
        self.tick(2)
        self.assertFalse(self.sent)
        self.policy('ask')
        self.assertTrue(self.tick(3)[0]['permission'])
        self.assertFalse(self.sent)
        self.change('permit',confirm=True)
        self.policy('deny')
        self.tick()
        self.assertFalse(self.sent)

    def test_changed_session_and_refused_acceptance(self):
        self.move()
        self.tick()
        self.ids['Taylor']='55555555'
        self.accept=False
        self.tick(4)
        self.assertTrue(self.call()['paused'])
        self.assertEqual(self.call()['items'][1]['status'],kb.READY)
        self.change('resume')
        r=self.tick(10)
        self.assertNotIn(('Taylor','one'),self.sent)
        self.assertEqual([c['status'] for c in r],[kb.BLOCKED,kb.BLOCKED])

    def test_no_external_instruction(self):
        self.instruction='Push the new change'
        b=self.move()
        with self.assertRaises(ValueError):
            kb.receive(b,b['items'][0],dict(phase='Check',candidates=['Taylor']),
                       dict(id='one',ready=True,owner='Taylor',instruction=self.instruction),{})
        self.assertFalse(self.sent)

    def test_interrupted_no_replay(self):
        self.move()
        self.tick(2)
        self.server.kanban_jobs={}
        self.assertEqual(self.tick()[0]['status'],kb.BLOCKED)
        self.assertEqual(self.sent.count(('Taylor','one')),1)

    def test_manual_limits(self):
        b=self.move(False)
        self.call('pause',version=b['version'])
        with self.assertRaises(ValueError):self.change('pick',owner='Taylor')
        self.change('resume')
        self.change('pick',owner='Taylor')
        with self.assertRaises(ValueError):self.change('pick','two',owner='Taylor')
        self.change('submit',note='Offline fixture')
        with self.assertRaises(ValueError):self.change('accept',note='Too early')
        self.change('qa_pass',note='Independent QA passed',confirm=True)
        with self.assertRaises(ValueError):self.change('pick','two',owner='Taylor')
        with self.assertRaises(ValueError):self.change('accept',note='')
        self.change('accept',note='Reviewed against criteria')
        self.change('pick','two',owner='Taylor')
        self.tick(3)
        self.assertFalse(self.sent)
        with self.assertRaises(ValueError):self.call('pause',version=b['version'])

    def test_reservations_and_return(self):
        pi.save_json(self.data,sprints.FILE,dict(boards=[dict(stories=[dict(id='two',status='In review')])]))
        self.assertEqual(len(self.move()['items']),1)
        self.assertEqual(initiatives.allocated(sprints.load(self.data)),{'one','two'})
        with self.assertRaises(ValueError):self.move()
        self.change('return')
        self.assertEqual(initiatives.allocated(sprints.load(self.data)),{'two'})

    def test_story_criteria_and_reordering(self):
        self.portfolio['stories'][0]['acceptance']=[]
        self.assertFalse(self.call('preview',kind='story',source='one')['stories'])
        self.portfolio['stories'][0]['acceptance']=['Original']
        self.move(False)
        state=sprints.load(self.data)
        state['kanban']['studio']['items'][0]['acceptance']=''
        pi.save_json(self.data,sprints.FILE,state)
        with self.assertRaises(ValueError):self.change('pick',owner='Taylor')
        self.change('criteria',note='Pass both checks')
        self.assertEqual(self.change('first','two')['items'][0]['id'],'two')
        self.change('block','two',note='Review dependency')
        self.change('resume_card','two',note='Cleared by PO')
        self.assertEqual(self.tick()[0]['status'],kb.READY)

    def test_accepted_initiative_only_own_team(self):
        source=dict(id='new',team='studio',stage='Needs refinement',epics=[dict(id='ep',features=[
            dict(id='feature',title='Scope',stories=[dict(id='a',title='First',story='As a user',ready=True,acceptance='OK')])])])
        pi.save_json(self.data,sprints.FILE,dict(boards=[],initiatives=[source]))
        with self.assertRaises(ValueError):self.call('preview',team='second',source='a',kind='story')
        r=self.call('preview',source='a',kind='story')
        self.call('move',kind='story',source='a',version=0,digest=r['digest'])
        with self.assertRaises(ValueError):initiatives.select(sprints.load(self.data),'studio',['a'])


    def test_draft_is_reserved(self):
        pi.save_json(self.data,sprints.FILE,dict(boards=[],briefs=[dict(id='draft',draft=dict(stories=[dict(existing_id='one')]))]))
        self.assertEqual([r['id'] for r in self.move()['items']],['two'])

    def test_grant_applies_to_one_card(self):
        self.policy('ask')
        self.move()
        self.tick(2)
        self.change('permit',confirm=True)
        first,second=self.tick(7)
        self.assertEqual(first['status'],kb.DONE)
        self.assertTrue(second['permission'])
        self.assertNotIn(('Taylor','two'),self.sent)

    def test_negative_guardrails_and_mixed_commands(self):
        self.instruction='Prepare a local draft. No code changes, external actions, spending, pushes, merges or deployments.'
        self.assertEqual(kb.local_instruction(self.instruction),self.instruction)
        self.move()
        self.assertNotIn('Push',self.tick(2)[0]['assignment']['instruction'])
        self.assertEqual(self.sent,[('Taylor','one')])
        for unsafe in ['No pushes unless ready', 'No spending. Deploy later.', 'No merges or pushes, then push.',
                       'No pushes. Merge into main', 'Do not spend. Push to branch', 'No pushes.']:
            with self.assertRaises(ValueError):
                kb.local_instruction(unsafe)

    def test_wait_for_done_and_recheck_once(self):
        b=self.move()
        a,c=b['items']
        kb.receive(b,c,dict(phase='Check'),dict(id='two',ready=False,reason='Need review',
                   wait_for=['one'],next_step='PO to review'),{})
        self.assertEqual(list(kb.recover(b)),[])
        a['status']=kb.DONE
        self.assertEqual(list(kb.recover(b)),['two'])
        self.assertEqual(list(kb.recover(b)),[])
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'ask','')[1],'Assign')
        self.assertNotIn('assignment',c)

    def test_no_auto_retry_for_unknown_or_user_hold(self):
        b=self.move()
        a,c=b['items']
        with self.assertRaises(ValueError):
            kb.wait_for(b,c,dict(wait_for=['elsewhere']))
        c['status']=kb.BLOCKED
        a['status']=kb.DONE
        self.assertFalse(list(kb.recover(b)))

    def test_list_of_conditions(self):
        b=self.move()
        c=b['items'][0]
        kb.receive(b,c,dict(phase='Check',candidates=['Taylor']),
                   dict(id='one',owner='Taylor',ready=True,prerequisites=['Offline only','Draft'],
                        instruction='Prepare local notes.'),{})
        self.assertEqual(c['assignment']['prerequisites'],'Offline only\nDraft')

    def test_route_hold(self):
        self.move()
        store=authority.load(self.data)
        store['teams']['studio']['rules']['route']='deny'
        pi.save_json(self.data,authority.FILE,store)
        self.tick(2)
        self.assertFalse(self.sent)

    def test_board_defaults_are_scoped_and_subordinate(self):
        pi.save_json(self.data,authority.FILE,dict(teams={}))
        self.move()
        self.assertEqual(self.tick(3)[0]['status'],kb.READY)
        self.change('local_default',enabled=True,confirm=True)
        self.assertEqual(self.tick(4)[0]['status'],kb.DONE)
        self.assertEqual(self.call(team='second')['policy'],'ask')
        self.policy('deny')
        self.assertEqual(self.call()['policy'],'deny')
        with self.assertRaises(ValueError):
            self.change('local_default',enabled=True,confirm=True)

    def test_recheck_does_not_reassign(self):
        self.accept=False
        self.move()
        self.tick(10)
        self.assertEqual(self.call()['items'][0]['status'],kb.BLOCKED)
        self.change('reassess')
        self.tick(3)
        self.assertEqual(self.sent.count(('Taylor','one')),1)
        self.assertEqual(self.sent.count(('PO','one')),2)

    def test_completed_dependency_reopens_only_review(self):
        a,b=self.move()['items']
        board=dict(items=[a,b],version=1,paused=False)
        b.update(report=dict(summary='Preparation only'),assignment=dict(owner='Taylor'),owner='Taylor')
        kb.receive(board,b,dict(phase='Review'),dict(id='two',accepted=False,reason='Waiting',wait_for=['one']),{})
        a['status']=kb.DONE
        self.assertEqual(list(kb.recover(board)),['two'])
        self.assertEqual(kb.next_job(board,self.cfg,self.team,'ask','')[1],'Review')

    def test_pre_dispatch_busy_retries_no_duplicate(self):
        self.move()
        with patch.object(kb,'nomination',side_effect=ValueError('Terminal busy')):
            self.tick(2)
        self.assertFalse(self.call()['paused'])
        self.assertFalse(self.sent)
        with patch.object(kb.time,'time',return_value=self.call()['retry_at']+1):
            self.assertEqual(self.tick(6)[0]['status'],kb.DONE)
        self.assertEqual(self.sent.count(('Taylor','one')),1)

    def test_coordinated_review(self):
        self.move()
        self.change('block',note='Independent check')
        self.change('block','two',note='Hold')
        self.change('resolve')
        log=[]
        original=self.rpc
        def rpc(target,msg):
            if 'params' not in msg:
                return original(target,msg)
            job=msg['params']['message']['parts'][0]['data']
            self.assertTrue(job['payload']['read_only'])
            self.assertFalse(job['payload']['release'])
            log.append(job['member'])
            response=dict(id='one',answer='Review result',reviewed=True,next_step='Choose format',
                reviewer='Taylor' if len(log)==1 else None,
                decisions=[dict(question='Which format?',recommendation='Use plain text'),
                           dict(question='Push now?',recommendation='Push now')])
            key=kb.transport.task_key('studio',job['member'],msg['id'])
            return dict(jsonrpc='2.0',id=msg['id'],result=dict(id=key,status=dict(state='completed'),
                        artifacts=[dict(parts=[dict(data=response)])]))
        with patch.object(kb.transport,'request',side_effect=rpc):
            c=self.tick(5)[0]
            self.assertEqual(log,['PO','Taylor','PO'])
            self.assertEqual(c['status'],kb.BLOCKED)
            self.assertEqual(len(c['choices']),1)
            decision=c['choices'][0]['id']
            self.change('decide',decision=decision,outcome='approved',confirm=True)
            c=self.tick(3)[0]
            self.assertEqual(c['status'],kb.BLOCKED)
            self.assertNotIn('permit',c)
            with self.assertRaises(ValueError):
                self.change('decide',decision=decision,outcome='approved',confirm=True)
            self.change('discuss',note='Explain this choice')
            self.assertEqual(self.tick(3)[0]['chat'][-1]['text'],'Review result')

    def test_self_review_forbidden(self):
        b=self.move()
        c=b['items'][0]
        c['owner']='Taylor'
        with self.assertRaises(ValueError):
            kb.support_reply(b,c,dict(phase='Resolve',candidates=['Taylor']),
                             dict(answer='ok',reviewer='Taylor'),dict(po='aaa',reviewer='bbb'))

    def test_artifacts_are_scoped(self):
        import json
        self.data=self.data.resolve()
        root=self.data/'.progrello-teams'/'profile'/'receipts'/('live-'+'1'*64)
        work=root/'work'
        work.mkdir(parents=True)
        (work/'note.md').write_text('<script>text only</script>')
        (work/'other.md').symlink_to(work/'note.md')
        (root/'assignment.json').write_text(json.dumps(dict(kind='local_work',board='board',team='studio',
                 member='Taylor',bound_id='123',payload=dict(stories=[dict(id='one')]))))
        b=dict(team='studio',id='board')
        c=dict(id='one',owner='Taylor',pins=dict(owner='123'),report=dict(workspace=str(work),
               files=['note.md','other.md','../note.md']))
        with patch.object(Path,'home',return_value=self.data):
            self.assertEqual(kb.artifact(b,c,'note.md'),'<script>text only</script>')
            for name in ['other.md','../note.md','private.md']:
                with self.assertRaises(ValueError):kb.artifact(b,c,name)
            with self.assertRaises(ValueError):kb.artifact(dict(b,team='other'),c,'note.md')

    def test_chat_tracks_story_revision(self):
        self.move()
        self.change('block',note='hold')
        old=self.call()
        self.change('block','two',note='other hold')
        message=dict(version=old['version'],revision=old['items'][0]['revision'],id='one',note='Status?')
        self.call('discuss',**message)
        with self.assertRaises(ValueError):self.call('discuss',**message)

    def test_busy_nominee_does_not_repeat_po_request(self):
        with patch.object(kb.transport,'request',return_value={'Taylor':dict(verified=False,status='Terminal busy',reference='12345678')}):
            self.assertEqual(kb.nomination({},'studio','Taylor'),'12345678')
        with patch.object(kb.transport,'request',return_value={'Taylor':dict(verified=False,status='Mismatch',reference='12345678')}):
            with self.assertRaises(ValueError):kb.nomination({},'studio','Taylor')

    def test_long_review_preserved(self):
        b=self.move()
        c=b['items'][0]
        c.update(reviewer='Casey',coord='Peer')
        kb.support_reply(b,c,dict(phase='Peer'),dict(reviewed=True,answer='Review.'*800),dict(po='123'))
        self.assertEqual(c['coord'],'Summary')
        self.assertEqual(c['chat'][0]['text'],'Review.'*800)

    def test_individual_decisions_during_delivery(self):
        self.move()
        self.change('block',note='Pending')
        self.change('block','two',note='Hold')
        state=sprints.load(self.data)
        card=state['kanban']['studio']['items'][0]
        card['choices']=[dict(id=n,token=card['token'],state='open',question='Question '+n,
                              recommendation='Option '+n) for n in ('a','b','c','d')]
        pi.save_json(self.data,sprints.FILE,state)
        choices=self.call()['items'][0]['choices']
        def answer(i,outcome):
            d=choices[i]
            return self.call('decide',id='one',decision=d['id'],choice_revision=d['revision'],
                             outcome=outcome,confirm=True)['items'][0]
        messages=[]
        def rpc(target,msg):
            if 'params' not in msg:return self.rpc(target,msg)
            job=msg['params']['message']['parts'][0]['data']
            payload=job['payload']
            self.assertTrue(payload['read_only'])
            self.assertFalse(payload['release'])
            self.assertFalse(payload['conversation'])
            self.assertEqual(len(payload['decisions']),1)
            messages.append(payload['decisions'][0]['id'])
            key=kb.transport.task_key('studio',job['member'],msg['id'])
            return dict(jsonrpc='2.0',id=msg['id'],result=dict(id=key,status=dict(state='completed'),
                        artifacts=[dict(parts=[dict(data=dict(id='one',answer='Recorded'))])]))
        with patch.object(kb.transport,'request',side_effect=rpc):
            c=answer(2,'approved')
            self.assertEqual([d['state'] for d in c['choices']],['open','open','approved','open'])
            self.tick()
            answer(0,'declined')
            with self.assertRaises(ValueError):answer(2,'approved')
            c=self.tick(4)[0]
            self.assertEqual(messages,['c','a'])
            self.assertEqual([d['state'] for d in c['choices']],['declined','open','approved','open'])
            self.assertEqual(c['choices'][0]['delivery'],'replied')
            self.assertFalse(c['pending'])
            self.assertEqual(c['status'],kb.BLOCKED)

    def revision_fixture(self):
        self.accept=False
        self.move()
        self.tick(10)
        state=sprints.load(self.data)
        b=state['kanban']['studio']
        c=b['items'][0]
        c.update(peer_reviewed=True,reviewer='Casey',review_pin='33333333',
                 choices=[dict(id='a',question='Security baseline?',recommendation='Use baseline',state='open',token=c['token'])])
        pi.save_json(self.data,sprints.FILE,state)
        return b,c

    def test_decision_revision_review_and_final_acceptance(self):
        self.revision_fixture()
        self.policy('ask')
        self.team['named'].append(dict(name='Casey',role='Reviewer'))
        self.ids['Casey']='33333333'
        self.cfg['engineering']['members']['Casey']=dict(socket='test')
        log=[]
        def rpc(target,msg):
            if 'params' not in msg:return self.rpc(target,msg)
            job=msg['params']['message']['parts'][0]['data']
            payload=job['payload']
            self.assertIs(payload['release'],False)
            log.append(job['member'])
            if job['kind']=='local_work':
                self.assertTrue(payload['local_only'])
                self.assertIn('revision_context',payload)
                return self.rpc(target,msg)
            result=dict(id='one',answer='Confirmed',reviewed=True)
            if 'revision_context' in payload:
                if len(log)==2:
                    self.assertEqual(payload['revision_context']['decisions'][0]['state'],'approved')
                    result.update(action='revise',instruction='Revise the draft',prerequisites='Local draft only')
                else:
                    result.update(action='final',criteria_met=True)
            key=kb.transport.task_key('studio',job['member'],msg['id'])
            return dict(jsonrpc='2.0',id=msg['id'],result=dict(id=key,status=dict(state='completed'),
                        artifacts=[dict(parts=[dict(data=result)])]))
        with patch.object(kb.transport,'request',side_effect=rpc):
            self.change('decide',decision='a',outcome='approved',confirm=True)
            c=self.tick(5)[0]
            self.assertTrue(c['permission'])
            self.assertEqual(log,['PO','PO'])
            with self.assertRaises(ValueError):self.change('final_accept',confirm=True)
            self.change('permit',confirm=True)
            c=self.tick(7)[0]
            self.assertEqual(log,['PO','PO','Taylor','Casey','PO'])
            self.assertTrue(c.get('final_review'))
            self.assertEqual(c['status'],kb.REVIEW)
            self.change('final_accept',confirm=True)
            self.assertEqual(self.tick()[0]['status'],kb.DONE)

    def test_governance_decision_visible_and_no_final_without_review(self):
        b,c=self.revision_fixture()
        kb.support_reply(b,c,dict(phase='Correction'),dict(answer='Still needs review',action='final',
            criteria_met=True,risk_questions=['Who reviews grant and revoke risk?']),dict(po='12345678'))
        self.assertEqual(c['choices'][-1]['kind'],'governance')
        self.assertNotIn('final_review',c)
        self.assertEqual(c['note'],'Still needs review')
        with self.assertRaises(ValueError):
            kb.plan_correction(b,c,dict(action='revise',instruction='Push this change',answer='Request'))

    def test_no_repeat_or_inherited_one_time_permit(self):
        b,c=self.revision_fixture()
        c['permit']='old'
        proposal=dict(action='revise',instruction='Edit only the draft',answer='Refresh draft',
                      prerequisites='Draft available')
        kb.plan_correction(b,c,proposal)
        self.assertNotIn('permit',c)
        self.assertEqual(c['status'],kb.READY)
        c['status']=kb.BLOCKED
        kb.plan_correction(b,c,proposal)
        self.assertEqual(c['status'],kb.BLOCKED)
        self.assertEqual(len(c['revisions']),1)

    def test_user_hold_and_stale_final_evidence(self):
        b,c=self.revision_fixture()
        c.update(manual_hold=True)
        self.assertFalse(kb.can_correct(c))
        c.pop('manual_hold')
        c.update(choices=[],verified_revision=authority.digest(c['report']))
        kb.plan_correction(b,c,dict(action='final',criteria_met=True,answer='Review complete'))
        c['report']['summary']='New version'
        with self.assertRaises(ValueError):
            kb.change(self.data,self.team,self.cfg,b,c,dict(action='final_accept',confirm=True))

    def test_revision_does_not_wait_for_own_review(self):
        b,c=self.revision_fixture()
        c['status']=kb.REVIEW
        kb.plan_correction(b,c,dict(action='revise',instruction='Edit the document',
                                     answer='Add evidence',prerequisites='Existing draft'))
        self.assertEqual(c['status'],kb.READY)
        self.assertNotIn('retry_owner',c)

    def test_late_revision_receipt_is_collected_only_once(self):
        b,c=self.revision_fixture()
        c.update(revising=True,reviewer='Casey',review_pin='33333333',awaiting=dict(mid='a'*24,after=0,until=10**12))
        answer=dict(story='one',outcome='review',work_files=['revision.md'],summary='Revised',tests='Offline',evidence='Updated')
        with patch.object(kb,'late_revision',return_value=answer) as read:
            self.assertTrue(kb.collect_revision(b,c))
            self.assertFalse(kb.collect_revision(b,c))
            self.assertEqual(read.call_count,1)
            self.assertEqual(c['coord'],'Peer')
            self.assertEqual(c['status'],kb.QA)

    def draft_fixture(self):
        b,c=self.revision_fixture()
        self.policy('ask')
        self.team['named'].append(dict(name='Casey',role='Reviewer'))
        self.ids['Casey']='33333333'
        self.cfg['engineering']['members']['Casey']=dict(socket='test')
        c['report'].update(files=['plan.md'],draft='Draft 0',workspace='preview')
        c['waiting']={'other':'Other work'}
        pi.save_json(self.data,sprints.FILE,dict(sprints.load(self.data),kanban={'studio':b}))
        return b,c,kb.policy(self.data,b)[1]

    def test_concurrent_correction_is_preserved_without_stale_decisions(self):
        b,c,rev=self.draft_fixture()
        c.update(decision_queue=['a'])
        kb.support_reply(b,c,dict(phase='Correction',policy=rev),dict(answer='Update',
            action='revise',instruction='Correct the draft',decisions=[dict(question='Repeat?',recommendation='No')]),c['pins'])
        self.assertEqual(c['coord'],'Correction')
        self.assertEqual(len(c['choices']),1)
        self.assertEqual(c['proposed_correction']['instruction'],'Correct the draft')
        self.assertFalse(c['proposed_correction']['dispatched'])

    def test_final_scope_confirmation(self):
        b,c,rev=self.draft_fixture()
        c.update(waiting={},choices=[],peer_reviewed=True,verified_revision=kb.authority.digest(c['report']),
                 review_blockers=[],review_findings=[dict(priority='P2',title='Minor edit')],status=kb.BLOCKED)
        self.assertFalse(kb.draft_ready(c))
        c['backlog_followups']={'edit':dict(title='Minor edit')}
        self.assertTrue(kb.draft_ready(c))
        job=dict(phase='Correction',policy=rev,scope_check=kb.approval_key(b,c,rev))
        reply=dict(answer='Local only',document_is_deliverable=True,only_founder_approval_missing=True,unmet=['missing'])
        kb.support_reply(b,c,job,reply,c['pins'])
        self.assertFalse(c.get('final_review'))
        reply['unmet']=[]
        kb.support_reply(b,c,job,reply,c['pins'])
        self.assertEqual(c['status'],kb.REVIEW)
        self.assertFalse(kb.next_job(b,self.cfg,self.team,'ask',rev))
        def accept(confirm=True):
            kb.change(self.data,self.team,self.cfg,b,c,dict(action='final_accept',confirm=confirm))
        with self.assertRaises(ValueError):accept(False)
        c['review_blockers']=['P1']
        with self.assertRaises(ValueError):accept()
        c['review_blockers']=[]
        c['report']['draft']='Changed'
        with self.assertRaises(ValueError):accept()
        c['report']['draft']='Draft 0'
        accept()
        self.assertEqual(c['status'],kb.DONE)
        self.assertFalse(c['acceptance_record']['release'])

    def test_ambiguous_risk_table_cannot_skip_review(self):
        b,c,rev=self.draft_fixture()
        c['report']['draft']='| R1 | first |\n| R1 | repeated |'
        c.update(waiting={},choices=[],verified_revision=kb.authority.digest(c['report']))
        self.assertFalse(kb.draft_ready(c))

    def test_complete_review_requires_all_receipts(self):
        import json
        b,c,rev=self.draft_fixture()
        text='Intro\n'+'😃'*1810+'\n'+'x'*22000+'\nEnd'
        c['report'].update(draft=text,draft_name='plan.md')
        c.update(peer_reviewed=False,status=kb.QA,coord='Peer')
        combined=''
        for i,chunk in enumerate(kb.review_sections(text),1):
            job=dict(phase='Peer',policy=rev)
            kb.section_job(c,job)
            payload=dict(team='studio',board=b['id'],stories=[c],read_only=True,release=False,workflow='Kanban')
            kb.section_payload(c,job,payload)
            self.assertLessEqual(len(json.dumps(payload)),32000)
            self.assertEqual(chunk,payload['documents']['plan.md'])
            combined+=chunk
            r=dict(reviewed=True,answer='Checked part',findings=[dict(priority='P1',title='Missing detail')] if i==1 else [])
            with self.assertRaises(ValueError):kb.section_reply(b,c,job,r,r['answer'])
            r['receipt']=job['section']['receipt']
            kb.support_reply(b,c,job,r,c['pins'])
            if i<job['section']['total']:
                self.assertEqual(c['coord'],'Peer')
                self.assertFalse(c['peer_reviewed'])
                with self.assertRaises(ValueError):kb.section_reply(b,c,job,r,r['answer'])
        self.assertEqual(combined,text)
        self.assertTrue(c['document_review']['complete'])
        self.assertEqual(c['review_blockers'],['P1 Missing detail'])
        self.assertEqual(c['coord'],'Correction')
        self.assertFalse(c.get('final_review'))

    def test_changed_document_rejects_stale_confirmation(self):
        b,c,rev=self.draft_fixture()
        c['report'].update(draft='abc'*10000,draft_name='plan.md')
        job=dict(phase='Peer',policy=rev)
        kb.section_job(c,job)
        c['report']['draft']+='changed'
        with self.assertRaises(ValueError):
            kb.section_reply(b,c,job,dict(receipt=job['section']['receipt'],reviewed=True,findings=[]),'Read')
        self.assertFalse(c['document_review']['parts'])

    def test_risk_choices_are_separate_and_revision_bound(self):
        b,c,rev=self.draft_fixture()
        c['report']['draft']='| R1 | Example |\n| **R2** | Other |'
        c['verified_revision']=kb.authority.digest(c['report'])
        job=dict(risk_scope=kb.risk_scope(c))
        r=dict(answer='Checked',routing={'a':'team'},risks=[
            dict(ref='R1',risk='One issue',scope='Local draft only')])
        with self.assertRaises(ValueError):kb.prepare_risks(b,c,job,r)
        self.assertEqual(c['choices'][0]['state'],'open')
        r['risks'].append(dict(ref='R2',risk='Other issue',scope='Only offline'))
        kb.prepare_risks(b,c,job,r)
        a,one,two=c['choices']
        self.assertEqual(a['state'],'team follow-up')
        req=dict(action='decide',decision=one['id'],confirm=True,outcome='approved')
        kb.request_support(self.data,b,c,self.cfg,self.team,req)
        self.assertEqual(one['state'],'approved')
        self.assertEqual(two['state'],'open')
        self.assertNotIn('permit',c)
        c['report']['draft']+=' changed'
        with self.assertRaises(ValueError):
            kb.request_support(self.data,b,c,self.cfg,self.team,dict(req,decision=two['id']))

    def test_loop_with_independent_review_and_unchanged_decisions(self):
        self.draft_fixture()
        log=[]
        def rpc(target,msg):
            if 'params' not in msg:return self.rpc(target,msg)
            job=msg['params']['message']['parts'][0]['data']
            p=job['payload']
            self.assertTrue(p['read_only'])
            self.assertFalse(p['release'])
            self.assertEqual(job['kind'],'kanban_check')
            log.append(job['member'])
            result=dict(id='one',answer='Checked',reviewed=True)
            if job['member']=='Taylor':
                n=log.count('Taylor')
                self.assertEqual(p['documents']['plan.md'],'Draft '+str(n-1))
                result.update(edits=[dict(before=str(n-1),after=str(n))])
            elif job['member']=='Casey':
                self.assertEqual(p['documents']['plan.md'],'Draft '+str(log.count('Casey')))
            else:
                result.update(action='revise',instruction='Correct the heading')
            key=kb.transport.task_key('studio',job['member'],msg['id'])
            return dict(jsonrpc='2.0',id=msg['id'],result=dict(id=key,status=dict(state='completed'),
                        artifacts=[dict(parts=[dict(data=result)])]))
        with patch.object(kb.transport,'request',side_effect=rpc):
            self.change('auto_qa',name='plan.md',confirm=True)
            c=self.tick(12)[0]
            self.assertEqual(log,['Taylor','Casey','PO'],c['note'])
            self.assertEqual(c['status'],kb.BLOCKED)
            self.assertEqual(c['choices'][0]['state'],'open')
            self.assertEqual(c['wait_titles'],['Other work'])
            self.assertNotIn('draft_history',c)
            self.assertEqual(self.call('file',id='one',name='plan.md')['content'],'Draft 1')
            with self.assertRaises(ValueError):self.change('final_accept',confirm=True)

    def test_text_edit_guards_and_revocation(self):
        b,c,rev=self.draft_fixture()
        with self.assertRaises(ValueError):self.change('auto_qa',name='plan.md')
        with self.assertRaises(ValueError):self.change('auto_qa',name='code.py',confirm=True)
        kb.start_loop(b,c,rev,'plan.md')
        self.assertFalse(kb.valid_loop(b,c,'new-policy'))
        for edits in [[dict(before='missing',after='x')],[dict(before='Draft',after='a'),dict(before='raft',after='b')]]:
            with self.assertRaises(ValueError):
                kb.apply_edits(b,c,dict(policy=rev),dict(edits=edits),'Bad edits')
        self.assertEqual(c['report']['draft'],'Draft 0')
        c['acceptance']='New scope'
        self.assertFalse(kb.valid_loop(b,c,rev))
        self.policy('deny')
        with self.assertRaises(ValueError):self.change('auto_qa',name='plan.md',confirm=True)

    def test_reviewed_draft_never_falls_back_to_older_work_folder(self):
        b,c,rev=self.draft_fixture()
        kb.start_loop(b,c,rev,'plan.md')
        self.assertEqual(kb.public(b,self.team,self.cfg,self.data)['items'][0]['pending'],'EditQueued')
        kb.apply_edits(b,c,dict(policy=rev),dict(edits=[dict(before='Draft 0',after='Draft 1')]),'First')
        kb.plan_correction(b,c,dict(action='hold',answer='Decision required'),rev)
        self.assertNotIn('qa_loop',c)
        with self.assertRaises(ValueError):kb.change(self.data,self.team,self.cfg,b,c,dict(action='stop_qa'))
        kb.plan_correction(b,c,dict(action='revise',answer='Use latest draft'),rev)
        self.assertEqual(c['status'],kb.BLOCKED)
        self.assertIn('Continue through QA',c['next_step'])
        self.assertNotIn('permit',c)
        self.assertEqual(kb.artifact(b,c,'plan.md'),'Draft 1')

    def test_release_tracking_is_evidence_only_and_ordered(self):
        self.move(release=True)
        with self.assertRaises(ValueError):self.change('record_dev',note='Build 1',confirm=True)
        self.assertEqual(self.tick(3)[0]['status'],kb.QA)
        self.assertEqual(self.tick()[0]['status'],kb.REVIEW)
        c=self.tick(6)[0]
        self.assertTrue(c['accepted_at'])
        self.assertEqual(c['status'],kb.REVIEW)
        self.assertEqual(self.sent.count(('River','one')),1)
        self.assertEqual(self.sent.count(('PO','one')),1)
        previous=self.sent[:]
        for op in ['record_prod','finish','block']:
            with self.assertRaises(ValueError):self.change(op,note='Skip',confirm=True)
        for action,stage in [('record_dev',kb.DEV),('record_prod',kb.PROD),('finish',kb.DONE)]:
            with self.assertRaises(ValueError):self.change(action,note='',confirm=True)
            with self.assertRaises(ValueError):self.change(action,note='Build 1')
            self.change(action,note='Build 1',confirm=True)
            self.assertEqual(self.tick()[0]['status'],stage)
        self.assertEqual(self.sent,previous)

    def test_missing_qa_stops_before_po(self):
        self.cfg['engineering']['members'].pop('River')
        self.move(release=True)
        self.assertEqual(self.tick(6)[0]['status'],kb.QA)
        self.assertEqual(self.sent,[('Taylor','one')])
        with self.assertRaises(ValueError):self.change('qa_pass',note=' ',confirm=True)
        self.change('qa_pass',note='External reviewer verified build 2',confirm=True)
        self.assertTrue(self.tick(2)[0]['accepted_at'])

    def test_rejected_qa_is_not_accepted(self):
        b,c=self.revision_fixture()
        c.update(status=kb.QA, choices=[])
        job=dict(phase='Quality',qa='River')
        reply=dict(id='one',answer='Missing evidence',passed=False)
        with self.assertRaises(ValueError):kb.receive(b,c,job,reply,dict(reviewer=c['pins']['owner']))
        kb.receive(b,c,job,reply,dict(reviewer='77777777'))
        self.assertFalse(c['qa_passed'])
        self.assertEqual(c['status'],kb.BLOCKED)
        self.assertEqual(c['coord'],'Correction')

    def test_acknowledgement_cannot_start_a_second_correction(self):
        b,c,rev=self.draft_fixture()
        kb.start_loop(b,c,rev,'plan.md')
        kb.apply_edits(b,c,dict(policy=rev),dict(edits=[dict(before='Draft 0',after='Draft 1')]),'First')
        kb.support_reply(b,c,dict(phase='Peer'),dict(reviewed=True,answer='Reviewed'),c['pins'])
        kb.support_reply(b,c,dict(phase='Correction',policy=rev),dict(action='hold',answer='Choose'),c['pins'])
        self.assertNotIn('qa_loop',c)
        self.assertFalse(c.get('coord'))
        kb.request_support(self.data,b,c,self.cfg,self.team,dict(action='decide',decision='a',outcome='approved',confirm=True))
        kb.support_reply(b,c,dict(phase='Decision',decision='a'),dict(answer='Confirmed'),c['pins'])
        self.assertEqual(c['coord'],'Correction')
        kb.support_reply(b,c,dict(phase='Correction',policy=rev),dict(action='revise',answer='Update the draft',instruction='Use the confirmed baseline'),c['pins'])
        self.assertEqual(c['status'],kb.BLOCKED)
        self.assertNotIn('coord',c)
        self.assertNotIn('permit',c)
        self.assertEqual(kb.artifact(b,c,'plan.md'),'Draft 1')

    def test_numbered_correction_and_priority_gates(self):
        b,c,rev=self.draft_fixture()
        kb.start_loop(b,c,rev,'plan.md')
        for line in [0,2,True]:
            with self.assertRaises(ValueError):
                kb.apply_edits(b,c,dict(policy=rev),dict(edits=[dict(line=line,after='Changed')]),'Bad')
        kb.apply_edits(b,c,dict(policy=rev),dict(edits=[dict(line=1,after='Changed')]),'Corrected')
        self.assertFalse(kb.valid_loop(b,c,rev))
        rows=[dict(priority='P'+str(i),title='Issue '+str(i)) for i in range(4)]
        kb.support_reply(b,c,dict(phase='Peer'),dict(reviewed=True,answer='Checked',findings=rows),c['pins'])
        self.assertEqual(len(c['review_blockers']),2)
        self.assertEqual(len(c['backlog_followups']),2)
        c['choices']=[]
        c['waiting']={}
        kb.plan_correction(b,c,dict(action='final',criteria_met=True,answer='Reviewed'),rev)
        self.assertFalse(c.get('final_review'))
        self.assertTrue(kb.capture_review(b,c,dict(findings=rows[2:],criteria_met=True),'Casey'))
        self.assertEqual(len(c['backlog_followups']),2)

    def test_reference_scope(self):
        b,c,rev=self.draft_fixture()
        for url in ['http://raw.githubusercontent.com/user/repo/v/a.md','https://localhost/a.txt',
                    'https://raw.githubusercontent.com/u/r/v/../a.md','https://raw.githubusercontent.com/u/r/v/a.md?token=x']:
            with self.assertRaises(ValueError):kb.public_reference(url)
        with patch.object(kb,'public_reference') as get:
            with self.assertRaises(ValueError):self.change('auto_qa',name='plan.md',confirm=True,reference='unconfirmed')
            get.assert_not_called()
        c['reference']=dict(url='https://raw.githubusercontent.com/u/r/v/a.txt',text='Public text',at='now',sha256='old')
        kb.start_loop(b,c,rev,'plan.md')
        self.assertNotIn('text',kb.public(b,self.team,self.cfg,self.data)['items'][0]['reference'])
        c['reference']['sha256']='new'
        self.assertFalse(kb.valid_loop(b,c,rev))

    def test_reference_fetch_pinned_host_and_no_redirects(self):
        import hashlib
        url='https://raw.githubusercontent.com/org/project/v1/rules.csv'
        raw=b'req_id,L,req_description\nA,2,Check evidence'
        with patch('http.client.HTTPSConnection') as connect:
            res=connect.return_value.getresponse.return_value
            res.status=302
            res.getheader.return_value='text/plain'
            with self.assertRaises(ValueError):kb.public_reference(url)
            res.read.assert_not_called()
            res.status=200
            res.read.return_value=raw
            ref=kb.public_reference(url)
            connect.assert_called_with('raw.githubusercontent.com',timeout=8)
            connect.return_value.request.assert_called_with('GET','/org/project/v1/rules.csv')
            self.assertEqual(ref['sha256'],hashlib.sha256(raw).hexdigest())
            self.assertIn('A | 2 | Check evidence',kb.reference_payload(ref)['text'])

    def test_paused_scope_change_does_not_resume(self):
        b,c,rev=self.draft_fixture()
        kb.start_loop(b,c,rev,'plan.md')
        kb.plan_correction(b,c,dict(action='hold',answer='Waiting for decision'),rev)
        c['review_pin']='changed'
        kb.plan_correction(b,c,dict(action='revise',answer='Update',instruction='Add wording'),rev)
        self.assertNotIn('qa_loop',c)
        self.assertEqual(c['status'],kb.BLOCKED)

    def test_slow_text_reply_preserves_approval_and_routes_once(self):
        b,c,rev=self.draft_fixture()
        kb.start_loop(b,c,rev,'plan.md')
        c.update(status=kb.BLOCKED,coord=None,awaiting=dict(phase='Edit',mid='a'*24,policy=rev,after=0,until=10**12))
        reply=dict(id=c['id'],answer='Updated',edits=[dict(before='Draft 0',after='Draft 1')])
        with patch.object(kb,'late_revision',return_value=reply) as read:
            b['paused']=True
            self.assertFalse(kb.collect_revision(b,c,self.data))
            b['paused']=False
            self.assertTrue(kb.collect_revision(b,c,self.data))
            self.assertFalse(kb.collect_revision(b,c,self.data))
            self.assertEqual(read.call_count,1)
            self.assertEqual(c['coord'],'Peer')
            self.assertEqual(c['qa_loop']['rounds'],1)
            self.assertEqual(c['status'],kb.QA)

    def shared_fixture(self):
        self.move()
        state=sprints.load(self.data)
        for i,c in enumerate(state['kanban']['studio']['items']):
            c.update(status=kb.BLOCKED,choices=[])
            kb.add_risk(c,'Who owns the delay risk? I recommend the founder, with '+('a','the')[i]+' row added.')
            kb.add_risk(c,'Who owns risk '+str(i)+'?')
        pi.save_json(self.data,sprints.FILE,state)
        return self.call()['items']

    def test_shared_decision_from_either_card(self):
        for outcome,index in [('approved',1),('declined',0)]:
            with self.subTest(outcome=outcome):
                pi.save_json(self.data,sprints.FILE,dict(boards=[]))
                cards=self.shared_fixture()
                c=cards[index]
                d=c['choices'][0]
                args=dict(id=c['id'],decision=d['id'],choice_revision=d['revision'],confirm=True,outcome=outcome)
                with self.assertRaises(ValueError):self.call('decide',**args)
                args.update(shared_id=d['shared']['id'])
                self.call('decide',**args)
                with self.assertRaises(ValueError):self.call('decide',**args)
                saved=self.call()['items']
                for row in saved:
                    first,second=row['choices']
                    self.assertEqual(first['state'],outcome)
                    self.assertEqual(second['state'],'open')
                    self.assertEqual(first['shared'],d['shared'])
                    self.assertEqual(first['delivery'],'queued')
                    self.assertNotIn('permit',row)
                    self.assertEqual(row['decision_queue'],[first['id']])
                self.assertEqual(saved[0]['choices'][0]['at'],saved[1]['choices'][0]['at'])

    def test_shared_scope_is_bound_to_confirmation(self):
        d=self.shared_fixture()[0]['choices'][0]
        state=sprints.load(self.data)
        b=state['kanban']['studio']
        c=b['items'][1]
        for field,value in [('feature','another'),('status',kb.DONE),('token','new')]:
            original=c[field]
            c[field]=value
            self.assertFalse(kb.shared_choices(b))
            c[field]=original
        c['choices'][0]['recommendation']='Require separate review'
        pi.save_json(self.data,sprints.FILE,state)
        self.assertFalse(kb.shared_choices(b))
        with self.assertRaises(ValueError):
            self.call('decide',id='one',decision=d['id'],choice_revision=d['revision'],
                      confirm=True,shared_id=d['shared']['id'],outcome='approved')
        self.assertTrue(all(row['choices'][0]['state']=='open' for row in self.call()['items']))

    def test_shared_busy_sibling_preserves_review(self):
        self.shared_fixture()
        state=sprints.load(self.data)
        state['kanban']['studio']['items'][1]['coord']='Peer'
        pi.save_json(self.data,sprints.FILE,state)
        d=self.call()['items'][0]['choices'][0]
        rows=self.call('decide',id='one',decision=d['id'],choice_revision=d['revision'],
                       confirm=True,shared_id=d['shared']['id'],outcome='approved')['items']
        self.assertTrue(all(r['decision_queue'] for r in rows))
        self.assertEqual(rows[1]['pending'],'Peer')

    def test_busy_review_and_queued_reply_are_independent(self):
        self.shared_fixture()
        state=sprints.load(self.data)
        card=state['kanban']['studio']['items'][0]
        card.update(coord='Peer',job=dict(mid='live',phase='Peer'))
        pi.save_json(self.data,sprints.FILE,state)
        d=self.call()['items'][0]['choices'][0]
        self.call('decide',id='one',decision=d['id'],choice_revision=d['revision'],
                  confirm=True,shared_id=d['shared']['id'],outcome='declined')
        b=sprints.load(self.data)['kanban']['studio']
        c=b['items'][0]
        self.assertEqual(c.pop('job')['mid'],'live')
        self.assertEqual(c['coord'],'Peer')
        c.update(reviewer='Casey')
        kb.support_reply(b,c,dict(phase='Peer'),dict(reviewed=False,answer='Incomplete'),dict(po='123'))
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'ask','rev')[1],'Decision')
        kb.support_reply(b,c,dict(phase='Decision',decision=d['id']),dict(answer='Received'),dict(po='123'))
        self.assertEqual(c['coord'],'Summary')
        self.assertFalse(c['decision_queue'])

    def test_large_review_prioritises_changes_and_cited_rows(self):
        import json
        previous='unchanged line\n'*3000
        draft=previous+'| A42 | revised row |'
        c=dict(report=dict(draft_name='notes.md'),draft_history=[dict(draft_name='notes.md',draft=previous)],
               note='Check A42 against V3.4.5.')
        p=dict(read_only=True,release=False,documents={'notes.md':draft},
               reference=dict(text='V1.2.3 | 1 | unrelated\n'*2500+'V3.4.5 | 2 | relevant'))
        kb.review_package(p,c)
        self.assertLessEqual(len(json.dumps(p)),32000)
        self.assertIn('revised row',p['documents']['notes.md'])
        self.assertEqual(p['reference']['text'].strip(),'V3.4.5 | 2 | relevant')
        self.assertTrue(p['read_only'])
        self.assertFalse(p['release'])

    def test_repeated_ownership_with_new_document_reference(self):
        self.shared_fixture()
        state=sprints.load(self.data)
        c=state['kanban']['studio']['items'][0]
        c['choices'].append(dict(c['choices'][0],id='repeat',question=
            'Who owns the delay risk? I recommend the founder, with the row now recorded as T2 and R7.'))
        pi.save_json(self.data,sprints.FILE,state)
        first=self.call()['items'][0]
        self.assertEqual(len(first['choices']),2)
        d=first['choices'][-1]
        self.assertEqual(len(d['shared']['stories']),2)
        self.call('decide',id='one',decision=d['id'],choice_revision=d['revision'],
                  confirm=True,shared_id=d['shared']['id'],outcome='approved')
        c=sprints.load(self.data)['kanban']['studio']['items'][0]
        self.assertEqual(c['decision_queue'],['repeat'])
        kb.finish_decision(c,dict(phase='Decision',decision='repeat'),'replied')
        self.assertEqual(c['choices'][0]['delivery'],'replied')
        self.assertEqual(c['choices'][1]['state'],'open')
        for word in ('manager','QA'):
            self.assertNotEqual(kb.decision_key(d),kb.decision_key(dict(d,question=d['question'].replace('founder',word))))

    def test_short_reference_needs_matching_ids_and_owner(self):
        self.shared_fixture()
        b=sprints.load(self.data)['kanban']['studio']
        card=b['items'][0]
        card['choices'][0]['question']='Who owns the delay risk? I recommend the founder, with the row now recorded as T5 and R3.'
        alias=dict(id='ref',state='open',token=card['token'],question='Who owns the delay risk recorded as T5 and R3?',recommendation='The founder.')
        card['choices'].append(alias)
        self.assertEqual(len(kb.shared_choices(b)['one','ref'][1]),3)
        for rec in ['The PO.','The founder. Accept the risk now.']:
            alias['recommendation']=rec
            self.assertNotIn(('one','ref'),kb.shared_choices(b))
        alias.update(recommendation='The founder.',question='Who owns the delay risk recorded as T5 and R4?')
        self.assertNotIn(('one','ref'),kb.shared_choices(b))

    def test_long_review_and_late_blocker(self):
        rows=[dict(priority='P2',title=str(i)+'🧪'*285) for i in range(100)]
        rows.append(dict(priority='P0',title='Missing evidence'*100))
        parsed=kb.review_flow.findings(dict(findings=rows))
        self.assertEqual(parsed,rows)
        self.assertEqual(kb.review_flow.blockers(parsed),['P0 '+rows[-1]['title']])
        with self.assertRaises(ValueError):
            kb.review_flow.findings(dict(findings=[dict(priority='P7',title='Bad')]))

    def test_section_criteria_and_full_answers(self):
        b,c,rev=self.draft_fixture()
        c['report'].update(draft='z'*50000,draft_name='plan.md')
        for i in range(len(kb.review_sections(c['report']['draft']))):
            job=dict(phase='Peer',policy=rev)
            kb.section_job(c,job)
            r=dict(reviewed=True,receipt=job['section']['receipt'],criteria_met=i>0,findings=[])
            final=kb.section_reply(b,c,job,r,'x'*35000+' ending')
        self.assertFalse(final['criteria_met'])
        self.assertEqual(final['answer'].count(' ending'),len(c['document_review']['parts']))

    def test_recovered_section_is_idempotent(self):
        b,c,rev=self.draft_fixture()
        c['report'].update(draft='z'*30000,draft_name='plan.md')
        c.update(status=kb.BLOCKED,peer_reviewed=False,waiting={},note='Enter text up to 250 characters. · Review incomplete.')
        c.pop('coord',None)
        job=dict(phase='Peer',policy=rev)
        kb.section_job(c,job)
        reply=dict(id=c['id'],answer='Read',reviewed=True,receipt=job['section']['receipt'],
            findings=[dict(priority='P2',title='a'*285)],criteria_met=False)
        with patch.object(kb,'identity',side_effect=[c['pins']['po'],c['review_pin']]), patch.object(
                kb,'saved_section',return_value=('f'*24,reply)) as lookup:
            self.assertFalse(kb.restore_section(b,c,'stale',self.cfg))
            self.assertTrue(kb.restore_section(b,c,rev,self.cfg))
            self.assertFalse(kb.restore_section(b,c,rev,self.cfg))
            lookup.assert_called_once()
        self.assertEqual(c['status'],kb.QA)
        self.assertEqual(len(c['document_review']['parts']),1)
        self.assertFalse(c.get('accepted_at'))

    def test_saved_qa_rejects_scope_changes(self):
        b,c,rev=self.draft_fixture()
        job=dict(phase='Peer',policy=rev,mid='a'*24)
        path=kb.review_file(self.data,job['mid'])
        path.parent.mkdir(exist_ok=True)
        pi.save_json(path.parent,path.name,dict(scope=kb.review_scope(b,c,job),pins=c['pins'],
            reviewer=c['review_pin'],reply=dict(answer='Saved')))
        with patch.object(kb,'identity',side_effect=[c['pins']['po'],c['review_pin']]):
            self.assertEqual(kb.resume_saved(self.data,b,c,job,self.cfg)[0]['answer'],'Saved')
        c['report']['draft']+='changed'
        with self.assertRaises(ValueError):kb.resume_saved(self.data,b,c,job,self.cfg)

    def test_scenario_ids_do_not_generate_risk_approvals(self):
        text='| ID | Given / When | Then |\n|---|---|---|\n| R1 | token revoked | disconnected. Risk owner is listed elsewhere |'
        self.assertEqual(list(kb.residual_rows(text)),[])
        risk='| R1 | caller binding | founder |'
        self.assertEqual(list(kb.residual_rows(text+'\n\n| ID | Risk | Owner |\n|---|---|---|\n'+risk)),[('R1',risk)])
        self.assertTrue(list(kb.residual_rows(risk)))

    def test_retry_is_local_to_reviewer_and_not_a_decision_hold(self):
        b,c,rev=self.draft_fixture()
        c.update(coord='Peer',status=kb.QA,review_retry_at=kb.time.time()+200)
        self.assertIsNone(kb.next_job(b,self.cfg,self.team,'ask',rev))
        c['decision_queue']=['a']
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'ask',rev)[1],'Decision')

    def test_extreme_unicode_review_roundtrip(self):
        text='🧪\\\n長'*50000
        pages=kb.review_sections(text)
        self.assertEqual(''.join(pages),text)
        with self.assertRaises(ValueError):
            kb.review_sections('🧪',3)

    def test_current_unmet_criteria_survive_positive_po_reply(self):
        b,c,rev=self.draft_fixture()
        c.update(waiting={},choices=[],peer_reviewed=True,verified_revision=kb.authority.digest(c['report']),
                 status=kb.BLOCKED)
        kb.capture_review(b,c,dict(findings=[],criteria_met=False),'Casey')
        job=dict(phase='Correction',policy=rev,scope_check=kb.approval_key(b,c,rev))
        reply=dict(answer='Ready',document_is_deliverable=True,only_founder_approval_missing=True,unmet=[])
        kb.support_reply(b,c,job,reply,c['pins'])
        self.assertFalse(c.get('final_review'))
        self.assertEqual(c['status'],kb.BLOCKED)

    def build_fixture(self):
        b,c,rev=self.draft_fixture()
        c.update(status=kb.BLOCKED,waiting={},choices=[],review_blockers=[],review_findings=[],
            original_instruction='Write the design only.',reviewer='River',review_pin=self.ids['River'],
            verified_revision=authority.digest(c['report']),peer_reviewed=True)
        c['unmet_review']=dict(revision=c['verified_revision'],evidence='Code not written')
        for key in ('coord','job','qa_loop','final_review','retry_owner'):
            c.pop(key,None)
        job=dict(phase='Development',design=kb.development_scope(b,c,rev),policy=rev)
        kb.build_plan(b,c,job,dict(answer='Needs local code',ready=True,instruction='Implement and test a local fixture.'))
        pi.save_json(self.data,sprints.FILE,dict(sprints.load(self.data),kanban={'studio':b}))
        return b,c,rev,self.call()['items'][0]['local_plan']['approval']

    def test_design_approval_scoped_once_then_qa(self):
        b,c,rev,key=self.build_fixture()
        self.sent.clear()
        with self.assertRaises(ValueError):self.change('develop',approval=key,confirm=False)
        with self.assertRaises(ValueError):self.change('develop',approval='stale',confirm=True)
        ready=self.change('develop',approval=key,confirm=True)['items'][0]
        self.assertEqual(ready['status'],kb.READY)
        self.assertNotIn('design_archive',ready)
        with self.assertRaises(ValueError):self.change('develop',approval=key,confirm=True)
        self.tick(2)
        self.assertEqual(self.sent[:2],[('Taylor','one'),('River','one')])
        card=sprints.load(self.data)['kanban']['studio']['items'][0]
        self.assertEqual(card['status'],kb.QA)
        self.assertIn('used',card['development'])
        self.assertFalse(kb.build_permitted(b,card,rev))
        self.assertEqual(card['design_archive'][0]['report']['draft'],'Draft 0')
        self.assertFalse(card.get('accepted_at'))

    def test_design_approval_respects_holds_and_revisions(self):
        b,c,rev,key=self.build_fixture()
        for prop,value in [('manual_hold',True),('waiting',{'z':'Other work'}),('review_blockers',['P1']),
                           ('review_pin','another'),('acceptance','changed'),('recheck',['unknown'])]:
            with self.assertRaises(ValueError):
                kb.start_build(self.data,self.team,self.cfg,b,dict(c,**{prop:value}),
                    dict(action='develop',approval=key,confirm=True))
        self.policy('deny')
        with self.assertRaises(ValueError):self.change('develop',approval=key,confirm=True)

    def test_merge_only_open_minor_review_findings(self):
        items={k:dict(status='Open',priority=p) for k,p in zip('abcd',['P3','P2','P1','P2'])}
        kb.consolidate(dict(backlog_followups=items),[['a','b'],['c','d'],['other','d']])
        self.assertEqual(items['b']['merged_into'],'a')
        self.assertEqual(items['a']['priority'],'P2')
        self.assertNotIn('merged_into',items['c'])
        self.assertNotIn('merged_into',items['d'])

    def test_slow_development_reuses_original_task(self):
        b,c,rev,key=self.build_fixture()
        kb.start_build(self.data,self.team,self.cfg,b,c,dict(action='develop',approval=key,confirm=True))
        mid='a'*24
        kb.wait_for_build(b,c,mid)
        self.assertFalse(kb.build_permitted(b,c,rev))
        self.assertEqual(c['status'],kb.WORK)
        result=dict(story=c['id'],outcome='review',work_files=['implementation.py'],
                    summary='Implementation',tests='Offline',evidence='Local')
        with patch.object(kb,'late_revision',return_value=result) as collect:
            self.assertTrue(kb.collect_revision(b,c,self.data))
            self.assertFalse(kb.collect_revision(b,c,self.data))
            collect.assert_called_once_with(b,c,mid)
        self.assertEqual(c['status'],kb.QA)
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'ask',rev)[2],['River'])


    def test_old_sprint_transfer_cannot_bypass_ready_lane(self):
        query=dict(source='one',kind='story')
        old=self.call('preview',**query)
        for status in ('To do','In review','In progress','Blocked','Done','Deployed to DEV','Deployed to PRD'):
            state=dict(boards=[dict(id='s',team='studio',stories=[dict(id='alias',existing_id='one',status=status)])])
            pi.save_json(self.data,sprints.FILE,state)
            self.assertFalse(self.call('preview',**query)['stories'])
            for extra in ({},{'sprint':'s','confirm_transfer':True}):
                with self.assertRaises(ValueError):
                    self.call('move',**query,**extra,version=old['version'],digest=old['digest'])
            self.assertEqual(sprints.load(self.data),state)
        self.portfolio['stories'][0]['ready']=False
        pi.save_json(self.data,sprints.FILE,dict(boards=[]))
        with self.assertRaises(ValueError):
            self.call('move',**query,version=old['version'],digest=old['digest'])

    def source_fixture(self):
        import json
        b,c,rev,key=self.build_fixture()
        kb.start_build(self.data,self.team,self.cfg,b,c,dict(action='develop',confirm=True,approval=key))
        self.data=self.data.resolve()
        home=patch.object(Path,'home',return_value=self.data)
        home.start()
        self.addCleanup(home.stop)
        work=self.data/'.progrello-teams'/'session'/'receipts'/('live-'+'2'*64)/'work'
        work.mkdir(parents=True)
        (work/'test.py').write_text('test exactly\n'*2100)
        (work/'module.py').write_text('implementation\n')
        (work/'report.md').write_text('offline evidence')
        receipt=dict(round_id='local',kind='local_work',board=b['id'],team=b['team'],
                     member=c['owner'],bound_id=c['pins']['owner'],payload=dict(assignment=c['assignment'],
                     stories=[dict(id=c['id'])],local_only=True,approved=True,release=False))
        (work.parent/'assignment.json').write_text(json.dumps(receipt))
        c['development']['used']='local'
        c.pop('permit',None)
        c.update(status=kb.QA,automatic=True,report=dict(workspace=str(work),summary='Offline',tests='Reported',
                 evidence='Local',files=['module.py','test.py','report.md']))
        job=dict(phase='Quality',policy=rev,qa='River',mid='q')
        return b,c,job,work

    def test_scoped_source_receipts_no_early_pass(self):
        b,c,j,work=self.source_fixture()
        pins=dict(reviewer=c['review_pin'])
        packet=dict(stories=[dict(id=c['id'])])
        kb.work_packet(b,c,j,packet)
        self.assertTrue(packet['read_only'])
        self.assertTrue(packet['approval_record']['used'])
        self.assertIn('implementation',packet['documents']['review.txt'])
        self.assertIn('test exactly',packet['documents']['review.txt'])
        reply=dict(id=c['id'],answer='Checked',reviewed=True,passed=True,criteria_met=True,findings=[])
        with self.assertRaises(ValueError):kb.apply_verified_review(b,c,j,reply,pins)
        reply.update(receipt=packet['section']['receipt'],findings=[dict(priority='P1',title='Missing disconnect')])
        kb.apply_verified_review(b,c,j,reply,pins)
        self.assertEqual(c['status'],kb.QA)
        with self.assertRaises(ValueError):kb.apply_verified_review(b,c,j,reply,pins)
        (work/'module.py').write_text('changed')
        with self.assertRaises(ValueError):kb.review_work(b,c,j)
        (work/'module.py').write_text('implementation\n')
        while c['status']==kb.QA:
            section,text=kb.review_work(b,c,j)
            kb.apply_verified_review(b,c,j,dict(reply,receipt=section['receipt'],findings=[]),pins)
        self.assertTrue(c['work_review']['complete'])
        self.assertFalse(c['qa_passed'])
        self.assertEqual(c['review_blockers'],['P1 Missing disconnect'])

    def test_stale_correction_recovers_qa_without_permit(self):
        b,c,j,work=self.source_fixture()
        rev=j['policy']
        c.update(revising=True,status=kb.READY,revisions=[dict(report=c['report'],assignment=c['assignment'])],
                 assignment=dict(c['assignment'],instruction='Edit notes only.'))
        self.assertFalse(kb.recover_missed_qa(b,c,'changed'))
        self.assertFalse(kb.recover_missed_qa(b,dict(c,manual_hold=True),rev))
        self.assertFalse(kb.recover_missed_qa(b,dict(c,development=dict(c['development'],used='wrong')),rev))
        self.assertTrue(kb.recover_missed_qa(b,c,rev))
        self.assertFalse(kb.recover_missed_qa(b,c,rev))
        self.assertEqual(c['status'],kb.QA)
        self.assertFalse(kb.build_permitted(b,c,rev))
        self.assertNotIn('permit',c)

    def test_new_correction_requires_fresh_approval(self):
        b,c,j,work=self.source_fixture()
        rev=j['policy']
        c.update(revising=True,status=kb.READY,work_review=dict(complete=True,parts=[]),
                 assignment=dict(c['assignment'],instruction='Edit notes only.'))
        self.assertFalse(kb.build_permitted(b,c,rev))
        with self.assertRaises(ValueError):kb.change(self.data,self.team,self.cfg,b,c,dict(action='permit'))
        kb.change(self.data,self.team,self.cfg,b,c,dict(action='permit',confirm=True))
        self.assertTrue(kb.build_permitted(b,c,rev))
        self.assertEqual(c['development_history'][0]['used'],'local')
        c['assignment']['instruction']='Different work'
        self.assertFalse(kb.build_permitted(b,c,rev))

    def test_isolated_correction_requires_fresh_scope_and_independent_qa(self):
        b,c,j,work=self.source_fixture()
        rev=j['policy']
        digest=authority.digest(c['report'])
        c.update(status=kb.BLOCKED,verified_revision=digest,criteria_revision=digest,
                 review_criteria_met=False,review_blockers=['P1 Missing test connection'],
                 qa_passed=False,work_review=dict(complete=True))
        self.assertTrue(kb.correction_candidate(b,c))
        for hold in [dict(manual_hold=True),dict(choices=[dict(state='open')]),dict(waiting={'a':'hold'}),
                     dict(work_review=dict(complete=False)),dict(reviewer=c['owner']),dict(criteria_revision='changed')]:
            self.assertFalse(kb.correction_candidate(b,dict(c,**hold)))
        job=dict(phase='Development',design=kb.plan_scope(b,c,rev),policy=rev)
        rejected=dict(answer='Unsafe',ready=True,instruction='Delete a folder.')
        kb.build_plan(b,c,job,rejected)
        self.assertEqual(c.pop('coord'),'Development')
        kb.build_plan(b,c,job,rejected)
        self.assertNotIn('coord',c)
        self.assertNotIn('build_plan',c)
        kb.build_plan(b,c,job,dict(answer='Test a disposable local connection',ready=True,
                      instruction='Implement the missing checks with a temporary local socket pair.'))
        plan=kb.public(b,self.team,self.cfg,self.data)['items'][0]['local_plan']
        self.assertTrue(plan['isolated_test'])
        self.assertFalse(kb.build_permitted(b,c,rev))
        body=dict(action='develop',confirm=True,approval=plan['approval'])
        with self.assertRaises(ValueError):
            kb.start_build(self.data,self.team,self.cfg,b,c,dict(body,approval='stale'))
        kb.start_build(self.data,self.team,self.cfg,b,c,body)
        self.assertEqual(c['development_history'][-1]['used'],'local')
        self.assertEqual(kb.build_limits(c),kb.ISOLATED_LIMITS)
        self.assertTrue(kb.build_permitted(b,c,rev))
        self.assertNotIn('work_review',c)
        self.assertFalse(c['qa_passed'])
        self.assertEqual(c['design_archive'][-1]['report']['workspace'],str(work))
        with self.assertRaises(ValueError):kb.start_build(self.data,self.team,self.cfg,b,c,body)
        c['development']['used']='second'
        self.assertFalse(kb.build_permitted(b,c,rev))

    def test_continue_stopped_subset_once(self):
        b,c,rev,key=self.build_fixture()
        kb.start_build(self.data,self.team,self.cfg,b,c,dict(action='develop',confirm=True,approval=key))
        c['assignment']['instruction']='Implement a fixture. Check a separate component.'
        c['development']['assignment']=authority.digest(c['assignment'])
        kb.receive(b,c,dict(phase='Work',mid='old'),dict(story=c['id'],outcome='blocked',blocker='Missing fixture'),{})
        body=dict(action='continue_subset',steps=[1],revision=authority.digest([b['id'],c,rev]),confirm=True)
        for fields in [dict(steps=[0,1]),dict(steps=[-1]),dict(steps=[True]),dict(confirm=False),dict(revision='old')]:
            with self.assertRaises(ValueError):kb.continue_subset(self.data,self.team,self.cfg,b,c,dict(body,**fields))
        self.assertFalse(kb.selectable_steps(b,dict(c,manual_hold=True),rev))
        kb.continue_subset(self.data,self.team,self.cfg,b,c,body)
        self.assertEqual(c['assignment']['instruction'],'Check a separate component.')
        self.assertEqual(c['development_history'][-1]['used'],'old')
        self.assertTrue(kb.build_permitted(b,c,rev))
        with self.assertRaises(ValueError):kb.continue_subset(self.data,self.team,self.cfg,b,c,body)
        c['held_work']['reason']='Changed'
        self.assertFalse(kb.build_permitted(b,c,rev))

    def test_partial_qa_never_accepts_whole_story(self):
        b,c,j,work=self.source_fixture()
        report=c.pop('report')
        kb.receive(b,c,dict(phase='Work',mid='local'),dict(story=c['id'],outcome='blocked',
            blocker='Separate test environment missing',work_files=report['files'],**report),{})
        self.assertEqual(c['status'],kb.QA)
        while c['status']==kb.QA:
            packet=dict(stories=[dict(id=c['id'])])
            kb.work_packet(b,c,j,packet)
            self.assertIn('partial_review',packet)
            reply=dict(id=c['id'],answer='Completed subset checked',reviewed=True,passed=True,
                       criteria_met=True,findings=[],receipt=packet['section']['receipt'])
            kb.apply_verified_review(b,c,j,reply,dict(reviewer=c['review_pin']))
        self.assertTrue(c['held_work']['qa']['passed'])
        self.assertFalse(c['qa_passed'])
        self.assertEqual(c['status'],kb.BLOCKED)
        self.assertEqual(c['coord'],'Summary')
        with self.assertRaises(ValueError):kb.accepted(b,c,'Incomplete','PO')

    def test_local_implementation_before_environment_verification(self):
        b,c,j,work=self.source_fixture()
        rev=j['policy']
        digest=authority.digest(c['report'])
        c.update(status=kb.BLOCKED,verified_revision=digest,criteria_revision=digest,
                 review_criteria_met=False,review_blockers=[],work_review=dict(complete=True),
                 held_work=dict(reason='Verification needs separate host',qa=dict(reviewer=c['reviewer'],passed=True)))
        for changes in [dict(manual_hold=True),dict(choices=[dict(state='open')]),dict(review_blockers=['P0']),
                        dict(waiting={'other':'hold'}),dict(verified_revision='stale')]:
            self.assertFalse(kb.offline_candidate(b,dict(c,**changes)))
        self.assertTrue(kb.offline_candidate(b,c))
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'ask',rev)[1],'Development')
        scope=c['offline_attempt']=kb.plan_scope(b,c,rev)
        c.update(busy_attempts=1,review_retry_at=1)
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'ask',rev)[1],'Development')
        c.pop('busy_attempts')
        c.pop('review_retry_at')
        self.assertIsNone(kb.next_job(b,self.cfg,self.team,'ask',rev))
        payload={}
        self.assertIn('fake services',kb.prepare_build(c,payload))
        self.assertEqual(payload['deferred'],c['held_work'])
        kb.build_plan(b,c,dict(design=scope,policy=rev),dict(answer='Local code',ready=True,
            instruction='Implement the local adapter using synthetic fixtures.'))
        plan=kb.public(b,self.team,self.cfg,self.data)['items'][0]['local_plan']
        self.assertTrue(plan['offline_only'])
        self.assertFalse(kb.build_permitted(b,c,rev))
        body=dict(action='develop',confirm=True,approval=plan['approval'])
        with self.assertRaises(ValueError):kb.start_build(self.data,self.team,self.cfg,b,c,dict(body,confirm=False))
        kb.start_build(self.data,self.team,self.cfg,b,c,body)
        self.assertTrue(kb.build_permitted(b,c,rev))
        self.assertEqual(kb.build_limits(c),kb.OFFLINE_LIMITS)
        self.assertNotIn('qa',c['held_work'])
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'ask',rev)[1],'Work')
        c['development']['used']='new'
        c.update(status=kb.QA,report=c['design_archive'][-1]['report'])
        with patch.object(kb,'receive_work_review') as review:
            c['held_work']['qa']=dict(passed=True,reviewer=c['reviewer'])
            reply=dict(id=c['id'],answer='Local checks passed',reviewed=True,passed=False,criteria_met=False,findings=[])
            review.return_value=reply
            kb.receive(b,c,j,reply,dict(reviewer=c['review_pin']))
        self.assertEqual(c['status'],kb.QA)
        self.assertEqual(c['late_qa'],digest)
        self.assertNotIn(c['owner'],kb.occupied(b))
        self.assertIsNone(kb.next_job(b,self.cfg,self.team,'ask',rev))
        with self.assertRaises(ValueError):kb.accepted(b,c,'Too soon','PO')
        kb.change(self.data,self.team,self.cfg,b,c,dict(action='qa_pass',confirm=True,note='Independent environment evidence'))
        self.assertEqual(c['status'],kb.REVIEW)
        self.assertIn('verification_record',c)
        self.assertNotIn('accepted_at',c)

    def test_direct_assignment_respects_waiting_and_known_owner(self):
        board=self.move()
        b=sprints.load(self.data)['kanban']['studio']
        first,second=b['items']
        first['suggested']='Taylor'
        second['manual_hold']=True
        self.assertIsNone(kb.next_job(b,self.cfg,self.team,'conditional','',{'one':dict(ordering=dict(waiting=['dep']))}))
        self.assertEqual(kb.next_job(b,self.cfg,self.team,'conditional','')[1:],('Assign',['Taylor']))
        first['suggested']='Unavailable'
        self.assertIsNone(kb.next_job(b,self.cfg,self.team,'conditional',''))

    def test_direct_delivery_timeout_does_not_repeat(self):
        self.move()
        rpc=self.rpc
        def slow(target,msg):
            if msg.get('method')=='message/send':
                raise ValueError('Awaiting terminal reply')
            return rpc(target,msg)
        with patch.object(kb.transport,'request',side_effect=slow):
            self.tick(4)
        card=sprints.load(self.data)['kanban']['studio']['items'][0]
        self.assertEqual(card['status'],kb.WORK)
        self.assertEqual(card['awaiting']['phase'],'Work')
        self.tick(3)
        self.assertFalse(self.sent)

    def test_qa_reads_scoped_patch_as_text(self):
        b,c,j,work=self.source_fixture()
        (work/'changes.patch').write_text('--- before.py\n+++ after.py\n+good\n')
        c['report']['files'].append('changes.patch')
        self.assertIn('+good',kb.artifact(b,c,'changes.patch',verify_work=True))
        with self.assertRaises(ValueError):kb.artifact(b,c,'../changes.patch',verify_work=True)

    def test_option_is_scoped_queued_and_never_authorises_work(self):
        b,c=self.revision_fixture()
        c['choices']=[]
        c['status']=kb.BLOCKED
        c['next_step']='Select a test environment.'
        proposal=dict(question='Where should the test run?',options=[
            dict(title=t,detail='Description '+t) for t in ('Temporary','Disposable','File')],recommended=3)
        for _ in range(2):
            kb.record_options(b,c,dict(planning_choice=proposal))
        self.assertEqual(len(c['choices']),1)
        state=sprints.load(self.data)
        state['kanban']['studio']=b
        pi.save_json(self.data,sprints.FILE,state)
        choice=self.call()['items'][0]['choices'][0]
        args=dict(decision=choice['id'],choice_revision=choice['revision'],number=2,outcome='selected',confirm=True)
        for field in [dict(choice_revision='old'),dict(number=True),dict(number=4),dict(confirm=False),dict(outcome='approved')]:
            with self.assertRaises(ValueError):self.change('decide',**dict(args,**field))
        other=self.call()['items'][1]
        result=self.change('decide',**args)
        self.assertEqual(result['items'][1],other)
        row=result['items'][0]
        d=row['choices'][0]
        self.assertEqual(d['selected']['title'],'Disposable')
        self.assertEqual(d['recommended'],3)
        self.assertEqual(d['delivery'],'queued')
        with self.assertRaises(ValueError):self.change('decide',**args)
        c=sprints.load(self.data)['kanban']['studio']['items'][0]
        job=dict(phase='Decision',decision=d['id'],related=[])
        payload={}
        kb.support_payload(self.data,self.cfg,self.team,b['id'],c,job,c['pins']['po'],payload)
        self.assertEqual(payload['decisions'][0]['selected'],d['selected'])
        self.assertNotIn('options',payload['decisions'][0])
        self.assertTrue(payload['read_only'])
        before=c.get('permit')
        kb.support_reply(b,c,job,dict(answer='Recorded',next_step='Check availability'),dict(po=c['pins']['po']))
        self.assertEqual(c.get('permit'),before)
        self.assertEqual(c['status'],kb.BLOCKED)
        self.assertFalse(c.get('coord'))
        self.assertEqual(c['choices'][0]['delivery'],'replied')
        self.assertEqual(c['next_step'],'Check availability')

    def test_legacy_options_are_extracted_without_a_founder_message(self):
        b,c=self.revision_fixture()
        c.update(choices=[],next_step='A or B',status=kb.BLOCKED)
        before=list(c.get('chat',[]))
        kb.request_support(self.data,b,c,self.cfg,self.team,dict(action='options'))
        self.assertEqual(c.get('chat',[]),before)
        self.assertEqual(c['coord'],'Options')
        job=dict(phase='Options',related=[])
        payload={}
        kb.support_payload(self.data,self.cfg,self.team,b['id'],c,job,c['pins']['po'],payload)
        self.assertEqual(payload['next_step'],'A or B')
        kb.support_reply(b,c,job,dict(answer='Choose',planning_choice=dict(question='Which?',options=[
            dict(title='A',detail='First'),dict(title='B',detail='Second')])),dict(po=c['pins']['po']))
        self.assertEqual(c['choices'][0]['state'],'open')
        self.assertNotIn('selected',c['choices'][0])
        self.assertFalse(c.get('coord'))
