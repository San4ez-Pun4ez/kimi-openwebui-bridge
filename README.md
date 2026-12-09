# kimi-openwebui-bridge

Эталонная реализация моста, который связывает ИИ-агента **Kimi** (Moonshot AI) с локальным **Open WebUI** через MCP (Model Context Protocol). Мост выставляет наружу несколько инструментов, которыми внешний агент управляет чатами и кодером-агентом внутри Open WebUI.

> Проект **неофициальный**. Авторы не связаны с Moonshot AI и с командой Open WebUI. Названия Kimi и Open WebUI принадлежат их правообладателям.

Благодарности проектам:
- **Kimi** (Moonshot AI) — за капабилити агентных сессий, инструменты планирования и надёжную песочницу исполнения;
- **Open WebUI** — за открытый, расширяемый фронтенд/бэкенд с открытым API и моделью function-инструментов.

## Архитектура

```
┌────────────┐   HTTPS/MCP (Streamable HTTP)   ┌────────────────────┐
│  Kimi      │ ───────────────────────────────▶ │  bridge (FastMCP)  │
│  (агент)   │ ◀─────────────────────────────── │  ASGI, без редирек-│
└────────────┘   инструменты:                   │  тов, токен-автори-│
                                                │  зация             │
                                                └─────────┬──────────┘
                                                          │ REST API
                                                          ▼
                                                ┌────────────────────┐
                                                │  Open WebUI        │
                                                │  (localhost/сеть)  │
                                                │  чаты, история,    │
                                                │  кодер-агент       │
                                                └────────────────────┘
```

Ключевая идея: агент (Kimi) не ходит в браузер, а вызывает MCP-инструменты моста, а мост дергает REST API Open WebUI от имени сервисной учётной записи.

## Что здесь

- `server.py` — **эталонная, упрощённая реализация** моста (не продовый код). Показывает транспорт, авторизацию и обход главных подводных камней. Продовый код логирует, ретраит, кэширует токены, имеет полноценную модель ошибок — здесь это сознательно опущено ради читаемости.
- `SECURITY.md` — чек-лист перед публикацией моста и как репортить уязвимости.
- `docker-compose.yml` / `Dockerfile` — пример запуска.

## Инструменты моста (примерный набор)

| Инструмент          | Назначение                                             |
|---------------------|--------------------------------------------------------|
| `owui_list_chats`   | Список чатов пользователя                              |
| `owui_send_message` | Отправить сообщение в чат, дождаться ответа (стриминг) |
| `owui_get_messages` | Прочитать историю сообщений чата                       |

Набор легко расширяется: любой function-инструмент вашего Open WebUI можно пробросить наружу по той же схеме.

## Быстрый старт

### 1. Open WebUI

Нужен API-ключ с правами на API (Account → Settings → API Keys). Если OWUI живёт в Docker, а мост — на хосте, адрес из контейнера моста: `http://host.docker.internal:3000`.

### 2. Мост

```bash
cp .env.example .env   # заполнить OWUI_URL, OWUI_API_KEY, BRIDGE_TOKEN
openssl rand -hex 32 # сгенерировать BRIDGE_TOKEN
docker compose up -d
```

Без Docker:

```bash
pip install -r requirements.txt
uvicorn server:app --host 127.0.0.1 --port 8080
```

Слушаем только на `127.0.0.1` либо за обратным прокси с TLS. Не выставляйте мост в интернет без авторизации (см. `SECURITY.md`).

### 3. Подключение агента

Точка входа MCP: `https://your-domain.example.com/mcp`. Токен передаётся в заголовке `Authorization: Bearer <BRIDGE_TOKEN>`.

## Подводные камни Open WebUI (кратко)

Полный разбор — в `server.py`, здесь только список:

1. **421 Invalid Host header** при обращении по IP/хосту — у OWUI включена защита от DNS rebinding. Лечится `WEBUI_AUTH`/`ENV`-флагом либо заголовком `Host`; в более новых версиях — `TransportSecuritySettings(enable_dns_rebinding_protection=False)`.
2. **Пути API**: у коллекций trailing slash обязателен (`/api/v1/chats/`), а обращение по пути элемента без слэша может вернуть HTML-заглушку SPA вместо JSON. Всегда проверяйте `Content-Type` ответа.
3. **Нативные инструменты срабатывают только на стриминговом пути** — запрос должен идти с `stream: true` и объектом `features`.
4. **Чат создаётся только если `chat_id` не передан** — для идемпотентной отправки в существующий чат всегда передавайте `chat_id`.
5. **История живёт в `history.messages`**, а не в `chat.messages`: словарь `id → сообщение`, цепочка строится через `parentId` от `currentId`.
6. **Функции модели (function tools) лежат в настройках модели**: `meta.toolIds`, а не в чате.

## Безопасность

- Токен моста — только в `.env`, никогда в коде и в логах.
- Не публикуйте URL моста «как есть» с авто-аппрувом всех инструментов.
- Мост должен доверять только одному вызывающему (по токену), OWUI-ключ — только мосту.
- До выкладки в интернет пройдитесь по `SECURITY.md`.

## English summary

A reference (simplified, not production-grade) MCP bridge that lets an external agent (Kimi by Moonshot AI) drive a local Open WebUI instance over its REST API: list chats, send messages (streaming, with native tools), read history. Ships as a FastMCP ASGI app with token auth, Docker assets, and a checklist of Open WebUI API quirks (421 host-header, trailing-slash vs SPA stubs, streaming-only native tools, history in `history.messages`, function tools in model `meta.toolIds`). Unofficial; not affiliated with Moonshot AI or the Open WebUI team; trademarks belong to their owners.

## Лицензия

MIT, см. `LICENSE`.
