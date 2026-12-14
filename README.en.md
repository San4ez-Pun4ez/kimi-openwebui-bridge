[English](README.en.md) | [Русский](README.md)

# kimi-openwebui-bridge

A reference implementation of a bridge that connects the **Kimi** AI agent (Moonshot AI) to a local **Open WebUI** instance over MCP (Model Context Protocol). The bridge exposes a handful of tools that let an external agent drive chats and a coder agent inside Open WebUI.

> This project is **unofficial**. The authors are not affiliated with Moonshot AI or with the Open WebUI team. The names Kimi and Open WebUI belong to their respective owners.

Credits:
- **Kimi** (Moonshot AI) — for agentic session capabilities, planning tools and a reliable execution sandbox;
- **Open WebUI** — for an open, extensible frontend/backend with an open API and a function-tool model.

## Architecture

```
┌────────────┐   HTTPS/MCP (Streamable HTTP)   ┌─────────────────────┐
│  Kimi      │ ──────────────────────────────▶ │  bridge (FastMCP)   │
│  (agent)   │ ◀────────────────────────────── │  ASGI, no redirects,│
└────────────┘              tools:             │  token auth         │
                                               └──────────┬──────────┘
                                                          │ REST API
                                                          ▼
                                               ┌─────────────────────┐
                                               │  Open WebUI         │
                                               │  (localhost/LAN)    │
                                               │  chats, history,    │
                                               │  coder agent        │
                                               └─────────────────────┘
```

Key idea: the agent (Kimi) does not drive a browser — it calls the bridge's MCP tools, and the bridge hits the Open WebUI REST API on behalf of a service account.

## What is here

- `server.py` — a **reference, simplified implementation** of the bridge (not production code). It shows the transport, the authorization and the workarounds for the main pitfalls. Production code logs, retries, caches tokens and has a proper error model — all of that is deliberately omitted here for readability.
- `SECURITY.md` — a checklist to go through before exposing the bridge, and how to report vulnerabilities.
- `docker-compose.yml` / `Dockerfile` — an example deployment.

## Bridge tools (example set)

| Tool           | Purpose                                                   |
|----------------|-----------------------------------------------------------|
| `list_chats`   | List the user's chats                                     |
| `send_message` | Send a message to a chat and wait for the reply (streaming) |
| `get_messages` | Read a chat's message history                             |

The set is easy to extend: any function tool in your Open WebUI can be exposed to the outside using the same pattern.

## Quick start

### 1. Open WebUI

You need an API key with API permissions (Account → Settings → API Keys). If OWUI runs in Docker while the bridge runs on the host, the address as seen from the bridge container is: `http://host.docker.internal:3000`.

### 2. The bridge

```bash
cp .env.example .env   # fill in OWUI_URL, OWUI_API_KEY, BRIDGE_TOKEN
openssl rand -hex 32 # generate BRIDGE_TOKEN
docker compose up -d
```

Without Docker:

```bash
pip install -r requirements.txt
uvicorn server:app --host 127.0.0.1 --port 8080
```

Listen on `127.0.0.1` only, or behind a reverse proxy with TLS. Do not expose the bridge to the internet without authorization (see `SECURITY.md`).

### 3. Connecting the agent

MCP endpoint: `https://your-domain.example.com/mcp`. The token is passed in the `Authorization: Bearer <BRIDGE_TOKEN>` header.

## Open WebUI pitfalls (in short)

The full breakdown lives in `server.py`; here is only the list:

1. **421 Invalid Host header** when accessed by IP/hostname — OWUI has DNS-rebinding protection enabled. Fix it with the `WEBUI_AUTH`/`ENV` flag or a `Host` header; in newer versions — with `TransportSecuritySettings(enable_dns_rebinding_protection=False)`.
2. **API paths**: collection endpoints require a trailing slash (`/api/v1/chats/`), while hitting an item path without the slash may return the SPA HTML stub instead of JSON. Always check the response `Content-Type`.
3. **Native tools only fire on the streaming path** — the request must be sent with `stream: true` and a `features` object.
4. **A chat is created only when `chat_id` is not passed** — for idempotent sending into an existing chat, always pass `chat_id`.
5. **History lives in `history.messages`**, not in `chat.messages`: a dictionary of `id → message`, with the chain built via `parentId` starting from `currentId`.
6. **Model function tools are stored in the model settings**: `meta.toolIds`, not in the chat.

## Security

- The bridge token belongs in `.env` only — never in code and never in logs.
- Do not publish the bridge URL "as is" with auto-approval enabled for all tools.
- The bridge must trust a single caller (by token); the OWUI key belongs to the bridge only.
- Before exposing anything to the internet, go through `SECURITY.md`.

## License

MIT, see `LICENSE`.
