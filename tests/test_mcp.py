from fastapi.testclient import TestClient

from app.main import app

HEADERS = {"Accept": "application/json, text/event-stream"}


def rpc(client, method, params=None, token=None):
    auth = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/mcp", headers={**HEADERS, **auth},
                       json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def test_mcp():
    with TestClient(app) as client:  # "with" starts the MCP session manager
        token = client.post("/api/eval/token", json={
            "diet": "veg", "allergens": [], "city": "Pune", "budget": 500}).json()["token"]
        assert rpc(client, "tools/list").status_code == 401
        tools = rpc(client, "tools/list", token=token).json()["result"]["tools"]
        assert len(tools) == 8 and all(t.get("outputSchema") for t in tools)

        def call(name, **args):
            return rpc(client, "tools/call", {"name": name, "arguments": args}, token).json()["result"]

        found = call("search_restaurants")["structuredContent"]["result"]
        dish = call("get_menu", restaurant_id=found[0]["id"])["structuredContent"]["result"][0]
        call("add_to_cart", dish_id=dish["id"])
        preview = call("preview_order")["structuredContent"]
        assert call("place_order", confirmation_id="fake")["isError"]
        placed = call("place_order", confirmation_id=preview["confirmation_id"])
        assert placed["structuredContent"]["status"] == "PLACED"
