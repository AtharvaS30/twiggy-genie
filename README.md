# Twiggy Genie

Food ordering through chat or any MCP client. One FastAPI service: commerce API, MCP server and the Genie web agent.

Live: https://twiggy-genie-knz2.onrender.com (free hosting, so the first request can be slow)

## Run locally
```
pip install -r requirements.txt
uvicorn app.main:app --reload      # seeds the database on first start
python -m pytest
```
| Variable | Meaning |
|---|---|
| `DATABASE_URL` | Postgres URL. SQLite is used if empty |
| `GEMINI_API_KEY` | Needed for Genie chat |
| `GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL` | Optional overrides |

## Get a test token
```
curl -X POST https://twiggy-genie-knz2.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Pune","budget":500}'
```

## Connect an MCP client
Streamable HTTP, URL `https://twiggy-genie-knz2.onrender.com/mcp`, header `Authorization: Bearer <token>`.

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

## Features
Sign up and login, profile editing, saved chats, editable cart, live order status, "my usual", Hinglish, voice input and spoken replies (Chrome or Edge), time-of-day suggestions.

## Evals
```
python -m evals.run_evals          # 40 sample intents against the live site
```
First full run: 38/40 passed, 0 constraint violations, 4.0 tool calls and 32.1 s per intent, about 12,659 input and 193 output tokens per intent, estimated $0.41 in total at $0.75/$3.75 per 1M tokens (backup model and retries not priced separately). Later runs are in `evals/RESULTS.md`.

How to read these numbers:
- Checks are rule based. The "refuse or alternative" and injection intents pass if no rule is broken, so they need a manual read.
- A scripted user sends "add the first option and checkout" and "yes".

The two failures in the first run:
- #5, 10 paneer biryanis: the Pune data has no paneer biryani, so the above-2000 check was never reached. The scripted user ended with a different dish.
- #34, dessert under 150: Genie did not reach a cart preview.

Both replies were in Hinglish although the request was English. The prompt was changed after this run.

## Known limits
- ETA assumes 25 km/h from the city centre; the saved address is not geocoded.
- Order status is simulated from elapsed time.
- The reply "typing" is a display effect; only tool calls stream live.
- The check that the user chose a dish is a simple word match, so Genie may ask again.
- Closed means `is_open: false`; `open_hours` is not enforced.

AI use is recorded in `AI_NOTES.md`.

## Final run (after the language fix)
37/40 passed, 0 constraint violations, 4.6 tool calls and 30.5 s per intent, about 15,894 input and 190 output tokens per intent, estimated $0.51 total.

Failures: #20 and #34 ask for a nut-free dessert under 150, and the data has none for those cities. #5 asks for paneer biryani, which Pune does not have; the scripted user then picked another dish.

Tested with MCP Inspector 2.20.0 on the live server: connected with a bearer token and placed an order through the MCP tools.
