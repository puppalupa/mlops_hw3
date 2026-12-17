import json

from . import rag

for line in open('data/knowledge.jsonl'):
    rag.index_document(json.loads(line))
print('фрагментов в индексе:', rag.qdrant.count(rag.KNOWLEDGE).count)
