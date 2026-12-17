import asyncio
import json

from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI(title='LLM simulator')
fails = {}


def chunk(delta, finish=None):
    data = {'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]}
    return 'data: ' + json.dumps(data, ensure_ascii=False) + '\n\n'


@app.post('/v1/chat/completions')
async def completions(body: dict):
    text = ''
    tools = 0
    for message in body['messages']:
        if message['role'] == 'user':
            text = message['content']
            tools = 0
        if message['role'] == 'tool':
            tools += 1
    cmd = text.split(' ', 2)
    if cmd[0] == 'FAIL':
        fails[text] = fails.get(text, 0) + 1
        if fails[text] <= int(cmd[1]):
            return JSONResponse({'error': 'injected'}, 500)
    call = None
    if cmd[0] == 'TOOL' and tools == 0:
        call = {'name': cmd[1], 'arguments': cmd[2]}
    if cmd[0] == 'LOOP':
        call = {'name': 'search_knowledge', 'arguments': '{"query": "запрос %d"}' % tools}
    if cmd[0] == 'SAME':
        call = {'name': 'get_account', 'arguments': '{}'}

    async def stream():
        if call:
            yield chunk({'tool_calls': [{'index': 0, 'id': 'call_' + str(tools), 'type': 'function', 'function': call}]})
        elif cmd[0] == 'SLOW':
            for i in range(100):
                await asyncio.sleep(0.2)
                yield chunk({'content': 'слово '})
        else:
            yield chunk({'content': 'Тестовый ответ.'})
        yield chunk({}, 'tool_calls' if call else 'stop')
        yield 'data: [DONE]\n\n'

    return StreamingResponse(stream(), media_type='text/event-stream')
