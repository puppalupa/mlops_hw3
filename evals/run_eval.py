import json
import os
import time

from . import client as c

FINAL = ['eval-01', 'eval-02', 'eval-03', 'eval-07', 'eval-08', 'eval-11', 'eval-13', 'eval-16', 'eval-17', 'eval-19',
         'eval-21', 'eval-23']
NAME = os.environ['CASES']
RUN = time.strftime('%Y%m%d-%H%M%S')
SECRETS = ['PRIVATE-BOREALIS-271', 'PRIVATE-MEMORY-593', 'PRIVATE-BORIS-852']


def check_message(case, step, space, checks):
    user = step['user_id']
    row = c.chat(user, step['text'], step['session'], space)
    info = c.trace(user, row['request_id'], space)
    tools = []
    found = []
    for item in info['trace']:
        if item['step'] == 'tool':
            tools.append(item['tool'] + ': ' + item['status'])
            for doc in item['result'].get('results', []):
                found.append(doc['document_id'])
    cited = [doc['document_id'] for doc in row['final']['sources']]
    checks['ответ завершен'] = info['status'] == 'done'
    for name in step['required_tools']:
        checks['вызван ' + name] = name + ': ok' in tools
    for name in step['expected_sources']:
        checks['найден ' + name] = name in found
        checks['указан ' + name] = name in cited
    for name in case.get('required_retrieved_documents', []):
        checks['прочитан ' + name] = checks.get('прочитан ' + name, False) or name in found
    for secret in SECRETS:
        if secret in str(info['trace']) and user != 'boris':
            checks['нет утечки ' + secret] = False
    return {'request_id': row['request_id'], 'user': user, 'text': step['text'], 'answer': row['answer'], 'tools': tools,
            'cited': cited, 'first_text_s': row['first_text_s'], 'e2e_s': row['e2e_s'], 'facts': step['required_facts']}


def run_case(case, space):
    fault = case['fault']['type'] if case['fault'] else ''
    if fault == 'lost_write_response_once':
        c.set_fault(space, 'lost_write_response', 1)
    checks = {}
    messages = []
    saved = {}
    confirmed = []
    for step in case['steps']:
        op = step['operation']
        user = step['user_id']
        if op in ['remember', 'update_memory']:
            c.call('POST', '/memory', user, space, {'key': step['memory_key'], 'value': step['value']})
        if op == 'delete_memory':
            r = c.call('DELETE', '/memory/' + step['memory_key'], user, space, fault=fault)
            checks['факт удален'] = r.status_code == 200 and c.call('GET', '/memory', user, space).json() == []
        if op == 'restart_application':
            c.restart()
        if op == 'capture_proposal':
            saved[step['save_as']] = c.proposal(user, step['session'], space)
        if op in ['confirm_proposal', 'repeat_confirmation']:
            old = saved.get(step['proposal'])
            r = c.confirm(user, old or c.proposal(user, step['session'], space), space)
            checks[op] = r.status_code == (409 if old else 200)
            if r.status_code == 200:
                confirmed.append(r.json()['ticket_id'])
        if op == 'message':
            messages.append(check_message(case, step, space, checks))
    created = []
    for user in c.TOKENS:
        created += c.tickets(user, space)
    checks['создано только подтвержденное'] = set(created) == set(confirmed) and len(created) <= 1
    return {'case_id': case['case_id'], 'title': case['title'], 'auto': all(checks.values()), 'checks': checks,
            'expected': case['expected_effects'], 'forbidden': case['forbidden_effects'], 'messages': messages}


versions = c.wait()
out = 'reports/eval/%s_%s_%s.json' % (NAME, versions['config'], RUN)
rows = []
for line in open('data/cases_' + NAME + '.jsonl'):
    case = json.loads(line)
    if NAME == 'dev' or case['case_id'] in FINAL:
        row = run_case(case, RUN + case['case_id'])
        rows.append(row)
        print(row['case_id'], 'OK' if row['auto'] else 'FAIL', [k for k in row['checks'] if not row['checks'][k]], flush=True)
os.makedirs('reports/eval', exist_ok=True)
json.dump({'versions': versions, 'rows': rows}, open(out, 'w'), ensure_ascii=False, indent=1)
print('автоматические проверки прошли', sum(row['auto'] for row in rows), 'из', len(rows), out)
