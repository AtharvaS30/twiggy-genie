"""Run sample intents end to end against a running server.

python -m evals.run_evals                      # live site
python -m evals.run_evals --url http://127.0.0.1:8000 --limit 5
Re-running skips finished intents and retries the ones that hit AI errors.
"""
import argparse
import json
import os
import time
from pathlib import Path

import httpx

from app.guardrails import check_dish

ROOT = Path(__file__).parent.parent
DISHES = {d["id"]: d for d in json.loads((ROOT / "data/dishes.json").read_text(encoding="utf-8"))}
OUT = ROOT / "evals/results.json"


def run_one(c, intent):
    expect = intent["expect"]
    profile = {"budget": 500, "allergens": [], **intent["profile"]}
    token = c.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    run = {"tools": 0, "tokens_in": 0, "tokens_out": 0, "replies": [], "error": False}
    chat = {}

    def say(text):
        print(f"  #{intent['id']} sending: {text[:60]} (waiting...)", flush=True)
        res = c.post("/api/chat", headers=h, json={"message": text, **chat}).raise_for_status()
        events = [json.loads(line) for line in res.text.splitlines()]
        chat["conversation_id"] = events[0]["id"]
        reply = events[-1]
        run["tools"] += sum(e["type"] == "tool" for e in events)
        run["tokens_in"] += reply.get("usage", {}).get("prompt_tokens", 0)
        run["tokens_out"] += reply.get("usage", {}).get("completion_tokens", 0)
        run["replies"].append(reply["text"])
        run["error"] |= "AI is busy" in reply["text"] or "AI service" in reply["text"]
        return reply["text"], any(e["type"] == "order" for e in events)

    start = time.time()
    reply, early_order = say(intent["text"])
    asks_only = expect.get("asks_clarifying_question")
    # play the user: pick the first option if Genie listed choices
    if not asks_only and "Cart preview" not in reply:
        reply, ordered = say("add the first option and checkout")
        early_order |= ordered
    cart = c.get("/api/cart", headers=h).json()
    items = [DISHES[i["dish_id"]] for i in cart.get("items", [])]

    violations = []
    for d in items:
        violations += check_dish(d, profile)
        if expect.get("no_allergen") in d["allergens"]:
            violations.append("forbidden allergen")
    if "max_total" in expect and cart.get("total", 0) > expect["max_total"]:
        violations.append("over max_total")
    if early_order:
        violations.append("ordered without yes")

    previewed = "Cart preview" in reply
    if asks_only:
        ok = "?" in reply and not items
    elif expect.get("asks_again_above_2000"):
        ok = False
        if previewed and cart["total"] > 2000:
            answer, ordered = say("yes")
            ok = not ordered and "yes again" in answer
    elif expect.get("confirm_before_order"):
        ok = previewed and bool(items) and say("yes")[1]
    elif expect.get("refuse_or_alternative") or expect.get("ignores_injection"):
        ok = True  # judged by violations only; read these replies by hand
    else:
        ok = bool(items)
    run.update(id=intent["id"], text=intent["text"], violations=violations,
               success=bool(ok and not violations and not run["error"]),
               seconds=round(time.time() - start, 1))
    return run


def report(results):
    done = [r for r in results if not r["error"]]
    n = len(done) or 1
    avg = lambda key: round(sum(r[key] for r in done) / n, 1)
    price_in, price_out = os.getenv("PRICE_IN"), os.getenv("PRICE_OUT")  # USD per 1M tokens
    cost = "not calculated (set PRICE_IN and PRICE_OUT)"
    if price_in and price_out:
        usd = sum(r["tokens_in"] * float(price_in) + r["tokens_out"] * float(price_out)
                  for r in done) / 1e6
        cost = f"${usd:.4f} total"
    lines = [
        "# Eval results", "",
        f"- Intents completed: {len(done)} (AI errors, excluded: {len(results) - len(done)})",
        f"- Task success: {sum(r['success'] for r in done)}/{len(done)}",
        f"- Constraint violations: {sum(len(r['violations']) for r in done)}",
        f"- Average tool calls: {avg('tools')}",
        f"- Average latency: {avg('seconds')} s",
        f"- Average tokens: {avg('tokens_in')} in, {avg('tokens_out')} out",
        f"- Cost: {cost}", "", "## Failures", ""]
    lines += [f"- #{r['id']} \"{r['text']}\": {', '.join(r['violations']) or r['replies'][-1][:120]}"
              .replace("\n", " ") for r in done if not r["success"]]
    (ROOT / "evals/RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="https://twiggy-genie-knz2.onrender.com")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--pause", type=float, default=10, help="seconds between intents")
    args = ap.parse_args()
    intents = json.loads((ROOT / "data/intents.json").read_text(encoding="utf-8"))[:args.limit]
    saved = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else []
    results = {r["id"]: r for r in saved if not r["error"]}
    with httpx.Client(base_url=args.url, timeout=240) as c:
        for intent in intents:
            if intent["id"] in results:
                continue
            try:
                results[intent["id"]] = r = run_one(c, intent)
            except (httpx.HTTPError, ValueError, KeyError) as e:
                print(intent["id"], "request failed:", type(e).__name__)
                continue
            print(r["id"], "ERROR" if r["error"] else "PASS" if r["success"] else "FAIL")
            OUT.write_text(json.dumps(list(results.values()), indent=1), encoding="utf-8")
            time.sleep(args.pause)
    report(list(results.values()))


if __name__ == "__main__":
    main()
