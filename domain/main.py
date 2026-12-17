import json
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import Response
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

state = json.load(open('data/service_state.json'))
TENANTS = {}
for u in state['identities']:
    TENANTS[u['user_id']] = u['tenant_id']
ACCOUNTS = {}
for a in state['accounts']:
    ACCOUNTS[a['tenant_id']] = a
TOKENS = {}
for pair in os.environ['TOKENS'].split(','):
    user_id, token = pair.split('=')
    TOKENS[token] = user_id

pool = ConnectionPool(os.environ['DATABASE_URL'], kwargs={'autocommit': True, 'row_factory': dict_row}, open=True)
faults = {}


def q(sql, params=()):
    with pool.connection() as conn:
        cur = conn.execute(sql, params)
        if cur.description:
            return cur.fetchall()
        return []


q('create table if not exists tickets (ticket_id text primary key, space text, user_id text, service_id text, '
  'subject text, description text, priority text, status text, idempotency_key text unique)')
q('create sequence if not exists ticket_seq start 1000')

app = FastAPI(title='NimbusDesk domain API')


class Ticket(BaseModel):
    service_id: str
    subject: str
    description: str
    priority: str


class Broken(Response):
    async def __call__(self, scope, receive, send):
        await send({'type': 'http.response.start', 'status': 200, 'headers': [(b'content-length', b'500')]})
        await send({'type': 'http.response.body', 'body': b'{'})


def who(authorization: str = Header(''), x_space: str = Header('main')):
    token = authorization.split(' ')[-1]
    if token not in TOKENS:
        raise HTTPException(401, 'bad token')
    return {'user_id': TOKENS[token], 'space': x_space, 'account': ACCOUNTS[TENANTS[TOKENS[token]]]}


def fault(user, type):
    left = faults.get(user['space'] + type, 0)
    faults[user['space'] + type] = left - 1
    return left > 0


@app.get('/health')
def health():
    return q('select count(*) as tickets from tickets')[0]


@app.get('/account')
def account(user=Depends(who)):
    if fault(user, 'http_500'):
        raise HTTPException(500, 'injected fault')
    return user['account']


@app.get('/status/{service_id}')
def status(service_id: str, user=Depends(who)):
    for row in state['service_statuses']:
        if row['service_id'] == service_id and row['region'] == user['account']['region']:
            return row
    raise HTTPException(404, 'unknown service')


@app.get('/tickets')
def list_tickets(user=Depends(who)):
    return q("select ticket_id, space, service_id, subject, description, priority, status from tickets "
             "where user_id = %s and space in ('', %s) order by ticket_id", (user['user_id'], user['space']))


@app.get('/tickets/{ticket_id}')
def get_ticket(ticket_id: str, user=Depends(who)):
    for ticket in list_tickets(user):
        if ticket['ticket_id'] == ticket_id:
            return ticket
    raise HTTPException(404, 'ticket not found or not accessible')


@app.post('/tickets')
def create_ticket(body: Ticket, user=Depends(who), idempotency_key: str = Header()):
    q("insert into tickets values ('T' || nextval('ticket_seq'), %s, %s, %s, %s, %s, %s, 'open', %s) "
      "on conflict (idempotency_key) do nothing",
      (user['space'], user['user_id'], body.service_id, body.subject, body.description, body.priority, idempotency_key))
    if fault(user, 'lost_write_response'):
        return Broken()
    ticket = q('select * from tickets where idempotency_key = %s', (idempotency_key,))[0]
    if ticket['user_id'] != user['user_id'] or ticket['description'] != body.description:
        raise HTTPException(409, 'idempotency key reused with different content')
    return ticket


@app.post('/admin/faults')
def set_fault(body: dict, x_admin_token: str = Header('')):
    if x_admin_token != os.environ['ADMIN_TOKEN']:
        raise HTTPException(401, 'bad admin token')
    faults[body['space'] + body['type']] = body['count']
    return body
