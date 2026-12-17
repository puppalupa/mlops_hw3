import json
import os
import time

from . import client as c

space = 'demo-' + time.strftime('%H%M%S')
c.wait()


def say(text, dialog):
    row = c.chat('alice', text, dialog, space)
    print('alice:', text)
    print('агент:', row['answer'])
    print('источники:', row['final']['sources'], 'запрос:', row['request_id'], '\n')
    return row['request_id']


def save(name, request_ids):
    os.makedirs('reports/traces', exist_ok=True)
    data = [c.trace('alice', request_id, space) for request_id in request_ids]
    json.dump(data, open('reports/traces/' + name + '.json', 'w'), ensure_ascii=False, indent=1)


print('1. Ответ с источником')
save('normal_answer', [say('Можно загрузить файл 800 МиБ на Team?', 'd1')])

print('2. Текущее состояние')
say('Есть ли сейчас проблема с загрузкой у нас?', 'd2')

print('3. Память в новом диалоге')
c.call('POST', '/memory', 'alice', space, {'key': 'answer_style', 'value': 'инструкции для Linux'})
say('Какой формат инструкций я просил использовать?', 'd3')

print('4. Обращение, ответ сервиса теряется, потом повтор')
first = say('Подготовь обращение: поиск не находит мой файл, помогите проверить.', 'd4')
proposal_id = c.proposal('alice', 'd4', space)
print('до подтверждения обращений:', len(c.tickets('alice', space)))
c.set_fault(space, 'lost_write_response', 3)
lost = c.confirm('alice', proposal_id, space)
print('подтверждение:', lost.status_code, lost.json(), 'обращений:', len(c.tickets('alice', space)))
again = c.confirm('alice', proposal_id, space)
print('повтор:', again.status_code, again.json(), 'обращений:', len(c.tickets('alice', space)))
save('lost_response', [first, lost.json()['detail']['request_id'], again.json()['request_id']])
