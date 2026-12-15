"""Local product backlog. Only the planner thread writes sprint state."""
from copy import deepcopy
import re

import pi_planning as pi
import sprints as sp
from sprints import require, uid

DRAFT = """As Product Owner, review the brief, team backlog, known architecture, strategy and team roles. Avoid duplicate work. Propose a prioritised product backlog, not a sprint. Highlight overlaps, assumptions and missing information in summary. Use one feature per distinct integration if requested. Return JSON:
{summary,epics:[{title,outcome,success,theme,features:[{title,benefit,acceptance,stories:[{title,story,acceptance,owner,priority,hours,dependencies,enablers}]}]}]}.
Use concise strings. theme is a supplied theme ID or null. owner must be an exact member key from roster. Its value describes the role. priority is High, Medium or Low. hours is a provisional positive whole number per story or null if unknown. dependencies and enablers are strings. Use 'As a <role>, I want <action> so that <benefit>' and observable 'Given ... When ... Then ...' acceptance. Keep titles under 150 characters and other strings under 600. Max 60 stories. No implementation."""
ESTIMATE = """Review your assigned stories for feasibility, prerequisites, dependencies and acceptance. Return JSON {estimates:[{id,hours,ready,dependencies_confirmed,note}]} once per supplied story ID. Positive whole hours or null. Use booleans and a short reason. If uncertain, mark false. Planning only."""
REVIEW = """As PO, review the engineering evidence, dependencies and enablers for each approved story. Return JSON {summary,checks:[{id,ready,note}]} for every story. Use booleans and short reasons. Require clear acceptance, feasible size and coordinated dependencies. No scope changes or sprint commitments."""


def rows(item):
    for epic in item.get('epics', []):
        for feature in epic['features']:
            for story in feature['stories']:
                yield epic, feature, story


def validate(reply, roster, themes):
    titles = set()
    def group(parent, field, limit):
        children = pi.rows(parent[field], limit)
        require(children, 'The PO left an empty backlog level.')
        return children

    def strings(obj, fields):
        return {k: pi.text(obj[k], 180 if k == 'title' else 900) for k in fields.split()}

    result = dict(summary=pi.text(reply['summary']), epics=[])
    for e in group(reply, 'epics', 12):
        theme = e.get('theme')
        require(theme is None or theme in themes, 'The strategy theme is unknown.')
        epic = dict(id=uid(), **strings(e, 'title outcome success'), themes=[theme] if theme else [], features=[])
        result['epics'].append(epic)
        for f in group(e, 'features', 30):
            feature = dict(id=uid(), **strings(f, 'title benefit acceptance'), stories=[])
            epic['features'].append(feature)
            for s in group(f, 'stories', 60):
                story = dict(id=uid(), **strings(s, 'title story acceptance owner priority dependencies enablers'))
                # Designed teams use stable member keys and human-readable roles.
                # A role is a valid alias only if the mapping is unambiguous.
                owner = story['owner']
                if owner not in roster:
                    matches = [name for name,role in roster.items() if role==owner]
                    require(len(matches)==1, 'Ask the PO to choose an enrolled engineer by exact member name.')
                    story['owner'] = matches[0]
                require(s['priority'] in ('High','Medium','Low'), 'Check story priorities.')
                require(re.match(r'^As (?:an?|the) .+?\s+I want .+?\s+so that .+', story['story'], re.I|re.S)
                        and re.match(r'^Given\b.+?\bWhen\b.+?\bThen\b.+', story['acceptance'], re.I|re.S),
                        'Ask the PO to correct story wording and acceptance criteria.')
                title = story['title'].casefold()
                require(title not in titles and len(titles)<60, 'Use up to 60 distinct stories.')
                titles.add(title)
                story['hours'] = sp.hours(s['hours']) if s.get('hours') is not None else None
                feature['stories'].append(story)
    return result


def checks(reply, key, stories):
    values = pi.rows(reply[key], 60)
    found = {r['id']:r for r in values}
    require(len(values)==len(found) and set(found)=={s['id'] for s in stories},
            'The reply did not cover the exact approved stories.')
    return found


def refinement_scope(item, ids):
    """Select pending stories only. Missing IDs must never mean the whole initiative."""
    selected = pi.rows(ids,60)
    require(selected and all(isinstance(k,str) for k in selected)
            and len(set(selected))==len(selected), 'Choose one or more distinct features.')
    scope = []
    for epic in item['epics']:
        features = []
        for feature in epic['features']:
            if feature['id'] in selected:
                pending = [s for s in feature['stories'] if not s.get('ready')]
                if pending:
                    features.append(dict(feature,stories=pending))
        if features:
            scope.append(dict(epic,features=features))
    require(sum(len(e['features']) for e in scope)==len(selected),
            'Choose available features from this initiative.')
    return scope


def commission(config, item, context, action):
    import po_monitor
    brief = item['brief']
    def ask(role, task, **fields):
        target = config['po_terminal'] if role is None else config['engineering']['members'].get(role)
        require(target and not target.get('paused'), 'Connect the assigned session first.')
        route = dict(target,role=role) if role else target
        return po_monitor.ask(dict(po_terminal=route), dict(team=item['team'],board='backlog-'+item['id'],
            version=item['version'],task=task,brief=brief,**fields))

    if action == 'discuss':
        reply = ask(None,'Answer the latest founder question about this backlog. Return JSON {answer} under 900 characters. No changes.',
                    backlog=item['epics'],conversation=item['messages'])
        return dict(messages=item['messages']+[dict(by='PO',text=pi.text(reply['answer']))])
    if action != 'refine':
        result = ask(None,DRAFT,context=context,previous=item.get('epics',[]),conversation=item['messages'])
        return dict(validate(result,context['roster'],context['themes']),stage='Review',refinement=None)

    epics = deepcopy(item['epics'])
    scope = refinement_scope(dict(epics=epics),context['features'])
    titles = [f['title'] for e in scope for f in e['features']]
    brief = 'Refine only the supplied stories for these features: '+', '.join(titles)
    stories = [s for _,_,s in rows(dict(epics=scope))]
    for owner in dict.fromkeys(s['owner'] for s in stories):
        assigned = [s for s in stories if s['owner']==owner]
        estimates = checks(ask(owner,ESTIMATE,stories=assigned),'estimates',assigned)
        for story in assigned:
            r = estimates[story['id']]
            hours = sp.hours(r['hours']) if r.get('hours') is not None else None
            story.update(estimate=hours,engineering=pi.text(r['note']),
                         confirmed=bool(hours and r.get('ready') is True and r.get('dependencies_confirmed') is True))
    reply = ask(None,REVIEW,epics=scope)
    reviewed = checks(reply,'checks',stories)
    for story in stories:
        r = reviewed[story['id']]
        story.update(ready=story['confirmed'] and r.get('ready') is True,review=pi.text(r['note']))
    return dict(epics=epics,refinement=dict(features=titles,summary=pi.text(reply['summary'])),
                stage='Ready for sprint' if all(s.get('ready') for _,_,s in rows(dict(epics=epics))) else 'Needs refinement')


def allocated(state, exclude=None):
    used = {s['id'] for b in state['boards'] for s in b['stories'] if s.get('status')!='Deferred'}
    for b in state.get('briefs',[]):
        if b['id']!=exclude and not b.get('board') and b.get('planning',{}).get('state')!='ended':
            used.update(s['id'] for s in b.get('backlog_scope',[]))
    return used


def select(state, team, ids):
    selected = pi.rows(ids,60)
    used = allocated(state)
    result = [dict(s,epic=e['id'],feature=f['id'],epic_title=e['title'],feature_title=f['title'])
              for item in state.get('initiatives',[]) if item['team']==team and item.get('busy')!='revise' and item['stage'] in ('Ready for sprint','Needs refinement')
              for e,f,s in rows(item) if s.get('ready') and s['id'] in selected and s['id'] not in used]
    require(result and len(result)==len(selected),'Choose available, refined stories from this team.')
    return result


def bind(brief, body):
    scope = {s['id']:s for s in brief.get('backlog_scope',[])}
    if not scope or body['action']=='sprint_wait':
        return
    draft = body['action']=='sprint_draft'
    items = pi.rows(body['stories' if draft else 'work'],60)
    ids = {s.get('existing_id') for s in items}
    require(items and len(ids)==len(items) and ids==scope.keys(),
            'Keep the selected backlog IDs. Record deferrals explicitly.')
    for row in items:
        source = scope[row['existing_id']]
        require(all(row[k]==source[k] for k in ('title','acceptance')), 'Use approved story titles and acceptance verbatim.')
        row.update(epic=source['epic'],feature=source['feature'])


def overlay(data, portfolio):
    """Add approved records to planning context without editing the generated snapshot."""
    for item in sp.load(data).get('initiatives',[]):
        if item['stage'] not in ('Ready for sprint','Needs refinement'):
            continue
        team = next((t for t in portfolio['teams'] if t['id']==item['team']),None)
        if not team:
            continue
        for e in item['epics']:
            if not any(s.get('ready') for f in e['features'] for s in f['stories']):
                continue
            team['active_epics'].append(e['id'])
            ready_features = [f for f in e['features'] if any(s.get('ready') for s in f['stories'])]
            portfolio['epics'].append(dict(e,features=[f['id'] for f in ready_features]))
            for f in ready_features:
                portfolio['features'].append(dict(f,epic=e['id'],desc=f['benefit'],stories=[s['id'] for s in f['stories'] if s.get('ready')]))
                for s in f['stories']:
                    if not s.get('ready'):
                        continue
                    portfolio['stories'].append(dict(s,epic=e['id'],feature=f['id'],requirement=s['story']))
    return portfolio


def finish(server,data):
    jobs = getattr(server,'initiative_jobs',{})
    for key,(version,future) in list(jobs.items()):
        if not future.done():
            continue
        state = sp.load(data)
        item = sp.find(state['initiatives'],key)
        if item['version']==version and item.get('busy'):
            try:
                result = future.result()
            except Exception as error:
                result = dict(error=str(error) if type(error) is ValueError
                              else 'No complete answer. Check paired sessions and retry.')
            item.update(result,busy=None,version=version+1)
            pi.save_json(data,sp.FILE,state)
        del jobs[key]


def api(server,data,portfolio,body):
    if not hasattr(server,'initiative_jobs'):
        server.initiative_jobs = {}
    finish(server,data)
    state = sp.load(data)
    items = state.setdefault('initiatives',[])
    action = body.get('action')
    for item in items:
        if item.get('busy') and item['id'] not in server.initiative_jobs:
            item.update(busy=None,error='Planner restarted. Check the last request before retrying.')
    if action:
        team = pi.model_team(portfolio,body['team'])
        if action=='save' and not body.get('id'):
            item = dict(id=uid(),team=team['id'],version=0,stage='Draft',messages=[],epics=[])
            items.insert(0,item)
        else:
            item = sp.find(items,body['id'])
            require(item['team']==team['id'] and item['version']==body['version'] and not item.get('busy'),
                    'This initiative changed. Refresh Backlog.')
        allowed = {'Draft':('save','generate'),'Review':('approve','reject','revise','discuss'),
                   'Approved':('refine','revise','discuss'),'Needs refinement':('refine','revise','discuss')}
        require(action in allowed.get(item['stage'],()),'This action is unavailable at this stage.')
        item.update(version=item['version']+1,error=None)
        if action=='save':
            item.update(title=pi.text(body['title'],150),brief=pi.text(body['brief'],3000))
        elif action in ('approve','reject'):
            item.update(stage='Approved' if action=='approve' else 'Rejected',decision_at=pi.now())
        else:
            if action=='revise':
                taken = allocated(state)
                require(not any(s['id'] in taken for _,_,s in rows(item)),
                        'Selected stories are locked. Create a follow-up initiative for new scope.')
            dispatcher = getattr(server,'dispatcher',None)
            config = dispatcher and dispatcher.service['agents'].get(item['team'])
            require(config and config.get('po_terminal') and not config.get('paused')
                    and not config['po_terminal'].get('paused'),'Connect this team’s PO in Settings first.')
            import team_capacity
            roster = {p['name']:p['role'] for p in team_capacity.roster(team,config) if p['status']=='Enrolled'}
            require(roster,'Pair an engineering session for this team first.')
            context = sp.team_context(portfolio,team,pi.read_runs(data),dict(events=[]))
            context['other_initiatives'] = [dict(title=x['title'],stage=x['stage'],
                stories=[s['title'] for _,_,s in rows(x)]) for x in items
                if x['team']==team['id'] and x['id']!=item['id'] and x['stage'] not in ('Rejected','Draft')]
            context['initiative'] = item['title']
            strategy = portfolio.get('strategy',{})
            context.update(roster=roster,mission=team.get('mission'),vision=strategy.get('vision'),
                           themes={t['id']:t['title'] for t in strategy.get('themes',[])})
            if action in ('revise','discuss'):
                item['messages'].append(dict(by='You',text=pi.text(body['message']),action=action))
            if action=='refine':
                context['features'] = body.get('features',[])
                scope = refinement_scope(item,context['features'])
                require(all(s['owner'] in roster for _,_,s in rows(dict(epics=scope))),'Ask the PO to revise missing assignments.')
            item['busy']=action
            pi.save_json(data,sp.FILE,state)
            future = dispatcher.pool.submit(commission,deepcopy(config),deepcopy(item),context,action)
            server.initiative_jobs[item['id']] = (item['version'],future)
        if not item.get('busy'):
            pi.save_json(data,sp.FILE,state)
    return dict(items=items,allocated=sorted(allocated(state)))
