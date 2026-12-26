"""Local, replaceable projections of planning and delivery records. No agent or network calls."""
from collections import defaultdict, Counter
from datetime import datetime, timezone
from contextlib import closing
import hmac
import json
import re
import sqlite3

import authority
import decision_sync
import sprints

# Closed vocabulary: never turn source prose into instructions or retain a raw dialogue.
TOPICS = {
    'approval':r'authori[sz]|approv|permission|founder go',
    'delivery':r'hand.?off|hand.?over|relay|acknowledg|receipt|deliv|did not receive',
    'access':r'access|permission|keychain|authenticat|role binding',
    'security':r'secur|credential|token|secret|lockout|revoc|revok|threat|encrypt',
    'dependency':r'dependen|prerequisite|wait(?:s|ing) for|upstream',
    'ownership':r'owner|assignee|reviewer',
    'evidence':r'evidence|verif|unproven|proof|offline|synthetic',
    'qa':r'\bqa\b|qualityassurer|test|review',
    'estimate':r'estimat|capacity|hours|sizing|wsjf',
    'budget':r'spend|budget|cost|price',
    'release':r'push|merge|deploy|release|production',
    'environment':r'rehearsal|environment|isolation|infrastructure',
    'connector':r'connect|adapter|integrat|transport|session',
    'scope':r'scope|acceptance|criteria|requirement',
    'blocked':r'block|stuck|hold|paused|stopped',
    'offline':r'offline|mock|stand.in|in.memory',
}
PATTERNS={k:re.compile(v,re.I) for k,v in TOPICS.items()}
METHODS={
    'trace':'Check the original evidence before asking again.',
    'sequence':'Identify the dependency, its owner and the order of work.',
    'consult':'Ask the relevant contributors to clarify the remaining gaps.',
    'range':'Reconcile different estimates using the range and assumptions.',
    'examples':'Clarify acceptance with a concrete example.',
    'format':'Verify required fields and preserve the original identifiers.',
    'receipt':'Retrieve the original reply before asking again.',
    'scope':'Verify referenced acceptance limits with Architecture.',
    'link':'Check new dependency references against the team backlog.',
    'compact':'Remove secondary context while preserving the planning checks.',
    'isolate':'Separate offline evidence from live verification.',
    'capacity':'Check existing answers before repeating a PO review.',
    'review':'Check independent evidence before closing the story.',
}
STEPS={'4':'Prioritisation','5':'Team refinement','6':'Estimation','7':'Security','8':'Readiness',
       'sprint':'Sprint','kanban':'Kanban'}
STATES={'Done','Ready','To do','In QA','In review','In progress','Blocked','Deferred','Approved',
        'Input required','Queued','Working','Collaborating','Awaiting approval','Deployed to DEV','Deployed to PRD'}
LABELS={'PO review requested','PO review outstanding','Evidence received','PO assessment received',
        'Checks paused','Story check limit reached','Daily limit reached','Blocked','Done'}
def tags(text):
    return {key for key,rx in PATTERNS.items() if rx.search(text)}

def blocker(text):
    """Classify reported gaps conservatively. Never infer a clearance or permission."""
    for pattern,reason in (
        (r'no reply|not acknowledged|never received|missing receipt','Unconfirmed handover'),
        (r'no access|permission denied|access (?:denied|unconfirmed)|lacks permission','Missing or unconfirmed access'),
        (r'missing evidence|no evidence|evidence (?:missing|outstanding)','Missing evidence'),
        (r'awaiting approval|approval required|needs approval','Approval reported outstanding'),
        (r'waiting for|depends on|prerequisite','Outstanding dependency')):
        if re.search(pattern,str(text),re.I):return reason+' · reported'
    return 'Blocker · verify the outstanding prerequisite'


def key(value):
    return authority.digest(value)

def install(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS learning_config(id INTEGER PRIMARY KEY,enabled INTEGER,adjust INTEGER,share INTEGER);
    INSERT OR IGNORE INTO learning_config VALUES(1,1,1,1);
    CREATE TABLE IF NOT EXISTS experience(id TEXT PRIMARY KEY,team TEXT,scope TEXT,source TEXT,at TEXT,
        kind TEXT,summary TEXT,topics TEXT,step TEXT,method TEXT,passed INTEGER);
    CREATE INDEX IF NOT EXISTS by_team ON experience(team,scope,at);
    CREATE TABLE IF NOT EXISTS permission_log(team TEXT,scope TEXT,at TEXT,mode TEXT,reason TEXT);
    CREATE TABLE IF NOT EXISTS retired(team TEXT,step TEXT,method TEXT,PRIMARY KEY(team,step,method));
    CREATE TABLE IF NOT EXISTS vocabulary(id INTEGER PRIMARY KEY,salt BLOB);
    INSERT OR IGNORE INTO vocabulary VALUES(1,randomblob(32));
    CREATE TABLE IF NOT EXISTS projection(id INTEGER PRIMARY KEY,revision TEXT);
    """)
    existing=indexed(db)
    try:
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS experience_search USING fts5(terms)")
        if not existing:
            db.execute("INSERT INTO experience_search(rowid,terms) SELECT rowid,kind||' '||summary||' '||topics FROM experience")
    except sqlite3.OperationalError as e:
        if 'no such module' not in str(e):raise

def indexed(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='experience_search'").fetchone())

def words(text):
    return set(re.findall(r'(?<![\w-])[^\W\d_]{3,28}(?![\w-])',str(text).casefold()))-{
        'and','for','the','that','with','from','into','this','was','has','have','what','how','can','will','are','which'}


def fingerprint(salt,team,word):
    return 'w'+hmac.digest(salt,(team+'\0'+word).encode(),'sha256').hex()[:24]


def collect(state,refinement,salt):
    """Stable source identities replace obsolete snapshots. History is labelled separately."""
    out={}
    # Learn local terminology from titles, never index arbitrary words from a transcript.
    terms=defaultdict(set)
    for b in state.get('boards',[]):
        for c in b.get('stories',[]):terms[b['team']].update(words(c.get('title','')))
    for boards,field in ((state.get('kanban',{}),'items'),(refinement.get('teams',{}),'cards')):
        for t,b in boards.items():
            for c in b.get(field,[]):terms[t].update(words(c.get('title','')))
    def add(source,at,kind,summary,body='',method='',passed=None,stage=''):
        ident=key([team,scope,source])
        when=str(at or '')[:19]
        try:
            if not re.fullmatch(r'\d{4}-\d\d-\d\d(?:T\d\d:\d\d:\d\d)?',when):when=''
            datetime.fromisoformat(when)
        except ValueError:when=''
        matches=sorted(terms[team].intersection(words(body)))[:24]
        topics=' '.join(sorted(tags(str(body))|tags(summary))+[fingerprint(salt,team,w) for w in matches])
        out[ident]=(ident,team,scope,key(source),when,kind,summary,topics,str(stage),method,passed)
    for b in state.get('boards',[]):
        team,scope=b['team'],'sprint/'+b['id']
        x=b.get('execution',{})
        for mid,m in decision_sync.verified(b).items():
            add(mid,m.get('at'),'PO update','Verified channel update',m.get('text'))
        for field,prefix in [('messages','reply'),('consults','owner')]:
            for mid,m in x.get(field,{}).items():
                if m.get('portfolio_for'):continue
                if field=='messages':add('question/'+mid,m.get('at'),'Enquiry','Sprint enquiry',m.get('note'))
                if m.get('reply'):
                    add(prefix+'/'+mid,m.get('answered'),'Reply','PO reply' if field=='messages' else 'Contributor reply',m['reply'])
        for mid,r in x.get('rounds',{}).items():
            for owner,report in r.get('replies',{}).items():
                add('round/'+mid+'/'+owner,report.get('at'),'Conversation','Sprint check-in',
                    ' '.join(str(report.get(k,'')) for k in ('yesterday','today','blockers')))
        for mid,d in x.get('decision_register',{}).items():
            status=d.get('state')
            if status not in ('open','approved','declined','simulated','external','answered','conflict'):status='recorded'
            add('decision/'+mid,d.get('at'),'Decision','Decision record · '+status,x.get('inbound',{}).get(mid,{}).get('text'))
        for s in b.get('stories',[]):
            sid='story/'+s['id']
            status=s.get('status')
            if status not in STATES:continue
            history=s.get('resolution') or []
            labels=Counter(h.get('label') for h in history)
            for i,h in enumerate(history):
                label=h.get('label')
                if label in LABELS:add([sid,i],h.get('at'),'History',label,h.get('detail'))
            body=str(s.get('title'))+' '+str(s.get('note') or '')
            when=s.get('updated') or s.get('completed_at') or (history and history[-1].get('at'))
            add(sid,when,'Story','Sprint story · '+status,body)
            if history and ((status=='Done' and history[-1].get('label')=='Blocked') or
                            (status=='Blocked' and history[-1].get('label')=='Done')):
                add([sid,'conflict'],when,'Conflict','Board and last resolution disagree · verify before reuse',body)
                continue
            if status=='Done':
                accepted=s.get('acceptance_history') or []
                evidence=' '.join(str(a.get('scope','')) for a in accepted[-1:])+' '+body
                limited='offline' in tags(evidence)
                add([sid,'result'],when,'Reflection','Completed · offline limits recorded' if limited else 'Completed on board',
                    evidence,'isolate' if limited else 'review',True if accepted else None,'sprint')
            if labels['PO review requested']>1:
                done=status=='Done' and labels['Evidence received']>0
                add([sid,'repeat'],when,'Reflection','Repeated PO checks · '+('evidence received and closed' if done else 'outcome unconfirmed'),
                    body,'capacity',True if done else False if labels['Story check limit reached'] else None,'sprint')
            if status=='Blocked':
                add([sid,'hold'],when,'Blocker',blocker(s.get('note')),body,'trace',None,'sprint')
    for team,b in state.get('kanban',{}).items():
        scope='kanban/'+b['id']
        for c in b.get('items',[]):
            sid=c['id']
            for i,m in enumerate(c.get('chat',[])):
                by={'PO':'PO','Founder':'Founder','Progrello':'Planner'}.get(m.get('by'),'Contributor')
                add([sid,'chat',i],m.get('at'),'Conversation',by+' · Kanban message',m.get('text'))
            events=c.get('events',[])
            for i,e in enumerate(events):
                if e.get('status') in STATES:add([sid,'event',i],e.get('at'),'History','Kanban · '+e['status'],e.get('note'))
            status=c.get('status')
            if status not in STATES:continue
            body=str(c.get('title'))+' '+str(c.get('note'))
            add([sid,'story'],c.get('updated'),'Story','Kanban story · '+status,body)
            if status=='Done' or status=='Blocked' or c.get('held_work'):
                held=c.get('held_work') or {}
                label='Deferred verification' if held else 'Completed on board' if status=='Done' else blocker(c.get('note'))
                add([sid,'result'],c.get('updated'),'Reflection',label,body+' '+str(held.get('reason','')),
                    'isolate' if held else 'review',True if status=='Done' and c.get('qa_passed') else None,'kanban')
    for team,b in refinement.get('teams',{}).items():
        scope='refinement'
        for c in b.get('cards',[]):
            sid=c['id']
            if c.get('ready_decision') and c.get('stage')==9:
                add([sid,'ready'],c['ready_decision'],'Planning','Ready for delivery · planning only',c.get('title',''))
            for i,h in enumerate(c.get('history',[])):
                action=h.get('action')
                if action=='Planning check outcome' and h.get('method') in METHODS and type(h.get('passed')) is bool:
                    stage=str(h.get('step'))
                    if stage not in STEPS:continue
                    add([sid,i],h.get('at'),'Reflection',STEPS[stage]+' · '+('advanced' if h['passed'] else 'unresolved'),
                        c.get('title'),h['method'],h['passed'],stage)
                elif action in ('Response received','Contribution received','Stopped','Requested review','Busy · retry scheduled','Ready for delivery','Checked corrected findings'):
                    add([sid,i],h.get('at'),'Planning',action,str(h.get('result',''))+' '+str(h.get('reason','')))
            if c.get('status') in ( 'Blocked','Input required'):
                add([sid,'blocker'],(c.get('history') or [{}])[-1].get('at'),'Blocker',
                    STEPS.get(str(c['stage']),'Planning')+' · '+blocker(c.get('message')),c.get('message'))
    return out


def config(db):
    return dict(db.execute('SELECT enabled,adjust,share FROM learning_config').fetchone())


def permitted(db,store,team,board=None):
    # This permission controls local evidence ranking only. Never modify or supplement an execution grant.
    options=config(db)
    if not (options['enabled'] and options['adjust'] and db.execute('SELECT enabled FROM config').fetchone()[0]):
        return False
    if board is not None:
        if board['team']!=team or not authority.active(board):return False
        parent,own=authority.manager_policies(store,board)
    else:
        parent,own=store.get('teams',{}).get(team),None
    if not (parent or own) or any(p and (p.get('paused') or p.get('revoked')) for p in (parent,own)):return False
    rules=authority.effective(parent,own)
    return all(rules[k]=='allow' for k in ('check','route'))


def sprint_recall(db,store,state,b):
    if not permitted(db,store,b['team'],b):return False
    import programme_v3
    if 'coordination_policy' in state or programme_v3.track(state,b):
        return programme_v3.authorised(state,b,store,authority.today())
    return True


def sync(db,data):
    """Idempotent import. Retire missing or corrected sources without retaining superseded text."""
    import refinement
    state=sprints.load(data)
    planning=refinement.load(data)
    store=authority.load(data)
    enabled=config(db)['enabled'] and db.execute('SELECT enabled FROM config').fetchone()[0]
    revision=key([2,enabled,state.get('boards'),state.get('kanban'),state.get('coordination_policy'),state.get('programme_v3'),
                  planning.get('teams'),store,authority.today(),config(db)])
    if db.execute('SELECT 1 FROM projection WHERE revision=?',(revision,)).fetchone():return
    items=collect(state,planning,db.execute('SELECT salt FROM vocabulary').fetchone()[0]) if enabled else {}
    prior={r['id']:r for r in db.execute('SELECT rowid,* FROM experience')}
    fts=indexed(db)
    for ident,r in prior.items():
        if ident in items and tuple(r)[1:]==items[ident]:continue
        if fts:db.execute('DELETE FROM experience_search WHERE rowid=?',(r['rowid'],))
        db.execute('DELETE FROM experience WHERE id=?',(ident,))
    for ident,row in items.items():
        if ident in prior and tuple(prior[ident])[1:]==row:continue
        rid=db.execute('INSERT INTO experience VALUES(?,?,?,?,?,?,?,?,?,?,?)',row).lastrowid
        if fts:db.execute('INSERT INTO experience_search(rowid,terms) VALUES(?,?)',(rid,' '.join(row[5:8])))
    # Only scopes confirmed for read-only coordination may use the index automatically.
    modes={}
    for b in state.get('boards',[]):
        scope='sprint/'+b['id']
        modes[(b['team'],scope)]=sprint_recall(db,store,state,b)
    for t,b in planning.get('teams',{}).items():
        modes[(t,'refinement')]=bool(not b.get('paused') and permitted(db,store,t))
    last={(r['team'],r['scope']):r['mode'] for r in db.execute('SELECT * FROM permission_log ORDER BY rowid')}
    for pair in set(last)|set(modes):
        mode='Local recall' if modes.get(pair) else 'Observe only'
        if last.get(pair)!=mode:
            db.execute('INSERT INTO permission_log VALUES(?,?,?,?,?)',(*pair,datetime.now(timezone.utc).isoformat(),
                mode,'Read-only delegation confirmed' if modes.get(pair) else 'No current delegation for automatic recall'))
    db.execute('INSERT OR REPLACE INTO projection VALUES(1,?)',(revision,))


def search(db,team,text,scope=None,limit=12):
    """Never use a free-form search expression or return another team's evidence."""
    sql='SELECT e.* FROM experience e '
    args=[team]
    cond=['e.team=?']
    if scope:
        cond.append('e.scope=?')
        args.append(scope)
    salt=db.execute('SELECT salt FROM vocabulary').fetchone()[0]
    terms=sorted(tags(text))+[fingerprint(salt,team,w) for w in sorted(words(text))[:24]]
    order='e.at DESC,e.rowid DESC'
    if text.strip() and not terms:return []
    if terms and indexed(db):
        sql+='JOIN experience_search f ON f.rowid=e.rowid '
        cond.append('f.terms MATCH ?')
        args.append(' OR '.join('"'+term+'"' for term in terms))
        order='bm25(experience_search),'+order
    elif terms:
        cond.append('('+' OR '.join('e.topics LIKE ?' for _ in terms)+')')
        args.extend('%'+term+'%' for term in terms)
    return [dict(r) for r in db.execute(sql+' WHERE '+' AND '.join(cond)+' ORDER BY '+order+' LIMIT ?',(*args,limit))]


def rank(db,store,state,b,prompt,existing):
    """Reuse only the same board records already selected by triage. No extra context or calls."""
    if not sprint_recall(db,store,state,b) or not prompt:return existing
    rows=search(db,b['team'],prompt,'sprint/'+b['id'],48)
    order={r['source']:i for i,r in enumerate(rows)}
    # Preserve priority for directly linked replies and decision evidence.
    for source in existing:
        if source.startswith(('receipt/','decision/','reply/')):order[key(source)]=-1
    return dict(sorted(existing.items(),key=lambda pair:order.get(key(pair[0]),len(rows))))


def lessons(db,team):
    grouped=defaultdict(list)
    muted={(r['step'],r['method']) for r in db.execute('SELECT * FROM retired WHERE team=?',(team,))}
    for row in db.execute("""SELECT step,method,passed,at FROM experience
               WHERE team=? AND method!='' ORDER BY at DESC,rowid DESC""",(team,)):
        grouped[(row['step'],row['method'])].append(row)
    result=[]
    for (stage,method),observations in grouped.items():
        sample=[r for r in observations if r['passed'] is not None][:32]
        n=len(sample)
        wins=sum(r['passed'] for r in sample)
        # Conservative estimate with a neutral prior. A failed intervention isn't proof of its cause.
        confidence=round(100*(wins+1)/(n+2)) if n else None
        last=(sample or observations)[0]['at']
        stale=not last or (datetime.now(timezone.utc).date()-datetime.fromisoformat(last).date()).days>90
        state=('Muted' if (stage,method) in muted else 'Expired' if stale else
               'Learning' if n<2 else 'Retired' if wins*2<n or not any(r['passed'] for r in sample[:2])
               else 'Useful' if confidence>=65 else 'Mixed')
        result.append(dict(step=stage,area=STEPS[stage],method=method,lesson=METHODS[method],
                        count=n,success=wins,confidence=confidence,status=state,observations=len(observations)))
    return result


def guidance(data,team,stage):
    """Only vetted generic technique names may cross teams. No record or authority is transferred."""
    path=data/'.programme-manager'/'memory.sqlite'
    if not path.exists():return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.1)) as db:
            db.row_factory=sqlite3.Row
            store=authority.load(data)
            if not permitted(db,store,team):return None
            rows=[r for r in lessons(db,team) if r['step']==str(stage)]
            avoid=[r['method'] for r in rows if r['status'] in ('Muted','Expired','Retired')]
            prefer=[r['method'] for r in rows if r['status']=='Useful']
            if config(db)['share'] and not prefer:
                methods=Counter()
                for (t,) in db.execute("SELECT DISTINCT team FROM experience WHERE team!=? AND step=?",(team,str(stage))):
                    if not permitted(db,store,t):continue
                    methods.update(r['method'] for r in lessons(db,t) if r['step']==str(stage) and r['status']=='Useful')
                prefer=[m for m,count in methods.items() if count>=2 and m not in {r['method'] for r in rows}]
            return dict(prefer=prefer,avoid=avoid)
    except (OSError,sqlite3.Error,ValueError,KeyError):
        return None


def view(db,body):
    team=body.get('team')
    if not isinstance(team,str) or not team:raise ValueError('Choose one team.')
    action=body['action']
    if action=='lesson':
        pair=(team,body.get('step'),body.get('method'))
        if pair[1] not in STEPS or pair[2] not in METHODS or type(body.get('muted')) is not bool:
            raise ValueError('Check the lesson.')
        db.execute('INSERT OR IGNORE INTO retired VALUES(?,?,?)' if body['muted'] else
                   'DELETE FROM retired WHERE team=? AND step=? AND method=?',pair)
    query=body.get('query','')
    if not isinstance(query,str) or len(query)>240:raise ValueError('Enter a short topic.')
    results=search(db,team,query)
    for r in results:r['topics']=' · '.join(w for w in r['topics'].split() if w in TOPICS)
    modes={}
    for row in db.execute('SELECT scope,mode FROM permission_log WHERE team=? ORDER BY rowid',(team,)):
        modes[row['scope']]=row['mode']
    return dict(adjustments=[dict(r) for r in db.execute('SELECT scope,mode,reason,at FROM permission_log WHERE team=? ORDER BY rowid DESC LIMIT 6',(team,))],
                records=[{k:r[k] for k in ('at','scope','summary','topics','kind')} for r in results],
                total=db.execute('SELECT COUNT(*) FROM experience WHERE team=?',(team,)).fetchone()[0],
                lessons=lessons(db,team),modes=modes,config=config(db),index='FTS5' if indexed(db) else 'SQL')
