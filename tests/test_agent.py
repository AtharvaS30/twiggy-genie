"""Uses a fake LLM, so no key or network is needed."""
import json

import httpx

from app import agent


def test_order_needs_a_yes(live, monkeypatch):
    real_post = httpx.AsyncClient.post
    calls = []

    async def fake_post(self, url, **kw):
        if url != agent.LLM_URL:
            return await real_post(self, url, **kw)
        calls.append(1)
        if len(calls) == 1:
            msg = {"role": "assistant", "tool_calls": [{"id": "1", "type": "function",
                   "function": {"name": "add_to_cart",
                                "arguments": json.dumps({"dish_id": dish})}}]}
        elif len(calls) == 2:
            msg = {"role": "assistant", "tool_calls": [{"id": "2", "type": "function",
                   "function": {"name": "preview_order", "arguments": "{}"}}]}
        else:
            msg = {"role": "assistant", "content": "Here is your cart."}
        return httpx.Response(200, json={"choices": [{"message": msg}]})

    if True:
        client = live
        token = client.post("/api/eval/token", json={
            "diet": "nonveg", "allergens": [], "city": "Pune", "budget": 500}).json()["token"]
        h = {"Authorization": f"Bearer {token}"}
        rid = client.get("/api/restaurants", headers=h).json()[0]["id"]
        dish = client.get(f"/api/restaurants/{rid}/menu", headers=h).json()[0]["id"]
        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        chat = {}

        def say(text):
            res = client.post("/api/chat", json={"message": text, **chat}, headers=h)
            events = [json.loads(line) for line in res.text.splitlines()]
            chat["conversation_id"] = events[0]["id"]
            return events

        assert "Reply yes" in say("add it")[-1]["text"]
        assert "placed" in say("yes")[-1]["text"]
        assert client.get("/").status_code == 200
        url = f"/api/conversations/{chat['conversation_id']}"
        assert client.get(url, headers=h).json()
        stranger = client.post("/api/eval/token", json={
            "diet": "veg", "allergens": [], "city": "Pune", "budget": 500}).json()["token"]
        assert client.delete(url, headers={"Authorization": f"Bearer {stranger}"}).status_code == 404
        other = client.post("/api/eval/token", json={
            "diet": "veg", "allergens": [], "city": "Pune", "budget": 500}).json()["token"]
        assert client.get(url, headers={"Authorization": f"Bearer {other}"}).status_code == 404


def test_busy_model_uses_backup(monkeypatch):
    import asyncio
    tried = []

    class Busy:
        async def post(self, url, json, headers):
            tried.append(json["model"])
            return httpx.Response(503 if json["model"] == agent.MODEL else 200)

    async def no_wait(_):
        pass

    monkeypatch.setattr(agent.asyncio, "sleep", no_wait)
    res = asyncio.run(agent.ask_llm(Busy(), {}))
    assert res.status_code == 200 and tried == [agent.MODEL, agent.MODEL, agent.FALLBACK]


def test_no_add_until_user_chooses(live):
    # D0001 is Mysore Masala Dosa
    assert not agent.user_chose("something spicy under 300", "D0001")
    assert agent.user_chose("the masala dosa", "D0001")
    assert agent.user_chose("add the first one", "D0001")
    assert agent.user_chose("2", "D0001")


def test_delete_own_chat(live):
    h = {"Authorization": "Bearer " + live.post("/api/eval/token", json={
        "diet": "veg", "allergens": [], "city": "Pune", "budget": 500}).json()["token"]}
    from app import conversations
    from app.auth import user_for_token
    cid = conversations.load(user_for_token(h["Authorization"][7:]), None, "bye")["id"]
    assert live.delete(f"/api/conversations/{cid}", headers=h).status_code == 200
    assert live.get("/api/conversations", headers=h).json() == []
