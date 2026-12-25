# Architecture

```
Browser (Genie page) -> /api/chat -> agent.py -> Gemini
                                        |
MCP clients ----------------------->  /mcp  (8 tools)
REST /api/*  ------------------------>  orders.py, search.py -> guardrails.py -> Postgres
```

| File | Job |
|---|---|
| `guardrails.py` | Diet, allergen and high-total rules |
| `orders.py` | Cart, preview, place, track, cancel |
| `search.py` | Filters and ETA |
| `mcp_server.py` | Typed tools and bearer auth |
| `agent.py` | LLM loop over the MCP tools |
| `conversations.py`, `auth.py`, `db.py` | Saved chats, hashed passwords and tokens, tables |

## Why the confirmation id lives in code
A prompt can be ignored or attacked. `preview_order` stores an id tied to the user, cart items and total. It expires in 5 minutes and works once. `place_order` also rechecks safety and the cart. Above 2000 rupees it needs an extra approval flag.

For outside MCP clients, the server cannot verify that a human said yes; the client is trusted for that. Genie is stricter: the model never gets `place_order`. The server calls it only when the next user message is a yes, and asks twice above 2000.

## Ask or act
The prompt tells the model to ask one question when a request is ambiguous. In code, `add_to_cart` is refused unless the message names the dish or picks an option.

## Prompt injection
Restaurant descriptions are never returned by any tool or API. No tool can change the address. Ordering rules do not depend on the model.

## Guardrails
Allergens and diet are checked in search, menu, add, preview and place. An unknown diet blocks everything.

## Failures met and fixes
- Deploy failed: `DATABASE_URL` was in the wrong format.
- Gemini returned 503: added retries, a backup model and saved history.
- Genie added dishes unasked, even with a prompt rule: added the code check.
- Evals showed Hinglish replies to English requests: tightened the prompt.
