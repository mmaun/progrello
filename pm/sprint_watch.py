"""Read-only, local sprint activity monitor. No agent calls or network access."""
import argparse
import json
import shutil
import time
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DATA=Path(__file__).resolve().parents[1]/'data'/'sprints.json'
ZONE=ZoneInfo('Europe/London')


def clean(value):
    return ' '.join(''.join(c if not unicodedata.category(c).startswith('C') else ' ' for c in str(value)).split())


def stamp(value):
    return datetime.fromisoformat(value).astimezone(ZONE).strftime('%d %b %H:%M:%S') if value else 'Waiting'


def view(board,width=100,details=False):
    def line(text):
        s=' '*(len(text)-len(text.lstrip(' ')))+clean(text)
        return s if details or len(s)<=width else s[:width-1]+'…'
    rows=[s for s in board['stories'] if s['status']!='Deferred']
    rounds=list(board.get('execution',{}).get('rounds',{}).values())
    r=rounds[-1] if rounds else {}
    replies=r.get('replies',{})
    ack=sum(bool(x.get('acknowledged')) for v in replies.values() for x in v['stories'].values())
    yield line(f"PROGRELLO   /   {board['team']}   /   {board['name']}   /   {board['phase'].upper()}")
    yield line(f"{r.get('title','Waiting for PO')}   |   {ack}/{len(rows)} acknowledged   |   "+
        '   '.join(f"{sum(s['status']==k for s in rows)} {k.lower()}" for k in ('In progress','Blocked','Done','Deployed to DEV','Deployed to PRD')))
    for owner in sorted({s.get('owner') or 'Unassigned' for s in rows}):
        a=replies.get(owner)
        status=('Replied '+stamp(a['at'])) if a else r.get('issues',{}).get(owner,'Waiting for update')
        yield line(f"  {owner}   /   {status}")
        for s in rows:
            if (s.get('owner') or 'Unassigned')!=owner:continue
            reply=(a or {}).get('stories',{}).get(s['id'],{})
            draft=' [draft]' if reply.get('artifact') else ''
            yield line(f"    {s['status']:<12} {s.get('start','')}  {s['title']}{draft}")
            if details and reply:
                yield line('      '+reply['note'])
                if draft:yield line('      Draft: '+reply['artifact'])
    yield line('PO   /   '+r.get('issues',{}).get('PO','Report received' if r.get('report') else 'Waiting for report'))
    report=r.get('report') or r.get('partial')
    if report:
        yield line(stamp(report['at'])+'   '+report['summary'])
        for label,k in [('Next','next'),('Decision','decision'),('Blockers','blockers')]:
            if report.get(k):yield line(label+'   '+report[k])
    yield 'LATEST ACTIVITY   /   London time'
    for item in board.get('activity',[])[-5:]:
        yield line(f"{stamp(item['time'])}   {item['actor']}   {item['event']}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--team')
    p.add_argument('--board')
    p.add_argument('--once',action='store_true')
    p.add_argument('--details',action='store_true',help='Include full owner notes and submitted drafts')
    args=p.parse_args()
    previous=None
    while True:
        try:
            boards=[b for b in json.loads(DATA.read_text())['boards'] if (not args.team or b['team']==args.team)
                    and (b['id']==args.board if args.board else b.get('phase')=='started')]
            if not boards:raise SystemExit('No matching sprint. Select a started sprint using --team or --board.')
            width=max(40,shutil.get_terminal_size((110,30)).columns-1)
            output='\n\n'.join('\n'.join(view(b,width,args.details)) for b in boards)
        except (OSError,ValueError,KeyError,TypeError):
            output='Sprint data unavailable. Check the local planner.'
        if output!=previous:
            if sys.stdout.isatty() and not args.once:print('\033[2J\033[H',end='')
            print('\n'+datetime.now(ZONE).strftime('%H:%M:%S')+'   Board snapshot   /   Reported activity only\n'+output,flush=True)
            previous=output
        if args.once:return
        if sys.stdout.isatty():
            print('\rWatching board every 3s   /   '+datetime.now(ZONE).strftime('%H:%M:%S')+'   /   Ctrl+C to stop',end='',flush=True)
        time.sleep(3)


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
