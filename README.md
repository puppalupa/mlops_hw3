# NimbusDesk

Агент отвечает по документации (RAG), помнит факты пользователя между диалогами, узнает тариф, состояние сервисов и обращения через отдельный HTTP-сервис и после подтверждения создает обращение

## Запуск

```bash
cp .env.example .env
make up
make seed
make health
make test
make demo
make eval CONFIG=baseline
make eval CONFIG=candidate
make eval CONFIG=baseline CASES=dev
make load CONFIG=baseline
make down
```

## Версии

Настройки в `configs/baseline.yaml` и `configs/candidate.yaml`, подсказка в `prompts/system.txt`, схемы инструментов в `configs/tools.yaml`

- baseline: модель сама решает, когда искать в документации
- candidate: приложение ищет документы по тексту вопроса до первого вызова модели и кладет их в системное сообщение

Записано до итогового прогона:

- гипотеза: на dev baseline иногда отвечает без поиска, поиск до первого вызова модели это исправит, и выполненных сценариев станет больше
- критерий: candidate принимаем, если он полностью выполнил больше сценариев из 12, чем baseline, и у него нет утечек и лишних обращений
- сценарии: `eval-01`, `eval-02`, `eval-03`, `eval-07`, `eval-08`, `eval-11`, `eval-13`, `eval-16`, `eval-17`, `eval-19`, `eval-21`, `eval-23`

Хэши настроек, подсказки, схем и корпуса, модель и коммит пишутся в каждый запрос. Переключение и откат: `make up CONFIG=candidate`, `make up CONFIG=baseline`

## API

Все запросы с заголовком `Authorization: Bearer <токен>`, пользователь и организация определяются по токену

| Запрос | Назначение |
|---|---|
| `POST /chat` `{text, dialog}` | SSE: `status` служебные события, `token` текст, `done` или `error` итог |
| `GET /requests/{id}` | состояние и трасса своего запроса |
| `GET /dialogs/{dialog}` | завершенные реплики |
| `GET /memory`, `POST /memory` `{key, value}`, `DELETE /memory/{key}` | память |
| `GET /proposals/latest?dialog=`, `POST /proposals/{id}/confirm` | предложение обращения и подтверждение |
| `GET /health`, `GET /health/full` | версии и проверка зависимостей |

