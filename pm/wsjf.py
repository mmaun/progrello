"""Pure, team-scoped planning projection. No approvals, writes or agent calls."""
from collections import defaultdict
import math
import heapq
import re
import authority

SCALE=(1,2,3,5,8,13,20)
FIELDS=('business_value','time_criticality','risk_reduction','job_size')


def valid(scores):
    return isinstance(scores,dict) and all(type(scores.get(k)) in (int,float) and scores[k] in SCALE for k in FIELDS)


def bucket(hours):
    return next((x for x in SCALE if hours<=8*x),20)


def norm(value):
    return ' '.join(str(value).casefold().split())


def source(row):
    return row.get('source_id') or row['id']


def facts(row):
    return row.get('details') or row.get('seed') or {}


def effort(row):
    data=facts(row)
    for n in ((row.get('results',{}).get('6') or {}).get('hours'),data.get('estimate'),data.get('hours')):
        if type(n) in (float,int) and 0<n<1e7 and math.isfinite(n):
            return n
    return 0


def links(stories):
    """Only explicit IDs and unique full titles are hard links. Never guess from a substring."""
    names=defaultdict(set)
    for key,row in stories.items():
        names[norm(row['title'])].add(key)
        names[norm(key)].add(key)
    graph={k:set() for k in stories}
    notes=defaultdict(list)
    for key,row in stories.items():
        deps=facts(row).get('dependencies') or []
        if not isinstance(deps,list):deps=[deps]
        for value in deps:
            if isinstance(value,dict):value=value.get('id') or value.get('title') or value
            for part in re.split(r'[;\n]|,(?!\S)',str(value)) if not names.get(norm(value)) else [value]:
                token=norm(part).strip(' .')
                if token in ('','none','no dependencies','n/a','unknown dependency: none','-'):continue
                ids=names.get(norm(part)) or names.get(token,set())
                if len(ids)==1:graph[key].update(ids)
                else:notes[key].append(str(part).strip())
    # Shorthand is useful for ordering proposals, never for enforcing a hold.
    index=defaultdict(set)
    def words(text):
        return set(re.findall(r'\w+',norm(text)))-{'story','stories','the','and','for','all','a','of','to','on'}
    for key,row in stories.items():
        for token in words(row['title']):index[token].add(key)
    suggested=defaultdict(dict)
    for key,parts in notes.items():
        for part in parts:
            terms=words(part)
            if not terms:continue
            candidates=set.intersection(*(index[t] for t in terms))-{key}
            if len(candidates)==1:
                suggested[key][part]=next(iter(candidates))
    return graph,notes,suggested


def calculate(rows,board,strategy):
    open_rows=[x for x in rows if not x.get('archived')]
    stories={source(x):x for x in rows if x['kind'] in ('Story','Enabler')}
    features={x['id']:x for x in open_rows if x['kind']=='Feature'}
    active={k:x for k,x in stories.items() if not x.get('archived')}
    graph,notes,suggestions=links(stories)
    children=defaultdict(list)
    reverse=defaultdict(set)
    possible=defaultdict(set)
    for k,x in active.items():
        for candidate in suggestions[k].values():
            if candidate in active:possible[candidate].add(k)
        graph[k].intersection_update(active)
        children[x.get('parent')].append(x)
        for parent in graph[k]:reverse[parent].add(k)
    overrides=board.get('priorities',{})
    logs=board.get('priority_log',{})
    strategy_words=set(re.findall(r'\w{5,}',norm([strategy.get(k) for k in ('okrs','outcomes','themes','vision')])))
    def score(x,items):
        ident=source(x)
        approved=x.get('results',{}).get('4')
        proposed=x.get('proposal') if x.get('stage')==4 else None
        raw=approved or proposed or facts(x).get('wsjf_inputs')
        override=overrides.get(x['id'])
        basis='Founder' if override else 'PO' if valid(raw) else 'Provisional'
        effort_list=[effort(r) for r in items]
        hours=sum(effort_list) if effort_list and all(effort_list) else 0
        unlocks=set().union(*(reverse[source(r)] for r in items))
        if x['kind']=='Feature':unlocks.difference_update(source(r) for r in items)
        related=set().union(*(possible[source(r)] for r in items))-unlocks
        rank=max([{'high':8,'medium':5,'low':3}.get(norm(r.get('priority')),0) for r in [x,*items]]+[0])
        match=sorted(set(re.findall(r'\w{5,}',norm(x['title']+' '+str(facts(x).get('benefit',''))))) & strategy_words)
        if override:
            factors=override['scores']
            reason=override['reason']
        elif valid(raw):
            factors={k:raw[k] for k in FIELDS}
            reason=raw.get('reasoning') or 'PO estimate'
            if hours:
                factors['job_size']=bucket(hours)
                reason+=' · Size updated from recorded effort.'
        else:
            # Deliberately neutral where the legacy backlog has no economics.
            risk=8 if unlocks else 5 if related else 3
            if x['kind']=='Enabler' or facts(x).get('risks'):risk=max(risk,8)
            factors=dict(business_value=(next((v for v in SCALE if v>rank),20) if rank and match else rank or (8 if match else 5)),time_criticality=3,
                         risk_reduction=risk,job_size=bucket(hours) if hours else 5)
            reason=('Value from recorded priority.' if rank else 'Value from a strategy term match.' if match else 'No recorded value. Assumed 5.')
            if rank and match:reason+=' One scale step added for strategy overlap.'
            reason+=' Urgency assumed 3. '+('Unlocks other work or reduces recorded risk.' if risk==8 else
                     'Opportunity estimated from possible dependency links.' if related else 'Risk reduction assumed 3.')
            if not hours:reason+=' Size assumed 5 until estimates arrive.'
        cost=sum(factors[k] for k in FIELDS[:3])
        p=dict(factors=factors,score=round(cost/factors['job_size'],3),basis=basis,reason=reason,
               hours=hours,unlocks=len(unlocks),strategy_terms=match[:5],history=logs.get(x['id'],[]),
               waiting=[],unlinked=[],cycle=False)
        if basis=='PO':
            baseline=x.get('baseline') or (x.get('context') or {}).get('strategy') or {}
            p['review_strategy']=bool(strategy.get('version',0) and
                strategy.get('version')!=x.get('score_strategy',baseline.get('version')))
        x['ordering']=p
        return p
    for key,x in features.items():score(x,children[key])
    for n,x in enumerate(sorted(features.values(),key=lambda r:(-r['ordering']['score'],source(r))),1):
        x['rank']=n
    for k,x in active.items():
        p=score(x,[x])
        parent=features.get(x.get('parent'),{}).get('ordering',{})
        p['feature_score']=parent.get('score')
        p['waiting']=sorted(active[d]['title'] for d in graph[k])
        p['unlinked']=[t for t in notes[k] if t not in suggestions[k]]
        p['suggestions']=[dict(note=t,title=stories[i]['title'],done=bool(stories[i].get('archived')))
                          for t,i in suggestions[k].items()]
        p['blocked']=(x.get('delivery') or x['status'])=='Blocked'
        p['possible_wait']=any(i in active for i in suggestions[k].values())
        # Blend only for pickup. Display WSJF itself unchanged.
        p['pickup']=round(.6*p['score']+.4*parent.get('score',p['score']),4)
        p['effective']=p['pickup']
    # Propagate the urgency of dependent work backwards, then order eligible
    # roots. The residual set comprises cycles and work downstream of cycles.
    degree={k:len(graph[k]) for k in active}
    roots=[k for k,n in degree.items() if not n]
    walk=[]
    while roots:
        k=roots.pop()
        walk.append(k)
        for child in reverse[k]:
            degree[child]-=1
            if not degree[child]:roots.append(child)
    for k in reversed(walk):
        p=active[k]['ordering']
        if p['blocked']:continue
        for parent in graph[k]:
            q=active[parent]['ordering']
            q['effective']=max(q['effective'],p['effective'])
    def key(k):
        p=active[k]['ordering']
        return (p['blocked'],p['possible_wait'] and not active[k].get('can_pull'),-p['effective'],-p['unlocks'],p['factors']['job_size'],k)
    # A high score must never put a dependent ahead of its prerequisites.
    outstanding={k:len(graph[k]) for k in active}
    queue=[key(k) for k,n in outstanding.items() if not n]
    heapq.heapify(queue)
    ranked=[]
    while queue:
        k=heapq.heappop(queue)[-1]
        ranked.append(k)
        for dependent in reverse[k]:
            outstanding[dependent]-=1
            if not outstanding[dependent]:
                heapq.heappush(queue,key(dependent))
    ranked.extend(sorted((k for k in active if outstanding[k]),key=key))
    for n,k in enumerate(ranked,1):
        x=active[k]
        x['rank']=n
        x['ordering']['cycle']=bool(degree[k])
    for x in [*features.values(),*active.values()]:
        x['ordering']['revision']=authority.digest([x['id'],x['ordering'],strategy.get('version')])
    return {source(x):x for x in [*features.values(),*active.values()]}


def ready(rows):
    available=[x for x in rows if x.get('lane')==9 and x.get('can_pull') and x.get('ordering')]
    for n,x in enumerate(sorted(available,key=lambda r:r['rank']),1):
        x['ordering']['pick']=n
