"""Real file store and scheduler. Only terminal replies are scripted."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import refinement as r
import kanban

FINDING=dict(severity='P1',scope='acceptance',quote='When scanned',impact='Unauthorized check-in',
             correction='Bind the scan to the guest and remove example secrets')


class Board(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)
        pool=ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        roles=['Architect','Developer','QA','DevOps']
        self.team=dict(id='one',name='Hotel',named=[dict(name=n,role=n) for n in roles])
        self.p=dict(teams=[self.team,dict(self.team,id='two')],stories=[],features=[],epics=[],
                    strategy=dict(vision='Welcome guests',okrs=['Less waiting']))
        self.config=dict(po_terminal=dict(socket='fake'),engineering=dict(members={n:dict(socket='fake') for n in roles}))
        self.server=SimpleNamespace(scheduler_enabled=True,dispatcher=SimpleNamespace(pool=pool,service=dict(agents={'one':self.config})))
        self.calls=[]
        mock=patch.object(r.po_monitor,'ask',side_effect=self.ask)
        mock.start()
        self.addCleanup(mock.stop)
        self.responses=[
            dict(understanding='Arrivals',reasoning='No duplicate',duplicates=[]),
            dict(alignment='Aligned',reasoning='Less waiting',objectives=['Less waiting']),
            dict(title='Express arrival',business_case='Queues',mvp='One site',scope='Arrivals',kpis='Minutes',risks='Privacy'),
            dict(features=[dict(title=t,benefit='Save time',acceptance='Queue shorter') for t in ['QR','Email']]),
            dict(business_value=5,time_criticality=2,risk_reduction=3,job_size=2,reasoning='Small'),
            dict(stories=[dict(title='Show QR',story='As a guest I want to scan so that I can check in',acceptance='Given a booking When scanned Then check in',dependencies='None',enablers='None',owner='Developer',type='Story')]),
            dict(hours=3,complexity='Small',cost='GBP 30',assumptions='GBP 10/hr',reconciliation='Consensus'),
            dict(cleared=True,security='Checked',architecture='Checked',operations='Checked',governance='Checked',remediation=[]),
            dict(acceptance_clear=True,dependencies_resolved=True,feasible=True,testable=True,evidence='QA',gaps=[])]
    def ask(self,config,payload):
        self.calls.append(payload)
        if "Group equivalent findings" in payload["task"]:return dict(question="Confirm the intended wording.")
        if payload['recipient']!='PO':
            return dict(cleared=True,risks=[],advice='Feasible',hours=3,complexity='Small')
        return self.responses[next(i for i,s in enumerate(r.STAGES) if 'complete '+s+'.' in payload['task'])]
    def api(self,action='view',**kw):
        return r.api(self.server,self.data,self.p,dict(team='one',action=action,**kw))
    def create(self):
        return self.api('create',version=self.api()['version'],title='Faster check in',brief='For guests')['cards'][-1]
    def change(self,c,action,**kw):
        return self.api(action,id=c['id'],revision=c['version'],version=self.api()['version'],**kw)
    def drain(self):
        for _ in range(150):
            r.tick(self.server,self.data)
            for _,future in self.server.refinement_jobs.values():
                future.result()
            if not any(c['status'] in r.PENDING for c in self.api()['cards']):
                return self.api()['cards'][-1]
        self.fail('Queue did not drain')
    def test_epic_gate_and_replay(self):
        c=self.create()
        with self.assertRaises(ValueError):self.change(c,'move',target=1)
        for i in range(3):
            c=self.drain()
            self.assertEqual(c['status'],r.REVIEW)
            with self.assertRaises(ValueError):self.change(c,'approve',confirm=False)
            one=self.change(c,'approve',confirm=True)['cards'][0]
            with self.assertRaises(ValueError):self.change(c,'approve',confirm=True)
            if i<2:self.change(one,'move',target=i+1)
        self.assertEqual(one['kind'],'Epic')
        self.assertEqual(len(self.calls),3)
        self.assertEqual(len(r.load(self.data)['teams']['one']['planning_answers']),3)
        self.assertEqual(r.api(self.server,self.data,self.p,dict(team='two'))['cards'],[])
    def start_flow(self):
        self.create()
        for i in range(4):
            c=self.drain()
            self.assertEqual((c['stage'],c['status']),(i,r.REVIEW))
            row=self.change(c,'approve',confirm=True)['cards'][-1]
            if i<3:self.change(row,'move',target=i+1)
        self.assertEqual(row['stage'],4)
        self.assertEqual(row['status'],'Queued')

    def test_delivery(self):
        self.start_flow()
        self.drain()
        stories=[x for x in self.api()['cards'] if x['kind']=='Story']
        self.assertEqual(len(stories),2)
        self.assertTrue(all(x['flow']['percent']==100 and x['can_pull'] for x in stories))
        self.assertEqual(len(self.calls),38)
        self.assertEqual(len(r.load(self.data)['teams']['one']['planning_answers']),4)
        self.assertEqual(len(r.available(self.data,'one')),2)
        self.assertFalse(r.sp.load(self.data)['boards'])
        r.tick(self.server,self.data)
        self.assertEqual(len(self.calls),38)
        self.assertFalse(r.available(self.data,'two'))
        story=self.api()['cards'][-1]
        body=dict(team='one',kind='story',source=story['id'],action='preview')
        def kb(b):return kanban.api(self.server,self.data,self.p,b)
        p=kb(body)
        self.assertEqual(p['stories'][0]['title'],'Show QR')
        kb(dict(body,action='move',version=p['version'],digest=p['digest']))
        self.assertFalse(kb(body)['stories'])
        self.assertNotIn(story['id'],[x['id'] for x in self.api()['cards']])
        state=r.sp.load(self.data)
        state['kanban']['one']['items'][0]['status']='Done'
        r.pi.save_json(self.data,r.sp.FILE,state)
        self.assertNotIn(story['id'],[c['id'] for c in self.api()['cards']])
        self.assertEqual(self.api('alerts')['one']['ready'],1)
        self.assertTrue(self.api('history',id=story['id'])['history'])
    def test_restart(self):
        self.create()
        r.tick(self.server,self.data)
        self.server.refinement_jobs['one'][1].result()
        self.server.refinement_jobs={}
        self.assertEqual(self.drain()['status'],'Blocked')
        self.assertEqual(len(self.calls),1)
    def test_clarification_and_rules(self):
        self.api('settings',version=0,roles={},rules={'0':{'entry':'Customer','exit':'Benefit'}})
        self.create()
        standard=self.responses[0]
        self.responses[0]=dict(question='Who benefits?')
        c=self.drain()
        self.assertEqual(c['status'],r.INPUT)
        self.change(c,'revise',note='Guests')
        self.responses[0]=dict(standard,rules_met=False,rules_evidence='Missing benefit')
        self.assertEqual(self.drain()['status'],r.INPUT)
        self.assertEqual(self.calls[-1]['feedback'],'Guests')
    def test_denied(self):
        r.pi.save_json(self.data,r.authority.FILE,dict(teams={'one':dict(paused=True)}))
        self.create()
        self.assertEqual(self.drain()['status'],'Blocked')
        self.assertFalse(self.calls)
    def test_no_blind_retry_and_duplicate_detection(self):
        self.create()
        self.drain()
        self.create()
        c=self.drain()
        self.assertEqual(c['status'],r.INPUT)
        self.assertIn('Faster check in',c['proposal']['duplicates'])
        with self.assertRaises(ValueError):self.change(c,'approve',confirm=True)
        self.assertEqual(len(self.calls),2)

    def test_readiness_remediation_and_policy_change(self):
        self.start_flow()
        self.responses[7]['remediation']=[FINDING]
        c=self.drain()
        self.assertEqual(c['status'],r.INPUT)
        with self.assertRaises(ValueError):self.change(c,'approve',confirm=True)
        self.responses[7]['remediation']=[]
        self.change(c,'revise',note='Evidence supplied')
        self.responses[8]['testable']=False
        c=self.drain()
        self.assertEqual(c['status'],r.INPUT)
        self.assertIn('testable',c['message'])
        self.assertTrue(c['flow']['attention'])
        self.assertEqual(r.available(self.data,'one'),[])

    def test_strategy_and_stale_assessment(self):
        self.create()
        self.change(self.change(self.drain(),'approve',confirm=True)['cards'][0],'move',target=1)
        c=self.drain()
        self.api('strategy',version=self.api()['version'],revision=0,vision='New',outcomes='Welcome',okrs='Wait time')
        with self.assertRaises(ValueError):self.change(c,'approve',confirm=True)
        self.change(c,'revise',note='Apply new objectives')
        self.drain()
        self.assertEqual(self.calls[-1]['context']['strategy']['version'],1)

    def test_existing_backlog_is_live_and_does_not_dispatch(self):
        self.team['active_epics']=['e']
        self.p.update(epics=[dict(id='e',title='Hotel',kanban_state='Implementing')],
                      features=[dict(id='f',epic='e',title='Arrivals',stories=['a','b'])],
                      stories=[dict(id=x,feature='f',epic='e',title=x,delivery='Not started',acceptance='Observe')
                               for x in ['a','b']])
        sprint=dict(id='s',name='Sprint 1',team='one',stories=[
            dict(id='alias',existing_id='a',title='A',status='Done'),
            dict(id='b',title='B',status='Deferred')])
        kb=dict(team='one',id='k',items=[dict(id='b',title='B',status='Blocked',
            backlog_followups={'n':dict(id='n',title='Note',status='Open')})])
        state=dict(boards=[sprint],kanban={'one':kb})
        r.pi.save_json(self.data,r.sp.FILE,state)
        rows={x['source_id']:x for x in self.api()['cards']}
        self.assertEqual(set(rows),{'e','f','n'})
        self.assertEqual(rows['f']['progress']['total'],2)
        self.assertEqual(rows['f']['progress']['done'],1)
        self.assertEqual(r.api(self.server,self.data,self.p,dict(team='two'))['cards'],[])
        self.assertEqual(r.sp.load(self.data),state)
        self.assertFalse((self.data/r.FILE).exists())
        kb['items'][0]['status']='In QA'
        r.pi.save_json(self.data,r.sp.FILE,state)
        self.assertNotIn('In QA',[x['status'] for x in self.api()['cards']])
        kb['items'][0]['status']='Done'
        r.pi.save_json(self.data,r.sp.FILE,state)
        after={x['source_id']:x for x in self.api()['cards']}
        self.assertNotIn('b',after)
        self.assertIn('n',after)
        self.assertFalse(after['n']['can_pull'])
        self.assertFalse(self.calls)

    def test_initiative_merges_overlay_without_losing_unready_children(self):
        ready=dict(id='r',title='Existing',ready=True,story='A',acceptance='OK')
        feature=dict(id='f',title='Welcome',stories=[ready,dict(id='x',title='Pending')])
        epic=dict(id='e',title='Hotel',features=[feature])
        item=dict(team='one',stage='Needs refinement',epics=[epic])
        self.team['active_epics']=['e']
        self.p.update(epics=[epic],features=[dict(feature,epic='e')],
                      stories=[dict(ready,epic='e',feature='f')])
        r.pi.save_json(self.data,r.sp.FILE,dict(boards=[],initiatives=[item]))
        cards=self.api()['cards']
        self.assertEqual(len(cards),4)
        rows={x['source_id']:x for x in cards}
        self.assertEqual(rows['r']['stage'],9)
        self.assertTrue(rows['r']['can_pull'])
        self.assertEqual(rows['x']['stage'],5)
        self.assertFalse(self.calls)

    def test_derived_archive_reopens_and_never_closes_empty_parents(self):
        def row(key,kind,parent=None,status='Approved'):
            return dict(id=key,kind=kind,stage=5,status=status,parent=parent)
        epic=row('e','Epic')
        f=row('f','Feature','e')
        empty=row('empty','Feature','e')
        story=row('s','Story','f','Done')
        note=row('n','Follow-up','s','Open')
        rows=[epic,f,empty,story,note]
        r.hierarchy(rows)
        self.assertTrue(f['archived'])
        self.assertFalse(epic['archived'])
        self.assertFalse(empty['archived'])
        self.assertFalse(note['archived'])
        self.assertEqual([epic['lane'],f['lane']],[2,3])
        extra=row('x','Enabler','empty','Done')
        rows.append(extra)
        r.hierarchy(rows)
        self.assertTrue(epic['archived'])
        self.assertEqual(epic['progress'],dict(done=2,total=2,closed=2,features=2))
        story['status']='In review'
        r.hierarchy(rows)
        self.assertFalse(epic['archived'])
        self.assertFalse(f['archived'])
        self.assertEqual(epic['progress']['done'],1)
        story['status']='Done'
        rows.append(row('new','Story','f','Queued'))
        r.hierarchy(rows)
        self.assertFalse(f['archived'])
        self.assertFalse(epic['archived'])

    def test_reconcile_kanban_and_sprint_with_duplicate_overlay(self):
        feature=dict(id='f',title='Check-in',stories=[dict(id=x,title=x,story=x,ready=True) for x in ('a','b')])
        epic=dict(id='e',title='Arrivals',features=[feature])
        item=dict(team='one',stage='Ready for sprint',epics=[epic])
        self.team['active_epics']=['e']
        self.p.update(epics=[epic],features=[dict(feature,epic='e')],
                      stories=[dict(x,epic='e',feature='f') for x in feature['stories']])
        sprint=dict(id='sprint',name='Sprint',team='one',stories=[
            dict(id='alias',existing_id='a',title='A',status='Done')])
        kb=dict(id='board',team='one',items=[dict(id='b',title='B',status='In QA')])
        state=dict(initiatives=[item],boards=[sprint],kanban={'one':kb})
        def read(status):
            kb['items'][0]['status']=status
            r.pi.save_json(self.data,r.sp.FILE,state)
            before=(self.data/r.sp.FILE).read_bytes()
            view=self.api()
            self.assertEqual((self.data/r.sp.FILE).read_bytes(),before)
            return {x['source_id']:x for x in view['cards']},view['archive']
        rows,archive=read('In QA')
        self.assertEqual(rows['e']['progress']['done'],1)
        self.assertEqual(rows['f']['progress']['total'],2)
        self.assertTrue(rows['e']['defined'])
        self.assertEqual(len(archive),1)
        rows,archive=read('Done')
        self.assertFalse(rows)
        self.assertEqual(len(archive),4)
        rows,archive=read('Blocked')
        self.assertEqual(set(rows),{'e','f'})
        self.assertEqual(rows['e']['progress']['closed'],0)
        self.assertFalse(self.calls)

    def test_ready_only_exclusive_sprint_draft(self):
        self.team['active_epics']=['e']
        stories=[dict(id=n,title=n,ready=n!='early',acceptance='OK',story='Guest arrives') for n in ('a','b','early')]
        item=dict(team='one',stage='Needs refinement',epics=[dict(id='e',title='Hotel',features=[
            dict(id='f',title='Arrival',stories=stories)])])
        r.pi.save_json(self.data,r.sp.FILE,dict(boards=[dict(id='old',team='one',name='Old',stories=[
            dict(id='a',title='a',status='Deferred')])],initiatives=[item]))
        rows={x['source_id']:x for x in self.api()['cards']}
        self.assertEqual({k for k,x in rows.items() if x['lane']==9},{'a','b'})
        for k in ('early','e','f'):
            with self.assertRaises(ValueError):self.api('sprint_options',id=rows[k]['id'])
        w=dict(id='2099-01-01',name='Sprint 1',work_start='2099-01-01',end='2099-01-14',kind='Upcoming')
        def choices(k):return self.api('sprint_options',id=rows[k]['id'])['options'][0]
        def assign(k,opt):return self.api('assign_sprint',id=rows[k]['id'],sprint=w['id'],digest=opt['digest'])
        def preview(k):return kanban.api(self.server,self.data,self.p,dict(team='one',kind='story',source=k,action='preview'))
        self.assertFalse(preview('early')['stories'])
        with patch.object(r.sp,'planning_windows',return_value=[w]):
            stale=choices('b')
            first=assign('a',choices('a'))
            self.assertFalse(preview('a')['stories'])
            self.assertNotIn('a',[x['source_id'] for x in self.api()['cards']])
            with self.assertRaises(ValueError):assign('b',stale)
            self.assertEqual(assign('b',choices('b')),first)
        briefs=r.sp.load(self.data)['briefs']
        self.assertEqual(len(briefs),1)
        self.assertEqual([x['id'] for x in briefs[0]['backlog_scope']],['a','b'])
        self.assertTrue(briefs[0]['managed'])
        self.assertFalse(self.calls)

    def priorities(self):
        self.team.update(active_epics=['e'])
        self.p.update(epics=[dict(id='e',title='Hotel')],features=[dict(id='f',title='Arrivals',epic='e')],
            stories=[dict(id=k,title=k,epic='e',feature='f',acceptance='OK',ready=True,estimate=h,
                dependencies=deps) for k,h,deps in [('Foundation',32,''),('Quick',8,''),('Check in',8,'Foundation')]])
        return self.priority_rows()

    def priority_rows(self):
        return {x['source_id']:x for x in self.api()['cards']}

    def test_priority_dependencies_and_reopening(self):
        rows=self.priorities()
        self.assertEqual(rows['Check in']['lane'],8)
        self.assertEqual(rows['Check in']['ordering']['waiting'],['Foundation'])
        self.assertEqual(rows['Foundation']['ordering']['unlocks'],1)
        self.assertLess(rows['Foundation']['rank'],rows['Check in']['rank'])
        with self.assertRaises(ValueError):
            self.api('sprint_options',id=rows['Check in']['id'])
        with self.assertRaises(ValueError):
            kanban.api(self.server,self.data,self.p,dict(team='one',action='preview',kind='story',source='Check in'))
        kb=dict(id='kb',team='one',items=[dict(id='Foundation',status='Done',title='Foundation')])
        r.pi.save_json(self.data,r.sp.FILE,dict(boards=[],kanban={'one':kb}))
        self.assertEqual(self.priority_rows()['Check in']['lane'],9)
        kb['items'][0]['status']='Blocked'
        r.pi.save_json(self.data,r.sp.FILE,dict(boards=[],kanban={'one':kb}))
        self.assertEqual(self.priority_rows()['Check in']['lane'],8)
        self.assertFalse(self.calls)

    def test_priority_override_and_restore(self):
        rows=self.priorities()
        x=rows['Quick']
        def save(row,reset=False,size=20):
            return self.api('priority',id=row['id'],revision=row['ordering']['revision'],version=self.api()['version'],
                scores=dict(business_value=1,time_criticality=1,risk_reduction=1,job_size=size),
                reason='Defer until later',reset=reset)
        with self.assertRaises(ValueError):save(x,size=4)
        save(x)
        after=self.priority_rows()['Quick']
        self.assertEqual(after['ordering']['score'],.15)
        self.assertEqual(after['ordering']['basis'],'Founder')
        self.assertGreater(after['rank'],1)
        with self.assertRaises(ValueError):save(x)
        save(after,True)
        restored=self.priority_rows()['Quick']['ordering']
        self.assertEqual(restored['score'],x['ordering']['score'])
        self.assertEqual(len(restored['history']),2)
        self.assertEqual(r.sp.load(self.data)['boards'],[])
        self.assertFalse(self.calls)

    def test_priority_cycles_and_ambiguous_shorthand(self):
        self.priorities()
        self.p['stories'][0].update(dependencies='Check in')
        self.p['stories'][1].update(dependencies='Check')
        rows=self.priority_rows()
        self.assertTrue(rows['Foundation']['ordering']['cycle'])
        self.assertTrue(rows['Check in']['ordering']['cycle'])
        self.assertEqual(rows['Quick']['ordering']['suggestions'][0]['title'],'Check in')
        self.assertFalse(rows['Quick']['ordering']['waiting'])
        self.assertEqual(rows['Quick']['ordering']['pick'],1)

    def test_priority_estimates_and_objectives(self):
        x=self.priorities()['Quick']
        self.p['stories'][1]['estimate']=40
        changed=self.priority_rows()['Quick']
        self.assertLess(changed['ordering']['score'],x['ordering']['score'])
        self.api('strategy',version=self.api()['version'],revision=0,vision='Quick',outcomes='Quick',okrs='Quick',themes=[])
        self.assertGreater(self.priority_rows()['Quick']['ordering']['score'],changed['ordering']['score'])

    def test_automatic_pickup_obeys_dependency_and_permission(self):
        self.priorities()
        cfg=self.config
        board=dict(paused=False,items=[dict(status='Ready',automatic=True,acceptance='Yes',suggested='',id=k,owner='')
                                        for k in ('Check in','Quick','Foundation')])
        scores={key:dict(rank=n,ordering=dict(waiting=['Foundation'] if n==0 else []))
                for n,key in enumerate(('Check in','Foundation','Quick'))}
        self.assertIsNone(kanban.next_job(board,cfg,self.team,'deny','',scores))
        chosen=kanban.next_job(board,cfg,self.team,'ask','',scores)
        self.assertEqual((chosen[0]['id'],chosen[1]),('Foundation','Check'))
        board['items'][1]['first_pick']=True
        self.assertEqual(kanban.next_job(board,cfg,self.team,'ask','',scores)[0]['id'],'Quick')
        board['paused']=True
        self.assertIsNone(kanban.next_job(board,cfg,self.team,'ask','',scores))

    def test_security_veto_survives_positive_po_and_resumes_only_after_clearance(self):
        self.team['named'].append(dict(name='Officer',role='CSO'))
        self.config['engineering']['members']['Officer']=dict(socket='secure')
        self.start_flow()
        def ask(target,msg):
            if msg['recipient']=='Officer':
                return dict(advice='Review secret handling',cleared=False,risks=[FINDING])
            return self.ask(target,msg)
        with patch.object(r.po_monitor,'ask',side_effect=ask):
            c=self.drain()
        self.assertEqual((c['stage'],c['status'],c['flow']['reviewer']),(7,r.INPUT,'Officer'))
        self.assertIn('remove example secrets',c['proposal']['remediation'][0])
        self.assertFalse(r.available(self.data,'one'))
        self.assertFalse(any('complete Definition of Ready.' in x['task'] for x in self.calls))
        self.change(c,'revise',note='Recheck revised synthetic examples')
        self.drain()
        self.assertEqual(len(r.available(self.data,'one')),1)
        self.assertEqual(self.api('alerts')['one']['attention'],1)

    def test_no_implicit_clearance_or_invented_founder_approval(self):
        self.responses[7].pop('cleared')
        self.start_flow()
        c=self.drain()
        self.assertTrue(c['flow']['attention'])
        self.assertEqual(c['flow']['reviewer'],'QA')
        self.assertEqual(c['stage'],7)
        self.assertFalse(c['can_pull'])
        self.assertEqual(len(r.load(self.data)['teams']['one']['planning_answers']),4)
        self.assertFalse(any(x['by']=='Founder' for x in self.api('history',id=c['id'])['history'] if 'by' in x))

    def test_no_self_review_or_fallback_for_paused_security_officer(self):
        self.team['named'].append(dict(name='Officer',role='Security officer'))
        self.config['engineering']['members']['Officer']=dict(socket='secure',paused=True)
        self.start_flow()
        c=self.drain()
        self.assertTrue(c['flow']['attention'])
        self.assertIn('security reviewer',c['message'])
        with self.assertRaises(ValueError):
            r.participants(dict(roles={'Security':'Developer'}),self.team,self.config,7,'Developer')

    def test_unsafe_stories_stop_after_one_format_correction(self):
        self.responses[5]['stories'][0]['acceptance']='no test'
        self.start_flow()
        c=self.drain()
        self.assertEqual(c['status'],'Blocked')
        self.assertTrue(c['flow']['attention'])
        self.assertEqual(len([m for m in self.calls if 'complete Team refinement.' in m['task']]),4)
        self.assertFalse(r.available(self.data,'one'))

    def test_continuous_refinement_and_planning_memory(self):
        stories=[dict(self.responses[5]['stories'][0],id=k,title=k) for k in ('arrival','departure')]
        feature=dict(title='Reception',id='f',stories=stories)
        initiative=dict(id='i',team='one',stage='Needs refinement',epics=[dict(id='e',title='Hotel',features=[feature])])
        state=dict(boards=[],initiatives=[initiative])
        r.pi.save_json(self.data,r.sp.FILE,state)
        self.server.refinement_portfolio=self.p
        self.api('pause_queue',version=0,paused=True)
        r.tick(self.server,self.data)
        self.assertFalse(self.calls)
        self.api('pause_queue',version=1,paused=False)
        r.tick(self.server,self.data)
        self.server.refinement_jobs['one'][1].result()
        self.assertEqual(sum(bool(x.get('queue_parent')) for x in self.api()['cards']),2)
        original=self.ask
        attempts=[]
        def respond(t,msg):
            result=original(t,msg)
            if 'complete Team refinement.' in msg['task']:
                return dict(stories=[dict(stories[0],title=msg['board'],source_id=msg['board'])])
            if 'complete Definition of Ready.' in msg['task']:
                attempts.append(msg)
                if len(attempts)==1:return dict(result,dependencies_resolved=False,gaps=['Clarify sequence'])
            return result
        with patch.object(r.po_monitor,'ask',side_effect=respond):
            self.drain()
            n=len(self.calls)
            self.drain()
            self.assertEqual(len(self.calls),n)
        self.assertEqual(r.sp.load(self.data),state)
        self.assertEqual(len(r.available(self.data,'one')),2)
        self.assertEqual(len(attempts),3)
        self.assertIn(r.TECHNIQUES['sequence'],attempts[-1]['task'])
        self.assertEqual(r.advice({},dict(stage=8)),[])
        self.assertEqual(r.load(self.data)['teams']['one']['review_outcomes']['8'],[dict(method='sequence',passed=True)])

    def test_refinement_queue_respects_approval_and_allocation(self):
        story=dict(self.responses[5]['stories'][0],id='allocated')
        feature=dict(title='Reception',id='f',stories=[story])
        initiative=dict(id='i',team='one',stage='Needs refinement',epics=[dict(id='e',title='Hotel',features=[feature])])
        state=dict(boards=[],initiatives=[initiative],kanban={'one':dict(id='k',items=[dict(id='allocated',status='Ready')])})
        self.server.refinement_portfolio=self.p
        for stage in ('Needs refinement','Draft'):
            initiative['stage']=stage
            if stage=='Draft':state['kanban']={}
            r.pi.save_json(self.data,r.sp.FILE,state)
            r.tick(self.server,self.data)
            self.assertFalse(self.calls)
            self.assertFalse(r.load(self.data)['teams'])

    def test_founder_notifications_exclude_team_checks(self):
        self.assertTrue(r.founder_input(dict(stage=2,status=r.REVIEW)))
        self.assertFalse(r.founder_input(dict(stage=8,status=r.INPUT,proposal=dict(gaps=['Missing ID']))))
        self.assertTrue(r.founder_input(dict(stage=8,status=r.INPUT,proposal=dict(founder_decision=True))))
        self.assertTrue(r.founder_input(dict(stage=7,status=r.INPUT,resolution=dict(decisions=[dict(state='Open')]))))
        self.assertFalse(r.founder_input(dict(stage=7,status='Working')))

    def test_repair_an_invalid_estimate_without_reasking_other_contributors(self):
        self.start_flow()
        original=self.ask
        def reply(target,msg):
            result=original(target,msg)
            if 'complete Estimation.' in msg['task'] and not msg['feedback']:
                return dict(result,hours=0)
            return result
        with patch.object(r.po_monitor,'ask',side_effect=reply):self.drain()
        self.assertEqual(len(r.available(self.data,'one')),2)
        self.assertEqual(sum('complete Estimation.' in x['task'] for x in self.calls),4)
        self.assertEqual(sum('Assess Estimation' in x['task'] for x in self.calls),8)

    def test_no_routine_retry_of_founder_question(self):
        c=dict(stage=8,status=r.INPUT,proposal=dict(question='Change scope?',founder_decision=True))
        self.assertFalse(r.repair_input({},c,self.team,self.config,{},self.p))
        self.assertNotIn('run',c)

    def test_targeted_ready_consult_is_bounded_and_never_bypasses_gaps(self):
        self.start_flow()
        self.responses[8].update(gaps=['Need to reconcile ownership with planning evidence'])
        for _ in range(3):self.drain()
        calls=list(self.calls)
        for _ in range(5):r.tick(self.server,self.data)
        self.assertEqual(self.calls,calls)
        self.assertFalse(r.available(self.data,'one'))
        for c in r.load(self.data)['teams']['one']['cards']:
            if c['stage']==8:
                self.assertTrue(c['consulted'])
                self.assertEqual(set(c['responses']),{'Architect','Developer'})
                self.assertEqual(c['status'],r.INPUT)
                self.assertEqual(r.security_rounds(c),1)

    def test_ready_watch_is_scoped_and_requires_a_real_change(self):
        c=dict(stage=8,status=r.INPUT,routine_checks={'8':'earlier'},watch_ready={'other':'Planning'},
               proposal=dict(gaps=['Needs sibling']))
        board=dict(id='one',cards=[dict(id='other',stage=5)])
        state=dict(kanban={'two':dict(items=[dict(id='other',status='Done')])})
        self.assertIsNone(r.readiness_trigger(c,state,board))
        board['cards'][0].update(stage=9,ready_decision='verified')
        self.assertEqual(r.readiness_trigger(c,state,board),'dependency')
        c['dependency_recheck']=True
        self.assertIsNone(r.readiness_trigger(c,state,board))

    def test_busy_refinement_yields_to_another_feature(self):
        self.start_flow()
        with patch.object(r,'commission',side_effect=ValueError('Terminal busy')):
            r.tick(self.server,self.data)
            job=self.server.refinement_jobs['one'][1]
            self.assertIsInstance(job.exception(),ValueError)
            r.tick(self.server,self.data)
            r.tick(self.server,self.data)
            cards=self.api()['cards']
            self.assertEqual(sum(bool(c.get('retry_at')) for c in cards),1)
            self.assertEqual(sum(c['status']=='Working' for c in cards),1)

    def test_legacy_scope_once_no_duplicates(self):
        story=dict(self.responses[5]['stories'][0],id='legacy',priority='High')
        feature=dict(title='Arrival',id='f',stories=[story])
        initiative=dict(id='i',team='one',stage='Needs refinement',epics=[dict(id='e',title='Hotel',features=[feature])])
        state=dict(boards=[],initiatives=[initiative])
        r.pi.save_json(self.data,r.sp.FILE,state)
        row=next(x for x in self.api()['cards'] if x['kind']=='Feature')
        self.responses[5]['stories'][0]['source_id']='legacy'
        self.api('start_priority',version=0,id=row['id'],scope=row['start_scope'])
        with self.assertRaises(ValueError):self.api('start_priority',version=1,id=row['id'],scope=row['start_scope'])
        c=self.drain()
        self.assertEqual(c['stage'],9)
        self.assertEqual([x['id'] for x in self.api()['cards'] if x['kind']=='Story'],['legacy'])
        self.assertEqual(r.sp.load(self.data),state)
        view=kanban.api(self.server,self.data,self.p,dict(team='one',action='preview',source='legacy',kind='story'))
        self.assertEqual(view['stories'][0]['id'],'legacy')

    def test_existing_story_progress_is_independent(self):
        stories=[dict(self.responses[5]['stories'][0],id=k,title=t)
                 for k,t in [('a','Clarify'),('b','Show QR')]]
        feature=dict(title='Arrival',id='f',stories=stories)
        initiative=dict(id='i',team='one',stage='Needs refinement',epics=[dict(id='e',title='Hotel',features=[feature])])
        r.pi.save_json(self.data,r.sp.FILE,dict(boards=[],initiatives=[initiative]))
        row=next(x for x in self.api()['cards'] if x['kind']=='Feature')
        self.api('start_priority',version=0,id=row['id'],scope=row['start_scope'])
        self.responses[5]['stories'][0].update(source_id='b',type='Enabler',story='Investigate scanner limits')
        original=self.ask
        def review(target,payload):
            if payload['board']=='a' and payload['recipient']=='PO':
                return dict(question='Which device?')
            return original(target,payload)
        with patch.object(r.po_monitor,'ask',side_effect=review):
            self.drain()
        cards={c['id']:c for c in self.api()['cards']}
        self.assertEqual(cards['f']['lane'],3)
        self.assertEqual((cards['a']['status'],cards['a']['lane']),(r.INPUT,5))
        self.assertEqual((cards['b']['kind'],cards['b']['lane']),('Story',9))
        self.assertEqual(cards['b']['seed']['work_type'],'Enabler')
        self.assertNotEqual(cards['a']['flow'],cards['b']['flow'])
        self.assertFalse(any(c.get('flow_parent') for c in cards.values()))
        self.assertFalse(any('existing_stories' in p['context'] and p['board']=='f' for p in self.calls))

    def test_estimate_decimal_text_only(self):
        for text,expected in [('18',18),(' 62 ',62),('1.5',1.5)]:
            self.assertEqual(r.validate(6,dict(self.responses[6],hours=text),[])['hours'],expected)
        for bad in ['-2','1 to 3','18 hours','NaN','1e9',True,'0','1000001']:
            with self.assertRaises(ValueError):r.hours(bad)

    def correction_flow(self,resolved,split=False):
        self.responses[7].update(cleared=False,remediation=[FINDING,dict(FINDING,impact='Wrong guest')])
        requests=[]
        def respond(target,msg):
            if 'Group equivalent findings' in msg['task']:
                requests.append(msg)
                d=dict(groups=[dict(title='Guest binding',sources=[1,2])],
                       acceptance='Given a booking When scanned Then reject any other guest')
                if split:
                    if not msg['context']['decisions']:return dict(question='Split?')
                    d.update(companion=dict(title='Duplicate scan',story='As a guest I want safe retry so that I can resume',
                                acceptance='Given a booking When scanned twice Then reject duplicates',
                                decision_id=msg['context']['decisions'][0]['id']))
                return d
            if 'Independent security verification' in msg['task']:
                requests.append(msg)
                return dict(resolved=resolved,evidence='Checked binding',scope_preserved=True,
                            decisions_applied=True,rules_met=True)
            if 'remediation plan' in msg['task'] and 'catalogue' in msg['context']:
                return dict(answer='Split',actions=[dict(owner='QA',task='Check')],dependencies=[],
                            decisions=[dict(question='Should we split into two stories?',recommendation='Yes')])
            return self.ask(target,msg)
        with patch.object(r.po_monitor,'ask',side_effect=respond):
            self.start_flow()
            x=self.drain()
            if split:
                self.change(x,'review_security')
                x=self.drain()
                self.change(x,'decide_security',decision=x['resolution']['decisions'][0]['id'],outcome='Approved')
                x=self.drain()
        self.assertNotEqual(requests[-1]['recipient'],'PO')
        return x

    def test_focused_verification(self):
        x=self.correction_flow([2,1])
        self.assertEqual(x['stage'],9)
        self.assertIn('reject',x['seed']['acceptance'])
        self.assertTrue(x['results']['7']['cleared'])
        self.assertNotIn('planning_override',x)

    def test_partial_check_keeps_original(self):
        x=self.correction_flow([1])
        self.assertEqual((x['stage'],x['rounds'],x['status']),(7,1,r.INPUT))
        self.assertNotIn('reject',x['seed']['acceptance'])
        self.assertFalse(x['can_correct'])

    def test_approved_split_needs_fresh_sizing(self):
        x=self.correction_flow([1,2],True)
        self.assertEqual(x['stage'],6)
        self.assertNotIn('6',x['results'])
        self.assertFalse(x['can_pull'])
        self.assertEqual(x['related_story'],self.api()['cards'][-2]['id'])

    def risk_story(self):
        self.responses[7].update(cleared=False,remediation=[FINDING])
        self.start_flow()
        c=self.drain()
        self.assertEqual((c['stage'],c['status']),(7,r.INPUT))
        return c

    def test_risk_discussion_and_separate_planning_choices(self):
        c=self.risk_story()
        def respond(target,req):
            if 'latest founder question' in req['task']:return dict(answer='A reviewer needs evidence.')
            if 'remediation plan' in req['task'] and 'catalogue' in req['context']:
                return dict(answer='Two decisions',actions=[dict(owner='QA',task='Review evidence')],
                            dependencies=[],decisions=[dict(question=q,recommendation='Keep offline') for q in ('Scope?','Test plan?')])
            return self.ask(target,req)
        with patch.object(r.po_monitor,'ask',side_effect=respond):
            self.change(c,'discuss_security',note='What is missing?')
            x=self.drain()
            self.assertEqual(x['proposal'],c['proposal'])
            self.assertEqual(x['conversation'][-1]['text'],'A reviewer needs evidence.')
            self.change(x,'review_security')
            x=self.drain()
            first,second=x['resolution']['decisions']
            self.change(x,'decide_security',decision=first['id'],outcome='Approved')
            x=self.drain()
            self.assertEqual([d['state'] for d in x['resolution']['decisions']],['Approved','Open'])
            with self.assertRaises(ValueError):self.change(x,'decide_security',decision=first['id'],outcome='Approved')
            with self.assertRaises(ValueError):self.change(x,'resolve_security')
            self.change(x,'decide_security',decision=second['id'],outcome='Declined')
            x=self.drain()
            self.assertEqual((x['status'],x['stage']),(r.INPUT,7))
            self.assertEqual(x['resolution']['decisions'][1]['state'],'Declined')
            self.assertFalse(r.available(self.data,'one'))

    def test_risk_watch_rechecks_once_after_dependency(self):
        c=self.risk_story()
        other=next(z for z in self.api()['cards'] if z['kind']=='Story' and z['id']!=c['id'])
        plan=dict(answer='Waiting for review',actions=[dict(task='Check handoff',owner='QA')]*2,
                  decisions=[],dependencies=[other['id']])
        with patch.object(r.po_monitor,'ask',side_effect=lambda t,p:plan if 'catalogue' in p['context'] else self.ask(t,p)):
            self.change(c,'resolve_security')
            with self.assertRaises(ValueError):self.change(c,'resolve_security')
            x=self.drain()
            self.assertEqual(len(x['resolution']['actions']),1)
            self.assertEqual(x['status'],r.INPUT)
            count=len(self.calls)
            self.drain()
            self.assertEqual(count,len(self.calls))
            self.responses[7].update(cleared=True,remediation=[])
            self.change(other,'revise',note='Evidence attached')
            x=self.drain()
            self.assertEqual(x['stage'],9)
            self.assertEqual(len(r.available(self.data,'one')),2)

    def test_security_busy_keeps_prior_reviews(self):
        c=self.risk_story()
        self.change(c,'discuss_security',note='Who owns this?')
        with patch.object(r,'commission',side_effect=ValueError('Terminal busy')):
            r.tick(self.server,self.data)
            for _,f in self.server.refinement_jobs.values():f.exception()
            r.tick(self.server,self.data)
            x=self.api()['cards'][-1]
            self.assertEqual(x['responses'],c['responses'])
            self.assertEqual(x['status'],'Queued')
            self.assertIn('retry_at',x)
            r.tick(self.server,self.data)
            self.assertFalse(self.server.refinement_jobs)

    def test_only_high_priority_written_defects_stop_story_review(self):
        seed=self.responses[5]['stories'][0]
        for level in ('P0','P1'):
            risk=dict(FINDING,severity=level)
            self.assertTrue(r.story_findings(dict(cleared=True,risks=[risk]),'risks',seed)[0].startswith(level))
            with self.assertRaises(ValueError):
                r.story_findings(dict(cleared=False,risks=[dict(risk,quote='Missing quote')]),'risks',seed)
        other=[dict(FINDING,severity='P2'),dict(FINDING,severity='P3')]
        other.extend(dict(FINDING,scope=s) for s in ('implementation','trial','permission','delivery'))
        self.responses[7].update(cleared=False,remediation=other)
        self.start_flow()
        def answer(target,payload):
            if payload['recipient']!='PO' and 'P0 (critical)' in payload['task']:
                return dict(advice='Later only',cleared=False,risks=other)
            return self.ask(target,payload)
        with patch.object(r.po_monitor,'ask',side_effect=answer):
            c=self.drain()
        self.assertEqual(c['stage'],9)
        self.assertEqual(c['results']['7']['remediation'],[])
        self.assertTrue(c['results']['7']['cleared'])
        self.assertFalse(any('remediation_plan' in m['context'] for m in self.calls))

    def test_unclassified_review_does_not_clear(self):
        for risk in ('Legacy response',dict(FINDING,severity='unknown'),dict(FINDING,scope='other')):
            with self.assertRaises(ValueError):
                r.story_findings(dict(cleared=False,risks=[risk]),'risks',self.responses[5]['stories'][0])

    def test_three_round_limit_and_explicit_scoped_override(self):
        c=self.risk_story()
        for n in (2,3):
            self.change(c,'revise',note='Check wording')
            c=self.drain()
            self.assertEqual(c['rounds'],n)
        count=len(self.calls)
        for action,fields in [('resolve_security',{}),('revise',dict(note='Again')),
                              ('override_security',dict(confirm=False,note='Test')),
                              ('override_security',dict(confirm=True,note=' '))]:
            with self.assertRaises(ValueError):self.change(c,action,**fields)
        self.assertEqual(len(self.calls),count)
        self.responses[8]['testable']=False
        self.change(c,'override_security',confirm=True,note='Proceed to readiness with findings visible')
        x=self.drain()
        self.assertEqual((x['stage'],x['status']),(8,r.INPUT))
        self.assertFalse(x['results']['7']['cleared'])
        self.assertTrue(x['results']['7']['remediation'])
        self.assertTrue(r.planning_exception(x))
        self.assertFalse(x['can_pull'])
        self.assertFalse(r.planning_exception(dict(x,seed=dict(x['seed'],title='Changed'))))
        self.assertFalse(any(k['board']!=x['id'] for k in self.calls[count:]))
        self.assertEqual(self.calls[-1]['context']['planning_override']['by'],'Founder')
        with self.assertRaises(ValueError):self.change(c,'override_security',confirm=True,note='Duplicate')

    def test_third_round_minor_findings_advance_automatically(self):
        c=self.risk_story()
        self.change(c,'revise',note='Check again')
        c=self.drain()
        self.responses[7].update(cleared=False,remediation=[dict(FINDING,severity='P2')])
        self.change(c,'revise',note='Only followups remain')
        x=self.drain()
        self.assertEqual(x['stage'],9)
        self.assertNotIn('planning_override',x)
        self.assertEqual(r.security_rounds(r.sp.find(r.load(self.data)['teams']['one']['cards'],c['id'])),3)

    def test_override_ready_only_no_automatic_delivery(self):
        c=self.risk_story()
        self.change(c,'override_security',note='Inspect readiness only',confirm=True)
        x=self.drain()
        self.assertEqual(x['stage'],9)
        self.assertTrue(x['can_pull'])
        self.assertFalse(x['results']['7']['cleared'])
        self.assertFalse(r.sp.load(self.data).get('kanban'))

    def test_correct_prior_override_without_replaying_review(self):
        with patch.object(r,'correctable',return_value=False):
            c=self.risk_story()
            self.change(c,'override_security',note='Readiness only',confirm=True)
            x=self.drain()
        x=self.api()['cards'][-1];self.assertTrue(x['can_correct'])
        def respond(target,msg):
            if 'Group equivalent findings' in msg['task']:
                return dict(groups=[dict(title='Binding',sources=[1])],
                            acceptance='Given a booking When scanned Then reject mismatched guests')
            if 'Independent security verification' in msg['task']:
                return dict(resolved=[1],scope_preserved=True,decisions_applied=True,rules_met=True,evidence='Verified')
            return self.ask(target,msg)
        with patch.object(r.po_monitor,'ask',side_effect=respond):
            self.change(x,'correct_security')
            x=self.drain()
        self.assertTrue(x['results']['7']['cleared'])
        self.assertNotIn('planning_override',x)
        self.assertEqual(x['stage'],9)
        self.assertIn('mismatched',x['seed']['acceptance'])
