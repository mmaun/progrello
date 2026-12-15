"""Build the local dashboard. Seed only a missing portfolio with fictional data."""
from pathlib import Path
import sys,json,os
from datetime import date,timedelta
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'pm'))
import build

def example():
    today=date.today()
    source=dict(status='example',sources=[],basis='Fictional example')
    progress=dict(total=1,delivered=0,merged=0,in_progress=0,unit='stories',label='One example story',pct=0)
    approval=dict(state='Proposed',sources=[])
    health=dict(value='Unknown')
    stream=dict(id='stream',name='Booking service',summary='Book a room',purpose='Find and reserve a free room',themes=['access'],
                products=['rooms'],flow=dict(trigger='Request',outcome='Room booked',icon='box',label='Reservation',sources=[],
                steps=[dict(name=n,detail=n) for n in ('Find dates','Check rooms','Confirm booking')]),**source)
    epic=dict(id='booking',title='Self-service room booking',type='business',themes=['access'],vs=['stream'],products=['rooms'],
              programmes=['studio'],outcome='Visitors can book a room independently',features=['search'],milestones=['pilot'],
              approval=approval,approval_state='Proposed',kanban_state='Reviewing',priority_rank=1,hypothesis=dict(text='Self-service reduces waiting',status='example'),benefit=dict(text='Faster booking'),mvp='Room finder',success='Choose an available room',priority=dict(value='High',status='example'),
              health=health,progress=progress,kanban=dict(basis='Example'),business_case_view=[],business_case_missing=[],
              story_count=1,task_count=0,dependencies=[],documents=[],sources=[],session_summary=dict(total=0,recent=[],claude=0,codex=0,automated=0))
    feature=dict(id='search',epic='booking',title='Room availability',type='business',desc='Find a free room',product='rooms',
                 vs='stream',original_ids=[],stories=['date'],milestones=['pilot'],approval=approval,rollup=dict(progress,delivery="Not started"),
                 health=health,acceptance=[],dependencies=[],kanban='Reviewing')
    story=dict(id='date',original_id='date',title='Find rooms by date',epic='booking',feature='search',programme='studio',
               requirement='As a visitor, I want to see free rooms so that I can choose a time.',acceptance=['Only rooms free at the chosen time appear.'],
               approval='Proposed',delivery='Not started',type='story',health='Unknown',task_ids=[],evidence=[],evidence_total=0,
               source={},sessions=[],milestone_ids=['pilot'],pull_requests=[],test_evidence=[],deployment_evidence=[],review_evidence=[])
    m=dict(id='pilot',name='Booking pilot',kind='Milestone',start=today.isoformat(),end=(today+timedelta(days=28)).isoformat(),
           progress=progress,story_refs=['date'],epics=['booking'],state='Proposed',commit='Proposed',sources=[])
    team=dict(id='studio',name='Studio · Demo',active_epics=['booking'],completed_epics=[],workspace=[],roster={},
              named=[dict(name=n,role=r,basis='example',agent='example') for n,r in [('Alex','Product Owner'),('Sam','Engineer')]])
    unknown=dict(status='Unknown',reason='No history yet',items=[])
    portfolio = dict(today=today.isoformat(),enterprise=dict(name='Example'),portfolio=dict(name='Demo · Community rooms'),
        strategy=dict(vision=dict(text='Make rooms easy to book',**source),themes=[dict(id='access',title='Access',**source)],
                      constraints=[],outcomes=[],okrs=unknown,success_measures=unknown),
        products=[dict(id='rooms',name='Room finder',vs='stream')],epics=[epic],features=[feature],stories=[story],
        teams=[team],tasks=[],value_streams=[stream],operational_value_streams=[dict(stream,id='reserve',development_streams=['stream'])],
        milestones=[m],flow=dict(boundary='Example',load=dict(total=0,by_state={}),velocity=dict(deployed=[],merged=[],total_deployed=0,total_merged=0),
        flow_time=dict(unknown,n=0,median=None),blocked=unknown,ageing=unknown,distribution=dict(by_type={}),efficiency=unknown,
        predictability=unknown,planned_vs_actual=unknown),
        exceptions={k:[] for k in 'decisions signals curated dynamic missing_completion unauthorised overdue risks technical_aggregate'.split()},
        inbox=[],approvals=[],kanban_transitions=[])

    # All records below are fictional and only seeded in a new workspace.
    examples = [
        ("booking", "Self-service room booking", "search", "Room availability", "On track", 2, [
            ("date", "Find rooms by date", "see rooms available on my chosen day", "I can plan a visit"),
            ("size", "Filter by group size", "filter by capacity", "everyone has a seat"),
            ("reserve", "Reserve a time", "hold an available time", "another group cannot book it")]),
        ("accessibility", "Accessible venues", "facilities", "Access information", "At risk", 1, [
            ("entrance", "Show step-free access", "see accessible entrances", "I can choose a suitable building"),
            ("directions", "Show accessible routes", "view a step-free route", "I can reach the room")]),
        ("changes", "Flexible reservations", "cancel", "Booking changes", "On track", 0, [
            ("cancel-slot", "Cancel a reservation", "release my slot", "another group can use it"),
            ("move", "Move to another day", "change the booking date", "I can keep my reservation")])]
    portfolio.update(epics=[],features=[],stories=[],generated=today.isoformat())
    team['active_epics'] = []
    m.update(epics=[],story_refs=[])
    for rank,(eid,title,fid,feature_title,status,done,items) in enumerate(examples,1):
        team['active_epics'].append(eid)
        m['epics'].append(eid)
        ids=[item[0] for item in items]
        m['story_refs'].extend(ids)
        measure=dict(progress,total=len(items),delivered=done,in_progress=1,
                     label=f"{done} of {len(items)} stories accepted",pct=round(100*done/len(items)))
        condition=dict(value=status)
        state=dict(state="Approved",scope="Booking pilot",basis="Fictional demo",sources=[])
        portfolio['epics'].append(dict(epic,id=eid,title=title,features=[fid],priority_rank=rank,
            approval=state,approval_state="Approved",health=condition,progress=measure,kanban_state="Implementing",
            outcome=items[0][3].replace("I can","Visitors can"),success=f"All {len(items)} stories accepted",
            mvp=feature_title,story_count=len(items),hypothesis=dict(text=items[0][2],status="example"),
            benefit=dict(text=items[0][3])))
        portfolio['features'].append(dict(feature,status="example",id=fid,epic=eid,title=feature_title,stories=ids,desc=title,
            approval=state,health=condition,kanban="Implementing",rollup=dict(measure,delivery="In progress")))
        for i,(sid,label,need,benefit) in enumerate(items):
            delivery="Accepted" if i<done else "In progress" if i==done else "Not started"
            portfolio['stories'].append(dict(story,id=sid,original_id=sid,epic=eid,feature=fid,title=label,
                approval=state,delivery=delivery,health=status,
                requirement=f"As a visitor, I want to {need} so that {benefit}.",
                acceptance=[f"With a valid booking date, the visitor can {need}."]))
    m.update(progress=dict(progress,total=7,delivered=3,in_progress=3,pct=43,label="3 of 7 accepted"),state="In progress")
    portfolio['exceptions']['risks']=[dict(epic="accessibility",title="Step-free routes need verification",
        risk="The venue manager needs to confirm the lift route before the pilot.",sources=[])]
    portfolio['flow']['load']=dict(total=4,by_state={"In progress":3,"Not started":1})
    return portfolio

def main():
    os.umask(0o077)
    data=ROOT/'data'
    data.mkdir(exist_ok=True)
    file=data/'portfolio.json'
    if not file.exists():
        with file.open('x') as out:json.dump(example(),out,indent=2)
    build.main()

if __name__=='__main__':
    main()
