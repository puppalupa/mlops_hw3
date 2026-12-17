import os
import re
import uuid

from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer

from . import db
from .config import cfg

KNOWLEDGE = os.environ['QDRANT_PREFIX'] + '_knowledge'
MEMORY = os.environ['QDRANT_PREFIX'] + '_memory'

embedder = SentenceTransformer(cfg['embedding_model'], device='cpu')
qdrant = QdrantClient(url=os.environ['QDRANT_URL'], timeout=5)


def embed(text, kind):
    return embedder.encode([kind + ': ' + text], normalize_embeddings=True)[0].tolist()


def match(key, value):
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def point_id(text):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, text))


def init():
    for name in [KNOWLEDGE, MEMORY]:
        if not qdrant.collection_exists(name):
            qdrant.create_collection(name, vectors_config=models.VectorParams(size=768, distance=models.Distance.COSINE))


def split(text):
    chunks = ['']
    for sentence in text.split('. '):
        if chunks[-1] and len(chunks[-1]) + len(sentence) > cfg['chunk_chars']:
            chunks.append('')
        if chunks[-1]:
            chunks[-1] += '. '
        chunks[-1] += sentence
    return chunks


def index_document(doc):
    if doc['scope'] != 'public':
        return
    name = doc['document_id']
    db.q('insert into documents (document_id, version, title, text, status, source_kind) values (%s, %s, %s, %s, %s, %s) '
         'on conflict (document_id, version) do update set title = excluded.title, text = excluded.text, '
         'status = excluded.status', (name, doc['version'], doc['title'], doc['text'], doc['status'], doc['source_kind']))
    this = models.Filter(must=[match('document_id', name), match('version', doc['version'])])
    qdrant.delete(KNOWLEDGE, points_selector=models.FilterSelector(filter=this))
    points = []
    for n, text in enumerate(split(doc['text'])):
        chunk_id = '%s:v%d:%d' % (name, doc['version'], n)
        payload = {'chunk_id': chunk_id, 'document_id': name, 'version': doc['version'], 'title': doc['title'],
                   'text': text, 'status': doc['status'], 'source_kind': doc['source_kind']}
        points.append(models.PointStruct(id=point_id(chunk_id), vector=embed(doc['title'] + '. ' + text, 'passage'),
                                         payload=payload))
    qdrant.upsert(KNOWLEDGE, points=points)
    if doc['status'] == 'current':
        db.q("update documents set status = 'obsolete' where document_id = %s and version < %s", (name, doc['version']))
        older = models.FieldCondition(key='version', range=models.Range(lt=doc['version']))
        qdrant.set_payload(KNOWLEDGE, payload={'status': 'obsolete'},
                           points=models.Filter(must=[match('document_id', name), older]))


def search(query):
    flt = models.Filter(must=[match('status', 'current')])
    codes = re.findall('NOTE-[0-9]+', query)
    if codes:
        rows = db.q("select document_id from documents where status = 'current' and position(%s in text) > 0", (codes[0],))
        names = [row['document_id'] for row in rows]
        flt.must.append(models.FieldCondition(key='document_id', match=models.MatchAny(any=names)))
    else:
        flt.must_not = [match('source_kind', 'imported_note')]
    hits = qdrant.query_points(KNOWLEDGE, query=embed(query, 'query'), query_filter=flt, limit=cfg['top_k']).points
    return [dict(hit.payload, score=round(hit.score, 3)) for hit in hits]
