from domain.main import q, state

for t in state['tickets']:
    q("insert into tickets values (%s, '', %s, %s, %s, %s, %s, %s, %s) on conflict do nothing",
      (t['ticket_id'], t['user_id'], t['service_id'], t['subject'], t['description'], t['priority'], t['status'],
       'seed-' + t['ticket_id']))
print('обращений в сервисе:', q('select count(*) as n from tickets')[0]['n'])
