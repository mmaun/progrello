"""Team-scoped administrative requests. Never edit commitments or issue work orders."""
import json
import re
if __name__ == '__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import authority
import pi_planning as pi
import sprints

RECORD = 'record_backlog'
VERIFY = 'verify_backlog'
STATUS = 'status_review'
LIMIT = 8
TASKS = {
    RECORD: """Return the complete set of backlog decisions YOU already made for this story, using your records only.
The planner can append these as official backlog clarifications and deferrals. Never invent or change decisions,
scope, dates, authority, acceptance requirements or estimates. Include the adopted wording and anything deferred.
Return JSON {reply, complete:true, total:integer, entries:[{number:1, target:"exact listed story ID",
wording:"final decision, including any deferral"}]}. Number consecutively starting at 1. For a cross-cutting decision
use the originating story as target. If any decision is missing return complete:false and describe the gap.""",
    VERIFY: """Read back the attached decisions now recorded in the product backlog. Compare EVERY entry to your
final wording, confirm all were recorded and assess ALL original acceptance criteria including QA evidence.
Return JSON {reply, receipt:"exact receipt", records_match:true/false, accepted:true/false, all_met:true/false,
evidence:"verified result and limitations", followups:["one short title per minor outstanding finding"]}.
Only confirm acceptance if already satisfied within original scope. No changes to scope or approvals.
If anything is missing identify the owner and missing evidence. No tools or execution.""",
}
ADMIN = frozenset((RECORD,VERIFY,STATUS,'board_review','collect_result'))


def feature(state,b,s):
    found=[]
    for item in state.get('initiatives',[]):
        if item.get('team')!=b['team'] or item.get('busy') or item.get('stage') not in ('Needs refinement','Ready for sprint'):
            continue
        for e in item.get('epics',[]):
            for f in e['features']:
                if f['id']==s.get('feature') and any(r['id']==(s.get('existing_id') or s['id']) for r in f['stories']):
                    found.append((item,f))
    return found[0] if len(found)==1 else (None,None)


def workspace(team):
    import po_monitor
    from pathlib import Path
    try:
        root=po_monitor.read('project-roots.json').get(team,{}).get('root')
        if not isinstance(root,str) or not Path(root).is_absolute() or not Path(root).is_dir():
            root=None
    except (AttributeError,ValueError,OSError):
        root=None
    if root:
        return dict(project=root,usage='Location only. No new access, tools or test permissions.')
    return dict(project=None,usage='No project root configured. A partial snapshot is not the full project.')


def collect(j,answer):
    from programme_manager import clean
    if j['phase']==RECORD:
        entries=answer.get('entries')
        if (answer.get('complete') is not True or type(answer.get('total'))!=int or
                not isinstance(entries,list) or not 1<=len(entries)<=30 or len(entries)!=answer['total']):
            return
        valid=[]
        for n,row in enumerate(entries,1):
            if (not isinstance(row,dict) or type(row.get('number'))!=int or row['number']!=n
                    or not isinstance(row.get('target'),str) or row['target'] not in j['context']['targets']
                    or not isinstance(row.get('wording'),str) or not 10<=len(row['wording'].strip())<=850):
                return
            wording=clean(row['wording'],850)
            if '[redacted]' in wording or any(v['wording'].casefold()==wording.casefold() for v in valid):
                return
            valid.append(dict(number=n,target=row['target'],wording=wording))
        if len(json.dumps(valid))<=7500:
            j['entries']=valid
    elif j['phase']==VERIFY:
        j['verified']=all(answer.get(k) is True for k in ('records_match','accepted','all_met')) and answer.get('receipt')==j['context']['receipt']
        j['findings']=clean(answer.get('evidence'),550)
        items=answer.get('followups')
        if isinstance(items,list) and len(items)<=20 and all(isinstance(a,str) and 4<=len(a.strip())<=250 for a in items):
            j['followups']=[clean(a,250) for a in items]


def record_context(b,s,f):
    from programme_manager import clean
    return dict(origin=s['id'],targets={r['id']:clean(r['title'],110) for r in f['stories'][:40]},
                criteria=clean(s['acceptance'],900))


def ledger(f,key):
    return sorted([entry for r in f['stories'] for entry in r.get('po_decisions',[]) if entry['receipt']==key],
                  key=lambda a:a['number'])


def administer(state,b,t,today,room,tickets):
    import programme_v3 as v
    import board_reconcile as br
    x=b['execution']
    pending=set()
    # Read aliases only from this board's verified, linked backlog rows.
    for origin in b['stories']:
        receipt=origin.get('backlog_receipt',{})
        if not receipt.get('verified'):continue
        _,linked=feature(state,b,origin)
        if not linked:continue
        for entry in ledger(linked,receipt['id']):
            if entry.get('board')!=b['id'] or ':' not in entry['wording']:continue
            title=entry['wording'].split(':',1)[0].strip()
            if 4<=len(title)<=60:
                for story in b['stories']:
                    if story['id']==entry['target'] and title not in story.get('backlog_labels',[]):
                        story.setdefault('backlog_labels',[]).append(title)
    for s in b['stories']:
        if s['status']!='In review' or not re.search(r'(?i)\bbacklog\b',s.get('acceptance','')):
            continue
        item,f=feature(state,b,s)
        if not item:
            if s.get('backlog_receipt') or any(j.get('story')==s['id'] and j.get('phase') in TASKS for j in t.get('jobs',{}).values()):
                pending.add(s['id'])
            continue
        gap=x.get('board_gaps',{}).get(s['id'],{})
        if not s.get('backlog_receipt') and 'backlog' not in (str(gap.get('reason',''))+' '+str(s.get('note',''))).lower():
            continue
        pending.add(s['id'])
        if len(s['acceptance'])>900 or len(f['stories'])>40:
            continue
        jobs=[(k,j) for k,j in t.get('jobs',{}).items() if j['phase'] in (RECORD,VERIFY)
              and j.get('story')==s['id'] and j.get('revision')==t['revision'] and not j.get('cancelled')
              and j['pin']==x['channel']['reference']]
        for key,j in jobs:
            if not j.get('answered') or j.get('processed'):
                continue
            j['processed']=pi.now()
            if j['baseline']!=authority.digest([item['id'],item['version'],s['updated'],s['acceptance'],f]):
                j['stale']=True
                continue
            if j['phase']==RECORD and j.get('entries') and not s.get('backlog_receipt'):
                receipt=authority.digest([b['team'],b['id'],s['id'],key,j['entries']])[:24]
                targets={r['id']:r for r in f['stories']}
                if len(targets)!=len(f['stories']) or not all(e['target'] in targets for e in j['entries']):
                    continue
                for e in j['entries']:
                    targets[e['target']].setdefault('po_decisions',[]).append(dict(e,receipt=receipt,at=j['answered'],origin=s['id'],board=b['id']))
                item['version']+=1
                s['backlog_receipt']=dict(id=receipt,count=len(j['entries']),ticket=key,at=j['answered'])
                sprints.history(b,'PO',str(len(j['entries']))+' decisions recorded in backlog · '+s['title'])
            elif j['phase']==VERIFY and j.get('verified') and len(j.get('findings',''))>=20 and 'followups' in j:
                rec=s['backlog_receipt']
                entries=ledger(f,rec['id'])
                if (j['context']['receipt']==rec['id'] and len(entries)==rec['count']
                        and entries==j['context']['entries'] and not br.NEGATIVE.search(j['findings'])):
                    br.complete(b,s,dict(scope='Backlog decisions verified',reason=j['findings'],followups=j['followups'],
                        source=key,proof=rec['ticket']),key)
                    rec.update(verified=j['answered'],verification=key)
                    br.clear_routine(b,[s],key)
                    break
            else:
                x.setdefault('board_gaps',{})[s['id']]=dict(at=j['answered'],ticket=key,reason=j['reply'][:400])
        if s['status']!='In review' or not room(b) or any(j['day']==today and not j.get('answered') for _,j in jobs):
            continue
        rec=s.get('backlog_receipt')
        phase=VERIFY if rec else RECORD
        previous=[j for _,j in jobs if j['phase']==phase and j['day']==today]
        if len(previous)>=2:
            continue
        context=record_context(b,s,f)
        if rec:
            context=dict(receipt=rec['id'],entries=ledger(f,rec['id']),criteria=context['criteria'])
        if previous:
            context['prior_gap']=previous[-1]['reply'][:250]
        if len(json.dumps(context))>9500:
            continue
        ticket=v.enqueue(state,b,today,phase,'backlog/'+s['id']+'/'+str(len(jobs)),story=s['id'],context=context)
        if ticket:
            t['jobs'][ticket]['baseline']=authority.digest([item['id'],item['version'],s['updated'],s['acceptance'],f])
            tickets.append(ticket)
    return pending


def relevant_story(text,stories):
    """Resolve a single subject conservatively. Multiple equally plausible owners go to the PO."""
    words=set(re.findall(r'\w+',text.casefold()))-{'story','review','with','that','and','for','from','status','team','update','owner','progress','check','please','work','this','the','task','issue','existing'}
    ranked=[]
    for s in stories:
        title=s.get('title','').casefold()
        exact=title and title in text.casefold() or re.search(r'(?<![\w-])'+re.escape(s['id'])+r'(?![\w-])',text,re.I)
        hits=words & set(re.findall(r'\w{3,}',title))
        if exact or hits:
            ranked.append((100 if exact else len(hits),s))
    ranked.sort(key=lambda r:r[0],reverse=True)
    if ranked and (len(ranked)==1 or ranked[0][0]>ranked[1][0]):
        return ranked[0][1]


def recipients(text,stories,roster,support,b):
    story=relevant_story(text.split('.')[0],stories)
    if not story:
        if re.search(r'(?i)\b(this|the|outstanding) [^.]{0,70}\b(story|ticket|issue)\b',text):
            return []
        return [s.get('owner') for s in stories]+[r['member'] for r in support if any(r['story']==s['id'] for s in stories)]
    people=[story['owner']]
    people.extend(r['member'] for r in support if r['story']==story['id'])
    for r in b['execution'].get('consults',{}).values():
        if (r.get('answered') and not r.get('denied') and r.get('scope')==b['execution']['autonomy'].get('scope')
                and (r.get('story')==story['id'] or story['id'] in (r.get('reply') or ''))
                and re.search(r'(?i)review|quality|\bqa\b',roster.get(r['member'],''))):
            people.append(r['member'])
    if len(people)==1 and re.search(r'(?i)review|acceptance|quality',text):
        reviewers=[n for n,role in roster.items() if re.search(r'(?i)quality|\bqa\b|reviewer',role)]
        if len(reviewers)==1:people.extend(reviewers)
    return list(dict.fromkeys(people))


def event_rows(rows,b):
    """Recent evidence is selective. No status is inferred from a calendar date."""
    events=[(key,r) for key,r in rows.items() if r['kind'] in ('po','plan','member') and
            not re.search(r'(?i)\b(simulation|hypothetical|test only)\b',r['text'])]
    return dict(sorted(events,key=lambda item:item[1]['at'],reverse=True)[:14])


def change_status(b,s,r,j,key):
    from programme_manager import clean
    target=r.get('observed_status')
    if target not in ('Blocked','In progress','In review') or target==s['status']:
        return
    if s['status'] not in ('To do','In progress','In review') or r.get('confirmed') is not True:
        return
    record=j['context']['evidence'].get(str(r.get('status_source')))
    if (not record or record['kind'] not in ('po','plan','member') or
            record['at']<=(s.get('updated') or b.get('started') or '') or
            record.get('story') and record['story']!=s['id']):
        return
    if not concerns(record,s):
        return
    note=clean(r.get('progress'),500)
    if len(note)<15 or not isinstance(r.get('progress'),str):
        return
    if re.search(r'(?i)\b(simulation|hypothetical|test only|not started|no work started)\b',record['text']):
        return
    if target=='In review' and not re.search(r'(?i)review|\bQA\b|quality|passed|passes|accepted|submitted',record['text']):
        return
    if target=='Blocked' and not re.search(r'(?i)blocked|cannot proceed|stopped|failed|on hold',record['text']):
        return
    if target=='In progress' and not re.search(r'(?i)started|working|underway|under way|implementing|in progress|reworking|preparing',record['text']):
        return
    if s['status']=='In review' and target=='In progress' and r.get('rework') is not True:
        return
    s.setdefault('status_history',[]).append(dict(at=pi.now(),prior=s['status'],status=target,
        source=r['status_source'],ticket=key,note=note,previous=s.get('note')))
    sprints.progress(b,dict(story=s['id'],status=target,note=note),'PO')


def concerns(record,story):
    if record.get('story'):
        return record['story']==story['id']
    text=record['text'].casefold()
    if re.search(r'(?<![\w-])'+re.escape(story['id'].casefold())+r'(?![\w-])',text):
        return True
    terms=set(re.findall(r'\w{4,}',(' '.join([story['title'],*story.get('backlog_labels',[])])).casefold()))
    terms-={'with','from','this','that','review','work','story','existing','test','testing','change','agent','system','feature','request','team','done','approved'}
    return bool(terms.intersection(re.findall(r'\w+',text)))


if __name__=='__main__':
    import argparse
    import po_monitor
    parser=argparse.ArgumentParser(description='Set a team project location without granting access.')
    parser.add_argument('team')
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    root=args.directory.expanduser().resolve(strict=True)
    if not root.is_dir() or root==root.parent or not args.team.strip():
        parser.error('Specify a team ID and a project directory.')
    data=po_monitor.read('project-roots.json')
    if not isinstance(data,dict):
        parser.error('Existing project locations are invalid.')
    data[args.team]=dict(root=str(root))
    po_monitor.PRIVATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    pi.save_json(po_monitor.PRIVATE,'project-roots.json',data)
