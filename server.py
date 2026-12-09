"""
kimi-openwebui-bridge — ЭТАЛОННАЯ, УПРОЩЁННАЯ реализация. Не продовый код.

Цель файла — показать минимальный рабочий мост MCP ↔ Open WebUI REST API
и обход главных подводных камней последнего. Продакшен-версия добавляет:
ретраи с бэкоффом, структурное логирование, кэш сессий, метрики,
нормальную модель ошибок и ограничение длины ответов. Здесь всё это
сознательно опущено ради читаемости.

Независимость проектов: это неофициальная интеграция. Названия Kimi
(Moonshot AI) и Open WebUI принадлежат их правообладателям.
"""

import json
import os
import time
import uuid

import requests
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

OWUI_URL = os.environ["OWUI_URL"].rstrip("/")          # напр. http://openwebui:3000
OWUI_API_KEY = os.environ["OWUI_API_KEY"]              # API-ключ сервисной учётки
BRIDGE_TOKEN = os.environ["BRIDGE_TOKEN"]                # токен вызывающего агента
OWUI_MODEL = os.environ.get("OWUI_MODEL", "coder")       # модель-исполнитель в OWUI
OWUI_TIMEOUT = float(os.environ.get("OWUI_TIMEOUT", "600"))  # бюджет стриминга, сек
REPLY_LIMIT = 2000  # ответ кодера усекаем — агент должен верифицировать сам


# ---------------------------------------------------------------------------
# Авторизация по токену. Токен моста знает только вызывающий агент.
# ---------------------------------------------------------------------------
class TokenAuthGuard(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/health":            # liveness без авторизации
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        if auth != f"Bearer {BRIDGE_TOKEN}":
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return await call_next(request)


# ---------------------------------------------------------------------------
# Тонкий клиент REST API Open WebUI.
#
# Подводный камень №2 (см. README): у коллекций trailing slash обязателен,
# а пути элементов без слэша могут отдать HTML-заглушку SPA. Поэтому:
#  — коллекции вызываем со слэшем на конце;
#  — проверяем Content-Type: ожидаем JSON, иначе считаем это ошибкой,
#    а не пустым ответом.
# ---------------------------------------------------------------------------
def owui_request(method: str, path: str, **kw) -> requests.Response:
    kw.setdefault("timeout", 30)
    kw.setdefault("headers", {})
    kw["headers"].setdefault("Authorization", f"Bearer {OWUI_API_KEY}")
    resp = requests.request(method, OWUI_URL + path, **kw)
    ctype = resp.headers.get("Content-Type", "")
    if "application/json" not in ctype:
        raise RuntimeError(
            f"OWUI вернул не-JSON ({resp.status_code}, {ctype[:60]}): "
            f"{resp.text[:300]!r} — проверь trailing slash в пути {path}"
        )
    resp.raise_for_status()
    return resp


def owui_list_chats() -> list:
    """Коллекция — со слэшем."""
    return owui_request("GET", "/api/v1/chats/").json()


def owui_get_messages(chat_id: str) -> list:
    """
    История живёт в history.messages (подводный камень №5):
    словарь id -> сообщение, цепочка строится через parentId от currentId.
    Возвращаем плоский список в хронологическом порядке.
    """
    data = owui_request("GET", f"/api/v1/chats/{chat_id}").json()
    history = data.get("chat", {}).get("history", {})
    messages = history.get("messages", {})
    order = []
    cur = history.get("currentId")
    while cur and cur in messages:                # идём от конца к началу
        order.append(cur)
        cur = messages[cur].get("parentId")
    return [messages[mid] for mid in reversed(order)]


def owui_send_message(chat_id: str | None, message: str) -> dict:
    """
    Отправка сообщения и чтение финального ответа из стрима.

    Подводные камни:
    №3 — нативные инструменты срабатывают ТОЛЬКО на стриминговом пути:
         stream=True и объект features в payload обязательны.
    №4 — чат создаётся только если chat_id не передан; для идемпотентной
         отправки в существующий чат chat_id передаём всегда.
    """
    payload = {
        "model": OWUI_MODEL,
        "messages": [{"role": "user", "content": message}],
        "stream": True,                            # камень №3
        "features": {                              # камень №3: без объекта
            "voice": False,                        # native-инструменты могут
            "image_generation": False,             # не сработать
            "code_interpreter": True,
            "web_search": True,
            "memory": True,
        },
    }
    if chat_id:                                    # камень №4
        payload["chat_id"] = chat_id
    else:
        payload["chat_id"] = None

    with owui_request(
        "POST", "/api/chat/completions", json=payload, stream=True,
        timeout=(30, OWUI_TIMEOUT),
    ) as resp:
        message_id = None
        final_text = ""
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw or not raw.startswith("data:"):
                continue
            chunk = raw[5:].strip()
            if chunk == "[DONE]":
                break
            try:
                evt = json.loads(chunk)
            except json.JSONDecodeError:
                continue
            choices = evt.get("choices") or []
            delta = choices[0].get("delta", {}) if choices else {}
            message_id = delta.get("id") or message_id
            final_text += delta.get("content") or ""
    return {
        "chat_id": chat_id,
        "message_id": message_id,
        "reply": final_text[:REPLY_LIMIT],         # агент верифицирует сам
        "truncated": len(final_text) > REPLY_LIMIT,
    }


# ---------------------------------------------------------------------------
# MCP-инструменты. Агент вызывает их по протоколу MCP поверх HTTP.
# ---------------------------------------------------------------------------
mcp = FastMCP("openwebui-bridge", transport="streamable-http", stateless_http=True)


@mcp.tool()
def list_chats() -> str:
    """Список чатов пользователя в Open WebUI."""
    chats = owui_list_chats()
    return json.dumps(
        [{"id": c["id"], "title": c.get("title", "")} for c in chats],
        ensure_ascii=False,
    )


@mcp.tool()
def send_message(chat_id: str | None, message: str) -> str:
    """
    Отправить сообщение в чат и дождаться ответа.
    chat_id=None создаёт новый чат; иначе пишет в существующий.
    """
    return json.dumps(owui_send_message(chat_id, message), ensure_ascii=False)


@mcp.tool()
def get_messages(chat_id: str) -> str:
    """Прочитать историю сообщений чата в хронологическом порядке."""
    msgs = owui_get_messages(chat_id)
    return json.dumps(
        [{"id": m.get("id"), "role": m.get("role"),
          "content": (m.get("content") or "")[:REPLY_LIMIT]} for m in msgs],
        ensure_ascii=False,
    )


# ---------------------------------------------------------------------------
# Приложение: один ASGI-объект, без редиректов.
# Подводный камень №1: если OWUI стоит за прокси и отдаёт
# «421 Misdirected Request / Invalid Host header», у самого OWUI включена
# защита от DNS rebinding. Это лечится на стороне OWUI
# (TransportSecuritySettings(enable_dns_rebinding_protection=False) или
# добавление хоста в whitelist), а не мостом — мост здесь ни при чём.
# ---------------------------------------------------------------------------
def build_app():
    app = mcp.streamable_http_app()                # единый ASGI-объект
    app.add_middleware(TokenAuthGuard)
    return app


app = build_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8080)
