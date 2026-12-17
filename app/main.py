import json
import os
import uuid

import httpx
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

from . import agent, db, memory, rag, tools
from .config import TOKENS, VERSIONS

db.q(db.SCHEMA)
rag.init()
db.q("update requests set status = 'error', error = 'прервано перезапуском' where status = 'running'")

app = FastAPI(title='NimbusDesk support agent')
Instrumentator().instrument(app).expose(app)


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    dialog: str = 'default'


class Fact(BaseModel):
    key: str
    value: str


def auth(authorization: str = Header(''), x_space: str = Header('main'), x_fault: str = Header('')):
    token = authorization.split(' ')[-1]
    if token not in TOKENS:
        raise HTTPException(401, 'плохой токен')
    if os.environ['ALLOW_FAULTS'] != '1':
        x_fault = ''
    return {'user_id': TOKENS[token], 'token': token, 'space': x_space, 'fault': x_fault}


def admin(x_admin_token: str = Header('')):
    if x_admin_token != os.environ['ADMIN_TOKEN']:
        raise HTTPException(401, 'плохой токен администратора')


def dialog_key(user, dialog):
    return user['space'] + ':' + user['user_id'] + ':' + dialog


@app.get('/')
def index():
    return FileResponse('app/index.html')


@app.get('/health')
def health():
    return VERSIONS


@app.get('/health/full')
def health_full():
    headers = {'Authorization': 'Bearer ' + os.environ['LLM_API_KEY']}
    body = {'model': VERSIONS['model'], 'max_tokens': 1, 'messages': [{'role': 'user', 'content': 'привет'}]}
    checks = {'postgres': lambda: db.q('select 1'),
              'qdrant': lambda: rag.qdrant.get_collections(),
              'domain': lambda: httpx.get(os.environ['DOMAIN_URL'] + '/health').raise_for_status(),
              'llm': lambda: httpx.post(os.environ['LLM_BASE_URL'] + '/chat/completions', headers=headers, json=body,
                                        timeout=10).raise_for_status()}
    out = {}
    for name in checks:
        try:
            checks[name]()
            out[name] = 'ok'
        except Exception as e:
            out[name] = 'fail: ' + type(e).__name__
    return out


@app.post('/chat')
async def chat(body: ChatRequest, user=Depends(auth)):
    request_id = 'R-' + uuid.uuid4().hex[:12]
    dialog_id = dialog_key(user, body.dialog)
    try:
        db.q('insert into requests (request_id, dialog_id, space, user_id, text, status, versions) '
             'values (%s, %s, %s, %s, %s, %s, %s)',
             (request_id, dialog_id, user['space'], user['user_id'], body.text, 'running', db.Jsonb(VERSIONS)))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, 'в этом диалоге уже выполняется запрос, дождитесь его завершения')

    async def stream():
        async for event, data in agent.run(request_id, dialog_id, body.text, user):
            yield 'event: ' + event + '\ndata: ' + json.dumps(data, ensure_ascii=False) + '\n\n'

    return StreamingResponse(stream(), media_type='text/event-stream', headers={'X-Request-Id': request_id})


@app.get('/requests/{request_id}')
def get_request(request_id: str, user=Depends(auth)):
    rows = db.q('select * from requests where request_id = %s and user_id = %s and space = %s',
                (request_id, user['user_id'], user['space']))
    if not rows:
        raise HTTPException(404, 'запрос не найден')
    return rows[0]


@app.get('/dialogs/{dialog}')
def get_dialog(dialog: str, user=Depends(auth)):
    return db.q('select role, content from messages where dialog_id = %s order by id', (dialog_key(user, dialog),))


@app.get('/memory')
def memory_list(user=Depends(auth)):
    return db.q('select key, value from memories where space = %s and user_id = %s and not deleted order by key',
                (user['space'], user['user_id']))


@app.post('/memory')
def memory_save(fact: Fact, user=Depends(auth)):
    memory.remember(user, fact.key, fact.value)
    return fact


@app.delete('/memory/{key}')
def memory_delete(key: str, user=Depends(auth)):
    if not memory.delete(user, key):
        raise HTTPException(404, 'такого факта нет')
    return {'key': key, 'deleted': True}


@app.get('/proposals/latest')
def proposal_latest(dialog: str = 'default', user=Depends(auth)):
    rows = db.q('select * from proposals where dialog_id = %s order by created_at desc limit 1', (dialog_key(user, dialog),))
    if not rows:
        raise HTTPException(404, 'предложений нет')
    return rows[0]


@app.post('/proposals/{proposal_id}/confirm')
async def proposal_confirm(proposal_id: str, user=Depends(auth)):
    rows = db.q('select * from proposals where proposal_id = %s and space = %s and user_id = %s',
                (proposal_id, user['space'], user['user_id']))
    if not rows:
        raise HTTPException(404, 'предложение не найдено')
    if rows[0]['status'] == 'superseded':
        raise HTTPException(409, 'предложение изменено, подтвердите новое')
    trace = []
    code, data = await tools.domain('POST', '/tickets', user, trace, body=rows[0]['body'], key=proposal_id)
    status = 'done' if code == 200 else 'error'
    request_id = 'C-' + uuid.uuid4().hex[:12]
    db.q('insert into requests (request_id, dialog_id, space, user_id, text, status, versions, trace) '
         'values (%s, %s, %s, %s, %s, %s, %s, %s)',
         (request_id, rows[0]['dialog_id'], user['space'], user['user_id'], 'подтверждение ' + proposal_id, status,
          db.Jsonb(VERSIONS), db.Jsonb(trace)))
    if status == 'error':
        raise HTTPException(502, {'message': 'результат неизвестен, повторите подтверждение', 'request_id': request_id})
    db.q("update proposals set status = 'confirmed', ticket_id = %s where proposal_id = %s", (data['ticket_id'], proposal_id))
    return {'ticket_id': data['ticket_id'], 'attempts': len(trace), 'request_id': request_id}


@app.post('/admin/documents')
def admin_document(doc: dict, _=Depends(admin)):
    rag.index_document(doc)
    return {'points': rag.qdrant.count(rag.KNOWLEDGE).count}


@app.post('/admin/restart')
def restart(_=Depends(admin)):
    os._exit(1)
