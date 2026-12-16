from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import programme_manager as pm


class Inline:
    def submit(self,fn,context):
        result=Future()
        result.set_result(fn(context))
        return result


class ManagerTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data=Path(folder.name)
        self.mid='a'*24
        self.x=dict(channel=dict(id='channel',reference='po',at='2020',received=True),
                    inbound={self.mid:dict(at=pm.stamp(),kind='blocker',reference='po',text='A founder go was lost in transit.')},
                    decision_register={self.mid:dict(state='open',events=[])})
        self.b=dict(team='team-one',id='board',start='2020',end='2099',started=True,phase='started',
                    approvals={k:True for k in pm.sprints.APPROVALS},execution=self.x)
        self.save()
        self.calls=[]
        self.manager=pm.Manager(self.data,Inline(),self.model)

    def save(self,*others):
        (self.data/'sprints.json').write_text(json.dumps(dict(boards=[self.b,*others])))

    def model(self,c):
        self.calls.append(c)
        return json.dumps(dict(items=[dict(id=k,kind='incident',summary='Missing reply',next='PO to verify',
                                           clarify=True,evidence=[k]) for k in c['items']])),42

    def run_manager(self,limit=20):
        self.manager.api(dict(action='configure',enabled=True,limit=limit,clarify=True))
        for _ in range(4):
            self.manager.tick()
            self.assertIsNone(self.manager.problem)

    def test_off_and_resume(self):
        self.manager.tick()
        self.assertEqual(self.calls,[])
        self.run_manager()
        self.manager=pm.Manager(self.data,Inline(),self.model)
        self.run_manager()
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.manager.api()['tokens'],42)
        self.assertEqual(self.manager.path.stat().st_mode&0o077,0)
        self.assertEqual(pm.sprints.load(self.data)['boards'][0],self.b)

    def test_team_isolation_and_limit(self):
        other=json.loads(json.dumps(self.b))
        other['team']='different'
        other['execution']['inbound'][self.mid]['text']='Other case'
        self.save(other)
        self.run_manager(1)
        self.assertEqual(len(self.calls),1)
        self.run_manager(2)
        self.assertEqual(len(self.calls),2)
        self.assertNotIn('Other case',str(self.calls[0]))
        self.assertNotIn('in transit',str(self.calls[1]))

    def test_fail_closed(self):
        self.manager.provider=lambda c:('{"items":[]}',3)
        self.run_manager()
        self.assertEqual(self.manager.api()['calls'],1)
        self.assertEqual(self.manager.api()['activity'],[])
        self.assertEqual(self.manager.api()['runs'][0]['state'],'failed')
        self.manager.provider=self.model
        self.manager.api(dict(action='retry'))
        self.run_manager()
        self.assertEqual(self.manager.api()['calls'],2)

    def test_invalid_source(self):
        context=dict(items={'a':'test'},memory={})
        raw=json.loads(self.model(context)[0])
        raw['items'][0]['evidence'].append('other')
        with self.assertRaises(ValueError):pm.validate(json.dumps(raw),context)

    def test_record_visible_and_stale_result_ignored(self):
        self.run_manager()
        self.b['decision_cards']=[dict(id=self.mid,kind='message')]
        self.manager.present(self.b)
        self.assertTrue(self.b['decision_cards'][0]['routine'])
        self.x['decision_register'][self.mid].update(state='conflict',local_receipt=dict(at=pm.stamp()))
        self.manager.present(self.b)
        self.assertFalse(self.b['manager_advice'])
        self.save()
        self.run_manager()
        self.assertIn('receipt/'+self.mid,self.calls[-1]['memory'])
        self.assertFalse(pm.routine(self.b,self.mid,dict(kind='incident')))

    def test_protected_request(self):
        self.x['inbound'][self.mid]['text']='Please approve a push to the release branch'
        self.assertFalse(pm.routine(self.b,self.mid,dict(kind='information')))
        self.assertNotIn('exampleValue',pm.clean('password=exampleValue'))

    def test_single_scoped_clarification(self):
        self.run_manager()
        dispatcher=SimpleNamespace(service=dict(agents={'team-one':dict(po_terminal=dict(role='PO'))}),
                                  links={('team-one','PO'):dict(reference='po',verified=True)})
        row=dict(body=pm.encode(self.manager.api()['activity'][0]))
        ask=lambda policies:pm.clarify(self.b,self.mid,row,policies,dispatcher)
        self.assertFalse(ask((None,None)))
        policy=dict(rules=pm.authority.DEFAULT)
        self.assertFalse(ask((dict(policy,paused=True),None)))
        self.assertTrue(ask((policy,None)))
        self.assertFalse(ask((policy,None)))
        self.assertNotIn('in transit',next(iter(self.x['messages'].values()))['note'])
        self.assertNotIn('reviews',self.x)

    def test_update_can_request_evidence_and_reassess(self):
        self.run_manager()
        prior='b'*24
        x=self.x
        r=dict(state='conflict',ref=pm.decision_sync.ref(self.b,prior),events=[],
               local_receipt=dict(owner='QA',at='2025',story='t'))
        x['decision_register'][prior]=r
        text='Verify capacity report for weekly account audit'
        x['inbound'][prior]=dict(at='2024',kind='question',reference='po',text=text)
        x['inbound'][self.mid]['text']=text+' founder said "approved"'
        dispatcher=SimpleNamespace(service=dict(agents={'team-one':dict(po_terminal=dict(role='PO'))}),
                                  links={('team-one','PO'):dict(reference='po',verified=True)})
        advice=dict(kind='update',clarify=True,evidence=[self.mid,'receipt/'+prior,'decision/'+prior])
        self.assertTrue(pm.clarify(self.b,self.mid,dict(body=pm.encode(advice)),
                        (dict(rules=pm.authority.DEFAULT),None),dispatcher))
        request=next(iter(x['messages'].values()))
        self.assertEqual(request['history_for'],prior)
        request.update(answered=pm.stamp(),reply='Owner verified completion.')
        payload=dict(history_evidence=dict(reference=r['ref'],founder_quote='approved',completed=True,
                     still_requested=False,commit='abcd123',owner_report='report'))
        x['routing']=dict(channel='channel',targets=dict(QA='paired'))
        x['handoffs']=dict(report=dict(channel='channel',recipient='QA',reference='other',
            answered=pm.stamp(),summary=text+' delivered as abcd123'))
        self.assertFalse(pm.decision_sync.reassess(self.b,request,payload))
        x['handoffs']['report']['reference']='paired'
        self.assertFalse(pm.decision_sync.reassess(self.b,request,dict(history_evidence=dict(payload['history_evidence'],commit='ffff111'))))
        self.assertEqual(r['state'],'conflict')
        self.assertTrue(pm.decision_sync.reassess(self.b,request,payload))
        self.assertEqual(r['state'],'external')
        self.assertFalse(pm.decision_sync.reassess(self.b,request,payload))
        self.assertEqual(len(x['messages']),1)


class PortfolioChat(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data=Path(folder.name)
        self.calls=[]
        def compare(c):
            self.calls.append(c)
            return json.dumps(dict(summary='No confirmed dependency',evidence='Both replied',next='Monitor',sources=list(c['teams']))),18
        self.manager=pm.Manager(self.data,Inline(),compare)
        self.manager.api(dict(action='configure',enabled=True,clarify=True,limit=10))
        self.portfolio=dict(teams=[dict(id=n,name=n.title()) for n in ('alpha','beta','other')])
        self.boards=[dict(id='b'+n,team=n,phase='started',name='Sprint',start='2020',end='2099',
            started=True,stories=[dict(id='work',title=n,owner='owner',status='In review',end='2099')],
            execution=dict(channel=dict(received=True,id='id'+n,reference='pin'+n,at='2020'),rounds={}))
            for n in ('alpha','beta','other')]
        pm.pi.save_json(self.data,'sprints.json',dict(boards=self.boards))
        self.store=dict(teams={n:dict(rules=pm.authority.DEFAULT) for n in ('alpha','beta')},sprints={})
        pm.pi.save_json(self.data,pm.authority.FILE,self.store)
        self.ask=dict(action='ask',question='What dependencies?',boards=['balpha','bbeta'],token='f'*24)

    def submit(self):
        return self.manager.portfolio(self.portfolio,self.ask)['thread'][0]['id']

    def test_independent_reports_and_restart(self):
        import execution,autonomy
        key=self.submit()
        self.assertEqual(self.submit(),key)
        state=pm.sprints.load(self.data)
        self.assertNotIn('messages',state['boards'][2]['execution'])
        for i,b in enumerate(state['boards'][:2]):
            e=dict(id=b['id'],version=key,kind='sprint_chat')
            p=execution.payload(state,b['team'],e)
            self.assertTrue(p['read_only'])
            self.assertFalse(p['release'])
            self.assertNotIn('private alpha',json.dumps(p))
            before=autonomy.inputs(b,'2026')
            execution.accept(state,b['team'],e,dict(reply='private '+b['team'],approved=True),[])
            self.assertEqual(before,autonomy.inputs(b,'2026'))
            pm.pi.save_json(self.data,'sprints.json',state)
            self.manager.process()
            self.assertEqual(len(self.calls),i)
        self.manager.process()
        self.assertEqual(self.calls[0]['teams']['balpha']['report'],'private alpha')
        restarted=pm.Manager(self.data,Inline())
        view=restarted.portfolio(self.portfolio)['thread']
        self.assertEqual(len(view),1)
        self.assertEqual(view[0]['answer']['summary'],'No confirmed dependency')
        state=pm.sprints.load(self.data)
        state['boards'][0]['stories'][0]['note']='Blocked by review'
        pm.pi.save_json(self.data,'sprints.json',state)
        self.manager.portfolio(self.portfolio,dict(action='reassess',id=key))
        self.manager.process()
        self.manager.process()
        self.assertEqual(self.calls[-1]['teams']['balpha']['stories'][0]['note'],'Blocked by review')
        item=self.manager.portfolio(self.portfolio)['thread'][0]
        self.assertEqual(len(item['previous']),1)
        self.assertEqual(item['participants'],view[0]['participants'])

    def test_atomic_and_revocation(self):
        self.ask['boards'].append('bother')
        with self.assertRaises(ValueError):self.submit()
        self.assertNotIn('portfolio_chat',pm.sprints.load(self.data))
        self.ask['boards'].pop()
        key=self.submit()
        state=pm.sprints.load(self.data)
        for b in state['boards'][:2]:
            b['execution']['messages'][key].update(reply='Yes',answered=pm.stamp())
        pm.pi.save_json(self.data,'sprints.json',state)
        self.store['teams']['beta']['paused']=True
        pm.pi.save_json(self.data,pm.authority.FILE,self.store)
        self.manager.process()
        self.assertFalse(self.calls)
        self.manager.portfolio(self.portfolio,dict(action='cancel',id=key))
        self.assertTrue(self.manager.portfolio(self.portfolio)['thread'][0]['cancelled'])

    def test_synthesis_requires_all_reports(self):
        data=dict(summary="Aligned",evidence=["First report","Second report"],next=["Check later"],sources=["a"])
        with self.assertRaises(ValueError):pm.assessment_result(data,['a','b'])
        data['sources'].append('b')
        self.assertEqual(pm.assessment_result(data,['a','b'])['evidence'],'First report Second report')

    def test_portfolio_sidebar_and_old_chat(self):
        key=self.submit()
        self.assertEqual(self.manager.portfolio(self.portfolio,view='new')['thread'],[])
        again=self.manager.portfolio(self.portfolio,dict(self.ask,token='b'*24),view='new')
        self.assertEqual(again['selected'],key)
        self.assertEqual(len(again['history']),1)
        self.assertEqual(again['thread'][0]['id'],key)
        state=pm.sprints.load(self.data)
        for i in range(65):
            state['portfolio_chat'][str(i)]=dict(question='Question '+str(i),at=pm.stamp(),teams={})
        pm.pi.save_json(self.data,'sprints.json',state)
        result=self.manager.portfolio(self.portfolio,view=key)
        self.assertEqual(len(result['history']),66)
        self.assertEqual([q['id'] for q in result['thread']],[key])
        self.assertNotIn('participants',result['history'][0])
        self.assertEqual(self.manager.portfolio(self.portfolio,view='unknown')['thread'],[])

    def test_forecast_requires_each_selected_board(self):
        self.ask['question']='Assess delivery confidence for Alpha and Beta'
        key=self.submit()
        state=pm.sprints.load(self.data)
        for b in state['boards'][:2]:
            b['execution']['messages'][key].update(reply='Under review',answered=pm.stamp())
        q=state['portfolio_chat'][key]
        ctx=pm.portfolio_context(state,key,q,self.portfolio)
        self.assertTrue(ctx['forecast_requested'])
        item=dict(confidence='Unknown',reason='Missing dates',capacity='Unknown',
                  recovery='PO to confirm dates',risks=[],decisions=[])
        result=dict(summary='Pending',evidence='Under review',next='Check dates',
                    sources=list(q['teams']),forecasts=dict(balpha=item))
        with self.assertRaises(ValueError):pm.assessment_result(result,q['teams'],ctx)
        result['forecasts']['bbeta']=dict(item,confidence='Medium',counts={'done':7})
        answer=pm.assessment_result(result,q['teams'],ctx)
        self.assertEqual(answer['forecasts']['bbeta']['counts'],dict(done=0,blocked=0,review=1,total=1))
        result['forecasts']['bbeta']['confidence']='95%'
        with self.assertRaises(ValueError):pm.assessment_result(result,q['teams'],ctx)

    def test_followup_restores_chat_and_isolates_each_po(self):
        import execution
        key=self.submit()
        state=pm.sprints.load(self.data)
        for b in state['boards'][:2]:
            b['execution']['messages'][key].update(reply='private '+b['team'],answered=pm.stamp())
        pm.pi.save_json(self.data,'sprints.json',state)
        self.manager.process()
        self.manager.process()
        follow=dict(self.ask,question="Who owns that?",token='e'*24,parent=key)
        for invalid in (dict(follow,boards=['bbeta']),dict(follow,parent='missing')):
            with self.assertRaises(ValueError):self.manager.portfolio(self.portfolio,invalid,view=key)
        view=self.manager.portfolio(self.portfolio,follow,view=key)
        child=view['selected']
        self.assertEqual([q['id'] for q in view['thread']],[key,child])
        self.assertEqual(len(view['history']),1)
        self.assertEqual(view['history'][0]['turns'],2)
        self.assertEqual(self.manager.portfolio(self.portfolio,follow,view=key)['selected'],child)
        reopened=pm.Manager(self.data,Inline()).portfolio(self.portfolio,view=key)
        self.assertEqual(reopened['thread'],view['thread'])
        self.assertEqual(reopened['selected'],child)
        state=pm.sprints.load(self.data)
        for b in state['boards'][:2]:
            payload=execution.payload(state,b['team'],dict(kind='sprint_chat',id=b['id'],version=child))
            self.assertEqual(payload['prior_turns'],[dict(question=self.ask['question'],your_reply='private '+b['team'])])
            self.assertTrue(payload['read_only'])
            self.assertFalse(payload['release'])
            b['execution']['messages'][child].update(reply='Owner',answered=pm.stamp())
        ctx=pm.portfolio_context(state,child,state['portfolio_chat'][child],self.portfolio)
        self.assertIn('No confirmed dependency',ctx['prior_turns'][0]['assessment'])
        self.assertNotIn('private beta',json.dumps(ctx['prior_turns']))
        with self.assertRaises(ValueError):
            self.manager.portfolio(self.portfolio,dict(follow,token='d'*24,question='Unrelated'),view=key)

    def test_forecast_history_names_and_simulations(self):
        key=self.submit()
        state=pm.sprints.load(self.data)
        self.portfolio['teams'][0].update(designed=True,named=[dict(name='Member 1',role='Ava'),dict(name='Member 2',role='Ava')])
        self.portfolio['teams'][1].update(designed=True,named=[dict(name='Member 1',role='Sam')])
        for b in state['boards'][:2]:
            x=b['execution']
            x['messages'][key].update(reply='Member 1 checked with Member 2',answered=pm.stamp())
            x['inbound']={'x':dict(text='Check '+b['team']+' secret=REMOVE')}
            x['decision_register']={'x':dict(ref='D-demo',state='simulated',events=[
                dict(detail='Member 1 approved for test',state='simulated',origin='Founder',at='2025')]),
                'y':dict(ref='D-open',state='open',events=[])}
        ctx=pm.portfolio_context(state,key,state['portfolio_chat'][key],self.portfolio)
        a=ctx['teams']['balpha']
        self.assertEqual(a['report'],'Ava checked with Ava · 2')
        self.assertEqual(ctx['teams']['bbeta']['report'],'Sam checked with Member 2')
        self.assertEqual([r['state'] for r in a['decision_history']],['simulated','open'])
        self.assertEqual(a['decision_history'][0]['events'][0]['origin'],'Founder')
        self.assertNotIn('REMOVE',json.dumps(ctx))
        self.assertNotIn('Check beta',json.dumps(a))
        self.assertEqual(state['boards'][0]['execution']['messages'][key]['reply'],'Member 1 checked with Member 2')
        result=dict(summary='Review',evidence='Record only',next='Confirm',sources=['balpha','bbeta'],
                    sections=[dict(title='Outstanding decisions',items=['Verify date']),dict(title='Empty',items=[])])
        self.assertEqual(pm.assessment_result(result,result['sources'],ctx)['sections'],result['sections'][:1])
