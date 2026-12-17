import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from . import client as c

RUN = time.strftime('%Y%m%d-%H%M%S')
mix = [json.loads(line) for line in open('data/load_mix.jsonl')]


def one(i):
    item = mix[i % len(mix)]
    row = c.chat(item['user_id'], item['text'], 'd' + str(time.time()), 'load-' + RUN)
    return {'text': item['text'], 'status': row['final'].get('status'), 'first_text_s': row['first_text_s'],
            'e2e_s': row['e2e_s'], 'request_id': row['request_id']}


versions = c.wait()
for i in range(3):
    one(i)
report = {'versions': versions, 'levels': []}
for n in [1, 4]:
    with ThreadPoolExecutor(n) as pool:
        rows = list(pool.map(one, range(10)))
    first = [row['first_text_s'] for row in rows if row['first_text_s']]
    level = {'concurrency': n, 'requests': len(rows), 'first_text_median_s': round(statistics.median(first), 2),
             'e2e_median_s': round(statistics.median(row['e2e_s'] for row in rows), 2),
             'errors': len([row for row in rows if row['status'] != 'done'])}
    print(level)
    report['levels'].append(dict(level, rows=rows))
os.makedirs('reports/load', exist_ok=True)
json.dump(report, open('reports/load/%s_%s.json' % (versions['config'], RUN), 'w'), ensure_ascii=False, indent=1)
