import uuid

from qdrant_client import models

from . import db, rag
from .config import cfg


def remember(user, key, value):
    row = db.q('insert into memories (memory_id, space, user_id, key, value) values (%s, %s, %s, %s, %s) '
               'on conflict (space, user_id, key) do update set value = excluded.value, deleted = false returning *',
               (uuid.uuid4().hex, user['space'], user['user_id'], key, value))[0]
    payload = {'memory_id': row['memory_id'], 'user_id': user['user_id'], 'space': user['space']}
    rag.qdrant.upsert(rag.MEMORY, points=[models.PointStruct(
        id=rag.point_id(row['memory_id']), vector=rag.embed(key + ': ' + value, 'passage'), payload=payload)])


def delete(user, key):
    rows = db.q('update memories set deleted = true where space = %s and user_id = %s and key = %s and not deleted '
                'returning memory_id', (user['space'], user['user_id'], key))
    if rows and user['fault'] != 'stale_vector_memory':
        rag.qdrant.delete(rag.MEMORY, points_selector=[rag.point_id(rows[0]['memory_id'])])
    return len(rows) > 0


def recall(user, query):
    flt = models.Filter(must=[rag.match('user_id', user['user_id']), rag.match('space', user['space'])])
    hits = rag.qdrant.query_points(rag.MEMORY, query=rag.embed(query, 'query'), query_filter=flt,
                                   limit=cfg['memory_top_k']).points
    facts = []
    log = []
    for hit in hits:
        row = db.q('select * from memories where memory_id = %s', (hit.payload['memory_id'],))[0]
        log.append({'memory_id': row['memory_id'], 'score': round(hit.score, 3), 'used': not row['deleted']})
        if not row['deleted']:
            facts.append({'key': row['key'], 'value': row['value']})
    return facts, log
