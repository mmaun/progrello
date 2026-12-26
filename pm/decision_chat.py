"""Read-only PO conversations attached to one sprint planning choice."""
import hashlib
import json
import secrets

import pi_planning as pi
import review_flow


def check(ok, message='This decision changed. Reopen it from Your decisions.'):
    if not ok:
        raise ValueError(message)


def subject(board, brief, source):
    q = brief.get('planning', {})
    check(isinstance(source, dict))
    if 'decision' in source:
        check(q.get('state') == 'decision' and source in q.get('decisions', []))
        return source['decision'], source['recommendation']
    if 'hold' in source:
        check(source['hold'] in board.get('holds', []) and
              not any(x.get('hold') == source['hold'] for x in board.get('planning_answers', {}).values()))
        return source['hold'], ''
    if 'capacity' in source:
        name = source['capacity']
        check(isinstance(name, str) and name in board.get('follow_up', {}).get('changes', {}))
        hours = board['follow_up']['changes'][name]
        assigned = board['plan']['members'][name]['assigned']
        check(assigned > hours)
        return f'{name} · {assigned-hours}h over capacity', board['follow_up'].get('proposal') or ''
    check(source == {'pi': True} and board.get('pi_undone') and not board.get('pi_exception'))
    return 'Continue without PI mapping?', ''


def send(brief, board, body):
    source = body['source']
    title, proposal = subject(board, brief, source)
    revision = brief.get('planning', {}).get('revision', 0)
    check(revision == body.get('session_version'))
    key = hashlib.sha256(json.dumps([board['id'], source, title, proposal],
                                    sort_keys=True).encode()).hexdigest()[:24]
    threads = brief.setdefault('decision_chats', {})
    # A repeated question after a verdict is a new round. Retain its previous history.
    if threads.get(key, {}).get('verdict'):
        threads[key + '-' + secrets.token_hex(6)] = threads.pop(key)
    thread = threads.setdefault(key, dict(source=source, title=title, proposal=proposal, messages=[]))
    messages = thread['messages']
    if messages and body.get('open'):
        return key
    check(not thread.get('pending') and not thread.get('verdict') and
          body.get('count') == len(messages))
    note = pi.text(body['note'], 1500)
    messages.append(dict(by='You', text=note, at=pi.now()))
    thread.update(pending=secrets.token_hex(10), status='Queued for the PO')
    return key


def jobs(team, state):
    for brief in state.get('briefs', []):
        if brief['team'] != team or not brief.get('board'):
            continue
        for key, thread in brief.get('decision_chats', {}).items():
            if thread.get('pending'):
                yield dict(kind='decision_chat', id=brief['board'], version=thread['pending'],
                           at=thread['messages'][-1]['at'], thread=key, brief=brief['id'])


def locate(state, team, event):
    brief = next(b for b in state['briefs'] if b['team'] == team and b['id'] == event['brief'])
    thread = brief['decision_chats'][event['thread']]
    check(thread.get('pending') == event['version'])
    return thread


def payload(state, team, event):
    thread = locate(state, team, event)
    board = next(b for b in state['boards'] if b['id'] == event['id'] and b['team'] == team)
    return dict(team=team, board=board['id'], sprint=board.get('name'), goal=board['plan'].get('goal'),
                decision=thread['source'], recommendation=thread['proposal'],
                stories=[dict(title=s['title'], acceptance=s.get('acceptance')) for s in board['stories']],
                conversation=thread['messages'][-12:],
                task='Answer the last founder question about this specific planning decision. '
                'Explain in plain language what changes, why, risks and an example. Clarify incomplete '
                'wording without inventing facts. Keep the decision open. No work, approvals, edits, '
                'permissions or changes to the plan. Return only JSON {"answer":"..."} under 900 characters.')


def receive(thread, answer):
    text = review_flow.prose(answer['answer'])
    thread['messages'].append(dict(by='PO', text=text, at=pi.now()))
    thread.pop('pending')
    thread.pop('status', None)


def verdict(brief, board, body):
    thread = brief.get('decision_chats', {}).get(body.get('thread'))
    check(thread and not thread.get('pending') and not thread.get('verdict')
          and body.get('count') == len(thread['messages']))
    title, proposal = subject(board, brief, thread['source'])
    check((title, proposal) == (thread['title'], thread['proposal']))
    check(thread['messages'][-1]['by']=='PO', 'Wait for a confirmed PO reply before deciding.')
    choice = body.get('verdict')
    check(choice in ('approve', 'reject'))
    text = 'Reject this option and propose an alternative'
    if choice == 'approve':
        text = 'Accept the PO recommendation for planning' if proposal else 'Approve for planning only'
    line = text + ' — ' + title + (' • PO proposes — ' + proposal if proposal else '')
    choices = [dict(line=line, title=title, proposal=proposal, hold=thread['source'].get('hold'))] if choice == 'approve' else []
    thread.update(verdict=choice, decided=pi.now())
    return line + '\nKeep all other decisions open. Planning only. No execution, release or permission changes.', choices
