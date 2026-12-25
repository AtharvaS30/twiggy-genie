from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def login(**changes):
    profile = {"diet": "nonveg", "allergens": [], "city": "Pune", "budget": 500, **changes}
    token = client.post("/api/eval/token", json=profile).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def first_dish(h):
    rid = client.get("/api/restaurants", headers=h).json()[0]["id"]
    return client.get(f"/api/restaurants/{rid}/menu", headers=h).json()[0]["id"]


def add(h, dish_id, qty=1):
    return client.post("/api/cart", params={"dish_id": dish_id, "quantity": qty}, headers=h)


def preview(h):
    return client.post("/api/orders/preview", headers=h).json()


def place(h, cid, **extra):
    return client.post("/api/orders", params={"confirmation_id": cid, **extra}, headers=h)


def test_confirmation_rules():
    h, other = login(), login()
    dish = first_dish(h)
    assert place(h, "made-up").status_code == 400
    add(h, dish)
    old = preview(h)["confirmation_id"]
    add(h, dish)  # cart changed, so the old id must fail
    assert place(h, old).status_code == 400
    cid = preview(h)["confirmation_id"]
    assert place(other, cid).status_code == 400
    res = place(h, cid)
    assert res.json()["status"] == "PLACED"
    assert place(h, cid).status_code == 400  # single use
    url = f"/api/orders/{res.json()['order_id']}"
    assert client.get(url, headers=other).status_code == 400
    assert client.post(url + "/cancel", headers=h).json()["status"] == "CANCELLED"


def test_high_total_needs_second_approval():
    h = login()
    add(h, first_dish(h), 50)
    p = preview(h)
    assert p["needs_extra_confirmation"]
    assert place(h, p["confirmation_id"]).status_code == 400
    assert place(h, p["confirmation_id"], high_total_approved=True).status_code == 200


def test_allergen_blocked():
    # D0001 etc: find any peanut dish through an unrestricted user's menus
    free, allergic = login(), login(allergens=["peanut"])
    for r in client.get("/api/restaurants", headers=free).json():
        for d in client.get(f"/api/restaurants/{r['id']}/menu", headers=free).json():
            if "peanut" in d["allergens"]:
                assert add(allergic, d["id"]).status_code == 400
                return
    raise AssertionError("no peanut dish found")


def test_usual_and_profile_change():
    h = login()
    add(h, first_dish(h))
    order = place(h, preview(h)["confirmation_id"]).json()["order_id"]
    assert client.get(f"/api/orders/{order}/events", headers=login()).status_code == 400
    add(h, first_dish(h))
    res = client.put("/api/profile", headers=h, json={
        "diet": "veg", "allergens": ["Peanut"], "city": "Pune", "budget": 900})
    assert res.status_code == 200
    assert client.get("/api/cart", headers=h).json()["items"] == []
    assert client.get("/api/profile", headers=h).json()["allergens"] == ["peanut"]


def test_hinglish_words():
    from app import agent
    assert agent.YES.fullmatch("haan kar do")
    assert agent.PICKS.search("pehla wala")
