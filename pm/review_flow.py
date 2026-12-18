"""Common review contract for scoped Sprint and Kanban submissions."""
import re

import authority
import pi_planning as pi

GUIDE = (
    ' Include findings as a JSON array of {priority:"P0"|"P1"|"P2"|"P3",title:string} '
    'and criteria_met:boolean. Consolidate all findings in the first review. P0 critical and '
    'P1 high block signoff. P2 medium and P3 low are unscheduled backlog improvements only. '
    'Unmet acceptance criteria, missing evidence, dependencies and reserved approvals remain gates. '
    'Sign off only supported checks. Never infer acceptance of risk or permission to release. ')
FINAL = (
    'Final verification after one correction. Check the original findings together. '
    'Report remaining blockers to the PO for resolution, never schedule another automatic revision. ')


def findings(reply):
    rows=reply.get('findings',[])
    if not isinstance(rows,list) or len(rows)>64:
        raise ValueError('Invalid review findings.')
    result=[]
    for row in rows:
        if not isinstance(row,dict) or row.get('priority') not in ('P0','P1','P2','P3'):
            raise ValueError('Review priority missing or invalid.')
        result.append(dict(priority=row['priority'],title=pi.text(row.get('title'),250)))
    return result


def blockers(rows):
    return [r['priority']+' '+r['title'] for r in rows if r['priority'] in ('P0','P1')]


def record(board,story,rows,source):
    for row in rows:
        if row['priority'] not in ('P2','P3'):
            continue
        title=row['title']
        key=authority.digest([board['team'],board['id'],story['id'],re.findall(r'\w+',title.casefold())])[:20]
        story.setdefault('backlog_followups',{}).setdefault(key,dict(
            row,id=key,owner=story['owner'],status='Open',created=pi.now(),source=source))
