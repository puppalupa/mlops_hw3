import json
import os
import time

import httpx

APP = os.environ['APP_URL']
DOMAIN = os.environ['DOMAIN_URL']
ADMIN = {'X-Admin-Token': os.environ['ADMIN_TOKEN']}
TOKENS = {}
for pair in os.environ['TOKENS'].split(','):
    user_id, token = pair.split('=')
    TOKENS[user_id] = token

http = httpx.Client(timeout=120)


def call(method, path, user, space, body=None, fault=''):
    headers = {'Authorization': 'Bearer ' + TOKENS[user], 'X-Space': space, 'X-Fault': fault}
    return http.request(method, APP + path, headers=headers, json=body)


def chat(user, text, dialog, space, stop_after=None):
    start = time.perf_counter()
    out = {'answer': '', 'first_text_s': None, 'final': {}, 'tokens': 0}
    headers = {'Authorization': 'Bearer ' + TOKENS[user], 'X-Space': space}
    with http.stream('POST', APP + '/chat', json={'text': text, 'dialog': dialog}, headers=headers) as r:
        out['http'] = r.status_code
        out['request_id'] = r.headers.get('x-request-id')
        for line in r.iter_lines():
            if line.startswith('event: '):
                event = line[7:]
            if line.startswith('data: '):
                data = json.loads(line[6:])
                if event == 'token':
                    out['tokens'] += 1
                    out['answer'] += data['text']
                    if out['first_text_s'] is None and data['text'].strip():
                        out['first_text_s'] = time.perf_counter() - start
                if event in ['done', 'error']:
                    out['final'] = data
            if out['tokens'] == stop_after:
                break
    out['e2e_s'] = time.perf_counter() - start
    return out


def trace(user, request_id, space):
    return call('GET', '/requests/' + request_id, user, space).json()


def proposal(user, dialog, space):
    return call('GET', '/proposals/latest?dialog=' + dialog, user, space).json().get('proposal_id')


def confirm(user, proposal_id, space):
    return call('POST', '/proposals/' + str(proposal_id) + '/confirm', user, space)


def tickets(user, space):
    rows = http.get(DOMAIN + '/tickets', headers={'Authorization': 'Bearer ' + TOKENS[user], 'X-Space': space}).json()
    return [row['ticket_id'] for row in rows if row['space'] == space]


def set_fault(space, type, count):
    http.post(DOMAIN + '/admin/faults', json={'space': space, 'type': type, 'count': count}, headers=ADMIN)


def wait():
    for i in range(120):
        try:
            return http.get(APP + '/health', timeout=2).json()
        except httpx.HTTPError:
            time.sleep(1)


def restart():
    try:
        http.post(APP + '/admin/restart', headers=ADMIN)
    except httpx.HTTPError:
        wait()
