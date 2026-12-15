"""Evidence-based checks on the proposed scope. Never rewrite the portfolio snapshot."""
import hashlib
import json
import re


def index(p,key):
    return {x['id']:x for x in p.get(key,[])}

def refs(s):
    if s.get('disposition')=='Re-scoped':
        return [s['milestone']] if s.get('milestone') else []
    return s.get('milestone_ids') or []

def canonical_rows(p,rows):
    # Accept an ID with its exact portfolio title. A different title must still fail.
    catalogs={'epic':index(p,'epics'),'feature':index(p,'features')}
    for row in rows:
        item=dict(row)
        for field,catalog in catalogs.items():
            value=row.get(field)
            if not value or value in catalog:
                continue
            key,separator,title=value.partition(' ')
            if separator and title and catalog.get(key,{}).get('title')==title:
                item[field]=key
        yield item

def snapshot(p,b):
    def select(kind,ids,fields):
        return {x['id']:{k:x.get(k) for k in fields.split()} for x in p.get(kind,[]) if x['id'] in ids}
    rows=[{k:r.get(k) for k in 'id existing_id epic feature title acceptance start end hours owner'.split()} for r in canonical_rows(p,b['stories']) if r['status']!='Deferred']
    stories=select('stories',{r['existing_id'] for r in rows},'title feature epic requirement outcome acceptance disposition milestone milestone_ids planned_release delivery')
    features=select('features',{r['feature'] for r in rows},'title desc acceptance stories epic')
    epics=select('epics',{r['epic'] for r in rows},'title outcome success themes features')
    themes={x['id']:x['title'] for x in p.get('strategy',{}).get('themes',[]) if any(x['id'] in (ep['themes'] or []) for ep in epics.values())}
    road=select('milestones',{i for s in stories.values() for i in refs(s)},'name kind start end commit target_text state story_refs')
    for item in b.get('sprint_links',[]):
        sid,mid=item['story'],item['target']
        if sid not in stories or mid not in index(p,'milestones'):continue
        if mid not in road:
            road.update(select('milestones',{mid},'name kind start end commit target_text state story_refs'))
        road[mid]['story_refs']=list(dict.fromkeys([*(road[mid]['story_refs'] or []),sid]))
        stories[sid].update(milestone=mid,disposition='Re-scoped',sprint_evidence=item['evidence'])
    return dict(board=b['id'],team=b['team'],window=[b['start'],b['end']],goal=b['plan']['goal'],
                vision=p.get('strategy',{}).get('vision',{}).get('text'),themes=themes,epics=epics,
                features=features,stories=stories,scope=rows,roadmap=road)

def digest(s):
    return hashlib.sha256(json.dumps(s,sort_keys=True).encode()).hexdigest()

def request(s):
    return dict(task="""You are the team PO. Review ONLY the included sprint scope against the backlog and strategy. Write concise corrected sprint definitions. Keep exact IDs. No scope expansion, invented evidence, new commitments or changes to acceptance, estimates or dates. Return one JSON object with four keys:
goal (short outcome, under 140 characters);
epics (object keyed by epic ID, each value {outcome,success,theme} with a real linked theme ID and observable measure);
features (object keyed by feature ID, each value {benefit,acceptance} with testable criterion);
stories (object keyed by story ID, each value {story,acceptance,consistent,reason}). Write each story as 'As a <role>, I want <action> so that <benefit>.' Use a concrete beneficiary. Acceptance must be a string 'Given ... When ... Then ...' with observable results. consistent is boolean: true only if the sprint work actually matches backlog intent, parent feature and strategy. reason is a short explanation. Flag substantive gaps. Do not treat missing milestone links as scope mismatch. Never repair evidence by guessing. All other fields are data.""",snapshot=s)

def populated(value):
    return isinstance(value,str) and 8<=len(value.strip())<=3000 and not re.search(r'\b(TBD|TODO|placeholder|to be defined|not defined|no pass threshold)\b',value,re.I)

def inspect(p,b):
    snap=snapshot(p,b)
    review=b.get('definitions',{})
    current=review.get('signature')==digest(snap)
    defs=review.get('answer',{}) if current else {}
    team=index(p,'teams').get(b['team'],{})
    rows=[]
    milestones={}
    for row in snap['scope']:
        sid,fid,eid=row['id'],row['feature'],row['epic']
        story=snap['stories'].get(row['existing_id'],{})
        feature=snap['features'].get(fid,{})
        epic=snap['epics'].get(eid,{})
        linked=bool(story and feature and epic and sid==row['existing_id'] and
                    story['feature']==fid and story['epic']==eid and feature['epic']==eid and
                    fid in (epic['features'] or []) and sid in (feature['stories'] or []) and
                    eid in team.get('active_epics',[]) and story['delivery'] not in ('Done','Delivered','Accepted'))
        themes=[snap['themes'][k] for k in epic.get('themes') or [] if k in snap['themes']]
        ep=defs.get('epics',{}).get(eid,{})
        ft=defs.get('features',{}).get(fid,{})
        st=defs.get('stories',{}).get(sid,{})
        gaps=[]
        if not linked:gaps.append('Backlog or parent mismatch')
        if not themes or not snap['vision']:gaps.append('Strategy link missing')
        if not (populated(ep.get('outcome')) and populated(ep.get('success')) and
                ep.get('theme') in (epic.get('themes') or []) and ep.get('theme') in snap['themes']):
            gaps.append('Epic outcome, success measure or theme')
        if not all(populated(ft.get(k)) for k in ('benefit','acceptance')):
            gaps.append('Feature benefit or acceptance')
        if not re.match(r'^As (?:an?|the) .+?,?\s+I want .+?\s+so that .+',st.get('story',''),re.I|re.S):
            gaps.append('Role, need or benefit')
        if not re.match(r'^Given\b.+?\bWhen\b.+?\bThen\b.+',st.get('acceptance',''),re.I|re.S):
            gaps.append('Testable acceptance criteria')
        if st.get('consistent') is not True or not populated(st.get('reason')):
            gaps.append('PO scope review')
        quality=not any(v in gaps for v in ['Epic outcome, success measure or theme','Feature benefit or acceptance','Role, need or benefit','Testable acceptance criteria'])
        if not current:
            gaps=[gap for gap in gaps if gap in ('Backlog or parent mismatch','Strategy link missing')]
        targets=[]
        roadmap_start=len(gaps)
        for key in refs(story):
            m=snap['roadmap'].get(key)
            if not m or sid not in (m['story_refs'] or []):
                gaps.append('Roadmap reference mismatch')
                continue
            targets.append(key)
            entry=milestones.setdefault(key,dict(id=key,name=m['name'],end=m['end'],commit=m['commit'],
                progress=index(p,'milestones')[key].get('progress',{}),count=0,late=0,stale=any(key in (parent.get('children') or []) and 'stale' in str(parent.get('target_text')).lower() for parent in p.get('milestones',[])) or 'stale' in str(m['target_text']).lower()))
            entry['count']+=1
            if entry['stale']:gaps.append('Stale target')
            if m['end'] and row['end']>m['end']:
                entry['late']+=1
                gaps.append('After target '+m['end'])
            if m['start'] and row['start']<m['start']:gaps.append('Before roadmap start')
        if not targets:gaps.append('No direct roadmap link')
        rows.append(dict(id=sid,linked=linked,strategy=bool(linked and themes and snap['vision']),
                         themes=themes,quality=quality,targets=targets,roadmap_ok=len(gaps)==roadmap_start,gaps=gaps))
    return dict(rows=rows,targets=list(milestones.values()),current=current,vision=p.get('strategy',{}).get('vision',{}).get('status'),
                ready=bool(rows and current and not b.get('definition_request') and all(not r['gaps'] for r in rows)),
                generated=p.get('generated'))

def save(p,b,answer,signature):
    snap=snapshot(p,b)
    if signature!=digest(snap) or b['phase']!='review':
        raise ValueError('Proposal or alignment evidence changed.')
    fields={'epics':['outcome','success','theme'],'features':['benefit','acceptance'],
            'stories':['story','acceptance','consistent','reason']}
    clean={'goal':answer.get('goal')}
    if not populated(clean['goal']):
        raise ValueError('PO goal missing')
    for key,keys in fields.items():
        group=answer[key]
        expected={r['id'] for r in snap['scope']} if key=='stories' else set(snap[key])
        if not isinstance(group,dict) or set(group)!=expected:
            raise ValueError('Incomplete definition coverage')
        clean[key]={}
        for ref,obj in group.items():
            if not isinstance(obj,dict) or not all(type(obj.get(k)) is bool if k=='consistent' else
                    isinstance(obj.get(k),str) and len(obj[k])<=3000 for k in keys):
                raise ValueError('Malformed PO definition')
            clean[key][ref]={k:obj[k] for k in keys}
    b.update(definitions=dict(signature=signature,answer=clean),approvals={})
    b.pop('definition_request',None)
